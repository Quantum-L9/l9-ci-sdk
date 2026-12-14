"""Central finding waivers (``l9.finding-waivers/v1``).

A waiver exempts exactly one finding of one repository from blocking the gate.
The ledger is central: Core supplies it next to the finding policy, and the
command refuses a ledger that sits inside the repository under analysis, so a
consumer cannot add entries.

Every entry names the finding it waives by every coordinate the SDK records:
repository, provider, provider rule ID, repository-relative path, the finding
fingerprint (``Finding.fingerprint``: provider, rule, path, exact span and
provider discriminator) and ``source_sha256``, the digest of the exact source
lines of that span. The fingerprint alone can carry no source content (Semgrep
OSS reports the discriminator ``requires login``), so the source digest is
what makes any change to the waived code, moved or edited in place, stop the
waiver from matching and the finding block again.

An entry also carries an owner, a reason, a creation date and an expiry. On and
after the day after ``expires`` the entry stops applying automatically: the
finding keeps its policy classification and the bundle records why.

Applying a waiver changes only a ``blocking`` classification: its mode becomes
``advisory`` and ``waiver_id`` names the entry. The policy key, version and
resolution status are kept, so the record still shows what the policy said.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path
from typing import Any

import yaml

from l9_ci.contracts import Finding, FindingClassification, RuleMode

FINDING_WAIVERS_SCHEMA = "l9.finding-waivers/v1"

_ENTRY_KEYS = frozenset(
    {
        "id",
        "owner",
        "reason",
        "created",
        "expires",
        "scope",
        "fingerprint",
        "source_sha256",
    }
)
_OPTIONAL_ENTRY_KEYS = frozenset({"disposition", "evidence"})
_SCOPE_KEYS = frozenset({"repository", "provider_id", "provider_rule_id", "path"})
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_REPOSITORY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$")
_FINGERPRINT = re.compile(r"^[0-9a-f]{64}$")
_REVISION = re.compile(r"^[0-9a-f]{40}$")

# Ledger dispositions (CICV WP4a, operator ruling; design: CICV-B-SDK.md WP4).
# A ledger entry may record a reviewed disposition for its one finding, and
# only together with the evidence that disposition requires. Each disposition
# names its evidence kind and the exact evidence fields; nothing else is
# accepted. `open` is the absence of a disposition and is never written.
#
#   resolved        -> resolution:    resolved_in (40-hex revision), reference
#   not-applicable  -> not_applicable: rationale, reference
#   accepted        -> residual_risk: residual_risk, reviewed_by, reviewed_on
#                                     (ISO date), review_reference
LEDGER_DISPOSITIONS: Mapping[str, tuple[str, frozenset[str]]] = {
    "resolved": ("resolution", frozenset({"kind", "resolved_in", "reference"})),
    "not-applicable": (
        "not_applicable",
        frozenset({"kind", "rationale", "reference"}),
    ),
    "accepted": (
        "residual_risk",
        frozenset(
            {"kind", "residual_risk", "reviewed_by", "reviewed_on", "review_reference"}
        ),
    ),
}


class FindingWaiverError(ValueError):
    """The waiver ledger is malformed; no waiver from it may apply."""


@dataclass(frozen=True, slots=True)
class FindingWaiver:
    waiver_id: str
    owner: str
    reason: str
    created: date
    expires: date
    repository: str
    provider_id: str
    provider_rule_id: str
    path: str
    fingerprint: str
    source_sha256: str
    disposition: str | None = None
    evidence: Mapping[str, str] | None = None

    def is_active(self, on: date) -> bool:
        return self.created <= on <= self.expires

    def matches(
        self, finding: Finding, repository: str, source_sha256: str | None
    ) -> bool:
        primary = finding.locations[0].normalized_path if finding.locations else None
        return (
            repository == self.repository
            and finding.provider_id == self.provider_id
            and finding.provider_rule_id == self.provider_rule_id
            and primary == self.path
            and finding.fingerprint == self.fingerprint
            and source_sha256 == self.source_sha256
        )


@dataclass(frozen=True, slots=True)
class FindingWaiverLedger:
    waivers: tuple[FindingWaiver, ...]

    @classmethod
    def load(cls, path: Path) -> FindingWaiverLedger:
        text = path.read_text(encoding="utf-8")
        try:
            document = (
                json.loads(text)
                if path.suffix.lower() == ".json"
                else yaml.safe_load(text)
            )
        except (ValueError, yaml.YAMLError) as exc:
            raise FindingWaiverError(
                f"waiver ledger {path.name} is not valid: {type(exc).__name__}"
            ) from exc
        return cls.from_dict(document)

    @classmethod
    def from_dict(cls, document: object) -> FindingWaiverLedger:
        if not isinstance(document, Mapping):
            raise FindingWaiverError("waiver ledger must be a mapping")
        if set(document) != {"schema", "waivers"}:
            raise FindingWaiverError("waiver ledger holds exactly schema and waivers")
        if document["schema"] != FINDING_WAIVERS_SCHEMA:
            raise FindingWaiverError(
                f"waiver ledger schema must be {FINDING_WAIVERS_SCHEMA}"
            )
        entries = document["waivers"]
        if not isinstance(entries, list):
            raise FindingWaiverError("waivers must be a list")
        waivers = [_entry(index, entry) for index, entry in enumerate(entries)]
        ids = [item.waiver_id for item in waivers]
        if len(set(ids)) != len(ids):
            raise FindingWaiverError("waiver ids must be unique")
        return cls(waivers=tuple(sorted(waivers, key=lambda item: item.waiver_id)))


def _text(entry: Mapping[str, Any], key: str, where: str) -> str:
    value = entry.get(key)
    if not isinstance(value, str) or not value.strip():
        raise FindingWaiverError(f"{where}: {key} must be a non-empty string")
    return value.strip()


def _date(entry: Mapping[str, Any], key: str, where: str) -> date:
    value = entry.get(key)
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise FindingWaiverError(f"{where}: {key} must be an ISO date (YYYY-MM-DD)")


def _entry(index: int, entry: object) -> FindingWaiver:
    where = f"waiver {index}"
    if not isinstance(entry, Mapping):
        raise FindingWaiverError(f"{where} must be a mapping")
    if not _ENTRY_KEYS <= set(entry) <= _ENTRY_KEYS | _OPTIONAL_ENTRY_KEYS:
        missing = sorted(_ENTRY_KEYS - set(entry))
        unknown = sorted(set(entry) - _ENTRY_KEYS - _OPTIONAL_ENTRY_KEYS)
        raise FindingWaiverError(
            f"{where} must carry exactly {sorted(_ENTRY_KEYS)}, optionally with "
            f"{sorted(_OPTIONAL_ENTRY_KEYS)}; "
            f"missing {missing}, unknown {unknown}"
        )
    waiver_id = _text(entry, "id", where)
    if not _ID.fullmatch(waiver_id):
        raise FindingWaiverError(f"{where}: id {waiver_id!r} is malformed")
    where = f"waiver {waiver_id}"
    scope = entry["scope"]
    if not isinstance(scope, Mapping) or set(scope) != _SCOPE_KEYS:
        raise FindingWaiverError(
            f"{where}: scope must carry exactly {sorted(_SCOPE_KEYS)}"
        )
    repository = _text(scope, "repository", where)
    if not _REPOSITORY.fullmatch(repository):
        raise FindingWaiverError(f"{where}: repository must be <owner>/<name>")
    path = _text(scope, "path", where)
    if path.startswith(("/", "./")) or ".." in path.split("/") or "\\" in path:
        raise FindingWaiverError(f"{where}: path must be repository-relative")
    fingerprint = _text(entry, "fingerprint", where)
    if not _FINGERPRINT.fullmatch(fingerprint):
        raise FindingWaiverError(f"{where}: fingerprint must be 64 lowercase hex")
    source_sha256 = _text(entry, "source_sha256", where)
    if not _FINGERPRINT.fullmatch(source_sha256):
        raise FindingWaiverError(f"{where}: source_sha256 must be 64 lowercase hex")
    created = _date(entry, "created", where)
    expires = _date(entry, "expires", where)
    if expires < created:
        raise FindingWaiverError(f"{where}: expires is before created")
    disposition, evidence = _disposition(entry, where)
    return FindingWaiver(
        waiver_id=waiver_id,
        owner=_text(entry, "owner", where),
        reason=_text(entry, "reason", where),
        created=created,
        expires=expires,
        repository=repository,
        provider_id=_text(scope, "provider_id", where),
        provider_rule_id=_text(scope, "provider_rule_id", where),
        path=path,
        fingerprint=fingerprint,
        source_sha256=source_sha256,
        disposition=disposition,
        evidence=evidence,
    )


def _disposition(
    entry: Mapping[str, Any], where: str
) -> tuple[str | None, Mapping[str, str] | None]:
    """The entry's reviewed disposition and its evidence, or ``(None, None)``.

    Fails closed: a disposition without evidence, evidence without a
    disposition, an unknown disposition, the wrong evidence kind, a missing or
    extra evidence field, or a malformed revision or date rejects the whole
    ledger, so no disposition from it can apply.
    """
    if "disposition" not in entry and "evidence" not in entry:
        return None, None
    if "disposition" not in entry or "evidence" not in entry:
        raise FindingWaiverError(
            f"{where}: disposition and evidence must be given together"
        )
    disposition = entry["disposition"]
    if not isinstance(disposition, str) or disposition not in LEDGER_DISPOSITIONS:
        raise FindingWaiverError(
            f"{where}: disposition must be one of {sorted(LEDGER_DISPOSITIONS)}, "
            f"not {disposition!r}"
        )
    kind, fields = LEDGER_DISPOSITIONS[disposition]
    evidence = entry["evidence"]
    if not isinstance(evidence, Mapping) or set(evidence) != fields:
        raise FindingWaiverError(
            f"{where}: {disposition} evidence must carry exactly {sorted(fields)}"
        )
    if evidence["kind"] != kind:
        raise FindingWaiverError(
            f"{where}: {disposition} evidence kind must be {kind!r}"
        )
    values = {
        key: _text(evidence, key, f"{where} evidence")
        for key in fields - {"reviewed_on"}
    }
    if disposition == "resolved" and not _REVISION.fullmatch(values["resolved_in"]):
        raise FindingWaiverError(
            f"{where}: resolved_in must be a 40-hex commit revision"
        )
    if disposition == "accepted":
        values["reviewed_on"] = _date(
            evidence, "reviewed_on", f"{where} evidence"
        ).isoformat()
    return str(disposition), dict(sorted(values.items()))


def source_sha256(root: Path, finding: Finding) -> str | None:
    """SHA-256 of the exact source lines of ``finding``'s primary location.

    The lines ``start_line`` through ``end_line`` of the file under ``root``,
    with line endings normalized to ``\\n`` and joined by ``\\n``. ``None`` when
    the file or the span cannot be read. A provider fingerprint may carry no
    source content (Semgrep OSS reports ``requires login``), so this digest is
    what ties a waiver to the code it waives: change the code in place and the
    waiver stops matching.
    """
    if not finding.locations:
        return None
    location = finding.locations[0]
    path = root / location.normalized_path
    try:
        if path.is_symlink() or not path.is_file():
            return None
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    start = location.start_line
    if start is None:
        return None
    end = location.end_line if location.end_line is not None else start
    if start < 1 or end < start or end > len(lines):
        return None
    span = "\n".join(lines[start - 1 : end])
    return hashlib.sha256(span.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class FindingDisposition:
    """A reviewed ledger disposition for one finding, with its evidence.

    Recorded only from an active entry that matches the finding exactly and
    carries the evidence its disposition requires. A finding with no such
    record stays ``open``.
    """

    finding_id: str
    disposition: str
    waiver_id: str
    evidence: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class WaiverApplication:
    classifications: tuple[FindingClassification, ...]
    applied: tuple[str, ...]
    limitations: tuple[str, ...]
    dispositions: tuple[FindingDisposition, ...] = ()


def apply_waivers(
    findings: Iterable[Finding],
    classifications: Iterable[FindingClassification],
    ledger: FindingWaiverLedger,
    *,
    repository: str,
    on: date,
    source_digest: Callable[[Finding], str | None],
) -> WaiverApplication:
    """Apply ``ledger`` to ``classifications`` for ``repository`` on day ``on``.

    Only an active waiver that matches a finding exactly turns that finding's
    ``blocking`` classification into ``advisory`` with ``waiver_id`` set. An
    expired waiver, a waiver not yet in force and a waiver that matches no
    finding apply to nothing and are recorded as limitations.

    An active matching entry that carries a disposition also records a
    ``FindingDisposition`` for that finding. Two matching entries that record
    different dispositions for one finding (a resolved finding re-recorded as
    accepted, say) are refused: the ledger cannot say both, so no disposition
    from it applies and ``FindingWaiverError`` is raised.
    """
    if not _REPOSITORY.fullmatch(repository):
        raise FindingWaiverError("repository must be <owner>/<name>")
    by_id = {finding.finding_id: finding for finding in findings}
    relevant = [item for item in ledger.waivers if item.repository == repository]
    limitations: list[str] = []
    active: list[FindingWaiver] = []
    for waiver in relevant:
        if on > waiver.expires:
            limitations.append(
                f"waiver {waiver.waiver_id} expired on {waiver.expires.isoformat()} "
                "and no longer applies"
            )
        elif on < waiver.created:
            limitations.append(
                f"waiver {waiver.waiver_id} is not in force until "
                f"{waiver.created.isoformat()}"
            )
        else:
            active.append(waiver)
    applied: list[str] = []
    matched: set[str] = set()
    result: list[FindingClassification] = []
    dispositions: list[FindingDisposition] = []
    hits_by_finding: dict[str, list[FindingWaiver]] = {}
    for finding_id, finding in sorted(by_id.items()):
        digest = source_digest(finding)
        hits_by_finding[finding_id] = [
            item for item in active if item.matches(finding, repository, digest)
        ]
    # Dispositions are matched against every finding, whether or not the bundle
    # classified it: a bundle built without a finding policy has no
    # classifications, and its reviewed dispositions must not silently vanish.
    for finding_id, hits in hits_by_finding.items():
        recorded = [item for item in hits if item.disposition is not None]
        distinct = sorted({str(item.disposition) for item in recorded})
        if len(distinct) > 1:
            raise FindingWaiverError(
                f"finding {finding_id}: ledger entries "
                f"{sorted(item.waiver_id for item in recorded)} record conflicting "
                f"dispositions {distinct}; no disposition from them applies"
            )
        if recorded:
            source = recorded[0]
            matched.add(source.waiver_id)
            dispositions.append(
                FindingDisposition(
                    finding_id=finding_id,
                    disposition=str(source.disposition),
                    waiver_id=source.waiver_id,
                    evidence=dict(source.evidence or {}),
                )
            )
    for classification in classifications:
        hits = hits_by_finding.get(classification.finding_id, [])
        hit = hits[0] if hits else None
        if hit is not None:
            matched.add(hit.waiver_id)
        if hit is not None and classification.mode is RuleMode.BLOCKING:
            result.append(
                replace(
                    classification,
                    mode=RuleMode.ADVISORY,
                    waiver_id=hit.waiver_id,
                )
            )
            applied.append(classification.finding_id)
        else:
            result.append(classification)
    for pending in active:
        if pending.waiver_id not in matched:
            limitations.append(
                f"waiver {pending.waiver_id} matched no finding (rule "
                f"{pending.provider_rule_id} at {pending.path}); it applied to nothing"
            )
    return WaiverApplication(
        classifications=tuple(result),
        applied=tuple(sorted(applied)),
        limitations=tuple(sorted(limitations)),
        dispositions=tuple(sorted(dispositions, key=lambda item: item.finding_id)),
    )


__all__ = [
    "FINDING_WAIVERS_SCHEMA",
    "LEDGER_DISPOSITIONS",
    "FindingDisposition",
    "FindingWaiver",
    "FindingWaiverError",
    "FindingWaiverLedger",
    "WaiverApplication",
    "apply_waivers",
    "source_sha256",
]
