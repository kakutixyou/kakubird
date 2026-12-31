from api.services.handlers.ChatHandler.play_modes import (
    PLAY_MODE_SPECS,
    check_adj_response,
    check_play_mode_response,
    detect_blackjack_command,
    detect_play_mode,
    detect_sugoroku_command,
    play_mode_availability_error,
    play_blackjack,
    play_sugoroku,
    score_blackjack_hand,
)


def card(rank, suit="♠"):
    return {"rank": rank, "suit": suit}


def test_play_modes_share_detect_instruction_and_check_interface():
    assert {spec.mode for spec in PLAY_MODE_SPECS} == {
        "adj_only",
        "tsundere",
        "kobun",
    }
    assert all(spec.commands and spec.system_instruction and callable(spec.check) for spec in PLAY_MODE_SPECS)


def test_detect_adj_command_strips_prefix_and_supports_full_width_slash():
    match = detect_play_mode("/adj 今日のテスト結果はどう？")

    assert match is not None
    assert match.mode == "adj_only"
    assert match.cleaned_message == "今日のテスト結果はどう？"
    assert "形容詞" in match.system_instruction

    full_width = detect_play_mode("／adj")
    assert full_width is not None
    assert full_width.cleaned_message == "今の気分や状態を表現してください。"


def test_play_mode_detection_does_not_capture_normal_text_or_command_prefixes():
    assert detect_play_mode("普通の会話です") is None
    assert detect_play_mode("/adjacent text") is None


def test_adj_response_check_matches_examples_and_rejects_explanation():
    assert check_adj_response("嬉しい、眠い")["ok"] is True
    result = check_adj_response("今日はとても嬉しいです。")
    assert result["ok"] is False
    assert result["has_banned_ending"] is True
    assert check_adj_response("高い、嬉しい、怪しい、眠い")["ok"] is False


def test_additional_constraint_modes_have_lightweight_checks():
    tsundere = detect_play_mode("/tsundere 手伝ってくれてありがとう")
    kobun = detect_play_mode("/kobun 今日はよい天気です")

    assert tsundere is not None and tsundere.mode == "tsundere"
    assert kobun is not None and kobun.mode == "kobun"
    assert check_play_mode_response("tsundere", "べ、別に手伝いたかったわけじゃないんだから")["ok"]
    assert check_play_mode_response("kobun", "今日はよき日なり")["ok"]
    assert not check_play_mode_response("kobun", "今日はよい天気です")["ok"]


def test_constraint_modes_require_ai_mode_and_available_llm():
    assert play_mode_availability_error(False, True) == "ai_mode_required"
    assert play_mode_availability_error(True, False) == "local_llm_unavailable"
    assert play_mode_availability_error(True, True) is None


def test_blackjack_command_detection_is_explicit_and_case_insensitive():
    assert detect_blackjack_command("/blackjack") == "start"
    assert detect_blackjack_command("/BJ HIT") == "hit"
    assert detect_blackjack_command("blackjack hit") is None
    assert detect_blackjack_command("/blackjack maybe") is None


def test_start_deals_two_cards_and_keeps_dealer_hole_card_hidden():
    ordered_draws = [
        card("3"),
        card("9"),
        card("7"),
        card("6"),
        card("10"),
    ]
    reply, game = play_blackjack("start", deck=ordered_draws)

    assert game is not None
    assert game["status"] == "player_turn"
    assert game["player"] == [card("10"), card("7")]
    assert game["dealer"] == [card("6"), card("9")]
    assert "ディーラー: ♠6 ＋ ?" in reply
    assert "♠9" not in reply


def test_hit_continues_when_under_21():
    _, game = play_blackjack(
        "start",
        deck=[card("3"), card("9"), card("7"), card("6"), card("10")],
    )
    reply, next_game = play_blackjack("hit", game)

    assert next_game is not None
    assert score_blackjack_hand(next_game["player"]) == 20
    assert "20" in reply


def test_hit_busts_and_reveals_the_dealer_hand():
    _, game = play_blackjack(
        "start",
        deck=[card("5"), card("9"), card("8"), card("5"), card("10")],
    )
    reply, next_game = play_blackjack("hit", game)

    assert next_game is None
    assert "バースト" in reply
    assert "ディーラー:" in reply


def test_stand_runs_dealer_until_standing_and_resolves_winner():
    _, game = play_blackjack(
        "start",
        deck=[card("8"), card("7"), card("10"), card("10")],
    )
    reply, next_game = play_blackjack("stand", game)

    assert next_game is None
    assert "ディーラーの勝ち" in reply
    assert "ディーラー: ♠10 ♠8（18）" in reply


def test_natural_blackjack_finishes_immediately():
    reply, game = play_blackjack(
        "start",
        deck=[card("6"), card("K"), card("8"), card("A")],
    )

    assert game is None
    assert "ブラックジャック。勝ちです" in reply
    assert "♠A ♠K（21）" in reply


def test_player_natural_beats_non_natural_dealer():
    reply, game = play_blackjack(
        "start",
        deck=[card("9"), card("K"), card("10"), card("A")],
    )

    assert game is None
    assert "ブラックジャック。勝ち" in reply
    assert "ディーラー: ♠10 ♠9（19）" in reply


