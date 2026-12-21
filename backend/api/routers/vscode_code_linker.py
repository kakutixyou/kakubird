#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
backend/api/routers/vscode_code_linker.py

VS Code 拡張 (codeLinker.js) およびテストランチャーから送られた
.py / .ts / .tsx ファイル群を静的解析し、
APIエンドポイントとスキーマの繋がり・ズレ・Mermaid図を返す FastAPI ルーター。

エンドポイント:
- GET  /api/vscode/code-linker/health
- POST /api/vscode/code-linker/analyze
"""

from __future__ import annotations

import logging
from typing import Any, List

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.api.services.code_linker.link_matcher import analyze_and_match
    from backend.api.services.code_linker.schemas import FileInput
except ImportError:
    from api.services.code_linker.link_matcher import analyze_and_match
    from api.services.code_linker.schemas import FileInput

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/vscode/code-linker",
    tags=["vscode-code-linker"],
)


class CodeLinkerFilePayload(BaseModel):
    path: str = Field(..., min_length=1, description="ワークスペースからの相対パス")
    content: str = Field(default="", description="ファイル本文")


class CodeLinkerAnalyzeRequest(BaseModel):
    files: List[CodeLinkerFilePayload] = Field(
        default_factory=list,
        description="解析対象の .py / .ts / .tsx ファイル一覧",
    )


@router.get("/health")
async def code_linker_health() -> dict[str, Any]:
    """Code Linker ルーター単体の疎通確認用。"""
    return {
        "status": "ok",
        "service": "vscode-code-linker",
    }


@router.post("/analyze")
async def analyze_vscode_code_links(req: CodeLinkerAnalyzeRequest) -> dict[str, Any]:
    """
    VS Code 拡張から送られた .py / .ts / .tsx ファイル群を解析し、
    一致したエンドポイント・未接続警告・スキーマ差分・Mermaid図を返す。
    """
    if not req.files:
        raise HTTPException(status_code=400, detail="解析対象のファイルが空です。")

    try:
        inputs = [FileInput(path=f.path, content=f.content) for f in req.files]
        result = analyze_and_match(inputs)
    except Exception as exc:
        logger.exception("Code Linker 解析中にエラーが発生しました")
        raise HTTPException(status_code=500, detail=f"解析エラー: {exc}") from exc

    return {
        "status": "success",
        "file_count": len(inputs),
        **result,
    }