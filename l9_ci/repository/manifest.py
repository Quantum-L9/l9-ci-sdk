"""Deterministic repository manifest generation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Iterable

from .enumerator import enumerate_repository_files
from .git import inspect_git_repository, is_git_repository

DEFAULT_MANIFEST_PATH = Path("MANIFEST.md")
_DEFAULT_EXCLUDED_PATHS = {
    DEFAULT_MANIFEST_PATH.as_posix(),
}


_EXCLUDED_DIRECTORIES = "Excluded directories: "
_EXCLUDED_PATHS = "Excluded paths: "
_CONTENTS = "## Contents"


@dataclass(frozen=True, slots=True)
class RepositoryManifest:
    """Canonical repository file inventory.

    ``excluded_paths`` and ``excluded_directories`` are the caller's explicit
    exclusions (never the manifest's own path). When present they are rendered
    into the header, so the committed manifest declares the scope it was built
    with and a reader can reproduce it. A manifest built without exclusions
    renders exactly as it always has.
    """

    files: tuple[str, ...]
    excluded_paths: tuple[str, ...] = ()
    excluded_directories: tuple[str, ...] = ()

    @property
    def file_count(self) -> int:
        return len(self.files)

    def render_markdown(self) -> str:
        lines = [
            "# Consolidated Manifest",
            "",
            f"Files: {self.file_count}",
        ]
        if self.excluded_directories:
            lines.append(_EXCLUDED_DIRECTORIES + _quoted(self.excluded_directories))
        if self.excluded_paths:
            lines.append(_EXCLUDED_PATHS + _quoted(self.excluded_paths))
        lines += ["", _CONTENTS, ""]
        lines.extend(f"- `{path}`" for path in self.files)
        return "\n".join(lines) + "\n"


def _quoted(items: tuple[str, ...]) -> str:
    return ", ".join(f"`{item}`" for item in items)


def _parse_quoted(value: str) -> tuple[str, ...]:
    items = tuple(part[1:-1] for part in value.split(", "))
    if (
        not value
        or _quoted(items) != value
        or any(not item or "`" in item for item in items)
    ):
        raise ValueError(f"malformed manifest exclusion declaration: {value!r}")
    return items


def _valid_directory(name: str) -> str:
    if "/" in name or "\\" in name or name in (".", ".."):
        raise ValueError(f"excluded directory must be a single name: {name!r}")
    return name


def _valid_path(path: str) -> str:
    parts = PurePosixPath(path).parts
    if path.startswith("/") or "\\" in path or ".." in parts or "." in parts:
        raise ValueError(f"excluded path must be repository-relative: {path!r}")
    return path


def _declared_exclusions(text: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """``(paths, directories)`` a committed manifest declares in its header.

    Only the header (before ``## Contents``) is read. A manifest with no
    declaration yields ``((), ())`` and is judged exactly as before; a
    declaration that is not in the rendered form raises ``ValueError``.
    """
    paths: tuple[str, ...] = ()
    directories: tuple[str, ...] = ()
    for line in text.splitlines():
        if line == _CONTENTS:
            break
        if line.startswith(_EXCLUDED_DIRECTORIES):
            value = line[len(_EXCLUDED_DIRECTORIES) :]
            directories = tuple(_valid_directory(i) for i in _parse_quoted(value))
        elif line.startswith(_EXCLUDED_PATHS):
            value = line[len(_EXCLUDED_PATHS) :]
            paths = tuple(_valid_path(i) for i in _parse_quoted(value))
    return paths, directories


def build_repository_manifest(
    root: Path,
    *,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    include_untracked: bool = True,
    excluded_paths: Iterable[str] = (),
    excluded_directories: Iterable[str] = (),
) -> RepositoryManifest:
    """Build a deterministic inventory from repository truth.

    The generated manifest excludes itself so generation is idempotent and does
    not create a self-referential digest problem.
    """

    root = root.resolve()
    if not root.is_dir():
        raise ValueError(f"repository root is not a directory: {root}")

    if manifest_path.is_absolute():
        try:
            relative_manifest = manifest_path.resolve().relative_to(root).as_posix()
        except ValueError as exc:
            raise ValueError("manifest path must be inside repository root") from exc
    else:
        relative_manifest = manifest_path.as_posix()

    excluded = _DEFAULT_EXCLUDED_PATHS | {relative_manifest} | set(excluded_paths)

    if is_git_repository(root):
        state = inspect_git_repository(root, include_untracked=include_untracked)
        candidates = state.all_files
    else:
        candidates = enumerate_repository_files(
            root,
            include_untracked=include_untracked,
            excluded_directories=excluded_directories,
        )

    excluded_directory_names = set(excluded_directories)
    files = tuple(
        sorted(
            path
            for path in candidates
            if path not in excluded
            and not any(part in excluded_directory_names for part in Path(path).parts)
        )
    )
    return RepositoryManifest(
        files=files,
        excluded_paths=tuple(sorted(set(excluded_paths))),
        excluded_directories=tuple(sorted(excluded_directory_names)),
    )


def write_repository_manifest(
    root: Path,
    *,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    include_untracked: bool = True,
    excluded_paths: Iterable[str] = (),
    excluded_directories: Iterable[str] = (),
) -> tuple[RepositoryManifest, bool]:
    """Atomically write the canonical manifest and report whether it changed."""

    root = root.resolve()
    output = manifest_path if manifest_path.is_absolute() else root / manifest_path
    manifest = build_repository_manifest(
        root,
        manifest_path=output,
        include_untracked=include_untracked,
        excluded_paths=excluded_paths,
        excluded_directories=excluded_directories,
    )
    rendered = manifest.render_markdown()
    previous = output.read_text(encoding="utf-8") if output.exists() else None
    changed = previous != rendered
    if changed:
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_name(f".{output.name}.tmp")
        temporary.write_text(rendered, encoding="utf-8", newline="\n")
        temporary.replace(output)
    return manifest, changed
