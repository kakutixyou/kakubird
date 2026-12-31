from api.services.handlers.GagHandler.GagRuleEngine import GagEvaluation, GagRuleProfile
from api.services.handlers.GagHandler.output_formatter import format_gag_output
from api.services.handlers.GagHandler.prompt_builder import (
    apply_gag_discussion_rules,
    build_gag_discussion_prompt,
    is_gag_discussion_request,
)


def test_copilot_pun_discussion_request_is_routed_with_normalized_topic():
    message = "Github copliotとダジャレの話について語った"

    rules = apply_gag_discussion_rules(message, {})

    assert is_gag_discussion_request(message)
    assert rules["discussion_mode"] is True
    assert rules["target_words"] == ["GitHub Copilot"]
    assert rules["topic"] == "github_copilot"


def test_discussion_prompt_analyzes_gag_and_invites_followup():
    prompt = build_gag_discussion_prompt(
        "GitHub Copilotとダジャレについて話したい",
        "コパイロットが濃いパイロット",
    )

    assert "コパイロットが濃いパイロット" in prompt
    assert "言葉の仕掛け:" in prompt
    assert "GitHub Copilotとのつながり:" in prompt
    assert "次の問い:" in prompt
    assert "内部の思考過程ではなく" in prompt


def test_discussion_is_appended_without_changing_plain_gag_format():
    evaluation = GagEvaluation(
        score=80,
        keyword_score=80,
        keyword_occurrences=1,
        matched_required_words=[],
        missing_required_words=[],
        character_count=20,
        rule_mode="maximize",
    )
    discussion = "言葉の仕掛け: 音の重なりです。\n次の問い: どこが面白いですか？"

    output = format_gag_output(
        "コパイロットが濃いパイロット",
        evaluation,
        GagRuleProfile(),
        {"discussion": discussion},
        "GitHub Copilotとダジャレの話について語った",
        {},
    )

    assert output.startswith("コパイロットが濃いパイロット")
    assert "🧠 【ネタの読み解き】" in output
    assert discussion in output

