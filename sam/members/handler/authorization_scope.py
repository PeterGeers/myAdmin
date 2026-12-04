"""Verified-auth edge — SCOPE resolution (code-quality-fixes-2026-12-03 task 24).

Split verbatim out of :mod:`sam.members.handler.authorization`, which re-exports every name
here, so its public surface is unchanged. Owns the capability-INDEPENDENT scope machinery:

- :class:`_ScopeGrantsReader` — the seam that reads a caller's PROJECTED ``scopegrant#``
  rows (C5);
- :func:`_gating_dimension_key` / :func:`_resolve_scope_access` — per-dimension resolution
  (s5d task 4.1), :func:`_scope_access_from_grant` (the map onto :class:`ScopeAccess`) and
  :func:`_scopes_are_all_regions` (the R5 all-regions predicate);
- :func:`_resolve_scope_access_for_admin` / :func:`_resolve_scope_access_for_schedule` —
  the two scope helpers the schedule gate (:func:`_authorize_schedule_route`, which stays on
  the facade beside the capability gates) consumes;
- the ``app``-owned provider-override accessors, which read the override slots through a
  FUNCTION-LOCAL import of ``app`` so this module has no import-time dependency on it.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Protocol

from sam.members.domain.membership_service import (
    DEFAULT_SCOPE_DIMENSION_KEY,
)
from sam.members.domain.scope_access import ScopeAccess, resolve_scope_access
from sam.members.domain.scope_dimensions import (
    WILDCARD,
    ScopeConfigProvider,
    ScopeDimension,
)
from sam.members.handler.routes import RouteSpec


class _ScopeGrantsReader(Protocol):
    """The minimal seam the edge needs to read a caller's PROJECTED scope grants (C5).

    :class:`~sam.members.repository.projection_config_reader.MembersProjectionReader`
    satisfies this by duck-typing (``get_scope_grants(tenant_id, email) -> {dim: values}``);
    a test may inject any object with the same method.
    """

    def get_scope_grants(
        self, tenant_id: str, email: str
    ) -> Mapping[str, list[str]]: ...


def _gating_dimension_key(
    tenant_id: str, provider: ScopeConfigProvider | None = None
) -> str | None:
    """The key of the dimension that gates this tenant's reads, or ``None`` if tenant-wide.

    Derived **generically** from the tenant's scope config (data, via
    :func:`_scope_config_provider`, now the projection reader): the first enabled dimension's
    ``key`` (h-dcn wires a single ``region`` dimension). A tenant with no enabled dimension
    is un-partitioned → ``None`` (the domain filter never narrows on a dimension for a
    tenant-wide caller). Nothing tenant-specific is hardcoded — h-dcn is just the first
    tenant whose projected config carries a dimension.

    ``provider`` lets the caller pass the SAME per-request reader used for the grant read so
    the tenant partition is Queried at most once per invocation (Property 5); when omitted a
    fresh provider is resolved.
    """
    if provider is None:
        provider = _scope_config_provider()
    config = provider.get_scope_config(tenant_id)
    enabled = config.enabled()
    if not enabled:
        return None
    return enabled[0].key


def _scope_access_from_grant(
    tenant_id: str, dimension: ScopeDimension, granted_values: list[str] | None
) -> ScopeAccess:
    """Map a caller's PROJECTED grant values for one dimension to a :class:`ScopeAccess` (C5).

    s5d clean break (R2.2/R8.1, design → Projection Components item 4, Property 5): scope is
    an independent axis sourced from ``user_tenant_scope`` → the projected ``scopegrant#`` row,
    NOT decoded from a role name. The projection carries the RESOLVED grant **values** for the
    dimension (``["*"]`` for all-access, a subset for scoped, or the dimension is ABSENT for
    none). This seam maps those values DIRECTLY onto a :class:`ScopeAccess` — no ``Regio_*``
    role synthesis, no ``all_wildcard`` role name, no round-trip through the role decoder:

    - ``["*"]`` (all-access, R2.4) → ``allowed_scopes=["*"]``, ``access_type="all"``,
      ``full_access=True``.
    - a non-empty subset (scoped, R2.5) → exactly that subset, normalized to the dimension's
      declared value order (unknown values dropped), ``access_type="scoped"``.
    - ABSENT (``None``) or an empty/all-unknown grant → the deny-by-default branch
      (``[]`` / ``access_type="none"``) — a ``required_for`` capability held without a
      projected grant is denied (R2.6, Property 4).
    """
    # All-access sentinel: the projected ["*"] grant is tenant-wide (R2.4).
    if granted_values is not None and list(granted_values) == [WILDCARD]:
        return ScopeAccess(
            full_access=True, allowed_scopes=[WILDCARD], access_type="all"
        )

    # Scoped: keep only the dimension's declared values, in declared order, de-duplicated
    # (R2.5). The projected grant is authoritative; an unknown value (belt-and-suspenders)
    # is simply dropped rather than trusted.
    if granted_values:
        granted = set(granted_values)
        subset = [v for v in dimension.normalized_values() if v in granted]
        if subset:
            return ScopeAccess(
                full_access=False, allowed_scopes=subset, access_type="scoped"
            )

    # Absent / empty / all-unknown grant → deny-by-default (R2.6, Property 4).
    return ScopeAccess(full_access=False, allowed_scopes=[], access_type="none")


def _resolve_scope_access(
    spec: RouteSpec,
    tenant_id: str,
    claims: Mapping[str, Any],
    *,
    config_provider: ScopeConfigProvider | None = None,
    grants_reader: _ScopeGrantsReader | None = None,
) -> dict[str, list[str]]:
    """Resolve the caller's allowed scope as a PER-DIMENSION map — the scope seam (C5).

    s5d task 4.1 (R3.3/R6.2, ODx2 Option A, design → enforcement item 3, Property 6):
    the edge no longer collapses scope onto a single gating dimension. It resolves EVERY
    enabled dimension **independently** and returns ``{dimension_key: [values]}`` — so a
    multi-dimension tenant (e.g. ``region`` AND ``age_group``) carries a grant per axis and
    the domain (task 4.2) can enforce AND-across-dimensions. Single-dimension tenants
    (h-dcn's ``region`` today) are the N=1 case — a one-entry map — behaviour unchanged.

    The edge stays **thin** — it holds no scope logic:

    1. Resolve the tenant's :class:`ScopeConfig` (data, via the per-request projection
       reader). A tenant with no enabled dimension → tenant-wide: a single
       ``{DEFAULT_SCOPE_DIMENSION_KEY: ["*"]}`` entry (the R3.2 collapse, expressed as a
       one-entry map so the domain sees a uniform shape).
    2. Read the caller's PROJECTED grants ONCE via ``get_scope_grants(tenant_id, email)``
       (task 8.1), keyed by the caller's VERIFIED ``email`` claim (verify-before-trust —
       scope is never read from a header/body or a token scope claim; there is none). The
       returned map carries ``{dimension: values}`` for every dimension the caller holds a
       grant in; a dimension ABSENT from it is the deny signal for that dimension.
    3. LOOP over ALL enabled dimensions (no ``enabled[0]`` shortcut). For each, delegate to
       :func:`_scope_access_from_grant`, which maps the projected VALUES DIRECTLY onto a
       :class:`ScopeAccess` (s5d clean break — no role decode): ``["*"]`` → ``["*"]``
       (all-access, R2.4); a subset → that subset (scoped, R2.5); ABSENT/empty → ``[]``
       (deny-by-default, R2.6, Property 4). A dimension with no grant maps to ``[]``.

    ``config_provider`` / ``grants_reader`` let the caller pass a SINGLE per-request reader for
    both the config and grant reads so the tenant partition is Queried at most once per
    invocation (Property 5); when omitted each read resolves a fresh provider.
    """
    if config_provider is None:
        config_provider = _scope_config_provider()
    if grants_reader is None:
        grants_reader = _scope_grants_reader()

    config = config_provider.get_scope_config(tenant_id)

    # A tenant with no enabled dimension → tenant-wide (the R3.2 collapse), expressed as a
    # single-entry map keyed on the default dimension so the domain sees a uniform shape.
    enabled = config.enabled()
    if not enabled:
        wildcard = list(resolve_scope_access(tenant_id, None, []).allowed_scopes)
        return {DEFAULT_SCOPE_DIMENSION_KEY: wildcard}

    # The caller's scope comes from the PROJECTED grants (C5), keyed by the verified email —
    # read ONCE, then consumed per dimension below (one Query per partition, Property 5).
    email = claims.get("email")
    grants = grants_reader.get_scope_grants(tenant_id, str(email) if email else "")

    # LOOP over ALL enabled dimensions (drop the enabled[0] shortcut). Each dimension is
    # resolved independently; a dimension with no grant maps to [] (deny for that dimension).
    allowed: dict[str, list[str]] = {}
    for dimension in enabled:
        granted_values = grants.get(dimension.key)
        granted_list = list(granted_values) if granted_values is not None else None
        access = _scope_access_from_grant(tenant_id, dimension, granted_list)
        allowed[dimension.key] = list(access.allowed_scopes)
    return allowed


def _scopes_are_all_regions(allowed_scopes: Mapping[str, list[str]]) -> bool:
    """True when the caller's resolved scope is the ``["*"]`` all-regions grant on EVERY axis.

    The R5 schedule gate requires TENANT-WIDE member scope: a scheduled run is unattended, so
    it must never replay a partial regional slice. The resolved ``allowed_scopes`` is the
    per-dimension map :func:`_resolve_scope_access` builds (``{dimension: [values]}``). This is
    all-regions when EVERY enabled dimension maps to exactly the ``[WILDCARD]`` sentinel — a
    subset (``["Oost"]``) or an empty/deny (``[]``) on ANY dimension fails. An un-partitioned
    tenant collapses to a single ``{DEFAULT: ["*"]}`` entry (tenant-wide by construction), which
    passes. An empty map (no scope resolved) is NOT all-regions (fail-closed).
    """
    if not allowed_scopes:
        return False
    return all(list(values) == [WILDCARD] for values in allowed_scopes.values())


def _resolve_scope_access_for_admin(
    tenant_id: str, *, config_provider: ScopeConfigProvider | None = None
) -> dict[str, list[str]]:
    """The tenant-wide (all-regions) scope map an admin schedule caller operates under.

    An admin is tenant-wide by definition (R5), so every enabled dimension is the ``[WILDCARD]``
    grant; an un-partitioned tenant collapses to ``{DEFAULT: ["*"]}``. Built from the tenant's
    scope config so the shape matches :func:`_resolve_scope_access` (the domain sees a uniform
    per-dimension map) without reading the caller's projected grants (admin needs none).
    """
    if config_provider is None:
        config_provider = _scope_config_provider()
    config = config_provider.get_scope_config(tenant_id)
    enabled = config.enabled()
    if not enabled:
        return {DEFAULT_SCOPE_DIMENSION_KEY: [WILDCARD]}
    return {dimension.key: [WILDCARD] for dimension in enabled}


def _resolve_scope_access_for_schedule(
    tenant_id: str,
    claims: Mapping[str, Any],
    *,
    config_provider: ScopeConfigProvider | None = None,
    grants_reader: _ScopeGrantsReader | None = None,
) -> dict[str, list[str]]:
    """Resolve a members:write schedule caller's per-dimension scope from the PROJECTED grants.

    A thin wrapper around the same :func:`_scope_access_from_grant` machinery
    :func:`_resolve_scope_access` uses, but it does NOT take a :class:`RouteSpec` — the schedule
    gate resolves scope for the combined decision in :func:`_authorize_schedule_route`. Returns
    ``{dimension: [values]}``; the caller checks whether every dimension is the ``["*"]`` grant.
    """
    if config_provider is None:
        config_provider = _scope_config_provider()
    if grants_reader is None:
        grants_reader = _scope_grants_reader()

    config = config_provider.get_scope_config(tenant_id)
    enabled = config.enabled()
    if not enabled:
        # Un-partitioned tenant → tenant-wide by construction (the R3.2 collapse).
        wildcard = list(resolve_scope_access(tenant_id, None, []).allowed_scopes)
        return {DEFAULT_SCOPE_DIMENSION_KEY: wildcard}

    email = claims.get("email")
    grants = grants_reader.get_scope_grants(tenant_id, str(email) if email else "")
    allowed: dict[str, list[str]] = {}
    for dimension in enabled:
        granted_values = grants.get(dimension.key)
        granted_list = list(granted_values) if granted_values is not None else None
        access = _scope_access_from_grant(tenant_id, dimension, granted_list)
        allowed[dimension.key] = list(access.allowed_scopes)
    return allowed


# ── Test-seam resolution (code-quality-fixes-2026-11-12 task 5) ──────────────────────────
#
# The override slots stay on `app` (the documented seam every test + the parity harness uses).
# These thin accessors read them through a FUNCTION-LOCAL import of `app` so this module has no
# import-time dependency on it (avoids a cycle); at call time `app` is fully initialised.


def _config_provider_override() -> ScopeConfigProvider | None:
    """The scope-config provider override installed on the `app` module (or None)."""
    from . import app as _app

    return _app._SCOPE_CONFIG_PROVIDER_OVERRIDE


def _grants_reader_override() -> _ScopeGrantsReader | None:
    """The scope-grant reader override installed on the `app` module (or None)."""
    from . import app as _app

    return _app._SCOPE_GRANTS_READER_OVERRIDE


def _scope_config_provider() -> ScopeConfigProvider:
    """The active scope-config provider (resolved by `app`, which owns the override seam)."""
    from . import app as _app

    return _app._scope_config_provider()


def _scope_grants_reader() -> _ScopeGrantsReader:
    """The active scope-grant reader (resolved by `app`, which owns the override seam)."""
    from . import app as _app

    return _app._scope_grants_reader()
