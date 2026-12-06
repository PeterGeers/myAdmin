#!/usr/bin/env python3
"""
Spec 21 Task 1.1 -- the pre-deploy SCOPE-VOCABULARY AUDIT for the ``{{scope_slug}}`` merge variable.

WHY THIS EXISTS (R7.1, the one ordering constraint of spec 21)
---------------------------------------------------------------
Spec 21 adds a load-time validator: a tenant's ``config#scope`` vocabulary must be **addressable**
(every declared value derives a valid ``^[a-z0-9]+(-[a-z0-9]+)*$`` slug, <= 53 chars) and
**unambiguous** (no two declared values of one dimension share a slug). Once that validator ships,
a stored value it rejects turns the tenant's scope READ into an error -- so the vocabulary must be
audited in an environment BEFORE the validator reaches it. This script is that audit:

    exit 0  -- PASS: every enabled dimension's vocabulary is addressable and collision-free.
    exit 1  -- FAIL (BLOCKING): at least one value cannot be addressed, two declared values are the
               same scope spelled twice (equal ``scope_canon``), or two values derive the SAME slug.
               The OWNER conforms the vocabulary through the normal authoring door
               (``PUT /members/config/scope``) -- never a hand-edited DynamoDB row -- then re-runs
               this audit until green.
    exit 2  -- the audit could not run (missing ``GOVERNANCE_PROJECTION_TABLE``/region, unreadable
               fixture). Nothing was read or written.

This script is READ-ONLY: it never writes, updates or deletes a row.

WHAT IT REPORTS (per tenant, per enabled dimension)
---------------------------------------------------
- the ``scope_canon`` and the derived slug of every declared value, with the reason when it is not
  addressable;
- **canonical duplicates** (``Noord Holland`` vs ``Noord-Holland`` -- one scope, two spellings);
- **slug collisions** (``Nord & Zuid`` vs ``Nord Zuid`` -- distinct scopes, one mailbox). This is the
  check the FUNCTION can never make: the rule is deliberately non-injective (spec 21 DD-9).

Layering (steering 39)
----------------------
Like ``scripts/scan_membership_type_integrity.py``, this operator script is allowed to construct the
boto3 table handle (what ``app.py`` would otherwise provide) and, in ``--all`` mode, to run a one-shot
read-only ``scan`` of the projection table to enumerate tenants that own a ``config#scope`` row. The
CHECK itself is the pure :func:`audit_tenant` over the RAW stored dimension dicts -- it never
transcribes the rule: it IMPORTS ``sam.members.domain.scope_slug`` + ``scope_canon`` (R9.1).

It reads the row RAW on purpose. Going through ``get_scope_config`` would construct ``ScopeConfig``,
which (post-validator) raises on exactly the vocabulary this audit exists to find -- so the audit
would be unable to name the offender right when it matters most.

Usage (steering 41: POSIX ``cd`` inline, no ``cwd`` param; judge by redirected output)
----------------------------------------------------------------------------------------
    # TEST environment, data-account profile (steering 23):
    cd /home/peter/projects/myAdmin && \\
      GOVERNANCE_PROJECTION_TABLE=test_governance_projection AWS_REGION=eu-west-1 \\
      backend/.venv/bin/python scripts/audit_scope_slug_vocabulary.py --all --profile nonprofit-deploy

    # a single tenant, with a machine-readable report for .agent-output/:
    backend/.venv/bin/python scripts/audit_scope_slug_vocabulary.py \\
      --tenant h-dcn --profile nonprofit-deploy --json .agent-output/scope-slug-audit-test.json

    # no AWS at all (unit/desk check against a saved export):
    backend/.venv/bin/python scripts/audit_scope_slug_vocabulary.py \\
      --from-fixture backend/tests/fixtures/hdcn_scope_vocabulary.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

# -- Path bootstrap (repo root + backend/src) so ``sam.*`` / ``services.*`` import when this file is
#    run directly, mirroring the sibling scan/migration scripts' bootstrap. -------------------------
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_BACKEND_SRC = os.path.join(_REPO_ROOT, "backend", "src")
if _BACKEND_SRC not in sys.path:
    sys.path.insert(0, _BACKEND_SRC)

from sam.members.domain.scope_canon import scope_canon
from sam.members.domain.scope_slug import (
    MAX_SCOPE_SLUG_LENGTH,
    scope_slug,
    scope_slug_message,
    scope_slug_problem,
)


class AuditSetupError(RuntimeError):
    """The audit could not run (unreadable fixture, missing env, failed read) -- exit code 2."""


__all__ = [
    "AuditSetupError",
    "DimensionVocabulary",
    "TenantVocabulary",
    "ValueVerdict",
    "audit_dimension",
    "audit_tenant",
    "audit_tenants",
    "classify_values",
    "duplicate_groups",
    "main",
    "slug_collisions",
]


# -- Pure core: the classification (unit-tested; no I/O, no boto3) ---------------------------------


@dataclass(frozen=True)
class ValueVerdict:
    """One declared scope value, its canonical form, and its slug (or the reason it has none)."""

    value: object
    canonical: str
    slug: str | None
    problem: str | None

    @property
    def addressable(self) -> bool:
        """True when the value derives a valid slug (a send could address it)."""
        return self.problem is None

    def as_dict(self) -> dict:
        return {
            "value": self.value,
            "canonical": self.canonical,
            "slug": self.slug,
            "problem": self.problem,
        }


def classify_values(values: Sequence[object]) -> tuple[ValueVerdict, ...]:
    """Classify every declared value of ONE dimension (addressable, or the reason it is not)."""
    verdicts: list[ValueVerdict] = []
    for raw in values:
        canonical = scope_canon(raw)
        # The SAME reason wording the load-time validator and the authoring seam raise (design
        # §6.4), so an operator greps one sentence across the audit and both write doors.
        problem: str | None = scope_slug_problem(raw)
        slug: str | None = None if problem is not None else scope_slug(raw)
        verdicts.append(
            ValueVerdict(value=raw, canonical=canonical, slug=slug, problem=problem)
        )
    return tuple(verdicts)


def duplicate_groups(
    verdicts: Sequence[ValueVerdict],
) -> tuple[tuple[str, tuple[object, ...]], ...]:
    """Group verdicts by canonical form; keep the groups holding >1 DISTINCT spelling.

    ``Noord Holland`` and ``Noord-Holland`` are one scope in two spellings (equal ``scope_canon``):
    the vocabulary is ambiguous, and the load-time duplicate check will reject it.
    """
    by_canon: dict[str, list[object]] = {}
    for verdict in verdicts:
        if verdict.canonical:
            by_canon.setdefault(verdict.canonical, []).append(verdict.value)
    return tuple(
        (canon, tuple(values))
        for canon, values in sorted(by_canon.items())
        if len({str(v) for v in values}) > 1
    )


def slug_collisions(
    verdicts: Sequence[ValueVerdict],
) -> tuple[tuple[str, tuple[object, ...]], ...]:
    """Group addressable verdicts by slug; keep the slugs claimed by >1 DISTINCT spelling.

    This is the check DD-9 says can never live in the function: ``Nord & Zuid`` and ``Nord Zuid``
    are different scopes whose punctuation collapses to the same ``nord-zuid`` mailbox.
    """
    by_slug: dict[str, list[object]] = {}
    for verdict in verdicts:
        if verdict.addressable and verdict.slug:
            by_slug.setdefault(verdict.slug, []).append(verdict.value)
    return tuple(
        (slug, tuple(values))
        for slug, values in sorted(by_slug.items())
        if len({str(v) for v in values}) > 1
    )


def _enabled(raw: Mapping) -> bool:
    """A dimension is enabled unless explicitly disabled (mirrors ``_build_dimension``)."""
    return bool(raw.get("enabled", True))


def audit_dimension(raw: Mapping) -> DimensionVocabulary:
    """Audit one RAW dimension dict from a ``config#scope`` row (``{key, field, enabled, values}``).

    A **disabled** dimension is a no-op for scoping, so its body is reported for information but
    never blocks the gate. An **enabled** dimension blocks on: no declared values, an unaddressable
    value, a canonical duplicate, or a slug collision.
    """
    key = raw.get("key", "") if isinstance(raw, Mapping) else ""
    field = (raw.get("field") or key) if isinstance(raw, Mapping) else key
    enabled = _enabled(raw) if isinstance(raw, Mapping) else True
    raw_values = (raw.get("values") or ()) if isinstance(raw, Mapping) else ()
    values = tuple(raw_values) if isinstance(raw_values, Sequence) else ()

    verdicts = classify_values(values)
    duplicates = duplicate_groups(verdicts)
    collisions = slug_collisions(verdicts)

    findings: list[str] = []
    if enabled:
        if not values:
            findings.append("an enabled dimension declares no values")
        for verdict in verdicts:
            if not verdict.addressable:
                # The load/authoring sentence verbatim (design §6.4): one wording, every door.
                findings.append(scope_slug_message(verdict.value))
        for canon, spellings in duplicates:
            findings.append(
                f"values {list(spellings)!r} share the canonical form {canon!r} "
                "(one scope, two spellings)"
            )
        for slug, claimants in collisions:
            findings.append(
                f"values {list(claimants)!r} derive the SAME slug {slug!r} "
                "(one mailbox, two scopes)"
            )

    return DimensionVocabulary(
        key=str(key),
        field=str(field),
        enabled=enabled,
        verdicts=verdicts,
        duplicate_groups=duplicates,
        collisions=collisions,
        findings=tuple(findings),
    )


@dataclass(frozen=True)
class DimensionVocabulary:
    """The audit outcome for ONE dimension of one tenant."""

    key: str
    field: str
    enabled: bool
    verdicts: tuple[ValueVerdict, ...]
    duplicate_groups: tuple[tuple[str, tuple[object, ...]], ...]
    collisions: tuple[tuple[str, tuple[object, ...]], ...]
    findings: tuple[str, ...]

    @property
    def clean(self) -> bool:
        return not self.findings

    def as_dict(self) -> dict:
        return {
            "key": self.key,
            "field": self.field,
            "enabled": self.enabled,
            "values": [v.as_dict() for v in self.verdicts],
            "duplicate_groups": [[c, list(v)] for c, v in self.duplicate_groups],
            "collisions": [[s, list(v)] for s, v in self.collisions],
            "findings": list(self.findings),
        }


@dataclass(frozen=True)
class TenantVocabulary:
    """The audit outcome for ONE tenant (any number of dimensions)."""

    tenant_id: str
    dimensions: tuple[DimensionVocabulary, ...]

    @property
    def findings(self) -> tuple[str, ...]:
        return tuple(f for d in self.dimensions for f in d.findings)

    @property
    def clean(self) -> bool:
        return not self.findings

    def as_dict(self) -> dict:
        return {
            "tenant_id": self.tenant_id,
            "clean": self.clean,
            "dimensions": [d.as_dict() for d in self.dimensions],
            "findings": list(self.findings),
        }


def audit_tenant(tenant_id: str, dimensions: Sequence[Mapping]) -> TenantVocabulary:
    """Audit every RAW dimension dict of one tenant's ``config#scope`` row."""
    return TenantVocabulary(
        tenant_id=tenant_id,
        dimensions=tuple(
            audit_dimension(raw) for raw in dimensions if isinstance(raw, Mapping)
        ),
    )


