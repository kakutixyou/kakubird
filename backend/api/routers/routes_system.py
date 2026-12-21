# To/backend/api/routes_system.py
from __future__ import annotations

# import logging
# import os
# import re
# import sqlite3
# import sys
# from datetime import datetime
# from pathlib import Path
# from typing import Any, Dict, List, Optional

# import httpx
# from fastapi import APIRouter, Depends, Header, HTTPException, Query
# from fastapi.responses import FileResponse
# from pydantic import BaseModel, Field

# logger = logging.getLogger(__name__)

# # パス解決設定
# current_dir = os.path.dirname(os.path.abspath(__file__))  # .../backend/api
# backend_dir = os.path.dirname(current_dir)                # .../backend
# project_root = os.path.dirname(backend_dir)               # .../To (プロジェクトルート)

# if project_root not in sys.path:
#     sys.path.append(project_root)
# if backend_dir not in sys.path:
#     sys.path.append(backend_dir)

# # 求人評価モジュールの安全なインポート
# try:
#     from plugins.recruit.evaluator import evaluate as evaluate_job
# except ImportError:
#     evaluate_job = None

# # コア機能のインポート
# from core.session_manager import get_active_session, set_active_file, add_recent_action
# from core.context_builder import build_ai_context
# from core.ai_state_manager import load_current_state
# from core.memory_manager import load_memory

# # 認証モジュールのインポート（未配置環境でもフォールバック可能にする）
# try:
#     from core.security import verify_api_key
# except ImportError:
#     async def verify_api_key(x_api_key: Optional[str] = Header(default=None)) -> bool:
#         expected = os.getenv("TO_LOCAL_API_KEY")
#         if expected and x_api_key != expected:
#             raise HTTPException(status_code=403, detail="APIキー認証に失敗しました。")
#         return True

# # SQLビルダー関連のインポート
# try:
#     from plugins.sql_builder_v2.backend_sql_v2.api_sql_v2.ai.schema_loader import load_sqlite_schema
# except ImportError:
#     load_sqlite_schema = None

# # APIRouterの初期化
# router = APIRouter()

# BASE_DIR = backend_dir
# AI_MEMORY_DIR = os.path.join(BASE_DIR, ".ai_memory")
# OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "gemma3")
# SCRAPER_API_BASE = os.getenv("SCRAPER_API_BASE", "http://127.0.0.1:8000").rstrip("/")

# # 保存先ディレクトリの共通設定
# DB_DIR = os.path.join(project_root, "db", "migrations")

# # セキュリティ境界用の定数
# SAFE_DB_ROOT = Path(DB_DIR).resolve()
# SAFE_PROJECT_ROOT = Path(project_root).resolve()
# FORBIDDEN_FILE_NAMES = {
#     ".env",
#     ".env.local",
#     ".env.production",
#     "id_rsa",
#     "credentials.json",
# }
# FORBIDDEN_SUFFIXES = {".pem", ".key", ".pfx", ".db", ".sqlite", ".sqlite3"}
# _SAFE_NAME_RE = re.compile(r"^[a-zA-Z0-9_\-]+$")
# _SAFE_TABLE_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")
# MAX_TEXT_FILE_BYTES = 2 * 1024 * 1024  # 2MB上限
# ↑後でレガシー版を使うとなった時に、困るとまずいので保管
from __future__ import annotations

import ast
import shutil
from pathlib import Path
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

try:
    from api.security.route_security_guard import require_admin_token
    from api.services.manager.KnowledgeTestManager import KnowledgeTestManager
    from api.services.tools.ast_import_injector import inject_missing_imports_and_append
    from api.services.tools.route_advisor_tool import RouteAdvisorTool
except ImportError:
    from security.route_security_guard import require_admin_token
    from KnowledgeTestManager import KnowledgeTestManager
    from services.tools.ast_import_injector import inject_missing_imports_and_append
    from services.tools.route_advisor_tool import RouteAdvisorTool

router = APIRouter()

ALLOWED_ROUTE_FILES = {
    "routes_chat.py",
    "routes_knowledge.py",
    "routes_compute.py",
    "routes_external.py",
    "routes_media_io.py",
    "routes_system.py",
}


def _get_routers_dir() -> Path:
    """対象routesフォルダのパスを返す（pytest時はmonkeypatchで差し替え可能）"""
    return Path(__file__).resolve().parent


