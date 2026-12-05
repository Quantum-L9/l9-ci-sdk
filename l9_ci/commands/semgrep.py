"""Semgrep CLI command handlers."""

from __future__ import annotations

import argparse
import importlib.metadata
from datetime import date
from typing import Any
from pathlib import Path

from l9_ci.capabilities import detect_frameworks
from l9_ci.cli import ExitCode, OutputFormat, render_success
from l9_ci.commands.errors import emit_error
from l9_ci.pipeline import SemgrepPipelineRequest, run_semgrep_pipeline
from l9_ci.providers.semgrep import SemgrepProvider
from l9_ci.rulesets.semgrep import (
    compose_rulepack,
    SUPPORTED_LANGUAGES,
    default_identity_map_path,
    default_profile_name,
    profile_names,
    resolve_profile,
    ruleset_dir,
)
from l9_ci.rulesets.semgrep.consumer import (
    CONSUMER_DECLARATION_PATH,
    ConsumerRulepackError,
    load_consumer_declaration,
)
from l9_ci.commands.semgrep_scope import (
    consumer_evidence_path,
    resolve_scan_scope,
    scope_evidence_path,
    write_evidence_record,
    write_scope_evidence,
)
from l9_ci.rulesets.semgrep.overlaps import (
    RULE_OVERLAPS_SCHEMA,
    RuleOverlap,
    packaged_rule_overlaps,
)
from l9_ci.rulesets.semgrep.precision import packaged_rule_precisions
from l9_ci.rulesets.semgrep.scope import (
    REQUIRED_RULE_TIMEOUT_SECONDS,
    REQUIRED_RULE_TIMEOUT_THRESHOLD,
    ScanScope,
    packaged_scan_scope_policy,
)

# One global registry ruleset per language, inherited by every downstream
# consumer by default. A caller may opt out with --no-registry-config
# (e.g. a repository that only wants the packaged L9 rules) or extend it
# with --extra-config.
_REGISTRY_CONFIG_BY_LANGUAGE: dict[str, str] = {
    "python": "p/python",
    "typescript": "p/typescript",
}


def SDK_version() -> str:
    try:
        return importlib.metadata.version("l9-ci-sdk")
    except importlib.metadata.PackageNotFoundError:
        # Running from source (no build metadata): fall back to the canonical
        # in-source version. Must be a valid major.minor.patch so downstream
        # `compatibility check` version negotiation succeeds.
        from l9_ci import __version__

        return __version__


def _add_common_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--snapshot-id")
    parser.add_argument("--derive-snapshot", action="store_true")
    parser.add_argument("--identity-map", type=Path)
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--required", action="store_true")
    parser.add_argument("--generated-at")
    parser.add_argument("--revision")
    parser.add_argument(
        "--dirty",
        action=argparse.BooleanOptionalAction,
        default=None,
    )
    parser.add_argument(
        "--waivers",
        type=Path,
        default=None,
        help=(
            "Central finding-waiver ledger (l9.finding-waivers/v1). It must "
            "live outside --root: a consumer cannot waive its own findings"
        ),
    )
    parser.add_argument(
        "--repository",
        default=None,
        help="Repository identity <owner>/<name>, required with --waivers",
    )
    parser.add_argument(
        "--waiver-date",
        type=date.fromisoformat,
        default=None,
        help="Day (YYYY-MM-DD) waiver expiry is judged on (default: today, UTC)",
    )
    parser.add_argument("--format", choices=("text", "json"), default="text")


