"""Safely package a validated generated project as a ZIP archive.

This module performs no build or validation of generated source code.  The
caller (normally ``ProjectBuildService``) must invoke it only after
``BuildValidator`` and any repair/revalidation pass have succeeded.

The implementation is intentionally deterministic, offline, and compatible
with the historical ``package_project``, ``create_zip``, and ``pack`` entry
points used by earlier ProjectBuildService versions.
"""

from __future__ import annotations

import os
import re
import tempfile
import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple, Union


PathLike = Union[str, os.PathLike[str]]


@dataclass
class ZipPackageResult:
    """Backward-compatible result returned to ``ProjectBuildService``."""

    success: bool
    project_name: str
    zip_path: Optional[str]
    files_added: int
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        # Keep these keys stable: ProjectBuildService and ProjectBuildBlock may
        # consume the dictionary directly.
        return {
            "success": self.success,
            "project_name": self.project_name,
            "zip_path": self.zip_path,
            "files_added": self.files_added,
            "error": self.error,
        }


class ZipPackagingError(RuntimeError):
    """Expected, user-displayable packaging failure."""


class ZipPackager:
    """Create and verify a project ZIP without following symbolic links."""

    DEFAULT_IGNORED_NAMES: Set[str] = {
        ".DS_Store",
        ".env",
        ".git",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        ".tox",
        ".venv",
        "__pycache__",
        "coverage",
        "dist",
        "generated_zips",
        "node_modules",
    }

    WINDOWS_RESERVED_NAMES: Set[str] = {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }

    CONTROL_CHAR_PATTERN = re.compile(r"[\x00-\x1f\x7f]")
    INVALID_PROJECT_NAME_PATTERN = re.compile(r"[<>:\"/\\|?*]")
    WHITESPACE_PATTERN = re.compile(r"\s+")

    def __init__(
        self,
        zip_output_dir: PathLike = "generated_zips",
        *,
        output_root: Optional[PathLike] = None,
        zip_output_root: Optional[PathLike] = None,
        enable_debug: bool = False,
        max_files: int = 10_000,
        max_file_bytes: int = 100 * 1024 * 1024,
        max_total_bytes: int = 500 * 1024 * 1024,
        compression_level: int = 6,
    ) -> None:
        configured_root: PathLike
        if zip_output_root is not None:
            configured_root = zip_output_root
        elif output_root is not None:
            configured_root = output_root
        else:
            environment_root = os.getenv("PROJECT_ZIP_OUTPUT_ROOT", "").strip()
            configured_root = environment_root or zip_output_dir

        raw_output_root = Path(configured_root).expanduser()
        if raw_output_root.exists() and raw_output_root.is_symlink():
            raise ValueError("ZIP出力フォルダにシンボリックリンクは使用できません。")

        self.output_root = raw_output_root.resolve()
        self.zip_output_dir = self.output_root  # historical public attribute
        self.zip_output_root = self.output_root  # historical public attribute
        self.enable_debug = bool(enable_debug)
        self.max_files = self._positive_int(max_files, "max_files")
        self.max_file_bytes = self._positive_int(max_file_bytes, "max_file_bytes")
        self.max_total_bytes = self._positive_int(max_total_bytes, "max_total_bytes")
        self.compression_level = max(0, min(9, int(compression_level)))
        self.last_diagnostics: List[str] = []

    def package(
        self,
        project_root: PathLike,
        project_name: Optional[str] = None,
        ignore_names: Optional[Iterable[str]] = None,
    ) -> ZipPackageResult:
        """Package ``project_root`` and return a machine-readable result.

        The archive is first written to a temporary file, fully verified, and
        only then atomically moved to ``<output_root>/<project_name>.zip``.
        Existing final archives are replaced only after the new archive passes
        verification.
        """

        self.last_diagnostics = []
        source_input = Path(project_root).expanduser()
        fallback_name = source_input.name or "generated-app"

        try:
            safe_name = self._sanitize_project_name(project_name or fallback_name)
        except (TypeError, ValueError) as exc:
            return ZipPackageResult(False, fallback_name, None, 0, str(exc))

        temporary_path: Optional[Path] = None
        try:
            source_root = self._validate_source_root(source_input)
            self._prepare_output_root()

            final_path = self._resolve_output_path(safe_name)
            ignored_names, ignored_paths = self._normalize_ignores(ignore_names)
            files, total_bytes = self._collect_files(
                source_root,
                ignored_names=ignored_names,
                ignored_paths=ignored_paths,
            )
            if not files:
                raise ZipPackagingError("ZIPへ追加できるファイルがありません。")

            self._debug(
                f"Packaging project={safe_name} files={len(files)} bytes={total_bytes}"
            )
            temporary_path = self._allocate_temporary_path(safe_name)
            self._write_archive(
                temporary_path,
                source_root=source_root,
                project_name=safe_name,
                files=files,
            )
            self._verify_archive(
                temporary_path,
                expected_project_name=safe_name,
                expected_files=files,
                expected_source_root=source_root,
            )

            os.replace(temporary_path, final_path)
            temporary_path = None

            # Verify the final path too.  This also detects an unexpected
            # filesystem-level replacement between os.replace and return.
            self._verify_archive(
                final_path,
                expected_project_name=safe_name,
                expected_files=files,
                expected_source_root=source_root,
            )
            self._debug(f"ZIP created: {final_path}")
            return ZipPackageResult(
                success=True,
                project_name=safe_name,
                zip_path=str(final_path),
                files_added=len(files),
                error=None,
            )
        except (OSError, ValueError, zipfile.BadZipFile, ZipPackagingError) as exc:
            self._debug(f"Packaging failed: {type(exc).__name__}: {exc}")
            return ZipPackageResult(
                success=False,
                project_name=safe_name,
                zip_path=None,
                files_added=0,
                error=f"{type(exc).__name__}: {exc}",
            )
        finally:
            if temporary_path is not None:
                self._safe_unlink_temporary(temporary_path)

    # ------------------------------------------------------------------
    # Backward-compatible public aliases
    # ------------------------------------------------------------------
    def package_project(
        self,
        project_root: PathLike,
        project_name: Optional[str] = None,
        ignore_names: Optional[Iterable[str]] = None,
    ) -> ZipPackageResult:
        return self.package(project_root, project_name, ignore_names)

    def create_zip(
        self,
        project_root: PathLike,
        project_name: Optional[str] = None,
        ignore_names: Optional[Iterable[str]] = None,
    ) -> ZipPackageResult:
        return self.package(project_root, project_name, ignore_names)

    def pack(
        self,
        project_root: PathLike,
        project_name: Optional[str] = None,
        ignore_names: Optional[Iterable[str]] = None,
    ) -> ZipPackageResult:
        return self.package(project_root, project_name, ignore_names)

    def verify_zip(
        self,
        zip_path: PathLike,
        expected_project_name: Optional[str] = None,
    ) -> bool:
        """Return whether an existing ZIP is structurally and path safe."""

        try:
            archive = Path(zip_path).expanduser().resolve(strict=True)
            safe_name = (
                self._sanitize_project_name(expected_project_name)
                if expected_project_name
                else None
            )
            self._verify_archive(
                archive,
                expected_project_name=safe_name,
                expected_files=None,
                expected_source_root=None,
            )
            return True
        except (OSError, ValueError, zipfile.BadZipFile, ZipPackagingError):
            return False

    # ------------------------------------------------------------------
    # Input and path validation
    # ------------------------------------------------------------------
    def _validate_source_root(self, source_input: Path) -> Path:
        if not source_input.exists():
            raise ZipPackagingError("Project folderが存在しません。")
        if source_input.is_symlink():
            raise ZipPackagingError("Project folderにシンボリックリンクは使用できません。")
        source_root = source_input.resolve(strict=True)
        if not source_root.is_dir():
            raise ZipPackagingError("project_rootはディレクトリである必要があります。")
        return source_root

    def _prepare_output_root(self) -> None:
        self.output_root.mkdir(parents=True, exist_ok=True)
        if self.output_root.is_symlink() or not self.output_root.is_dir():
            raise ZipPackagingError("ZIP出力先が安全なディレクトリではありません。")

    def _resolve_output_path(self, project_name: str) -> Path:
        candidate = (self.output_root / f"{project_name}.zip").resolve()
        if candidate.parent != self.output_root:
            raise ZipPackagingError("ZIP出力パスが出力フォルダ外を参照しています。")
        return candidate

    @classmethod
    def _sanitize_project_name(cls, value: str) -> str:
        normalized = unicodedata.normalize("NFKC", str(value or "")).strip()
        normalized = cls.CONTROL_CHAR_PATTERN.sub("", normalized)
        normalized = cls.INVALID_PROJECT_NAME_PATTERN.sub("-", normalized)
        normalized = cls.WHITESPACE_PATTERN.sub("-", normalized)
        normalized = re.sub(r"-+", "-", normalized).strip(" .-")

        if not normalized or normalized in {".", ".."}:
            raise ValueError("有効なproject_nameを指定してください。")
        if Path(normalized).name != normalized:
            raise ValueError("project_nameにはファイル名だけを指定してください。")
        if normalized.split(".", 1)[0].upper() in cls.WINDOWS_RESERVED_NAMES:
            raise ValueError("Windows予約名はproject_nameに使用できません。")

        # Keep the final filename comfortably below common Windows limits.
        if len(normalized) > 100:
            normalized = normalized[:100].rstrip(" .-")
        if not normalized:
            raise ValueError("project_nameを安全なZIP名へ変換できませんでした。")
        return normalized

    def _normalize_ignores(
        self, ignore_names: Optional[Iterable[str]]
    ) -> Tuple[Set[str], Set[str]]:
        ignored_names = {name.casefold() for name in self.DEFAULT_IGNORED_NAMES}
        ignored_paths: Set[str] = set()

        for raw in ignore_names or ():
            normalized = str(raw or "").replace("\\", "/").strip().strip("/")
            if not normalized:
                continue
            if normalized in {".", ".."} or ".." in PurePosixPath(normalized).parts:
                raise ValueError(f"危険な除外パスです: {raw}")
            if "/" in normalized:
                ignored_paths.add(normalized.casefold())
            else:
                ignored_names.add(normalized.casefold())
        return ignored_names, ignored_paths

    # ------------------------------------------------------------------
    # File collection
    # ------------------------------------------------------------------
    def _collect_files(
        self,
        source_root: Path,
        *,
        ignored_names: Set[str],
        ignored_paths: Set[str],
    ) -> Tuple[List[Path], int]:
        files: List[Path] = []
        total_bytes = 0
        output_is_inside_source = self._path_is_inside(self.output_root, source_root)

        for current_text, directory_names, file_names in os.walk(
            source_root, topdown=True, followlinks=False
        ):
            current = Path(current_text)

            safe_directories: List[str] = []
            for name in sorted(directory_names, key=str.casefold):
                candidate = current / name
                relative = self._relative_posix(candidate, source_root)
                if self._is_ignored(relative, name, ignored_names, ignored_paths):
                    continue
                if candidate.is_symlink():
                    self._debug(f"Skipped symlink directory: {relative}")
                    continue
                resolved = candidate.resolve(strict=True)
                self._require_inside(resolved, source_root)
                if output_is_inside_source and self._path_is_inside(
                    resolved, self.output_root
                ):
                    self._debug(f"Skipped ZIP output directory: {relative}")
                    continue
                safe_directories.append(name)
            directory_names[:] = safe_directories

            for name in sorted(file_names, key=str.casefold):
                candidate = current / name
                relative = self._relative_posix(candidate, source_root)
                if self._is_ignored(relative, name, ignored_names, ignored_paths):
                    continue
                if candidate.is_symlink():
                    self._debug(f"Skipped symlink file: {relative}")
                    continue

                resolved = candidate.resolve(strict=True)
                self._require_inside(resolved, source_root)
                if not resolved.is_file():
                    continue
                if output_is_inside_source and self._path_is_inside(
                    resolved, self.output_root
                ):
                    continue

                size = resolved.stat().st_size
                if size > self.max_file_bytes:
                    raise ZipPackagingError(
                        f"ファイルサイズ上限を超えています: {relative} "
                        f"({size} > {self.max_file_bytes})"
                    )
                total_bytes += size
                if total_bytes > self.max_total_bytes:
                    raise ZipPackagingError(
                        "Project全体のZIP対象サイズ上限を超えています: "
                        f"{total_bytes} > {self.max_total_bytes}"
                    )

                files.append(resolved)
                if len(files) > self.max_files:
                    raise ZipPackagingError(
                        f"ZIP対象ファイル数の上限を超えています: {self.max_files}"
                    )

        files.sort(key=lambda path: self._relative_posix(path, source_root).casefold())
        return files, total_bytes

    @staticmethod
    def _is_ignored(
        relative: str,
        name: str,
        ignored_names: Set[str],
        ignored_paths: Set[str],
    ) -> bool:
        relative_cf = relative.casefold()
        name_cf = name.casefold()
        if name_cf.startswith(".env."):
            return True
        if name_cf in ignored_names:
            return True
        return any(
            relative_cf == ignored
            or relative_cf.startswith(f"{ignored}/")
            for ignored in ignored_paths
        )

    # ------------------------------------------------------------------
    # Archive creation and verification
    # ------------------------------------------------------------------
    def _allocate_temporary_path(self, project_name: str) -> Path:
        descriptor, name = tempfile.mkstemp(
            prefix=f".{project_name}-",
            suffix=".zip.tmp",
            dir=str(self.output_root),
        )
        os.close(descriptor)
        return Path(name).resolve()

    def _write_archive(
        self,
        archive_path: Path,
        *,
        source_root: Path,
        project_name: str,
        files: Sequence[Path],
    ) -> None:
        with zipfile.ZipFile(
            archive_path,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=self.compression_level,
            allowZip64=True,
        ) as archive:
            for path in files:
                resolved = path.resolve(strict=True)
                self._require_inside(resolved, source_root)
                if resolved.is_symlink() or not resolved.is_file():
                    raise ZipPackagingError(
                        f"ZIP作成中にファイル状態が変化しました: {path.name}"
                    )

                relative = self._relative_posix(resolved, source_root)
                member_name = self._safe_member_name(project_name, relative)
                archive.write(resolved, arcname=member_name)

    def _verify_archive(
        self,
        archive_path: Path,
        *,
        expected_project_name: Optional[str],
        expected_files: Optional[Sequence[Path]],
        expected_source_root: Optional[Path],
    ) -> None:
        if not archive_path.is_file():
            raise ZipPackagingError("ZIPファイルが作成されていません。")
        if archive_path.stat().st_size <= 0:
            raise ZipPackagingError("作成されたZIPファイルが空です。")
        if not zipfile.is_zipfile(archive_path):
            raise ZipPackagingError("作成結果が有効なZIP形式ではありません。")

        with zipfile.ZipFile(archive_path, mode="r") as archive:
            infos = archive.infolist()
            file_infos = [info for info in infos if not info.is_dir()]
            if not file_infos:
                raise ZipPackagingError("ZIP内にファイルがありません。")
            if len(file_infos) > self.max_files:
                raise ZipPackagingError("ZIP内ファイル数が上限を超えています。")

            names: Set[str] = set()
            uncompressed_total = 0
            for info in file_infos:
                self._validate_member_name(info.filename, expected_project_name)
                if info.filename in names:
                    raise ZipPackagingError(
                        f"ZIP内に重複したパスがあります: {info.filename}"
                    )
                names.add(info.filename)

                if info.file_size < 0 or info.file_size > self.max_file_bytes:
                    raise ZipPackagingError(
                        f"ZIP内ファイルサイズが不正です: {info.filename}"
                    )
                uncompressed_total += info.file_size
                if uncompressed_total > self.max_total_bytes:
                    raise ZipPackagingError("ZIP展開後サイズが上限を超えています。")

            corrupted = archive.testzip()
            if corrupted is not None:
                raise ZipPackagingError(
                    f"ZIPのCRC検証に失敗しました: {corrupted}"
                )

            if expected_files is not None and expected_source_root is not None:
                project_name = expected_project_name or ""
                expected_names = {
                    self._safe_member_name(
                        project_name,
                        self._relative_posix(path, expected_source_root),
                    )
                    for path in expected_files
                }
                if names != expected_names:
                    missing = sorted(expected_names - names)
                    unexpected = sorted(names - expected_names)
                    details: List[str] = []
                    if missing:
                        details.append(f"missing={missing[:5]}")
                    if unexpected:
                        details.append(f"unexpected={unexpected[:5]}")
                    raise ZipPackagingError(
                        "ZIP内容が収集済みファイル一覧と一致しません。"
                        + (" " + " ".join(details) if details else "")
                    )

    @classmethod
    def _safe_member_name(cls, project_name: str, relative: str) -> str:
        relative_path = PurePosixPath(relative.replace("\\", "/"))
        if relative_path.is_absolute():
            raise ZipPackagingError("ZIP内パスを絶対パスにはできません。")
        parts = relative_path.parts
        if not parts or any(part in {"", ".", ".."} for part in parts):
            raise ZipPackagingError(f"危険なZIP内パスです: {relative}")
        if any(cls.CONTROL_CHAR_PATTERN.search(part) for part in parts):
            raise ZipPackagingError(f"制御文字を含むZIP内パスです: {relative}")
        return PurePosixPath(project_name, *parts).as_posix()

    @classmethod
    def _validate_member_name(
        cls, member_name: str, expected_project_name: Optional[str]
    ) -> None:
        if "\\" in member_name or cls.CONTROL_CHAR_PATTERN.search(member_name):
            raise ZipPackagingError(f"危険なZIP member名です: {member_name}")
        path = PurePosixPath(member_name)
        parts = path.parts
        if path.is_absolute() or not parts:
            raise ZipPackagingError(f"危険なZIP member名です: {member_name}")
        if any(part in {"", ".", ".."} for part in parts):
            raise ZipPackagingError(f"危険なZIP member名です: {member_name}")
        if expected_project_name is not None and parts[0] != expected_project_name:
            raise ZipPackagingError(
                f"ZIP memberがproject root外です: {member_name}"
            )

    # ------------------------------------------------------------------
    # Generic helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _positive_int(value: int, name: str) -> int:
        parsed = int(value)
        if parsed <= 0:
            raise ValueError(f"{name}は1以上である必要があります。")
        return parsed

    @staticmethod
    def _relative_posix(path: Path, root: Path) -> str:
        try:
            return path.relative_to(root).as_posix()
        except ValueError as exc:
            raise ZipPackagingError(
                f"Project folder外のファイルです: {path}"
            ) from exc

    @staticmethod
    def _require_inside(path: Path, root: Path) -> None:
        try:
            path.relative_to(root)
        except ValueError as exc:
            raise ZipPackagingError(
                f"Project folder外のファイル参照です: {path}"
            ) from exc

    @staticmethod
    def _path_is_inside(path: Path, possible_parent: Path) -> bool:
        try:
            path.relative_to(possible_parent)
            return True
        except ValueError:
            return False

    def _safe_unlink_temporary(self, path: Path) -> None:
        try:
            resolved = path.resolve()
            if resolved.parent == self.output_root and resolved.name.endswith(".zip.tmp"):
                resolved.unlink(missing_ok=True)
        except OSError as exc:
            self._debug(f"Temporary ZIP cleanup failed: {exc}")

    def _debug(self, message: str) -> None:
        text = str(message or "").strip()
        if not text:
            return
        self.last_diagnostics.append(text)
        if self.enable_debug:
            print(f"[ZipPackager] {text}", flush=True)


__all__ = ["ZipPackager", "ZipPackageResult", "ZipPackagingError"]
