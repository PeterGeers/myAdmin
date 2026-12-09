"""Projection DELIVERED-vs-EXPECTED status for one tenant (Members/05).

The projection banner in Tenant Administration → Members must report the record classes that are
**actually projected** from the Flask/MySQL plane — per-user role grants (``role#<email>#<role>``)
and per-user scope grants (``scopegrant#<email>#<dimension>``) — instead of the SAM-authored
``config#*`` rows, which have had no projection step since Members/04.

This module computes that comparison for ONE tenant:

- **expected** — what the MySQL system of record says should exist, derived with the SAME code the
  writer uses (:func:`services._projection_scopegrant.build_scopegrant_rows` for grants,
  :func:`services.projection_builder._extract_version` for role versions), so the status can never
  drift from what ``ProjectionSync`` would emit.
- **delivered** — what the tenant's projection partition actually holds, read through the
  read-only :class:`services.projection_reader.ProjectionReader`.

READ-ONLY (design §7 property 2). Every read is tenant-scoped (the partition key *is* the tenancy
boundary); this module issues no MySQL write, no DynamoDB write, and never triggers a sync — the
remedy for drift stays the operator's ``POST /api/tenant-admin/projection/resync``.

Conservative-verdict rule (design §7 property 3): ``in_sync`` is only ever true when the counts
match **and** no delivered row can be shown to be older than its source row. A version pair that
cannot be ordered (e.g. an int source version versus an ISO-string delivered version) is treated as
"not provably stale" rather than raising — a status surface must never 500 on odd legacy data.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from services import projection_schema as schema
from services._projection_scopegrant import _SCOPEGRANT_MODULE, build_scopegrant_rows
from services.projection_builder import _extract_version
from services.scope_vocabulary import load_scope_dimensions

logger = logging.getLogger(__name__)

__all__ = [
    "RECORD_CLASS_ROLES",
    "RECORD_CLASS_SCOPE_GRANTS",
    "get_projection_status",
]

#: The record class ids the status reports (keys of ``record_classes``).
RECORD_CLASS_ROLES = "roles"
RECORD_CLASS_SCOPE_GRANTS = "scope_grants"


def _is_stale(delivered_version: Any, source_version: Any) -> bool:
    """Return True iff a delivered row provably predates its source row.

    Conservative by construction (module docstring): an absent version on either side, or a pair
    the datastore cannot order (``TypeError`` — e.g. ``Decimal`` vs ISO string), is reported as
    NOT stale. Claiming drift we cannot prove would put a false amber badge in front of an admin;
    claiming "in sync" is still gated on the counts matching.
    """
    if delivered_version is None or source_version is None:
        return False
    try:
        return delivered_version < source_version
    except TypeError:
        logger.debug(
            "projection status: incomparable versions delivered=%r source=%r — not claiming stale",
            delivered_version,
            source_version,
        )
        return False


def _json_scalar(value: Any) -> Any:
    """Return ``value`` as a JSON-serializable scalar (DynamoDB returns ``Decimal`` numbers)."""
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value


def _max_version(versions: Sequence[Any]) -> Any:
    """Return the newest version, ignoring absent or incomparable values (or ``None``)."""
    best: Any = None
    for version in versions:
        if version is None:
            continue
        if best is None:
            best = version
            continue
        try:
            best = max(best, version)
        except TypeError:
            continue
    return best


def _version_marker(versions: Sequence[Any]) -> Any:
    """Newest delivered version worth SHOWING, or ``None`` when there is no real signal.

    ``0`` is the writer's ``_DEFAULT_VERSION`` sentinel (a source row with no version column —
    e.g. every ``user_tenant_roles`` row today), not a load marker. Surfacing it produced a bare
    "loaded version: 0" in the UI, which reads as a broken timestamp; it is reported as absent
    instead, so the banner simply omits the version line for such a class.
    """
    best = _max_version(versions)
    if best is None or best == 0:
        return None
    return _json_scalar(best)


def _class_status(
    expected: Mapping[tuple[str, ...], Any],
    delivered: Mapping[tuple[str, ...], Any],
) -> dict[str, Any]:
    """Compare one record class: counts, missing/stale/orphaned, version marker, verdict.

    ``delivered`` counts rows that are BOTH present and still expected (the honest "N of M");
    a present-but-no-longer-expected row is counted under ``orphaned`` — the removed-grant residue
    the reconcile sweep has not yet deleted, which is security-relevant (it still grants access)
    and therefore makes the class out of sync.
    """
    matched = [key for key in expected if key in delivered]
    missing = len(expected) - len(matched)
    stale = sum(1 for key in matched if _is_stale(delivered[key], expected[key]))
    orphaned = sum(1 for key in delivered if key not in expected)
    return {
        "expected": len(expected),
        "delivered": len(matched),
        "missing": missing,
        "stale": stale,
        "orphaned": orphaned,
        "in_sync": missing == 0 and stale == 0 and orphaned == 0,
        "version_max": _version_marker([delivered[key] for key in matched]),
    }


def _delivered_partition(
    partition: Sequence[Any],
) -> tuple[dict[tuple[str, str], Any], dict[tuple[str, str], Any]]:
    """Split the tenant partition into ``(roles, scope_grants)`` identity -> version maps.

    Identity comes from the canonical sort key alone (``split_sort_key``), so it can never disagree
    with the attribute shape; a malformed/blank sort key is skipped (empty-is-valid).
    """
    roles: dict[tuple[str, str], Any] = {}
    grants: dict[tuple[str, str], Any] = {}
    for item in partition or ():
        if not isinstance(item, Mapping):
            continue
        sort_key = item.get(schema.SORT_KEY_ATTR)
        if not sort_key:
            continue
        try:
            record_type, id_parts = schema.split_sort_key(sort_key)
        except ValueError:
            continue
        if len(id_parts) < 2:
            continue
        version = item.get(schema.VERSION_ATTR)
        if record_type == schema.RECORD_TYPE_ROLE:
            roles[(id_parts[0], id_parts[1])] = version
        elif record_type == schema.RECORD_TYPE_SCOPEGRANT:
            grants[(id_parts[0], id_parts[1])] = version
    return roles, grants


def _expected_roles(
    role_rows: Sequence[Mapping[str, Any]] | None,
) -> dict[tuple[str, str], Any]:
    """One projected ``role#<email>#<role>`` item per ``user_tenant_roles`` row.

    A row missing ``email``/``role`` would make the writer RAISE (``projection_builder``), so it is
    logged and skipped here — reporting the class as short is more useful than failing the status
    read with the writer's error.
    """
    expected: dict[tuple[str, str], Any] = {}
    for row in role_rows or ():
        if not isinstance(row, Mapping):
            continue
        email, role = row.get("email"), row.get("role")
        if not email or not role:
            logger.warning(
                "projection status: skipping malformed user_tenant_roles row"
            )
            continue
        expected[(str(email), str(role))] = _extract_version(row)
    return expected


def _expected_scope_grants(
    tenant_row: Mapping[str, Any],
    scope_rows: Sequence[Mapping[str, Any]] | None,
    tenant_id: str,
    *,
    reader: Any,
) -> dict[tuple[str, str], Any]:
    """Expected grants, built by the SAME builder the sync writes with (no re-derivation).

    ``build_scopegrant_rows`` owns the deny-by-default/validation/wildcard rules and the per-row
    freshness version (ODx4a), so the status agrees with the writer by construction.
    """
    tenant_mapping = dict(tenant_row)
    if not tenant_mapping.get("administration") and not tenant_mapping.get(
        schema.PARTITION_KEY_ATTR
    ):
        tenant_mapping["administration"] = tenant_id

    expected: dict[tuple[str, str], Any] = {}
    for item in build_scopegrant_rows(tenant_mapping, scope_rows, reader=reader):
        try:
            _, id_parts = schema.split_sort_key(item.sort_key)
        except ValueError:  # pragma: no cover - the builder always emits a built key
            continue
        if len(id_parts) >= 2:
            expected[(id_parts[0], id_parts[1])] = item.version
    return expected


def _dimension_labels(tenant_id: str, *, reader: Any) -> dict[str, dict[str, str]]:
    """Tenant-authored display labels per dimension key (``{"nl": …, "en": …}``).

    The ``config#scope`` dimension entry carries a ``label`` map (steering 38 rule 6 shape: plain
    per-language values stored ON the config). The banner shows "Regio"/"Region" instead of the raw
    ``region`` key. Empty-is-valid: a dimension without a label (or a tenant with no vocabulary)
    simply yields no entry and the UI falls back to the key.
    """
    labels: dict[str, dict[str, str]] = {}
    for dimension in load_scope_dimensions(tenant_id, reader=reader):
        key = dimension.get("key")
        raw_label = dimension.get("label")
        if not key or not isinstance(raw_label, Mapping):
            continue
        labels[str(key)] = {
            str(lang): text for lang, text in raw_label.items() if isinstance(text, str)
        }
    return labels


def _dimension_breakdown(
    expected: Mapping[tuple[str, str], Any],
    delivered: Mapping[tuple[str, str], Any],
    labels: Mapping[str, Mapping[str, str]],
) -> dict[str, dict[str, Any]]:
    """Per-dimension ``{label, expected, delivered}`` counts (union of both key sets).

    A dimension present only in MySQL still appears (``delivered: 0``) — the lagging-dimension case
    an admin most needs to see; a dimension present only in the projection also appears
    (``expected: 0``). ``delivered`` counts matched rows, consistent with the class-level figure.
    """
    dimensions: dict[str, dict[str, Any]] = {}
    for key in expected:
        dimensions.setdefault(
            key[1],
            {"label": dict(labels.get(key[1]) or {}), "expected": 0, "delivered": 0},
        )["expected"] += 1
    for key in expected:
        if key in delivered:
            dimensions[key[1]]["delivered"] += 1
    for key in delivered:
        dimensions.setdefault(
            key[1],
            {"label": dict(labels.get(key[1]) or {}), "expected": 0, "delivered": 0},
        )
    return {key: dimensions[key] for key in sorted(dimensions)}


def get_projection_status(
    tenant_id: str,
    *,
    source_provider: Any = None,
    reader: Any = None,
) -> dict[str, Any]:
    """Return the tenant's projection status payload (design §4).

    Args:
        tenant_id: The verified tenant / ``administration`` (partition key). Must be non-empty.
        source_provider: The read-only MySQL seam (``SourceProvider``). Omitted → the production
            ``DatabaseSourceProvider(DatabaseManager())`` is built lazily.
        reader: The read-only projection reader, shared for the partition query AND the
            ``config#scope`` vocabulary read. Omitted → a default ``ProjectionReader``.

    Returns:
        ``{module, as_of, record_classes: {roles, scope_grants}}``. ``scope_grants`` additionally
        carries ``dimensions``. A tenant with no source rows yields complete 0/0 in-sync classes
        (empty-is-valid) rather than an error.

    Raises:
        ValueError: ``tenant_id`` is empty (a blank tenant is a cross-tenant hazard).
    """
    if not tenant_id:
        raise ValueError(
            "tenant_id must be non-empty — a blank tenant scope is a cross-tenant hazard"
        )

    if source_provider is None:
        from database import DatabaseManager
        from services._projection_source import DatabaseSourceProvider

        source_provider = DatabaseSourceProvider(DatabaseManager())
    if reader is None:
        from services.projection_reader import ProjectionReader

        reader = ProjectionReader()

    source = source_provider.get_tenant_source(tenant_id)
    partition = reader.query_tenant(tenant_id)
    roles_delivered, grants_delivered = _delivered_partition(partition)

    if source is None:
        # Empty-is-valid: no source rows ⇒ nothing should be projected for this tenant.
        expected_roles: dict[tuple[str, str], Any] = {}
        expected_grants: dict[tuple[str, str], Any] = {}
    else:
        expected_roles = _expected_roles(source.user_tenant_roles)
        expected_grants = _expected_scope_grants(
            source.tenant, source.user_tenant_scope, tenant_id, reader=reader
        )

    scope_grants = _class_status(expected_grants, grants_delivered)
    scope_grants["dimensions"] = _dimension_breakdown(
        expected_grants,
        grants_delivered,
        _dimension_labels(tenant_id, reader=reader),
    )

    return {
        "module": _SCOPEGRANT_MODULE,
        "as_of": datetime.now(timezone.utc).isoformat(),
        "record_classes": {
            RECORD_CLASS_ROLES: _class_status(expected_roles, roles_delivered),
            RECORD_CLASS_SCOPE_GRANTS: scope_grants,
        },
    }
