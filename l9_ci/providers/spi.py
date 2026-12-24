"""Provider service-provider interface."""

from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Protocol, Sequence, runtime_checkable
from l9_ci.contracts import (
    Coverage,
    EvidenceRecord,
    Finding,
    ProviderFailure,
)


# Placed by a provider between its options and its scan targets, so that no
# target, whatever its name, can be read as an option.
END_OF_OPTIONS = "--"


@dataclass(frozen=True, slots=True)
class ProviderExecutionRequest:
    """Execution request passed to a provider adapter."""

    repository_root: Path
    output_path: Path
    timeout_seconds: int
    output_size_limit_bytes: int
    environment: Mapping[str, str] = field(default_factory=dict)
    arguments: tuple[str, ...] = ()
    # Repository-relative files to analyze. Empty means the provider's own
    # default scan root (the whole repository); non-empty means exactly these
    # files, which a required Semgrep run uses so that no consumer ignore file
    # can narrow a declared central scope (l9_ci.rulesets.semgrep.scope).
    targets: tuple[str, ...] = ()
    # NOTE: a `network_allowed` flag was removed (DWA-008). The SDK executes
    # providers via subprocess and cannot enforce network isolation, so the flag
    # was inert and created false assurance. Network isolation is an explicit
    # l9-ci-core execution-environment guarantee, not an SDK-owned control.

    def __post_init__(self) -> None:
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if self.output_size_limit_bytes <= 0:
            raise ValueError("output_size_limit_bytes must be positive")
        object.__setattr__(self, "arguments", tuple(self.arguments))
        object.__setattr__(self, "targets", tuple(self.targets))
        # Every element reaches the provider's argv as one list item, with no
        # shell. A NUL cannot be represented in argv, and an argument equal to
        # the end-of-options marker would move the boundary the provider
        # places before its targets, so both are refused here.
        for argument in self.arguments:
            if not isinstance(argument, str) or not argument or "\x00" in argument:
                raise ValueError(
                    f"arguments must be non-empty strings without NUL: {argument!r}"
                )
            if argument == END_OF_OPTIONS:
                raise ValueError(
                    f"arguments must not contain the end-of-options marker "
                    f"{END_OF_OPTIONS!r}"
                )
        for target in self.targets:
            if not isinstance(target, str) or "\x00" in target:
                raise ValueError(f"targets must be strings without NUL: {target!r}")
            if (
                not target
                or target.startswith(("/", "-"))
                or ".." in Path(target).parts
            ):
                raise ValueError(
                    f"targets must be repository-relative file paths: {target!r}"
                )


@dataclass(frozen=True, slots=True)
class ProviderExecutionResult:
    """Raw provider process result."""

    exit_code: int
    report_path: Path | None
    stdout: str
    stderr: str
    timed_out: bool = False
    output_limit_exceeded: bool = False


@dataclass(frozen=True, slots=True)
class ProviderNormalizationContext:
    """Context required to normalize one provider report."""

    snapshot_id: str
    repository_root: Path
    provider_version: str | None
    required: bool
    # The repository-relative files the run was asked to analyze (the
    # execution request's ``targets``). Empty means the provider's default
    # scan root, where no file was named. When set, a provider must not report
    # coverage COMPLETE unless every one of them was analyzed: a declared
    # target the provider silently did not scan is missing evidence.
    declared_targets: tuple[str, ...] = ()
    # The rule languages the run was asked to analyse (the requested language
    # and the ``languages`` of the rules it executed). A declared target is
    # reconciled when its suffix belongs to any of them. Empty means unknown:
    # the provider then takes every language that claims a scanned file.
    languages: tuple[str, ...] = ()
    # The executed request's ``arguments``. A provider whose report names a
    # rule by where its configuration sits needs them to undo that. Empty
    # when the report was imported, not executed.
    execution_arguments: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ProviderNormalizationResult:
    """Canonical output produced by one provider adapter."""

    evidence: tuple[EvidenceRecord, ...]
    findings: tuple[Finding, ...]
    coverage: Coverage
    failures: tuple[ProviderFailure, ...] = ()
    limitations: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "evidence", tuple(self.evidence))
        object.__setattr__(self, "findings", tuple(self.findings))
        object.__setattr__(self, "failures", tuple(self.failures))
        object.__setattr__(self, "limitations", tuple(self.limitations))


@runtime_checkable
class Provider(Protocol):
    """Contract implemented by every scanner provider adapter."""

    @property
    def metadata(self) -> Any:
        """Return ProviderMetadata."""

    def detect(self, repository_root: Path) -> bool:
        """Return whether the provider is available for this repository."""

    def detect_version(self) -> str | None:
        """Return the provider version when detectable."""

    def validate_configuration(
        self,
        repository_root: Path,
    ) -> Sequence[str]:
        """Return configuration errors without executing the provider."""

    def build_execution_plan(
        self,
        request: ProviderExecutionRequest,
    ) -> Sequence[str]:
        """Return the provider command as an argument vector."""

    def execute(
        self,
        request: ProviderExecutionRequest,
    ) -> ProviderExecutionResult:
        """Execute the provider using bounded process controls."""

    def execution_failure(
        self,
        result: ProviderExecutionResult,
        *,
        required: bool,
        provider_version: str | None,
    ) -> ProviderFailure | None:
        """Classify a raw execution result into a structured failure, or None."""

    def validate_report_shape(
        self,
        report: Mapping[str, Any],
    ) -> Sequence[str]:
        """Return structural report validation errors."""

    def import_report(
        self,
        report_path: Path,
    ) -> Mapping[str, Any]:
        """Load a provider-native report without normalizing it."""

    def normalize(
        self,
        report: Mapping[str, Any],
        context: ProviderNormalizationContext,
    ) -> ProviderNormalizationResult:
        """Normalize a validated native report into canonical records."""
