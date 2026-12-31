"""Small deterministic games and constrained play modes for ChatHandler."""

from __future__ import annotations

import random
import re
from copy import deepcopy
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Tuple


SUITS = ("♠", "♥", "♦", "♣")
RANKS = ("A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K")
Card = Dict[str, str]
BlackjackState = Dict[str, Any]


@dataclass(frozen=True)
class PlayModeMatch:
    mode: str
    cleaned_message: str
    system_instruction: str


@dataclass(frozen=True)
class PlayModeSpec:
    mode: str
    commands: Tuple[str, ...]
    system_instruction: str
    check: Callable[[str], Dict[str, Any]]


def check_adj_response(reply: str) -> Dict[str, Any]:
    """Lightweight format check; it does not claim full Japanese morphology."""
    text = (reply or "").strip()
    lines = [line for line in text.splitlines() if line.strip()]
    banned_endings = ("です", "ます", "ました", "でした", "ください")
    has_banned_ending = any(ending in text for ending in banned_endings)
    has_forbidden_punctuation = any(mark in text for mark in ("。", "！", "!", "？", "?"))
    items = [part for part in re.split(r"[、・\s]+", text) if part]
    return {
        "mode": "adj_only",
        "ok": (
            bool(text)
            and len(lines) == 1
            and len(text) <= 30
            and 1 <= len(items) <= 3
            and not has_banned_ending
            and not has_forbidden_punctuation
        ),
        "length": len(text),
        "item_count": len(items),
        "has_banned_ending": has_banned_ending,
        "has_forbidden_punctuation": has_forbidden_punctuation,
    }


def check_tsundere_response(reply: str) -> Dict[str, Any]:
    text = (reply or "").strip()
    markers = ("べ、別に", "勘違いしないで", "仕方ない", "なんだから")
    has_style_marker = any(marker in text for marker in markers)
    ok = bool(text) and len(text) <= 100 and has_style_marker
    return {
        "mode": "tsundere",
        "ok": ok,
        "length": len(text),
        "has_style_marker": has_style_marker,
    }


def check_kobun_response(reply: str) -> Dict[str, Any]:
    text = (reply or "").strip()
    has_classical_marker = bool(
        re.search(r"(?:なり|けり|べし|候|ぞ|かな|や)$", text)
    )
    ok = bool(text) and len(text) <= 120 and has_classical_marker
    return {
        "mode": "kobun",
        "ok": ok,
        "length": len(text),
        "has_classical_marker": has_classical_marker,
    }


PLAY_MODE_SPECS = (
    PlayModeSpec(
        mode="adj_only",
        commands=("/adj", "／adj"),
        system_instruction=(
            "【制約モード: 形容詞オンリー】\n"
            "返答は日本語の形容詞、または形容動詞の語幹・終止形を1〜3個だけ並べてください。"
            "名詞・動詞・挨拶・説明文・句読点（読点「、」を除く）・記号は含めません。"
        ),
        check=check_adj_response,
    ),
    PlayModeSpec(
        mode="tsundere",
        commands=("/tsundere", "/tsun"),
        system_instruction=(
            "【制約モード: やさしいツンデレ】\n"
            "短い返答に、照れ隠しの表現を一つ入れてください。相手を傷つける侮辱や威圧は避けます。"
        ),
        check=check_tsundere_response,
    ),
    PlayModeSpec(
        mode="kobun",
        commands=("/kobun",),
        system_instruction=(
            "【制約モード: 古文風】\n"
            "意味を保って短く古文風に答え、文末は「なり」「けり」「べし」「候」「ぞ」「かな」の"
            "いずれかで結びます。現代語の解説は加えません。"
        ),
        check=check_kobun_response,
    ),
)

