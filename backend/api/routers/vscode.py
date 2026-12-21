# backend/api/routers/vscode.py
from __future__ import annotations

import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Optional

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/vscode", tags=["vscode"])

# backend/api/routers/vscode.py -> parents[3] がプロジェクトルート (To/)
PROJECT_ROOT = Path(__file__).resolve().parents[3]
KNOWLEDGE_DIR = PROJECT_ROOT / "backend" / "knowledge"

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma3")


# ============================================================
# Request / Response Models
# ============================================================


class CodeLinkerFilePayload(BaseModel):
    path: str = Field(..., min_length=1)
    content: str = Field(default="")


class CodeLinkerAnalyzeRequest(BaseModel):
    files: list[CodeLinkerFilePayload] = Field(default_factory=list)


class DiagnosticItem(BaseModel):
    severity: str = "error"
    line: int = 1
    message: str = ""


class ExplainCardRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=15000)
    language: str = "plaintext"
    filename: str = "snippet.txt"
    diagnostics: list[DiagnosticItem] = Field(default_factory=list)
    use_ollama: bool = True
    # 深掘り解析（AST・逆引き）用の任意項目
    relative_path: Optional[str] = None
    full_text: Optional[str] = None
    selection_start_line: Optional[int] = None
    selection_end_line: Optional[int] = None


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


# ============================================================
# Helpers
# ============================================================


def _get_knowledge_manager():
    """循環インポートを避けつつ KnowledgeManager を遅延取得する。"""
    try:
        from api.services.manager.KnowledgeManager import KnowledgeManager

        dirs = [KNOWLEDGE_DIR] if KNOWLEDGE_DIR.is_dir() else []
        return KnowledgeManager(base_dir=PROJECT_ROOT, knowledge_dirs=dirs)
    except Exception as exc:
        logger.debug("KnowledgeManager 初期化スキップ: %s", exc)
        return None


def _run_python_deep_analysis(req: ExplainCardRequest) -> Optional[dict[str, Any]]:
    """Python対象時のみ AST ベースの仕様・つながり・失敗時フロー解析を実行する。"""
    is_python = req.language.lower() == "python" or req.filename.lower().endswith(".py")
    if not is_python:
        return None

    try:
        try:
            from backend.api.services.vscode_py_analyzer import analyze_python_deep
        except ImportError:
            from api.services.vscode_py_analyzer import analyze_python_deep

        return analyze_python_deep(
            code=req.code,
            full_text=req.full_text,
            relative_path=req.relative_path,
            selection_start_line=req.selection_start_line,
            selection_end_line=req.selection_end_line,
            project_root=PROJECT_ROOT,
        )
    except Exception as exc:
        logger.debug("Python deep analysis スキップ: %s", exc)
        return None


async def _explain_with_ollama(
    req: ExplainCardRequest,
    knowledge_hints: list[str],
) -> dict[str, Any]:
    diag_section = ""
    if req.diagnostics:
        diag_lines = [
            f"L{d.line} [{d.severity.upper()}] {d.message}"
            for d in req.diagnostics[:5]
        ]
        diag_section = "\n検出エラー・警告:\n" + "\n".join(diag_lines)

    hint_section = ""
    if knowledge_hints:
        hint_section = "\n関連ローカル知識: " + " / ".join(knowledge_hints[:3])

    prompt = (
        "あなたはプログラミング初心者にもわかりやすく教えるエンジニアです。\n"
        "以下のコードを親しみやすい日本語で解説してください。\n"
        "必ず次のJSON形式のみを返してください:\n"
        '{"title": "キャッチーな見出し(20文字以内)", '
        '"tldr": "一言でいうと何をするコードか(50文字以内)", '
        '"steps": ["① ステップ1", "② ステップ2", "③ ステップ3"], '
        '"tips": "知っておくと便利なワンポイント(50文字以内)", '
        '"hashtags": ["#タグ1", "#タグ2", "#タグ3"]}\n\n'
        f"ファイル名: {req.filename} / 言語: {req.language}"
        f"{diag_section}{hint_section}\n"
        f"コード:\n```{req.language}\n{req.code[:4000]}\n```"
    )
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            f"{OLLAMA_BASE_URL.rstrip('/')}/api/generate",
            json={
                "model": OLLAMA_MODEL,
                "prompt": prompt,
                "stream": False,
                "format": "json",
            },
        )
        resp.raise_for_status()
        raw = str(resp.json().get("response", "")).strip()
        parsed = json.loads(raw)
        if not isinstance(parsed, dict) or "tldr" not in parsed:
            raise ValueError("Invalid JSON from Ollama")
        parsed["engine"] = f"ollama:{OLLAMA_MODEL}"
        return parsed


