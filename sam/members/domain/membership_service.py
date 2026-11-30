"""
S5 Task 3.2 — the generic membership engine's **READ surface** (design C2, R1.2/R3.1/R3.3).

This is the storage-agnostic, tenant-agnostic domain service the handler edge delegates the
READ routes to (design C1 read routes → C2 → C6). It owns the **read behaviour** the thin
handler must not: it asks the injected :class:`~sam.members.repository.members_repository.
MembersRepository` for the tenant's records (every repository call is keyed by ``tenant_id``
— structural isolation, Property 1) and then applies **domain-layer scope filtering** by the
caller's ``allowed_scopes`` (design C4, Property 4). It never contains an ``if tenant == ...``
and never touches DynamoDB or HTTP; it is a pure orchestration of repository reads + the
scope/ownership rules.

Read behaviour (design C2 read surface / migration-plan Step 3):

- :meth:`MembershipService.list_members` — the tenant's members, narrowed by scope.
- :meth:`MembershipService.export_members` — same as list (scope-narrowed); the export
  projection shape.
- :meth:`MembershipService.get_member` — a single member, scope-enforced, with a
  **self-service** path so a member may read their OWN record even without a broad scope.
- :meth:`MembershipService.list_memberships` / :meth:`MembershipService.get_membership` —
  a member's memberships, scope-checked via the parent member.
- :meth:`MembershipService.get_member_payments` — a member's payments, scope-checked via the
  parent member.

**Scope filtering (design C4, Property 4/6).** ``allowed_scopes`` is a PER-DIMENSION map
``{dimension_key: [values]}`` (s5d ODx2 Option A) the handler edge resolves over EVERY
enabled dimension. A member is visible only if it passes EVERY dimension (AND) — for each
``(dimension_key, values)`` entry, evaluated against the member's OWN field for that
dimension:

- ``values == ["*"]`` (:data:`~sam.members.domain.scope_dimensions.WILDCARD`) → passes that
  dimension (tenant-wide for that axis).
- a non-empty **subset** → passes that dimension only when the member's canonical value for
  the dimension's field intersects the subset (a scoped user stays inside their tenant,
  narrowed to their values).
- ``values == []`` → **fails** that dimension (the scope-deny default, Property 4).

An EMPTY map ``{}`` is deny (see nothing). Single-dimension tenants (h-dcn ``region``) are
the N=1 case — one map entry — so behaviour is unchanged; there is no special-casing of one
vs many dimensions. A denied read is a scope miss: a list returns empty, a single fetch the
edge maps to a 404-style "no such member for you", never a cross-scope leak.

**Self-service (design C1 / routes ``self_service``).** ``get_member``/membership/payment
reads accept a ``requester_sub`` + ``self_service`` flag: a member may read their OWN record
(matched on the record's identity — a cognito ``sub`` stored on the record, else the
``member_id``, else the personal contact/email) even when their scope would otherwise deny
it. Self-service NEVER widens access to other members — ownership is matched per-record.

Layering (``sam-module-architecture.md``): SAM-plane **domain** code. It depends on the
repository **Protocol** (dependency-inversion), so tests inject an in-memory fake and the
service never learns where the data lives.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sam.members.domain._membership_analytics import AnalyticsSetsMixin
from sam.members.domain._membership_catalog import CatalogMixin
from sam.members.domain._membership_errors import (
    DEFAULT_SCOPE_DIMENSION_KEY,
    MEMBERSHIP_STATUS_FIELD_KEY,
    MEMBERSHIP_TYPE_FIELD_KEY,
    AnalyticsSetConflict,
    AnalyticsSetNotFound,
    MemberNotFound,
    MembershipTypeConflict,
    MembershipTypeNotFound,
    MemberValidationError,
    ScheduleNotFound,
    ScopeDenied,
)
from sam.members.domain._membership_reads import ReadsMixin
from sam.members.domain._membership_schedules import SchedulesMixin
from sam.members.domain._membership_writes import WritesMixin
from sam.members.domain.config_status import (
    ConfigStatusProvider,
    StaticConfigStatusProvider,
)
from sam.members.domain.consent_notice import (
    ConsentNoticeProvider,
    StaticConsentNoticeProvider,
)
from sam.members.domain.default_page_size import (
    DefaultPageSizeProvider,
    StaticDefaultPageSizeProvider,
)
from sam.members.domain.field_resolver import (
    FieldResolver,
    StaticOverlayProvider,
    TenantOverlayProvider,
)
from sam.members.domain.mail_config import (
    MailConfigProvider,
    StaticMailConfigProvider,
)
from sam.members.domain.mail_gate import (
    MailGateProvider,
    StaticMailGateProvider,
)
from sam.members.domain.scope_dimensions import (
    ScopeConfigProvider,
)
from sam.members.domain.tenant_hooks import TenantHookRegistry
from sam.members.repository.members_repository import (
    MembersRepository,
)

if TYPE_CHECKING:  # type-only — keeps the domain import-light (no boto3 at import)
    from sam.members.repository.scheduler_api import SchedulerApiPort

__all__ = [
    "DEFAULT_SCOPE_DIMENSION_KEY",
    "MEMBERSHIP_STATUS_FIELD_KEY",
    "MEMBERSHIP_TYPE_FIELD_KEY",
    "AnalyticsSetConflict",
    "AnalyticsSetNotFound",
    "MemberNotFound",
    "MemberValidationError",
    "MembershipService",
    "MembershipTypeConflict",
    "MembershipTypeNotFound",
    "ScheduleNotFound",
    "ScopeDenied",
]


class MembershipService(
    ReadsMixin,
    WritesMixin,
    CatalogMixin,
    AnalyticsSetsMixin,
    SchedulesMixin,
):
    """The generic membership engine — READ surface (design C2).

    Storage-agnostic + tenant-agnostic. Holds a :class:`MembersRepository` (injected), and
    for every read: (1) asks the repository for the tenant's data (keyed by ``tenant_id`` —
    Property 1), then (2) applies domain-layer scope filtering by ``allowed_scopes`` (design
    C4, Property 4) and, for single-record reads, the self-service ownership rule.

    Status is a plain tenant-driven field: a status change is an ordinary member edit (no
    transition graph, guards, or state machine). The generic core has no ``if tenant == ...``
    — every difference is config, a declarative rule, or a registered hook; Property 5.

    Args:
        repository: The tenant-scoped persistence contract (the only DynamoDB touch-point).
        overlay_provider: Supplies each tenant's variable field overlay, resolved by
            ``tenant_id`` (design C3). Injected so the service stays storage-agnostic and
            tenant-agnostic — it builds a :class:`FieldResolver` over whatever provider is
            handed in. Defaults to an empty :class:`StaticOverlayProvider` (every tenant
            resolves to exactly the fixed base — the fail-safe, empty-by-default overlay).
        tenant_hooks: The unified :class:`~sam.members.domain.tenant_hooks.TenantHookRegistry`
            (design C5, the named extension points). When supplied, the WRITE path resolves
            ``validate_member`` through it. Defaults to an empty registry (task 5.1 populates
            h-dcn's hook); an unregistered tenant resolves to the safe generic default.
        mail_gate_provider: Supplies each tenant's mail-enabled gate flag (pivot-output-
            actions R0/R1, design §6.3), resolved by ``tenant_id``. ``get_field_config``
            surfaces it as ``mail_enabled`` so the SPA offers the mail output actions
            (R1–R5) only when the tenant is cleared to send. Defaults to the empty,
            FAIL-CLOSED :class:`~sam.members.domain.mail_gate.StaticMailGateProvider` (every
            tenant resolves to ``False`` — mail not offered until the flag is projected).
        default_page_size_provider: Supplies each tenant's default rows-per-page (Phase 2
            step (a), R2.1), resolved by ``tenant_id``. ``get_field_config`` surfaces it as
            ``default_page_size`` so the SPA resolves pagination as
            ``userPreference ?? default_page_size ?? platformDefault``. Defaults to the empty
            :class:`~sam.members.domain.default_page_size.StaticDefaultPageSizeProvider`
            (every tenant resolves to ``None`` — the SPA falls back to the platform default).
        consent_notice_provider: Supplies each tenant's CURRENT consent-notice version
            (Member Application Form D26/R12.1a/R12.1c, task 2.6), resolved by ``tenant_id``.
            :meth:`create_application` stamps THIS server-resolved version onto the application
            record's ``consent`` block (never the client-supplied ``notice_version``), so a
            later notice revision never retroactively changes an existing record (R12.1a).
            Defaults to the empty
            :class:`~sam.members.domain.consent_notice.StaticConsentNoticeProvider` (every
            tenant resolves to ``None`` — no versioned notice to pin; the applicant's affirmative
            consent is still required and recorded).
        scheduler_port: The EventBridge-Scheduler management port the schedule CRUD surface
            (:class:`~sam.members.domain._membership_schedules.SchedulesMixin`) uses to
            materialize / update / delete the ONE EventBridge schedule behind each stored
            ``schedule#<id>`` record (R5, task 5.3). Storage-agnostic — only the
            :class:`~sam.members.repository.scheduler_api.SchedulerApiPort` shape is depended
            on; the production boto3 impl is injected at the edge, a fake in tests. Defaults to
            ``None`` (no EventBridge wiring — the schedule CRUD persists records only), so a
            pure-domain unit test need not supply one.
    """

    def __init__(
        self,
        repository: MembersRepository,
        overlay_provider: TenantOverlayProvider | None = None,
        tenant_hooks: TenantHookRegistry | None = None,
        scope_config_provider: ScopeConfigProvider | None = None,
        mail_gate_provider: MailGateProvider | None = None,
        mail_config_provider: MailConfigProvider | None = None,
        config_status_provider: ConfigStatusProvider | None = None,
        default_page_size_provider: DefaultPageSizeProvider | None = None,
        consent_notice_provider: ConsentNoticeProvider | None = None,
        form_slug_provider: object | None = None,
        membership_fees_provider: object | None = None,
        scheduler_port: SchedulerApiPort | None = None,
    ):
        self._repo = repository
        # The EventBridge-Scheduler management port the SchedulesMixin uses to materialize /
        # update / delete the ONE EventBridge schedule behind each schedule#<id> record (R5,
        # task 5.3). Storage-agnostic — the service depends only on the SchedulerApiPort shape,
        # never on boto3 / EventBridge. The production boto3 impl
        # (repository.scheduler_api.EventBridgeSchedulerApi) is injected at the edge
        # (handler.app._get_membership_service); a fake in tests. Defaults to None, which means
        # "no EventBridge wiring" — the schedule CRUD then persists records only (preserving the
        # pure-domain / pre-5.3 behaviour), so a unit test of the CRUD need not supply one.
        self._scheduler: SchedulerApiPort | None = scheduler_port
        # The fee-catalog read seam (spec 50 - memberships, R12.11): supplies the tenant's
        # `config#membership_fees` catalog to the derived `membership_fee` calculated field. Any
        # object exposing `get_membership_fees(tenant_id) -> Mapping` — in production the
        # `_ProjectionMembershipFeesProvider` fresh-reader indirection, a fake in tests. None →
        # the fee field is simply not shown (the service stays usable without it).
        self._membership_fees_provider = membership_fees_provider
        self._overlay_provider = (
            overlay_provider
            if overlay_provider is not None
            else StaticOverlayProvider()
        )
        # The RAW overlay read (spec 11 bugfix): the authoring editors LOAD the exact
        # `config#fields` body they PUT back, from the SAME SAM row (`get_raw_fields_overlay`),
        # so a save is loss-free (GET/PUT symmetric on one table). Only the production reader
        # exposes it; a provider without the method (e.g. StaticOverlayProvider in tests) yields
        # an empty overlay via the duck-typed guard in `get_field_config`.
        self._field_resolver = FieldResolver(self._overlay_provider)
        # S5j (design D1a): the scope-config provider supplies the tenant's ScopeConfig, from
        # which get_field_config / the write validator derive a {dimension.field: values} map so
        # a scope-dimension-backed overlay enum (h-dcn `region`) sources its dropdown choices
        # from `scope_dimensions.values` (single source of truth). Optional — a service built
        # without it resolves exactly as before (no scope-sourced choices).
        self._scope_config_provider: ScopeConfigProvider | None = scope_config_provider
        # The mail-enabled gate seam (pivot-output-actions R0/R1 task 1.3, design §6.3).
        # Mirrors the scope provider injection: the service depends only on the
        # MailGateProvider Protocol, never on where the per-tenant flag lives. Defaults to the
        # empty, FAIL-CLOSED StaticMailGateProvider — a service built without a provider
        # reports mail-enabled=False for every tenant (the mail output actions are not offered
        # until the flag is explicitly projected), matching the reader's fail-closed behavior.
        self._mail_gate_provider: MailGateProvider = (
            mail_gate_provider
            if mail_gate_provider is not None
            else StaticMailGateProvider()
        )
        # The mail-config seam (spec 02 task 7.1 fix — the typed Mail authoring read). Mirrors
        # the mail-gate injection: the service depends only on the MailConfigProvider Protocol,
        # never on where the per-tenant config#mail body lives. get_field_config surfaces its
        # result as `mail_config` so the typed Mail function loads its initial values from the
        # AUTHORITATIVE SAM source (the config#mail row) rather than the retired MySQL
        # members.* params — reading the authoring form from MySQL is the wrong source (a saved
        # `mail_reply_to_default`, SAM-only net-new, would read back blank). Defaults to the
        # empty, FAIL-CLOSED StaticMailConfigProvider — a service built without a provider
        # reports the fail-closed minimal body (not-enabled, noreply, no optional attrs) for
        # every tenant, matching the reader's empty-is-valid behaviour. `mail_enabled` keeps its
        # own MailGateProvider for the pivot gate (a separate consumer); both read config#mail.
        self._mail_config_provider: MailConfigProvider = (
            mail_config_provider
            if mail_config_provider is not None
            else StaticMailConfigProvider()
        )
        # The config delivered/loaded status seam (Phase 0 step 3, impact-analysis §2 / risk
        # #6). Mirrors the mail-gate injection: the service depends only on the
        # ConfigStatusProvider Protocol, never on where the projection lives. Defaults to the
        # empty StaticConfigStatusProvider — a service built without a provider reports every
        # config id as "not yet delivered" (all-None), matching the reader's empty-is-valid
        # behaviour. get_field_config surfaces it as `config_status` so the authoring UI can
        # show whether an edit has been projected (delivered) and is what the module reads.
        self._config_status_provider: ConfigStatusProvider = (
            config_status_provider
            if config_status_provider is not None
            else StaticConfigStatusProvider()
        )
        # The default-page-size seam (Phase 2 step (a) — the former `view_contexts.page_size`
        # re-home, R2.1). Mirrors the mail-gate provider injection: the service depends only on
        # the DefaultPageSizeProvider Protocol, never on where the scalar lives. Defaults to the
        # empty StaticDefaultPageSizeProvider — a service built without a provider reports `None`
        # for every tenant (the SPA then falls back to the per-user preference and finally the
        # platform default), matching the reader's empty-is-valid behaviour. After Phase 2
        # step (c) `default_page_size` is the sole pagination home get_field_config serves — the
        # `view_contexts` array it rode alongside has been removed.
        self._default_page_size_provider: DefaultPageSizeProvider = (
            default_page_size_provider
            if default_page_size_provider is not None
            else StaticDefaultPageSizeProvider()
        )
        # The consent-notice seam (Member Application Form D26/R12.1a/R12.1c, task 2.6). Mirrors
        # the mail-gate provider injection: the service depends only on the ConsentNoticeProvider
        # Protocol, never on where the per-tenant versioned notice lives. `create_application`
        # resolves the tenant's CURRENT notice version through it to stamp the consent record
        # SERVER-SIDE (never the client-supplied notice_version, R12.1a). Defaults to the empty
        # StaticConsentNoticeProvider — a service built without a provider resolves every tenant to
        # `None` (no versioned notice to pin), matching the reader's empty-is-valid behaviour; the
        # applicant's affirmative consent is still required and recorded regardless (R12.1c).
        self._consent_notice_provider: ConsentNoticeProvider = (
            consent_notice_provider
            if consent_notice_provider is not None
            else StaticConsentNoticeProvider()
        )
        # The form-slug / public-prefix read seam (slug-prefix SAM-owned). Duck-typed (no new
        # Protocol): any object exposing `get_form_slug(tenant_id)` and `get_public_prefix(tenant_id)`
        # — in production the stable `_ProjectionFormSlugProvider` indirection over a fresh
        # projection reader (both read the `config#fields` row), `None` in a service built without
        # one. get_field_config surfaces its two reads as `slug` + `public_prefix` so the
        # Application Form Builder can DISPLAY the public address and the admin can see/edit the
        # ownership prefix. Fail-safe to None is owned by the get_field_config helpers.
        self._form_slug_provider = form_slug_provider
        # The unified Rung-3 registry (design C5). The WRITE path (task 5.2) resolves
        # validate_member through it; an unregistered tenant resolves to the safe generic
        # default (Property 5). Defaults to an empty registry.
        self._tenant_hooks = (
            tenant_hooks if tenant_hooks is not None else TenantHookRegistry()
        )