_PLAY_MODE_COMMANDS = {
    command.casefold(): spec
    for spec in PLAY_MODE_SPECS
    for command in spec.commands
}
_PLAY_MODE_PATTERN = re.compile(
    r"^\s*(" + "|".join(
        re.escape(command)
        for command in sorted(_PLAY_MODE_COMMANDS, key=len, reverse=True)
    ) + r")(?:\s+([\s\S]*))?\s*$",
    re.IGNORECASE,
)
_BLACKJACK_COMMAND_PATTERN = re.compile(
    r"^\s*/(?:blackjack|bj)(?:\s+(start|hit|stand|quit|help))?\s*$",
    re.IGNORECASE,
)
_SUGOROKU_COMMAND_PATTERN = re.compile(
    r"^\s*(/sugoroku|／sugoroku|/人生ゲーム|／人生ゲーム)"
    r"(?:\s+([\s\S]*))?\s*$",
    re.IGNORECASE,
)
_JANKEN_INPUTS = {
    "グー": "グー",
    "ぐー": "グー",
    "rock": "グー",
    "チョキ": "チョキ",
    "ちょき": "チョキ",
    "scissors": "チョキ",
    "パー": "パー",
    "ぱー": "パー",
    "paper": "パー",
}
_JANKEN_WINS = {
    ("グー", "チョキ"),
    ("チョキ", "パー"),
    ("パー", "グー"),
}
SUGOROKU_GOAL = 20
SUGOROKU_START_MONEY = 3000
SUGOROKU_ITEM_PRICE = 3000
SUGOROKU_LIFE_ITEM = "コーカサスオオカブト"


def detect_sugoroku_command(
    message: str,
    *,
    active_game: bool = False,
) -> Optional[Tuple[str, str]]:
    """Parse explicit sugoroku commands; allow short moves only during a game."""
    match = _SUGOROKU_COMMAND_PATTERN.match(message or "")
    if match:
        argument = (match.group(2) or "").strip()
        if not argument:
            return "start", ""

        normalized = argument.casefold()
        if normalized in {"start", "はじめる", "始める"}:
            return "start", ""
        if normalized in {"life", "人生ゲーム"}:
            return "start_life", ""
        if normalized in {"roll", "dice", "サイコロ", "振る", "すすむ", "進む"}:
            return "roll", ""
        if normalized in {"buy", "買う", "購入"}:
            return "buy", ""
        if normalized in {"pass", "skip", "買わない", "見送る", "パス"}:
            return "pass", ""
        if normalized in {"quit", "終了", "やめる"}:
            return "quit", ""
        if normalized in {"help", "ヘルプ", "遊び方"}:
            return "help", ""

        janken_match = re.fullmatch(
            r"(?:janken|じゃんけん)\s*(?:で)?\s*(グー|ぐー|チョキ|ちょき|パー|ぱー|rock|scissors|paper)",
            argument,
            re.IGNORECASE,
        )
        if janken_match:
            return "janken", _JANKEN_INPUTS[janken_match.group(1).casefold()]

        return "start", argument

    if not active_game:
        return None

    stripped = (message or "").strip()
    normalized = stripped.casefold()
    if normalized in {"終了", "やめる", "quit"}:
        return "quit", ""
    if normalized in {"サイコロ", "振る", "進む", "roll", "dice"}:
        return "roll", ""
    if normalized in {"買う", "購入", "buy"}:
        return "buy", ""
    if normalized in {"買わない", "見送る", "パス", "skip", "pass"}:
        return "pass", ""
    janken_match = re.fullmatch(
        r"(?:じゃんけん\s*)?(グー|ぐー|チョキ|ちょき|パー|ぱー|rock|scissors|paper)",
        stripped,
        re.IGNORECASE,
    )
    if janken_match:
        return "janken", _JANKEN_INPUTS[janken_match.group(1).casefold()]
    return None


