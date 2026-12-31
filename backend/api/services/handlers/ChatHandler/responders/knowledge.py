# ai_app/app/responders/knowledge.py
"""AIアプリ専用 KnowledgeResponder（LLM + JSON Knowledge、ルール整形ロジック非同梱）。

新構成(ai_app/)へ移設する際は、下の相対import先のうち
knowledge_filter のみ shared_knowledge.knowledge_filter へ変更してください。
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

from ..knowledge_filter import split_knowledge
from ..result_builder import ResultBuilder
from ..turn_context import TurnContext
from .base import GenerateFn, HandlerResult, record_assistant

logger = logging.getLogger(__name__)

# ガードレール関数: 問題なしなら None または空文字、遮断・置換時はユーザー向け文言を返す
GuardFn = Callable[[str], Optional[str]]

# 任意のフォールバック整形コールバック（Chatbotアプリ連携などを外部から注入する用）
FallbackComposeFn = Callable[[str, str, List[Any], Any], Optional[str]]

_STALE_FALLBACK_ERROR = "local_llm_fallback_used"
_SAFE_STEM_RE = re.compile(r"[^A-Za-z0-9_\-\u3040-\u30ff\u4e00-\u9fff]+")

_DEFAULT_AI_UNAVAILABLE_MESSAGE = (
    "現在AI推論エンジンを利用できません。"
    "関連するKnowledgeは確認できましたが、推測による回答は行いません。"
    "時間をおいて再試行するか、チャットボットアプリをご利用ください。"
)


def _build_knowledge_ids(paths: Iterable[Any]) -> List[str]:
    """ファイルパスをフロントへそのまま返さず、安全なID（幹名＋短縮ハッシュ）へ変換する。"""
    ids: List[str] = []
    seen: set[str] = set()

    for raw in paths:
        cleaned = str(raw or "").strip()
        if not cleaned:
            continue
        filename = cleaned.replace("\\", "/").rsplit("/", 1)[-1]
        stem = Path(filename).stem or "knowledge"
        safe_stem = _SAFE_STEM_RE.sub("_", stem).strip("_")[:48] or "knowledge"
        digest = hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:8]
        kid = f"{safe_stem}-{digest}"
        if kid not in seen:
            seen.add(kid)
            ids.append(kid)

    return ids


class AIKnowledgeResponder:
    """AIアプリ専用：実Knowledgeを根拠にLLM応答を生成し、失敗時は安全に通知／委譲する。"""

    name = "knowledge"

    def __init__(
        self,
        results: ResultBuilder,
        generate: GenerateFn,
        llm_available: Callable[[], bool],
        debug: Optional[Callable[[str], None]] = None,
        *,
        fallback_generate: Optional[GenerateFn] = None,
        fallback_compose: Optional[FallbackComposeFn] = None,
        input_guard: Optional[GuardFn] = None,
        output_guard: Optional[GuardFn] = None,
        llm_timeout_sec: float = 30.0,
        expose_debug_paths: bool = False,
    ) -> None:
        """
        Args:
            generate: メインLLM呼び出し関数（内部HTTPクライアント側にもtimeout設定推奨）。
            llm_available: メインLLM疎通判定関数。
            fallback_generate: 任意のサブLLM関数（精度保証できるモデルのみ指定し、
                ネタ系・軽量モデルは根拠付き回答には渡さないこと）。
            fallback_compose: LLM失敗時に別実装（Chatbotアプリ等）へ整形を委譲する任意関数。
            input_guard: LLMへ渡す前にユーザー入力を検査する関数。
            output_guard: ユーザーへ返す前に応答文を検査する関数。
            llm_timeout_sec: 1回のLLM呼び出しに対する待機上限秒数。
            expose_debug_paths: True の場合のみ extra に knowledge_paths を残す。
        """
        self._results = results
        self._generate = generate
        self._llm_available = llm_available
        self._debug = debug or (lambda _msg: None)
        self._fallback_generate = fallback_generate
        self._fallback_compose = fallback_compose
        self._input_guard = input_guard
        self._output_guard = output_guard
        self._llm_timeout_sec = max(1.0, float(llm_timeout_sec))
        self._expose_debug_paths = expose_debug_paths

    def _run_guard(
        self,
        guard: Optional[GuardFn],
        text: str,
        stage: str,
    ) -> Optional[str]:
        """ガードレール実行（例外発生時はフェイルクローズで遮断）。"""
        if guard is None:
            return None
        try:
            verdict = guard(text)
            if verdict is None:
                return None
            cleaned = str(verdict).strip()
            return cleaned if cleaned else None
        except Exception as exc:
            logger.exception("Guardrail failed at %s", stage)
            self._debug(f"[{stage}] failed: {exc}")
            if stage == "input_guard":
                return "安全確認処理でエラーが発生したため、このリクエストは処理できません。"
            return "安全確認処理でエラーが発生したため、この応答は保留しました。"

    def _check_llm_available(self) -> bool:
        try:
            return bool(self._llm_available())
        except Exception as exc:
            logger.exception("llm_available check failed")
            self._debug(f"llm_available failed: {exc}")
            return False

    async def _safe_generate(
        self,
        fn: GenerateFn,
        *,
        label: str,
        user_message: str,
        analysis: Any,
        state: Any,
        summary: Any,
        knowledge_data: Any,
    ) -> tuple[Optional[str], Optional[str]]:
        """同期LLM呼び出しを別スレッド＋タイムアウト付きで安全に実行する。

        戻り値: (生成テキスト or None, 失敗理由コード or None)
        """
        try:
            raw = await asyncio.wait_for(
                asyncio.to_thread(
                    fn,
                    user_message=user_message,
                    analysis=analysis,
                    state=state,
                    summary=summary,
                    knowledge_data=knowledge_data,
                ),
                timeout=self._llm_timeout_sec,
            )
        except asyncio.TimeoutError:
            logger.warning("%s timed out after %.1fs", label, self._llm_timeout_sec)
            self._debug(f"{label} timeout ({self._llm_timeout_sec}s)")
            return None, f"{label}_timeout"
        except Exception as exc:
            logger.exception("%s failed", label)
            self._debug(f"{label} failed: {exc}")
            return None, f"{label}_error"

        if raw is None:
            return None, f"{label}_empty"
        text = str(raw).strip()
        if not text:
            return None, f"{label}_empty"
        return text, None

    def _try_fallback_compose(
        self,
        *,
        user_message: str,
        intent: str,
        knowledge: List[Any],
        state: Any,
    ) -> Optional[str]:
        if self._fallback_compose is None:
            return None
        try:
            composed = self._fallback_compose(user_message, intent, knowledge, state)
            if composed is None:
                return None
            cleaned = str(composed).strip()
            return cleaned if cleaned else None
        except Exception as exc:
            logger.exception("fallback_compose failed in AIKnowledgeResponder")
            self._debug(f"fallback_compose failed: {exc}")
            return None

    def _finalize(
        self,
        ctx: TurnContext,
        *,
        response: str,
        source: str,
        knowledge_ids: List[str],
        knowledge_count: int,
        raw_paths: List[str],
        fallback_used: bool = False,
        fallback_reason: Optional[str] = None,
        guardrail_triggered: bool = False,
    ) -> HandlerResult:
        state = ctx.state
        record_assistant(ctx, response, source)

        extra: Dict[str, Any] = dict(ctx.base_extra())
        if not self._expose_debug_paths:
            extra.pop("knowledge_paths", None)
        else:
            extra["knowledge_paths"] = raw_paths

        extra.update(
            {
                "engine": "ai",
                "fallback_used": fallback_used,
                "guardrail_triggered": guardrail_triggered,
                "knowledge_ids": knowledge_ids,
                "knowledge_count": knowledge_count,
            }
        )
        if fallback_reason:
            extra["fallback_reason"] = fallback_reason

        return self._results.finalize(
            message=response,
            source=source,
            state=state,
            current_signals=ctx.current_signals,
            extra=extra,
        )

    async def try_respond(self, ctx: TurnContext) -> Optional[HandlerResult]:
        state = ctx.state

        # ChatbotモードではAI推論を絶対に走らせない
        if not state.ai_enabled:
            return None

        if not ctx.loaded_knowledge:
            return None

        # system/knowledge_health 等の生成コンテキストを実 Knowledge から除外
        real_knowledge, _system_context = split_knowledge(ctx.loaded_knowledge)
        if not real_knowledge:
            return None

        # 過去に state.error へ残ったままのフォールバック印を掃除
        if (
            getattr(state, "error", None) == _STALE_FALLBACK_ERROR
            and hasattr(state, "clear_error")
        ):
            state.clear_error()

        raw_paths = list(getattr(ctx, "knowledge_paths", None) or [])
        knowledge_ids = _build_knowledge_ids(raw_paths)

        # 1. LLM 送信前の入力ガードレール検査
        input_blocked = self._run_guard(
            self._input_guard,
            ctx.resolved_message,
            "input_guard",
        )
        if input_blocked is not None:
            return self._finalize(
                ctx,
                response=input_blocked,
                source="ai_guardrail_blocked",
                knowledge_ids=knowledge_ids,
                knowledge_count=len(real_knowledge),
                raw_paths=raw_paths,
                guardrail_triggered=True,
            )

        # LLM に渡す Knowledge からも system/ 文脈を除外
        raw_llm_knowledge = getattr(ctx, "llm_knowledge", None)
        if isinstance(raw_llm_knowledge, (list, tuple)):
            filtered_llm, _ = split_knowledge(raw_llm_knowledge)
            knowledge_data: Any = filtered_llm or real_knowledge
        elif raw_llm_knowledge:
            knowledge_data = raw_llm_knowledge
        else:
            knowledge_data = real_knowledge

        response: Optional[str] = None
        source = "local_llm+knowledge"
        fallback_used = False
        fallback_reason: Optional[str] = None

        # 2. メインLLM（Ollama等）呼び出し
        if self._check_llm_available():
            response, fallback_reason = await self._safe_generate(
                self._generate,
                label="main_llm",
                user_message=ctx.resolved_message,
                analysis=ctx.analysis,
                state=state,
                summary=ctx.summary,
                knowledge_data=knowledge_data,
            )
        else:
            fallback_reason = "main_llm_unavailable"

        # 3. 任意のサブLLMフォールバック（明示的に設定された場合のみ）
        if not response and self._fallback_generate is not None:
            self._debug("Main LLM unavailable. Trying fallback LLM...")
            response, sub_reason = await self._safe_generate(
                self._fallback_generate,
                label="fallback_llm",
                user_message=ctx.resolved_message,
                analysis=ctx.analysis,
                state=state,
                summary=ctx.summary,
                knowledge_data=knowledge_data,
            )
            if response:
                source = "fallback_llm+knowledge"
                fallback_used = True
            else:
                fallback_reason = sub_reason or fallback_reason

        # 4. 応答できた場合は出力ガードレールを通して返却
        if response:
            guardrail_triggered = False
            output_blocked = self._run_guard(
                self._output_guard,
                response,
                "output_guard",
            )
            if output_blocked is not None:
                response = output_blocked
                source = "ai_guardrail_blocked"
                guardrail_triggered = True

            return self._finalize(
                ctx,
                response=response,
                source=source,
                knowledge_ids=knowledge_ids,
                knowledge_count=len(real_knowledge),
                raw_paths=raw_paths,
                fallback_used=fallback_used,
                fallback_reason=fallback_reason if fallback_used else None,
                guardrail_triggered=guardrail_triggered,
            )

        # 5. LLM 全滅時：state.error を永続汚染させず、単発フラグで委譲または停止通知
        fallback_used = True
        delegated = self._try_fallback_compose(
            user_message=ctx.resolved_message,
            intent=ctx.intent,
            knowledge=real_knowledge,
            state=state,
        )
        if delegated:
            guardrail_triggered = False
            output_blocked = self._run_guard(
                self._output_guard,
                delegated,
                "output_guard",
            )
            if output_blocked is not None:
                delegated = output_blocked
                source = "ai_guardrail_blocked"
                guardrail_triggered = True
            else:
                source = "fallback_chatbot"

            return self._finalize(
                ctx,
                response=delegated,
                source=source,
                knowledge_ids=knowledge_ids,
                knowledge_count=len(real_knowledge),
                raw_paths=raw_paths,
                fallback_used=True,
                fallback_reason=fallback_reason,
                guardrail_triggered=guardrail_triggered,
            )

        return self._finalize(
            ctx,
            response=_DEFAULT_AI_UNAVAILABLE_MESSAGE,
            source="ai_unavailable",
            knowledge_ids=knowledge_ids,
            knowledge_count=len(real_knowledge),
            raw_paths=raw_paths,
            fallback_used=True,
            fallback_reason=fallback_reason,
        )


# 既存コードの import KnowledgeResponder 互換エイリアス
KnowledgeResponder = AIKnowledgeResponder