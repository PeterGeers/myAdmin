"""Members Lambda edge — the projection-backed PROVIDER ADAPTERS (task 24).

Split verbatim out of :mod:`sam.members.handler.app` (the composition root), which imports
every name here, so ``app``'s public surface is unchanged
(code-quality-fixes-2026-12-03 task 24).

Each adapter is a STABLE INDIRECTION the ``MembershipService`` singleton captures ONCE, while
every call delegates to a FRESH
:class:`~sam.members.repository.projection_config_reader.MembersProjectionReader` (or the test
override) — so a re-projected ``config#*`` row is reflected on the next request without
rebuilding the service (per-invocation freshness, R5).

TEST SEAM — IMPORTANT. The ``*_OVERRIDE`` slots and ``_new_projection_reader`` STAY on ``app``
(``app._SCOPE_CONFIG_PROVIDER_OVERRIDE`` et al. — the documented seam ``sam/tests/conftest.py``
and the parity harness rebind), and the two ``_scope_*`` resolvers live here but read those
slots. Every lookup therefore goes through :func:`_app` at CALL time, so a monkeypatched ``app``
attribute wins over anything captured at import.
"""

from __future__ import annotations

from typing import Any

from sam.members.domain.config_status import ConfigStatusProvider
from sam.members.domain.default_page_size import DefaultPageSizeProvider
from sam.members.domain.field_resolver import TenantOverlay, TenantOverlayProvider
from sam.members.domain.mail_config import MailConfigProvider
from sam.members.domain.mail_gate import MailGateProvider
from sam.members.domain.scope_dimensions import ScopeConfigProvider
from sam.members.handler.authorization_scope import _ScopeGrantsReader


def _app():
    """The ``app`` module, late-bound so this child never creates an import cycle.

    ``app`` owns the ``*_OVERRIDE`` slots and ``_new_projection_reader`` (the seam the tests
    rebind); resolving them through this accessor at CALL time is what keeps the split
    behaviour-preserving for ``app._SCOPE_CONFIG_PROVIDER_OVERRIDE = ...`` style monkeypatching.
    """
    from . import app as _app_module

    return _app_module


def _scope_config_provider() -> ScopeConfigProvider:
    """The active :class:`ScopeConfigProvider` for this request (override, else fresh reader).

    Returns the test override when one is installed; otherwise a fresh projection reader so
    the scope config reflects the current projection (never a stale warm-container cache).
    """
    if _app()._SCOPE_CONFIG_PROVIDER_OVERRIDE is not None:
        return _app()._SCOPE_CONFIG_PROVIDER_OVERRIDE
    return _app()._new_projection_reader()


def _scope_grants_reader() -> _ScopeGrantsReader:
    """The active scope-GRANT reader for this request (override, else fresh reader).

    Returns the test override when one is installed; otherwise a fresh projection reader.
    Production callers pass a single per-request reader (see :func:`_authenticate_and_authorize`)
    so the tenant partition is Queried at most once per invocation (Property 5).
    """
    if _app()._SCOPE_GRANTS_READER_OVERRIDE is not None:
        return _app()._SCOPE_GRANTS_READER_OVERRIDE
    return _app()._new_projection_reader()


class _ProjectionOverlayProvider:
    """A thin :class:`TenantOverlayProvider` indirection over a per-call fresh reader (C6).

    The :class:`MembershipService` is a lazy module-level singleton that builds its
    :class:`FieldResolver` **once** from an overlay provider. To avoid staleness without
    rebuilding the service per request (which would touch the domain / the existing tests'
    injection seam), the service's overlay provider is this stable indirection: every
    ``get_overlay`` call delegates to a FRESH :class:`MembersProjectionReader` (or the test
    override), so the resolved field config always reflects the current projection while the
    domain and the service singleton stay UNCHANGED.
    """

    def get_overlay(self, tenant_id: str) -> TenantOverlay:
        if _app()._OVERLAY_PROVIDER_OVERRIDE is not None:
            return _app()._OVERLAY_PROVIDER_OVERRIDE.get_overlay(tenant_id)
        return _app()._new_projection_reader().get_overlay(tenant_id)


#: The overlay provider handed to the domain service — a stable indirection that reads a
#: fresh projection each call (see :class:`_ProjectionOverlayProvider`).
_OVERLAY_PROVIDER: TenantOverlayProvider = _ProjectionOverlayProvider()


