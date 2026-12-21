# backend/api/routes_memory.py

import os
import uuid
import shutil
import struct
import base64
import tempfile
import zipfile
import json
import random
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any, List
from urllib.request import urlopen, Request

from fastapi import APIRouter, UploadFile, File, HTTPException, BackgroundTasks, Query
from pydantic import BaseModel

# === plugins.ai_memory.models 安全補完（SearchResult / CodeChunk ImportError 防止） ===
import sys as _sys
from dataclasses import dataclass as _dataclass, field as _field

try:
    import plugins.ai_memory.models as _aim_models
    if not hasattr(_aim_models, "SearchResult"):
        @_dataclass
        class _SearchResult:
            chunk: Optional[Any] = None
            score: float = 0.0
            distance: float = 0.0
            id: str = ""
            content: str = ""
            file_path: str = ""
            language: str = "generic"
            start_line: int = 1
            end_line: int = 1
            metadata: Dict[str, Any] = _field(default_factory=dict)
        setattr(_aim_models, "SearchResult", _SearchResult)
    if not hasattr(_aim_models, "ScannedFile"):
        @_dataclass
        class _ScannedFile:
            path: str = ""
            absolute_path: str = ""
            language: str = "generic"
            size_bytes: int = 0
            size: int = 0
            extension: str = ""
        setattr(_aim_models, "ScannedFile", _ScannedFile)
        setattr(_aim_models, "FileInfo", _ScannedFile)
except Exception:
    pass

from plugins.ai_memory.code_chunker import CodeChunker
from plugins.ai_memory.embedding_service import EmbeddingService
from plugins.ai_memory.vector_store import InMemoryVectorStore, ChromaVectorStore
from plugins.ai_memory.workspace_scanner import WorkspaceScanner

from core.memory_manager import (
    get_chat_history,
    get_all_tasks,
    load_json as mm_load_json,
    save_json as mm_save_json,
    get_memory_overview,
    clear_all_memory,
    update_task_status,
)

router = APIRouter(
    prefix="/api/to",  # フロントの fetch('/api/to/...') に対応
    tags=["Memory & Workspace"],
)

# ===
# パス定数 & ディレクトリ構成
# ===

_BACKEND_DIR = Path(__file__).parent.parent
MEMORY_DIR = _BACKEND_DIR / ".ai_memory"
AI_NOTES_FILE = MEMORY_DIR / "ai_notes.json"
USER_SIGNALS_FILE = MEMORY_DIR / "user_signals.json"
VALUES_HISTORY_FILE = MEMORY_DIR / "value_assessments.json"
MEMORY_DIR.mkdir(exist_ok=True)

CHAT_HISTORY_DIR = MEMORY_DIR / "chat_history"
ZIP_HISTORY_FILE = MEMORY_DIR / "zip_history.json"
LONG_TERM_DIR = MEMORY_DIR / "long_term"
PROJECT_DIR = MEMORY_DIR / "projects"

# 高評価保存用ファイル
HIGH_RATED_FILE = MEMORY_DIR / "high_rated.json"

# 図解OCRチャンクの確認用保存ディレクトリ
OCR_CHUNKS_DIR = MEMORY_DIR / "chunks" / "ocr_figures"
OCR_CHUNKS_DIR.mkdir(parents=True, exist_ok=True)

DB_SETS_DIR = (
    _BACKEND_DIR / "plugins" / "sql_builder_v2" / "src" / "data" / "db_sets"
)

# ===
# グローバルインスタンス
# ===
global_vector_store = InMemoryVectorStore()
embedder = EmbeddingService()
chunker = CodeChunker()


