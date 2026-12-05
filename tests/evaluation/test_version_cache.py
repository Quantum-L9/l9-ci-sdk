"""Witnesses for the process-local Semgrep version cache (SDK-VERSION-CACHE).

The detected version is reused only while the resolved executable keeps the
same real path and file identity (st_dev, st_ino, size, mtime_ns). A replaced
or changed binary is probed again, and an undetectable version is never kept,
so it still fails closed.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

import l9_ci.evaluation.source as source
from l9_ci.contracts import ProviderFailureType
from l9_ci.evaluation import evaluate_source
from l9_ci.identity import RuleIdentityMap
from l9_ci.rulesets.semgrep import default_identity_map_path
from tests.semgrep_requirement import requires_semgrep

KNOWN_BAD = "import os\n\n\ndef load() -> None:\n    try:\n        os.remove('x')\n    except Exception:\n        pass\n"


@pytest.fixture(autouse=True)
def empty_cache() -> None:
    with source._version_cache_lock:
        source._version_cache.clear()


class ProbeCounter:
    """Counts the `semgrep --version` processes the evaluator really starts."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls = 0
        real = subprocess.run

        def counting(argv, *args, **kwargs):  # type: ignore[no-untyped-def]
            if list(argv)[-1:] == ["--version"]:
                self.calls += 1
            return real(argv, *args, **kwargs)

        monkeypatch.setattr(source.subprocess, "run", counting)


def _provider(tmp_path: Path) -> source._PrivateSemgrepProvider:
    return source._PrivateSemgrepProvider(
        identity_map=RuleIdentityMap.load(default_identity_map_path()),
        environment=source._private_environment(tmp_path / "private"),
    )


def _fake_semgrep(directory: Path, body: str) -> Path:
    """A stand-in `semgrep` for the version probe only, written as a new inode."""
    directory.mkdir(parents=True, exist_ok=True)
    staged = directory / ".semgrep.new"
    staged.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    staged.chmod(staged.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    target = directory / "semgrep"
    os.replace(staged, target)
    return target


@requires_semgrep
def test_the_version_is_probed_once_and_findings_are_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    counter = ProbeCounter(monkeypatch)

    first = evaluate_source("src/app.py", KNOWN_BAD, "l9-baseline")
    probes_after_first = counter.calls
    second = evaluate_source("src/app.py", KNOWN_BAD, "l9-baseline")

    # The first evaluation probes once (validate_configuration reuses it); the
    # second probes not at all.
    assert probes_after_first == 1
    assert counter.calls == 1
    assert first.provider_version == second.provider_version == "1.186.0"
    assert first.complete is second.complete is True
    assert [f.to_dict() for f in first.findings] == [
        f.to_dict() for f in second.findings
    ]


def test_a_replaced_binary_is_probed_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "bin"
    _fake_semgrep(bin_dir, 'echo "1.186.0"\n')
    monkeypatch.setenv("PATH", str(bin_dir))
    counter = ProbeCounter(monkeypatch)
    provider = _provider(tmp_path)

    assert provider.detect_version() == "1.186.0"
    assert provider.detect_version() == "1.186.0"
    assert counter.calls == 1

    # Swap the binary (a new inode at the same path): the cache must not answer.
    _fake_semgrep(bin_dir, 'echo "1.187.0"\n')
    assert provider.detect_version() == "1.187.0"
    assert counter.calls == 2
    assert provider.detect_version() == "1.187.0"
    assert counter.calls == 2


def test_a_binary_changed_in_place_is_probed_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = _fake_semgrep(tmp_path / "bin", 'echo "1.186.0"\n')
    monkeypatch.setenv("PATH", str(executable.parent))
    counter = ProbeCounter(monkeypatch)
    provider = _provider(tmp_path)

    assert provider.detect_version() == "1.186.0"
    inode = executable.stat().st_ino
    executable.write_text('#!/bin/sh\necho "1.186.1"\n', encoding="utf-8")
    assert executable.stat().st_ino == inode  # same file, new size and mtime

    assert provider.detect_version() == "1.186.1"
    assert counter.calls == 2


def test_an_undetectable_version_is_never_cached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    flag = tmp_path / "fail"
    flag.write_text("1", encoding="utf-8")
    _fake_semgrep(tmp_path / "bin", f'[ -f "{flag}" ] && exit 1\necho "1.186.0"\n')
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    counter = ProbeCounter(monkeypatch)
    provider = _provider(tmp_path)

    assert provider.detect_version() is None
    flag.unlink()  # the same executable now answers
    assert provider.detect_version() == "1.186.0"
    assert counter.calls == 2


def test_an_undetectable_version_still_fails_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fake_semgrep(tmp_path / "bin", "exit 1\n")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))

    result = evaluate_source("src/app.py", KNOWN_BAD, "l9-baseline")

    assert result.complete is False
    assert result.findings == ()
    assert [f.failure_type for f in result.failures] == [
        ProviderFailureType.CONFIGURATION_ERROR
    ]
    with source._version_cache_lock:
        assert source._version_cache == {}


def test_the_cache_is_bounded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    provider = _provider(tmp_path)
    for index in range(source._VERSION_CACHE_LIMIT + 3):
        bin_dir = tmp_path / f"bin{index}"
        _fake_semgrep(bin_dir, f'echo "1.{index}.0"\n')
        monkeypatch.setenv("PATH", str(bin_dir))
        assert provider.detect_version() == f"1.{index}.0"
    with source._version_cache_lock:
        assert len(source._version_cache) == source._VERSION_CACHE_LIMIT