class _ProjectionScopeConfigProvider:
    """A thin :class:`ScopeConfigProvider` indirection over a per-call fresh reader (S5j / C6).

    EXACTLY mirrors :class:`_ProjectionOverlayProvider`. The :class:`MembershipService` captures
    its providers once at cold start; the service's field resolver needs the tenant's scope
    config so a scope-dimension-backed overlay ``enum`` (h-dcn ``region``) can source its
    dropdown ``choices`` from ``scope_dimensions.values`` (design D1a). Delegating each
    ``get_scope_config`` to a FRESH :class:`MembersProjectionReader` (or the test override)
    keeps the choices in step with the current projection without rebuilding the service, and
    honours the same ``_SCOPE_CONFIG_PROVIDER_OVERRIDE`` seam the read path already uses.
    """

    def get_scope_config(self, tenant_id: str):
        return _app()._scope_config_provider().get_scope_config(tenant_id)


#: The scope-config provider handed to the domain service — a stable indirection that reads a
#: fresh projection each call (see :class:`_ProjectionScopeConfigProvider`). Without this the
#: service's `_scope_vocab` is empty and a scope-dimension enum with no inline choices (region)
#: is rejected → field-config 502. (This was the missing wiring in the first s5j deploy.)
_SCOPE_CONFIG_PROVIDER_FOR_SERVICE: ScopeConfigProvider = (
    _ProjectionScopeConfigProvider()
)


class _ProjectionMailGateProvider:
    """A thin :class:`MailGateProvider` indirection over a per-call fresh reader (§6.3).

    pivot-output-actions R0/R1 task 1.3 — the mail-enabled gate seam wired at the module edge,
    EXACTLY mirroring :class:`_ProjectionOverlayProvider`. The :class:`MembershipService`
    is a lazy module-level singleton that captures its providers once; to reflect a
    re-projected ``config#mail`` edit (the tenant-admin module flips the flag, it re-projects)
    without rebuilding the service per request, its mail-gate provider is this stable
    indirection: every ``is_mail_enabled`` call delegates to a FRESH
    :class:`MembersProjectionReader` (or the test override), so the field-config endpoint's
    ``mail_enabled`` always reflects the current projection while the domain and the service
    singleton stay UNCHANGED. Fail-closed is owned by the reader (missing row → ``False``, R0).
    """

    def is_mail_enabled(self, tenant_id: str) -> bool:
        if _app()._MAIL_GATE_PROVIDER_OVERRIDE is not None:
            return _app()._MAIL_GATE_PROVIDER_OVERRIDE.is_mail_enabled(tenant_id)
        return _app()._new_projection_reader().is_mail_enabled(tenant_id)


#: The mail-gate provider handed to the domain service — a stable indirection that reads a
#: fresh projection each call (see :class:`_ProjectionMailGateProvider`).
_MAIL_GATE_PROVIDER: MailGateProvider = _ProjectionMailGateProvider()


class _ProjectionMailConfigProvider:
    """A thin :class:`MailConfigProvider` indirection over a per-call fresh reader.

    spec 02 task 7.1 fix — the mail-config (authoring read) seam wired at the module edge,
    EXACTLY mirroring :class:`_ProjectionMailGateProvider`. The :class:`MembershipService` is a
    lazy module-level singleton that captures its providers once; to reflect a freshly
    re-projected ``config#mail`` edit (a tenant saves through the typed Mail function, the SAM
    write updates the row) without rebuilding the service per request, its mail-config provider
    is this stable indirection: every ``get_mail_config`` call delegates to a FRESH
    :class:`MembersProjectionReader` (or the test override), so the field-config endpoint's
    ``mail_config`` always reflects the current projection while the domain and the service
    singleton stay UNCHANGED. Empty-is-valid / fail-closed is owned by the reader (missing row →
    the safe minimal body).
    """

    def get_mail_config(self, tenant_id: str) -> dict:
        if _app()._MAIL_CONFIG_PROVIDER_OVERRIDE is not None:
            return dict(
                _app()._MAIL_CONFIG_PROVIDER_OVERRIDE.get_mail_config(tenant_id)
            )
        return _app()._new_projection_reader().get_mail_config(tenant_id)