def _normalize_theme(theme: str) -> str:
    text = re.sub(r"\s+", " ", (theme or "").strip())
    if not text:
        return "おたのしみ"
    aliases = {
        "スパゲティ": "スパゲッティ",
        "すぱげてぃ": "スパゲッティ",
        "spaghetti": "スパゲッティ",
        "カブトムシ": SUGOROKU_LIFE_ITEM,
    }
    return aliases.get(text.casefold(), aliases.get(text, text))[:32]


def _sugoroku_item(theme: str, life_mode: bool) -> str:
    if life_mode:
        return SUGOROKU_LIFE_ITEM
    return f"{theme}のゴールパス"


def _new_sugoroku_state(theme: str, *, life_mode: bool = False) -> BlackjackState:
    normalized_theme = _normalize_theme(theme)
    item = _sugoroku_item(normalized_theme, life_mode)
    first_space = (
        "3000ドルをゲット！" if life_mode
        else f"{normalized_theme}の冒険資金3000ドルをゲット！"
    )
    board = [
        first_space,
        f"{SUGOROKU_ITEM_PRICE}ドルで「{item}」を買える",
        f"「{item}」を持っていればゴールへワープ",
        "隣の人とじゃんけん（勝ち:+3マス / 負け:-3マス）",
        f"{normalized_theme}の景色を楽しむ",
        "ひと休み。ここでは何も起きない",
        "追い風！10マス進む",
        f"{normalized_theme}の屋台で臨時収入1000ドル",
        "道に迷った。3マス戻る",
        "隣の人とじゃんけん（勝ち:+3マス / 負け:-3マス）",
        f"{normalized_theme}の仲間から応援ボーナス500ドル",
        "ゆっくり進もう。ここでは何も起きない",
        "ぬかるみで3マス戻る",
        f"{normalized_theme}のラッキースポット。2マス進む",
        "隣の人とじゃんけん（勝ち:+3マス / 負け:-3マス）",
        "ここまで来た自分に拍手。何も起きない",
        f"{normalized_theme}の宝箱から1000ドルゲット",
        "あと少し！2マス進む",
        "ゴール目前。深呼吸して進もう",
        "ゴール！おめでとう！",
    ]
    return {
        "version": 1,
        "status": "playing",
        "theme": normalized_theme,
        "life_mode": life_mode,
        "item": item,
        "position": 1,
        "money": SUGOROKU_START_MONEY,
        "inventory": [],
        "board": board,
        "pending": None,
        "turns": 0,
    }


def _valid_sugoroku_state(state: Any) -> bool:
    if not isinstance(state, dict) or state.get("version") != 1:
        return False
    if state.get("status") != "playing":
        return False
    if not isinstance(state.get("theme"), str) or not isinstance(state.get("item"), str):
        return False
    if not isinstance(state.get("board"), list) or len(state["board"]) != SUGOROKU_GOAL:
        return False
    if not isinstance(state.get("inventory"), list):
        return False
    try:
        position = int(state["position"])
        money = int(state["money"])
    except (KeyError, TypeError, ValueError):
        return False
    pending = state.get("pending")
    return (
        1 <= position <= SUGOROKU_GOAL
        and money >= 0
        and pending in (None, "shop", "janken")
        and (pending != "shop" or position == 2)
        and (pending != "janken" or position in (4, 5, 10, 15))
    )


def _sugoroku_board_line(state: BlackjackState) -> str:
    position = int(state["position"])
    start = max(1, position - 2)
    end = min(SUGOROKU_GOAL, position + 2)
    tiles = []
    for space in range(start, end + 1):
        marker = "▶" if space == position else " "
        tiles.append(f"{marker}{space}:{state['board'][space - 1]}")
    return " | ".join(tiles)