def _build_local_explanation(
    req: ExplainCardRequest,
    knowledge_hints: list[str],
) -> dict[str, Any]:
    """
    Ollama未起動時・オフライン時でも即座に動作するローカル完結の解説カード生成。
    """
    lines = req.code.splitlines()
    non_empty = [ln for ln in lines if ln.strip()]
    func_matches = re.findall(
        r"(?:def|function|class|const|async\s+function)\s+([A-Za-z_][A-Za-z0-9_]*)",
        req.code,
    )
    unique_symbols = list(dict.fromkeys(func_matches))[:5]

    steps: list[str] = [
        f"対象ファイル `{req.filename}`（{req.language}・全{len(lines)}行 / 実コード{len(non_empty)}行）を解析しました。",
    ]
    if unique_symbols:
        steps.append(f"主な定義シンボル: {', '.join(unique_symbols)}")

    if any(k in req.code for k in ("if ", "elif ", "else", "switch")):
        steps.append("条件によって処理のルートを分岐させています。")
    if any(k in req.code for k in ("for ", "while ", ".map(", ".forEach(")):
        steps.append("複数のデータに対して繰り返し処理を行っています。")

    # async/await だけで「外部API通信」と誤判定しないように分離
    if any(k in req.code for k in ("fetch(", "httpx", "requests.", "urllib", "aiohttp")):
        steps.append("外部APIやサーバーと通信する処理を含んでいます。")
    elif any(k in req.code for k in ("async ", "await ")):
        steps.append("非同期処理（async / await）を定義・待機しています。")

    if req.diagnostics:
        diag_lines = [
            f"L{d.line} [{d.severity.upper()}] {d.message}"
            for d in req.diagnostics[:5]
        ]
        steps.append("検出されたエラー・警告:\n" + "\n".join(diag_lines))
        tldr = f"{len(req.diagnostics)}件のエラー/警告を含む {req.language} コードです。該当行から優先的に確認しましょう。"
    else:
        tldr = f"{req.language} で書かれた `{req.filename}` の処理ブロックです。"

    if knowledge_hints:
        steps.append("関連するローカル知識: " + " / ".join(knowledge_hints[:3]))

    tips = (
        "エラー文脈が付与されているため、まずは先頭の行番号と型・インポート整合性を確認してください。"
        if req.diagnostics
        else "関数やコンポーネント単位で選択して解説すると、さらに要点がシャープになります。"
    )

    hashtags = [f"#{req.language}", "#ToAI", "#VSCode"]
    if req.diagnostics:
        hashtags.append("#デバッグ")

    return {
        "title": f"{req.filename} の日本語コード解説",
        "tldr": tldr,
        "steps": steps,
        "tips": tips,
        "hashtags": hashtags,
        "engine": "local_rule_fallback",
    }


# ============================================================
# Endpoints
# ============================================================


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
    VS Code 拡張からの解説リクエストを受け取る。
    KnowledgeManager で関連知識を検索し、Ollama（利用可能時）またはローカル解析で解説カードを返す。
    Pythonファイルの場合は AST による深掘り解析（analysis）も併せて返す。
    """
    knowledge_hints: list[str] = []
    km = _get_knowledge_manager()
    if km is not None and km.knowledge_dirs:
        query_parts = [req.language, req.filename]
        query_parts.extend(d.message for d in req.diagnostics[:3])
        resolved = km.resolve(" ".join(query_parts), top_k=3)
        if resolved.ok:
            for item in resolved.items:
                title = (
                    item.get("title")
                    or item.get("name")
                    or item.get("_knowledge_path")
                )
                if title:
                    knowledge_hints.append(str(title))

    if req.use_ollama:
        try:
            explanation = await _explain_with_ollama(req, knowledge_hints)
        except Exception:
            explanation = _build_local_explanation(req, knowledge_hints)
    else:
        explanation = _build_local_explanation(req, knowledge_hints)

    analysis = _run_python_deep_analysis(req)

    return {
        "status": "success",
        "filename": req.filename,
        "language": req.language,
        "code": req.code,
        "diagnostics_count": len(req.diagnostics),
        "knowledge_hints": knowledge_hints,
        "explanation": explanation,
        "analysis": analysis,
    }


@router.post("/tasks/apply")
async def apply_vscode_task(req: ApplyTaskRequest) -> dict[str, Any]:
    """
    プロジェクト配下の `.vscode/tasks.json` 等へ安全に書き込む（既存ファイルは .bak 保存）。
    """
    base = Path(req.workspace_dir).resolve() if req.workspace_dir else PROJECT_ROOT
    target = (base / req.path).resolve()

    try:
        target.relative_to(base)
    except ValueError as exc:
        raise HTTPException(
            status_code=400, detail="ワークスペース外のパスには書き込めません。"
        ) from exc

    if target.name.lower() not in {
        "tasks.json",
        "settings.json",
        "launch.json",
        "keybindings.json",
    }:
        raise HTTPException(
            status_code=400, detail="許可されていない設定ファイル名です。"
        )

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
    `backend/knowledge/vscode_snippets/` に保存し、インデックスを更新する。
    """
    snippet_dir = KNOWLEDGE_DIR / "vscode_snippets"
    snippet_dir.mkdir(parents=True, exist_ok=True)

    safe_stem = (
        re.sub(r"[^a-zA-Z0-9_\-]+", "_", Path(req.filename).stem).strip("_")
        or "snippet"
    )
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
        "description": req.description
        or f"VS Code ({req.filename}) から保存されたスニペット",
        "keywords": list(dict.fromkeys([req.language, req.filename, *req.keywords])),
        "tags": ["vscode", req.language],
    }
    meta_file.write_text(
        json.dumps(meta_payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )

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


@router.post("/code-linker/analyze")
async def analyze_vscode_code_links(req: CodeLinkerAnalyzeRequest) -> dict[str, Any]:
    """
    VS Code 拡張から送られた .py / .ts / .tsx ファイル群を静的解析し、
    APIエンドポイントとスキーマの繋がり・ズレ・Mermaid図を返す。
    """
    try:
        from backend.api.services.code_linker.link_matcher import analyze_and_match
        from backend.api.services.code_linker.schemas import FileInput
    except ImportError:
        from api.services.code_linker.link_matcher import analyze_and_match
        from api.services.code_linker.schemas import FileInput

    if not req.files:
        raise HTTPException(status_code=400, detail="解析対象のファイルが空です。")

    inputs = [FileInput(path=f.path, content=f.content) for f in req.files]
    result = analyze_and_match(inputs)
    return {
        "status": "success",
        "file_count": len(inputs),
        **result,
    }