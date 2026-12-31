"""Model-tokenizer inspection helpers and a prioritized handler evaluation matrix."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional


@dataclass(frozen=True)
class HandlerTokenTestCase:
    priority: int
    category: str
    examples: tuple[str, ...]
    focus: str


HANDLER_TOKEN_TEST_CASES = (
    HandlerTokenTestCase(
        priority=1,
        category="routing_intent",
        examples=("布団が吹っ飛んだ", "布団を干した"),
        focus="pun intent versus a literal action, and the resulting handler choice",
    ),
    HandlerTokenTestCase(
        priority=2,
        category="question_answering",
        examples=("東京じゃなくて大阪の天気は？",),
        focus="the corrected location and the requested weather information",
    ),
    HandlerTokenTestCase(
        priority=3,
        category="task_instruction",
        examples=("テスト以外のファイルを一覧にして",),
        focus="the requested listing action, target, and exclusion condition",
    ),
    HandlerTokenTestCase(
        priority=4,
        category="conversation_context",
        examples=("それ、さっきのと同じにして",),
        focus="the antecedents of 'それ' and 'さっきの'; request clarification if unavailable",
    ),
    HandlerTokenTestCase(
        priority=5,
        category="emotion_smalltalk",
        examples=("また残業か、最高だね",),
        focus="possible sarcasm and uncertainty about the speaker's actual sentiment",
    ),
)


def resolve_tokenizer(local_llm: Any) -> Any:
    """Return the tokenizer exposed by an LLM engine, if it has one."""
    if local_llm is None:
        return None

    tokenizer = getattr(local_llm, "tokenizer", None)
    if tokenizer is not None:
        return tokenizer

    get_tokenizer = getattr(local_llm, "get_tokenizer", None)
    return get_tokenizer() if callable(get_tokenizer) else None


def tokenize_text(text: str, tokenizer: Any) -> Dict[str, Any]:
    """Encode text with a model tokenizer; never substitute approximate tokens."""
    if tokenizer is None:
        return {
            "status": "skipped",
            "reason": "The active LLM does not expose a tokenizer.",
            "text": text,
            "tokens": [],
        }

    if not isinstance(text, str):
        raise TypeError("text must be a string")

    encode = getattr(tokenizer, "encode", None)
    convert_ids_to_tokens = getattr(tokenizer, "convert_ids_to_tokens", None)
    if not callable(encode) or not callable(convert_ids_to_tokens):
        raise TypeError(
            "tokenizer must provide encode(text, add_special_tokens=False) "
            "and convert_ids_to_tokens(ids)"
        )

    token_ids = list(encode(text, add_special_tokens=False))
    token_pieces = list(convert_ids_to_tokens(token_ids))
    if len(token_ids) != len(token_pieces):
        raise ValueError("Tokenizer returned a different number of IDs and token pieces")

    model_name = (
        getattr(tokenizer, "name_or_path", None)
        or getattr(tokenizer, "name", None)
        or type(tokenizer).__name__
    )
    return {
        "status": "available",
        "tokenizer": str(model_name),
        "text": text,
        "tokens": [
            {"index": index, "id": token_id, "piece": piece}
            for index, (token_id, piece) in enumerate(zip(token_ids, token_pieces))
        ],
    }


def build_interpretation_prompt(
    text: str,
    tokenization: Dict[str, Any],
    *,
    category: Optional[str] = None,
    focus: Optional[str] = None,
) -> str:
    """Prepare an analysis prompt without treating token boundaries as meaning."""
    token_lines = [
        f"{item['index']}: {item['piece']} (id={item['id']})"
        for item in tokenization.get("tokens", [])
    ]
    token_display = "\n".join(token_lines) or "(tokenization unavailable)"
    category_line = f"\nTest category: {category}" if category else ""
    focus_line = f"\nCheck: {focus}" if focus else ""

    return f"""Analyze what the text may mean using only the visible text and context below.
Token boundaries are model-specific and are not necessarily word or meaning boundaries.
Separate observed cues from interpretation, note ambiguity, and do not claim hidden internal reasoning.
Return: likely intent, relevant words or token pieces, context needed, and uncertainty.
{category_line}{focus_line}
Text: {text}
Model tokens:
{token_display}""".strip()


def build_token_test_report(
    case: HandlerTokenTestCase,
    tokenizer: Any,
    interpret: Optional[Callable[[str], Any]] = None,
) -> Dict[str, Any]:
    """Tokenize examples and optionally ask a caller-provided model to interpret them."""
    examples: List[Dict[str, Any]] = []
    for text in case.examples:
        tokenization = tokenize_text(text, tokenizer)
        prompt = build_interpretation_prompt(
            text,
            tokenization,
            category=case.category,
            focus=case.focus,
        )
        example = {**tokenization, "interpretation_prompt": prompt}
        if tokenization["status"] == "skipped":
            example["interpretation_status"] = "skipped"
        elif callable(interpret):
            example["interpretation"] = interpret(prompt)
            example["interpretation_status"] = "complete"
        else:
            example["interpretation_status"] = "not_requested"
        examples.append(example)

    return {
        "priority": case.priority,
        "category": case.category,
        "focus": case.focus,
        "examples": examples,
    }
