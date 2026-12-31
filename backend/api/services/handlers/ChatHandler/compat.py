# api/services/handlers/ChatHandler/compat.py
from __future__ import annotations

import inspect
from dataclasses import asdict, is_dataclass
from typing import Any, Dict, Mapping, Optional, Tuple

from .constants import KEYS, PASSTHROUGH_WIDGET_TYPES, RESP_TYPES


def _get_params(func: Any) -> Optional[Mapping[str, inspect.Parameter]]:
    try:
        return inspect.signature(func).parameters
    except (TypeError, ValueError):
        return None


def accepts_kwarg(func: Any, name: str) -> bool:
    """Return whether a callable accepts a named keyword; unknown signatures allow it."""
    params = _get_params(func)
    if params is None:
        return True

    param = params.get(name)
    if param is not None and param.kind in (
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
        inspect.Parameter.KEYWORD_ONLY,
    ):
        return True
    return any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


async def invoke_compatible(func: Any, *args: Any, **kwargs: Any) -> Any:
    """同期/非同期・引数の過不足を吸収して関数を安全に呼び出す。"""
    params = _get_params(func)
    if params is not None:
        has_var_kw = any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())
        if not has_var_kw:
            kwargs = {
                k: v for k, v in kwargs.items()
                if k in params and params[k].kind in (
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                    inspect.Parameter.KEYWORD_ONLY,
                )
            }
        has_var_pos = any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in params.values())
        if args and not has_var_pos:
            pos_count = sum(
                p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
                for p in params.values()
            )
            if pos_count < len(args):
                args = ()

    result = func(*args, **kwargs)
    return await result if inspect.isawaitable(result) else result


async def invoke_handler(
    handler: Any,
    message: Any,
    *,
    intent: Optional[Dict[str, Any]] = None,
    signals: Optional[Dict[str, Any]] = None,
    context: Optional[Dict[str, Any]] = None,
    mode: Optional[str] = None,
) -> Tuple[str, Any]:
    handle_fn = getattr(handler, "handle", None)
    if not callable(handle_fn):
        raise AttributeError(f"{type(handler).__name__} に呼び出し可能な handle() がありません。")

    extra = {"intent": intent or {}, "signals": signals or {}, "context": context or {}, "mode": mode}
    raw = await invoke_compatible(handle_fn, message, **{k: v for k, v in extra.items() if v is not None})
    return normalize_handler_response(raw, handler_name=type(handler).__name__, intent=intent, signals=signals)


def _with_meta(
    payload: Mapping[str, Any],
    *,
    widget_type: Optional[str] = None,
    intent: Optional[Dict[str, Any]] = None,
    signals: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    data = dict(payload)
    if widget_type:
        data.setdefault(KEYS.TYPE, widget_type)
        data.setdefault(KEYS.RESPONSE_TYPE, widget_type)
        if KEYS.MESSAGE not in data:
            fallback = data.get(KEYS.SUMMARY) or data.get(KEYS.TITLE)
            if isinstance(fallback, str) and fallback:
                data[KEYS.MESSAGE] = fallback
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
    # 1. (type, payload) 形式
    if isinstance(raw, (tuple, list)) and len(raw) == 2 and isinstance(raw[0], str):
        resp_type, payload = raw
        if not isinstance(payload, Mapping):
            return resp_type, payload
        if resp_type == RESP_TYPES.UI_CODE:
            return resp_type, _with_meta({KEYS.BLOCKS: [], **payload}, intent=intent, signals=signals)
        if resp_type in PASSTHROUGH_WIDGET_TYPES:
            return resp_type, _with_meta(payload, widget_type=resp_type, intent=intent, signals=signals)
        return resp_type, dict(payload)

    # 2. オブジェクト → dict
    if hasattr(raw, "to_dict") and callable(raw.to_dict):
        raw = raw.to_dict()
    elif is_dataclass(raw):
        raw = asdict(raw)

    if isinstance(raw, Mapping):
        data = dict(raw)
        explicit_type = data.get(KEYS.RESPONSE_TYPE) or data.get(KEYS.TYPE)
        if isinstance(explicit_type, str) and explicit_type in PASSTHROUGH_WIDGET_TYPES:
            return explicit_type, _with_meta(data, widget_type=explicit_type, intent=intent, signals=signals)
        if "steps" in data and ("project_name" in data or "zip_path" in data):
            return RESP_TYPES.UI_CODE, _with_meta(
                {
                    KEYS.MESSAGE: str(data.get(KEYS.MESSAGE) or "プロジェクトを生成しました。"),
                    KEYS.BLOCKS: [{KEYS.TYPE: "ProjectBuildBlock", "props": data}],
                },
                intent=intent,
                signals=signals,
            )
        if data.get(KEYS.BLOCKS):
            data.setdefault(KEYS.MESSAGE, "")
            return RESP_TYPES.UI_CODE, data
        return RESP_TYPES.TEXT, str(data.get(KEYS.MESSAGE) or data.get("text") or data)

    if raw is None:
        return RESP_TYPES.TEXT, f"{handler_name} からの応答が空でした。"
    return RESP_TYPES.TEXT, str(raw)