def _resolve_validated_route_path(target_file: str) -> Path:
    """ホワイトリスト検証とパストラバーサル防止を行った対象ファイルパスを返す"""
    if target_file not in ALLOWED_ROUTE_FILES:
        raise HTTPException(
            status_code=400,
            detail=f"許可されていないファイルです: {target_file}",
        )
    routers_dir = _get_routers_dir().resolve()
    target_path = (routers_dir / target_file).resolve()
    if target_path.parent != routers_dir:
        raise HTTPException(status_code=400, detail="不正なファイルパスです。")
    return target_path


class ApplyRouteCodeRequest(BaseModel):
    target_file: str = Field(..., description="6つのroutes_*.pyのいずれか")
    code: str = Field(..., min_length=10, description="追記するPythonコード")
    required_imports: Optional[str] = Field(
        default=None,
        description="追加したいimport文ブロック（省略時はcode内のASTから自動検出）",
    )


class RollbackRouteCodeRequest(BaseModel):
    target_file: str = Field(..., description="復元対象のroutes_*.pyのいずれか")


class RunTestRequest(BaseModel):
    target_file: Optional[str] = Field(
        default="ALL",
        description="実行するテストファイル名（例: test_ast_import_injector.py）または ALL",
    )


@router.post(
    "/api/system/apply-route-code",
    dependencies=[Depends(require_admin_token)],
)
async def apply_route_code(payload: ApplyRouteCodeRequest):
    """不足importをAST解析で先頭付近へ自動補完し、バックアップ付きでroutesファイルへ追記する"""
    target_path = _resolve_validated_route_path(payload.target_file)

    if not target_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"{payload.target_file} が見つかりません。",
        )

    original_text = target_path.read_text(encoding="utf-8")

    try:
        merged_text, added_imports = inject_missing_imports_and_append(
            original_text=original_text,
            code_snippet=payload.code,
            extra_imports_text=payload.required_imports,
        )
    except SyntaxError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"Python構文エラーのため書き込みを中止しました (行 {exc.lineno}): {exc.msg}",
        ) from exc

    backup_path = target_path.with_suffix(".py.bak")
    shutil.copy2(target_path, backup_path)
    target_path.write_text(merged_text, encoding="utf-8")

    import_note = (
        f" / 自動補完import: {', '.join(added_imports)}"
        if added_imports
        else " / 追加importなし（既存で充足）"
    )

    return {
        "status": "applied",
        "target_file": payload.target_file,
        "backup_file": backup_path.name,
        "added_imports": added_imports,
        "message": f"{payload.target_file} にAPIコードを追記しました（{backup_path.name}作成{import_note}）。",
    }


@router.post(
    "/api/system/rollback-route-code",
    dependencies=[Depends(require_admin_token)],
)
async def rollback_route_code(payload: RollbackRouteCodeRequest):
    """.py.bak バックアップから対象routesファイルを追記前の状態へワンクリック復元する"""
    target_path = _resolve_validated_route_path(payload.target_file)
    backup_path = target_path.with_suffix(".py.bak")

    if not backup_path.exists():
        raise HTTPException(
            status_code=404,
            detail=f"復元可能なバックアップ ({backup_path.name}) が見つかりません。",
        )

    backup_text = backup_path.read_text(encoding="utf-8")

    try:
        ast.parse(backup_text)
    except SyntaxError as exc:
        raise HTTPException(
            status_code=422,
            detail=f"バックアップファイル ({backup_path.name}) に構文エラーがあるため復元を中止しました: {exc.msg}",
        ) from exc

    target_path.write_text(backup_text, encoding="utf-8")
    backup_path.unlink(missing_ok=True)

    return {
        "status": "rolled_back",
        "target_file": payload.target_file,
        "restored_from": backup_path.name,
        "message": f"{payload.target_file} をバックアップ ({backup_path.name}) から元の状態へ復元しました。",
    }


@router.get("/api/system/tests/discover")
async def discover_system_tests():
    """testsフォルダー内のテスト一覧を返す"""
    manager = KnowledgeTestManager()
    tests = [t.to_dict() for t in manager.discover_tests()]
    return {
        "tests_dir": str(manager.tests_dir),
        "total_files": len(tests),
        "total_cases": sum(t["test_count"] for t in tests),
        "tests": tests,
    }