#: The mail-config provider handed to the domain service — a stable indirection that reads a
#: fresh projection each call (see :class:`_ProjectionMailConfigProvider`).
_MAIL_CONFIG_PROVIDER: MailConfigProvider = _ProjectionMailConfigProvider()


class _ProjectionConsentNoticeProvider:
    """A thin consent-notice provider indirection over a per-call fresh reader.

    Round 3 (bugfix-published-form-submit, WIRING): ``_get_membership_service`` previously built
    the service WITHOUT a ``consent_notice_provider``, so the empty static default was used in
    production and publish, the public field-config GET and the submit consent stamp all saw no
    notice. EXACTLY mirrors :class:`_ProjectionMailConfigProvider`: every call delegates to a
    FRESH :class:`MembersProjectionReader` (or the test override) so a re-projected
    ``config#mail`` ``consent_notice`` is reflected without rebuilding the service singleton.
    Empty-is-valid (no notice → ``None``) is owned by the reader. ``_new_projection_reader`` is
    looked up by module global at call time.
    """

    def _source(self) -> Any:
        if _app()._CONSENT_NOTICE_PROVIDER_OVERRIDE is not None:
            return _app()._CONSENT_NOTICE_PROVIDER_OVERRIDE
        return _app()._new_projection_reader()

    def get_consent_notice_version(self, tenant_id: str) -> str | None:
        return self._source().get_consent_notice_version(tenant_id)

    def get_consent_notice(self, tenant_id: str) -> dict | None:
        return self._source().get_consent_notice(tenant_id)


#: The consent-notice provider handed to the domain service — a stable indirection that reads a
#: fresh projection each call (see :class:`_ProjectionConsentNoticeProvider`).
_CONSENT_NOTICE_PROVIDER = _ProjectionConsentNoticeProvider()


class _ProjectionConfigStatusProvider:
    """A thin :class:`ConfigStatusProvider` indirection over a per-call fresh reader.

    Phase 0 step 3 — the config delivered/loaded status seam wired at the module edge, EXACTLY
    mirroring :class:`_ProjectionMailGateProvider`. The :class:`MembershipService` is a lazy
    module-level singleton that captures its providers once; to reflect a freshly re-projected
    ``config#*`` edit without rebuilding the service per request, its config-status provider is
    this stable indirection: every ``get_config_status`` call delegates to a FRESH
    :class:`MembersProjectionReader` (or the test override), so the field-config endpoint's
    ``config_status`` always reflects the current projection while the domain and the service
    singleton stay UNCHANGED. Empty-is-valid is owned by the reader (missing row → ``None``).
    """

    def get_config_status(self, tenant_id: str) -> dict:
        if _app()._CONFIG_STATUS_PROVIDER_OVERRIDE is not None:
            return dict(
                _app()._CONFIG_STATUS_PROVIDER_OVERRIDE.get_config_status(tenant_id)
            )
        return _app()._new_projection_reader().get_config_status(tenant_id)


#: The config-status provider handed to the domain service — a stable indirection that reads a
#: fresh projection each call (see :class:`_ProjectionConfigStatusProvider`).
_CONFIG_STATUS_PROVIDER: ConfigStatusProvider = _ProjectionConfigStatusProvider()


class _ProjectionDefaultPageSizeProvider:
    """A thin :class:`DefaultPageSizeProvider` indirection over a per-call fresh reader.

    Phase 2 step (a) — the default-page-size seam wired at the module edge, EXACTLY mirroring
    :class:`_ProjectionConfigStatusProvider`. The :class:`MembershipService` is a lazy
    module-level singleton that captures its providers once; to reflect a freshly re-projected
    ``config#fields`` edit (the tenant re-authors ``members.default_page_size``, it
    re-projects) without rebuilding the service per request, its default-page-size provider is
    this stable indirection: every ``get_default_page_size`` call delegates to a FRESH
    :class:`MembersProjectionReader` (or the test override), so the field-config endpoint's
    ``default_page_size`` always reflects the current projection while the domain and the
    service singleton stay UNCHANGED. Empty-is-valid is owned by the reader (missing row /
    unset / non-positive → ``None``, R2.4).
    """

    def get_default_page_size(self, tenant_id: str) -> int | None:
        if _app()._DEFAULT_PAGE_SIZE_PROVIDER_OVERRIDE is not None:
            return _app()._DEFAULT_PAGE_SIZE_PROVIDER_OVERRIDE.get_default_page_size(
                tenant_id
            )
        return _app()._new_projection_reader().get_default_page_size(tenant_id)


