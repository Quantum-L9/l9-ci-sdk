"""A rule ID never says where its ``--config`` sat (l9-ci-sdk#156).

Semgrep prefixes a local rule's ``check_id`` with the dotted path of its config.
#165 removed that prefix for the packaged ruleset only, so a rule passed with
``--extra-config``, or scanned from ``semgrep compose --materialize``, still
carried the runner's absolute path into ``provider_rule_id``, the fingerprint
and the limitations.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from l9_ci.pipeline import execute_and_normalize
from l9_ci.providers import (
    ProviderExecutionRequest,
    ProviderNormalizationContext,
    ProviderNormalizationResult,
)
from l9_ci.providers.semgrep import SemgrepProvider
from l9_ci.rulesets.semgrep import ruleset_dir
from tests.semgrep_requirement import requires_semgrep

TIMEOUT_REPORT = Path("tests/fixtures/semgrep/report-timeout-captured.json")
RULE = """rules:
  - id: {rule_id}
    languages: [python]
    severity: INFO
    message: call to {name}
    pattern: {name}(...)
"""


def _rule_file(
    path: Path, rule_id: str = "acme.no-danger", name: str = "danger"
) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(RULE.format(rule_id=rule_id, name=name), encoding="utf-8")
    return str(path)


def _dotted(folder: Path) -> str:
    return ".".join(folder.parts[1:])


def _normalize(
    root: Path, check_ids: list[str], *configs: str, errors: tuple[Any, ...] = ()
) -> ProviderNormalizationResult:
    report = {
        "version": "1.186.0",
        "results": [
            {
                "check_id": check_id,
                "path": "app.py",
                "start": {"line": 1, "col": 1},
                "end": {"line": 1, "col": 9},
                "extra": {"message": "m", "severity": "INFO", "metadata": {}},
            }
            for check_id in check_ids
        ],
        "errors": list(errors),
        "paths": {"scanned": ["app.py"]},
    }
    return SemgrepProvider().normalize(
        report,
        ProviderNormalizationContext(
            snapshot_id="snapshot-1",
            repository_root=root,
            provider_version="1.186.0",
            required=True,
            execution_arguments=tuple(
                item for config in configs for item in ("--config", config)
            ),
        ),
    )


def _ids(result: ProviderNormalizationResult) -> list[str]:
    return sorted(finding.provider_rule_id for finding in result.findings)


def _scan(work: Path) -> ProviderNormalizationResult:
    """Scan one file with a rule file and a rule folder kept beside the repository."""
    repo = work / "repo"
    repo.mkdir(parents=True)
    (repo / "app.py").write_text("danger()\nhazard()\nlocal()\n", encoding="utf-8")
    _rule_file(work / "pack" / "sub" / "b.yml", "acme.no-hazard", "hazard")
    _rule_file(repo / "rules" / "c.yml", "acme.no-local", "local")
    provider = SemgrepProvider()
    return execute_and_normalize(
        provider,
        request=ProviderExecutionRequest(
            repository_root=repo,
            output_path=work / "out" / "report.json",
            timeout_seconds=120,
            output_size_limit_bytes=50_000_000,
            arguments=(
                "--metrics=off",
                "--config",
                _rule_file(work / "extra" / "a.yml"),
                "--config",
                str(work / "pack"),
                "--config",
                "rules/c.yml",
            ),
            targets=("app.py",),
        ),
        context=ProviderNormalizationContext(
            snapshot_id="snapshot-1",
            repository_root=repo,
            provider_version=provider.detect_version(),
            required=True,
        ),
    )


@requires_semgrep
def test_two_checkouts_report_the_same_external_rule_ids(tmp_path: Path) -> None:
    first = _scan(tmp_path / "checkout-a")
    second = _scan(tmp_path / "elsewhere" / "checkout-b")

    assert (
        _ids(first)
        == _ids(second)
        == [
            "acme.no-danger",
            "rules.acme.no-local",
            "sub.acme.no-hazard",
        ]
    )
    assert {finding.fingerprint for finding in first.findings} == {
        finding.fingerprint for finding in second.findings
    }


def test_an_external_rule_file_reports_the_rules_own_id(tmp_path: Path) -> None:
    config = _rule_file(tmp_path / "extra" / "a.yml")
    reported = f"{_dotted(tmp_path / 'extra')}.acme.no-danger"

    assert _ids(_normalize(tmp_path / "repo", [reported], config)) == ["acme.no-danger"]


def test_a_rule_that_only_shares_the_prefix_is_unchanged(tmp_path: Path) -> None:
    # Whole IDs are mapped, so a config folder named like another rule's
    # namespace never truncates that rule.
    config = _rule_file(tmp_path / "extra" / "a.yml")
    other = f"{_dotted(tmp_path / 'extra')}.registry.rule"
    registry = "python.lang.security.audit.exec-used.exec-used"

    result = _normalize(tmp_path / "repo", [other, registry], config, "p/python")

    assert _ids(result) == sorted([other, registry])


def test_one_id_declared_by_two_external_configs_stays_two_rules(
    tmp_path: Path,
) -> None:
    folders = [tmp_path / name for name in ("one", "two")]
    configs = [_rule_file(folder / "a.yml") for folder in folders]
    reported = [f"{_dotted(folder)}.acme.no-danger" for folder in folders]

    result = _normalize(tmp_path / "repo", reported, *configs)

    assert _ids(result) == ["acme.no-danger", "config-2.acme.no-danger"]
    assert len({finding.finding_id for finding in result.findings}) == 2


def test_an_unfinished_rule_is_named_without_its_location(tmp_path: Path) -> None:
    (captured, *_) = json.loads(TIMEOUT_REPORT.read_text(encoding="utf-8"))["errors"]
    config = _rule_file(tmp_path / "extra" / "a.yml")
    packaged = str(ruleset_dir("python"))
    raw_ids = (
        f"{_dotted(tmp_path / 'extra')}.acme.no-danger",
        f"{_dotted(ruleset_dir('python'))}.l9.routing.rule",
    )
    errors = tuple(
        {
            **captured,
            "rule_id": raw,
            "message": captured["message"].replace(captured["rule_id"], raw),
        }
        for raw in raw_ids
    )

    result = _normalize(tmp_path / "repo", [], config, packaged, errors=errors)

    text = "\n".join(result.limitations)
    assert "incomplete analysis: rule acme.no-danger did not finish" in text
    assert "rule l9_ci.rulesets.semgrep.python.l9.routing.rule did not finish" in text
    assert "Timeout when running acme.no-danger on" in text
    assert not [raw for raw in raw_ids if raw in text]