def _sugoroku_status(state: BlackjackState, note: str = "") -> str:
    inventory = "、".join(state["inventory"]) if state["inventory"] else "なし"
    lines = [
        f"テーマ: {state['theme']} / {state['position']}/{SUGOROKU_GOAL}マス",
        f"所持金: {state['money']}ドル / 持ち物: {inventory}",
        _sugoroku_board_line(state),
    ]
    if note:
        lines.insert(0, note)
    if state["pending"] == "shop":
        lines.append(
            f"「{state['item']}」を{SUGOROKU_ITEM_PRICE}ドルで買いますか？"
            " /sugoroku buy または /sugoroku pass"
        )
    elif state["pending"] == "janken":
        lines.append(
            "隣の人とじゃんけん！ /sugoroku janken グー・チョキ・パー"
        )
    else:
        lines.append("サイコロを振るには /sugoroku roll")
    return "\n".join(lines)


def _complete_sugoroku(state: BlackjackState, note: str) -> Tuple[str, None]:
    return (
        f"{note}\nゴール！テーマ「{state['theme']}」のすごろくをクリアしました！"
        f"\n所持金: {state['money']}ドル / 持ち物: "
        f"{'、'.join(state['inventory']) if state['inventory'] else 'なし'}"
        "\nもう一度遊ぶには /sugoroku または /sugoroku life と入力してください。",
        None,
    )


def _add_sugoroku_note(previous: str, event: str) -> str:
    return f"{previous} {event}".strip()


def _enter_sugoroku_square(state: BlackjackState, note: str = "") -> Tuple[str, Optional[BlackjackState]]:
    """Resolve automatic square effects and stop for interactive choices."""
    for _ in range(5):
        position = int(state["position"])
        if position >= SUGOROKU_GOAL:
            return _complete_sugoroku(state, note)

        if position == 2 and state["item"] not in state["inventory"]:
            state["pending"] = "shop"
            return _sugoroku_status(state, note), state

        if position == 3:
            if state["item"] in state["inventory"]:
                state["position"] = SUGOROKU_GOAL
                note = _add_sugoroku_note(
                    note,
                    f"マス3の効果！「{state['item']}」を使ってゴールへ飛びます。",
                )
                continue
            note = _add_sugoroku_note(
                note,
                "マス3: ゴールパスを持っていないので、そのまま進みます。",
            )
            return _sugoroku_status(state, note), state

        if position in (4, 5, 10, 15):
            state["pending"] = "janken"
            note = _add_sugoroku_note(note, "隣の人がじゃんけんを待っています。")
            return _sugoroku_status(state, note), state

        if position == 7:
            state["position"] = min(SUGOROKU_GOAL, position + 10)
            note = _add_sugoroku_note(note, "マス7の追い風！10マス進みます。")
            continue

        if position == 8:
            state["money"] += 1000
            note = _add_sugoroku_note(
                note,
                f"マス8: {state['theme']}の屋台で1000ドル獲得！",
            )
        elif position == 9 or position == 13:
            state["position"] = max(1, position - 3)
            note = _add_sugoroku_note(
                note,
                f"マス{position}の効果で3マス戻ります。",
            )
            continue
        elif position == 11:
            state["money"] += 500
            note = _add_sugoroku_note(
                note,
                f"マス11: {state['theme']}の仲間から500ドル獲得！",
            )
        elif position == 14 or position == 18:
            state["position"] = min(SUGOROKU_GOAL, position + 2)
            note = _add_sugoroku_note(
                note,
                f"マス{position}の効果で2マス進みます。",
            )
            continue
        elif position == 17:
            state["money"] += 1000
            note = _add_sugoroku_note(
                note,
                f"マス17: {state['theme']}の宝箱から1000ドル獲得！",
            )

        return _sugoroku_status(state, note), state

    return _sugoroku_status(state, note or "イベントが続いたため、ここでいったん止まりました。"), state


