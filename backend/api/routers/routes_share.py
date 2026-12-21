# backend/api/routes_share.py
from __future__ import annotations

from contextlib import contextmanager
import hmac
import json
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

try:
    from backend.api.services.tools.sharing.digital_signer import (
        DEFAULT_SHARE_DIR,
        DigitalSigner,
        compute_payload_sha256,
    )
except ImportError:
    from tools.sharing.digital_signer import (
        DEFAULT_SHARE_DIR,
        DigitalSigner,
        compute_payload_sha256,
    )

from backend.api.services.tools.sharing.package_builder import build_manifest
from backend.api.services.tools.sharing.key_manager import validate_key_pair
from backend.api.services.tools.sharing.share_registry import ShareRegistry
from backend.api.services.tools.sharing.signature_verifier import SignatureVerifier
from backend.api.services.tools.sharing.key_manager import load_public_key

router = APIRouter(
    prefix="/api/share",
    tags=["To Share & Digital Signature"],
)

JST = timezone(timedelta(hours=9))
SHARES_DB_PATH = DEFAULT_SHARE_DIR / "shares.db"
PUBLIC_BASE_URL = os.getenv("TO_SHARE_PUBLIC_URL", "http://127.0.0.1:8766").rstrip("/")

# シングルトン署名エンジン
_signer = DigitalSigner()
validate_key_pair()


# ============================================================
# SQLite 初期化（8766番公開サーバーとの並行読み書き用 WAL モード）
# ============================================================

@contextmanager
def _get_db_conn():
    SHARES_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(SHARES_DB_PATH, timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        with conn:
            yield conn
    finally:
        conn.close()


def init_shares_db() -> None:
    with _get_db_conn() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shared_items (
                share_id        TEXT PRIMARY KEY,
                title           TEXT NOT NULL,
                share_type      TEXT NOT NULL,
                key_id          TEXT NOT NULL,
                algorithm       TEXT NOT NULL,
                signature       TEXT NOT NULL,
                payload_sha256  TEXT NOT NULL,
                manifest_json   TEXT NOT NULL,
                issued_at       TEXT NOT NULL,
                expires_at      TEXT NOT NULL,
                revoked         INTEGER NOT NULL DEFAULT 0,
                revoked_at      TEXT
            )
            """
        )
        conn.commit()


init_shares_db()


# ============================================================
# 管理者認証（X-Share-Token チェック）
# ============================================================

def verify_owner_token(x_share_token: Optional[str] = Header(default=None, alias="X-Share-Token")) -> str:
    expected = os.getenv("TO_SHARE_OWNER_TOKEN", "").strip()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="サーバー側に TO_SHARE_OWNER_TOKEN が設定されていません。.env を確認してください。",
        )
    if not x_share_token or not hmac.compare_digest(x_share_token.strip(), expected):
        raise HTTPException(
            status_code=401,
            detail="共有管理トークン（X-Share-Token）が無効です。",
        )
    return x_share_token


# ============================================================
# リクエスト / レスポンス スキーマ
# ============================================================

ShareType = Literal["chat", "learning", "game", "app"]


class ShareCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    type: ShareType = Field(default="chat")
    expires_in: int = Field(default=86400, ge=60, le=2592000, description="有効秒数（1分〜30日）")
    payload: Dict[str, Any] = Field(..., description="共有本体（content やゲームJSON等）")


class ShareVerifyRequest(BaseModel):
    manifest: Dict[str, Any]
    signature: str


# ============================================================
# 1. デジタル署名付き共有リンクの発行（管理者認証必須）
# ============================================================

@router.post("/create")
def create_signed_share_api(
    req: ShareCreateRequest,
    _token: str = Depends(verify_owner_token),
) -> Dict[str, Any]:
    try:
        manifest = build_manifest(req.title, req.type, req.payload, req.expires_in, key_id=_signer.key_id)
    except (ValueError, TypeError, OverflowError) as exc:
        raise HTTPException(422, detail='Invalid share package') from exc
    share_id = manifest['share_id']

    envelope = _signer.sign_manifest(manifest)
    share_url = f"{PUBLIC_BASE_URL}/share/{share_id}"

    with _get_db_conn() as conn:
        conn.execute(
            """
            INSERT INTO shared_items (
                share_id, title, share_type, key_id, algorithm,
                signature, payload_sha256, manifest_json,
                issued_at, expires_at, revoked
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                share_id,
                manifest["title"],
                req.type,
                envelope["key_id"],
                envelope["algorithm"],
                envelope["signature"],
                manifest["payload_sha256"],
                json.dumps(manifest, ensure_ascii=False),
                manifest["issued_at"],
                manifest["expires_at"],
            ),
        )
        conn.commit()

    return {
        "signed": True,
        "algorithm": envelope["algorithm"],
        "key_id": envelope["key_id"],
        "share_id": share_id,
        "share_url": share_url,
        "expires_at": manifest["expires_at"],
        "signature": envelope["signature"],
    }


# ============================================================
# 2. 公開鍵の配布（クライアント独立検証・別端末検証用 / 認証不要）
# ============================================================

@router.get("/public-keys")
def get_public_keys_api() -> Dict[str, Any]:
    return {
        "status": "success",
        "keys": [
            {
                "key_id": _signer.key_id,
                "algorithm": _signer.ALGORITHM,
                "public_key_pem": _signer.get_public_key_pem(),
                "public_key_raw_b64": _signer.get_public_key_raw_b64(),
                "active": True,
            }
        ],
    }


# ============================================================
# 3. 署名検証API（受け取ったマニフェスト＋署名が正規のTo印か検証）
# ============================================================

@router.post("/verify")
def verify_share_signature_api(req: ShareVerifyRequest) -> Dict[str, Any]:
    verifier = SignatureVerifier(load_public_key(), _signer.key_id)
    valid = verifier.verify_manifest(req.manifest, req.signature)
    available = False
    if valid:
        try:
            stored, signature = ShareRegistry().verified(req.manifest['share_id'])
            available = stored == req.manifest and signature == req.signature
        except LookupError:
            pass
    return {'verified': valid and available, 'manifest_valid': valid, 'available': available}


# ============================================================
# 4. 自分の共有リンク一覧取得（管理者認証必須）
# ============================================================

@router.get("/list")
def list_shared_items_api(
    _token: str = Depends(verify_owner_token),
) -> Dict[str, Any]:
    with _get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT share_id, title, share_type, key_id, algorithm,
                   issued_at, expires_at, revoked, revoked_at
              FROM shared_items
             ORDER BY issued_at DESC
             LIMIT 100
            """
        ).fetchall()

    items: List[Dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        d["revoked"] = bool(d["revoked"])
        d["share_url"] = f"{PUBLIC_BASE_URL}/share/{d['share_id']}"
        items.append(d)

    return {"status": "success", "items": items}


# ============================================================
# 5. 共有リンクの即時配信停止 / Revoke（管理者認証必須）
# ============================================================

@router.delete("/items/{share_id}")
def revoke_shared_item_api(
    share_id: str,
    _token: str = Depends(verify_owner_token),
) -> Dict[str, Any]:
    now_iso = datetime.now(JST).isoformat()
    with _get_db_conn() as conn:
        cur = conn.execute(
            """
            UPDATE shared_items
               SET revoked = 1,
                   revoked_at = ?
             WHERE share_id = ?
            """,
            (now_iso, share_id),
        )
        conn.commit()

    if cur.rowcount == 0:
        raise HTTPException(status_code=404, detail="指定された共有IDが見つかりません。")

    return {
        "status": "revoked",
        "share_id": share_id,
        "revoked_at": now_iso,
    }