class _ProjectionFormSlugProvider:
    """A thin form-slug / public-prefix read indirection over a per-call fresh reader.

    slug-prefix SAM-owned — the form-slug + public-prefix read seam wired at the module edge,
    mirroring :class:`_ProjectionDefaultPageSizeProvider`. The :class:`MembershipService` is a lazy
    module-level singleton; to reflect a freshly re-projected ``config#fields`` edit (the admin
    authors the form slug or the public prefix via the SAM Change-Ops, the row re-projects) without
    rebuilding the service per request, its form-slug provider is this stable indirection: every
    ``get_form_slug`` / ``get_public_prefix`` call delegates to a FRESH
    :class:`MembersProjectionReader` (both read the ``config#fields`` row), so the field-config
    endpoint's ``slug`` + ``public_prefix`` always reflect the current projection while the service
    singleton stays UNCHANGED. Honours the overlay test override seam (a test injecting a
    ``MembersProjectionReader`` over a fake table drives both reads without an AWS round-trip).
    Empty-is-valid is owned by the reader (missing row / absent attr → ``None``).
    """

    def get_form_slug(self, tenant_id: str):
        if _app()._OVERLAY_PROVIDER_OVERRIDE is not None and hasattr(
            _app()._OVERLAY_PROVIDER_OVERRIDE, "get_form_slug"
        ):
            return _app()._OVERLAY_PROVIDER_OVERRIDE.get_form_slug(tenant_id)
        return _app()._new_projection_reader().get_form_slug(tenant_id)

    def get_public_prefix(self, tenant_id: str):
        if _app()._OVERLAY_PROVIDER_OVERRIDE is not None and hasattr(
            _app()._OVERLAY_PROVIDER_OVERRIDE, "get_public_prefix"
        ):
            return _app()._OVERLAY_PROVIDER_OVERRIDE.get_public_prefix(tenant_id)
        return _app()._new_projection_reader().get_public_prefix(tenant_id)

    def get_published_state(self, tenant_id: str):
        if _app()._OVERLAY_PROVIDER_OVERRIDE is not None and hasattr(
            _app()._OVERLAY_PROVIDER_OVERRIDE, "get_published_state"
        ):
            return _app()._OVERLAY_PROVIDER_OVERRIDE.get_published_state(tenant_id)
        return _app()._new_projection_reader().get_published_state(tenant_id)


#: The form-slug / public-prefix provider handed to the domain service — a stable indirection that
#: reads a fresh projection each call (see :class:`_ProjectionFormSlugProvider`).
_FORM_SLUG_PROVIDER = _ProjectionFormSlugProvider()


class _ProjectionMembershipFeesProvider:
    """A thin fee-catalog read indirection over a per-call fresh reader (spec 50, R12.11).

    The :class:`MembershipService` is a lazy module-level singleton; the derived ``membership_fee``
    calculated field needs the tenant's ``config#membership_fees`` catalog. To reflect a freshly
    re-projected catalog edit without rebuilding the service per request, this stable indirection
    delegates each ``get_membership_fees`` call to a FRESH :class:`MembersProjectionReader` (one
    partition Query, cached within that one reader for the whole member loop). Honours the overlay
    test override seam. Empty-is-valid is owned by the reader (missing row → ``{}``).
    """

    def get_membership_fees(self, tenant_id: str):
        if _app()._OVERLAY_PROVIDER_OVERRIDE is not None and hasattr(
            _app()._OVERLAY_PROVIDER_OVERRIDE, "get_membership_fees"
        ):
            return _app()._OVERLAY_PROVIDER_OVERRIDE.get_membership_fees(tenant_id)
        return _app()._new_projection_reader().get_membership_fees(tenant_id)


#: The fee-catalog provider handed to the domain service — a stable indirection that reads a fresh
#: projection each call (see :class:`_ProjectionMembershipFeesProvider`).
_MEMBERSHIP_FEES_PROVIDER = _ProjectionMembershipFeesProvider()

#: The default-page-size provider handed to the domain service — a stable indirection that
#: reads a fresh projection each call (see :class:`_ProjectionDefaultPageSizeProvider`).
_DEFAULT_PAGE_SIZE_PROVIDER: DefaultPageSizeProvider = (
    _ProjectionDefaultPageSizeProvider()
)
