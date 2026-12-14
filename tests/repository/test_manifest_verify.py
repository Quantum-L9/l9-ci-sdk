"""`verify_repository_manifest`: the repository's own generator decides.

CICV WP4b (operator ruling REPO, ADR 0009 amendment): the repository-metadata
check runs the generator the repository declares and requires it to reproduce
the committed manifest byte for byte. A repository with its own manifest format
is never converted to the SDK's. Everything short of a demonstrated match fails
closed: a stale manifest fails, and a missing declaration or a broken generator
raises -- it is never a pass.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from l9_ci.commands.manifest import _handle_verify
from l9_ci.repository.manifest import (
    DEFAULT_GENERATOR_TIMEOUT_SECONDS,
    GENERATOR_DECLARATION_PATH,
    GENERATOR_DECLARATION_SCHEMA,
    GENERATOR_KINDS,
    MAX_GENERATOR_TIMEOUT_SECONDS,
    ManifestVerificationError,
    build_repository_manifest,
    load_generator_declaration,
    verify_repository_manifest,
)

# A repository-owned generator with its own (non-SDK) format: a YAML-ish list.
_OWN_GENERATOR = """\
import pathlib
files = sorted(
    p.as_posix() for p in pathlib.Path(".").rglob("*")
    if p.is_file() and p.parts[0] not in {".l9", "tools"} and p.name != "MANIFEST.md"
)
pathlib.Path("MANIFEST.md").write_text(
    "# Manifest\\n\\nfiles:\\n" + "".join(f"  - {f}\\n" for f in files),
    encoding="utf-8",
)
"""


def _declare(
    root: Path, generator: dict[str, object], manifest: str = "MANIFEST.md"
) -> None:
    path = root / GENERATOR_DECLARATION_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "schema": "l9.repository-manifest-generator/v1",
                "manifest": manifest,
                "generator": generator,
            }
        ),
        encoding="utf-8",
    )


def _own_repo(tmp_path: Path) -> Path:
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "b.py").write_text("", encoding="utf-8")
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "gen.py").write_text(_OWN_GENERATOR, encoding="utf-8")
    _declare(tmp_path, {"kind": "command", "argv": [sys.executable, "tools/gen.py"]})
    return tmp_path


def _commit_own_manifest(root: Path) -> None:
    (root / "MANIFEST.md").write_text(
        "# Manifest\n\nfiles:\n  - a.txt\n  - src/b.py\n", encoding="utf-8"
    )


def test_repository_owned_generator_matching_manifest_passes(tmp_path: Path) -> None:
    root = _own_repo(tmp_path)
    _commit_own_manifest(root)

    result = verify_repository_manifest(root)

    assert result.reproduced is True
    assert result.generator == "command"
    assert result.generated_sha256 == result.committed_sha256


def test_repository_owned_generator_stale_manifest_fails(tmp_path: Path) -> None:
    root = _own_repo(tmp_path)
    _commit_own_manifest(root)
    (root / "src" / "c.py").write_text("", encoding="utf-8")  # not in the manifest

    result = verify_repository_manifest(root)

    assert result.reproduced is False
    assert result.generated_sha256 != result.committed_sha256


def test_the_check_never_converts_or_mutates_the_repository(tmp_path: Path) -> None:
    root = _own_repo(tmp_path)
    (root / "src" / "c.py").write_text("", encoding="utf-8")
    _commit_own_manifest(root)
    before = (root / "MANIFEST.md").read_bytes()

    verify_repository_manifest(root)

    # The repository's own format stays; the generator ran in a scratch copy.
    assert (root / "MANIFEST.md").read_bytes() == before


def test_absent_committed_manifest_fails_not_passes(tmp_path: Path) -> None:
    root = _own_repo(tmp_path)

    result = verify_repository_manifest(root)

    assert result.reproduced is False
    assert result.committed_sha256 is None


def test_sdk_generator_declaration_matching_and_stale(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")
    _declare(tmp_path, {"kind": "l9-ci-sdk", "tracked_only": False})
    rendered = build_repository_manifest(tmp_path).render_markdown()
    (tmp_path / "MANIFEST.md").write_text(rendered, encoding="utf-8")

    assert verify_repository_manifest(tmp_path).reproduced is True

    (tmp_path / "b.txt").write_text("b", encoding="utf-8")
    assert verify_repository_manifest(tmp_path).reproduced is False


def test_missing_generator_declaration_fails_closed(tmp_path: Path) -> None:
    (tmp_path / "MANIFEST.md").write_text("anything", encoding="utf-8")

    with pytest.raises(
        ManifestVerificationError, match="no manifest generator declaration"
    ):
        verify_repository_manifest(tmp_path)


@pytest.mark.parametrize(
    "generator",
    [
        {"kind": "command", "argv": [sys.executable, "-c", "raise SystemExit(3)"]},
        {"kind": "command", "argv": [sys.executable, "-c", "pass"]},  # writes nothing
        {"kind": "command", "argv": ["/nonexistent/generator"]},
        {
            "kind": "command",
            "argv": [sys.executable, "-c", "import time; time.sleep(5)"],
            "timeout_seconds": 1,
        },
    ],
    ids=["nonzero-exit", "no-output", "cannot-start", "timeout"],
)
def test_generator_error_fails_closed(
    tmp_path: Path, generator: dict[str, object]
) -> None:
    root = _own_repo(tmp_path)
    _commit_own_manifest(root)
    _declare(root, generator)

    with pytest.raises(ManifestVerificationError):
        verify_repository_manifest(root)


@pytest.mark.parametrize(
    "document",
    [
        {
            "schema": "wrong",
            "manifest": "MANIFEST.md",
            "generator": {"kind": "l9-ci-sdk"},
        },
        {
            "schema": "l9.repository-manifest-generator/v1",
            "manifest": "../x.md",
            "generator": {"kind": "l9-ci-sdk"},
        },
        {
            "schema": "l9.repository-manifest-generator/v1",
            "manifest": "MANIFEST.md",
            "generator": {"kind": "shell", "script": "make manifest"},
        },
        {
            "schema": "l9.repository-manifest-generator/v1",
            "manifest": "MANIFEST.md",
            "generator": {"kind": "command", "argv": "make manifest"},
        },
        {
            "schema": "l9.repository-manifest-generator/v1",
            "manifest": "MANIFEST.md",
            "generator": {"kind": "l9-ci-sdk"},
            "extra": True,
        },
    ],
    ids=["schema", "escaping-path", "unknown-kind", "argv-string", "unknown-field"],
)
def test_invalid_declaration_fails_closed(
    tmp_path: Path, document: dict[str, object]
) -> None:
    path = tmp_path / GENERATOR_DECLARATION_PATH
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(document), encoding="utf-8")

    with pytest.raises(ManifestVerificationError):
        verify_repository_manifest(tmp_path)


# --- The published declaration schema agrees with the loader (#197, CICV-M49) --

_SCHEMA_ID = "l9.repository-manifest-generator/v1"
_VALID_DECLARATIONS = [
    {
        "schema": _SCHEMA_ID,
        "manifest": "MANIFEST.md",
        "generator": {"kind": "l9-ci-sdk"},
    },
    {
        "schema": _SCHEMA_ID,
        "manifest": "docs/MANIFEST.md",
        "generator": {"kind": "l9-ci-sdk", "tracked_only": False},
    },
    {
        "schema": _SCHEMA_ID,
        "manifest": "MANIFEST.md",
        "generator": {"kind": "command", "argv": ["make", "manifest"]},
    },
    {
        "schema": _SCHEMA_ID,
        "manifest": "MANIFEST.md",
        "generator": {
            "kind": "command",
            "argv": [".venv/bin/l9-ci", "manifest"],
            "timeout_seconds": 900,
        },
    },
]


def _command(**generator: object) -> dict[str, object]:
    return {
        "schema": _SCHEMA_ID,
        "manifest": "MANIFEST.md",
        "generator": {"kind": "command", "argv": ["make", "manifest"], **generator},
    }


def _at(manifest: str) -> dict[str, object]:
    return {
        "schema": _SCHEMA_ID,
        "manifest": manifest,
        "generator": {"kind": "l9-ci-sdk"},
    }


_INVALID_DECLARATIONS = {
    "no-schema": {"manifest": "MANIFEST.md", "generator": {"kind": "l9-ci-sdk"}},
    "wrong-schema": {**_at("MANIFEST.md"), "schema": "wrong"},
    "no-generator": {"schema": _SCHEMA_ID, "manifest": "MANIFEST.md"},
    "absolute-path": _at("/MANIFEST.md"),
    "parent-segment": _at("../MANIFEST.md"),
    "inner-parent-segment": _at("docs/../MANIFEST.md"),
    "backslash": _at("docs\\MANIFEST.md"),
    "empty-path": _at(""),
    "unknown-kind": {**_at("MANIFEST.md"), "generator": {"kind": "shell"}},
    "sdk-extra-field": {
        **_at("MANIFEST.md"),
        "generator": {"kind": "l9-ci-sdk", "argv": ["x"]},
    },
    "tracked-only-string": {
        **_at("MANIFEST.md"),
        "generator": {"kind": "l9-ci-sdk", "tracked_only": "yes"},
    },
    "argv-string": _command(argv="make manifest"),
    "argv-empty": _command(argv=[]),
    "argv-empty-item": _command(argv=["make", ""]),
    "timeout-zero": _command(timeout_seconds=0),
    "timeout-too-long": _command(timeout_seconds=901),
    "timeout-bool": _command(timeout_seconds=True),
    "extra-top-level": {**_at("MANIFEST.md"), "extra": True},
}


def _schema_validator():  # type: ignore[no-untyped-def]
    from importlib.resources import files

    from jsonschema import Draft202012Validator

    schema = files("l9_ci").joinpath(
        "schemas", "v1", "repository-manifest-generator.schema.json"
    )
    document = json.loads(schema.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(document)
    return Draft202012Validator(document)


@pytest.mark.parametrize("document", _VALID_DECLARATIONS)
def test_valid_declarations_pass_schema_and_loader(
    tmp_path: Path, document: dict[str, object]
) -> None:
    assert list(_schema_validator().iter_errors(document)) == []
    path = tmp_path / GENERATOR_DECLARATION_PATH
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(document), encoding="utf-8")
    assert load_generator_declaration(tmp_path).manifest == document["manifest"]


@pytest.mark.parametrize(
    "document", list(_INVALID_DECLARATIONS.values()), ids=list(_INVALID_DECLARATIONS)
)
def test_the_schema_refuses_what_the_loader_refuses(
    tmp_path: Path, document: dict[str, object]
) -> None:
    assert list(_schema_validator().iter_errors(document)) != []
    path = tmp_path / GENERATOR_DECLARATION_PATH
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ManifestVerificationError):
        load_generator_declaration(tmp_path)


def test_the_schema_names_the_loader_constants() -> None:
    schema = _schema_validator().schema
    assert schema["properties"]["schema"]["const"] == GENERATOR_DECLARATION_SCHEMA
    command = schema["$defs"]["commandGenerator"]["properties"]["timeout_seconds"]
    assert command["maximum"] == MAX_GENERATOR_TIMEOUT_SECONDS
    assert command["default"] == DEFAULT_GENERATOR_TIMEOUT_SECONDS
    kinds = {
        schema["$defs"][name]["properties"]["kind"]["const"]
        for name in ("sdkGenerator", "commandGenerator")
    }
    assert kinds == set(GENERATOR_KINDS)


@pytest.mark.parametrize("absolute", [True, False])
def test_a_symlinked_manifest_path_is_refused_and_never_touched(
    tmp_path: Path, absolute: bool
) -> None:
    """Codex P1 on #197: a symlinked parent must not lead the scratch copy back.

    With ``linked`` pointing at the checkout's ``real`` directory, removing the
    copy's manifest would delete the original. The path is refused before the
    generator runs and the committed manifest is left exactly as it was.
    """
    root = tmp_path / "repo"
    (root / "real").mkdir(parents=True)
    original = root / "real" / "MANIFEST.md"
    original.write_bytes(b"# committed\n")
    (root / "linked").symlink_to(root / "real" if absolute else Path("real"))
    _declare(
        root,
        {"kind": "command", "argv": [sys.executable, "-c", "pass"]},
        manifest="linked/MANIFEST.md",
    )

    with pytest.raises(ManifestVerificationError, match="symlink"):
        verify_repository_manifest(root)

    assert original.read_bytes() == b"# committed\n"


def test_a_symlinked_manifest_path_is_refused_for_the_sdk_generator(
    tmp_path: Path,
) -> None:
    root = tmp_path / "repo"
    (root / "real").mkdir(parents=True)
    (root / "real" / "MANIFEST.md").write_bytes(b"# committed\n")
    (root / "linked").symlink_to(root / "real")
    _declare(root, {"kind": "l9-ci-sdk"}, manifest="linked/MANIFEST.md")

    with pytest.raises(ManifestVerificationError, match="symlink"):
        verify_repository_manifest(root)


def _cli(
    root: Path, capsys: pytest.CaptureFixture[str]
) -> tuple[int, dict[str, object]]:
    import argparse

    code = _handle_verify(
        argparse.Namespace(
            repository_root=str(root), declaration=GENERATOR_DECLARATION_PATH.as_posix()
        )
    )
    return code, json.loads(capsys.readouterr().out)


def test_cli_exit_codes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _own_repo(tmp_path)
    _commit_own_manifest(root)
    assert _cli(root, capsys) == (0, {**_cli_payload(root), "verified": True})

    (root / "src" / "c.py").write_text("", encoding="utf-8")
    code, payload = _cli(root, capsys)
    assert (code, payload["verified"]) == (1, False)

    (root / GENERATOR_DECLARATION_PATH).unlink()
    code, payload = _cli(root, capsys)
    assert (code, payload["verified"]) == (2, False)
    assert "no manifest generator declaration" in str(payload["error"])


def _cli_payload(root: Path) -> dict[str, object]:
    return verify_repository_manifest(root).to_dict()
