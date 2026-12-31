from api.services.token_analysis import (
    HANDLER_TOKEN_TEST_CASES,
    build_interpretation_prompt,
    build_token_test_report,
    resolve_tokenizer,
    tokenize_text,
)


class FakeTokenizer:
    name_or_path = "fake-test-tokenizer"

    def encode(self, text, add_special_tokens=True):
        assert add_special_tokens is False
        return list(range(len(text)))

    def convert_ids_to_tokens(self, token_ids):
        return [f"piece-{token_id}" for token_id in token_ids]


class FakeLocalLlm:
    def __init__(self, tokenizer):
        self.tokenizer = tokenizer


def test_prioritized_matrix_covers_five_handler_roles_and_all_examples():
    assert [case.priority for case in HANDLER_TOKEN_TEST_CASES] == [1, 2, 3, 4, 5]
    assert [case.category for case in HANDLER_TOKEN_TEST_CASES] == [
        "routing_intent",
        "question_answering",
        "task_instruction",
        "conversation_context",
        "emotion_smalltalk",
    ]
    assert HANDLER_TOKEN_TEST_CASES[0].examples == (
        "布団が吹っ飛んだ",
        "布団を干した",
    )
    assert sum(len(case.examples) for case in HANDLER_TOKEN_TEST_CASES) == 6


def test_resolve_tokenizer_accepts_engine_tokenizer():
    tokenizer = FakeTokenizer()
    assert resolve_tokenizer(FakeLocalLlm(tokenizer)) is tokenizer


def test_resolve_tokenizer_uses_engine_getter():
    tokenizer = FakeTokenizer()

    class GetterOnlyEngine:
        def get_tokenizer(self):
            return tokenizer

    assert resolve_tokenizer(GetterOnlyEngine()) is tokenizer


def test_tokenization_reports_model_ids_and_visible_pieces():
    result = tokenize_text("布団", FakeTokenizer())

    assert result["status"] == "available"
    assert result["tokenizer"] == "fake-test-tokenizer"
    assert result["text"] == "布団"
    assert result["tokens"] == [
        {"index": 0, "id": 0, "piece": "piece-0"},
        {"index": 1, "id": 1, "piece": "piece-1"},
    ]


def test_missing_tokenizer_is_explicitly_skipped_without_fake_segments():
    result = tokenize_text("布団が吹っ飛んだ", None)

    assert result["status"] == "skipped"
    assert result["tokens"] == []
    assert "does not expose a tokenizer" in result["reason"]


def test_reports_preserve_router_pair_and_prompt_explains_token_limits():
    report = build_token_test_report(HANDLER_TOKEN_TEST_CASES[0], FakeTokenizer())

    assert [example["text"] for example in report["examples"]] == [
        "布団が吹っ飛んだ",
        "布団を干した",
    ]
    prompt = report["examples"][0]["interpretation_prompt"]
    assert "not necessarily word or meaning boundaries" in prompt
    assert "pun intent versus a literal action" in prompt
    assert "piece-" in prompt


def test_report_can_include_model_interpretation_for_each_phrase():
    prompts = []
    report = build_token_test_report(
        HANDLER_TOKEN_TEST_CASES[0],
        FakeTokenizer(),
        interpret=lambda prompt: prompts.append(prompt) or "intent result",
    )

    assert len(prompts) == 2
    assert all(item["interpretation"] == "intent result" for item in report["examples"])
    assert all(item["interpretation_status"] == "complete" for item in report["examples"])


def test_interpretation_prompt_shows_unavailable_state_without_fallback_tokens():
    tokenization = tokenize_text("また残業か、最高だね", None)
    prompt = build_interpretation_prompt(
        "また残業か、最高だね",
        tokenization,
        category="emotion_smalltalk",
    )

    assert "(tokenization unavailable)" in prompt
    assert "emotion_smalltalk" in prompt


def test_report_skips_interpretation_when_tokenizer_is_unavailable():
    report = build_token_test_report(HANDLER_TOKEN_TEST_CASES[0], None)

    assert all(item["status"] == "skipped" for item in report["examples"])
    assert all(item["interpretation_status"] == "skipped" for item in report["examples"])