# -- The live driver (READ-ONLY reads, pure check, human + JSON report) ---------------------------


_MAX_SLUG_NOTE = f"(slugs must match ^[a-z0-9]+(-[a-z0-9]+)*$ and be <= {MAX_SCOPE_SLUG_LENGTH} chars)"


def _print_tenant(result: TenantVocabulary, *, out) -> None:
    """Print one tenant's report: every value's verdict, then the blocking findings."""
    if not result.dimensions:
        print(f"[{result.tenant_id}] OK -- no scope dimension configured (tenant-wide).", file=out)
        return
    print(f"[{result.tenant_id}]", file=out)
    for dim in result.dimensions:
        state = "enabled" if dim.enabled else "DISABLED (no-op, not blocking)"
        print(
            f"  dimension {dim.key!r} -> field {dim.field!r} [{state}], "
            f"{len(dim.verdicts)} declared value(s)",
            file=out,
        )
        for verdict in dim.verdicts:
            if verdict.addressable:
                print(
                    f"    OK      {verdict.value!r:<28} canon={verdict.canonical!r:<28} "
                    f"slug={verdict.slug!r}",
                    file=out,
                )
            else:
                print(
                    f"    REJECT  {verdict.value!r:<28} canon={verdict.canonical!r:<28} "
                    f"-- {verdict.problem}",
                    file=out,
                )
    for finding in result.findings:
        print(f"  FAIL: {finding}", file=out)
    if result.clean:
        print("  => PASS", file=out)


