"""Runtime dependencies are declared as compatible ranges, never exact pins.

``l9-ci`` is a library: consumers install it beside their own copies of the
same shared libraries (PyYAML, jsonschema, referencing). An exact runtime pin
in ``[project].dependencies`` forces every consumer onto that one version, so a
consumer's own patch bump cannot resolve. That is how ``"pyyaml==6.0.3"`` made
the Dependabot uv groups of l9-ci-debt-intelligence and l9-ci-debt-lsp
unresolvable once PyYAML 6.0.4 was proposed (jobs 148080973338, 147825577699),
although both declare ``pyyaml>=6.0,<7``.

The exact, validated versions live in ``constraints.txt`` (its header: "resolving
the abstract ranges in pyproject.toml") and the SDK's own ``uv.lock``; CI keeps
installing those. Each range must still admit the constrained version, so the
validated version is always installable.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PYPROJECT = ROOT / "pyproject.toml"
CONSTRAINTS = ROOT / "constraints.txt"

_REQUIREMENT = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(.*?)\s*(?:;.*)?$")
_EXACT = re.compile(r"(?:^|,)\s*===?\s*[^,*]+\s*(?:,|$)")
_PIN = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+)\s*$")


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _runtime_requirements() -> dict[str, str]:
    pyproject = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    requirements: dict[str, str] = {}
    for entry in pyproject["project"]["dependencies"]:
        match = _REQUIREMENT.match(entry)
        assert match, f"unparseable runtime requirement: {entry!r}"
        requirements[_normalize(match.group(1))] = match.group(2)
    return requirements


def _constraints() -> dict[str, str]:
    pins: dict[str, str] = {}
    for line in CONSTRAINTS.read_text(encoding="utf-8").splitlines():
        match = _PIN.match(line)
        if match:
            pins[_normalize(match.group(1))] = match.group(2)
    return pins


def _version(text: str) -> tuple[int, ...]:
    return tuple(int(part) for part in text.split("."))


def _admits(specifier: str, version: str) -> bool:
    """Evaluate the ``~=``, ``>=``, ``<`` and ``<=`` clauses the SDK uses."""
    candidate = _version(version)
    for clause in filter(None, (c.strip() for c in specifier.split(","))):
        operator = clause[: len(clause) - len(clause.lstrip("~=<>!"))]
        bound = _version(clause[len(operator) :].strip())
        if operator == "~=":
            upper = (*bound[:-2], bound[-2] + 1)
            if not (candidate >= bound and candidate[: len(upper)] < upper):
                return False
        elif operator == "==":
            if candidate != bound:
                return False
        elif operator == ">=":
            if candidate < bound:
                return False
        elif operator == "<":
            if not candidate < bound:
                return False
        elif operator == "<=":
            if not candidate <= bound:
                return False
        else:
            raise AssertionError(f"unsupported specifier clause {clause!r}")
    return True


def test_runtime_dependencies_are_not_exact_pins() -> None:
    requirements = _runtime_requirements()
    # Guard against a vacuous pass.
    assert {"jsonschema", "referencing", "pyyaml"} <= set(requirements)
    exact = {name: spec for name, spec in requirements.items() if _EXACT.search(spec)}
    assert not exact, (
        "l9-ci is a library: declare runtime dependencies as compatible ranges "
        "(exact versions belong in constraints.txt), or consumers cannot "
        f"resolve their own bumps of the same library: {exact}"
    )


def test_runtime_ranges_admit_the_constrained_versions() -> None:
    requirements = _runtime_requirements()
    pins = _constraints()
    for name, specifier in requirements.items():
        assert name in pins, f"constraints.txt does not pin runtime dependency {name}"
        assert _admits(specifier, pins[name]), (
            f"{name}{specifier} does not admit the validated constraints.txt "
            f"version {pins[name]}"
        )
