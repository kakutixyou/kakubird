#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
backend/api/services/handlers/ChatHandler/explanation_formatter.py
ナレッジJSONの検索・カタログ監査・日本語解説生成・『続けて』のステップ管理モジュール
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from .routing_rules import GENRE_DEFINITIONS, detect_genres, extract_search_keywords


class UniversalExplanationFormatter:
    """
    ChatHandler から「ナレッジ検索・カタログ監査・日本語への翻訳整形・『続けて』の段階展開」
    の責務を引き受ける専用クラス。

    single_floor_mode=True の場合、多階層分割（「続けて」誘導や2F以降への遷移）を無効化し、
    常に1階（単一ページ完結）で表示する。
    """

    CONTINUATION_TRIGGERS = (
        "続けて", "説明を続けて", "続きを", "続き", "つづけて",
        "もっと教えて", "次は", "次は何", "次", "詳細を教えて", "もうちょっと詳しく",
    )

    BEGINNER_TRIGGERS = (
        "わかりやすく", "分かりやすく", "簡単", "初心者", "噛み砕いて", "1から", "一から", "教えて",
    )

    DEFAULT_CONCEPT_DICT: Dict[str, str] = {
        "セキュリティ": "情報の機密性・完全性・可用性を守り、不正アクセスや情報漏洩を防ぐ設計と対策",
        "脆弱性": "プログラムの設計ミスや設定不備によって生じるセキュリティ上の弱点（BOLAやSQLiなど）",
        "bola": "IDを書き換えることで他人のデータに不正アクセスできてしまう認可不備の脆弱性",
        "表層解析": "ファイルを実行せず外側からMZヘッダや文字列(strings)、ハッシュ値を調べる手法",
        "静的解析": "逆アセンブル等でプログラムを実行せずに内部コード構造を読み解く手法",
        "動的解析": "隔離環境(サンドボックス)で実際に動かして通信や挙動を観察する手法",
        "メモリ解析": "実行中のメモリをダンプしてパッカー(難読化)解除後の真のコードを暴く手法",
        "逆アセンブル": "機械語を人間やAIが読めるアセンブリ言語に変換する技術",
        "inetsim": "マルウェアの通信を騙して受け止めるダミーインターネット局",
        "host-only": "仮想マシンを外部ネットから切り離してウイルスの逃亡を防ぐ隔離設定",
        "remnux": "マルウェア解析ツールが詰まったLinuxディストリビューション",
        "flare": "Windows用のマルウェア解析特化環境",
        "pefile": "Windows実行ファイル(PE)の構造をPythonで解剖するライブラリ",
    }

    def __init__(
        self,
        knowledge_dir: str,
        knowledge_manager: Any,
        register_note_fn: Optional[Callable[..., Any]] = None,
        single_floor_mode: bool = True,
    ) -> None:
        self.knowledge_dir = knowledge_dir
        self.knowledge_manager = knowledge_manager
        self.knowledge_cache: Dict[str, Any] = {}
        self.register_note_fn = register_note_fn
        self.single_floor_mode: bool = single_floor_mode

        self.last_topic: Optional[str] = None
        self.last_explanation_step: int = 1
        self.active_custom_steps: List[str] = []
        self.co_learning_concepts: List[str] = []

    # =========================================================================
    # 1. ナレッジ検索・取得（ChatOrchestrator の loaded_knowledge + ローカル検索）
    # =========================================================================

    def resolve_knowledge_map(self, request: Any) -> Dict[str, Any]:
        """
        ChatOrchestrator / KnowledgeRouter が選別した request.loaded_knowledge を最優先で取得し、
        空の場合のみローカルの knowledge フォルダを検索して辞書化する。
        """
        loaded_list = getattr(request, "loaded_knowledge", None) or []
        knowledge_map: Dict[str, Any] = {}

        for item in loaded_list:
            if not isinstance(item, dict):
                continue
            item_id = str(item.get("id") or item.get("title") or item.get("topic") or "")
            if item_id.startswith("system/"):
                continue

            content = item.get("content")
            if isinstance(content, dict):
                knowledge_map[item_id] = content
            elif isinstance(content, str) and content.strip().startswith("{"):
                try:
                    knowledge_map[item_id] = json.loads(content)
                except Exception:
                    pass
            elif any(
                k in item
                for k in (
                    "knowledge_content",
                    "simulation_steps",
                    "audit_rules",
                    "description",
                    "summary",
                    "steps",
                    "notes",
                )
            ):
                knowledge_map[item_id or "knowledge_item"] = item

        if not knowledge_map:
            msg = getattr(request, "message", "") if hasattr(request, "message") else str(request or "")
            keywords = extract_search_keywords(msg) or ["security", "malware", "ubuntu"]
            knowledge_map = self.search_local_knowledge_dict(keywords)

        return knowledge_map

    def search_local_knowledge_dict(self, keywords: List[str]) -> Dict[str, Any]:
        if not os.path.exists(self.knowledge_dir):
            return {}

        relevant_data: Dict[str, Any] = {}
        search_pattern = os.path.join(self.knowledge_dir, "**", "*.json")
        for file_path in glob.glob(search_pattern, recursive=True):
            path_lower = file_path.lower()
            try:
                if file_path not in self.knowledge_cache:
                    with open(file_path, "r", encoding="utf-8") as f:
                        self.knowledge_cache[file_path] = json.load(f)
                data = self.knowledge_cache[file_path]
                if not isinstance(data, dict):
                    continue

                json_kws = [str(k).lower() for k in data.get("keywords", [])]
                json_cat = str(data.get("category", "")).lower()
                json_topic = str(data.get("topic", "")).lower()
                if any(
                    kw.lower() in path_lower
                    or kw.lower() in json_kws
                    or kw.lower() in json_cat
                    or kw.lower() in json_topic
                    for kw in keywords
                ):
                    relevant_data[os.path.basename(file_path)] = data
            except Exception:
                continue
        return relevant_data

    def search_local_knowledge_json_str(self, keywords: List[str]) -> str:
        data = self.search_local_knowledge_dict(keywords)
        if not data:
            return "知識データベース（knowledgeフォルダ）に該当データが見つかりません。"
        return json.dumps(data, ensure_ascii=False, indent=2)

    # =========================================================================
    # 2. 1行JSONカタログ・被り（重複）JSON検出・ジャンル別紹介
    # =========================================================================

    def scan_catalog(self, filter_genres: Optional[List[str]] = None) -> Dict[str, Any]:
        lazy_items = self.knowledge_manager.load_all_json_from_dir(self.knowledge_dir)
        seen_hashes: Dict[str, str] = {}
        seen_ids: Dict[str, str] = {}
        seen_titles: Dict[str, str] = {}
        seen_kws: List[Tuple[str, set[str]]] = []

        records: List[Dict[str, Any]] = []
        duplicates: List[Dict[str, Any]] = []

        allowed_cats: set[str] = set()
        allowed_trigs: set[str] = set()
        if filter_genres:
            for g in filter_genres:
                g_info = GENRE_DEFINITIONS.get(g, {})
                allowed_cats.update(c.lower() for c in g_info.get("match_categories", []))
                allowed_trigs.update(t.lower() for t in g_info.get("triggers", []))

        for item in lazy_items:
            rel_path = str(item.get("file_path") or item.rel_path)
            doc_id = str(item.get("id") or "").strip()
            title = str(
                item.get("title") or item.get("name") or item.get("topic") or Path(rel_path).stem
            ).strip()
            category = str(item.get("category") or "未分類").strip()
            desc = str(item.get("description") or item.get("summary") or "").strip()
            kws = [str(k).strip() for k in (item.get("keywords") or []) if str(k).strip()]
            kw_set = {k.lower() for k in kws}

            dup_reasons: List[str] = []
            try:
                raw_dump = json.dumps(item.data, sort_keys=True, ensure_ascii=False)
                content_hash = hashlib.md5(raw_dump.encode("utf-8")).hexdigest()
                if content_hash in seen_hashes:
                    dup_reasons.append(f"中身完全一致(元:{seen_hashes[content_hash]})")
                else:
                    seen_hashes[content_hash] = rel_path
            except Exception:
                pass

            if doc_id.lower():
                norm_id = doc_id.lower()
                if norm_id in seen_ids and seen_ids[norm_id] != rel_path:
                    dup_reasons.append(f"ID既出(元:{seen_ids[norm_id]})")
                else:
                    seen_ids[norm_id] = rel_path

            if title.lower():
                norm_title = title.lower()
                if norm_title in seen_titles and seen_titles[norm_title] != rel_path:
                    dup_reasons.append(f"題名既出(元:{seen_titles[norm_title]})")
                else:
                    seen_titles[norm_title] = rel_path

            if len(kw_set) >= 3:
                for prev_path, prev_kws in seen_kws:
                    if prev_path == rel_path:
                        continue
                    sim = len(kw_set & prev_kws) / max(1, len(kw_set | prev_kws))
                    if sim >= 0.8:
                        dup_reasons.append(f"KW{int(sim * 100)}%被り(元:{prev_path})")
                        break
                seen_kws.append((rel_path, kw_set))

            if filter_genres:
                blob = f"{rel_path} {category} {title} {desc} {' '.join(kws)}".lower()
                if not (category.lower() in allowed_cats or any(t in blob for t in allowed_trigs)):
                    continue

            status_badge = f"⚠️被り[{', '.join(dup_reasons)}]" if dup_reasons else "✅OK"
            kw_preview = ", ".join(kws[:4]) if kws else "-"
            one_line = f"[{status_badge}] `{rel_path}` | **{title}** (cat:`{category}` / kw:{kw_preview})"

            rec = {
                "file_path": rel_path,
                "id": doc_id,
                "title": title,
                "category": category,
                "description": desc,
                "keywords": kws,
                "is_duplicate": bool(dup_reasons),
                "duplicate_reasons": dup_reasons,
                "one_line": one_line,
                "data": item.data if isinstance(item.data, dict) else {},
            }
            records.append(rec)
            if dup_reasons:
                duplicates.append(rec)

        return {
            "records": records,
            "duplicates": duplicates,
            "unique_records": [r for r in records if not r["is_duplicate"]],
        }

    def build_elevator_response(
        self,
        knowledge: Dict[str, Any],
        floor: int,
    ) -> Tuple[str, Any]:
        # 1階固定モード時は常に 1F のみを扱う
        if self.single_floor_mode:
            floor = 1

        if type(floor) is not int or floor < 1:
            raise ValueError("無効な階番号です。")

        elevator = knowledge.get("elevator")

        if not isinstance(elevator, dict):
            raise ValueError("エレベーター教材ではありません。")

        knowledge_id = str(knowledge.get("id") or "")

        raw_floors = elevator.get("floors", {})
        floors = {}

        if isinstance(raw_floors, dict):
            for key, value in raw_floors.items():
                if not isinstance(value, dict):
                    continue
                try:
                    number = int(str(key).rstrip("Ff"))
                except ValueError:
                    continue
                if number >= 1:
                    floors[number] = value

        elif isinstance(raw_floors, list):
            for item in raw_floors:
                if not isinstance(item, dict):
                    continue
                number = item.get("floor")
                if type(number) is int and number >= 1:
                    floors[number] = item

        if floor not in floors:
            return "text", {
                "message": f"{floor}Fの教材は未登録です。",
                "blocks": [],
            }

        floor_meta = floors[floor]

        all_content = knowledge.get("content", {})
        lesson = {}

        if isinstance(all_content, dict):
            matches = [
                value
                for key, value in all_content.items()
                if (
                    str(key) == f"{floor}F"
                    or str(key).startswith(f"{floor}F_")
                )
                and isinstance(value, dict)
            ]

            if len(matches) > 1:
                return "text", {
                    "message": "同じ階の教材本文が複数存在します。",
                    "blocks": [],
                }

            if matches:
                lesson = matches[0]

        floor_data = {
            **floor_meta,
            **lesson,
        }

        for key in (
            "folder_structure",
            "development_structure",
        ):
            if isinstance(floor_meta.get(key), dict):
                floor_data[key] = floor_meta[key]

        title = floor_data.get("title", f"{floor}F")
        parts = [f"## 🛗 {floor}F：{title}"]

        summary = floor_data.get("summary")
        if isinstance(summary, str) and summary:
            parts.append(summary)

        explanation = (
            floor_data.get("explanation")
            or floor_data.get("background")
        )
        if isinstance(explanation, str) and explanation:
            parts.append(explanation)

        objectives = floor_data.get("learning_objectives", [])
        if isinstance(objectives, list) and objectives:
            parts.append("### 学習目標")
            for objective in objectives:
                if isinstance(objective, str):
                    parts.append(f"- {objective}")

        steps = floor_data.get("steps", [])
        if isinstance(steps, list) and steps:
            parts.append("### 学習手順")
            for index, step in enumerate(steps, 1):
                if not isinstance(step, str):
                    continue
                if "```" in step:
                    parts.append(step)
                else:
                    parts.append(f"{index}. {step}")

        for key in (
            "contract",
            "integration_checks",
            "entry_points",
            "log_demo",
            "pass_condition",
        ):
            value = floor_data.get(key)
            if not value:
                continue
            parts.append(f"### {key}")
            if isinstance(value, str):
                parts.append(value)
            else:
                parts.append(
                    "```json\n"
                    + json.dumps(value, ensure_ascii=False, indent=2)
                    + "\n```"
                )

        blocks = []
        for feature in (
            "folder_structure",
            "development_structure",
        ):
            structure = floor_data.get(feature)
            if not isinstance(structure, dict):
                continue
            if structure.get("enabled") is False:
                continue
            blocks.append({
                "id": f"{knowledge_id}:{floor}:{feature}",
                "type": "FolderStructureBlock",
                "component": "FolderStructureBlock",
                "data": {
                    **structure,
                    "knowledge_id": knowledge_id,
                    "floor": floor,
                    "structure_id": structure.get("structure_id", feature),
                },
            })

        if self.single_floor_mode:
            max_floor = 1
            floor_list = [
                {
                    "floor": 1,
                    "label": floor_meta.get("label", "1F"),
                    "title": floor_meta.get("title", "1F"),
                    "summary": floor_meta.get("summary", ""),
                    "focusFiles": floor_meta.get("focusFiles", []),
                    "has_folder_structure": isinstance(floor_meta.get("folder_structure"), dict),
                }
            ]
            has_prev = False
            has_next = False
        else:
            declared_max = elevator.get("max_floor")
            max_floor = max(floors)
            if type(declared_max) is int and declared_max >= 1:
                max_floor = max(max_floor, declared_max)

            floor_list = []
            for number, item in sorted(floors.items()):
                floor_list.append({
                    "floor": number,
                    "label": item.get("label", f"{number}F"),
                    "title": item.get("title", f"{number}F"),
                    "summary": item.get("summary", ""),
                    "focusFiles": item.get("focusFiles", []),
                    "has_folder_structure": isinstance(item.get("folder_structure"), dict),
                })
            has_prev = any(n < floor for n in floors)
            has_next = any(n > floor for n in floors)

        return "elevator", {
            "message": "\n\n".join(parts),
            "elevator": {
                "knowledge_id": knowledge_id,
                "topic": elevator.get(
                    "topic",
                    knowledge.get("name", "知識エレベーター"),
                ),
                "current_floor": floor,
                "max_floor": max_floor,
                "has_prev": has_prev,
                "has_next": has_next,
                "floors": floor_list,
            },
            "blocks": blocks,
        }

    def build_genre_or_catalog_response(self, message: str) -> Tuple[str, Any]:
        lower = message.lower()
        detected_genres = detect_genres(message)
        only_dup = any(w in lower for w in ("被り", "かぶり", "既出", "いらない", "重複"))
        want_one_line = any(w in lower for w in ("1行", "一行", "json一覧", "jsonリスト"))

        scan = self.scan_catalog(filter_genres=detected_genres if detected_genres else None)
        genre_labels = [GENRE_DEFINITIONS[g]["label"] for g in detected_genres]
        genre_header = " ／ ".join(genre_labels) if genre_labels else "全ジャンル横断"

        if only_dup:
            dups = scan["duplicates"]
            if not dups:
                return "text", {
                    "message": f"✅ **{genre_header}** の中に、既出・被りと判定されたJSONはありませんでした！（全 {len(scan['records'])} 件ユニーク）",
                    "blocks": [],
                }
            lines = [f"{i:02d}. {d['one_line']}" for i, d in enumerate(dups, 1)]
            return "text", {
                "message": f"### 🚨 既出・被りJSON一覧（対象: {genre_header}）\n\n" + "\n".join(lines) + f"\n\n💡 合計 **{len(dups)}件**",
                "blocks": [],
            }

        if want_one_line:
            recs = scan["records"]
            if not recs:
                return "text", {"message": f"🔍 指定ジャンル（{genre_header}）のJSONは未登録です。", "blocks": []}
            lines = [f"{i:02d}. {r['one_line']}" for i, r in enumerate(recs, 1)]
            return "text", {
                "message": f"### 📚 ナレッジJSON 1行カタログ（対象: {genre_header}）\n\n" + "\n".join(lines),
                "blocks": [],
            }

        unique_recs = scan["unique_records"]
        intro_lines = [f"### 🎯 ジャンル絞り込み紹介：【{genre_header}】"]
        if unique_recs:
            for r in unique_recs[:5]:
                intro_lines.append(f"#### 📄 {r['title']} (`{r['file_path']}`)")
                if r["description"]:
                    intro_lines.append(f"・**概要**: {r['description']}")
                intro_lines.append("")
        elif "ethics_trolley" in detected_genres:
            intro_lines.append(
                "1. **🏭 データセンターの地域雇用創出**: 排熱を利用した陸上養殖（美唄市の雪うなぎ等）、24時間設備保守エンジニア採用、リファービッシュ工場併設。\n"
                "2. **⚡ 原発・電力問題の双方向尊重**: 安定供給と安全・環境配慮の双方の価値観を肯定し、Green AI（省電力設計）を推進する。"
            )

        if "ethics_trolley" in detected_genres and any(w in lower for w in ("レーダー", "スタジオ", "ダッシュボード", "診断")):
            return "to_model_studio", {
                "type": "to_model_studio",
                "response_type": "to_model_studio",
                "active_page": "values",
                "message": "\n".join(intro_lines),
                "data": {"detected_genres": detected_genres},
            }

        return "text", {"message": "\n".join(intro_lines), "blocks": []}

    # =========================================================================
    # 3. 日本語解説フォーマット ＆ 「続けて」の段階展開（1階固定モード対応）
    # =========================================================================

    def is_continuation(self, message: str) -> bool:
        clean = str(message or "").strip().replace(" ", "").replace(" ", "").lower()
        return any(trig in clean for trig in self.CONTINUATION_TRIGGERS)

    def update_co_learning(
        self, message: str, knowledge_map: Optional[Dict[str, Any]] = None
    ) -> Tuple[int, List[str]]:
        merged = dict(self.DEFAULT_CONCEPT_DICT)
        if isinstance(knowledge_map, dict):
            for data in knowledge_map.values():
                if isinstance(data, dict) and isinstance(data.get("concepts"), dict):
                    for k, v in data["concepts"].items():
                        merged[str(k).lower()] = str(v)

        lower = str(message or "").lower()
        newly_learned: List[str] = []
        for kw, desc in merged.items():
            if kw in lower and kw not in self.co_learning_concepts:
                self.co_learning_concepts.append(kw)
                newly_learned.append(f"**{kw}**（{desc}）")
                if callable(self.register_note_fn):
                    try:
                        self.register_note_fn(
                            title=f"共同学習メモ：{kw}",
                            content=desc,
                            category="co_learning",
                            tags=["共同学習", kw, "To_model"],
                        )
                    except Exception:
                        pass

        level = min(100, max(15 if newly_learned else 0, len(self.co_learning_concepts) * 15))
        return level, newly_learned

    def format_explanation(self, user_msg: str, knowledge_map: Dict[str, Any]) -> str:
        # 1階固定モード時: 「続けて」が入力されても別の階へ飛ばず安全に案内する
        if self.is_continuation(user_msg):
            if self.single_floor_mode:
                topic_label = f"「{self.last_topic}」" if self.last_topic else "現在のトピック"
                return (
                    f"📌 **1階固定モード（単一ページ完結表示）** が有効です。\n"
                    f"{topic_label}の内容はすでに1ページにまとめて表示済みのため、次の階への自動移動は行いません。\n"
                    "詳しく知りたいキーワードや別の質問をそのまま入力してください✨"
                )

            if not self.last_topic:
                return (
                    "🌱 **To_model**: 「まだ直前の話題の記録がないため、私にとっては**初めての内容**になります！✨\n"
                    "どのテーマ（セキュリティ、システム設計など）についてお話ししましょうか？」"
                )
            self.last_explanation_step += 1
            return self._build_continuation_step(self.last_explanation_step)

        is_beginner = any(w in user_msg for w in self.BEGINNER_TRIGGERS)
        level, newly_learned = self.update_co_learning(user_msg, knowledge_map)
        blocks: List[str] = []
        detected_title: Optional[str] = None
        self.active_custom_steps = []

        for filename, data in (knowledge_map or {}).items():
            if not isinstance(data, dict) or str(filename).startswith("system/"):
                continue
            title = str(data.get("name") or data.get("title") or data.get("topic") or filename)
            if not detected_title:
                detected_title = title

            if not self.single_floor_mode:
                if isinstance(data.get("continuation_steps"), list) and not self.active_custom_steps:
                    self.active_custom_steps = [
                        str(s) for s in data["continuation_steps"] if str(s).strip()
                    ]

            analogy = data.get("analogy", "")
            summary = (
                data.get("beginner_summary")
                or data.get("description")
                or data.get("summary")
                or ""
            )
            content = data.get("knowledge_content", {})
            audit_rules = data.get("audit_rules", [])
            steps = data.get("steps", [])
            notes = data.get("notes", [])

            section = [f"### {'🔰' if is_beginner else '📘'} {title}{'（やさしい解説モード）' if is_beginner else ''}"]
            if analogy:
                section.append(f"💡 **イメージで例えると**\n{analogy}")
            if summary:
                section.append(f"📝 **概要・ポイント**\n{summary}")

            if isinstance(steps, list) and steps:
                step_lines: List[str] = []
                for idx, st in enumerate(steps, 1):
                    if isinstance(st, str) and st.strip():
                        step_lines.append(f"  {idx}. {st.strip()}")
                    elif isinstance(st, dict):
                        st_title = st.get("title") or f"ステップ {st.get('step', idx)}"
                        st_detail = st.get("detail") or st.get("action") or ""
                        step_lines.append(f"  {idx}. **{st_title}**: {st_detail}".rstrip(": "))
                if step_lines:
                    section.append("🧭 **手順・ステップ**\n" + "\n".join(step_lines))

            if isinstance(notes, list) and notes:
                note_lines = [f"  ・{str(n).strip()}" for n in notes if str(n).strip()]
                if note_lines:
                    section.append("📌 **注意点・補足**\n" + "\n".join(note_lines))

            if isinstance(audit_rules, list) and audit_rules:
                rules_txt = [
                    f"  ・**[{r.get('severity', 'INFO')}] {r.get('category')}**: {r.get('advice')}"
                    for r in audit_rules[:4]
                    if isinstance(r, dict)
                ]
                if rules_txt:
                    section.append("🛡️ **セキュリティチェック項目**\n" + "\n".join(rules_txt))

            if isinstance(content, dict):
                details = [
                    f"  ・**{k}**: {v.get('definition') or v.get('description') or v.get('summary')}"
                    for k, v in list(content.items())[:4]
                    if isinstance(v, dict) and (v.get("definition") or v.get("description") or v.get("summary"))
                ]
                if details:
                    section.append("🔍 **主な構成要素**\n" + "\n".join(details))

            blocks.append("\n\n".join(section))

        if not blocks:
            detected_title = "セキュリティとマルウェア解析の基礎"
            blocks.append(
                "### 🔰 セキュリティとマルウェア解析の基礎（やさしい解説モード）\n\n"
                "💡 **イメージで例えると**\n"
                "アプリのセキュリティは『家の鍵と部屋の仕切り（認可・BOLA対策）』、解析環境は『外に漏れない無菌室（Host-Onlyラボ）』です。\n\n"
                "🔍 **基本の4ステップ**\n"
                "  1. **表層解析・初期点検**: ハッシュ値やMZヘッダ、APIの認可設定を外側から確認する。\n"
                "  2. **動的解析・通信監視**: 隔離環境とダミー局（INetSim）で挙動と通信を観察する。\n"
                "  3. **静的・コード解析**: プログラム構造を読み解き、根本的な脆弱性を特定する。\n"
                "  4. **メモリ解析・多層防御**: メモリ上の展開データ確認と、RLS・レート制限による保護を適用する。"
            )

        self.last_topic = detected_title or "セキュリティ・マルウェア解析"
        self.last_explanation_step = 1

        if self.single_floor_mode:
            learned_note = (
                f"新しく {', '.join(newly_learned)} を学習ノートに記録しました！"
                if newly_learned
                else "1ページ完結モードで要点を整理しました！"
            )
            return (
                "\n\n---\n\n".join(blocks)
                + f"\n\n---\n🌱 **【To_model 共同学習ノート（習熟度 {level}%）】**\n"
                + f"「{learned_note} 別の質問もそのまま聞いてくださいね✨」"
            )

        learned_note = (
            f"新しく {', '.join(newly_learned)} を学習ノートに記録しました！"
            if newly_learned
            else "知識ノートを整理しました！（『続けて』と入力すると次のステップを解説します）"
        )
        return (
            "\n\n---\n\n".join(blocks)
            + f"\n\n---\n🌱 **【To_model 共同学習ノート（習熟度 {level}%）】**\n"
            + f"「{learned_note}\n続きは**『続けて』**、ラボ練習は `$ sudo apt update` と入力してください✨」"
        )

    def _build_continuation_step(self, step: int) -> str:
        idx = step - 2
        if 0 <= idx < len(self.active_custom_steps):
            return self.active_custom_steps[idx]

        guides = {
            2: (
                f"### ⏩ {self.last_topic}（ステップ 2：表層解析とAPIの初期点検）\n\n"
                "1. **ハッシュ値とMZヘッダ確認**: `sha256sum` や `pefile` で実行ファイルの構造を調べます。\n"
                "2. **API認可と入力の点検**: ID指定エンドポイントの所有者確認（BOLA対策）やSQLバインド変数を点検します。\n\n"
                "🌱 **To_model**: 「さらに続きを見るなら、もう一度**『続けて』**と声をかけてくださいね✨」"
            ),
            3: (
                f"### ⏩ {self.last_topic}（ステップ 3：動的解析と通信監視）\n\n"
                "1. **ネットワーク隔離（Host-Only）**: 仮想環境を外部から切り離し、`INetSim` と `Wireshark` で通信を捕捉します。\n"
                "2. **異常アクセス遮断**: 短時間の大量エラー（404/401連発）をレート制限でブロックします。\n\n"
                "🌱 **To_model**: 「次は最終ステップ『静的コード解析・多層防御』です！**『続けて』**で進みます📝」"
            ),
        }
        return guides.get(
            step,
            (
                f"### ⏩ {self.last_topic}（ステップ {step}：静的コード解析と多層防御の完成）\n\n"
                "1. **コード・メモリ解析**: 難読化されたロジックやメモリ展開後の挙動を確認します。\n"
                "2. **多層防御の適用**: DB層のRLSとアプリ層の認可・WAF/iptablesルールを組み合わせて保護を完了します。\n\n"
                "🌱 **To_model**: 「これで全ステップ完了です！『防御コンソールを開いて』でダッシュボードも確認できます🛡️」"
            ),
        )