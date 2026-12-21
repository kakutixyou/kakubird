# routes_vscode_explain.py
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List

import httpx
from fastapi import APIRouter
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/vscode", tags=["VSCode Japanese Explainer"])

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma3")


class ExplainCodeRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=15000)
    language: str = Field(default="plaintext")
    filename: str = Field(default="snippet.txt")


def _fallback_explain(code: str, language: str, filename: str) -> Dict[str, Any]:
    """Ollama未起動時でも即座に日本語解説カードを作れるルールベース解析"""
    lines = [ln.strip() for ln in code.splitlines() if ln.strip()]
    steps: List[str] = []

    if any(k in code for k in ("def ", "function ", "=>", "func ")):
        steps.append("処理をひとまとめにした『関数』を定義しています。")
    if any(k in code for k in ("class ", "interface ", "struct ")):
        steps.append("データと処理の設計図（クラス／型）を作っています。")
    if any(k in code for k in ("if ", "elif ", "else", "switch")):
        steps.append("条件によって処理のルートを分岐させています。")
    if any(k in code for k in ("for ", "while ", ".map(", ".forEach(")):
        steps.append("複数のデータに対して同じ処理を繰り返しています。")
    if any(k in code for k in ("async ", "await ", "fetch(", "httpx")):
        steps.append("外部APIやサーバーと非同期に通信しています。")
    if any(k in code for k in ("return ",)):
        steps.append("計算や加工が終わった結果を呼び出し元へ返しています。")

    if not steps:
        steps.append(f"{len(lines)}行のコードでデータの設定や実行を行っています。")

    return {
        "title": f"{filename} のかんたん日本語訳",
        "tldr": f"この {language} コードは、{steps[0]}",
        "steps": steps[:4],
        "tips": "変数名や関数名に注目すると、処理の流れがさらに追いやすくなります！",
        "hashtags": [f"#{language}", "#プログラミング学習", "#ToAI", "#VSCode"],
        "engine": "rule_fallback",
    }


async def _explain_with_ollama(code: str, language: str, filename: str) -> Dict[str, Any]:
    prompt = (
        "あなたはプログラミング初心者にも超わかりやすく教えるエンジニアです。\n"
        "以下のコードをSNSで紹介しても映えるように、親しみやすい日本語で解説してください。\n"
        "必ず次のJSON形式のみを返してください:\n"
        '{"title": "キャッチーな見出し(20文字以内)", '
        '"tldr": "一言でいうと何をするコードか(50文字以内)", '
        '"steps": ["① ステップ1", "② ステップ2", "③ ステップ3"], '
        '"tips": "知っておくと便利なワンポイント(50文字以内)", '
        '"hashtags": ["#タグ1", "#タグ2", "#タグ3"]}\n\n'
        f"ファイル名: {filename} / 言語: {language}\n"
        f"コード:\n```{language}\n{code[:4000]}\n```"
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


