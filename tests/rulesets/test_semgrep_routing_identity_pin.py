"""Lane L8 (ci-core-analyze-01, M3): narrowing changes match logic only.

Spec: Quantum-L9/l9-ci-core docs/campaigns/ci-core-analyze-01/lanes/
L8-sdk-routing-rule-narrowing.md, objective 4 and acceptance criterion 3.
Narrowing ``gateclient-bypass-execute``, ``httpx-direct-node-dispatch``,
``hardcoded-peer-node-url`` and ``raw-execute-dict-contract`` may change how
each rule matches and its history comment, nothing else. Native rule ids are
preserved and identity is never derived from severity (AGENTS.md), so every
rule's native id, ``canonical_rule_id``, severity, ``mode`` and message in
both files is pinned here to l9-ci-sdk ``main`` at 5514fd9c, read from the
packaged YAML.
"""

from __future__ import annotations

from typing import Any

import pytest
import yaml

from l9_ci.rulesets.semgrep import ruleset_dir

WARN = "WARNING"
VIA_GATE = "Route follow-up work through GateClient.send_to_gate(packet)."

# (native id, canonical_rule_id, severity, mode, message), in file order, as on
# main 5514fd9c. Do not edit to follow a change: a change here is a change of
# rule identity, which this lane does not authorize.
PINNED: dict[str, tuple[tuple[str, str, str, str, str], ...]] = {
    "l9-routing": (
        (
            "l9.routing.requests-direct-node-dispatch",
            "AST-ROUTING-001",
            WARN,
            "shadow",
            f"Direct node dispatch via requests is forbidden. {VIA_GATE}",
        ),
        (
            "l9.routing.httpx-direct-node-dispatch",
            "AST-ROUTING-002",
            WARN,
            "shadow",
            f"Direct node dispatch via httpx is forbidden. {VIA_GATE}",
        ),
        (
            "l9.routing.hardcoded-peer-node-url",
            "AST-ROUTING-003",
            WARN,
            "shadow",
            "Hardcoded peer node URLs are forbidden in runtime/orchestrator "
            "code. Gate is routing authority.",
        ),
        (
            "l9.routing.gateclient-bypass-execute",
            "AST-ROUTING-004",
            WARN,
            "shadow",
            "Raw /execute calls bypass GateClient and are forbidden for node "
            "follow-up work.",
        ),
    ),
    "l9-transport": (
        (
            "l9.transport.packet-envelope-import",
            "AST-TRANSPORT-001",
            WARN,
            "shadow",
            "PacketEnvelope is forbidden as an active contract. Use "
            "TransportPacket only.",
        ),
        (
            "l9.transport.packet-envelope-instantiation",
            "AST-TRANSPORT-002",
            WARN,
            "shadow",
            "PacketEnvelope instantiation is forbidden. Construct or derive "
            "TransportPacket instead.",
        ),
        (
            "l9.transport.alternate-packet-contract",
            "AST-TRANSPORT-003",
            WARN,
            "shadow",
            "Alternate packet contracts are forbidden in core paths. "
            "TransportPacket is the only wire format.",
        ),
        (
            "l9.transport.raw-execute-dict-contract",
            "AST-TRANSPORT-004",
            WARN,
            "shadow",
            "Raw dict execute contracts are forbidden. Execution boundaries "
            "must use TransportPacket.",
        ),
    ),
}


def _identities(stem: str) -> tuple[tuple[str, str, str, str, str], ...]:
    path = ruleset_dir("python") / f"{stem}.yml"
    data: dict[str, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    out = []
    for rule in data["rules"]:
        metadata = rule.get("metadata") or {}
        l9 = metadata.get("l9") or {}
        out.append(
            (
                rule["id"],
                l9.get("canonical_rule_id"),
                rule.get("severity"),
                metadata.get("mode"),
                rule.get("message"),
            )
        )
    return tuple(out)


@pytest.mark.parametrize("stem", sorted(PINNED))
def test_rule_identity_is_pinned_to_main(stem: str) -> None:
    assert _identities(stem) == PINNED[stem]


def test_no_rule_is_excluded_by_path() -> None:
    """Narrow by code shape, never by path: tests stay in required scope."""
    for stem in PINNED:
        data = yaml.safe_load(
            (ruleset_dir("python") / f"{stem}.yml").read_text(encoding="utf-8")
        )
        for rule in data["rules"]:
            assert "paths" not in rule, f"{rule['id']} carries a paths: filter"
