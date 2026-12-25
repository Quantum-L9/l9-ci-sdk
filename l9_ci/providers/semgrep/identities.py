"""Deterministic Semgrep evidence and finding identities."""

from __future__ import annotations
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

import yaml

from l9_ci.contracts import SourceLocation

# Semgrep prefixes the check_id of a rule loaded from a local config with the
# config's location (the ``--config`` path, dotted). For the SDK-packaged
# ruleset that prefix is the SDK's own checkout/install location, so the same
# rule reports a different check_id at every absolute path. The packaged
# ruleset path is the one stable suffix that must survive: everything before it
# is dropped, so the id is identical across checkouts.
_PACKAGED_RULESET_ID_MARKER = "l9_ci.rulesets.semgrep."


def _config_prefix(path: Path) -> str:
    """The check_id prefix Semgrep derives from the rule file ``path``.

    Mirrors ``semgrep.rule_lang.convert_config_id_to_prefix`` (1.186.0).
    """
    prefix = ".".join(path.parts[:-1]).lstrip("./")
    return re.sub("[^a-zA-Z0-9._-]", "", f"{prefix}.") if prefix else ""


def _rule_files(config: Path) -> list[Path]:
    if not config.is_dir():
        return [config]
    return sorted(
        path
        for path in config.rglob("*")
        if path.suffix in {".yml", ".yaml"} and path.is_file()
    )


def _declared_rule_ids(rule_file: Path) -> list[str]:
    try:
        document = yaml.safe_load(rule_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return []
    rules = document.get("rules") if isinstance(document, dict) else None
    return [
        str(rule["id"])
        for rule in (rules if isinstance(rules, list) else ())
        if isinstance(rule, dict) and "id" in rule
    ]


def external_rule_ids(
    arguments: Sequence[str], repository_root: Path
) -> dict[str, str]:
    """Map each check_id that embeds a config location to a stable rule ID.

    Covers every rule of a local ``--config`` outside the repository (an
    ``--extra-config``, a materialized rulepack). The stable ID is relative to
    that config: the rule's own id, behind its subfolder when the config is a
    folder. Whole IDs are mapped, never prefixes, so another config's rule that
    merely starts with the same words is untouched. If two external configs
    declare one ID, the later one is qualified by its position, so both stay
    distinct without naming a location.
    """
    configs = [
        value
        for flag, value in zip(arguments, arguments[1:], strict=False)
        if flag == "--config"
    ]
    configs += [
        item.partition("=")[2] for item in arguments if item.startswith("--config=")
    ]
    mapping: dict[str, str] = {}
    for position, value in enumerate(configs, start=1):
        config = Path(value).expanduser()
        # Semgrep names a config inside the scan root relative to it: stable.
        if not (config.is_absolute() or config.parts[:1] == ("..",)):
            continue
        location = repository_root / config
        if _PACKAGED_RULESET_ID_MARKER in _config_prefix(config / "rule.yml"):
            continue
        for rule_file in _rule_files(location):
            relative = rule_file.relative_to(location)
            for rule_id in _declared_rule_ids(rule_file):
                reported = _config_prefix(config / relative) + rule_id
                stable = _config_prefix(relative) + rule_id
                if reported in mapping:
                    continue
                if stable in mapping.values():
                    stable = f"config-{position}.{stable}"
                mapping[reported] = stable
    return mapping


def normalize_provider_rule_id(check_id: str, external_ids: Mapping[str, str]) -> str:
    """Return ``check_id`` without the location of the config it came from.

    ``external_ids`` is :func:`external_rule_ids` of the executed run. A registry
    rule, a rule inside the scanned repository and a bare rule ID carry no
    location and are returned unchanged.
    """
    index = check_id.rfind(_PACKAGED_RULESET_ID_MARKER)
    if index != -1:
        return check_id[index:]
    return external_ids.get(check_id, check_id)


def _digest(payload: Mapping[str, Any]) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def build_evidence_id(
    *,
    snapshot_id: str,
    provider_rule_id: str,
    location: SourceLocation,
    provider_fingerprint: str | None,
    message: str,
) -> str:
    discriminator = provider_fingerprint or message
    digest = _digest(
        {
            "snapshot_id": snapshot_id,
            "provider_id": "semgrep",
            "provider_rule_id": provider_rule_id,
            "path": location.normalized_path,
            "start_line": location.start_line,
            "start_column": location.start_column,
            "end_line": location.end_line,
            "end_column": location.end_column,
            "discriminator": discriminator,
        }
    )
    return f"ev_semgrep_{digest}"


def build_finding_fingerprint(
    *,
    provider_rule_id: str,
    location: SourceLocation,
    provider_fingerprint: str | None,
    message: str,
) -> str:
    return _digest(
        {
            "provider_id": "semgrep",
            "provider_rule_id": provider_rule_id,
            "path": location.normalized_path,
            "start_line": location.start_line,
            "start_column": location.start_column,
            "end_line": location.end_line,
            "end_column": location.end_column,
            "discriminator": provider_fingerprint or message,
        }
    )


def build_finding_id(
    *,
    snapshot_id: str,
    fingerprint: str,
) -> str:
    digest = _digest(
        {
            "snapshot_id": snapshot_id,
            "fingerprint": fingerprint,
        }
    )
    return f"fn_semgrep_{digest}"