def play_sugoroku(
    action: str,
    argument: str = "",
    state: Any = None,
    *,
    dice_roll: Optional[int] = None,
    opponent_choice: Optional[str] = None,
) -> Tuple[str, Optional[BlackjackState]]:
    """Advance a theme-based sugoroku game and return serializable state."""
    if action == "help":
        return (
            "すごろく: /sugoroku スパゲッティ のようにテーマを指定して開始。"
            " /sugoroku life で人生ゲーム風シナリオ。"
            " /sugoroku roll で進み、マスの指示に従います。"
            " じゃんけんはChatHandlerの隣の人役と対戦（/sugoroku janken グー）、"
            "買い物は /sugoroku buy / pass。お金はゲーム内だけで使い、賭けはありません。",
            state if _valid_sugoroku_state(state) else None,
        )

    if action in ("start", "start_life"):
        life_mode = action == "start_life"
        theme = "人生ゲーム" if life_mode else _normalize_theme(argument)
        current = _new_sugoroku_state(theme, life_mode=life_mode)
        note = (
            "人生ゲーム風すごろくを開始！マス1で3000ドルを受け取りました。"
            if life_mode
            else f"テーマ「{theme}」のすごろくを開始！マス1で3000ドルを受け取りました。"
        )
        return _sugoroku_status(current, note), current

    if action == "quit":
        if _valid_sugoroku_state(state):
            return "すごろくを終了しました。 /sugoroku で新しいゲームを始められます。", None
        return "進行中のすごろくはありません。 /sugoroku で開始してください。", None

    if not _valid_sugoroku_state(state):
        return "進行中のすごろくはありません。 /sugoroku テーマ名 で開始してください。", None

    current = deepcopy(state)
    if action == "buy":
        if current["pending"] != "shop":
            return _sugoroku_status(current, "今は買い物できるマスではありません。"), current
        current["pending"] = None
        if current["money"] < SUGOROKU_ITEM_PRICE:
            return _sugoroku_status(current, "お金が足りないため購入できません。"), current
        current["money"] -= SUGOROKU_ITEM_PRICE
        current["inventory"].append(current["item"])
        return _sugoroku_status(current, f"「{current['item']}」を購入しました！"), current

    if action == "pass":
        if current["pending"] == "shop":
            current["pending"] = None
            return _sugoroku_status(current, "買い物を見送りました。"), current
        return _sugoroku_status(current, "今は見送る選択肢のあるマスではありません。"), current

    if action == "roll":
        if current["pending"] is not None:
            return _sugoroku_status(current, "先にこのマスのイベントを解決してください。"), current
        roll = dice_roll if dice_roll is not None else random.randint(1, 6)
        if not isinstance(roll, int) or not 1 <= roll <= 6:
            raise ValueError("dice_roll must be between 1 and 6")
        current["turns"] += 1
        current["position"] = min(SUGOROKU_GOAL, current["position"] + roll)
        return _enter_sugoroku_square(
            current,
            f"サイコロは{roll}！マス{current['position']}へ進みました。",
        )

    if action == "janken":
        if current["pending"] != "janken":
            return _sugoroku_status(current, "じゃんけんマスではありません。"), current
        if argument not in {"グー", "チョキ", "パー"}:
            return _sugoroku_status(current, "グー・チョキ・パーから選んでください。"), current
        opponent = opponent_choice or random.choice(("グー", "チョキ", "パー"))
        if opponent not in {"グー", "チョキ", "パー"}:
            raise ValueError("opponent_choice must be グー, チョキ, or パー")

        current["pending"] = None
        current["turns"] += 1
        if argument == opponent:
            return _sugoroku_status(
                current,
                f"あなたは{argument}、隣の人は{opponent}。あいこ！位置はそのままです。",
            ), current
        if (argument, opponent) in _JANKEN_WINS:
            current["position"] = min(SUGOROKU_GOAL, current["position"] + 3)
            note = f"あなたは{argument}、隣の人は{opponent}。勝ち！3マス進みます。"
        else:
            current["position"] = max(1, current["position"] - 3)
            note = f"あなたは{argument}、隣の人は{opponent}。負け！3マス戻ります。"
        return _enter_sugoroku_square(current, note)

    return _sugoroku_status(current, "操作を認識できません。/sugoroku help で遊び方を確認してください。"), current