def register_semgrep_commands(
    subparsers: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    parser = subparsers.add_parser("semgrep", help="Semgrep provider operations")
    semgrep_subparsers = parser.add_subparsers(
        dest="semgrep_command",
        required=True,
    )

    detect = semgrep_subparsers.add_parser(
        "detect",
        help="Detect Semgrep availability and version",
    )
    detect.add_argument("--format", choices=("text", "json"), default="text")
    detect.set_defaults(handler=handle_detect)

    normalize = semgrep_subparsers.add_parser(
        "normalize",
        help="Normalize an existing Semgrep JSON report",
    )
    normalize.add_argument("--input", required=True, type=Path)
    normalize.add_argument("--output", required=True, type=Path)
    normalize.add_argument(
        "--provider-version",
        required=True,
        help="Version that produced the imported report",
    )
    _add_common_arguments(normalize)
    normalize.set_defaults(handler=handle_normalize)

    run = semgrep_subparsers.add_parser(
        "run",
        help=(
            "Execute Semgrep with the packaged global ruleset for one "
            "language and normalize the report in a single step"
        ),
    )
    run.add_argument("--language", choices=SUPPORTED_LANGUAGES, required=True)
    run.add_argument(
        "--raw-output",
        type=Path,
        help=(
            "Path where the raw Semgrep JSON report is written "
            "(default: <output stem>.raw.json)"
        ),
    )
    run.add_argument("--output", required=True, type=Path)
    run.add_argument("--timeout-seconds", type=int, default=300)
    run.add_argument(
        "--output-size-limit-bytes",
        type=int,
        default=50_000_000,
    )
    run.add_argument(
        "--extra-config",
        action="append",
        default=[],
        metavar="CONFIG",
        help="Additional --config value (path or registry ref) to pass to semgrep",
    )
    run.add_argument(
        "--no-registry-config",
        action="store_true",
        help=(
            "Do not add the default community registry ruleset "
            "(p/python or p/typescript); scan with the packaged L9 "
            "ruleset (and any --extra-config) only"
        ),
    )
    run.add_argument(
        "--profile",
        choices=profile_names(),
        default=None,
        metavar="PROFILE",
        help=(
            "Versioned packaged ruleset profile selecting which config sources "
            "to compose (default: the registry's default_profile). A profile "
            "chooses among already-packaged configs only; --no-registry-config "
            "and --extra-config still apply on top of it"
        ),
    )
    _add_common_arguments(run)
    run.add_argument(
        "--baseline-commit",
        default=None,
        help=(
            "Full commit ID of the baseline, normally the merge-base with the "
            "target branch (ADR 0023). The scan runs again with Semgrep's "
            "--baseline-commit; a finding present at the baseline is "
            "pre_existing (blocking reported as advisory), one absent is new, "
            "and an unresolvable or incomplete baseline fails closed. "
            "Requires --policy"
        ),
    )
    run.set_defaults(handler=handle_run)

    consumer = semgrep_subparsers.add_parser(
        "consumer-run",
        help=(
            "Execute the repository's declared consumer rulepack "
            "(.l9/semgrep-consumer-rules.yaml, ADR 0021) as its own run, "
            "separate from every central run, and normalize the report"
        ),
    )
    consumer.add_argument(
        "--raw-output",
        type=Path,
        help=(
            "Path where the raw Semgrep JSON report is written "
            "(default: <output stem>.raw.json); the consumer record is "
            "written beside it as <stem>.consumer.json"
        ),
    )
    consumer.add_argument("--output", required=True, type=Path)
    consumer.add_argument("--timeout-seconds", type=int, default=300)
    consumer.add_argument(
        "--output-size-limit-bytes",
        type=int,
        default=50_000_000,
    )
    _add_common_arguments(consumer)
    consumer.set_defaults(handler=handle_consumer_run)

    compose = semgrep_subparsers.add_parser(
        "compose",
        help=(
            "Resolve the effective packaged rulepack for the named languages "
            "and frameworks to exact file digests and rule IDs"
        ),
    )
    compose.add_argument("--language", action="append", default=[])
    compose.add_argument("--framework", action="append", default=[])
    compose.add_argument(
        "--include-candidates",
        action="store_true",
        help="also compose candidate packs (harvested, shadow mode)",
    )
    compose.add_argument(
        "--product-config",
        action="append",
        type=Path,
        default=[],
        help="an authorized product rule file to add; it may not redefine a rule",
    )
    compose.add_argument(
        "--registry-ruleset",
        action="append",
        default=[],
        help=(
            "a registry label that will also be scanned (for example p/python); "
            "recorded as unpinned, which makes the composition not reproducible"
        ),
    )
    compose.add_argument(
        "--exclude-rule",
        action="append",
        default=[],
        help="a non-baseline rule ID to leave out; a baseline rule is refused",
    )
    compose.add_argument(
        "--materialize",
        type=Path,
        default=None,
        help=(
            "write exactly the composed rules, with exclusions applied, into "
            "this empty directory; scan that directory, not the SDK's own"
        ),
    )
    compose.add_argument("--format", choices=("text", "json"), default="text")
    compose.set_defaults(handler=handle_compose)


def handle_detect(args: argparse.Namespace) -> int:
    provider = SemgrepProvider()
    available = provider.detect(Path("."))
    version = provider.detect_version()
    print(
        render_success(
            {
                "provider_id": provider.metadata.provider_id,
                "available": available,
                "version": version or "unknown",
            },
            output_format=OutputFormat(args.format),
        )
    )
    return int(ExitCode.SUCCESS if available else ExitCode.PROVIDER_EXECUTION_FAILURE)


def _build_run_config_arguments(args: argparse.Namespace) -> tuple[str, ...]:
    """Compose the --config arguments for one global-ruleset execution.

    The selected versioned profile (``--profile``, default the registry's
    ``default_profile``) decides which packaged config sources participate.
    Order: community registry ruleset (when the profile includes it and
    ``--no-registry-config`` is not set) -> packaged L9 ruleset for the
    requested language (when the profile includes it) -> caller-supplied
    ``--extra-config`` values, in the order given. The default profile
    reproduces the pre-profile composition (registry ruleset + L9 ruleset).
    """
    profile = resolve_profile(args.profile or default_profile_name())
    arguments: list[str] = []
    if profile.include_registry_ruleset and not args.no_registry_config:
        arguments.extend(("--config", _REGISTRY_CONFIG_BY_LANGUAGE[args.language]))
    if profile.include_l9_ruleset:
        arguments.extend(("--config", str(ruleset_dir(args.language))))
    for extra_config in args.extra_config:
        arguments.extend(("--config", extra_config))
    return tuple(arguments)


def _active_rule_overlaps(args: argparse.Namespace) -> tuple[RuleOverlap, ...]:
    """Supersessions that apply to this run's composition.

    Only a `semgrep run` that composes both the registry ruleset and the
    packaged L9 ruleset for the language; see
    l9_ci/rulesets/semgrep/rule-overlaps.yaml. Both rules still run: the
    pipeline withdraws a registry finding only where the L9 rule reported the
    same call.
    """
    if not hasattr(args, "profile") or not hasattr(args, "language"):
        return ()
    profile = resolve_profile(args.profile or default_profile_name())
    if not (
        profile.include_registry_ruleset
        and profile.include_l9_ruleset
        and not args.no_registry_config
    ):
        return ()
    return packaged_rule_overlaps().for_language(args.language)


def _rule_overlap_evidence(args: argparse.Namespace) -> dict[str, Any] | None:
    active = _active_rule_overlaps(args)
    if not active:
        return None
    overlaps = packaged_rule_overlaps()
    return {
        "schema": RULE_OVERLAPS_SCHEMA,
        "version": overlaps.version,
        "sha256": overlaps.sha256,
        "applied": "covered_sites_only",
        "superseded": [item.to_dict() for item in active],
    }


# The SDK provisions its own runtime -- a detached checkout plus a virtualenv of
# third-party dependencies -- INTO the repository under analysis. Core's
# `provision-sdk` defaults to `.l9/runtime/sdk` and refuses to place it outside
# `GITHUB_WORKSPACE`, so the scan root and the toolchain directory are the same
# tree by construction.
#
# Without this exclusion `semgrep scan .` analyzes the CI toolchain's own
# dependencies as if they were repository code. Observed in Quantum-L9 central
# CI: 51 of 52 findings came from `.l9/runtime/sdk/venv/.../site-packages/`
# (pip, urllib3, cryptography, peewee, semgrep), none of which carry an L9
# canonical rule id -- so `--strict` failed the organization's required check
# closed on every Python repository.
#
# `.l9/` is L9 infrastructure, never product code. Excluding the runtime
# subtree (not all of `.l9/`) keeps the exclusion narrow: repository-authored
# `.l9/` contracts stay in scope.
_RUNTIME_SCAFFOLDING_EXCLUSIONS = (".l9/runtime",)


def _build_run_exclusion_arguments() -> tuple[str, ...]:
    """Compose the --exclude arguments that keep SDK scaffolding out of scans."""
    arguments: list[str] = []
    for pattern in _RUNTIME_SCAFFOLDING_EXCLUSIONS:
        arguments.extend(("--exclude", pattern))
    return tuple(arguments)


# A required central run reports every finding of a required rule, including
# one on a line carrying an inline `nosemgrep` comment: an annotation in the
# consumer's tree must not silence a central rule. Waiving a finding is a
# policy decision recorded in the finding policy, never a source comment.
# It also runs under the declared analysis budget (B5): 30 s per rule and
# file, with no per-file timeout threshold, so Semgrep never drops the
# remaining rules on a file after a few timeouts. A pair that still times out
# is incomplete coverage, recorded by the provider; the budget is written into
# the scope evidence.
_REQUIRED_RUN_ARGUMENTS = (
    "--disable-nosem",
    "--timeout",
    str(REQUIRED_RULE_TIMEOUT_SECONDS),
    "--timeout-threshold",
    str(REQUIRED_RULE_TIMEOUT_THRESHOLD),
)


def _resolve_required_scope(args: argparse.Namespace) -> ScanScope | None:
    """Return the declared scan scope for a required run, else ``None``.

    A non-required run keeps Semgrep's own scope resolution. A required run
    scans exactly the files the packaged scan-scope policy declares; see
    :mod:`l9_ci.rulesets.semgrep.scope`.
    """
    if not args.required:
        return None
    return resolve_scan_scope(args.root.resolve(), packaged_scan_scope_policy())


def _request(
    args: argparse.Namespace,
    *,
    report_path: Path,
    execute: bool,
    provider_version: str | None,
    identity_map_path: Path | None,
    execution_arguments: tuple[str, ...] = (),
    execution_targets: tuple[str, ...] = (),
    scan_scope: dict[str, Any] | None = None,
) -> SemgrepPipelineRequest:
    return SemgrepPipelineRequest(
        report_path=report_path,
        repository_root=args.root.resolve(),
        snapshot_id=args.snapshot_id,
        SDK_version=SDK_version(),
        output_path=args.output,
        provider_version=provider_version,
        identity_map_path=identity_map_path,
        policy_path=args.policy,
        strict=args.strict,
        required=args.required,
        generated_at=args.generated_at,
        revision=args.revision,
        dirty=args.dirty,
        derive_snapshot=args.derive_snapshot,
        execute=execute,
        timeout_seconds=getattr(args, "timeout_seconds", 300),
        output_size_limit_bytes=getattr(
            args,
            "output_size_limit_bytes",
            50_000_000,
        ),
        execution_arguments=execution_arguments,
        execution_targets=execution_targets,
        waivers_path=getattr(args, "waivers", None),
        repository=getattr(args, "repository", None),
        waiver_date=getattr(args, "waiver_date", None),
        precision_keywords=(
            packaged_rule_precisions().keywords(args.language)
            if hasattr(args, "language")
            else {}
        ),
        baseline_commit=getattr(args, "baseline_commit", None),
        languages=((args.language,) if hasattr(args, "language") else ()),
        superseded_rules={
            rule: item.rule_id
            for item in _active_rule_overlaps(args)
            for rule in item.supersedes
        },
        scan_scope=scan_scope,
        detected_frameworks=_detected_frameworks(args.root.resolve()),
    )


def _detected_frameworks(root: Path) -> dict[str, bool | None] | None:
    """Frameworks in use under ``root``; ``None`` when they cannot be read.

    ``None`` keeps every framework-scoped finding: an unreadable repository
    never withholds a finding.
    """
    try:
        return {
            name: detection.detected
            for name, detection in detect_frameworks(root).items()
        }
    except (OSError, ValueError):
        return None


def _execute_request(
    args: argparse.Namespace,
    request: SemgrepPipelineRequest,
    *,
    default: ExitCode,
) -> int:
    try:
        result = run_semgrep_pipeline(request)
    except Exception as exc:
        return emit_error(
            exc,
            output_format=OutputFormat(args.format),
            default=default,
        )
    print(
        render_success(
            {
                "output_path": str(result.output_path),
                "report_path": str(request.report_path),
            },
            output_format=OutputFormat(args.format),
        )
    )
    return int(ExitCode.SUCCESS)


def handle_normalize(args: argparse.Namespace) -> int:
    return _execute_request(
        args,
        _request(
            args,
            report_path=args.input,
            execute=False,
            provider_version=args.provider_version,
            identity_map_path=args.identity_map or default_identity_map_path(),
        ),
        default=ExitCode.PROVIDER_REPORT_FAILURE,
    )


def handle_consumer_run(args: argparse.Namespace) -> int:
    """Run only the consumer-declared rules, as their own execution.

    The central run, its bundle, scope and gate are untouched. The consumer
    run loads nothing but the declared rule files, keeps the consumer's own
    ``.semgrepignore`` and inline ``nosemgrep``, and runs under the same
    analysis budget as a required central run. Its record
    (``l9.semgrep-consumer-rulepack-evidence/v1``) names the owner, the
    declaration and every rule file by SHA-256, and is written before Semgrep
    starts. ``--required`` marks the provider required in the bundle; it does
    not apply the central scan scope.
    """
    raw_output = args.raw_output or args.output.with_name(
        f"{args.output.stem}.raw.json"
    )
    root = args.root.resolve()
    try:
        declaration = load_consumer_declaration(root)
        if declaration is None:
            raise ConsumerRulepackError(
                f"{root} has no consumer rulepack declaration "
                f"({CONSUMER_DECLARATION_PATH})"
            )
        record = declaration.to_evidence()
        record["analysis_budget"] = {
            "timeout_seconds": REQUIRED_RULE_TIMEOUT_SECONDS,
            "timeout_threshold": REQUIRED_RULE_TIMEOUT_THRESHOLD,
            "on_timeout": "incomplete",
        }
        write_evidence_record(record, consumer_evidence_path(raw_output))
        execution_arguments: tuple[str, ...] = ()
        for config in declaration.config_paths(root):
            execution_arguments += ("--config", str(config))
        execution_arguments += _build_run_exclusion_arguments() + (
            "--timeout",
            str(REQUIRED_RULE_TIMEOUT_SECONDS),
            "--timeout-threshold",
            str(REQUIRED_RULE_TIMEOUT_THRESHOLD),
        )
    except ConsumerRulepackError as exc:
        return emit_error(
            exc,
            output_format=OutputFormat(args.format),
            default=ExitCode.INVALID_ARGUMENTS,
        )
    except Exception as exc:
        return emit_error(
            exc,
            output_format=OutputFormat(args.format),
            default=ExitCode.PROVIDER_EXECUTION_FAILURE,
        )
    return _execute_request(
        args,
        _request(
            args,
            report_path=raw_output,
            execute=True,
            provider_version=None,
            identity_map_path=args.identity_map or default_identity_map_path(),
            execution_arguments=execution_arguments,
        ),
        default=ExitCode.PROVIDER_EXECUTION_FAILURE,
    )


def handle_run(args: argparse.Namespace) -> int:
    raw_output = args.raw_output or args.output.with_name(
        f"{args.output.stem}.raw.json"
    )
    execution_arguments = (
        _build_run_config_arguments(args) + _build_run_exclusion_arguments()
    )
    execution_targets: tuple[str, ...] = ()
    scan_scope: dict[str, Any] | None = None
    try:
        scope = _resolve_required_scope(args)
        if scope is not None:
            # Written before Semgrep runs, so a failed run still records the
            # scope it was given.
            write_scope_evidence(
                scope,
                scope_evidence_path(raw_output),
                rule_overlaps=_rule_overlap_evidence(args),
            )
            execution_arguments += _REQUIRED_RUN_ARGUMENTS
            execution_targets = scope.targets
            scan_scope = scope.to_dict()
    except Exception as exc:
        return emit_error(
            exc,
            output_format=OutputFormat(args.format),
            default=ExitCode.PROVIDER_EXECUTION_FAILURE,
        )
    return _execute_request(
        args,
        _request(
            args,
            report_path=raw_output,
            execute=True,
            provider_version=None,
            identity_map_path=args.identity_map or default_identity_map_path(),
            execution_arguments=execution_arguments,
            execution_targets=execution_targets,
            scan_scope=scan_scope,
        ),
        default=ExitCode.PROVIDER_EXECUTION_FAILURE,
    )


def handle_compose(args: argparse.Namespace) -> int:
    try:
        composition = compose_rulepack(
            languages=tuple(args.language),
            frameworks=tuple(args.framework),
            include_candidates=args.include_candidates,
            product_configs=tuple(args.product_config),
            registry_rulesets=tuple(args.registry_ruleset),
            excluded_rule_ids=tuple(args.exclude_rule),
            SDK_version=SDK_version(),
        )
        materialized = (
            [path.name for path in composition.materialize(args.materialize)]
            if args.materialize is not None
            else []
        )
        payload = {
            "composition": composition.to_dict(),
            "materialized": materialized,
        }
    except Exception as exc:
        return emit_error(
            exc,
            output_format=OutputFormat(args.format),
            default=ExitCode.INVALID_ARGUMENTS,
        )
    print(render_success(payload, output_format=OutputFormat(args.format)))
    return int(ExitCode.SUCCESS)
