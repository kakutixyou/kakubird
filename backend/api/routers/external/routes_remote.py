# backend/api/routes_remote.py
from __future__ import annotations

import ipaddress
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, field_validator

router = APIRouter(
    prefix="/api/remote",
    tags=["Remote API Prober & Safe Proxy"],
)

# クラウドメタデータIP (AWS/GCP/Azure等) や危険な特殊アドレスは常に遮断
BLOCKED_HOSTS = {
    "169.254.169.254",
    "metadata.google.internal",
    "0.0.0.0",
}

# ローカル検証（自作アプリのテスト）で許可するポート範囲
ALLOWED_LOCAL_PORTS = {3000, 5000, 5173, 5174, 8000, 8080, 8765, 11434}


class RemoteProbeRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=512, description="検証対象のURL")
    method: Literal["GET", "HEAD", "OPTIONS"] = "GET"
    allow_localhost: bool = Field(
        default=True,
        description="自作アプリのローカル検証時はTrue、外部通信のみ許可する場合はFalse",
    )
    timeout_sec: float = Field(default=3.0, ge=0.5, le=10.0)

    @field_validator("url")
    @classmethod
    def validate_scheme(cls, v: str) -> str:
        parsed = urllib.parse.urlparse(v.strip())
        if parsed.scheme not in ("http", "https"):
            raise ValueError("http または https スキームのみ許可されています（file:// 等は禁止）。")
        if not parsed.hostname:
            raise ValueError("有効なホスト名が含まれていません。")
        return v.strip()


def _verify_ssrf_safety(url: str, allow_localhost: bool) -> urllib.parse.ParseResult:
    """DNSリバインディングおよびSSRF（内部ネットワーク侵入）を防止する検証関数"""
    parsed = urllib.parse.urlparse(url)
    hostname = (parsed.hostname or "").lower()
    port = parsed.port or (443 if parsed.scheme == "https" else 80)

    if hostname in BLOCKED_HOSTS:
        raise HTTPException(status_code=403, detail="禁止されたホストへのリクエストです。")

    try:
        addr_info = socket.getaddrinfo(hostname, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise HTTPException(status_code=400, detail="ホスト名を解決できませんでした。") from exc

    for family, _, _, _, sockaddr in addr_info:
        ip_str = sockaddr[0]
        ip_obj = ipaddress.ip_address(ip_str)

        if ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_unspecified:
            raise HTTPException(status_code=403, detail="リンクローカルまたは特殊IPへの通信は遮断されました。")

        if ip_obj.is_loopback or ip_obj.is_private:
            if not allow_localhost:
                raise HTTPException(status_code=403, detail="プライベートIP / Localhost へのアクセスは許可されていません。")
            if ip_obj.is_loopback and port not in ALLOWED_LOCAL_PORTS:
                raise HTTPException(
                    status_code=403,
                    detail=f"ローカル検証で許可されていないポート番号です ({port})。許可ポート: {sorted(ALLOWED_LOCAL_PORTS)}",
                )

    return parsed


@router.post("/probe-security")
async def probe_remote_api_security(req: RemoteProbeRequest) -> Dict[str, Any]:
    """
    指定された自作アプリAPI（またはリモートURL）に対して非破壊リクエストを送り、
    セキュリティヘッダーの有無・CORS設定・エラー露出を診断する。
    """
    _verify_ssrf_safety(req.url, req.allow_localhost)

    start_ts = time.perf_counter()
    request_obj = urllib.request.Request(
        req.url,
        method=req.method,
        headers={
            "User-Agent": "To-SecurityAuditProber/1.0",
            "Origin": "http://evil-attacker.example.com",  # CORS反射テスト用ダミーOrigin
        },
    )

    status_code = 0
    resp_headers: Dict[str, str] = {}
    body_preview = ""

    try:
        with urllib.request.urlopen(request_obj, timeout=req.timeout_sec) as response:
            status_code = response.status
            resp_headers = {k.lower(): v for k, v in response.getheaders()}
            raw_bytes = response.read(4096)
            body_preview = raw_bytes.decode("utf-8", errors="replace")
    except urllib.error.HTTPError as http_err:
        status_code = http_err.code
        resp_headers = {k.lower(): v for k, v in http_err.headers.items()} if http_err.headers else {}
        try:
            body_preview = http_err.read(4096).decode("utf-8", errors="replace")
        except Exception:
            body_preview = ""
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"対象APIへ接続できませんでした: {type(exc).__name__}") from exc

    elapsed_ms = round((time.perf_counter() - start_ts) * 1000, 2)
    findings: List[Dict[str, str]] = []

    # 1. 悪意あるOriginに対するCORS反射チェック
    acao = resp_headers.get("access-control-allow-origin", "")
    acac = resp_headers.get("access-control-allow-credentials", "").lower()
    if acao in ("*", "http://evil-attacker.example.com"):
        severity = "HIGH" if acac == "true" else "MEDIUM"
        findings.append({
            "rule_id": "DAST-CORS-001",
            "severity": severity,
            "title": f"任意のOriginからのCORSアクセスが許可されています (Allow-Origin: {acao})",
            "remediation": "CORSMiddleware で信頼できるフロントエンドのOriginのみを許可してください。",
        })

    # 2. セキュリティヘッダーの欠如チェック
    recommended_headers = {
        "x-content-type-options": ("nosniff", "MIMEスニッフィング防止のため `X-Content-Type-Options: nosniff` を付与してください。"),
        "x-frame-options": ("DENY / SAMEORIGIN", "クリックジャッキング防止のため `X-Frame-Options: DENY` を付与してください。"),
    }
    for h_key, (_, advice) in recommended_headers.items():
        if h_key not in resp_headers:
            findings.append({
                "rule_id": f"DAST-HDR-{h_key.upper()}",
                "severity": "LOW",
                "title": f"セキュリティヘッダー `{h_key}` が未設定です",
                "remediation": advice,
            })

    # 3. スタックトレース露出チェック
    if "Traceback (most recent call last)" in body_preview or 'File "' in body_preview:
        findings.append({
            "rule_id": "DAST-ERR-LEAK",
            "severity": "HIGH",
            "title": "レスポンス本文にPythonの内部スタックトレースまたはファイルパスが露出しています",
            "remediation": "HTTPException(detail=str(e)) を避け、固定のエラーメッセージを返すように修正してください。",
        })

    return {
        "status": "success",
        "target_url": req.url,
        "http_status": status_code,
        "latency_ms": elapsed_ms,
        "findings_count": len(findings),
        "findings": findings,
        "security_headers_present": {
            k: resp_headers.get(k)
            for k in ("x-content-type-options", "x-frame-options", "content-security-policy", "access-control-allow-origin")
            if k in resp_headers
        },
    }