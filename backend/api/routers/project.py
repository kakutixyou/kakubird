# backend/api/routers/project.py
from __future__ import annotations

import os
import shutil
import tempfile
import zipfile
from datetime import datetime

from fastapi import APIRouter, File, HTTPException, UploadFile

from core.ai_state_manager import save_current_state
from core.memory_manager import save_memory, save_project_analysis
from core.project_scanner import build_project_summary, detect_hotspots, scan_project
from core.session_manager import add_recent_action

router = APIRouter(tags=["Project Analysis"])


# ============================================================
# 1. Project Scan (ローカルディレクトリの解析)
# ============================================================


@router.post("/api/project/scan")
async def project_scan_api(project_path: str):
    """指定されたローカルディレクトリのパスを解析し、プロジェクト構造を読み込む。"""
    if not os.path.exists(project_path):
        raise HTTPException(
            status_code=404,
            detail=f"Project Path Not Found: {project_path}",
        )

    project_name = os.path.basename(project_path.rstrip("/\\"))

    try:
        result = scan_project(
            target_dir=project_path,
            project_name=project_name,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Scan failed: {exc}",
        ) from exc

    add_recent_action("project_scan", f"{project_path} を解析")

    return {
        "status": "success",
        "result": result,
    }


# ============================================================
# 2. ZIP Upload (ZIPファイルをアップロードして解析・記憶)
# ============================================================


@router.post("/api/memory/upload-zip")
async def upload_zip_memory(file: UploadFile = File(...)):
    """ZIPファイルを解凍してプロジェクト解析を実行し、AIの記憶（メモリ）に保存する。"""
    print(f"📦 ZIP Upload Started: {file.filename}", flush=True)

    temp_dir = tempfile.mkdtemp()
    safe_filename = getattr(file, "filename", None) or "uploaded.zip"
    zip_path = os.path.join(temp_dir, safe_filename)

    try:
        with open(zip_path, "wb") as f:
            shutil.copyfileobj(file.file, f)

        extract_dir = os.path.join(temp_dir, "project")
        os.makedirs(extract_dir, exist_ok=True)

        with zipfile.ZipFile(zip_path, "r") as zip_ref:
            zip_ref.extractall(extract_dir)

        project_name = os.path.splitext(safe_filename)[0]
        result = scan_project(
            target_dir=extract_dir,
            project_name=project_name,
        )

        summary = build_project_summary(project_name)
        hotspots = detect_hotspots(project_name)

        save_project_analysis(project_name, result)
        save_memory(key=f"project_summary_{project_name}", value=summary)
        save_current_state(
            {
                "active_project": project_name,
                "last_uploaded_zip": safe_filename,
                "last_scan_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        )

        add_recent_action("upload_zip", f"{safe_filename} をAIへ記憶")
        print(f"✅ ZIP解析完了: {project_name}", flush=True)

        return {
            "status": "success",
            "project_name": project_name,
            "summary": summary,
            "hotspots": hotspots[:10],
            "statistics": result.get("statistics", {}),
            "message": f"{project_name} の構造を記憶しました",
        }

    except zipfile.BadZipFile as exc:
        raise HTTPException(status_code=400, detail="Invalid ZIP File") from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Internal Server Error: {exc}") from exc
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)