def audit_tenants(
    tenant_rows: Sequence[tuple[str, Sequence[Mapping]]], *, out=None
) -> list[TenantVocabulary]:
    """Audit ``[(tenant_id, raw_dimensions), ...]``, printing a per-tenant report.

    Returns one :class:`TenantVocabulary` per tenant so a caller / test can assert the outcome.
    """
    out = out if out is not None else sys.stdout
    results = [audit_tenant(tenant_id, dims) for tenant_id, dims in tenant_rows]
    for result in results:
        _print_tenant(result, out=out)
    return results


def _print_summary(results: Sequence[TenantVocabulary], *, out=None) -> int:
    """Print the gate verdict and return the process exit code (0 PASS / 1 FAIL)."""
    out = out if out is not None else sys.stdout
    offenders = [r.tenant_id for r in results if not r.clean]
    dims = sum(len(r.dimensions) for r in results)
    if not offenders:
        print(
            f"\nPASS -- audited {len(results)} tenant(s) / {dims} dimension(s); every enabled "
            f"vocabulary is addressable and collision-free. {_MAX_SLUG_NOTE}",
            file=out,
        )
        return 0
    total = sum(len(r.findings) for r in results)
    print(
        f"\nFAIL (BLOCKING) -- audited {len(results)} tenant(s) / {dims} dimension(s); "
        f"{total} finding(s) across {len(offenders)} tenant(s): {', '.join(offenders)}.\n"
        "Conform the vocabulary through the normal authoring door (PUT /members/config/scope) -- "
        "never a hand-edited DynamoDB row -- then re-run this audit. The load-time validator MUST "
        "NOT reach this environment until this gate is green.",
        file=out,
    )
    return 1