@router.post(
    "/api/system/tests/run",
    dependencies=[Depends(require_admin_token)],
)
async def run_system_test(payload: RunTestRequest):
    """選択されたテストを pytest で実行する（管理者認証必須）"""
    manager = KnowledgeTestManager()
    try:
        report = manager.run_pytest(payload.target_file)
        return report.to_dict()
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"テスト実行エラー: {exc}") from exc


@router.get("/api/system/route-study-summary")
async def get_route_study_summary():
    """6つのroutes_*.pyそれぞれの実装済みAPI一覧と役割を返す"""
    advisor = RouteAdvisorTool()
    rules = advisor._load_rules()
    summary = []
    for route_file, spec in rules.items():
        endpoints = advisor.inspect_existing_endpoints(route_file)
        summary.append({
            "route_file": route_file,
            "role": spec.get("role", ""),
            "endpoint_prefix": spec.get("endpoint_prefix", "/api/"),
            "keywords": spec.get("keywords", []),
            "endpoints": endpoints,
            "endpoint_count": len(endpoints),
        })
    return {"routes": summary}
# ============================================================
# APIサービス一覧取得
# OllamaHandler・フロントエンド・自作AI Toとの連携用
# ============================================================

@router.get(
    "/api/system/services",
    dependencies=[Depends(require_admin_token)],
)
async def discover_services():
    """
    Toが管理しているAPIサービスの一覧を取得する。

    主な用途:
    - OllamaHandlerへのシステム情報提供
    - フロントエンドへのAPI一覧提供
    - 自作AIによるAPI構成の理解
    - 6つのroutesファイルの役割確認
    """

    services = []
    warnings = []

    try:
        advisor = RouteAdvisorTool()
        rules = advisor._load_rules()

    except Exception:
        return {
            "status": "error",
            "version": "2.0.0",
            "total_services": 0,
            "services": [],
            "message": "API構成情報の取得に失敗しました。",
        }

    # routesごとの表示情報
    route_metadata = {
        "routes_chat.py": {
            "id": "chat",
            "name": "Chat API",
            "icon": "message-circle",
            "description": "AIとの会話・推論・Handler連携",
        },
        "routes_knowledge.py": {
            "id": "knowledge",
            "name": "Knowledge API",
            "icon": "book-open",
            "description": "知識・JSON・検索・記憶管理",
        },
        "routes_compute.py": {
            "id": "compute",
            "name": "Compute API",
            "icon": "calculator",
            "description": "計算・データ処理・コード解析",
        },
        "routes_external.py": {
            "id": "external",
            "name": "External API",
            "icon": "globe",
            "description": "外部サービス・GitHub・天気などの連携",
        },
        "routes_media_io.py": {
            "id": "media_io",
            "name": "Media IO API",
            "icon": "image",
            "description": "画像・動画・音声・ファイル処理",
        },
        "routes_system.py": {
            "id": "system",
            "name": "System API",
            "icon": "settings",
            "description": "システム管理・API管理・テスト",
        },
    }

    for route_file, metadata in route_metadata.items():

        # 許可されたroutesファイルのみ処理
        if route_file not in ALLOWED_ROUTE_FILES:
            continue

        spec = rules.get(route_file, {})

        # ファイルの存在確認
        route_path = _get_routers_dir() / route_file
        exists = route_path.is_file()

        endpoints = []
        inspection_status = "not_found"

        # 既存APIの解析
        if exists:
            try:
                endpoints = advisor.inspect_existing_endpoints(
                    route_file
                )
                inspection_status = "success"

            except Exception:
                inspection_status = "error"
                warnings.append(
                    f"{route_file} のAPI解析に失敗しました。"
                )

        # サービス情報を登録
        services.append({
            "id": metadata["id"],
            "name": metadata["name"],
            "description": spec.get(
                "role",
                metadata["description"],
            ),
            "icon": metadata["icon"],
            "route_file": route_file,
            "endpoint_base": spec.get(
                "endpoint_prefix",
                "/api/",
            ),
            "keywords": spec.get("keywords", []),
            "exists": exists,
            "inspection_status": inspection_status,
            "endpoint_count": len(endpoints),
            "capabilities": endpoints,
        })

    return {
        "status": "partial" if warnings else "success",
        "version": "2.0.0",
        "total_services": len(services),
        "total_endpoints": sum(
            service["endpoint_count"]
            for service in services
        ),
        "services": services,
        "warnings": warnings,
    }