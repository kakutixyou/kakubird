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
