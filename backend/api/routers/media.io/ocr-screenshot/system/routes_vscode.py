# routes_vscode.py
from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from api.services.vscode_code_explainer import build_multilang_explanation

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/vscode", tags=["vscode"])

PROJECT_ROOT = Path(__file__).resolve().parents[2]
KNOWLEDGE_DIR = PROJECT_ROOT / "backend" / "knowledge"


class DiagnosticItem(BaseModel):
    severity: str = "error"
    line: int = 1
    message: str = ""


class ExplainCardRequest(BaseModel):
    code: str = Field(..., min_length=1)
    language: str = "plaintext"
    filename: str = "snippet.txt"
    diagnostics: list[DiagnosticItem] = Field(default_factory=list)


class ApplyTaskRequest(BaseModel):
    path: str = ".vscode/tasks.json"
    content: str
    workspace_dir: Optional[str] = None


class SaveKnowledgeSnippetRequest(BaseModel):
    title: str = Field(..., min_length=1)
    code: str = Field(..., min_length=1)
    language: str = "python"
    filename: str = "snippet.py"
    category: str = "VSCodeSnippet"
    keywords: list[str] = Field(default_factory=list)
    description: str = ""


def _get_knowledge_manager():
    """循環インポートを避けつつ KnowledgeManager を遅延取得する。"""
    try:
        from api.services.manager.KnowledgeManager import KnowledgeManager

        dirs = [KNOWLEDGE_DIR] if KNOWLEDGE_DIR.is_dir() else []
        return KnowledgeManager(base_dir=PROJECT_ROOT, knowledge_dirs=dirs)
    except Exception as exc:
        logger.debug("KnowledgeManager 初期化スキップ: %s", exc)
        return None


@router.get("/health")
async def vscode_health() -> dict[str, Any]:
    """VS Code 拡張のステータスバー監視用ヘルスチェック。"""
    return {
        "status": "ok",
        "service": "to-vscode-bridge",
        "timestamp": int(time.time()),
        "knowledge_dir_exists": KNOWLEDGE_DIR.is_dir(),
    }


@router.post("/explain-card")
async def explain_code_card(req: ExplainCardRequest) -> dict[str, Any]:
    """
    VS Code 拡張からの解説リクエストを受け取り、
    Python / VC++ (C/C++) / TSX / Go 対応の「大体こういう意味」＋「詳しい説明」を返す。
    """
    knowledge_hints: list[str] = []
    km = _get_knowledge_manager()
    if km is not None and km.knowledge_dirs:
        query_parts = [req.language, req.filename]
        query_parts.extend(d.message for d in req.diagnostics[:3])
        resolved = km.resolve(" ".join(query_parts), top_k=3)
        if resolved.ok:
            for item in resolved.items:
                title = item.get("title") or item.get("name") or item.get("_knowledge_path")
                if title:
                    knowledge_hints.append(str(title))

    diag_dicts = [d.model_dump() for d in req.diagnostics]
    explanation = build_multilang_explanation(
        code=req.code,
        language=req.language,
        filename=req.filename,
        diagnostics=diag_dicts,
        knowledge_hints=knowledge_hints,
    )

    return {
        "status": "success",
        "filename": req.filename,
        "language": req.language,
        "code": req.code,
        "diagnostics_count": len(req.diagnostics),
        "knowledge_hints": knowledge_hints,
        "explanation": explanation,
    }


@router.post("/tasks/apply")
async def apply_vscode_task(req: ApplyTaskRequest) -> dict[str, Any]:
    """
    VSCodeAssistantWidget.tsx の「🚀 VS Code に直接注入する」ボタンを受け取り、
    `.vscode/tasks.json` 等へ安全に書き込む（既存ファイルは .bak 保存）。
    """
    base = Path(req.workspace_dir).resolve() if req.workspace_dir else PROJECT_ROOT
    target = (base / req.path).resolve()

    try:
        target.relative_to(base)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="ワークスペース外のパスには書き込めません。") from exc

    if target.name.lower() not in {"tasks.json", "settings.json", "launch.json", "keybindings.json"}:
        raise HTTPException(status_code=400, detail="許可されていない設定ファイル名です。")

    try:
        json.loads(req.content)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"JSON構文エラー: {exc}") from exc

    target.parent.mkdir(parents=True, exist_ok=True)
    backup_path: Optional[str] = None
    if target.exists():
        bak = target.with_name(f"{target.name}.bak")
        bak.write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
        backup_path = str(bak.relative_to(base)).replace("\\", "/")

    target.write_text(req.content, encoding="utf-8")
    return {
        "status": "success",
        "written_path": str(target.relative_to(base)).replace("\\", "/"),
        "backup_path": backup_path,
    }


@router.post("/knowledge/save")
async def save_vscode_knowledge(req: SaveKnowledgeSnippetRequest) -> dict[str, Any]:
    """
    VS Code 上で選択したコード片を `.meta.json` サイドカー付きで
    `backend/knowledge/vscode_snippets/` に保存し、即座にインデックスを更新する。
    """
    snippet_dir = KNOWLEDGE_DIR / "vscode_snippets"
    snippet_dir.mkdir(parents=True, exist_ok=True)

    safe_stem = re.sub(r"[^a-zA-Z0-9_\-]+", "_", Path(req.filename).stem).strip("_") or "snippet"
    ext = Path(req.filename).suffix or ".txt"
    ts = int(time.time())
    code_file = snippet_dir / f"{safe_stem}_{ts}{ext}"
    meta_file = snippet_dir / f"{code_file.name}.meta.json"

    code_file.write_text(req.code, encoding="utf-8")
    meta_payload = {
        "id": f"vscode_{safe_stem}_{ts}",
        "title": req.title,
        "category": req.category,
        "language": req.language,
        "description": req.description or f"VS Code ({req.filename}) から保存されたスニペット",
        "keywords": list(dict.fromkeys([req.language, req.filename, *req.keywords])),
        "tags": ["vscode", req.language],
    }
    meta_file.write_text(json.dumps(meta_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    km = _get_knowledge_manager()
    indexed_count = 0
    if km is not None:
        idx = km.build_index(KNOWLEDGE_DIR)
        indexed_count = len(idx)

    return {
        "status": "success",
        "saved_file": str(code_file.relative_to(PROJECT_ROOT)).replace("\\", "/"),
        "meta_file": str(meta_file.relative_to(PROJECT_ROOT)).replace("\\", "/"),
        "indexed_count": indexed_count,
    }
# --- routes_vscode.py の末尾に追記 ---

class CodeLinkerFilePayload(BaseModel):
    path: str
    content: str



