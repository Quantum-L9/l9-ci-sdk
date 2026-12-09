"""Core's gitleaks preset still catches a secret added to the Semgrep fixture.

l9-ci-core#427 part 2 (CI-FR01 CI-M3B): two synthetic values in
``tests/fixtures/semgrep/rules/python/l9-baseline-security.py`` matched Core's
``l9-api-key-assignment`` rule. HEAD now carries ``+``-separated placeholders
that rule does not match, and the two historical findings in commit
``ff032059`` are recorded in ``.gitleaksignore`` by exact, commit-scoped
fingerprint (auditor verdict: l9-ci-core#427 comment 7539510570). Operator
decision CI1 keeps gitleaks allowlist-free.

These tests prove the exemption is exactly that narrow:

* ``.gitleaksignore`` holds the two reviewed fingerprints and nothing else;
* the fixture as it stands scans clean under Core's preset;
* a real-shaped secret newly committed to the fixture fails the scan, on a new
  line and on line 93 itself (same path, rule and line as a reviewed
  fingerprint, different commit), with the repository's ``.gitleaksignore``
  in force.

``.l9/core-gitleaks.toml`` is a verbatim, non-authoritative mirror of Core's
``presets/security/.gitleaks.toml``; ``MIRROR_SOURCE`` records the Core
revision and SHA-256 it was copied from, and editing the mirror without
updating both fails here. To move it, copy Core's file over the mirror and
update ``MIRROR_SOURCE``.

The scans run in a temporary git repository. The secret is assembled at run
time, so no live-looking literal is committed to this repository.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

import pytest
import yaml

from tests.gitleaks_requirement import GITLEAKS, requires_gitleaks

ROOT = Path(__file__).resolve().parents[2]
MIRROR = ROOT / ".l9" / "core-gitleaks.toml"
IGNORE = ROOT / ".gitleaksignore"
FIXTURE_REL = "tests/fixtures/semgrep/rules/python/l9-baseline-security.py"
FIXTURE = ROOT / FIXTURE_REL
RULE = "l9-api-key-assignment"

MIRROR_SOURCE = {
    "repository": "Quantum-L9/l9-ci-core",
    "path": "presets/security/.gitleaks.toml",
    "revision": "003b9c13e94810101f8279967ac6285538b75021",
    "sha256": "34b839c639937b5ac2ccb38470eebbc806745e20db05d2d0eefcf498d4098f14",
}

CI_WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
CI_STEP_ID = "gitleaks_fixture_tests"
# Core's binary lock for the linux x64 archive (l9-ci-core
# .github/actions/install-consumer-ci/locks/gitleaks-8.24.3.json).
CORE_GITLEAKS_LINUX_X64_SHA256 = (
    "9991e0b2903da4c8f6122b5c3186448b927a5da4deef1fe45271c3793f4ee29c"
)

REVIEWED_COMMIT = "ff0320592c804dcf3bcc714ab50be1e45542cae7"
REVIEWED_FINGERPRINTS = frozenset(
    f"{REVIEWED_COMMIT}:{FIXTURE_REL}:{RULE}:{line}" for line in (93, 99)
)


def _real_shaped_secret() -> str:
    """A 32-character mixed-case alphanumeric value, built at run time."""
    alphabet = "AbCdEfGhJkMnPqRsTuVwXyZ23456789"
    return "".join(alphabet[(7 * i + 3) % len(alphabet)] for i in range(32))


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=gitleaks-test",
            "-c",
            "user.email=gitleaks-test@example.invalid",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def _repo_with_fixture(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    target = repo / FIXTURE_REL
    target.parent.mkdir(parents=True)
    target.write_bytes(FIXTURE.read_bytes())
    _git(repo, "init", "-q")
    _git(repo, "add", "--", FIXTURE_REL)
    _git(repo, "commit", "-q", "-m", "fixture as on this branch")
    return repo


def _commit_fixture_lines(repo: Path, lines: list[str]) -> str:
    (repo / FIXTURE_REL).write_text("\n".join(lines) + "\n", encoding="utf-8")
    _git(repo, "add", "--", FIXTURE_REL)
    _git(repo, "commit", "-q", "-m", "add a secret")
    return subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _scan(repo: Path, tmp_path: Path) -> list[dict[str, object]]:
    assert GITLEAKS is not None, "gitleaks executable not available on PATH"
    report = tmp_path / "gitleaks.json"
    result = subprocess.run(
        [
            GITLEAKS,
            "detect",
            "--source",
            str(repo),
            "--config",
            str(MIRROR),
            "--gitleaks-ignore-path",
            str(IGNORE),
            "--report-format",
            "json",
            "--report-path",
            str(report),
            "--redact",
            "--no-banner",
            "--exit-code",
            "0",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    findings = json.loads(report.read_text(encoding="utf-8"))
    assert isinstance(findings, list)
    return findings


def test_core_gitleaks_mirror_matches_its_recorded_source() -> None:
    digest = hashlib.sha256(MIRROR.read_bytes()).hexdigest()
    assert digest == MIRROR_SOURCE["sha256"], (
        f"{MIRROR.relative_to(ROOT)} sha256 {digest} != MIRROR_SOURCE "
        f"{MIRROR_SOURCE['sha256']}: copy Core's {MIRROR_SOURCE['path']} over "
        "the mirror and update MIRROR_SOURCE"
    )


def test_core_gitleaks_mirror_has_no_allowlist() -> None:
    text = MIRROR.read_text(encoding="utf-8")
    assert "[allowlist]" not in text and "[[allowlists]]" not in text
    assert ".allowlist]" not in text


def test_gitleaksignore_holds_only_the_reviewed_fingerprints() -> None:
    entries = {
        line.strip()
        for line in IGNORE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    assert entries == REVIEWED_FINGERPRINTS


@requires_gitleaks
def test_fixture_as_committed_scans_clean(tmp_path: Path) -> None:
    repo = _repo_with_fixture(tmp_path)
    assert _scan(repo, tmp_path) == []


@pytest.mark.parametrize("where", ["new-line", "line-93"])
@requires_gitleaks
def test_new_secret_in_fixture_still_fails_core_gitleaks(
    tmp_path: Path, where: str
) -> None:
    repo = _repo_with_fixture(tmp_path)
    lines = FIXTURE.read_text(encoding="utf-8").splitlines()
    secret_line = f'    API_KEY = "{_real_shaped_secret()}"'
    if where == "line-93":
        assert lines[92].lstrip().startswith("API_KEY = "), lines[92]
        lines[92] = secret_line
        expected_line = 93
    else:
        lines.append(secret_line)
        expected_line = len(lines)
    commit = _commit_fixture_lines(repo, lines)

    findings = _scan(repo, tmp_path)

    assert [
        (f["RuleID"], f["File"], f["StartLine"], f["Commit"]) for f in findings
    ] == [(RULE, FIXTURE_REL, expected_line, commit)]
    assert {f["Fingerprint"] for f in findings}.isdisjoint(REVIEWED_FINGERPRINTS)


def test_ci_runs_every_gitleaks_marked_test_with_the_binary_required() -> None:
    """A gitleaks-marked test that only ever skips in CI is a false green."""
    steps = yaml.safe_load(CI_WORKFLOW.read_text(encoding="utf-8"))["jobs"]["validate"][
        "steps"
    ]
    step = next(s for s in steps if s.get("id") == CI_STEP_ID)
    run = str(step["run"])
    assert "L9_REQUIRE_GITLEAKS=1" in run, run
    assert "-m gitleaks tests/rulesets" in run, run
    assert "sha256sum -c" in run, run
    assert step["env"]["GITLEAKS_LINUX_X64_SHA256"] == CORE_GITLEAKS_LINUX_X64_SHA256
    evaluator = next(s for s in steps if str(s.get("name", "")).startswith("Evaluate"))
    variable = next(
        name
        for name, value in evaluator["env"].items()
        if value == f"${{{{ steps.{CI_STEP_ID}.outcome }}}}"
    )
    assert f'"${variable}"' in str(evaluator["run"]), evaluator["run"]


def test_every_gitleaks_marked_test_is_inside_the_ci_selection() -> None:
    """The CI step selects tests/rulesets only; a marked test elsewhere escapes it."""
    outside = sorted(
        str(path.relative_to(ROOT))
        for path in (ROOT / "tests").rglob("*.py")
        if "requires_gitleaks" in path.read_text(encoding="utf-8")
        and path.name != "gitleaks_requirement.py"
        and (ROOT / "tests" / "rulesets") not in path.parents
    )
    assert outside == [], outside