# -- Composition root (operator-level; NOT the repository layer) ----------------------------------


def _scope_sort_key() -> str:
    """The ``config#scope`` sort key (``config#scope``), via the shared schema constants."""
    from services import projection_schema as schema

    return schema.build_sort_key(schema.RECORD_TYPE_CONFIG, schema.CONFIG_ID_SCOPE)


def _build_table(*, region: str | None = None):
    """Return the boto3 projection-table handle (fail-fast on env; steering 39)."""
    from services import projection_schema as schema

    return schema.get_projection_table_resource(region=region)


def _fetch_scope_row(table, tenant_id: str) -> Mapping | None:
    """READ-ONLY ``get_item`` of one tenant's ``config#scope`` row (``None`` when absent)."""
    from services import projection_schema as schema

    key = schema.build_key(tenant_id, _scope_sort_key())
    response = table.get_item(Key=key, ConsistentRead=True)
    item = response.get("Item")
    return item if isinstance(item, Mapping) else None


def _raw_dimensions(row: Mapping | None) -> tuple[Mapping, ...]:
    """The row's ``dimensions`` list as raw dicts (no ``ScopeConfig`` -> no validation)."""
    if not row:
        return ()
    raw = row.get("dimensions") or ()
    return tuple(d for d in raw if isinstance(d, Mapping)) if isinstance(raw, Sequence) else ()


def _discover_tenants_with_scope_rows(table) -> list[str]:
    """Operator-level ONE-SHOT, READ-ONLY discovery of tenants owning a ``config#scope`` row.

    Mirrors the sibling scan's discovery: a projection-table ``scan`` HERE in the composition root
    -- never in the repository layer, whose "no cross-tenant scan" rule stays intact -- with only
    the key attributes projected, paginated so a large table is covered.
    """
    from services import projection_schema as schema

    wanted = _scope_sort_key()
    scan_kwargs: dict = {
        "ProjectionExpression": "#pk, #sk",
        "ExpressionAttributeNames": {
            "#pk": schema.PARTITION_KEY_ATTR,
            "#sk": schema.SORT_KEY_ATTR,
        },
    }
    tenants: set[str] = set()
    while True:
        response = table.scan(**scan_kwargs)
        for item in response.get("Items", []) or []:
            if isinstance(item, Mapping) and item.get(schema.SORT_KEY_ATTR) == wanted:
                tenant_id = item.get(schema.PARTITION_KEY_ATTR)
                if tenant_id:
                    tenants.add(str(tenant_id))
        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            return sorted(tenants)
        scan_kwargs["ExclusiveStartKey"] = last_key


def _load_fixture(path: str, *, tenant_id: str | None = None) -> list[tuple[str, tuple]]:
    """Load a saved export as ``[(tenant_id, raw_dimensions), ...]`` (no AWS involved).

    Accepts either one tenant (``{"tenant_id": ..., "dimensions": [...]}``) or several
    (``{"tenants": {tenant_id: {"dimensions": [...]} | [dim, ...]}}``).
    """
    with open(path, encoding="utf-8") as handle:
        doc = json.load(handle)
    if not isinstance(doc, Mapping):
        raise ValueError(  # noqa: TRY004 - an unreadable export is a shape fault -> exit 2
            "the fixture must be a JSON object"
        )
    if "dimensions" in doc:
        return [(tenant_id or str(doc.get("tenant_id") or "<fixture>"), tuple(doc["dimensions"] or ()))]
    tenants = doc.get("tenants")
    if not isinstance(tenants, Mapping):
        raise ValueError(  # noqa: TRY004 - a shape fault, surfaced as exit 2
            "the fixture needs either 'dimensions' or a 'tenants' map"
        )
    rows: list[tuple[str, tuple]] = []
    for tid, body in sorted(tenants.items()):
        dims = body.get("dimensions") if isinstance(body, Mapping) else body
        rows.append((str(tid), tuple(dims or ())))
    return rows


