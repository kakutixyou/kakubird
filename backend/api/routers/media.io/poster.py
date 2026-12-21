from __future__ import annotations

import io
from typing import List, Optional
from urllib.parse import quote

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

try:
    from backend.api.services.tools.poster.poster_builder import (
        decide_theme,
        extract_poster_spec,
        generate_qr_png_bytes,
        render_poster_docx,
    )
except ImportError:
    from api.services.tools.poster.poster_builder import (
        decide_theme,
        extract_poster_spec,
        generate_qr_png_bytes,
        render_poster_docx,
    )

router = APIRouter(prefix="/api/poster", tags=["Word Poster Builder"])


@router.post("/generate")
async def generate_poster_api(
    text: str = Form(""),
    memo_file: Optional[UploadFile] = File(None),
    images: List[UploadFile] = File(default=[]),
):
    raw_text = text.strip()
    if memo_file is not None:
        raw_bytes = await memo_file.read()
        try:
            file_text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            file_text = raw_bytes.decode("cp932", errors="replace")
        raw_text = file_text.strip() or raw_text

    if not raw_text:
        raise HTTPException(status_code=400, detail="テキストまたはメモ帳(.txt)を指定してください。")

    image_buffers: List[io.BytesIO] = []
    for img in images[:2]:
        data = await img.read()
        if data:
            buf = io.BytesIO(data)
            buf.seek(0)
            image_buffers.append(buf)

    theme, _ = decide_theme(raw_text)
    spec = extract_poster_spec(raw_text, theme)
    qr_buf = generate_qr_png_bytes(spec.url)
    docx_buf = render_poster_docx(spec, theme, valid_images=image_buffers, qr_buf=qr_buf)

    filename = f"poster_{theme.id}.docx"
    headers = {
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"
    }
    return StreamingResponse(
        docx_buf,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers=headers,
    )