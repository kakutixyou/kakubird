# api/services/handlers/ChatHandler/optional_deps.py
# -*- coding: utf-8 -*-
"""
任意依存（LocalLLM / PromptBuilder / ProjectBuildService）の読み込み。

方針:
1. 自作モデル (to_model.adapters.local_model_adapter.LocalModelAdapter) を最優先で読み込む。
2. to-model-app/src に自動で sys.path を通し、環境差による ImportError を防ぐ。
3. 従来の GGUF / 旧構成の import パスもフォールバックとして維持する。
4. 依存関係が見つからない場合は warning を出し、None を返す。
5. ChatPromptBuilder / PromptBuilder の両方のクラス名に対応する。
"""

from __future__ import annotations

import importlib
import logging
import sys
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

logger = logging.getLogger(__name__)


# ============================================================
# Auto-discover to-model-app/src in sys.path
# ============================================================

def _ensure_to_model_src_on_path() -> None:
    """
    プロジェクトルート配下の `to-model-app/src` を自動検出し、
    sys.path に追加して `import to_model` を確実に成功させる。
    """
    current = Path(__file__).resolve()
    for parent in current.parents:
        candidate = parent / "to-model-app" / "src"
        if candidate.is_dir():
            candidate_str = str(candidate)
            if candidate_str not in sys.path:
                sys.path.insert(0, candidate_str)
                logger.debug("Added to-model-app/src to sys.path: %s", candidate_str)
            break


_ensure_to_model_src_on_path()


# ============================================================
# Optional import
# ============================================================

def import_optional(
    module_paths: Iterable[str],
    attr: str,
) -> Optional[Any]:
    """
    複数の候補パスから属性を読み込む。
    """
    errors: list[str] = []

    for module_path in module_paths:
        try:
            module = importlib.import_module(module_path)
        except Exception as exc:
            errors.append(
                f"{module_path}: "
                f"{type(exc).__name__}: {exc}"
            )
            continue

        try:
            value = getattr(module, attr)
        except AttributeError as exc:
            errors.append(
                f"{module_path}.{attr}: "
                f"{type(exc).__name__}: {exc}"
            )
            continue

        logger.info(
            "✅ Optional dependency loaded: %s.%s",
            module_path,
            attr,
        )
        print(f"✅ [optional_deps] Loaded: {module_path}.{attr}", flush=True)
        return value

    logger.warning(
        "Optional dependency '%s' is unavailable. Tried: %s",
        attr,
        " | ".join(errors) if errors else "(no paths provided)",
    )
    return None


def import_optional_attrs(
    module_paths: Iterable[str],
    attrs: Sequence[str],
) -> Optional[Any]:
    """
    モジュール候補と属性名候補を組み合わせて読み込む。
    """
    errors: list[str] = []

    for module_path in module_paths:
        try:
            module = importlib.import_module(module_path)
        except Exception as exc:
            errors.append(
                f"{module_path}: "
                f"{type(exc).__name__}: {exc}"
            )
            continue

        for attr in attrs:
            try:
                value = getattr(module, attr)
            except AttributeError:
                continue

            logger.info(
                "✅ Optional dependency loaded: %s.%s",
                module_path,
                attr,
            )
            print(f"✅ [optional_deps] Loaded: {module_path}.{attr}", flush=True)
            return value

        errors.append(
            f"{module_path}: "
            f"none of the attributes found: {', '.join(attrs)}"
        )

    logger.warning(
        "Optional dependency with attributes %s is unavailable. Tried: %s",
        ", ".join(attrs),
        " | ".join(errors) if errors else "(no paths provided)",
    )
    return None


# ============================================================
# LocalLLMEngine (自作モデル to_model を最優先)
# ============================================================

LocalLLMEngine = import_optional_attrs(
    (
        # 1. 自作モデルアダプター (to-model-app) を最優先！
        "to_model.adapters.local_model_adapter",

        # 2. 現在の実ファイル配置（GGUF等へのフォールバック）
        "api.services.llm.LocalLLMEngine",

        # 3. 旧構成・移動後の構成との互換性
        "api.services.project_generation.llm.LocalLLMEngine",
        "project_generation.llm.LocalLLMEngine",
    ),
    (
        "LocalModelAdapter",
        "LocalLLMEngine",
    ),
)


# ============================================================
# PromptBuilder
# ============================================================

PromptBuilder = import_optional_attrs(
    (
        # 現在のLLMフォルダーを優先
        "api.services.llm.ChatPromptBuilder",

        # 旧構成との互換性
        "api.services.project_generation.llm.ChatPromptBuilder",
        "project_generation.llm.ChatPromptBuilder",
    ),
    (
        # モジュール内の実際のクラス名に対応
        "PromptBuilder",
        "ChatPromptBuilder",
    ),
)


# ============================================================
# ProjectBuildService
# ============================================================

ProjectBuildService = import_optional(
    (
        "api.services.project_generation.ProjectBuildService",
        "api.services.project_generation.project_build_service",
        "project_generation.ProjectBuildService",
    ),
    "ProjectBuildService",
)


# ============================================================
# Diagnostics
# ============================================================

def get_optional_deps_status() -> dict[str, bool]:
    """
    任意依存がクラス・関数として読み込めたかを確認する。
    """
    return {
        "LocalLLMEngine": LocalLLMEngine is not None,
        "PromptBuilder": PromptBuilder is not None,
        "ProjectBuildService": ProjectBuildService is not None,
    }


def log_optional_deps_status() -> dict[str, bool]:
    """
    依存関係の読み込み状況をログに出力して返す。
    """
    status = get_optional_deps_status()

    for name, loaded in status.items():
        if loaded:
            logger.info(
                "Optional dependency available: %s",
                name,
            )
        else:
            logger.warning(
                "Optional dependency unavailable: %s",
                name,
            )

    return status