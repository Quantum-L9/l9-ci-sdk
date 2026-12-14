"""Deterministic repository manifest generation."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Iterable, Literal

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


# --- Declared-generator verification (ADR 0009 amendment, CICV WP4b) --------
#
# The repository-metadata check judges a repository by its OWN generator: the
# repository declares how its manifest is produced, the check runs exactly that
# generator and requires the result to reproduce the committed manifest byte for
# byte. No repository is converted to the SDK's format to pass. Anything short of
# a demonstrated match -- no declaration, a malformed one, a generator that fails,
# times out or writes nothing -- fails closed and never reads as a pass.

GENERATOR_DECLARATION_PATH = Path(".l9/repository-manifest.json")
GENERATOR_DECLARATION_SCHEMA = "l9.repository-manifest-generator/v1"
GENERATOR_KINDS = ("l9-ci-sdk", "command")
DEFAULT_GENERATOR_TIMEOUT_SECONDS = 300
MAX_GENERATOR_TIMEOUT_SECONDS = 900


class ManifestVerificationError(ValueError):
    """The manifest could not be verified: no evidence of a match exists."""


@dataclass(frozen=True, slots=True)
class GeneratorDeclaration:
    manifest: str
    kind: Literal["l9-ci-sdk", "command"]
    tracked_only: bool = True
    argv: tuple[str, ...] = ()
    timeout_seconds: int = DEFAULT_GENERATOR_TIMEOUT_SECONDS


@dataclass(frozen=True, slots=True)
class ManifestVerification:
    """Outcome of running the declared generator against the committed manifest."""

    manifest: str
    generator: str
    reproduced: bool
    generated_sha256: str
    committed_sha256: str | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "manifest": self.manifest,
            "generator": self.generator,
            "reproduced": self.reproduced,
            "generated_sha256": self.generated_sha256,
            "committed_sha256": self.committed_sha256,
        }


def _strict_keys(value: dict[str, Any], allowed: set[str], where: str) -> None:
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ManifestVerificationError(f"{where}: unknown field(s) {unknown}")


def load_generator_declaration(
    root: Path, declaration_path: Path = GENERATOR_DECLARATION_PATH
) -> GeneratorDeclaration:
    """Read and validate the repository's manifest-generator declaration."""
    path = (
        declaration_path if declaration_path.is_absolute() else root / declaration_path
    )
    if not path.is_file():
        raise ManifestVerificationError(
            f"no manifest generator declaration at {declaration_path.as_posix()}; "
            "the repository must declare how its manifest is generated"
        )
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ManifestVerificationError(
            f"manifest generator declaration is unreadable: {exc}"
        ) from exc
    if not isinstance(document, dict):
        raise ManifestVerificationError(
            "manifest generator declaration must be an object"
        )
    _strict_keys(document, {"schema", "manifest", "generator"}, "declaration")
    if document.get("schema") != GENERATOR_DECLARATION_SCHEMA:
        raise ManifestVerificationError(
            f"declaration schema must be {GENERATOR_DECLARATION_SCHEMA!r}"
        )
    manifest = document.get("manifest")
    if not isinstance(manifest, str) or not manifest:
        raise ManifestVerificationError("declaration 'manifest' must be a path")
    try:
        _valid_path(manifest)
    except ValueError as exc:
        raise ManifestVerificationError(f"declaration 'manifest': {exc}") from exc
    generator = document.get("generator")
    if not isinstance(generator, dict):
        raise ManifestVerificationError("declaration 'generator' must be an object")
    kind = generator.get("kind")
    if kind == "l9-ci-sdk":
        _strict_keys(generator, {"kind", "tracked_only"}, "generator")
        tracked_only = generator.get("tracked_only", True)
        if not isinstance(tracked_only, bool):
            raise ManifestVerificationError(
                "generator 'tracked_only' must be a boolean"
            )
        return GeneratorDeclaration(
            manifest=manifest, kind="l9-ci-sdk", tracked_only=tracked_only
        )
    if kind == "command":
        _strict_keys(generator, {"kind", "argv", "timeout_seconds"}, "generator")
        argv = generator.get("argv")
        if (
            not isinstance(argv, list)
            or not argv
            or not all(isinstance(item, str) and item for item in argv)
        ):
            raise ManifestVerificationError(
                "generator 'argv' must be a non-empty list of non-empty strings"
            )
        timeout = generator.get("timeout_seconds", DEFAULT_GENERATOR_TIMEOUT_SECONDS)
        if (
            not isinstance(timeout, int)
            or isinstance(timeout, bool)
            or not 1 <= timeout <= MAX_GENERATOR_TIMEOUT_SECONDS
        ):
            raise ManifestVerificationError(
                f"generator 'timeout_seconds' must be 1..{MAX_GENERATOR_TIMEOUT_SECONDS}"
            )
        return GeneratorDeclaration(
            manifest=manifest, kind="command", argv=tuple(argv), timeout_seconds=timeout
        )
    raise ManifestVerificationError(
        f"generator 'kind' must be one of {list(GENERATOR_KINDS)}, not {kind!r}"
    )


