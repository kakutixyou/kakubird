"""URL 抽出・QRコード生成（link_navigator ペイロード構築）および関連トリガー判定。"""

from __future__ import annotations

import base64
import io
import re
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from .constants import CMDS, KEYS, RESP_TYPES

URL_PATTERN = re.compile(r"https?://[^\s<>\"'」』）\)、。]+")


def is_minigpt_request(message: str) -> bool:
    return (message or "").strip().startswith(CMDS.CMD_MINIGPT)


def is_qr_request(message: str) -> bool:
    msg_lower = (message or "").lower()
    return any(s in msg_lower for s in CMDS.URL_SCHEMES) and any(
        k in msg_lower for k in CMDS.QR_KEYWORDS
    )


def handle_text_url_to_qr(message: str) -> Optional[Dict[str, Any]]:
    if not message:
        return None
    raw_urls = URL_PATTERN.findall(message)
    urls = list(dict.fromkeys(u.rstrip(".,;:!?)") for u in raw_urls if u.strip()))
    if not urls:
        return None

    primary_url = urls[0]
    host = urlparse(primary_url).netloc or primary_url

    qr_data_url: Optional[str] = None
    qr_engine = CMDS.QR_ENGINE_UNAVAILABLE
    try:
        import qrcode  # type: ignore
        from qrcode.constants import ERROR_CORRECT_M

        qr = qrcode.QRCode(
            version=None,
            error_correction=ERROR_CORRECT_M,
            box_size=8,
            border=2,
        )
        qr.add_data(primary_url)
        qr.make(fit=True)
        img = qr.make_image(
            fill_color=CMDS.QR_FILL_COLOR,
            back_color=CMDS.QR_BACK_COLOR,
        )
        buf = io.BytesIO()
        img.save(buf, "PNG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        qr_data_url = f"data:image/png;base64,{b64}"
        qr_engine = CMDS.QR_ENGINE_OFFLINE
    except Exception:
        qr_data_url = None

    items = [
        {
            KEYS.URL: u,
            KEYS.HOST: urlparse(u).netloc or u,
            KEYS.QR_DATA_URL: qr_data_url if idx == 0 else None,
        }
        for idx, u in enumerate(urls)
    ]
    status_note = (
        "オフラインでQRコードを生成しました。"
        if qr_data_url
        else "URLを抽出しました（`pip install qrcode[pil]` でオフラインQR画像も表示できます）。"
    )
    return {
        KEYS.TYPE: RESP_TYPES.LINK_NAVIGATOR,
        KEYS.RESPONSE_TYPE: RESP_TYPES.LINK_NAVIGATOR,
        KEYS.TITLE: f"QRコード & リンクナビゲーター ({host})",
        KEYS.URL: primary_url,
        KEYS.URLS: urls,
        KEYS.HOST: host,
        KEYS.QR_DATA_URL: qr_data_url,
        KEYS.QR_ENGINE: qr_engine,
        KEYS.ITEMS: items,
        KEYS.MESSAGE: f"🔗 **{host}** の{status_note}",
    }