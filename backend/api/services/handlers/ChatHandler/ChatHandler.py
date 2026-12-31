#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
backend/api/services/handlers/ChatHandler/ChatHandler.py

【役割分担メモ】
- routing_rules.py: ジャンル判定・端末コマンド判定・防衛コンソール判定・検索キーワード抽出
- explanation_formatter.py: ローカルナレッジ検索・カタログ監査・解説生成・「続けて」管理
- lab_simulator.py: 仮想Ubuntuラボのステート管理とコマンド実行
- compat.py: 互換呼び出し・識別コード定数・handle_text_url_to_qr（QR＆link_navigator生成）
- result_builder.py: ("text", ...) / ("project_build", ...) などの応答辞書と update_signals 組み立て
"""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from api.services.conversation.ConversationState import ConversationState
from api.services.inspectors.IntentInSpector import IntentInspector
from api.services.manager.KnowledgeManager import KnowledgeManager

try:
    from api.services.handlers.Video.VideoClaimService import (
        VideoClaimService,
        detect_aspects,
        extract_video_id,
        is_continue,
    )
except ImportError:
    from ..Video.VideoClaimService import (
        VideoClaimService,
        detect_aspects,
        extract_video_id,
        is_continue,
    )

try:
    from ..base_handler import BaseHandler
except ImportError:
    from api.services.handlers.base_handler import BaseHandler

try:
    from api.services.handlers.gishandler.GisHandler import GisHandler
except ImportError:
    try:
        from ..gishandler.GisHandler import GisHandler
    except ImportError:
        GisHandler = None

try:
    from routers.knowledge.routes_memory import register_ai_note
except ImportError:
    register_ai_note = None

try:
    from tools.lab_terminal_simulator import LabTerminalSimulator as ExternalLabSimulator
except ImportError:
    ExternalLabSimulator = None

from .compat import (
    CMDS,
    KEYS,
    MODES,
    RESP_TYPES,
    SCORES_PATHS,
    handle_text_url_to_qr,
    is_minigpt_request,
    is_qr_request,
)
from .explanation_formatter import UniversalExplanationFormatter
from .lab_simulator import LabTerminalSimulator as BuiltInLabSimulator
from .result_builder import ResultBuilder
from .routing_rules import (
    extract_search_keywords,
    is_defense_console_request,
    is_genre_or_catalog_query,
    is_security_or_lab_topic,
    is_terminal_command,
)
from .workplace_commands import (
    build_workplace_command_prompt,
    resolve_workplace_command,
)


class ChatHandler(BaseHandler):
    """分割モジュールおよびサブハンドラー群を統括するメイン会話ハンドラー"""

    def __init__(self, enable_debug: bool = False) -> None:
        super().__init__()
        self.enable_debug = enable_debug

        base_dir = Path(__file__).resolve()
        candidate_roots = [
            Path(os.getcwd()),
            base_dir.parents[4] if len(base_dir.parents) >= 5 else Path(os.getcwd()),
            base_dir.parents[3] if len(base_dir.parents) >= 4 else Path(os.getcwd()),
        ]
        resolved_knowledge_dir = Path(os.getcwd()).joinpath(*SCORES_PATHS.CHAT_KNOWLEDGE_REL_PARTS)
        for root in candidate_roots:
            candidate = root.joinpath(*SCORES_PATHS.CHAT_KNOWLEDGE_REL_PARTS)
            if candidate.exists():
                resolved_knowledge_dir = candidate
                break

        self.knowledge_dir: str = str(resolved_knowledge_dir)
        self.knowledge_manager = KnowledgeManager(
            base_dir=self.knowledge_dir,
            knowledge_dirs=[self.knowledge_dir],
        )
        self.video_service = VideoClaimService(
            self.knowledge_manager,
            claim_dir=SCORES_PATHS.VIDEO_CLAIM_DIR,
        )
        self.explanation_formatter = UniversalExplanationFormatter(
            knowledge_dir=self.knowledge_dir,
            knowledge_manager=self.knowledge_manager,
            register_note_fn=register_ai_note,
        )

        sim_cls = ExternalLabSimulator or BuiltInLabSimulator
        self.lab_simulator = sim_cls()
        self.results = ResultBuilder(debug=self._debug, enable_debug=self.enable_debug)

        self.sub_handlers: List[Tuple[int, Any]] = [
            (score, cls())
            for score, cls in [
                (SCORES_PATHS.SCORE_GIS_HANDLER, GisHandler),
            ]
            if cls is not None
        ]

    def _debug(self, msg: str) -> None:
        if self.enable_debug:
            print(f"[ChatHandler] {msg}", flush=True)

    @property
    def last_topic(self) -> Optional[str]:
        return self.explanation_formatter.last_topic

    @last_topic.setter
    def last_topic(self, value: Optional[str]) -> None:
        self.explanation_formatter.last_topic = value

    @property
    def last_explanation_step(self) -> int:
        return self.explanation_formatter.last_explanation_step

    @last_explanation_step.setter
    def last_explanation_step(self, value: int) -> None:
        self.explanation_formatter.last_explanation_step = value

    @staticmethod
    def _resolve_state_and_signals(request: Any) -> Tuple[ConversationState, Dict[str, Any]]:
        """request から ConversationState と current_signals を安全に取り出す。"""
        state_obj = getattr(request, "conversation_state", None)
        if not isinstance(state_obj, ConversationState) and isinstance(request, dict):
            maybe_state = request.get("conversation_state")
            if isinstance(maybe_state, ConversationState):
                state_obj = maybe_state
        state = state_obj if isinstance(state_obj, ConversationState) else ConversationState()

        raw_signals = getattr(request, "current_signals", None)
        if raw_signals is None and isinstance(request, dict):
            raw_signals = request.get("current_signals") or request.get("signals")
        signals = dict(raw_signals) if isinstance(raw_signals, dict) else {}
        return state, signals

    def _finalize_text(
        self,
        message: str,
        source: str,
        state: ConversationState,
        current_signals: Dict[str, Any],
        extra: Optional[Dict[str, Any]] = None,
    ) -> Tuple[str, Dict[str, Any]]:
        """result_builder.py を使って標準の ("text", result) を組み立てる。"""
        state.add_assistant_message(
            content=message,
            source=source,
            intent=source,
            topic=state.current_topic,
        )
        return self.results.finalize(
            message=message,
            source=source,
            state=state,
            current_signals=current_signals,
            extra=extra,
        )

    async def calculate_score(self, message: str, current_signals: Optional[dict] = None) -> int:
        if resolve_workplace_command(message):
            return SCORES_PATHS.SCORE_WORKPLACE_COMMAND

        if is_minigpt_request(message):
            return SCORES_PATHS.SCORE_MINIGPT

        if is_qr_request(message):
            return SCORES_PATHS.SCORE_QR

        for priority_score, handler in self.sub_handlers:
            if await handler.can_handle(message):
                return priority_score

        inspector = IntentInspector(message)
        analysis = inspector.inspect()

        if analysis.get(KEYS.MODE) == MODES.MODE_SELF_DEFENSE:
            return SCORES_PATHS.SCORE_HIGH_RULE
        if self._is_video_query(message):
            return SCORES_PATHS.SCORE_HIGH_RULE
        if is_genre_or_catalog_query(message):
            return SCORES_PATHS.SCORE_HIGH_RULE
        if is_security_or_lab_topic(
            message,
            is_continuation=self.explanation_formatter.is_continuation(message),
            has_last_topic=(self.last_topic is not None),
        ):
            return SCORES_PATHS.SCORE_HIGH_RULE

        if analysis.get(KEYS.MODE) == MODES.MODE_SYSTEM_INQUIRY:
            return int(analysis.get(KEYS.SCORE, SCORES_PATHS.SCORE_DEFAULT_SYSTEM_INQUIRY))
        if analysis.get(KEYS.INTENT) == MODES.INTENT_KNOWLEDGE_QUESTION:
            return max(
                int(analysis.get(KEYS.INTENT_SCORE, SCORES_PATHS.SCORE_DEFAULT_KNOWLEDGE)),
                SCORES_PATHS.SCORE_DEFAULT_KNOWLEDGE,
            )

        if analysis.get(KEYS.MODE) == MODES.MODE_UNKNOWN:
            score = (
                SCORES_PATHS.SCORE_UNKNOWN_ACTIVE_CTX
                if (current_signals and current_signals.get(KEYS.ACTIVE_CONTEXT))
                else SCORES_PATHS.SCORE_UNKNOWN_DEFAULT
            )
            if len(message.strip()) < 10:
                score = SCORES_PATHS.SCORE_UNKNOWN_SHORT_MSG
            return min(score, SCORES_PATHS.SCORE_UNKNOWN_CAP)

        return 0

    def estimate_size(self, message: str) -> int:
        return SCORES_PATHS.CHAT_ESTIMATE_SIZE

    def get_search_keywords(self, message: str) -> List[str]:
        return extract_search_keywords(message)

    def _is_video_query(self, message: str) -> Optional[str]:
        svc = self.video_service
        if svc.is_teaching(message):
            return MODES.VIDEO_QUERY_TEACH
        if extract_video_id(message):
            return MODES.VIDEO_QUERY_RUN
        if svc.has_pending() and is_continue(message):
            return MODES.VIDEO_QUERY_MORE
        if (
            detect_aspects(message)
            and svc.has_claims()
            and (svc.last_video_id or CMDS.VIDEO_KEYWORD in message)
        ):
            return MODES.VIDEO_QUERY_RUN
        return None

    async def handle(self, request: Any) -> Tuple[str, Any]:
        msg = request.message if hasattr(request, KEYS.MESSAGE) else str(request or "")
        state, current_signals = self._resolve_state_and_signals(request)

        workplace_command = resolve_workplace_command(msg)
        if workplace_command:
            command, user_input = workplace_command
            prompt = build_workplace_command_prompt(command, user_input)
            return RESP_TYPES.PROMPT, prompt

        # Mini-GPT コマンド（/minigpt / /minigpt_recover）
        if is_minigpt_request(msg):
            try:
                from .mini_gpt_bridge import (
                    run_mini_gpt_from_chat,
                    run_mini_gpt_recovery_test,
                )
            except ImportError:
                from api.services.handlers.ChatHandler.mini_gpt_bridge import (
                    run_mini_gpt_from_chat,
                    run_mini_gpt_recovery_test,
                )

            stripped = msg.strip()
            if stripped.startswith(CMDS.CMD_MINIGPT_RECOVER):
                followup = (
                    stripped[len(CMDS.CMD_MINIGPT_RECOVER) :].strip()
                    or CMDS.DEFAULT_MINIGPT_FOLLOWUP
                )
                reply = await asyncio.to_thread(
                    run_mini_gpt_recovery_test,
                    followup_question=followup,
                )
                return self._finalize_text(reply, "minigpt_recover", state, current_signals)

            clean_msg = stripped[len(CMDS.CMD_MINIGPT) :].strip() or CMDS.DEFAULT_MINIGPT_PROMPT
            reply = await asyncio.to_thread(run_mini_gpt_from_chat, clean_msg)
            return self._finalize_text(reply, "minigpt", state, current_signals)

        # URL -> QR / link_navigator（compat.py の _handle_text_url_to_qr 相当をそのまま返却）
        if is_qr_request(msg):
            qr_payload = handle_text_url_to_qr(msg)
            if qr_payload:
                return RESP_TYPES.LINK_NAVIGATOR, qr_payload

        # サブハンドラー委譲（GisHandler 等）
        for _, handler in self.sub_handlers:
            if await handler.can_handle(msg):
                return await handler.handle(msg)

        # YouTube 動画解析・学習
        kind = self._is_video_query(msg)
        if kind == MODES.VIDEO_QUERY_TEACH:
            taught = self.video_service.teach(msg) or "学習内容を読み取れませんでした。"
            return self._finalize_text(taught, "video_teach", state, current_signals)
        if kind == MODES.VIDEO_QUERY_MORE:
            return self._finalize_text(self.video_service.more(), "video_more", state, current_signals)
        if kind == MODES.VIDEO_QUERY_RUN:
            text = await asyncio.to_thread(self.video_service.run, msg)
            return self._finalize_text(text, "video_run", state, current_signals)

        # 自己防衛モード
        inspector = IntentInspector(msg)
        analysis = inspector.inspect()
        if analysis.get(KEYS.MODE) == MODES.MODE_SELF_DEFENSE:
            keywords = extract_search_keywords(msg)
            knowledge_str = self.explanation_formatter.search_local_knowledge_json_str(keywords)
            defense_prompt = (
                "あなたはシステム開発者を守る専属のリーガル＆メンタルアドバイザーAIです。\n"
                f"【システムナレッジ（JSON）】\n{knowledge_str}\n"
                "開発者の努力を肯定し、法的・客観的な視点から自衛手段を提案してください。"
            )
            return RESP_TYPES.PROMPT, defense_prompt

        # ジャンル絞り込み・1行カタログ・被りJSON呼び出し（explanation_formatter.py）
        if is_genre_or_catalog_query(msg):
            return self.explanation_formatter.build_genre_or_catalog_response(msg)

        # セキュリティ・マルウェア・仮想Ubuntuラボ（routing_rules.py + lab_simulator.py）
        if is_security_or_lab_topic(
            msg,
            is_continuation=self.explanation_formatter.is_continuation(msg),
            has_last_topic=(self.last_topic is not None),
        ):
            knowledge_map = self.explanation_formatter.resolve_knowledge_map(request)

            if is_defense_console_request(msg):
                return RESP_TYPES.MALWARE_DEFENSE, self._build_defense_widget_payload()

            if is_terminal_command(msg):
                lab_payload = self._execute_lab_command(msg, knowledge_map)
                return self._finalize_text(
                    lab_payload[KEYS.MESSAGE],
                    "lab_terminal",
                    state,
                    current_signals,
                    extra={KEYS.SIMULATION_STATE: lab_payload[KEYS.SIMULATION_STATE]},
                )

            explanation = self.explanation_formatter.format_explanation(msg, knowledge_map)
            return self._finalize_text(explanation, "security_lab", state, current_signals)

        # ロード済みナレッジがある場合の汎用日本語解説
        knowledge_map = self.explanation_formatter.resolve_knowledge_map(request)
        if knowledge_map:
            explanation = self.explanation_formatter.format_explanation(msg, knowledge_map)
            return self._finalize_text(explanation, "knowledge_explanation", state, current_signals)

        # 知識JSONがない場合 → 自作モデルへフォールバック、なければ案内
        world_knowledge = getattr(request, KEYS.WORLD_KNOWLEDGE, {})
        if not world_knowledge:
            try:
                try:
                    from .mini_gpt_bridge import run_mini_gpt_fallback
                except ImportError:
                    from api.services.handlers.ChatHandler.mini_gpt_bridge import (
                        run_mini_gpt_fallback,
                    )

                model_reply = await asyncio.to_thread(run_mini_gpt_fallback, msg)
                if model_reply:
                    fallback_msg = (
                        f"{model_reply}\n\n"
                        "*(※ 該当する知識JSONがなかったため、自作モデルで回答を生成しました)*"
                    )
                    return self._finalize_text(fallback_msg, "minigpt_fallback", state, current_signals)
            except Exception as exc:
                self._debug(f"[MiniGPT Fallback Error] {exc}")

            empty_msg = (
                "該当する知識データ（JSON）が見つかりませんでした。"
                "『セキュリティについて教えて』や『JSON一覧』のように話しかけてみてください✨"
            )
            if not msg.strip():
                return self.results.simple(empty_msg, "chat_empty", state)
            return self._finalize_text(empty_msg, "chat_no_knowledge", state, current_signals)

        lines = ["現在把握している「To」の内部ルールは以下の通りです：\n"]
        for k, v in world_knowledge.items():
            lines.append(f"### 📌 {k}\n  {v}\n")
        return self._finalize_text("\n".join(lines), "world_knowledge", state, current_signals)

    def _execute_lab_command(self, msg: str, knowledge_map: Dict[str, Any]) -> Dict[str, Any]:
        sim_json = next(
            (
                v
                for v in knowledge_map.values()
                if isinstance(v, dict) and v.get(KEYS.SIMULATION_STEPS)
            ),
            {},
        )
        sim_res = self.lab_simulator.execute_mock_command(msg, sim_json)
        state = sim_res[KEYS.SIMULATION_STATE]
        installed_str = ", ".join(state.get(KEYS.INSTALLED_PACKAGES, [])) or "なし"
        reply = (
            f"🖥️ **【仮想Ubuntuラボ（Step {state.get(KEYS.CURRENT_STEP, 1) - 1}）】**\n"
            f"```bash\n{sim_res['prompt']} {sim_res['command']}\n{sim_res['terminal_output']}\n```\n\n"
            f"📖 **解説**: {sim_res['explanation']}\n"
            f"🌱 **To_model**: 「{sim_res['to_model_note']}」\n"
            f"*(権限: `{state.get('role')}` | ネットワーク: `{state.get(KEYS.NETWORK_MODE)}` | 導入済み: `{installed_str}`)*"
        )
        return {KEYS.MESSAGE: reply, KEYS.BLOCKS: [], KEYS.SIMULATION_STATE: state}

    def _build_defense_widget_payload(self) -> Dict[str, Any]:
        export_fn = getattr(self.lab_simulator, "_export_state", None)
        lab_state = (
            export_fn()
            if callable(export_fn)
            else {
                "role": SCORES_PATHS.DEFENSE_DEFAULT_ROLE,
                KEYS.NETWORK_MODE: SCORES_PATHS.DEFENSE_DEFAULT_NETWORK,
            }
        )
        summary = "🛡️ **マルウェア解析 ＆ 防御コンソールを起動しました**"
        return {
            KEYS.TYPE: RESP_TYPES.MALWARE_DEFENSE,
            KEYS.RESPONSE_TYPE: RESP_TYPES.MALWARE_DEFENSE,
            KEYS.SOURCE: SCORES_PATHS.SOURCE_CHAT_HANDLER,
            KEYS.MESSAGE: summary,
            KEYS.DATA: {
                KEYS.SUMMARY: summary,
                KEYS.C2_IPS: ["192.168.1.100 (INetSim Dummy Sinkhole)"],
                KEYS.MITIGATION_RULES: [
                    "vmnet-adapter --set host-only",
                    "ifconfig ens33 192.168.1.100 netmask 255.255.255.0 up",
                ],
                KEYS.LAB_STATE: lab_state,
            },
        }