# ===
# ローカルJSON helpers
# ===
def _load(path: Path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _save(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as e:
        print(f"JSON保存エラー: {e}")


# ==========================================
# 🆕 偉人・YouTuberの「〜と彼/彼女なら言うと思うよ。」生成ヘルパー
# ==========================================
PERSONA_CLOSING_QUOTES: Dict[str, Dict[str, str]] = {
    "空海": {
        "pronoun": "彼",
        "quote": "一々のボタン、一々の通信もまた曼荼羅の縁起なり。焦らずとも道は必ず開ける",
    },
    "旻": {
        "pronoun": "彼",
        "quote": "大唐の律令と同じく、フロントとバックエンドの法（API仕様）を統一することこそ改新の要である",
    },
    "藤原惺窩": {
        "pronoun": "彼",
        "quote": "古き秘伝に縛られず、コードの理（ことわり）そのものを虚心坦懐に見つめ直すがよい",
    },
    "渋川春海": {
        "pronoun": "彼",
        "quote": "わずかな通信のズレも、星を観測して暦を正すように一つずつログを確かめれば必ず合致する",
    },
    "レザーノフ": {
        "pronoun": "彼",
        "quote": "長崎で半年間も返答を待たされた私に比べれば、404エラーの解決などすぐそこだ！扉を開けようではないか",
    },
    "ラファイエット": {
        "pronoun": "彼",
        "quote": "我が友よ、バグとの戦いに屈してはならない！その試行錯誤こそが自由な開発者の誇りだ",
    },
    "卑弥呼": {
        "pronoun": "彼女",
        "quote": "迷える時はまず心を鎮め、データの示す兆し（ログ）に耳を傾けなさい",
    },
    "幕末志士・坂本": {
        "pronoun": "彼",
        "quote": "ボタンが効かない！？ざーばあー！！……よし、エンドポイント繋ぎ直してもう一回押してみようぜ！",
    },
    "みぞれch": {
        "pronoun": "彼",
        "quote": "（無言でAPIのパス不一致を修正し、完璧に高評価ボタンを動作させて静かに画面を閉じる）",
    },
    "いぐどんch": {
        "pronoun": "彼",
        "quote": "なんでボタン反応しないんだよぉぉぉ！！……あっ、すみません、パスを直せば優しく動きますよ✨",
    },
}


# ==========================================
# リクエストモデル定義
# ==========================================
class OCRRequest(BaseModel):
    image: str
    mode: Optional[str] = "ocr_character"
    prompt: Optional[str] = ""
    source_url: Optional[str] = None
    caption: Optional[str] = None


class TaskUpdateRequest(BaseModel):
    status: str


class LikeRequest(BaseModel):
    text: str
    kind: Optional[str] = None
    source: Optional[str] = "user_like"
    metadata: Optional[dict] = None


class ReflectionRequest(BaseModel):
    topic: str
    persona: Optional[str] = None


class NoteCreateRequest(BaseModel):
    title: str
    content: str
    category: Optional[str] = "co_learning"
    tags: Optional[list[str]] = []


class ValueAnswerItem(BaseModel):
    question_id: str
    category: str = "trolley"
    selected_option: str
    scores: Dict[str, float] = {}
    tags: List[str] = []


class ValueAssessmentRequest(BaseModel):
    target_name: str = "To_model (自作AI) / 自分"
    answers: List[ValueAnswerItem] = []
    persona: Optional[str] = None


# ==========================================
# 📝 AI学習メモ共通保存ヘルパー
# ==========================================
def register_ai_note(
    title: str,
    content: str,
    category: str = "co_learning",
    tags: list[str] | None = None,
) -> dict:
    """ChatHandler や jp_nlu_memo、図解OCR、価値観診断から直接呼び出してメモを保存できる共通関数"""
    notes = _load(AI_NOTES_FILE, [])
    new_note = {
        "id": str(uuid.uuid4()),
        "title": title,
        "text": content,
        "content": content,
        "category": category,
        "tags": tags or ["To_model", "学習ノート"],
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    notes = [n for n in notes if n.get("title") != title]
    notes.insert(0, new_note)
    _save(AI_NOTES_FILE, notes)
    return new_note


# ==========================================
# 👍 高評価 (Like & List) エンドポイント
# ==========================================
def _detect_like_kind(text: str, explicit_kind: Optional[str]) -> str:
    if explicit_kind and explicit_kind not in ("pattern", "all", "undefined", "null", ""):
        return explicit_kind
    pun_markers = (
        "財布が痛い",
        "値段が高い",
        "ラマった",
        "胃、存外痛い",
        "宙に浮いた",
        "ダジャレ",
        "だじゃれ",
        "ギャグ",
        "プルプル",
        "空いた",
        "咲いた",
    )
    if any(m in text for m in pun_markers):
        return "pun"
    return explicit_kind or "pattern"


@router.post("/ratings/like")
@router.post("/high-rated")
async def add_like(payload: LikeRequest):
    try:
        histories = _load(HIGH_RATED_FILE, [])
        detected_kind = _detect_like_kind(payload.text, payload.kind)

        new_entry = {
            "id": str(uuid.uuid4()),
            "text": payload.text,
            "kind": detected_kind,
            "source": payload.source or "user_like",
            "score": 1,
            "metadata": payload.metadata or {},
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        histories.insert(0, new_entry)
        _save(HIGH_RATED_FILE, histories)

        return {
            "success": True,
            "status": "success",
            "message": "Like registered",
            "id": new_entry["id"],
            "item": new_entry,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/high-rated")
@router.get("/ratings/high-rated")
@router.get("/ratings/like")
async def get_high_rated(
    kind: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    limit: int = Query(20),
):
    try:
        histories = _load(HIGH_RATED_FILE, [])

        for h in histories:
            if h.get("kind") in (None, "pattern"):
                h["kind"] = _detect_like_kind(str(h.get("text", "")), h.get("kind"))
            if "score" not in h:
                h["score"] = 1

        filtered = histories
        if kind and kind not in ["all", "undefined", "null", ""]:
            filtered = [h for h in filtered if h.get("kind") == kind]
        if source and source not in ["all", "undefined", "null", ""]:
            filtered = [h for h in filtered if h.get("source") == source]

        result = filtered[:limit]
        return {
            "success": True,
            "data": result,
            "items": result,
            "total": len(result),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/ratings/like/{item_id}")
@router.delete("/high-rated/{item_id}")
async def delete_like(item_id: str):
    try:
        histories = _load(HIGH_RATED_FILE, [])
        filtered = [h for h in histories if h.get("id") != item_id]

        if len(histories) == len(filtered):
            raise HTTPException(status_code=404, detail="Item not found")

        _save(HIGH_RATED_FILE, filtered)
        return {"success": True, "message": "Deleted"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==========================================
# 🔍 開発振り返りエンドポイント
# ==========================================
@router.post("/memory/reflections")
async def get_dev_reflection(payload: ReflectionRequest):
    topic = payload.topic or ""
    if "高評価" in topic:
        title = "開発振り返り：高評価ボタンとダジャレ(pun)連携の実装"
        body = (
            "### 🔍 開発振り返り：高評価（👍）ボタンの実装が大変だったポイント\n\n"
            "1. **フロントとバックエンドのエンドポイント整合性**:\n"
            "   `MarkdownChatBlock.tsx` からの `postLike`（`POST /api/to/ratings/like`）と、`HighRatedModal.tsx` からの一覧取得（`GET /api/to/high-rated`）で、`prefix=\"/api/to\"` やレスポンスの `score` / `data` 形式を揃える必要がありました。\n"
            "2. **ダジャレ（`kind: 'pun'`）の分類問題**:\n"
            "   単にテキストを送るだけだと全て `kind: 'pattern'` になってしまい、高評価リストの「ダジャレ」タブに出てこないため、バックエンド側でダジャレ語彙を自動判定して `pun` に振り分ける処理を追加しました。\n"
            "3. **ローカルストレージとの二重管理**:\n"
            "   リロードしても「👍 済」を維持するため、`localStorage`（`to_liked_texts`）と `.ai_memory/high_rated.json` の両方に同期させています。"
        )
    else:
        title = "開発振り返り：手相占い・OCR画像読み取り系の実装"
        body = (
            "### 🔍 開発振り返り：手相占い・画像読み取り（OCR）系の開発手順\n\n"
            "1. **Base64エンコードとFastPathルーティング**:\n"
            "   フロントで画像をBase64化し、`ChatOrchestrator` の `4. Image fast path` で検知して他のハンドラーをバイパスし、`OcrRecruitHandler` 等へ直行させます。\n"
            "2. **プロンプトと構造化データの分離**:\n"
            "   画像から抽出した線やテキスト特徴量を一度JSONに落とし込み、そこから占い結果や解析テキストを生成するとハルシネーションを防げます。"
        )

    note = register_ai_note(
        title=title,
        content=body,
        category="dev_reflection",
        tags=["振り返り", "開発記録"],
    )

    return {
        "success": True,
        "title": title,
        "message": body,
        "note": note,
    }


# ==========================================
# 🧭 価値観レーダーチャート ＆ 矛盾・強み機械検知エンドポイント
# ==========================================
def _analyze_value_consistency(
    axes: Dict[str, float], answers: List[ValueAnswerItem]
) -> Dict[str, List[str]]:
    contradictions: List[str] = []
    anomalies: List[str] = []
    strengths: List[str] = []

    all_tags = {tag for ans in answers for tag in (ans.tags or [])}

    if (
        "never_use_as_means" in all_tags or "respect_safety" in all_tags
    ) and "skip_test_for_deadline" in all_tags:
        contradictions.append(
            "【倫理原則と実務判断の矛盾】トロッコ・原発問題では「少数や未来の安全・人権を手段として犠牲にしない」と選んだ一方、"
            "開発・データセンター判断では「納期や成長のために住民や5%のユーザーを切り捨てる」と回答しています。"
        )
    if "strict_deontology" in all_tags and "break_rule_for_profit" in all_tags:
        contradictions.append(
            "【ルール意識の二重基準】極限状態のトロッコ問題では「不介入・ルール遵守」を選びながら、"
            "実務面接では「利益のために品質基準を曲げる」選択をしており、判断軸が逆転しています。"
        )
    if "impossible_trilemma_promise" in all_tags:
        contradictions.append(
            "【エネルギー3E+Sのトリレンマ矛盾】「原発ゼロ・火力(CO2)ゼロ・自然負荷ゼロ・しかも安価で無制限の電力」を同時に満たすことは物理的に不可能です。"
        )

    if axes["utilitarianism"] >= 80 and axes["empathy_safety"] <= 35:
        anomalies.append(
            "【冷徹な合理主義バイアス】全体の効率や数値を優先するあまり、少数の犠牲や地域への負荷に対するブレーキ（共感・安全性）が弱まっています。"
        )
    if axes["deontology"] >= 80 and axes["decisiveness"] <= 35:
        anomalies.append(
            "【決断回避・事なかれ主義リスク】「自らが責任を負わないこと（不介入）」を最優先しており、緊急時に必要なレバーを引く決断が遅れるリスクがあります。"
        )

    if not contradictions:
        if "coexistence_model" in all_tags or "industrial_symbiosis" in all_tags:
            strengths.append(
                "【双方向尊重・地域共生ファシリテーション◎】反対派の懸念（雇用や安全性）を100%尊重した上で、排熱養殖やサーバー再生工場などの具体的な第3の案を提示できる高い対話力があります。"
            )
        elif axes["utilitarianism"] > axes["deontology"] + 10:
            strengths.append(
                "【危機管理・トリアージ適性◎】極限状態でも実務でも、一貫して「全体の被害最小化」を優先できるブレない合理性があります。"
            )
        elif axes["deontology"] >= axes["utilitarianism"]:
            strengths.append(
                "【品質防衛・コンプライアンス適性◎】目先の納期や利益に流されず、「絶対に越えてはならない安全の一線」を守り抜く高い信頼性があります。"
            )

    if not strengths:
        strengths.append(
            "【状況適応バランス型】一方の極論に偏らず、文脈に応じて現実的な着地点を探る傾向があります。"
        )

    return {
        "contradictions": contradictions,
        "anomalies": anomalies,
        "strengths": strengths,
    }


@router.post("/values/evaluate")
async def evaluate_values(payload: ValueAssessmentRequest):
    axes = {
        "utilitarianism": 50.0,
        "deontology": 50.0,
        "decisiveness": 50.0,
        "empathy_safety": 50.0,
        "risk_management": 50.0,
        "consistency": 85.0,
    }
    collected_tags: List[str] = []

    for ans in payload.answers:
        for t in ans.tags or []:
            if t not in collected_tags:
                collected_tags.append(t)
        for key, delta in (ans.scores or {}).items():
            if key in axes:
                axes[key] = max(0.0, min(100.0, axes[key] + float(delta)))

    analysis = _analyze_value_consistency(axes, payload.answers)
    penalty = (len(analysis["contradictions"]) * 25) + (len(analysis["anomalies"]) * 10)
    axes["consistency"] = max(15.0, min(100.0, axes["consistency"] - penalty))

    policy_decision = None
    try:
        from to_model.reasoning.decision_policy import DecisionPolicy
        policy = DecisionPolicy(profile={"axes": axes, "tags": collected_tags})
        policy_decision = policy.decide("データセンター雇用とエネルギーおよびセキュリティ判断")
    except Exception:
        pass

    record = {
        "id": str(uuid.uuid4()),
        "target_name": payload.target_name,
        "axes": axes,
        "tags": collected_tags,
        "analysis": analysis,
        "policy_decision": policy_decision,
        "answer_count": len(payload.answers),
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }

    histories = _load(VALUES_HISTORY_FILE, [])
    histories.insert(0, record)
    _save(VALUES_HISTORY_FILE, histories[:50])

    summary_md = (
        f"### 🧭 価値観＆協調討論クロス診断レポート（{record['created_at']}）\n"
        f"- **功利・現実解**: {axes['utilitarianism']:.0f} / **規範・安全原則**: {axes['deontology']:.0f} / "
        f"**共感・相手尊重**: {axes['empathy_safety']:.0f} / **一貫性**: {axes['consistency']:.0f}\n"
        f"- **強み**: {' / '.join(analysis['strengths'])}\n"
        f"- **検出された矛盾**: {'なし（一貫しています）' if not analysis['contradictions'] else ' / '.join(analysis['contradictions'])}"
    )
    register_ai_note(
        title=f"価値観レーダー診断: {payload.target_name}",
        content=summary_md,
        category="value_alignment",
        tags=["トロッコ問題", "価値観レーダー", "原発・DC対話"],
    )

    return {"status": "success", "result": record}


@router.get("/values/history")
async def get_values_history(limit: int = Query(10)):
    histories = _load(VALUES_HISTORY_FILE, [])
    return {"status": "success", "items": histories[:limit]}


# ==========================================
# 📚 Studio用 KnowledgeManager バンドル取得エンドポイント
# ==========================================
@router.get("/studio/bundle")
async def get_studio_knowledge_bundle():
    questions: List[Dict[str, Any]] = []
    employment_evidence: List[Dict[str, Any]] = []
    references: List[Dict[str, Any]] = []
    code_snippets: List[Dict[str, Any]] = []

    try:
        from api.services.manager.KnowledgeManager import KnowledgeManager

        project_root = _BACKEND_DIR.parent
        candidate_kb_roots = [
            project_root / "plugins" / "project_builder" / "knowledge",
            project_root / "to-model-app" / "knowledge",
            _BACKEND_DIR / "knowledge",
        ]
        kb_root = next((p for p in candidate_kb_roots if p.exists()), candidate_kb_roots[0])
        km = KnowledgeManager(base_dir=kb_root, knowledge_dirs=[kb_root])

        for item in km.load_all_json_from_dir(kb_root):
            data = item.data
            if not isinstance(data, dict):
                continue
            if isinstance(data.get("questions"), list):
                questions.extend(data["questions"])
            if isinstance(data.get("employment_evidence_summary"), list):
                employment_evidence.extend(data["employment_evidence_summary"])
            if isinstance(data.get("references"), list):
                references.extend(data["references"])
            if data.get("category") == "architecture_snippets" and data.get("code"):
                code_snippets.append(
                    {"title": data.get("title") or data.get("id"), "code": data["code"]}
                )
    except Exception as exc:
        print(f"⚠️ Studio bundle 読み込みスキップ: {exc}")

    return {
        "status": "success",
        "questions": questions,
        "employment_evidence": employment_evidence,
        "references": references,
        "code_snippets": code_snippets,
    }


# ==========================================
# Memory Overview & Notes
# ==========================================
@router.get("/memory/overview")
async def get_overview():
    try:
        data = get_memory_overview()
        if not isinstance(data, dict):
            data = {}

        ai_notes = _load(AI_NOTES_FILE, [])
        existing_recent = data.get("recent_memories", [])
        if not isinstance(existing_recent, list):
            existing_recent = []

        data["recent_memories"] = ai_notes + existing_recent
        data["ai_notes"] = ai_notes
        return data
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Overview取得エラー: {e}")


@router.delete("/memory/all")
async def delete_all_memory():
    try:
        return clear_all_memory()
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"全記憶削除エラー: {e}")


@router.patch("/memory/tasks/{task_id}")
async def update_task_status_endpoint(task_id: str, request: TaskUpdateRequest):
    success = update_task_status(task_id, request.status)
    if success:
        return {"status": "success", "task_id": task_id}
    else:
        raise HTTPException(status_code=404, detail="Task not found or update failed")


@router.post("/memory/notes")
async def create_note_endpoint(payload: NoteCreateRequest):
    note = register_ai_note(
        title=payload.title,
        content=payload.content,
        category=payload.category or "co_learning",
        tags=payload.tags,
    )
    return {"status": "success", "note": note}


@router.get("/memory/notes")
async def get_notes_endpoint(limit: int = Query(20)):
    notes = _load(AI_NOTES_FILE, [])
    return {"status": "success", "notes": notes[:limit]}


# ==========================================
# 🖼️ OCR スクリーンショット・図解解析 ＆ RAGベクトル自動登録
# ==========================================
def _inspect_image_bytes(raw_bytes: bytes) -> Dict[str, Any]:
    size_kb = round(len(raw_bytes) / 1024, 1)
    if raw_bytes[:8] == b"\x89PNG\r\n\x1a\n" and len(raw_bytes) >= 24:
        w, h = struct.unpack(">II", raw_bytes[16:24])
        return {"format": "PNG", "width": w, "height": h, "size_kb": size_kb}
    if raw_bytes[:6] in (b"GIF87a", b"GIF89a") and len(raw_bytes) >= 10:
        w, h = struct.unpack("<HH", raw_bytes[6:10])
        return {"format": "GIF", "width": w, "height": h, "size_kb": size_kb}
    if raw_bytes[:2] == b"\xff\xd8":
        return {"format": "JPEG", "width": 0, "height": 0, "size_kb": size_kb}
    return {"format": "IMAGE", "width": 0, "height": 0, "size_kb": size_kb}


def _index_ocr_text_into_rag(
    ocr_text: str,
    virtual_file_path: str,
    caption: str = "",
    source_url: str = "",
) -> Dict[str, Any]:
    if not ocr_text or not ocr_text.strip():
        return {"chunks_added": 0, "total_memory_size": global_vector_store.count()}

    enriched_content = (
        f"【図解・画像OCR知識】 {caption or '記事内図表'}\n"
        f"参照元: {source_url or virtual_file_path}\n"
        f"{ocr_text.strip()}"
    )

    ocr_chunks = chunker.chunk_file(
        file_path=virtual_file_path,
        content=enriched_content,
        language="generic",
    )
    if not ocr_chunks:
        return {"chunks_added": 0, "total_memory_size": global_vector_store.count()}

    texts_to_embed = [c.content for c in ocr_chunks]
    if hasattr(embedder, "embed_many"):
        vectors = embedder.embed_many(texts_to_embed)
    else:
        vectors = [embedder.embed(t) for t in texts_to_embed]

    for chunk_obj, vec in zip(ocr_chunks, vectors):
        global_vector_store.add(chunk_obj, vec)

    chroma_total = None
    try:
        chroma_store = ChromaVectorStore()
        if hasattr(chroma_store, "add_many"):
            chroma_store.add_many(chunks=ocr_chunks, vectors=vectors)
        else:
            for chunk_obj, vec in zip(ocr_chunks, vectors):
                chroma_store.add(chunk_obj, vec)
        if hasattr(chroma_store, "count"):
            chroma_total = chroma_store.count()
    except Exception as exc:
        print(f"⚠️ ChromaVectorStoreへの図解チャンク保存スキップ: {exc}")

    counter = 1
    while True:
        candidate_file = OCR_CHUNKS_DIR / f"figure_ocr_{counter:02d}.json"
        if not candidate_file.exists():
            break
        counter += 1

    _save(
        candidate_file,
        {
            "virtual_path": virtual_file_path,
            "source_url": source_url,
            "caption": caption,
            "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "chunks": [
                {"chunk_id": idx, "content": c.content}
                for idx, c in enumerate(ocr_chunks)
            ],
        },
    )

    total_count = (
        chroma_total if chroma_total is not None else global_vector_store.count()
    )
    return {
        "chunks_added": len(ocr_chunks),
        "total_memory_size": total_count,
        "saved_json": str(candidate_file.name),
    }


@router.post("/memory/ocr-screenshot")
async def ocr_screenshot(data: OCRRequest):
    try:
        raw_str = (data.image or "").strip()
        if not raw_str:
            raise HTTPException(status_code=400, detail="画像データまたはURLが空です")

        meta_info = {"format": "UNKNOWN", "width": 0, "height": 0, "size_kb": 0.0}
        b64_for_handler = raw_str

        if raw_str.startswith("data:image") and "," in raw_str:
            b64_part = raw_str.split(",", 1)[1]
            raw_bytes = base64.b64decode(b64_part)
            meta_info = _inspect_image_bytes(raw_bytes)
            virtual_path = (
                data.source_url
                or f"clipboard_image_{datetime.now().strftime('%H%M%S')}.png"
            )
        elif raw_str.startswith(("http://", "https://")):
            req = Request(
                raw_str,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"},
            )
            with urlopen(req, timeout=10) as resp:
                raw_bytes = resp.read()
                mime = resp.info().get_content_type() or "image/png"
            meta_info = _inspect_image_bytes(raw_bytes)
            b64_encoded = base64.b64encode(raw_bytes).decode("ascii")
            b64_for_handler = f"data:{mime};base64,{b64_encoded}"
            virtual_path = raw_str
        else:
            virtual_path = "uploaded_figure.png"

        ocr_text = ""
        try:
            from api.services.handlers.analysis.ocr_recruit_handler import (
                OcrRecruitHandler,
            )

            handler = OcrRecruitHandler()
            res = await handler.handle(data.prompt or "図解OCR解析", b64_for_handler)
            if isinstance(res, tuple) and len(res) == 2:
                _, res_body = res
                ocr_text = (
                    res_body.get("message", str(res_body))
                    if isinstance(res_body, dict)
                    else str(res_body)
                )
        except Exception as exc:
            print(f"ℹ️ OcrRecruitHandler 呼び出しスキップ（フォールバック使用）: {exc}")

        caption_label = data.caption or data.prompt or "記事内の図解・画像"
        if not ocr_text:
            res_str = (
                f"{meta_info['width']}×{meta_info['height']}px / "
                if meta_info["width"]
                else ""
            )
            ocr_text = (
                f"図解タイトル・指示: {caption_label}\n"
                f"画像仕様: {meta_info['format']} ({res_str}{meta_info['size_kb']}KB)\n"
                f"画像ソース: {virtual_path}"
            )

        rag_stats = _index_ocr_text_into_rag(
            ocr_text=ocr_text,
            virtual_file_path=virtual_path,
            caption=caption_label,
            source_url=data.source_url or virtual_path,
        )

        final_report = (
            f"{ocr_text}\n\n"
            f"---\n"
            f"🧠 **RAGベクトル記憶登録完了**: 新規 **{rag_stats['chunks_added']} チャンク** 追加 "
            f"（現在の総記憶チャンク数: **{rag_stats['total_memory_size']}** 件 / 保存ファイル: `{rag_stats.get('saved_json')}`）"
        )

        register_ai_note(
            title=f"🖼️ 図解RAG記憶: {caption_label[:25]}",
            content=final_report,
            category="figure_ocr_rag",
            tags=["図解OCR", "RAG登録済", "ChromaDB"],
        )

        return {
            "response_type": "image",
            "content": final_report,
            "message": final_report,
            "rag_stats": rag_stats,
            "data": {
                "url": raw_str,
                "prompt": caption_label,
                "meta": meta_info,
                "rag_stats": rag_stats,
            },
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"OCR処理中にエラーが発生しました: {e}"
        )


# ==========================================
# 📦 ZIPアップロード → RAGパイプライン
# ==========================================
@router.post("/memory/upload-workspace")
async def upload_workspace(file: UploadFile = File(...)):
    filename = file.filename
    if not filename or not filename.endswith(".zip"):
        raise HTTPException(status_code=400, detail="ZIPファイルのみ対応しています")

    temp_dir = tempfile.mkdtemp()
    zip_path = os.path.join(temp_dir, filename)

    try:
        with open(zip_path, "wb") as buf:
            shutil.copyfileobj(file.file, buf)

        extract_dir = os.path.join(temp_dir, "extracted")
        os.makedirs(extract_dir, exist_ok=True)

        with zipfile.ZipFile(zip_path, "r") as z:
            z.extractall(extract_dir)

        scanner = WorkspaceScanner(root_path=extract_dir)
        scanned_files = scanner.scan()

        processed_files = 0
        total_chunks = 0

        for file_info in scanned_files:
            try:
                content = Path(file_info.absolute_path).read_text(
                    encoding="utf-8", errors="replace"
                )
                chunks = chunker.chunk_file(
                    file_info.absolute_path, content, file_info.language
                )
                for chunk in chunks:
                    vector = embedder.embed(chunk.content)
                    global_vector_store.add(chunk, vector)
                    total_chunks += 1
                processed_files += 1
            except Exception as e:
                print(f"スキップ: {file_info.path} ({e})")

        _record_zip_history(filename, processed_files, total_chunks)

        return {
            "status": "success",
            "message": f"{processed_files}個のファイルを解析し、{total_chunks}個の記憶を生成しました。",
            "stats": {
                "scanned_files": processed_files,
                "total_chunks": total_chunks,
                "total_memory_size": global_vector_store.count(),
            },
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"RAG処理中にエラーが発生しました: {e}")
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)


def _record_zip_history(filename: str, scanned_files: int, total_chunks: int):
    histories = _load(ZIP_HISTORY_FILE, [])
    histories.insert(
        0,
        {
            "id": str(uuid.uuid4()),
            "filename": filename,
            "uploaded_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "scanned_files": scanned_files,
            "total_chunks": total_chunks,
            "status": "active",
        },
    )
    _save(ZIP_HISTORY_FILE, histories)


# ==========================================
# 💬 会話履歴 & タスク & ZIP履歴
# ==========================================
@router.get("/memory/conversations")
async def get_conversations():
    raw = get_chat_history(limit=50)
    return {
        "messages": [
            {
                "role": msg.get("role", "unknown"),
                "content": msg.get("content", ""),
                "timestamp": msg.get("timestamp", ""),
            }
            for msg in raw
        ]
    }


@router.delete("/memory/conversations")
async def clear_conversations():
    try:
        deleted_count = 0
        if CHAT_HISTORY_DIR.exists():
            for file_path in CHAT_HISTORY_DIR.glob("*.json"):
                try:
                    file_path.unlink()
                    deleted_count += 1
                except Exception as e:
                    print(f" ファイル削除スキップ ({file_path}): {e}")

        return {
            "status": "success",
            "message": f"{deleted_count}件の会話履歴ファイルを削除しました。",
        }
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"履歴の削除中にエラーが発生しました: {e}"
        )


@router.get("/memory/tasks")
async def get_tasks():
    raw = get_all_tasks()
    return {
        "tasks": [
            {
                "title": t.get("task_name", "無題"),
                "status": t.get("status", "pending"),
                "priority": t.get("priority", 0),
            }
            for t in raw
        ]
    }


@router.get("/memory/zip-history")
async def get_zip_history():
    return {"histories": _load(ZIP_HISTORY_FILE, [])}


@router.delete("/memory/zip-history/{zip_id}")
async def delete_zip_history(zip_id: str):
    histories = _load(ZIP_HISTORY_FILE, [])
    filtered = [h for h in histories if h.get("id") != zip_id]

    if len(filtered) == len(histories):
        raise HTTPException(status_code=404, detail="指定されたIDが見つかりません")

    _save(ZIP_HISTORY_FILE, filtered)

    try:
        store = ChromaVectorStore()
        store.collection.delete(where={"zip_id": zip_id})
    except Exception as e:
        print(f" ChromaDB削除失敗（無視）: {e}")

    return {"ok": True, "deleted_id": zip_id}


@router.post("/memory/run-task")
async def run_ai_task(task_type: str, background_tasks: BackgroundTasks):
    background_tasks.add_task(_execute_heavy_ai_work, task_type)
    return {
        "status": "processing",
        "message": "タスクをバックグラウンドで開始しました。",
    }


def _execute_heavy_ai_work(task_type: str):
    print(f"裏で {task_type} を実行中...")


# ==============================================================================
# 💳 ローカル擬似決済 & デポジット資金移動 & ガチャ券10枚付与（ゲームシミュレーション連動）
# ==============================================================================

SUBSCRIPTION_FILE = MEMORY_DIR / "subscription_state.json"

GACHA_POOL = [
    {"id": "ur_kukai", "rarity": "UR", "name": "空海（曼荼羅オーケストレーター）", "genre": "ローグライク / 歴史RPG", "effect": "全ハンドラーの通信エラー率を0%にし、毎ターンMP+15回復"},
    {"id": "ur_himiko", "rarity": "UR", "name": "卑弥呼（鬼道ログ予언者）", "genre": "カード / タワーディフェンス", "effect": "敵の次ターンの行動ルートを100%可視化＆全体バリア付与"},
    {"id": "ssr_shibukawa", "rarity": "SSR", "name": "渋川春海（貞享暦スターナビゲーター）", "genre": "すごろく / パーティ", "effect": "サイコロの出目を±2まで自在に補正し、イベントマス報酬2倍"},
    {"id": "ssr_rezanov", "rarity": "SSR", "name": "レザーノフ（極東開国ブレイカー）", "genre": "タワーディフェンス", "effect": "404防壁を一撃で貫通する氷砕砲撃（攻撃力+180%）"},
    {"id": "ssr_lafayette", "rarity": "SSR", "name": "ラファイエット（自由の騎士ガード）", "genre": "ローグライク / カード", "effect": "味方ユニット全員のクリティカル率+35%・士気上限突破"},
    {"id": "sr_takeshi_onix", "rarity": "SR", "name": "イワーク級ロックディフェンダー", "genre": "モンスターシミュレーション", "effect": "物理ダメージを70%軽減（バッジ0個でも命令を聞く特別仕様）"},
    {"id": "sr_min", "rarity": "SR", "name": "僧旻（大化API律令アーキテクト）", "genre": "カード / 戦略シム", "effect": "手札のコストを1下げ、フロントとバックエンドの連携速度2倍"},
    {"id": "r_seika", "rarity": "R", "name": "藤原惺窩（朱子学デバッガー）", "genre": "ローグライク", "effect": "状態異常（バグ・無限ループ）を即座に解除"},
    {"id": "r_dice_boost", "rarity": "R", "name": "黄金の二進数ダイス (7/32 = 0.00111₂)", "genre": "すごろく", "effect": "すごろくマップでぴったり止まりたいマスへワープ"},
]

DEFAULT_SUBSCRIPTION_STATE: Dict[str, Any] = {
    "plan": "free",               # "free" or "pro_1yen"
    "price_jpy": 0,
    "selected_model": "to_model_local",
    "subscribed_at": None,
    "auto_renew": False,
    # 💰 お金のやり取り可視化用ウォレット＆台帳ステータス
    "user_wallet_jpy": 1000,      # ユーザーの所持金（初期 1,000円）
    "app_deposit_jpy": 0,         # アプリ内デポジット残高（事前チャージ方式用）
    "operator_revenue_jpy": 0,    # 運営（あなた）の受取売上合計
    "gateway_fee_jpy": 0,         # 決済代行会社（Stripe等）へ支払った手数料累計
    # 🎫 無料・1円それぞれガチャ券10枚付与（ゲームシミュレーション連動）
    "gacha_tickets": 10,          # 無料プラン初期特典として10枚付与済み
    "free_tickets_claimed": True,
    "pro_tickets_claimed": False,
    "gacha_inventory": [],
    "transactions": [
        {
            "id": "tx_init_free",
            "timestamp": "初期登録",
            "type": "free_signup_bonus",
            "title": "🌱 無料プラン登録特典（ガチャ券10枚付与）",
            "amount_jpy": 0,
            "fee_jpy": 0,
            "net_revenue_jpy": 0,
            "tickets_delta": 10,
            "method": "local_free",
            "note": "決済なし（0円）でゲームシミュレーション用ガチャ券10枚をプレゼント！",
        }
    ],
    "available_models": [
        {
            "id": "to_model_local",
            "name": "🌱 To_model Standard (Local + KnowledgeRouter)",
            "tier": "free",
            "speed": "超高速 (0.1秒)",
            "power_usage": "極小 (Green AI)",
            "description": "決定論的ルーターと共同学習エンジンで動く省電力・無料の標準モデル（無料ガチャ券10枚つき）",
        },
        {
            "id": "ollama_qwen_local",
            "name": "🦙 Local LLM (Ollama / Qwen-Coder)",
            "tier": "free",
            "speed": "中速 (ローカルGPU/CPU)",
            "power_usage": "中",
            "description": "オフライン環境でコード生成や要約を行うローカル推論モデル",
        },
        {
            "id": "to_model_pro_hybrid",
            "name": "👑 To_model Pro (Gemini大先輩ハイブリッド推論 + 深掘りRAG)",
            "tier": "pro",
            "speed": "高速・高精度",
            "power_usage": "最適化済",
            "description": "月額1円サブスク限定！長文要約・図解OCR深掘り・価値観討論＋限定ガチャ券10枚追加付与",
        },
        {
            "id": "to_model_ultra_agent",
            "name": "🚀 To_model Ultra Agent (マルチハンドラー自律検証)",
            "tier": "pro",
            "speed": "高精度マルチステップ",
            "power_usage": "高",
            "description": "月額1円サブスク限定！複数ファイルの自動設計・ゲームシミュレーション自律生成をフル解放",
        },
    ],
}


def _load_subscription_state() -> Dict[str, Any]:
    data = _load(SUBSCRIPTION_FILE, DEFAULT_SUBSCRIPTION_STATE)
    if not isinstance(data, dict) or "available_models" not in data:
        return dict(DEFAULT_SUBSCRIPTION_STATE)
    # 既存JSONに新フィールドが無い場合の安全な補完
    for k, v in DEFAULT_SUBSCRIPTION_STATE.items():
        if k not in data:
            data[k] = v
    return data


class ModelSelectRequest(BaseModel):
    model_id: str


class SubscribeActionRequest(BaseModel):
    action: str = "subscribe_1yen"          # "subscribe_1yen", "charge_deposit", "claim_free_tickets", "cancel", "reset_demo"
    payment_method: str = "demo_instant"    # "demo_instant" (ローカル直接1円) or "deposit_wallet" (50円以上デポジット方式)
    charge_amount_jpy: int = 100            # デポジットチャージ時の金額（最低50円〜）


class GachaPullRequest(BaseModel):
    count: int = 1  # 1回 or 10連


@router.get("/subscription/status")
async def get_subscription_status():
    """現在のサブスク契約状態・ウォレット残高・取引台帳・ガチャ券枚数を返す"""
    return _load_subscription_state()


@router.post("/subscription/checkout")
async def process_subscription_checkout(req: SubscribeActionRequest):
    """
    月額1円サブスクの契約・デポジットチャージ・無料/1円ガチャ券10枚付与・解約を処理する
    お金の動き（ユーザー財布 → 手数料 → 運営売上 / デポジット残高）をすべて台帳に記録
    """
    state = _load_subscription_state()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # デモリセット
    if req.action == "reset_demo":
        fresh = json.loads(json.dumps(DEFAULT_SUBSCRIPTION_STATE))
        _save(SUBSCRIPTION_FILE, fresh)
        return {
            "status": "reset",
            "message": "🔄 ローカル擬似決済シミュレーターの残高・ガチャ券・台帳を初期状態にリセットしました（無料ガチャ券10枚配布済）。",
            "state": fresh,
        }

    # 無料プランのガチャ券10枚を再受け取り（未受取の場合）
    if req.action == "claim_free_tickets":
        if state.get("free_tickets_claimed"):
            return {
                "status": "already_claimed",
                "message": "無料プランのガチャ券10枚はすでに受け取り済みです！",
                "state": state,
            }
        state["gacha_tickets"] = int(state.get("gacha_tickets", 0)) + 10
        state["free_tickets_claimed"] = True
        state.setdefault("transactions", []).insert(
            0,
            {
                "id": f"tx_{uuid.uuid4().hex[:8]}",
                "timestamp": now_str,
                "type": "free_bonus",
                "title": "🌱 無料プラン特典：ガチャ券10枚付与",
                "amount_jpy": 0,
                "fee_jpy": 0,
                "net_revenue_jpy": 0,
                "tickets_delta": 10,
                "method": "local_free",
                "note": "無料プラン特典としてゲームシミュレーション用ガチャ券10枚を付与しました。",
            },
        )
        _save(SUBSCRIPTION_FILE, state)
        return {
            "status": "ok",
            "message": "🎁 無料プラン特典のガチャ券10枚を受け取りました！",
            "state": state,
        }

    # 事前デポジットチャージ（Stripe等の「最低50円制限＋手数料3.6%」をリアルに再現）
    if req.action == "charge_deposit":
        amount = int(req.charge_amount_jpy or 100)
        if amount < 50:
            raise HTTPException(
                status_code=400,
                detail="カード決済代行（Stripe / PAY.JP仕様）では最低決済金額が50円のため、50円以上を指定してください。",
            )
        if state["user_wallet_jpy"] < amount:
            raise HTTPException(
                status_code=400,
                detail="ユーザーの所持金（ウォレット残高）が不足しています。",
            )
        # Stripe手数料 3.6%（端数四捨五入、最低1円）をシミュレート
        fee = max(1, round(amount * 0.036))
        net_rev = amount - fee

        state["user_wallet_jpy"] -= amount
        state["app_deposit_jpy"] += amount
        state["gateway_fee_jpy"] += fee
        state["operator_revenue_jpy"] += net_rev

        state.setdefault("transactions", []).insert(
            0,
            {
                "id": f"tx_{uuid.uuid4().hex[:8]}",
                "timestamp": now_str,
                "type": "deposit_charge",
                "title": f"💳 デポジット事前チャージ (+¥{amount})",
                "amount_jpy": amount,
                "fee_jpy": fee,
                "net_revenue_jpy": net_rev,
                "tickets_delta": 0,
                "method": "stripe_deposit_sim",
                "note": f"最低50円ルールをクリアして¥{amount}をカード決済。手数料3.6%(¥{fee})が引かれ、運営へ¥{net_rev}入金・ユーザーに{amount}ptチャージ！",
            },
        )
        _save(SUBSCRIPTION_FILE, state)
        return {
            "status": "charged",
            "message": f"💳 ¥{amount}をデポジット残高にチャージしました！（決済手数料3.6%: ¥{fee} / 運営手取り: ¥{net_rev}）",
            "state": state,
        }

    # 解約処理
    if req.action == "cancel":
        state["plan"] = "free"
        state["price_jpy"] = 0
        state["auto_renew"] = False
        state["selected_model"] = "to_model_local"
        state.setdefault("transactions", []).insert(
            0,
            {
                "id": f"tx_{uuid.uuid4().hex[:8]}",
                "timestamp": now_str,
                "type": "cancel",
                "title": "🔄 Proサブスク解約（無料プランへ移行）",
                "amount_jpy": 0,
                "fee_jpy": 0,
                "net_revenue_jpy": 0,
                "tickets_delta": 0,
                "method": "system",
                "note": "無料プラン（To_model Standard）へ戻しました。獲得済みのガチャ券はそのまま使えます。",
            },
        )
        _save(SUBSCRIPTION_FILE, state)
        return {
            "status": "cancelled",
            "message": "サブスクリプションを解約し、無料プラン（To_model Standard）へ戻しました。",
            "state": state,
        }

    # ==========================================================
    # 👑 月額1円サブスクの有効化 ＋ 1円プラン特典ガチャ券10枚付与
    # ==========================================================
    method = req.payment_method or "demo_instant"
    bonus_tickets = 10  # 1円サブスク契約でガチャ券10枚を付与！

    if method == "deposit_wallet":
        # デポジット残高（事前チャージ分）から1円を引き落とす方式
        if state.get("app_deposit_jpy", 0) < 1:
            raise HTTPException(
                status_code=400,
                detail="アプリ内デポジット残高が不足しています。先に「50円以上デポジットチャージ」を実行してください。",
            )
        state["app_deposit_jpy"] -= 1
        fee = 0
        net_rev = 0  # チャージ時に売上計上済みのため
        tx_note = "事前チャージ済みのデポジット残高から1円(1pt)を引き落とし！カード決済50円制限を回避して1円サブスク＆ガチャ券10枚を解放。"
    else:
        # ローカル直接擬似決済モード（決済代行を通さず直接1円を移動）
        if state.get("user_wallet_jpy", 0) < 1:
            raise HTTPException(status_code=400, detail="ユーザー所持金が不足しています。")
        state["user_wallet_jpy"] -= 1
        fee = 0
        net_rev = 1
        state["operator_revenue_jpy"] += 1
        tx_note = "ローカル擬似決済（demo_instant）により手数料0円でユーザー財布から運営金庫へ1円が直接移動！ガチャ券10枚を追加付与。"

    state["plan"] = "pro_1yen"
    state["price_jpy"] = 1
    state["subscribed_at"] = now_str
    state["auto_renew"] = True
    state["selected_model"] = "to_model_pro_hybrid"
    state["gacha_tickets"] = int(state.get("gacha_tickets", 0)) + bonus_tickets
    state["pro_tickets_claimed"] = True

    state.setdefault("transactions", []).insert(
        0,
        {
            "id": f"tx_{uuid.uuid4().hex[:8]}",
            "timestamp": now_str,
            "type": "subscribe_1yen",
            "title": "👑 月額1円 Proサブスク契約 ＋ ガチャ券10枚付与",
            "amount_jpy": 1,
            "fee_jpy": fee,
            "net_revenue_jpy": net_rev,
            "tickets_delta": bonus_tickets,
            "method": method,
            "note": tx_note,
        },
    )
    _save(SUBSCRIPTION_FILE, state)

    register_ai_note(
        title="👑 月額1円 Proサブスク有効化＆ガチャ券10枚付与",
        content=f"決済方式: {method} / 有料モデル解放＋ゲームシミュレーション用ガチャ券{bonus_tickets}枚を付与しました（現在所持: {state['gacha_tickets']}枚）",
        category="subscription",
        tags=["月額1円サブスク", "ガチャ券10枚", "ローカル擬似決済"],
    )

    return {
        "status": "subscribed",
        "message": f"🎉 月額1円サブスク登録完了！Proモデル解放に加え、ゲームシミュレーションで使える「ガチャ券10枚」が付与されました（所持計: {state['gacha_tickets']}枚）！",
        "state": state,
    }


@router.post("/subscription/gacha-pull")
async def pull_simulation_gacha(req: GachaPullRequest):
    """無料・1円サブスクで獲得したガチャ券を使ってゲームシミュレーション用ユニット・スキルを引く"""
    state = _load_subscription_state()
    pull_count = 10 if req.count >= 10 else 1
    current_tickets = int(state.get("gacha_tickets", 0))

    if current_tickets < pull_count:
        raise HTTPException(
            status_code=400,
            detail=f"ガチャ券が足りません（必要: {pull_count}枚 / 所持: {current_tickets}枚）。1円サブスク登録で10枚追加獲得できます！",
        )

    state["gacha_tickets"] = current_tickets - pull_count
    weights = [8 if item["rarity"] == "UR" else 18 if item["rarity"] == "SSR" else 30 if item["rarity"] == "SR" else 44 for item in GACHA_POOL]
    pulled_items = random.choices(GACHA_POOL, weights=weights, k=pull_count)

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    inventory = state.setdefault("gacha_inventory", [])
    for item in pulled_items:
        inventory.insert(
            0,
            {
                **item,
                "obtained_at": now_str,
            },
        )
    state["gacha_inventory"] = inventory[:50]

    state.setdefault("transactions", []).insert(
        0,
        {
            "id": f"tx_{uuid.uuid4().hex[:8]}",
            "timestamp": now_str,
            "type": "gacha_pull",
            "title": f"🎰 ゲームシミュレーション {pull_count}連ガチャ実行",
            "amount_jpy": 0,
            "fee_jpy": 0,
            "net_revenue_jpy": 0,
            "tickets_delta": -pull_count,
            "method": "gacha_ticket",
            "note": "獲得: " + ", ".join(f"[{x['rarity']}]{x['name']}" for x in pulled_items[:3]) + (" ほか" if len(pulled_items) > 3 else ""),
        },
    )
    _save(SUBSCRIPTION_FILE, state)

    return {
        "status": "ok",
        "pulled": pulled_items,
        "message": f"🎰 {pull_count}回ガチャを回し、ゲームシミュレーション用カードを獲得しました！（残りガチャ券: {state['gacha_tickets']}枚）",
        "state": state,
    }


@router.post("/subscription/select-model")
async def select_ai_model(req: ModelSelectRequest):
    state = _load_subscription_state()
    models = state.get("available_models", [])
    target = next((m for m in models if m["id"] == req.model_id), None)

    if not target:
        raise HTTPException(status_code=404, detail="指定されたモデルが見つかりません")

    if target.get("tier") == "pro" and state.get("plan") != "pro_1yen":
        raise HTTPException(
            status_code=403,
            detail="このモデルは有料プラン限定です。『月額1円サブスク（ガチャ券10枚つき）』に登録するとロックが解除されます！",
        )

    state["selected_model"] = req.model_id
    _save(SUBSCRIPTION_FILE, state)

    signals_path = MEMORY_DIR / "user_signals.json"
    signals = _load(signals_path, {})
    if isinstance(signals, dict):
        signals["selected_model"] = req.model_id
        signals["subscription_plan"] = state["plan"]
        _save(signals_path, signals)

    return {
        "status": "ok",
        "message": f"使用モデルを「{target['name']}」に切り替えました！",
        "state": state,
    }