def detect_play_mode(message: str) -> Optional[PlayModeMatch]:
    """Detect an explicit constraint-mode command and strip its command prefix."""
    match = _PLAY_MODE_PATTERN.match(message or "")
    if not match:
        return None

    spec = _PLAY_MODE_COMMANDS[match.group(1).casefold()]
    body = (match.group(2) or "").strip()
    if not body:
        body = "今の気分や状態を表現してください。" if spec.mode == "adj_only" else "短く返答してください。"
    return PlayModeMatch(
        mode=spec.mode,
        cleaned_message=body,
        system_instruction=spec.system_instruction,
    )


def check_play_mode_response(mode: str, reply: str) -> Dict[str, Any]:
    """Apply the lightweight response check registered for a constraint mode."""
    spec = next((item for item in PLAY_MODE_SPECS if item.mode == mode), None)
    if spec is None:
        raise ValueError(f"Unknown play mode: {mode}")
    return spec.check(reply)


def play_mode_availability_error(ai_enabled: bool, llm_available: bool) -> Optional[str]:
    """Constraint modes require both AI mode and an available shared model."""
    if not ai_enabled:
        return "ai_mode_required"
    if not llm_available:
        return "local_llm_unavailable"
    return None


def detect_blackjack_command(message: str) -> Optional[str]:
    """Return a recognized command action; a bare command starts a new game."""
    match = _BLACKJACK_COMMAND_PATTERN.match(message or "")
    if not match:
        return None
    return (match.group(1) or "start").lower()


def _new_deck() -> List[Card]:
    return [{"suit": suit, "rank": rank} for suit in SUITS for rank in RANKS]


def _card_value(rank: str) -> int:
    if rank == "A":
        return 11
    if rank in ("J", "Q", "K"):
        return 10
    return int(rank)


def score_blackjack_hand(hand: List[Card]) -> int:
    """Score a hand, reducing aces from 11 to 1 when needed."""
    total = sum(_card_value(card["rank"]) for card in hand)
    aces = sum(card["rank"] == "A" for card in hand)
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total


def _format_hand(hand: List[Card]) -> str:
    return " ".join(f"{card['suit']}{card['rank']}" for card in hand)


def _draw(state: BlackjackState, hand_name: str) -> Card:
    card = state["deck"].pop()
    state[hand_name].append(card)
    return card


def _valid_state(state: Any) -> bool:
    if not isinstance(state, dict) or state.get("status") != "player_turn":
        return False
    if not all(isinstance(state.get(name), list) for name in ("deck", "player", "dealer")):
        return False
    for card in state["deck"] + state["player"] + state["dealer"]:
        if (
            not isinstance(card, dict)
            or card.get("suit") not in SUITS
            or card.get("rank") not in RANKS
        ):
            return False
    return len(state["player"]) >= 2 and len(state["dealer"]) >= 2


def _natural(hand: List[Card]) -> bool:
    return len(hand) == 2 and score_blackjack_hand(hand) == 21


def _finish_round(
    state: BlackjackState,
    player_busted: bool = False,
) -> Tuple[str, Optional[BlackjackState]]:
    player_score = score_blackjack_hand(state["player"])
    dealer_score = score_blackjack_hand(state["dealer"])
    if not player_busted:
        while dealer_score < 17:
            _draw(state, "dealer")
            dealer_score = score_blackjack_hand(state["dealer"])

    if player_busted:
        result = "あなたのバースト。ディーラーの勝ちです。"
    elif dealer_score > 21:
        result = "ディーラーがバースト。あなたの勝ちです。"
    elif player_score > dealer_score:
        result = "あなたの勝ちです。"
    elif player_score < dealer_score:
        result = "ディーラーの勝ちです。"
    else:
        result = "引き分けです。"

    reply = (
        f"{result}\nあなた: {_format_hand(state['player'])}（{player_score}）\n"
        f"ディーラー: {_format_hand(state['dealer'])}（{dealer_score}）\n"
        "もう一度遊ぶには /blackjack と入力してください。"
    )
    return reply, None