def test_two_natural_blackjacks_tie():
    reply, game = play_blackjack(
        "start",
        deck=[card("K"), card("K"), card("A"), card("A")],
    )

    assert game is None
    assert "引き分け" in reply


def test_aces_are_counted_as_eleven_or_one_as_needed():
    assert score_blackjack_hand([card("A"), card("A"), card("9")]) == 21
    assert score_blackjack_hand([card("A"), card("9"), card("5")]) == 15


def test_actions_without_a_valid_active_game_do_not_continue():
    reply, game = play_blackjack("hit", {"status": "player_turn"})

    assert game is None
    assert "進行中のゲームがありません" in reply


def test_quit_clears_active_game():
    _, game = play_blackjack(
        "start",
        deck=[card("3"), card("9"), card("7"), card("6"), card("10")],
    )
    reply, next_game = play_blackjack("quit", game)

    assert next_game is None
    assert "終了しました" in reply


def test_sugoroku_detects_custom_theme_and_life_scenario_commands():
    assert detect_sugoroku_command("/sugoroku スパゲティ") == ("start", "スパゲティ")
    assert detect_sugoroku_command("/人生ゲーム") == ("start", "")
    assert detect_sugoroku_command("/sugoroku life") == ("start_life", "")
    assert detect_sugoroku_command("サイコロ", active_game=True) == ("roll", "")
    assert detect_sugoroku_command("サイコロ") is None


def test_custom_theme_is_preserved_and_reflected_in_board():
    reply, game = play_sugoroku("start", "スパゲティ")

    assert game is not None
    assert game["theme"] == "スパゲッティ"
    assert game["position"] == 1
    assert game["money"] == 3000
    assert "スパゲッティ" in reply
    assert "冒険資金3000ドル" in reply
    assert "スパゲッティのゴールパス" in game["board"][1]


def test_life_game_follows_cash_purchase_and_beetle_goal_jump():
    _, game = play_sugoroku("start_life")
    assert game is not None
    assert game["theme"] == "人生ゲーム"
    assert game["board"][0] == "3000ドルをゲット！"
    assert game["item"] == "コーカサスオオカブト"
    assert game["money"] == 3000

    shop_reply, game = play_sugoroku("roll", state=game, dice_roll=1)
    assert game is not None and game["pending"] == "shop"
    assert "コーカサスオオカブト" in shop_reply

    _, game = play_sugoroku("buy", state=game)
    assert game is not None
    assert game["money"] == 0
    assert "コーカサスオオカブト" in game["inventory"]

    goal_reply, game = play_sugoroku("roll", state=game, dice_roll=1)
    assert game is None
    assert "ゴールへ飛びます" in goal_reply
    assert "ゴール！" in goal_reply


def test_sugoroku_purchase_can_be_declined_without_spending_money():
    _, game = play_sugoroku("start", "スパゲッティ")
    _, game = play_sugoroku("roll", state=game, dice_roll=1)
    _, game = play_sugoroku("pass", state=game)

    assert game is not None
    assert game["pending"] is None
    assert game["money"] == 3000
    assert game["inventory"] == []


def test_sugoroku_janken_win_advances_three_spaces():
    _, game = play_sugoroku("start", "スパゲッティ")
    _, game = play_sugoroku("roll", state=game, dice_roll=4)
    assert game is not None and game["pending"] == "janken"

    reply, game = play_sugoroku(
        "janken",
        "グー",
        game,
        opponent_choice="チョキ",
    )
    assert game is not None
    assert game["position"] == 8
    assert game["money"] == 4000
    assert "勝ち！3マス進みます" in reply


def test_sugoroku_janken_loss_returns_three_spaces_and_clamps_at_start():
    _, game = play_sugoroku("start", "スパゲッティ")
    _, game = play_sugoroku("roll", state=game, dice_roll=3)
    reply, game = play_sugoroku(
        "janken",
        "グー",
        game,
        opponent_choice="パー",
    )

    assert game is not None
    assert game["position"] == 1
    assert "負け！3マス戻ります" in reply


def test_sugoroku_boost_advances_ten_and_can_finish():
    _, game = play_sugoroku("start", "スパゲッティ")
    _, game = play_sugoroku("roll", state=game, dice_roll=5)
    assert game is not None and game["position"] == 6

    reply, game = play_sugoroku("roll", state=game, dice_roll=1)
    assert game is not None
    assert game["position"] == 17
    assert "10マス進みます" in reply

    reply, game = play_sugoroku("roll", state=game, dice_roll=3)
    assert game is None
    assert "ゴール！" in reply


def test_sugoroku_requires_pending_event_before_janken_and_clears_on_quit():
    _, game = play_sugoroku("start", "スパゲッティ")
    _, game = play_sugoroku("roll", state=game, dice_roll=1)
    reply, game = play_sugoroku("janken", "グー", game, opponent_choice="チョキ")
    assert game is not None
    assert "じゃんけんマスではありません" in reply

    reply, game = play_sugoroku("quit", state=game)
    assert game is None
    assert "終了しました" in reply
