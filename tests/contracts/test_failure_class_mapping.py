"""ProviderFailureType maps totally into l9-observability-core's FailureClass (its ADR-0001).

The declaration is validated against the owner's schemas as vendored in
``l9_ci/schemas/external`` (content pinned by PROVENANCE.json); coverage of the
SDK's own enum is proven here, because only the SDK can enumerate it.
"""

from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from l9_ci.contracts.failure import (
    PROVIDER_FAILURE_CLASS_MAPPING,
    ProviderFailureType,
    failure_class_mapping_declaration,
)

EXTERNAL = Path(__file__).resolve().parents[2] / "l9_ci" / "schemas" / "external"


def _schema(name: str) -> dict[str, object]:
    loaded: dict[str, object] = json.loads((EXTERNAL / name).read_text("utf-8"))
    return loaded


def _validator() -> Draft202012Validator:
    definitions = _schema("observability-definitions.v1.schema.json")
    registry = Registry().with_resource(
        str(definitions["$id"]), Resource.from_contents(definitions)
    )
    return Draft202012Validator(
        _schema("observability-failure-class-mapping.v1.schema.json"), registry=registry
    )


def test_declaration_validates_against_the_owner_schema() -> None:
    _validator().validate(failure_class_mapping_declaration())


def test_every_provider_failure_type_is_mapped_exactly_once() -> None:
    declared = [
        entry["source_value"]
        for entry in failure_class_mapping_declaration()["mappings"]
    ]
    assert sorted(declared) == sorted(member.value for member in ProviderFailureType)
    assert len(declared) == len(set(declared))
    assert set(PROVIDER_FAILURE_CLASS_MAPPING) == set(ProviderFailureType)


def test_targets_are_owner_failure_classes() -> None:
    definitions = json.loads(
        (EXTERNAL / "observability-definitions.v1.schema.json").read_text("utf-8")
    )
    owner_classes = set(definitions["$defs"]["FailureClass"]["enum"])
    for failure_class, _rationale in PROVIDER_FAILURE_CLASS_MAPPING.values():
        assert failure_class in owner_classes


def test_shared_strings_keep_their_meaning() -> None:
    assert PROVIDER_FAILURE_CLASS_MAPPING[ProviderFailureType.TIMEOUT][0] == "timeout"
