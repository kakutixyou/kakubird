# api/services/handlers/ChatHandler/constants.py
"""ChatHandler の定数（外部依存なし）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import FrozenSet, Tuple

HANDLER_NAME = "ChatHandler"

CHATBOT_MODE = "chatbot"
AI_MODE = "ai"

DEFAULT_SCORE = 60

# 未使用（旧ChatHandlerから移植。不要なら削除可）
CASUAL_WORDS = (
    "こんにちは", "こんばんは", "おはよう", "ありがとう", "ありがと",
    "なるほど", "そうだね", "だよね", "確かに", "面白い", "すごい",
    "どう思う", "どうかな", "相談", "話したい",
)

# ------------------------------------------------------------
# AI / Chatbot モード切替
# ------------------------------------------------------------

AI_ENABLE_WORDS = (
    "aiモード", "aiモードにして", "aiを有効", "aiをオン",
    "生成aiを使う", "local llmを使う",
)

CHATBOT_ENABLE_WORDS = (
    "チャットボットモード", "chatbotモード", "jsonモード",
    "ルールベースモード", "aiを無効", "aiをオフ", "生成aiを使わない",
)

# ------------------------------------------------------------
# Project 会話
# 「アプリ相談中か」の判定語。Build開始判定とは別。
# ------------------------------------------------------------

PROJECT_WORDS = (
    "アプリ", "webアプリ", "ウェブアプリ", "プロジェクト",
    "react", "next.js", "nextjs", "html",
    "画面", "機能", "ページ", "データベース",
    "バックエンド", "フロントエンド",
)

# ------------------------------------------------------------
# Build Intent
# 「作りたい」= 要件相談 / 「作って」= Build命令
# ------------------------------------------------------------

PROJECT_BUILD_INTENTS = frozenset({
    "build_app", "build_project", "create_project", "generate_app",
    "generate_project", "start_build", "project_build",
    "implement_project",
})

# 単独でBuild命令になる（対象・文脈が語に含まれている）
BUILD_PHRASES_STRONG = (
    "じゃあ作って", "では作って", "それで作って", "これで作って",
    "この内容で作って", "この要件で作って", "この仕様で作って",
    "アプリを作って", "アプリを生成して",
    "プロジェクトを作って", "プロジェクトを生成して",
)

# 要件(Project Context)が溜まっている時だけBuild命令になる
BUILD_PHRASES_NEED_CONTEXT = (
    "実際に作って", "実装を始めて", "実装を開始して",
    "ビルドして", "buildして", "buildしてほしい",
    "コードを生成して",
)

# 「それだけ」を言った時だけBuild命令になる（要件が必要）
# 例: 「生成して」→ Build / 「要約を生成して」→ Build ではない
BUILD_PHRASES_BARE = (
    "生成して", "実装して", "作って",
)

# 説明・質問のための文はコマンドとして扱わない
INFORMATIONAL_MARKERS = (
    "とは", "って何", "って何？", "どうやって", "やり方", "方法",
    "違い", "について", "教えて", "説明", "なぜ", "なんで",
    "どういう", "どう違う",
)

# ------------------------------------------------------------
# finalize 時に error 状態を解除する source
# ※旧コードは "local_llm+knowledge" が漏れていたため追加
# ------------------------------------------------------------

ERROR_CLEARING_SOURCES = (
    "json", "rule", "project_rule", "local_llm", "local_llm+knowledge",
)

# ------------------------------------------------------------
# calculate_score 用（IntentInspector の mode 名と揃えること）
# ------------------------------------------------------------

# 他ハンドラーが担当するモード → ChatHandler は 0 点
DELEGATED_MODES = frozenset({
    "project_build", "app_generation", "code_analysis",
    "script_extraction", "math_calculation",
    "project_builder",   # mode_rule.py の ProjectBuilderModeRule が出す名前
})

# アプリ関連の発話（「アプリ」等の語で発火する）。
# project_builder_policy="chat" のとき ChatHandler が要件相談として引き受ける
PROJECT_CONSULT_MODES = frozenset({"project_builder"})

PROJECT_BUILDER_POLICIES = ("delegate", "chat")
PROJECT_CONSULT_SCORE = 80

# ChatHandler が担当するモード
CHAT_MODES = frozenset({
    "chat", "casual_chat", "general_chat", "greeting", "thanks",
})

MODE_CHANGE_INTENTS = frozenset({
    "ai_mode_enable", "chatbot_mode_enable", "mode_change",
})


@dataclass(frozen=True)
class ResponseTypeIds:
    TEXT: str = "text"
    PROMPT: str = "prompt"
    LINK_NAVIGATOR: str = "link_navigator"
    MALWARE_DEFENSE: str = "malware_defense"
    MULTI_SELECT: str = "multi_select"
    GITHUB_SEARCH: str = "github_search"
    IMAGE: str = "image"
    VSCODE: str = "vscode"
    VIDEO_CURATOR: str = "video_curator"
    TO_MODEL_STUDIO: str = "to_model_studio"
    EXPERIENCE_MEMO: str = "experience_memo"
    MATH: str = "math"
    GIS_STUDIO: str = "gis_studio"
    ROUTE_ADVISOR: str = "route_advisor"
    ROUTE_STUDY_DASHBOARD: str = "route_study_dashboard"
    TEST_RUNNER: str = "test_runner"
    UI_CODE: str = "ui_code"
    PROJECT_BUILD: str = "project_build"
    FOLDER_STRUCTURE: str = "folder_structure"
    STRUCTURE_DIFF: str = "structure_diff"
    RECONSTRUCTION_PLAN: str = "reconstruction_plan"
    SIXYUMIRATION: str = "sixyumiration"


@dataclass(frozen=True)
class ModeAndIntentIds:
    MODE_SELF_DEFENSE: str = "self_defense"
    MODE_SYSTEM_INQUIRY: str = "system_inquiry"
    MODE_UNKNOWN: str = "unknown"
    INTENT_KNOWLEDGE_QUESTION: str = "knowledge_question"
    MODE_TRACEBACK_REPAIR: str = "traceback_repair"
    MODE_CODE_ANALYSIS: str = "code_analysis"
    MODE_APP_DEVELOPMENT: str = "app_development"
    MODE_TASK_BUILD: str = "task_build"
    MODE_WRITE_WORKSPACE: str = "write_workspace"
    MODE_VSCODE_ACTION: str = "vscode_action"
    MODE_PARTIAL_PATCH: str = "partial_patch"
    MODE_LAUNCH: str = "launch"
    SIGNAL_MODE_VSCODE: str = "vscode"
    SIGNAL_MODE_VSCODE_ASSISTANT: str = "vscode_assistant"
    ANALYSIS_MODE_VSCODE_TOOL: str = "vscode_tool"
    ANALYSIS_MODE_VSCODE_TASK: str = "vscode_task"
    VSCODE_ACTION_ROLLBACK: str = "vscode_rollback"
    VIDEO_QUERY_TEACH: str = "teach"
    VIDEO_QUERY_RUN: str = "run"
    VIDEO_QUERY_MORE: str = "more"


@dataclass(frozen=True)
class CommandAndTriggerIds:
    CMD_MINIGPT: str = "/minigpt"
    CMD_MINIGPT_RECOVER: str = "/minigpt_recover"
    DEFAULT_MINIGPT_PROMPT: str = "Aと3000回言って"
    DEFAULT_MINIGPT_FOLLOWUP: str = "推論のコツは？"
    URL_SCHEMES: Tuple[str, ...] = ("http://", "https://")
    QR_KEYWORDS: Tuple[str, ...] = ("qr", "ｑｒ")
    QR_FILL_COLOR: str = "#0f172a"
    QR_BACK_COLOR: str = "#ffffff"
    QR_ENGINE_OFFLINE: str = "qrcode_offline"
    QR_ENGINE_UNAVAILABLE: str = "unavailable"
    VIDEO_KEYWORD: str = "動画"


@dataclass(frozen=True)
class ScoreAndPathIds:
    SOURCE_CHAT_HANDLER: str = "ChatHandler"
    DEFENSE_DEFAULT_ROLE: str = "analyst"
    DEFENSE_DEFAULT_NETWORK: str = "Host-Only"
    SCORE_MINIGPT: int = 120
    SCORE_PLAY_MODE: int = 119
    SCORE_BLACKJACK_COMMAND: int = 118
    SCORE_SUGOROKU_COMMAND: int = 117
    SCORE_WORKPLACE_COMMAND: int = 115
    SCORE_QR: int = 110
    SCORE_GIS_HANDLER: int = 105
    SCORE_HIGH_RULE: int = 100
    SCORE_DEFAULT_SYSTEM_INQUIRY: int = 80
    SCORE_DEFAULT_KNOWLEDGE: int = 75
    SCORE_UNKNOWN_ACTIVE_CTX: int = 45
    SCORE_UNKNOWN_DEFAULT: int = 60
    SCORE_UNKNOWN_SHORT_MSG: int = 70
    SCORE_UNKNOWN_CAP: int = 85
    CHAT_ESTIMATE_SIZE: int = 500
    CHAT_KNOWLEDGE_REL_PARTS: Tuple[str, ...] = ("plugins", "project_builder", "knowledge")
    VIDEO_CLAIM_DIR: str = "Video/Claim"


@dataclass(frozen=True)
class PayloadKeyIds:
    TYPE: str = "type"
    RESPONSE_TYPE: str = "response_type"
    MODE: str = "mode"
    INTENT: str = "intent"
    SIGNALS: str = "signals"
    SCORE: str = "score"
    INTENT_SCORE: str = "intent_score"
    ACTIVE_CONTEXT: str = "active_context"
    MESSAGE: str = "message"
    BLOCKS: str = "blocks"
    DATA: str = "data"
    SOURCE: str = "source"
    TITLE: str = "title"
    WORLD_KNOWLEDGE: str = "world_knowledge"
    SIMULATION_STEPS: str = "simulation_steps"
    SIMULATION_STATE: str = "simulation_state"
    CURRENT_STEP: str = "current_step"
    INSTALLED_PACKAGES: str = "installed_packages"
    NETWORK_MODE: str = "network_mode"
    SUMMARY: str = "summary"
    C2_IPS: str = "c2_ips"
    MITIGATION_RULES: str = "mitigation_rules"
    LAB_STATE: str = "lab_state"
    URL: str = "url"
    URLS: str = "urls"
    HOST: str = "host"
    QR_DATA_URL: str = "qr_data_url"
    QR_ENGINE: str = "qr_engine"
    ITEMS: str = "items"


RESP_TYPES = ResponseTypeIds()
MODES = ModeAndIntentIds()
CMDS = CommandAndTriggerIds()
SCORES_PATHS = ScoreAndPathIds()
KEYS = PayloadKeyIds()

PASSTHROUGH_WIDGET_TYPES: FrozenSet[str] = frozenset({
    RESP_TYPES.MALWARE_DEFENSE,
    RESP_TYPES.LINK_NAVIGATOR,
    RESP_TYPES.VIDEO_CURATOR,
    RESP_TYPES.TO_MODEL_STUDIO,
    RESP_TYPES.EXPERIENCE_MEMO,
    RESP_TYPES.GITHUB_SEARCH,
    RESP_TYPES.VSCODE,
    RESP_TYPES.MATH,
    RESP_TYPES.IMAGE,
    RESP_TYPES.GIS_STUDIO,
    RESP_TYPES.ROUTE_ADVISOR,
    RESP_TYPES.ROUTE_STUDY_DASHBOARD,
    RESP_TYPES.TEST_RUNNER,
    RESP_TYPES.PROJECT_BUILD,
    RESP_TYPES.FOLDER_STRUCTURE,
    RESP_TYPES.STRUCTURE_DIFF,
    RESP_TYPES.RECONSTRUCTION_PLAN,
    RESP_TYPES.SIXYUMIRATION,
})