def _unlinked_path(base: Path, relative: str) -> Path:
    """``base / relative``, refusing a path that passes through a symlink.

    The manifest path is checked lexically when the declaration loads, but a
    symlinked component can still point outside ``base``: in the scratch copy
    (``copytree(..., symlinks=True)`` keeps links) it would point back into the
    original checkout, so removing or reading the copy's manifest would touch
    the tree under judgement. No component may be a symlink.
    """
    current = base
    for part in Path(relative).parts:
        current = current / part
        if current.is_symlink():
            raise ManifestVerificationError(
                f"manifest path {relative} passes through the symlink "
                f"{current.relative_to(base).as_posix()}; refusing to follow it"
            )
    return current


def _sdk_generated(
    root: Path, declaration: GeneratorDeclaration, committed: bytes | None
) -> bytes:
    # In memory and read-only, exactly as the SDK's own generator renders it,
    # honouring the exclusions the committed manifest declares in its header.
    text = committed.decode("utf-8") if committed is not None else ""
    declared_paths, declared_directories = _declared_exclusions(text)
    manifest = build_repository_manifest(
        root,
        manifest_path=root / declaration.manifest,
        include_untracked=not declaration.tracked_only,
        excluded_paths=declared_paths,
        excluded_directories=declared_directories,
    )
    return manifest.render_markdown().encode("utf-8")


def _command_generated(root: Path, declaration: GeneratorDeclaration) -> bytes:
    # The repository's own command runs in a scratch copy, so the check never
    # mutates the tree it is judging, and the copy's output is the evidence.
    with tempfile.TemporaryDirectory(prefix="l9-manifest-verify-") as scratch:
        copy = Path(scratch) / "repository"
        shutil.copytree(root, copy, symlinks=True)
        # Remove the committed manifest from the copy first: otherwise a
        # generator that writes nothing would leave the committed bytes in place
        # and "reproduce" them -- a pass with no evidence behind it.
        _unlinked_path(copy, declaration.manifest).unlink(missing_ok=True)
        try:
            completed = subprocess.run(
                list(declaration.argv),
                cwd=copy,
                capture_output=True,
                timeout=declaration.timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ManifestVerificationError(
                f"manifest generator timed out after {declaration.timeout_seconds}s"
            ) from exc
        except OSError as exc:
            raise ManifestVerificationError(
                f"manifest generator could not start: {exc}"
            ) from exc
        if completed.returncode != 0:
            raise ManifestVerificationError(
                f"manifest generator exited {completed.returncode}"
            )
        output = _unlinked_path(copy, declaration.manifest)
        if not output.is_file():
            raise ManifestVerificationError(
                f"manifest generator wrote no {declaration.manifest}"
            )
        return output.read_bytes()


def verify_repository_manifest(
    root: Path, *, declaration_path: Path = GENERATOR_DECLARATION_PATH
) -> ManifestVerification:
    """Run the repository's declared generator; require a byte-for-byte match.

    Returns ``reproduced=False`` for a stale or absent committed manifest.
    Raises ``ManifestVerificationError`` when there is no evidence either way
    -- no or an invalid declaration, or a generator that fails -- so a caller
    can never read a missing verification as a pass.
    """
    root = Path(root).resolve()
    if not root.is_dir():
        raise ManifestVerificationError(f"repository root is not a directory: {root}")
    declaration = load_generator_declaration(root, declaration_path)
    committed_path = _unlinked_path(root, declaration.manifest)
    committed = committed_path.read_bytes() if committed_path.is_file() else None
    try:
        if declaration.kind == "l9-ci-sdk":
            generated = _sdk_generated(root, declaration, committed)
        else:
            generated = _command_generated(root, declaration)
    except ManifestVerificationError:
        raise
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ManifestVerificationError(f"manifest generation failed: {exc}") from exc
    return ManifestVerification(
        manifest=declaration.manifest,
        generator=declaration.kind,
        reproduced=committed == generated,
        generated_sha256=hashlib.sha256(generated).hexdigest(),
        committed_sha256=(
            hashlib.sha256(committed).hexdigest() if committed is not None else None
        ),
    )
