# backend/api/routers/scraper_bridge.py
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/scraper", tags=["To Scraper Bridge"])

PROJECT_ROOT = Path(__file__).resolve().parents[3]
KNOWLEDGE_DIR = PROJECT_ROOT / "backend" / "knowledge"
SCRAPER_API_BASE = os.getenv("SCRAPER_API_BASE", "http://127.0.0.1:8000").rstrip("/")


# ============================================================
# 認証（routes_system.py と同じローカルAPIキー方式）
# ============================================================
async def verify_api_key(x_api_key: Optional[str] = Header(default=None)) -> bool:
    expected = os.getenv("TO_LOCAL_API_KEY")
    if expected and x_api_key != expected:
        raise HTTPException(status_code=403, detail="APIキー認証に失敗しました。")
    return True


def _get_knowledge_manager():
    try:
        from api.services.manager.KnowledgeManager import KnowledgeManager
        dirs = [KNOWLEDGE_DIR] if KNOWLEDGE_DIR.is_dir() else []
        return KnowledgeManager(base_dir=PROJECT_ROOT, knowledge_dirs=dirs)
    except Exception as exc:
        logger.debug("KnowledgeManager 初期化スキップ: %s", exc)
        return None


# ============================================================
# スキーマ（原文を持たず、ライセンス判定結果と構造化データのみ受け取る）
# ============================================================
class IngestKnowledgeRequest(BaseModel):
    id: str = Field(..., min_length=1, max_length=100)
    title: str = Field(..., min_length=1, max_length=200)
    source_type: Literal["opendata", "oss", "book_notes", "web"] = "opendata"
    is_analysis_forbidden: bool = Field(
        ..., description="LicenseEngine の判定結果。True の場合は受け入れ拒否"
    )
    citation_allowed: bool = Field(default=True)
    keywords: List[str] = Field(default_factory=list)
    summary: str = Field(default="")
    structured_data: Dict[str, Any] = Field(
        default_factory=dict, description="数値・事実・構造分析・アプリ企画など（原文は不可）"
    )
    further_reading: Optional[str] = Field(
        default=None, description="一次情報や参考書籍への案内メッセージ"
    )


class ScraperQueryRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    target: Literal["opendata", "oss", "all"] = "opendata"


# ============================================================
# 1. ヘルスチェック（sucraiping_the_second 側の起動確認も兼ねる）
# ============================================================
@router.get("/health")
async def scraper_bridge_health() -> Dict[str, Any]:
    scraper_alive = False
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            res = await client.get(f"{SCRAPER_API_BASE}/health")
            scraper_alive = res.status_code < 500
    except Exception:
        scraper_alive = False

    return {
        "status": "ok",
        "service": "to-scraper-bridge",
        "scraper_api_base": SCRAPER_API_BASE,
        "scraper_alive": scraper_alive,
    }


# ============================================================
# 2. 安全な知識JSONの受け入れ（LicenseEngine 通過済みデータのみ保存）
# ============================================================
@router.post("/ingest", dependencies=[Depends(verify_api_key)])
async def ingest_scraped_knowledge(req: IngestKnowledgeRequest) -> Dict[str, Any]:
    # ★ 最後の砦：解析禁止・引用禁止フラグが立っていたら物理的に保存を拒否
    if req.is_analysis_forbidden or (req.source_type == "web" and not req.citation_allowed):
        raise HTTPException(
            status_code=403,
            detail="ライセンス・引用制限（is_analysis_forbidden / citation_allowed=False）のため取り込みを拒否しました。",
        )

    save_dir = KNOWLEDGE_DIR / "scraped" / req.source_type
    save_dir.mkdir(parents=True, exist_ok=True)

    safe_id = re.sub(r"[^a-zA-Z0-9_\-]+", "_", req.id).strip("_") or f"item_{int(time.time())}"
    out_file = save_dir / f"{safe_id}.json"

    payload = {
        "id": safe_id,
        "title": req.title,
        "source_type": req.source_type,
        "retrieval": {
            "keywords": req.keywords,
            "tags": ["scraped", req.source_type],
        },
        "summary": req.summary,
        "data": req.structured_data,
        "further_reading": req.further_reading,
        "ingested_at": int(time.time()),
    }
    out_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # KnowledgeManager のインデックスを即座に更新（routes_vscode.py と同じ仕組み）
    km = _get_knowledge_manager()
    indexed_count = 0
    if km is not None:
        idx = km.build_index(KNOWLEDGE_DIR)
        indexed_count = len(idx)

    return {
        "status": "success",
        "saved_file": str(out_file.relative_to(PROJECT_ROOT)).replace("\\", "/"),
        "indexed_count": indexed_count,
    }


# ============================================================
# 3. To チャットから sucraiping_the_second 側へ検索を飛ばすプロキシ
# ============================================================
@router.post("/proxy/search")
async def proxy_scraper_search(req: ScraperQueryRequest) -> Dict[str, Any]:
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            res = await client.post(
                f"{SCRAPER_API_BASE}/api/search",
                json=req.model_dump(),
            )
            res.raise_for_status()
            return {"status": "success", "results": res.json()}
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"スクレイピングAPI ({SCRAPER_API_BASE}) との通信に失敗しました: {exc}",
        ) from exc