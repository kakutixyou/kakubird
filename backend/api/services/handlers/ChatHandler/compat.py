# api/services/handlers/ChatHandler/compat.py
"""新旧 Handler / Service の呼び出し互換とレスポンス正規化を担うアダプター層。

- IntentInspector: 「入力文の意味・意図」を解析する
- Handler: 「ドメインごとの処理」を実行する
- compat.py: 「シグネチャ違い・同期/非同期・戻り値形式のブレ」を吸収して統一レスポンスへ変換する
"""

from __future__ import annotations

import base64
import inspect
import io
import re
from dataclasses import asdict, dataclass, is_dataclass
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Tuple
from urllib.parse import urlparse


def accepts_kwarg(func: Any, name: str) -> bool:
    """func がキーワード引数 name を受け取れるか。判定不能なら True。"""
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return True

    param = params.get(name)
    if param is not None and param.kind in (
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
        inspect.Parameter.KEYWORD_ONLY,
    ):
        return True

    return any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
    )


def accepts_positional_arg(func: Any, index: int = 0) -> bool:
    """func が index 番目の位置引数を受け取れるか。"""
    try:
        params = list(inspect.signature(func).parameters.values())
    except (TypeError, ValueError):
        return True

    if any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in params):
        return True

    positional = [
        p
        for p in params
        if p.kind
        in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
        )
    ]
    return len(positional) > index


def filter_supported_kwargs(func: Any, kwargs: Mapping[str, Any]) -> Dict[str, Any]:
    """func が受け取れるキーワード引数だけを抽出する。"""
    try:
        params = inspect.signature(func).parameters
    except (TypeError, ValueError):
        return dict(kwargs)

    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return dict(kwargs)

    return {
        key: value
        for key, value in kwargs.items()
        if key in params
        and params[key].kind
        in (
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.KEYWORD_ONLY,
        )
    }


async def invoke_compatible(
    func: Any,
    *args: Any,
    **kwargs: Any,
) -> Any:
    """同期/非同期・引数の過不足を吸収して関数を安全に呼び出す。

    内部で発生した本物の TypeError は握りつぶさずそのまま送出する。
    """
    filtered_kwargs = filter_supported_kwargs(func, kwargs)

    # 位置引数が受け取れない関数（キーワード専用など）への配慮
    call_args = args
    if args and not accepts_positional_arg(func, len(args) - 1):
        call_args = ()

    result = func(*call_args, **filtered_kwargs)
    if inspect.isawaitable(result):
        return await result
    return result


async def invoke_handler(
    handler: Any,
    message: Any,
    *,
    intent: Optional[Dict[str, Any]] = None,
    signals: Optional[Dict[str, Any]] = None,
    context: Optional[Dict[str, Any]] = None,
    mode: Optional[str] = None,
) -> Tuple[str, Any]:
    """任意の Handler の handle() を呼び出し、必ず (type, payload) の2値タプルで返す。"""
    handle_fn = getattr(handler, "handle", None)
    if not callable(handle_fn):
        raise AttributeError(f"{type(handler).__name__} に呼び出し可能な handle() がありません。")

    extra_kwargs = {
        "intent": intent or {},
        "signals": signals or {},
        "context": context or {},
        "mode": mode,
    }
    # None のキーワードは渡さない（デフォルト引数を活かすため）
    clean_kwargs = {k: v for k, v in extra_kwargs.items() if v is not None}

    raw_result = await invoke_compatible(handle_fn, message, **clean_kwargs)
    return normalize_handler_response(
        raw_result,
        handler_name=type(handler).__name__,
        intent=intent,
        signals=signals,
    )


# =====================================================================
# 識別コード・ウィジェット定義
# =====================================================================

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

# そのまま payload を通すカスタムウィジェット種別（malware_defense / link_navigator を明示包含）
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