def _resolve_rows(args, *, table=None) -> list[tuple[str, tuple]]:
    """Resolve the tenant rows to audit from the CLI (fixture, explicit list, or --all discovery)."""
    if args.from_fixture:
        try:
            return _load_fixture(args.from_fixture, tenant_id=(args.tenant[0] if args.tenant else None))
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            raise AuditSetupError(f"cannot read fixture {args.from_fixture!r}: {exc}") from exc

    tenant_ids: list[str] = list(args.tenant)
    if args.tenants_file:
        with open(args.tenants_file, encoding="utf-8") as handle:
            tenant_ids.extend(line.strip() for line in handle if line.strip())
    if args.all and not tenant_ids:
        tenant_ids = _discover_tenants_with_scope_rows(table)
    seen: set[str] = set()
    ordered = [t for t in tenant_ids if not (t in seen or seen.add(t))]
    return [(tid, _raw_dimensions(_fetch_scope_row(table, tid))) for tid in ordered]


def _fail_setup(message: str) -> int:
    """Print a setup/config error and return exit code 2 (nothing was audited)."""
    print(f"AUDIT CANNOT RUN -- {message}", file=sys.stderr)
    return 2


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Spec 21 pre-deploy scope-vocabulary audit: per tenant/dimension, report whether every "
            "declared scope value derives an email-safe slug and whether two values collide on one "
            "slug. READ-ONLY. Exits 0 (PASS), 1 (FAIL, blocking), 2 (could not run)."
        )
    )
    parser.add_argument(
        "--tenant",
        action="append",
        default=[],
        help="Audit this tenant (repeatable).",
    )
    parser.add_argument("--tenants-file", help="A file with one tenant_id per line.")
    parser.add_argument(
        "--all",
        action="store_true",
        help="Discover and audit EVERY tenant owning a config#scope row (one-shot read-only scan).",
    )
    parser.add_argument(
        "--from-fixture",
        help="Audit a saved JSON export instead of DynamoDB (no AWS involved).",
    )
    parser.add_argument(
        "--profile",
        help="AWS profile for the DATA account (steering 23: nonprofit-deploy). Sets "
        "GOVERNANCE_PROJECTION_AWS_PROFILE for this process only.",
    )
    parser.add_argument("--region", help="AWS region override (otherwise AWS_REGION is required).")
    parser.add_argument("--json", dest="json_path", help="Write the machine-readable report here.")
    args = parser.parse_args(argv)

    if args.profile:
        os.environ["GOVERNANCE_PROJECTION_AWS_PROFILE"] = args.profile

    if args.from_fixture:
        try:
            rows = _resolve_rows(args)
        except AuditSetupError as exc:
            return _fail_setup(str(exc))
    else:
        if not args.tenant and not args.tenants_file and not args.all:
            parser.error("choose --tenant / --tenants-file / --all, or --from-fixture")
        try:
            table = _build_table(region=args.region)
        except Exception as exc:  # noqa: BLE001 - a missing env / bad creds must exit 2, not trace
            # DynamoDBConfigError and boto3 credential/endpoint errors are all "could not run".
            return _fail_setup(
                f"{exc}\nSet GOVERNANCE_PROJECTION_TABLE (the env-prefixed name, e.g. "
                "test_governance_projection) and AWS_REGION, and authenticate to the DATA account "
                "(profile nonprofit-deploy, steering 23)."
            )
        try:
            rows = _resolve_rows(args, table=table)
        except AuditSetupError as exc:
            return _fail_setup(str(exc))
        except Exception as exc:  # noqa: BLE001 - a failed read exits 2, never a traceback
            return _fail_setup(f"DynamoDB read failed: {exc}")

    if not rows:
        print("No tenant with a config#scope row was found -- nothing to audit (PASS).")
        results: list[TenantVocabulary] = []
    else:
        results = audit_tenants(rows)

    exit_code = _print_summary(results)

    if args.json_path:
        report = {
            "verdict": "pass" if exit_code == 0 else "fail",
            "tenant_count": len(results),
            "tenants": [r.as_dict() for r in results],
        }
        os.makedirs(os.path.dirname(os.path.abspath(args.json_path)), exist_ok=True)
        with open(args.json_path, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
        print(f"report written to {args.json_path}")

    return exit_code


if __name__ == "__main__":  # pragma: no cover - CLI entrypoint
    raise SystemExit(main())