def _status_message(state: BlackjackState, *, reveal_dealer: bool = False) -> str:
    player_score = score_blackjack_hand(state["player"])
    if reveal_dealer:
        dealer_line = f"ディーラー: {_format_hand(state['dealer'])}（{score_blackjack_hand(state['dealer'])}）"
    else:
        dealer_line = f"ディーラー: {state['dealer'][0]['suit']}{state['dealer'][0]['rank']} ＋ ?"
    return (
        f"あなた: {_format_hand(state['player'])}（{player_score}）\n"
        f"{dealer_line}\n"
        "続けるには /blackjack hit、止めるには /blackjack stand と入力してください。"
    )


def _deal_initial_hand(deck: Optional[List[Card]] = None) -> BlackjackState:
    cards = deepcopy(deck) if deck is not None else _new_deck()
    if deck is None:
        random.shuffle(cards)
    state: BlackjackState = {
        "version": 1,
        "status": "player_turn",
        "deck": cards,
        "player": [],
        "dealer": [],
    }
    _draw(state, "player")
    _draw(state, "dealer")
    _draw(state, "player")
    _draw(state, "dealer")
    return state


def play_blackjack(
    action: str,
    state: Any = None,
    *,
    deck: Optional[List[Card]] = None,
) -> Tuple[str, Optional[BlackjackState]]:
    """Apply one blackjack action and return its response and serializable state.

    A supplied deck is deterministic test support; production calls use a shuffled
    standard 52-card deck. Dealer stands on every 17, including soft 17.
    """
    if action == "help":
        return (
            "ブラックジャック: /blackjack で開始、/blackjack hit で引く、"
            "/blackjack stand で勝負、/blackjack quit で終了します。賭けはありません。",
            state if _valid_state(state) else None,
        )

    if action == "quit":
        if _valid_state(state):
            return "ブラックジャックを終了しました。/blackjack で新しいゲームを始められます。", None
        return "進行中のゲームはありません。/blackjack で開始してください。", None

    if action == "start":
        current = _deal_initial_hand(deck)
        player_natural = _natural(current["player"])
        dealer_natural = _natural(current["dealer"])
        if player_natural or dealer_natural:
            if player_natural and dealer_natural:
                reply = "両者ブラックジャックで引き分けです。"
                reply += f"\nあなた: {_format_hand(current['player'])}（21）"
                reply += f"\nディーラー: {_format_hand(current['dealer'])}（21）"
                reply += "\nもう一度遊ぶには /blackjack と入力してください。"
                return reply, None
            if player_natural:
                reply = "あなたのブラックジャック。勝ちです。"
                reply += f"\nあなた: {_format_hand(current['player'])}（21）"
                reply += (
                    f"\nディーラー: {_format_hand(current['dealer'])}"
                    f"（{score_blackjack_hand(current['dealer'])}）"
                )
                reply += "\nもう一度遊ぶには /blackjack と入力してください。"
                return reply, None
            return _finish_round(current)
        return "ブラックジャックを開始しました。\n" + _status_message(current), current

    if not _valid_state(state):
        return "進行中のゲームがありません。/blackjack で新しいゲームを始めてください。", None

    current = deepcopy(state)
    if action == "hit":
        _draw(current, "player")
        player_score = score_blackjack_hand(current["player"])
        if player_score > 21:
            return _finish_round(current, player_busted=True)
        if player_score == 21:
            return _finish_round(current)
        return _status_message(current), current

    if action == "stand":
        return _finish_round(current)

    return "操作を認識できません。/blackjack help でコマンドを確認してください。", current
