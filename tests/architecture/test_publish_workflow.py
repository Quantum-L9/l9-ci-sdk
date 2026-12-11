"""Witnesses: publish.yml uploads the engine's verified Release assets, never a rebuild.

Core's release engine (``.l9/release.json``) creates ``vX.Y.Z``, the GitHub
Release and its assets: the wheel, the normalised sdist and ``SHA256SUMS``. A
rebuild cannot reproduce the engine's sdist, which is normalised after
``uv build``, so a workflow that rebuilt on the tag would put artifacts on PyPI
that differ from the Release (SDK-ENROLL, CTO decision R-55). These tests keep
the tag trigger and every build step out. They also execute the verification
step against real archives, positive and negative, so the SHA256SUMS check is
proved to fail closed.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import zipfile
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
PUBLISH = REPO_ROOT / ".github" / "workflows" / "publish.yml"

VERSION = "2.1.0"
WHEEL = f"l9_ci-{VERSION}-py3-none-any.whl"
SDIST = f"l9_ci-{VERSION}.tar.gz"
REPOSITORY = "Quantum-L9/l9-ci-sdk"

_BUILD_COMMAND = re.compile(
    r"(python3?\s+-m\s+build\b|\bpip\s+install\b[^\n]*\bbuild\b|\buv\s+build\b"
    r"|\bhatch\s+build\b|\bsetup\.py\b)"
)


def _workflow() -> dict[Any, Any]:
    loaded = yaml.safe_load(PUBLISH.read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def _triggers() -> dict[str, Any]:
    # PyYAML reads the bare key `on` as boolean True.
    workflow = _workflow()
    triggers = workflow.get("on", workflow.get(True))
    assert isinstance(triggers, dict)
    return triggers


def _jobs() -> dict[str, Any]:
    jobs = _workflow()["jobs"]
    assert isinstance(jobs, dict)
    return jobs


def _steps(job: str) -> list[dict[str, Any]]:
    steps = _jobs()[job]["steps"]
    assert isinstance(steps, list)
    return steps


def _step(job: str, name: str) -> dict[str, Any]:
    matches = [step for step in _steps(job) if step.get("name") == name]
    assert len(matches) == 1, f"expected exactly one step named {name!r} in {job}"
    return matches[0]


def _step_names(job: str) -> list[str]:
    return [str(step.get("name", step.get("uses", ""))) for step in _steps(job)]


# --- contract -----------------------------------------------------------------


def test_triggers_are_release_published_and_dispatch_with_a_tag() -> None:
    triggers = _triggers()
    assert set(triggers) == {"release", "workflow_dispatch"}
    assert triggers["release"] == {"types": ["published"]}
    tag = triggers["workflow_dispatch"]["inputs"]["tag"]
    assert tag["required"] is True
    assert tag["type"] == "string"


def test_no_tag_push_trigger() -> None:
    assert "push" not in _triggers()
    # Uncommented YAML only: the L9_META header carries a `# tags:` comment.
    assert not re.search(r"(?m)^[^#\n]*\btags:", PUBLISH.read_text(encoding="utf-8"))


def test_no_job_builds_a_distribution() -> None:
    for job in _jobs():
        for step in _steps(job):
            script = str(step.get("run", ""))
            assert not _BUILD_COMMAND.search(script), (
                f"{job}/{step.get('name')} builds a distribution; publish.yml "
                "must upload the engine's Release assets, never a rebuild"
            )


def test_the_build_job_verifies_before_it_hands_files_to_publish() -> None:
    names = _step_names("build")
    assert names == [
        "Resolve release tag",
        "Download Release assets",
        "Verify Release assets against SHA256SUMS",
        "Upload distribution artifact",
    ]
    assert "gh release download" in _step("build", "Download Release assets")["run"]
    verify = _step("build", "Verify Release assets against SHA256SUMS")["run"]
    assert "sha256sum --check --strict SHA256SUMS" in verify
    upload = _step("build", "Upload distribution artifact")
    assert upload["with"]["path"] == "dist/*"
    assert upload["with"]["if-no-files-found"] == "error"


def test_publish_job_uploads_exactly_the_verified_artifact() -> None:
    publish = _jobs()["publish"]
    assert publish["needs"] == "build"
    assert publish["environment"]["name"] == "pypi"
    names = _step_names("publish")
    assert names == [
        "Download distribution artifact",
        "Require PyPI API token",
        "Publish to PyPI (API token)",
    ]
    download = _step("publish", "Download distribution artifact")
    assert download["with"] == {"name": "l9-ci-dist", "path": "dist"}
    upload = _step("publish", "Publish to PyPI (API token)")
    assert upload["uses"].startswith("pypa/gh-action-pypi-publish@")
    assert upload["with"]["packages-dir"] == "dist/"


def test_permissions_stay_read_only_apart_from_artifact_download() -> None:
    assert _workflow()["permissions"] == {"contents": "read"}
    assert _jobs()["build"]["permissions"] == {"contents": "read"}
    assert _jobs()["publish"]["permissions"] == {"actions": "read", "contents": "read"}


# --- execution: the tag gate ----------------------------------------------------


def _run(
    script: str, cwd: Path, env: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", "-eo", "pipefail", "-c", script],
        cwd=cwd,
        env={**os.environ, **env},
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("tag", ["v2.1.0", "v0.1.0", "v10.20.30"])
def test_exact_tags_resolve(tag: str, tmp_path: Path) -> None:
    output = tmp_path / "out"
    result = _run(
        _step("build", "Resolve release tag")["run"],
        tmp_path,
        {"EVENT_TAG": "", "INPUT_TAG": tag, "GITHUB_OUTPUT": str(output)},
    )
    assert result.returncode == 0, result.stderr
    assert output.read_text(encoding="utf-8").splitlines() == [
        f"tag={tag}",
        f"version={tag[1:]}",
    ]


@pytest.mark.parametrize("tag", ["", "v2", "2.1.0", "v2.1.0-rc1", "v02.1.0", "v2.1"])
def test_inexact_tags_are_refused(tag: str, tmp_path: Path) -> None:
    result = _run(
        _step("build", "Resolve release tag")["run"],
        tmp_path,
        {"EVENT_TAG": tag, "INPUT_TAG": "", "GITHUB_OUTPUT": str(tmp_path / "out")},
    )
    assert result.returncode != 0


# --- execution: the SHA256SUMS gate ----------------------------------------------


def _metadata(version: str) -> bytes:
    return f"Metadata-Version: 2.4\nName: l9-ci\nVersion: {version}\n".encode()


def _write_wheel(path: Path, version: str) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("l9_ci/__init__.py", "")
        archive.writestr(f"l9_ci-{VERSION}.dist-info/METADATA", _metadata(version))


def _write_sdist(path: Path, version: str) -> None:
    with tarfile.open(path, "w:gz") as archive:
        data = _metadata(version)
        info = tarfile.TarInfo(f"l9_ci-{VERSION}/PKG-INFO")
        info.size = len(data)
        archive.addfile(info, io.BytesIO(data))


def _sums(release: Path, names: list[str]) -> None:
    lines = [
        f"{hashlib.sha256((release / name).read_bytes()).hexdigest()}  {name}\n"
        for name in names
    ]
    (release / "SHA256SUMS").write_text("".join(lines), encoding="utf-8")


@pytest.fixture
def release(tmp_path: Path) -> Path:
    directory = tmp_path / "release"
    directory.mkdir()
    _write_wheel(directory / WHEEL, VERSION)
    _write_sdist(directory / SDIST, VERSION)
    _sums(directory, [WHEEL, SDIST])
    return directory


def _verify(release: Path) -> subprocess.CompletedProcess[str]:
    return _run(
        _step("build", "Verify Release assets against SHA256SUMS")["run"],
        release.parent,
        {"VERSION": VERSION, "REPOSITORY": REPOSITORY},
    )


def _write_identity(release: Path, **overrides: object) -> None:
    # The engine's l9.release-identity/v1 document (Core
    # tools/l9_release/identity_document.py): not listed in SHA256SUMS.
    files = {
        name: hashlib.sha256((release / name).read_bytes()).hexdigest()
        for name in (WHEEL, SDIST)
    }
    document: dict[str, object] = {
        "schema": "l9.release-identity/v1",
        "repository": REPOSITORY,
        "version": VERSION,
        "tag": f"v{VERSION}",
        "channel": "v2",
        "commit": "2b5e8bd81ca849080450f207ce465b5f2cfb3e7b",
        "adapter": "python-uv",
        "source_date_epoch": 1796979332,
        "published_at": "2026-12-11T08:55:32Z",
        "files": files,
        **overrides,
    }
    (release / "l9-release.json").write_text(json.dumps(document), encoding="utf-8")


def test_the_engine_identity_document_is_accepted(release: Path) -> None:
    _write_identity(release)
    result = _verify(release)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "l9-release.json agrees with SHA256SUMS" in result.stdout
    # It is validated, never published to PyPI.
    dist = release.parent / "dist"
    assert sorted(path.name for path in dist.iterdir()) == sorted([SDIST, WHEEL])


@pytest.mark.parametrize(
    "overrides",
    [
        {"schema": "l9.release-identity/v0"},
        {"repository": "Quantum-L9/other"},
        {"version": "2.0.0"},
        {"tag": "v2.0.0"},
        {"files": {WHEEL: "0" * 64, SDIST: "0" * 64}},
        {"files": {}},
    ],
    ids=["schema", "repository", "version", "tag", "digests", "no-files"],
)
def test_an_identity_document_that_disagrees_fails_closed(
    release: Path, overrides: dict[str, object]
) -> None:
    _write_identity(release, **overrides)
    result = _verify(release)
    assert result.returncode != 0
    assert "l9-release.json" in result.stdout + result.stderr
    assert not (release.parent / "dist").exists()


def test_verified_assets_are_handed_over_byte_identical(release: Path) -> None:
    result = _verify(release)
    assert result.returncode == 0, result.stdout + result.stderr
    dist = release.parent / "dist"
    assert sorted(path.name for path in dist.iterdir()) == sorted([SDIST, WHEEL])
    for name in (WHEEL, SDIST):
        assert (dist / name).read_bytes() == (release / name).read_bytes()


def test_a_tampered_asset_fails_closed(release: Path) -> None:
    with (release / WHEEL).open("ab") as stream:
        stream.write(b"\0")
    assert _verify(release).returncode != 0
    assert not (release.parent / "dist").exists()


def test_missing_sha256sums_fails_closed(release: Path) -> None:
    (release / "SHA256SUMS").unlink()
    assert _verify(release).returncode != 0


def test_a_listed_asset_that_is_missing_fails_closed(release: Path) -> None:
    (release / SDIST).unlink()
    assert _verify(release).returncode != 0


def test_an_unlisted_asset_fails_closed(release: Path) -> None:
    (release / "extra.whl").write_bytes(b"x")
    assert _verify(release).returncode != 0


def test_an_unlisted_asset_fails_closed_beside_the_identity_document(
    release: Path,
) -> None:
    # The identity document is the one known extra; it opens no door for others.
    _write_identity(release)
    (release / "extra.json").write_text("{}", encoding="utf-8")
    assert _verify(release).returncode != 0


def test_sums_without_the_sdist_fail_closed(release: Path) -> None:
    (release / SDIST).unlink()
    _sums(release, [WHEEL])
    assert _verify(release).returncode != 0


@pytest.mark.parametrize("artifact", [WHEEL, SDIST])
def test_a_version_that_differs_from_the_tag_fails_closed(
    release: Path, artifact: str
) -> None:
    writer = _write_wheel if artifact == WHEEL else _write_sdist
    writer(release / artifact, "2.0.0")
    _sums(release, [WHEEL, SDIST])
    result = _verify(release)
    assert result.returncode != 0
    assert "declares version '2.0.0'" in result.stdout + result.stderr
