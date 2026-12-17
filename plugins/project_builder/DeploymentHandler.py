# api/services/handlers/DeploymentHandler.py
from __future__ import annotations

import asyncio
import inspect
import logging
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from api.services.handlers.base_handler import BaseHandler
from api.services.ProjectStructureService import ProjectStructureService
from api.services.inspectors.IntentInSpector import IntentInspector

from engine.KnowledgeRouter import KnowledgeRouter
from engine.KnowledgeSearchEngine import KnowledgeSearchEngine
from engine.orchestrator.knowledge_orchestra import KnowledgeOrchestra

try:
    from api.services.llm.LocalLLMEngine import LocalLLMEngine
except ImportError:
    from project_generation.llm.LocalLLMEngine import LocalLLMEngine  # type: ignore

try:
    from api.services.llm.ChatPromptBuilder import PromptBuilder as LLMPlanningPromptBuilder
except ImportError:
    try:
        from project_generation.llm.ChatPromptBuilder import PromptBuilder as LLMPlanningPromptBuilder  # type: ignore
    except ImportError:
        LLMPlanningPromptBuilder = None  # type: ignore

from project_generation.RequirementAnalyzer import RequirementAnalyzer
from project_generation.ProjectPlanner import ProjectPlanner
from project_generation.FileGenerator import FileGenerator
from project_generation.ProjectBuildService import ProjectBuildService


logger = logging.getLogger(__name__)


DEPLOYMENT_COMMANDS = {
    "/deploy",
    "/deployment",
    "/project",
    "/skeleton",
    "/build",
    "/app",
}

_KNOWLEDGE_ONLY_MODES = {"deployment", "hosting"}
_GENERATION_MODES = {"project_generation", "app_generation", "build_project"}

_GENERATION_KEYWORDS = (
    "アプリを作",
    "アプリを創",
    "アプリ開発",
    "アプリ生成",
    "システムを作",
    "ツールを作",
    "webアプリ",
    "プロジェクト生成",
    "プロジェクトを作",
    "サイトを作",
    "画面を作",
)