def _prepare_passthrough_payload(
    payload: Mapping[str, Any],
    *,
    widget_type: str,
    intent: Optional[Dict[str, Any]] = None,
    signals: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """malware_defense / link_navigator 等のペイロードを保持しつつ必要なメタ情報を補完する。"""
    data = dict(payload)
    data.setdefault(KEYS.TYPE, widget_type)
    data.setdefault(KEYS.RESPONSE_TYPE, widget_type)

    if KEYS.MESSAGE not in data:
        fallback_msg = data.get(KEYS.SUMMARY) or data.get(KEYS.TITLE)
        if isinstance(fallback_msg, str) and fallback_msg:
            data[KEYS.MESSAGE] = fallback_msg

    if intent is not None:
        data.setdefault(KEYS.INTENT, intent)
    if signals is not None:
        data.setdefault(KEYS.SIGNALS, signals)
    return data


def normalize_handler_response(
    raw: Any,
    *,
    handler_name: str = "Handler",
    intent: Optional[Dict[str, Any]] = None,
    signals: Optional[Dict[str, Any]] = None,
) -> Tuple[str, Any]:
    """Handler や Service の多様な戻り値を統一タプル (type, payload) に正規化する。

    malware_defense や link_navigator などのウィジェットペイロードは構造を崩さずそのまま通す。
    """
    # 1. すでに (resp_type, payload) のタプル・リスト形式の場合
    if isinstance(raw, (tuple, list)) and len(raw) == 2 and isinstance(raw[0], str):
        resp_type, payload = raw[0], raw[1]
        if isinstance(payload, Mapping):
            normalized_payload = dict(payload)
            if resp_type == RESP_TYPES.UI_CODE:
                normalized_payload.setdefault(KEYS.BLOCKS, [])
                if intent is not None:
                    normalized_payload.setdefault(KEYS.INTENT, intent)
                if signals is not None:
                    normalized_payload.setdefault(KEYS.SIGNALS, signals)
                return resp_type, normalized_payload

            if resp_type in PASSTHROUGH_WIDGET_TYPES:
                return resp_type, _prepare_passthrough_payload(
                    normalized_payload,
                    widget_type=resp_type,
                    intent=intent,
                    signals=signals,
                )

            return resp_type, normalized_payload
        return resp_type, payload

    # 2. オブジェクト変換
    if hasattr(raw, "to_dict") and callable(raw.to_dict):
        raw = raw.to_dict()

    if is_dataclass(raw):
        raw = asdict(raw)

    if isinstance(raw, Mapping):
        data = dict(raw)

        # 2a. malware_defense / link_navigator 等のウィジェット辞書はそのまま通す
        explicit_type = data.get(KEYS.RESPONSE_TYPE) or data.get(KEYS.TYPE)
        if isinstance(explicit_type, str) and explicit_type in PASSTHROUGH_WIDGET_TYPES:
            return explicit_type, _prepare_passthrough_payload(
                data,
                widget_type=explicit_type,
                intent=intent,
                signals=signals,
            )

        # 2b. ProjectBuildService.build() の結果形式を自動判定して ProjectBuildBlock に包む
        if "steps" in data and ("project_name" in data or "zip_path" in data):
            return RESP_TYPES.UI_CODE, {
                KEYS.MESSAGE: str(data.get(KEYS.MESSAGE) or "プロジェクトを生成しました。"),
                KEYS.INTENT: intent or {},
                KEYS.SIGNALS: signals or {},
                KEYS.BLOCKS: [
                    {
                        KEYS.TYPE: "ProjectBuildBlock",
                        "props": data,
                    }
                ],
            }

        # 2c. すでに blocks を持つ dict なら ui_code として扱う
        if data.get(KEYS.BLOCKS):
            data.setdefault(KEYS.MESSAGE, "")
            return RESP_TYPES.UI_CODE, data

        # 2d. 単なる dict の場合は message を取り出して text として返す
        text_msg = str(data.get(KEYS.MESSAGE) or data.get("text") or data)
        return RESP_TYPES.TEXT, text_msg

    # 3. 文字列やその他オブジェクトは text にフォールバック
    if raw is None:
        return RESP_TYPES.TEXT, f"{handler_name} からの応答が空でした。"

    return RESP_TYPES.TEXT, str(raw)


# =====================================================================
# URL -> QR / link_navigator ヘルパー
# =====================================================================

URL_PATTERN = re.compile(r"https?://[^\s<>\"'」』）\)、。]+")


def is_minigpt_request(message: str) -> bool:
    return (message or "").strip().startswith(CMDS.CMD_MINIGPT)


def is_qr_request(message: str) -> bool:
    msg_lower = (message or "").lower()
    return any(s in msg_lower for s in CMDS.URL_SCHEMES) and any(
        k in msg_lower for k in CMDS.QR_KEYWORDS
    )


def handle_text_url_to_qr(message: str) -> Optional[Dict[str, Any]]:
    if not message:
        return None
    raw_urls = URL_PATTERN.findall(message)
    urls = list(dict.fromkeys(u.rstrip(".,;:!?)") for u in raw_urls if u.strip()))
    if not urls:
        return None

    primary_url = urls[0]
    host = urlparse(primary_url).netloc or primary_url

    qr_data_url: Optional[str] = None
    qr_engine = CMDS.QR_ENGINE_UNAVAILABLE
    try:
        import qrcode  # type: ignore
        from qrcode.constants import ERROR_CORRECT_M

        qr = qrcode.QRCode(version=None, error_correction=ERROR_CORRECT_M, box_size=8, border=2)
        qr.add_data(primary_url)
        qr.make(fit=True)
        img = qr.make_image(fill_color=CMDS.QR_FILL_COLOR, back_color=CMDS.QR_BACK_COLOR)
        buf = io.BytesIO()
        img.save(buf, "PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        qr_data_url = f"data:image/png;base64,{b64}"
        qr_engine = CMDS.QR_ENGINE_OFFLINE
    except Exception:
        qr_data_url = None

    items = [
        {
            KEYS.URL: u,
            KEYS.HOST: urlparse(u).netloc or u,
            KEYS.QR_DATA_URL: qr_data_url if idx == 0 else None,
        }
        for idx, u in enumerate(urls)
    ]
    status_note = (
        "オフラインでQRコードを生成しました。"
        if qr_data_url
        else "URLを抽出しました（`pip install qrcode[pil]` でオフラインQR画像も表示できます）。"
    )
    return {
        KEYS.TYPE: RESP_TYPES.LINK_NAVIGATOR,
        KEYS.RESPONSE_TYPE: RESP_TYPES.LINK_NAVIGATOR,
        KEYS.TITLE: f"QRコード & リンクナビゲーター ({host})",
        KEYS.URL: primary_url,
        KEYS.URLS: urls,
        KEYS.HOST: host,
        KEYS.QR_DATA_URL: qr_data_url,
        KEYS.QR_ENGINE: qr_engine,
        KEYS.ITEMS: items,
        KEYS.MESSAGE: f"🔗 **{host}** の{status_note}",
    }
