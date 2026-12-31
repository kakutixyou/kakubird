#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
backend/api/services/handlers/ChatHandler/routing_rules.py
ChatHandler 用のルーティング規則・ジャンル定義・キーワード抽出モジュール
（Math_Handler/routing_rules.py および extract.py に相当）
"""
from __future__ import annotations

from typing import Any, Dict, List

GENRE_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    "ethics_trolley": {
        "label": "🧭 価値観・トロッコ問題・原発＆データセンター雇用",
        "triggers": [
            "トロッコ", "価値観", "功利主義", "義務論", "倫理", "原発", "原子力",
            "再稼働", "エネルギー", "データセンター", "雇用", "排熱", "雪うなぎ",
            "アクアポニックス", "リファービッシュ", "討論", "3e+s",
        ],
        "match_categories": ["ethics", "ethics_trolley", "energy", "value_alignment", "debate"],
    },
    "video_conlang": {
        "label": "🎬 YouTube動画解析・字幕・造語ソング",
        "triggers": [
            "動画", "youtube", "字幕", "文字起こし", "造語", "曲", "音楽",
            "話者", "タイムバー", "conlang", "video", "claim",
        ],
        "match_categories": ["video", "video_claim", "conlang_lexicon", "video_lexicon", "music"],
    },
    "security_malware": {
        "label": "🛡️ セキュリティ・マルウェア解析・仮想ラボ",
        "triggers": [
            "マルウェア", "malware", "セキュリティ", "security", "脆弱性", "ウイルス", "キーロガー",
            "dos", "c2", "pefile", "yara", "wireshark", "inetsim", "ubuntu", "表層解析", "動的解析",
            "bola", "認可", "sqlインジェクション",
        ],
        "match_categories": ["security", "malware", "malware_study", "linux", "ubuntu", "defense"],
    },
    "career_jobs": {
        "label": "💼 キャリア・職種紹介・面接対策",
        "triggers": [
            "職業", "仕事", "キャリア", "面接", "就活", "求人", "スキル", "業界", "jobs",
        ],
        "match_categories": ["jobs", "career", "interview", "hr", "employment"],
    },
    "self_defense": {
        "label": "⚖️ 労働法規・メンタル防衛・体験談メモ",
        "triggers": [
            "ブラック企業", "残業", "連勤", "下請法", "法律", "労働", "メンタル",
            "疲れた", "理不尽", "パワハラ", "体験談",
        ],
        "match_categories": ["self_defense", "legal", "mental", "experience_memo", "labor"],
    },
    "frontend_ui": {
        "label": "🎨 フロントエンド・React (.tsx) ・UI設計",
        "triggers": [
            "react", "tsx", "typescript", "ui", "フロントエンド", "css", "tailwind",
            "画面", "コンポーネント", "レーダーチャート",
        ],
        "match_categories": ["react", "frontend", "ui", "tsx", "design", "css"],
    },
    "backend_ai": {
        "label": "⚙️ バックエンド・Python・自作AIモデル",
        "triggers": [
            "python", "fastapi", "flask", "sql", "docker", "aws", "自作ai",
            "llm", "モデル", "rust", "知識", "ナレッジ",
        ],
        "match_categories": ["python", "backend", "ai", "llm", "database", "architecture"],
    },
}

SECURITY_AND_LAB_TRIGGERS = (
    "セキュリティ", "security", "脆弱性", "bola", "認可", "sqlインジェクション", "パストラバーサル",
    "マルウェア", "malware", "ウイルス", "トロイの木馬", "ランサムウェア", "スパイウェア", "ボット",
    "キーロガー", "keylog", "表層解析", "静的解析", "動的解析", "メモリ解析", "コード解析",
    "逆アセンブル", "デコンパイル", "アンパッキング", "パッカー", "マジックナンバー", "mzヘッダ",
    "peファイル", "pefile", "strings", "ハッシュ値", "virustotal", "ioc", "c2",
    "サンドボックス", "remnux", "flare", "vmware", "virtualbox", "inetsim",
    "yara", "ssdeep", "wireshark", "tshark", "upx", "host-only", "ホストオンリー",
    "解析環境", "仮想環境", "防御コンソール", "to_model",
)

TERMINAL_CMD_PREFIXES = (
    "sudo ", "apt ", "apt-get ", "echo ", "wget ", "curl ", "python -m pip", "python-m pip",
    "pip install", "exit", "set-network", "host-only", "gedit ", "nano ",
    "auto ens33", "reset-lab", "ラボ初期化",
)

CATALOG_OR_GENRE_WORDS = (
    "1行", "一行", "json一覧", "jsonリスト", "被り", "かぶり", "既出",
    "いらないjson", "重複json", "ジャンル", "絞って", "紹介して",
    "トロッコ", "原発", "原子力", "データセンター", "地域雇用", "雪うなぎ", "価値観レーダー",
)

DEFENSE_CONSOLE_WORDS = (
    "コンソール", "ダッシュボード", "防御ルール", "遮断ルール", "malware_defense", "通信を遮断",
)

SEARCH_KEYWORDS = (
    "react", "electron", "aws", "docker", "github", "flask", "fastapi", "python", "sql", "video", "ui",
    "security", "セキュリティ", "脆弱性", "bola", "malware", "マルウェア", "ubuntu", "linux",
    "inetsim", "pefile", "yara", "wireshark", "surface", "表層解析", "dynamic", "動的解析",
    "static", "静的解析", "memory", "メモリ解析", "code", "コード解析", "逆アセンブル",
    "environment", "解析環境", "remnux", "flare", "vmware", "host-only", "ホストオンリー", "sandbox", "サンドボックス",
    "トロッコ", "価値観", "功利主義", "義務論", "原発", "データセンター", "雇用", "排熱", "雪うなぎ",
    "法律", "下請法", "労働", "メンタル", "限界", "疲れた", "終わらない", "スケジュール", "理不尽", "ガントチャート",
)


def is_terminal_command(message: str) -> bool:
    cleaned = str(message or "").strip().lstrip("$#").strip().lower()
    return cleaned.startswith(TERMINAL_CMD_PREFIXES)


def is_security_or_lab_topic(message: str, is_continuation: bool = False, has_last_topic: bool = False) -> bool:
    lower = str(message or "").lower().strip()
    if not lower:
        return False
    if has_last_topic and is_continuation:
        return True
    if is_terminal_command(lower):
        return True
    return any(trig in lower for trig in SECURITY_AND_LAB_TRIGGERS)


def is_genre_or_catalog_query(message: str) -> bool:
    lower = str(message or "").lower()
    if is_terminal_command(lower):
        return False
    return any(w in lower for w in CATALOG_OR_GENRE_WORDS)


def is_defense_console_request(message: str) -> bool:
    lower = str(message or "").lower()
    return any(w in lower for w in DEFENSE_CONSOLE_WORDS)


def detect_genres(message: str) -> List[str]:
    lower = str(message or "").lower()
    return [
        genre_key
        for genre_key, info in GENRE_DEFINITIONS.items()
        if any(trig.lower() in lower for trig in info["triggers"])
    ]


def extract_search_keywords(message: str) -> List[str]:
    lower = str(message or "").lower()
    return [kw for kw in SEARCH_KEYWORDS if kw.lower() in lower]