class DeploymentHandler(BaseHandler):
    """
    DeploymentHandler（アプリ生成・プロジェクト骨格・デプロイ知識の統合ハンドラー）

    役割
    ------------------------------------------------------------
    1. ChatOrchestrator から渡される request（intent_analysis, current_signals,
       loaded_knowledge）または単体メッセージを受け取る。
    2. 要求の種類に応じて以下の3パイプラインへ安全に振り分ける:
       - project_structure : ツリー図からのディレクトリ・空ファイル一括生成
       - project_generation: RequirementAnalyzer + Knowledge + LLM による
                             フルアプリ生成（BuildPlan → 生成 → 検証 → 修復 → ZIP）
       - deployment/hosting: KnowledgeRouter → KnowledgeSearchEngine →
                             KnowledgeOrchestra によるデプロイ支援
    """

    def __init__(
        self,
        knowledge_dirs: Sequence[str | Path],
        manager_base_dir: str | Path = ".",
        manager_target_dirs: Optional[Sequence[str]] = None,
        threshold: int = 1,
        top_k: int | None = 8,
        cache_enabled: bool = True,
        llm_engine: Optional[Any] = None,
        output_root: str | Path = "generated_projects",
        zip_output_root: str | Path = "generated_zips",
        enable_debug: bool = True,
    ) -> None:
        super().__init__()

        self.knowledge_dirs: list[str] = [
            str(Path(path).resolve()) for path in knowledge_dirs
        ]
        if not self.knowledge_dirs:
            raise ValueError("knowledge_dirs is empty")

        self.manager_base_dir = Path(manager_base_dir).resolve()
        self.manager_target_dirs: list[str] = (
            list(manager_target_dirs) if manager_target_dirs is not None else []
        )
        self.enable_debug = bool(enable_debug)

        # ----------------------------------------------------
        # 1. Knowledge & Structure Services
        # ----------------------------------------------------
        self.router = KnowledgeRouter(
            knowledge_dir=self.knowledge_dirs[0],
            threshold=threshold,
            top_k=top_k,
        )
        self.search_engine = KnowledgeSearchEngine(
            knowledge_dirs=self.knowledge_dirs,
            cache_enabled=cache_enabled,
            manager_base_dir=str(self.manager_base_dir),
            manager_target_dirs=self.manager_target_dirs,
            default_limit=5,
        )
        self.knowledge_orchestra = KnowledgeOrchestra(
            base_dir=str(self.manager_base_dir)
        )
        self.project_structure_service = ProjectStructureService()

        # ----------------------------------------------------
        # 2. LLM & App Generation Pipeline
        # ----------------------------------------------------
        self.llm_engine = llm_engine if llm_engine is not None else self._init_default_llm()
        self.planning_prompt_builder = (
            LLMPlanningPromptBuilder() if LLMPlanningPromptBuilder is not None else None
        )
        self.requirement_analyzer = RequirementAnalyzer()

        self.project_planner = ProjectPlanner(
            llm_engine=self.llm_engine,
            prompt_builder=self.planning_prompt_builder,
            enable_debug=self.enable_debug,
        )
        self.file_generator = FileGenerator(
            llm_engine=self.llm_engine,
            enable_debug=self.enable_debug,
            # package.json / vite.config 等の壊れやすい設定ファイルは固定しつつ、
            # 各機能コンポーネント・ロジックは LLM に自由生成させる
            prefer_deterministic_templates=True,
        )
        self.build_service = ProjectBuildService(
            llm_engine=self.llm_engine,
            output_root=str(Path(output_root).resolve()),
            zip_output_root=str(Path(zip_output_root).resolve()),
            enable_repair=True,
            max_repair_iterations=3,
            enable_debug=self.enable_debug,
            project_planner=self.project_planner,
            file_generator=self.file_generator,
        )

        self.last_intent: Dict[str, Any] = {}

    def _init_default_llm(self) -> Optional[Any]:
        """共有LLMが渡されなかった場合のみ、project_root基準でLocalLLMEngineを初期化する。"""
        try:
            candidate_models = [
                self.manager_base_dir / "models" / "chat.gguf",
                self.manager_base_dir / "backend" / "models" / "chat.gguf",
                Path("models/chat.gguf").resolve(),
            ]
            model_path = next(
                (str(p) for p in candidate_models if p.is_file()),
                "models/chat.gguf",
            )
            from api.services.llm.LLMConfig import LLMConfig

            cfg = LLMConfig(model_path=model_path)
            return LocalLLMEngine(config=cfg)
        except Exception as exc:
            logger.warning("LocalLLMEngine のデフォルト初期化に失敗しました: %s", exc)
            return None

    # ========================================================
    # Request / Message Extraction Utilities
    # ========================================================

    def _get_text(self, message_or_request: Any) -> str:
        """ChatRequest / dict / str からユーザー入力テキストを安全に取り出す。"""
        if isinstance(message_or_request, str):
            return message_or_request

        if isinstance(message_or_request, Mapping):
            return str(
                message_or_request.get(
                    "message",
                    message_or_request.get(
                        "text",
                        message_or_request.get("content", ""),
                    ),
                )
            )

        for attr in ("message", "text", "content", "body"):
            if hasattr(message_or_request, attr):
                val = getattr(message_or_request, attr)
                if val is not None:
                    return str(val)

        return str(message_or_request or "")

    def _get_intent(self, message_or_request: Any, text: str) -> Dict[str, Any]:
        """ChatOrchestrator がすでに解析済みの intent_analysis があれば再利用し、なければ解析する。"""
        existing = None
        if isinstance(message_or_request, Mapping):
            existing = message_or_request.get("intent_analysis")
        else:
            existing = getattr(message_or_request, "intent_analysis", None)

        if isinstance(existing, dict) and existing:
            self.last_intent = existing
            return existing

        try:
            result = IntentInspector(text).inspect()
            if isinstance(result, dict):
                self.last_intent = result
                return result
        except Exception as exc:
            logger.warning("IntentInspector failed: %s", exc)

        return {}

    def _get_loaded_knowledge(self, message_or_request: Any) -> List[Dict[str, Any]]:
        """ChatOrchestrator が添付した loaded_knowledge からシステムメタ以外の知識を抽出する。"""
        raw = None
        if isinstance(message_or_request, Mapping):
            raw = message_or_request.get("loaded_knowledge")
        else:
            raw = getattr(message_or_request, "loaded_knowledge", None)

        if not isinstance(raw, list):
            return []

        usable: List[Dict[str, Any]] = []
        for item in raw:
            if not isinstance(item, Mapping):
                continue
            item_id = str(item.get("id") or "")
            if item_id.startswith("system/"):
                continue
            usable.append(dict(item))
        return usable

    def _get_signals(self, message_or_request: Any) -> Dict[str, Any]:
        if isinstance(message_or_request, Mapping):
            sig = message_or_request.get("current_signals")
        else:
            sig = getattr(message_or_request, "current_signals", None)
        return dict(sig) if isinstance(sig, Mapping) else {}

    # ========================================================
    # Intent Classification Helpers
    # ========================================================

    def _is_project_structure(self, text: str, intent: Dict[str, Any]) -> bool:
        if intent.get("mode") == "project_structure":
            return True
        return self.project_structure_service.looks_like_tree_structure(text)

    def _is_project_generation(self, text: str, intent: Dict[str, Any]) -> bool:
        mode = str(intent.get("mode") or "").lower()
        intent_name = str(intent.get("intent") or "").lower()

        if mode in _GENERATION_MODES or intent_name in _GENERATION_MODES:
            return True

        lower = text.lower().strip()
        if any(cmd in lower for cmd in ("/build", "/app")):
            return True

        return any(kw in lower for kw in _GENERATION_KEYWORDS)

    # ========================================================
    # BaseHandler Interface (estimate_size / can_handle / calculate_score)
    # ========================================================

    def estimate_size(self, message: Any) -> int:
        text = self._get_text(message)
        base_size = 3500
        if len(text) > 1000:
            base_size += 3000
        if len(text) > 5000:
            base_size += 5000
        return base_size

    async def can_handle(self, message: Any) -> bool:
        text = self._get_text(message)
        lower = text.lower().strip()

        if any(command in lower for command in DEPLOYMENT_COMMANDS):
            return True

        intent = self._get_intent(message, text)

        if self._is_project_structure(text, intent):
            return True

        if self._is_project_generation(text, intent):
            return True

        if intent.get("forced_handler") in {"DeploymentHandler", "ProjectBuilderHandler"}:
            return True

        if intent.get("mode") in (_KNOWLEDGE_ONLY_MODES | _GENERATION_MODES):
            return True

        if intent.get("deployment_surface") or intent.get("deployment_theme"):
            return True

        metrics = intent.get("deployment_metrics")
        if isinstance(metrics, dict) and metrics:
            return True

        return False

    async def calculate_score(
        self, message: Any, signals: Optional[dict] = None
    ) -> int:
        text = self._get_text(message)
        lower = text.lower().strip()
        intent = self._get_intent(message, text)

        # 1. ツリー構造からの空箱生成
        if intent.get("mode") == "project_structure":
            return 100
        if self.project_structure_service.looks_like_tree_structure(text):
            return 98

        # 2. forced_handler 判定
        forced_handler = intent.get("forced_handler")
        if forced_handler and forced_handler not in {"DeploymentHandler", "ProjectBuilderHandler"}:
            return 0
        if forced_handler in {"DeploymentHandler", "ProjectBuilderHandler"}:
            return 100

        # 3. アプリ自動生成リクエスト
        if self._is_project_generation(text, intent):
            return 96

        # 4. 明示コマンド
        if any(command in lower for command in DEPLOYMENT_COMMANDS):
            return 100

        # 5. デプロイ・ホスティング知識検索
        if intent.get("mode") in _KNOWLEDGE_ONLY_MODES:
            score = intent.get("score", 90)
            try:
                return min(max(int(score), 80), 100)
            except Exception:
                return 90

        if intent.get("deployment_surface"):
            return 85
        if intent.get("deployment_theme"):
            return 80

        return 0

    # ========================================================
    # Route A: App Generation Pipeline (LLM + Knowledge + Validation)
    # ========================================================

    def _build_project_context(
        self,
        text: str,
        intent: Dict[str, Any],
        loaded_knowledge: List[Dict[str, Any]],
        signals: Dict[str, Any],
    ) -> Dict[str, Any]:
        """毎回新鮮な要件コンテキストを構築し、Knowledgeと意図を注入する。"""
        # 前回のアプリ生成の残骸が混ざらないよう、新規の context から解析する
        context = self.requirement_analyzer.analyze(text, existing_context=None)

        # IntentInspector が抽出した補足情報があればマージ
        if intent.get("framework") and not context.get("framework"):
            context["framework"] = intent["framework"]
        if intent.get("project_name") and context.get("project_name") in (None, "generated-app", "custom-domain-studio"):
            context["project_name"] = intent["project_name"]

        # 毎回同じアプリにならないよう、明示指定がない限り architecture トレースを無効化
        context.pop("architecture", None)

        # ChatOrchestrator が検索したプラグイン知識を要約して要件へ注入
        if loaded_knowledge:
            knowledge_summaries = []
            for item in loaded_knowledge[:4]:
                title = item.get("title") or item.get("name") or item.get("id") or "Knowledge"
                desc = item.get("description") or ""
                content_preview = str(item.get("content") or "")[:1500]
                knowledge_summaries.append(
                    {
                        "title": title,
                        "description": desc,
                        "reference": content_preview,
                    }
                )
            context["knowledge_references"] = knowledge_summaries
            context.setdefault("raw_requirements", []).append(
                f"参照ナレッジ({len(knowledge_summaries)}件)の仕様・データをアプリ設計に反映すること"
            )

        # 過去のユーザー嗜好シグナルがあれば軽量に反映
        profile = signals.get("project_profile")
        if isinstance(profile, Mapping) and profile.get("tech_stack"):
            context["preferred_tech_stack"] = list(profile["tech_stack"])

        return context

    async def _handle_project_generation(
        self,
        text: str,
        intent: Dict[str, Any],
        loaded_knowledge: List[Dict[str, Any]],
        signals: Dict[str, Any],
    ) -> Tuple[str, Any]:
        """ProjectBuildService を非同期スレッドで実行し、ProjectBuildBlock 形式で返す。"""
        llm_available = False
        if self.llm_engine is not None:
            avail = getattr(self.llm_engine, "is_available", False)
            llm_available = bool(avail() if callable(avail) else avail)

        if not llm_available:
            logger.warning(
                "⚠️ [DeploymentHandler] LocalLLMEngine が利用不可のため、"
                "決定論的テンプレートフォールバックで生成します。"
            )

        project_context = self._build_project_context(
            text=text,
            intent=intent,
            loaded_knowledge=loaded_knowledge,
            signals=signals,
        )

        # 同期の LLM 推論・ファイル I/O でイベントループを止めないよう to_thread で実行
        build_result = await asyncio.to_thread(
            self.build_service.build,
            project_context=project_context,
            use_ai=llm_available,
            clean_existing=True,
        )
        result_dict = build_result.to_dict()

        planning_source = (
            (result_dict.get("plan") or {})
            .get("metadata", {})
            .get("planning_source", "unknown")
        )
        llm_file_count = sum(
            1
            for item in result_dict.get("generation", [])
            if item.get("source") == "llm"
        )
        logger.info(
            "🏗️ [DeploymentHandler] ビルド完了: project=%s status=%s planning_source=%s llm_files=%d/%d",
            result_dict.get("project_name"),
            result_dict.get("status"),
            planning_source,
            llm_file_count,
            len(result_dict.get("generation", [])),
        )

        summary_message = (
            f"{result_dict.get('message', 'プロジェクトを生成しました。')}\n"
            f"・設計方式: `{planning_source}` / LLM生成ファイル数: `{llm_file_count}`件"
        )
        if not llm_available:
            summary_message += (
                "\n⚠️ ローカルLLMモデルが未検出のため、標準テンプレート構成で生成しました。"
            )

        return "ui_code", {
            "message": summary_message,
            "intent": intent,
            "signals": signals,
            "blocks": [
                {
                    "type": "ProjectBuildBlock",
                    "props": result_dict,
                }
            ],
        }

    # ========================================================
    # Route B: Deployment Knowledge Search
    # ========================================================

    def _build_router_signals(self, intent: Dict[str, Any]) -> Dict[str, Any]:
        signals: Dict[str, Any] = {"domain": "deployment"}
        keys = (
            "mode",
            "actions",
            "targets",
            "target_categories",
            "deployment_metrics",
            "deployment_surface",
            "deployment_theme",
            "detected_language",
        )
        for key in keys:
            value = intent.get(key)
            if value not in (None, "", [], {}):
                signals[key] = value

        active_context = intent.get("deployment_theme") or intent.get("deployment_surface")
        if active_context:
            signals["active_context"] = active_context
        return signals

    async def _handle_deployment_knowledge(
        self, text: str, intent: Dict[str, Any]
    ) -> Tuple[str, Any]:
        signals = self._build_router_signals(intent)

        route_result = self.router.route(text, signals=signals)
        file_paths = getattr(route_result, "file_paths", None) or []

        if not file_paths:
            return "text", {
                "message": "デプロイ関連のKnowledge候補を見つけられませんでした。",
                "signals": signals,
                "blocks": [],
            }

        prompt = self.search_engine.search(
            message=text,
            file_paths=file_paths,
            use_manager_prefilter=True,
            manager_force_rebuild=False,
            limit=5,
        )

        blocked, guard_message = self.knowledge_orchestra.guard_before_finalize(
            relative_dir_path="analyzed_results",
            force_rebuild=False,
            latest_only=True,
        )
        if blocked:
            return "text", {
                "message": str(guard_message),
                "signals": signals,
                "blocks": [],
            }

        return "ui_code", {
            "message": str(prompt),
            "intent": intent,
            "signals": signals,
            "blocks": [
                {
                    "type": "DeploymentAnalysisBlock",
                    "props": {
                        "handler": "DeploymentHandler",
                        "mode": intent.get("mode"),
                        "deploymentSurface": intent.get("deployment_surface"),
                        "deploymentTheme": intent.get("deployment_theme"),
                        "fileCount": len(file_paths),
                        "files": [str(path) for path in file_paths],
                    },
                }
            ],
        }

    # ========================================================
    # Main Entrypoint
    # ========================================================

    async def handle(self, message: Any) -> Tuple[str, Any]:
        """
        ChatOrchestrator からの ChatRequest または単体メッセージを受け取り、
        適切な生成・構築パイプラインを実行して ('text' | 'ui_code', payload) を返す。
        """
        text = self._get_text(message)
        logger.info("🚀 DeploymentHandler: %s", text[:120])

        try:
            intent = self._get_intent(message, text)
            loaded_knowledge = self._get_loaded_knowledge(message)
            signals = self._get_signals(message)

            # 1. ツリー構造からの空箱生成
            if self._is_project_structure(text, intent):
                logger.info("📦 Project structure mode")
                raw = await self.project_structure_service.handle(text)
                if isinstance(raw, tuple) and len(raw) == 2:
                    return raw
                return "text", {"message": str(raw), "blocks": []}

            # 2. フルアプリ自動生成（LLM + Knowledge + Validation + Repair + ZIP）
            if self._is_project_generation(text, intent):
                logger.info("🏗️ Project generation mode")
                return await self._handle_project_generation(
                    text=text,
                    intent=intent,
                    loaded_knowledge=loaded_knowledge,
                    signals=signals,
                )

            # 3. デプロイ・ホスティング知識検索
            return await self._handle_deployment_knowledge(text, intent)

        except Exception as exc:
            logger.exception("DeploymentHandler error")
            return "text", {
                "message": f"DeploymentHandler error: {exc}",
                "blocks": [],
            }
