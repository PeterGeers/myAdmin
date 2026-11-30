"""
S5 Task 6.0 — the Members **parity / walkthrough harness** (design "Testing Strategy",
migration-plan Step 6, R7.1 / R7.2).

WHAT THIS IS (and is NOT)
-------------------------
This is a **hands-on walkthrough harness**, run in the test pool / locally — **NOT** a
live-traffic soak and **NOT** a production comparison against the existing h-dcn app.
h-dcn Members is demo-only (real data lives in a Google Sheet) and the existing h-dcn app
is a separate codebase that is not in this repo, so there is no live traffic to
parity-compare against. Instead the harness WALKS the migrated module end-to-end for the
pilot tenant ``h-dcn`` and asserts its behaviour matches h-dcn's **known behavioural
contract** — the contract that ``routes.py`` deliberately encodes (the route names mirror
h-dcn's ~18 handler behaviours "so parity is auditable at the Go/No-Go") plus the h-dcn
config/hooks/catalog that are already wired into the module **as data**.

It exercises the module over the SAME in-memory ``FakeDynamoTable`` +
``DynamoDbMembersRepository`` the repository/dispatch tests use, wired with h-dcn's
scope/lifecycle config, hook registry, and seeded catalog — so it touches **no** live AWS,
**no** Google, and has **no** dependency on the external h-dcn app. This is the
test-pool/local validation R7.1 mandates BEFORE any hands-on review (task 6.2).

THE FOUR PARITY DIMENSIONS (R7.1)
---------------------------------
The harness walks all four dimensions the requirement names and records an outcome per
check:

1. **authz** (incl. scope) — 401 unauthenticated, 403 unentitled, region-scoped callers
   see/act only within their region (Property 4), admin/``Regio_All`` tenant-wide, and
   verify-before-trust (no header/body tenant trust).
2. **data** — the fixed base ⊕ h-dcn overlay resolves, the plain ``overlay.region`` scope
   field is present (S5d D1 — no ``scope_values`` bucket),
   the Lidmaatschap Beheer dropdown lists only ACTIVE types, and a backfilled member (via
   the 4.1 transform on a fixture row) round-trips through create → read.
3. **api_contract** — every one of h-dcn's ~18 handler behaviours has a corresponding route
   that answers with the expected shape/status; the harness emits a route-by-route parity
   checklist.
4. **workflow** — a status change is an ORDINARY field edit (the lifecycle engine is
   retired, retire-members-status-lifecycle-engine): status is a plain tenant-driven open
   enum changed via update_membership, any value → any value, no graph/guards/transition route.

THE PARITY REPORT
-----------------
The harness builds a :class:`ParityReport` (a dataclass tree the tests assert on, and which
can be rendered to a human-readable walkthrough artifact for task 6.2's Go/No-Go, R8). Each
:class:`ParityCheck` records an ``hdcn_behaviour`` → ``migrated_route`` → ``observed``
outcome with an :class:`Outcome` of ``PASS`` / ``FAIL`` / ``MANUAL``. ``MANUAL`` flags a
behaviour that can only be confirmed by a human walkthrough (look & feel / UX) — the harness
records it as a checklist item rather than asserting it, because that UX review is task
6.2's hands-on part.

Nothing here changes production behaviour — the harness is test/tooling only, additive and
reversible, and the tenant-agnostic core is untouched (``h-dcn`` appears only as pilot test
data).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from typing_extensions import Self

from sam.members.domain.application_publish import ApplicationPublishService
from sam.members.domain.config_write_service import ConfigWriteService
from sam.members.domain.execute_and_deliver import ExecuteAndDeliverService
from sam.members.domain.field_resolver import (
    FixedFieldOverride,
    StaticOverlayProvider,
    TenantOverlay,
)
from sam.members.domain.fixed_fields import EnumOption
from sam.members.domain.mail_run_status import MailRunStatusService
from sam.members.domain.mail_sender_resolver import MailSenderResolver
from sam.members.domain.membership_service import MembershipService
from sam.members.domain.scope_dimensions import StaticScopeConfigProvider
from sam.members.domain.template_service import (
    InMemoryTemplateBodyStore,
    TemplateService,
)
from sam.members.domain.tenant_hooks import TenantHookRegistry
from sam.members.handler import _dispatch as dispatch_mod
from sam.members.handler import app
from sam.members.handler.routes import route_names
from sam.members.migration.hdcn_backfill import (
    MembershipTypeMapper,
    RegionCanonicalizer,
    map_hdcn_row,
)
from sam.members.migration.hdcn_catalog_seed import HDCN_MEMBERSHIP_TYPES
from sam.members.repository.members_repository import DynamoDbMembersRepository
from sam.members.repository.projection_config_reader import MembersProjectionReader
from sam.members.repository.projection_config_write_repository import (
    MembersConfigWriteRepository,
)
from sam.members.tenants.hdcn.hooks import register_hdcn_hooks
from sam.tests._scope_fixtures import SAMPLE_SCOPE_CONFIG

# The faithful in-memory DynamoDB fake (transactional conditional writes + atomic counter)
# already used by the repository + dispatch tests. Reused here so the walkthrough runs over
# the same storage semantics as production without any live AWS.
from sam.tests.test_members_repository import FakeDynamoTable

#: The pilot tenant the whole walkthrough runs for. ``h-dcn`` is pilot test DATA — it never
#: becomes an ``if tenant == ...`` in the module core; the harness simply exercises the
#: first (and only, for the pilot) tenant the wired config/hooks/catalog know about.
PILOT_TENANT = "h-dcn"

#: Representative regions for the walkthrough — taken from the SYNTHETIC SAMPLE_SCOPE_CONFIG
#: (North/South/…), NOT a real tenant vocabulary (D17). Derived so they always match the
#: injected scope config.
_SAMPLE_REGION_VALUES = tuple(
    v for d in SAMPLE_SCOPE_CONFIG if d.key == "region" for v in d.values
)
PILOT_REGION = _SAMPLE_REGION_VALUES[0]  # "North"
_SECOND_REGION = _SAMPLE_REGION_VALUES[1]  # "South"


# ── The parity-report data structures (the harness emits + asserts on these) ──────────


class Dimension(str, Enum):
    """The four R7.1 parity dimensions the walkthrough covers."""

    AUTHZ = "authz"
    DATA = "data"
    API_CONTRACT = "api_contract"
    WORKFLOW = "workflow"


class Outcome(str, Enum):
    """The outcome of one parity check.

    ``PASS`` / ``FAIL`` are asserted automatically by the harness. ``MANUAL`` marks a
    behaviour that can only be confirmed by a human walkthrough (look & feel / UX) — the
    harness records it as a checklist item for task 6.2's hands-on review and does NOT
    assert on it (per the task's constraint: keep automated assertions to behaviour the
    module actually implements).
    """

    PASS = "pass"
    FAIL = "fail"
    MANUAL = "manual"


@dataclass(frozen=True)
class ParityCheck:
    """One route-by-route / behaviour-by-behaviour parity observation.

    Maps an h-dcn behaviour → the migrated route that answers it → the observed outcome,
    so the report reads as an auditable checklist at the Go/No-Go (R7.2 → R8).

    Attributes:
        dimension: Which of the four R7.1 dimensions this check belongs to.
        hdcn_behaviour: The h-dcn behaviour under test (mirrors an h-dcn handler behaviour,
            or a named authz/data/workflow behaviour).
        migrated_route: The migrated module's route name that answers it (``None`` for a
            behaviour with no single owning route, e.g. a cross-cutting authz property).
        outcome: PASS / FAIL / MANUAL.
        observed: A short human-readable note on what was observed (status codes, ids, etc.).
    """

    dimension: Dimension
    hdcn_behaviour: str
    migrated_route: str | None
    outcome: Outcome
    observed: str

    @property
    def asserted(self) -> bool:
        """Whether this check is an automated assertion (PASS/FAIL) vs. a MANUAL flag."""
        return self.outcome is not Outcome.MANUAL


@dataclass
class ParityReport:
    """The walkthrough evidence the harness builds (R7.2) — a checklist feeding R8's Go/No-Go.

    A pure in-memory structure the tests assert on and which :meth:`render` turns into a
    human-readable walkthrough artifact for the hands-on review (task 6.2).
    """

    tenant_id: str
    region: str
    checks: list[ParityCheck] = field(default_factory=list)

    # -- recording --------------------------------------------------------------------
    def record(
        self,
        dimension: Dimension,
        hdcn_behaviour: str,
        migrated_route: str | None,
        outcome: Outcome,
        observed: str,
    ) -> ParityCheck:
        check = ParityCheck(
            dimension, hdcn_behaviour, migrated_route, outcome, observed
        )
        self.checks.append(check)
        return check

    # -- queries ----------------------------------------------------------------------
    def by_dimension(self, dimension: Dimension) -> list[ParityCheck]:
        return [c for c in self.checks if c.dimension is dimension]

    def failures(self) -> list[ParityCheck]:
        return [c for c in self.checks if c.outcome is Outcome.FAIL]

    def manual_items(self) -> list[ParityCheck]:
        return [c for c in self.checks if c.outcome is Outcome.MANUAL]

    def asserted_checks(self) -> list[ParityCheck]:
        return [c for c in self.checks if c.asserted]

    def routes_covered(self) -> set:
        """The set of migrated route names any check in the report touched."""
        return {c.migrated_route for c in self.checks if c.migrated_route}

    @property
    def all_passed(self) -> bool:
        """True when every ASSERTED check passed (MANUAL items are not assertions)."""
        return all(c.outcome is Outcome.PASS for c in self.asserted_checks())

    def summary(self) -> dict[str, int]:
        counts = {o.value: 0 for o in Outcome}
        for c in self.checks:
            counts[c.outcome.value] += 1
        return counts

    # -- rendering (the human-readable walkthrough artifact for task 6.2) -------------
    def render(self) -> str:
        """Render the report as a plain-text walkthrough artifact (Go/No-Go evidence)."""
        lines: list[str] = []
        lines.append("=" * 78)
        lines.append(
            f"Members parity/walkthrough report — tenant={self.tenant_id!r} "
            f"region={self.region!r}"
        )
        lines.append("(test-pool/local walkthrough — NOT a live-traffic soak)")
        lines.append("=" * 78)
        summary = self.summary()
        lines.append(
            f"checks: {len(self.checks)}  "
            f"pass={summary['pass']}  fail={summary['fail']}  manual={summary['manual']}"
        )
        for dimension in Dimension:
            dim_checks = self.by_dimension(dimension)
            lines.append("")
            lines.append(f"── {dimension.value} ({len(dim_checks)} checks) " + "─" * 30)
            for c in dim_checks:
                mark = {"pass": "PASS", "fail": "FAIL", "manual": "MANUAL"}[
                    c.outcome.value
                ]
                route = c.migrated_route or "-"
                lines.append(f"  [{mark:6}] {c.hdcn_behaviour} → {route}")
                lines.append(f"           {c.observed}")
        lines.append("=" * 78)
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        """A JSON-friendly view (for writing the artifact to disk if desired)."""
        return {
            "tenant_id": self.tenant_id,
            "region": self.region,
            "summary": self.summary(),
            "checks": [
                {
                    "dimension": c.dimension.value,
                    "hdcn_behaviour": c.hdcn_behaviour,
                    "migrated_route": c.migrated_route,
                    "outcome": c.outcome.value,
                    "observed": c.observed,
                }
                for c in self.checks
            ],
        }


# ── The harness: wire the module like production, then walk it ────────────────────────


def _entitlement(tenant: str, capabilities: Sequence[str]) -> str:
    """Encode a verified entitlement claim (the shape the auth toolkit reads)."""
    return json.dumps({"v": 1, "t": {tenant: list(capabilities)}})


#: The admin capability set a Regio_All caller carries for the walkthrough.
_ADMIN_CAPS = ("members:read", "members:write", "members:admin", "members:export")

# ── Scope now travels the PROJECTED-grant seam (design C5, s5c Phase 0 removed the
#    group-derived scope path). The walkthrough maps its scope INTENT — expressed at each
#    call site as ``groups=("Regio_All",)`` / ``("Regio_Noord",)`` — onto the caller's
#    verified EMAIL, which keys the projected grants the edge reads (via a FakeScopeGrants
#    reader installed for the walkthrough). A caller with no mappable scope group falls back
#    to the all-access email (the walkthrough's default admin caller). ──────────────────
_EMAIL_ALL = "regio-all@h-dcn.test"  # all-access → region ["*"]
_EMAIL_NOORD = "regio-noord@h-dcn.test"  # scoped to Noord

#: Projected scope grants for the walkthrough (mirrors the ``scopegrant#<email>#region`` rows
#: the real projection reader would surface), keyed by (tenant_id, email).
_HARNESS_GRANTS = {
    (PILOT_TENANT, _EMAIL_ALL): {"region": ["*"]},
    (PILOT_TENANT, _EMAIL_NOORD): {"region": [PILOT_REGION]},
    # A caller with no region grant is deliberately ABSENT → deny-by-default (Property 4).
}


def _email_for_scope_groups(groups: Sequence[str]) -> str:
    """Map a walkthrough scope INTENT (its ``groups``) onto the verified email that keys the
    matching projected grant. ``Regio_Noord`` → the Noord-scoped email; everything else
    (``Regio_All`` / admin default) → the all-access email."""
    if "Regio_Noord" in groups:
        return _EMAIL_NOORD
    return _EMAIL_ALL


class _PassThroughPivot:
    """A fake ``PivotRunner`` for the deliver walkthrough — returns the re-fetched rows unchanged.

    Mirrors the interim production pivot runner (``_dispatch._PassThroughPivotRunner``): the
    result rows ARE the member rows, so the deliver step's enqueue fan-out is exercised without
    a real pivot engine (not built on the SAM plane yet, design §4.2)."""

    def run(
        self, tenant_id: str, definition: Mapping[str, Any], rows: Any
    ) -> list[Any]:
        return list(rows)


class _CapturingMailQueue:
    """An in-memory ``MailQueue`` (R4) that CAPTURES every enqueued ``MailJob`` — no SQS/boto3.

    Satisfies the service's ``enqueue(job) -> None`` port; the deliver walkthrough asserts the
    service enqueued jobs here instead of touching a real queue (the same seam the dedicated
    execute-and-deliver service tests use)."""

    def __init__(self) -> None:
        self.jobs: list[Any] = []

    def enqueue(self, job: Any) -> None:
        self.jobs.append(job)


class _CertifiedMailConfig:
    """A static ``MailConfigReader`` modelling a CERTIFIED tenant for the pre-send resolver.

    The deliver walkthrough runs the SYNCHRONOUS pre-send certification gate (mail-spec task
    1.3); the harness models the certified happy path so the enqueue fan-out is exercised with a
    usable From (``noreply@h-dcn.nl``) and no projection/DynamoDB round-trip."""

    def is_mail_enabled(self, tenant_id: str) -> bool:
        return bool(tenant_id)

    def is_mail_certified(self, tenant_id: str) -> bool:
        return bool(tenant_id)

    def get_mail_domain(self, tenant_id: str) -> str | None:
        return "h-dcn.nl" if tenant_id else None

    def get_mail_local_part(self, tenant_id: str) -> str:
        return "noreply"


class _HarnessFieldsCrudService:
    """Minimal in-memory stand-in for ``ConfigFieldsCrudService`` (spec 03 Task 2.7 walkthrough).

    Satisfies the six Change-Op methods the edge dispatches to and records each call. It does NOT
    model the ``apply_ops`` placement / version-conditional ``update_item`` mechanics (those have
    dedicated tests, and the harness's ``FakeDynamoTable`` does not model path ``update_item``);
    the harness only needs to prove the ``PUT /members/config/fields`` route resolves to the
    Change-Op dispatch and answers 200 for a well-formed body. Every method returns the uniform
    service result shape (``{version, idempotent_replay}``) the dispatch echoes.
    """

    def __init__(self):
        self.calls = []

    def _record(self, method, *args, **kwargs):
        self.calls.append({"method": method, "args": args, "kwargs": kwargs})
        return {"version": "harness-v1", "idempotent_replay": False}

    def set_field(self, tenant_id, field_key, def_attrs, *, client_op_id=None):
        return self._record(
            "set_field", tenant_id, field_key, def_attrs, client_op_id=client_op_id
        )

    def set_field_application(
        self, tenant_id, field_key, app_attrs, *, client_op_id=None
    ):
        return self._record(
            "set_field_application",
            tenant_id,
            field_key,
            app_attrs,
            client_op_id=client_op_id,
        )

    def reset_field(self, tenant_id, field_key, *, client_op_id=None):
        return self._record(
            "reset_field", tenant_id, field_key, client_op_id=client_op_id
        )

    def delete_field(self, tenant_id, field_key, *, client_op_id=None):
        return self._record(
            "delete_field", tenant_id, field_key, client_op_id=client_op_id
        )

    def set_group(self, tenant_id, group_key, attrs, *, client_op_id=None):
        return self._record(
            "set_group", tenant_id, group_key, attrs, client_op_id=client_op_id
        )

    def delete_group(self, tenant_id, group_key, *, client_op_id=None):
        return self._record(
            "delete_group", tenant_id, group_key, client_op_id=client_op_id
        )

    def set_form_slug(self, tenant_id, slug, *, client_op_id=None):
        # bugfix-slug-lifecycle task 3.1 — the slug-author op behind
        # POST /members/application-form/slug. The real op validates (format/reserved then SEC-4
        # prefix-ownership), claims the shared `_slugs/{slug}` marker and persists
        # `config#fields.slug` via a single identity Change-Op (null clears). Those claim/persist
        # mechanics have their own dedicated tests (test_config_fields_slug_author.py); the harness
        # only needs to prove the EDGE dispatches a well-formed `{slug}` body to this service and
        # answers 200. So the stand-in records the call and returns the uniform result shape.
        return self._record("set_form_slug", tenant_id, slug, client_op_id=client_op_id)

    def set_public_prefix(self, tenant_id, prefix, *, client_op_id=None):
        # slug-prefix SAM-owned — the prefix-author op behind POST /members/application-form/prefix.
        # The real op validates slug-safe format and persists config#fields.public_prefix via a
        # single identity Change-Op (null clears); those mechanics have dedicated tests
        # (test_config_fields_slug_author.py). The harness only proves the EDGE dispatches a
        # well-formed `{prefix}` body here and answers 200, recording the call + uniform result.
        return self._record(
            "set_public_prefix", tenant_id, prefix, client_op_id=client_op_id
        )


class _HarnessLookAndFeelService:
    """Minimal in-memory stand-in for ``LookAndFeelSettingsService`` (spec 15 Task 8 walkthrough).

    Satisfies the three methods the look-and-feel dispatch calls — ``get_settings`` /
    ``set_setting`` / ``copy_settings`` — and records each call. The real service's
    validation/placement + the version-conditional Change-Op mechanics have their own dedicated
    tests (test_look_and_feel_settings_service.py / _dispatch / _writer); the harness only needs to
    prove the EDGE dispatches the GET + PUT look-and-feel routes to the service and answers 200.
    VALUES only, never CSS (design C3 / steering 39).
    """

    def __init__(self):
        self.calls = []
        self._values = {}

    def get_settings(self, tenant_id, page_id=None):
        self.calls.append({"method": "get_settings", "tenant_id": tenant_id})
        return dict(self._values)

    def set_setting(self, tenant_id, page_id, attribute, value, *, client_op_id=None):
        self.calls.append(
            {
                "method": "set_setting",
                "tenant_id": tenant_id,
                "attribute": attribute,
                "value": value,
            }
        )
        if value is None:
            self._values.pop(attribute, None)
        else:
            self._values[attribute] = value
        return {"version": "harness-v1", "idempotent_replay": False}

    def copy_settings(
        self,
        tenant_id,
        source_page,
        target_page,
        *,
        source_tenant_id=None,
        client_op_id=None,
    ):
        self.calls.append(
            {
                "method": "copy_settings",
                "tenant_id": tenant_id,
                "source": source_page,
                "target": target_page,
            }
        )
        return {"version": "harness-v1", "idempotent_replay": False}


class MembersParityHarness:
    """Wires the migrated Members module exactly as production does and walks it end-to-end.

    Construction builds a :class:`MembershipService` over a real
    :class:`DynamoDbMembersRepository` backed by the in-memory :class:`FakeDynamoTable`,
    with h-dcn's lifecycle config + hook registry — the same wiring
    ``app._get_membership_service`` performs — and seeds the h-dcn Lidmaatschap Beheer
    catalog (task 4.2 data) so ``membership_type`` references resolve. The harness then
    drives the module through its HTTP edge (:func:`app.handler`) with verified
    API-GW-authorizer claims, exactly as the dispatch tests do.

    Use it as a context manager (or call :meth:`install` / :meth:`uninstall`) so the injected
    service is torn down cleanly and the module's global service is restored.
    """

    def __init__(self, tenant_id: str = PILOT_TENANT, region: str = PILOT_REGION):
        self.tenant_id = tenant_id
        self.region = region
        self.table = FakeDynamoTable()
        self.repo = DynamoDbMembersRepository(
            table=self.table, client=self.table.meta.client
        )
        self.hooks: TenantHookRegistry = register_hdcn_hooks(TenantHookRegistry())
        # 03b CONTRACT (Task 10.5): membership_type owns its vocabulary as the field's OWN INLINE
        # options — the `membershiptype#` catalog is retired. The harness authors the h-dcn types
        # as inline `EnumOption`s on the `membership.membership_type` field (the resolved state the
        # EXPAND fold produces) so every `membership_type` reference resolves, instead of seeding a
        # catalog via the removed `save_membership_type` write method.
        self._mt_overlay_provider = StaticOverlayProvider(
            {self.tenant_id: self._membership_type_overlay()}
        )
        # Lifecycle engine retired (retire-members-status-lifecycle-engine): the service no
        # longer takes a `lifecycle_provider`; status is a plain tenant-driven open enum.
        self.service = MembershipService(
            self.repo,
            overlay_provider=self._mt_overlay_provider,
            tenant_hooks=self.hooks,
        )
        # The standalone template service (R2) over the SAME repo (its *_template methods are
        # the metadata store) + an in-memory body store (no S3) — mirrors how production wires
        # TemplateService(DynamoDbMembersRepository(), S3TemplateBodyStore()) but with no AWS.
        self.template_service = TemplateService(self.repo, InMemoryTemplateBodyStore())
        # The execute-and-deliver service (R4, task 4.2) over the SAME repo + a FAKE mail queue
        # that CAPTURES enqueued jobs — mirrors how production wires
        # ExecuteAndDeliverService(DynamoDbMembersRepository(), <pivot>, SqsMailSendQueue()) but
        # with no AWS/SQS, so the deliver walkthrough step never touches a real queue.
        self.mail_queue = _CapturingMailQueue()
        self.deliver_service = ExecuteAndDeliverService(
            self.repo,
            _PassThroughPivot(),
            self.mail_queue,
            MailSenderResolver(_CertifiedMailConfig()),
        )
        # The SAM-owned config-write service (members-config-sam-owned-write-path Task 1.6)
        # over a write repository backed by the SAME in-memory FakeDynamoTable — mirrors how
        # production wires ConfigWriteService(MembersConfigWriteRepository()) but with no AWS,
        # so the write_config walkthrough step writes config#* rows to the fake table.
        self.config_write_service = ConfigWriteService(
            MembersConfigWriteRepository(table=self.table)
        )
        # The config#fields CHANGE-OP service (spec 03 Task 2.7 — PUT /members/config/fields).
        # The walkthrough exercises that the ROUTE resolves + answers 200 for a well-formed
        # Change-Op body; the apply_ops mechanics (placement, version-conditional update_item)
        # have their own dedicated tests, and the harness's FakeDynamoTable does not model
        # update_item path expressions. So the harness wires a minimal in-memory stand-in that
        # satisfies the six op methods and records the call — enough to prove the edge dispatches
        # the Change-Op body to the service (not the whole-overlay generic door). No AWS.
        self.config_fields_crud_service = _HarnessFieldsCrudService()
        # The Layer-1 look-and-feel authoring service (spec 15 Task 8) — an in-memory
        # stand-in satisfying get_settings/set_setting/copy_settings, so the GET + PUT
        # /members/look-and-feel routes dispatch to a service and answer 200. VALUES only.
        self.look_and_feel_service = _HarnessLookAndFeelService()
        # The application-form publish service (spec 12 Task 2.1). Its readiness gate reads the
        # SAME in-memory FakeDynamoTable: the slug + certified-sender facts come from a
        # MembersProjectionReader over the fake table, the on-form-field count from the harness's
        # MembershipService (the single filter authority). The harness tenant authors no slug, so
        # publish refuses with the typed NO_SLUG readiness refusal (409) — a genuine "route
        # answers as designed" outcome, not a 404/501. The live S3 write is task 2.2 (dormant).
        _publish_reader = MembersProjectionReader(table=self.table)
        self.publish_service = ApplicationPublishService(
            slug_reader=_publish_reader,
            readiness_provider=_publish_reader,
            field_config_reader=self.service,
        )
        self._original_service_getter: Callable[[], MembershipService] | None = None
        self._original_template_getter: Callable[[], TemplateService] | None = None
        self._original_deliver_getter: Callable[[], Any] | None = None
        self._original_mail_run_status_getter: Callable[[], Any] | None = None
        self._original_config_write_getter: Callable[[], Any] | None = None
        self._original_config_fields_crud_getter: Callable[[], Any] | None = None
        self._original_publish_getter: Callable[[], Any] | None = None
        self._original_look_and_feel_getter: Callable[[], Any] | None = None
        self._original_scope_config: Any = None
        self._original_overlay: Any = None
        self._original_grants: Any = None

    # -- lifecycle --------------------------------------------------------------------
    def _membership_type_overlay(self) -> TenantOverlay:
        """Author the h-dcn membership types as the field's OWN inline options (03b CONTRACT).

        Task 10.5 retired the `membershiptype#` catalog: membership_type is a normal enum field
        that owns its vocabulary. The EXPAND fold maps each type to an `EnumOption`
        (``active`` → ``allowed:true``). The harness builds that resolved state directly on the
        `membership.membership_type` fixed field so the field-config read + the write-path
        reference check resolve the h-dcn types without a seeded catalog.
        """
        options = tuple(
            EnumOption(
                value=e.type_code,
                label=dict(e.label),
                allowed=e.active,
                order=e.order,
            )
            for e in HDCN_MEMBERSHIP_TYPES
        )
        return TenantOverlay(
            overrides={
                "membership.membership_type": FixedFieldOverride(options=options),
            },
        )

    def install(self) -> MembersParityHarness:
        """Point the module edge at this harness's wired service (like the dispatch tests).

        Access is gated the normal SaaS way — capability (token) + scope grant (projection).
        Scope now travels the PROJECTED-grant seam (design C5; s5c Phase 0 removed the
        group-derived scope path), so besides the service getter the harness also installs
        the edge's config/overlay/grant provider overrides (as the dispatch tests do) rather
        than resolving a real projection reader (which would need a live DynamoDB table):

        - ``_SCOPE_CONFIG_PROVIDER_OVERRIDE`` → h-dcn's static ``region`` scope config;
        - ``_OVERLAY_PROVIDER_OVERRIDE`` → an empty overlay (fixed base only);
        - ``_SCOPE_GRANTS_READER_OVERRIDE`` → the walkthrough's in-memory projected grants.

        All overrides are restored in :meth:`uninstall` so the harness leaves no global
        state behind.
        """
        from sam.tests.conftest import FakeScopeGrantsReader

        self._original_service_getter = app._get_membership_service
        self._original_template_getter = dispatch_mod.get_template_service
        self._original_deliver_getter = dispatch_mod.get_execute_and_deliver_service
        self._original_scope_config = app._SCOPE_CONFIG_PROVIDER_OVERRIDE
        self._original_overlay = app._OVERLAY_PROVIDER_OVERRIDE
        self._original_grants = app._SCOPE_GRANTS_READER_OVERRIDE

        app._get_membership_service = lambda: self.service  # type: ignore[assignment]
        # The template dispatch resolves its service via dispatch_mod.get_template_service
        # (re-exported on app); point it at the harness's fake-backed service — never S3.
        dispatch_mod.get_template_service = lambda: self.template_service  # type: ignore[assignment]
        app.get_template_service = lambda: self.template_service  # type: ignore[assignment]
        # The deliver dispatch (R4, task 4.2) resolves its service via
        # dispatch_mod.get_execute_and_deliver_service; point it at the harness's fake-queue-
        # backed service so the deliver walkthrough enqueues to the capturing queue, never SQS.
        dispatch_mod.get_execute_and_deliver_service = lambda: self.deliver_service  # type: ignore[assignment]
        self._original_mail_run_status_getter = dispatch_mod.get_mail_run_status_service
        dispatch_mod.get_mail_run_status_service = lambda: MailRunStatusService(
            self.repo
        )  # type: ignore[assignment]
        # The config-write dispatch (members-config-sam-owned-write-path Task 1.6) resolves its
        # service via dispatch_mod.get_config_write_service; point it at the harness's
        # fake-table-backed service so the write_config walkthrough writes config#* rows to the
        # in-memory FakeDynamoTable, never a live projection table.
        self._original_config_write_getter = dispatch_mod.get_config_write_service
        dispatch_mod.get_config_write_service = lambda: self.config_write_service  # type: ignore[assignment]
        # The config#fields Change-Op dispatch (spec 03 Task 2.7) resolves its service via
        # dispatch_mod.get_config_fields_crud_service; point it at the harness's in-memory
        # stand-in so the write_config_fields walkthrough dispatches the Change-Op body without
        # touching a live projection table (or the fake table's unmodelled update_item).
        self._original_config_fields_crud_getter = (
            dispatch_mod.get_config_fields_crud_service
        )
        dispatch_mod.get_config_fields_crud_service = lambda: (
            self.config_fields_crud_service
        )  # type: ignore[assignment]
        # The application-form publish dispatch (spec 12 Task 2.1) resolves its service via
        # dispatch_mod.get_application_publish_service; point it at the harness's fake-table-backed
        # service so the publish walkthrough runs the readiness gate over the in-memory table
        # (never a live projection table or S3).
        self._original_publish_getter = dispatch_mod.get_application_publish_service
        dispatch_mod.get_application_publish_service = lambda: self.publish_service  # type: ignore[assignment]
        # The look-and-feel dispatch (spec 15 Task 8/9) resolves its service via
        # dispatch_mod.get_look_and_feel_settings_service; point it at the harness stand-in so
        # the GET + PUT /members/look-and-feel walkthrough steps dispatch without touching a
        # live projection table.
        self._original_look_and_feel_getter = (
            dispatch_mod.get_look_and_feel_settings_service
        )
        dispatch_mod.get_look_and_feel_settings_service = lambda: (
            self.look_and_feel_service
        )  # type: ignore[assignment]
        # (The application-form live-preview dispatch seam was RETIRED — spec 12 redesign C / R3,
        #  task 5.2: preview is now in-browser — so there is no preview service getter to override.)
        app._SCOPE_CONFIG_PROVIDER_OVERRIDE = StaticScopeConfigProvider(
            {self.tenant_id: SAMPLE_SCOPE_CONFIG}
        )
        # 03b CONTRACT (Task 10.5): the overlay override carries the membership_type field's inline
        # options so any edge path resolving the overlay via the override sees the folded vocabulary
        # (the service getter is overridden to self.service, which uses the same provider).
        app._OVERLAY_PROVIDER_OVERRIDE = self._mt_overlay_provider
        app._SCOPE_GRANTS_READER_OVERRIDE = FakeScopeGrantsReader(_HARNESS_GRANTS)
        return self

    def uninstall(self) -> None:
        """Restore the module's original service getter + scope provider overrides."""
        if self._original_service_getter is not None:
            app._get_membership_service = self._original_service_getter  # type: ignore[assignment]
            self._original_service_getter = None
            if self._original_template_getter is not None:
                dispatch_mod.get_template_service = self._original_template_getter  # type: ignore[assignment]
                app.get_template_service = self._original_template_getter  # type: ignore[assignment]
                self._original_template_getter = None
            if self._original_deliver_getter is not None:
                dispatch_mod.get_execute_and_deliver_service = (
                    self._original_deliver_getter
                )  # type: ignore[assignment]
                self._original_deliver_getter = None
            if self._original_mail_run_status_getter is not None:
                dispatch_mod.get_mail_run_status_service = (
                    self._original_mail_run_status_getter
                )  # type: ignore[assignment]
                self._original_mail_run_status_getter = None
            if self._original_config_write_getter is not None:
                dispatch_mod.get_config_write_service = (
                    self._original_config_write_getter
                )  # type: ignore[assignment]
                self._original_config_write_getter = None
            if self._original_config_fields_crud_getter is not None:
                dispatch_mod.get_config_fields_crud_service = (
                    self._original_config_fields_crud_getter
                )  # type: ignore[assignment]
                self._original_config_fields_crud_getter = None
            if self._original_publish_getter is not None:
                dispatch_mod.get_application_publish_service = (
                    self._original_publish_getter
                )  # type: ignore[assignment]
                self._original_publish_getter = None
            if self._original_look_and_feel_getter is not None:
                dispatch_mod.get_look_and_feel_settings_service = (
                    self._original_look_and_feel_getter
                )  # type: ignore[assignment]
                self._original_look_and_feel_getter = None
            app._SCOPE_CONFIG_PROVIDER_OVERRIDE = self._original_scope_config
            app._OVERLAY_PROVIDER_OVERRIDE = self._original_overlay
            app._SCOPE_GRANTS_READER_OVERRIDE = self._original_grants

    def __enter__(self) -> Self:
        return self.install()

    def __exit__(self, *exc: object) -> None:
        self.uninstall()

    # -- request driving --------------------------------------------------------------
    def event(
        self,
        method: str,
        path: str,
        *,
        authenticated: bool = True,
        capabilities: Sequence[str] = _ADMIN_CAPS,
        groups: Sequence[str] = ("Regio_All",),
        sub: str = "admin-sub",
        body: Mapping[str, Any] | None = None,
        query: Mapping[str, Any] | None = None,
        tenant: str | None = None,
    ) -> dict[str, Any]:
        """Build an API Gateway proxy event with verified authorizer claims.

        ``authenticated=False`` omits the authorizer context entirely, so the edge sees no
        verified token and answers 401 — the unauthenticated walkthrough path.
        """
        request_context: dict[str, Any] = {}
        if authenticated:
            request_context = {
                "authorizer": {
                    "claims": {
                        "sub": sub,
                        # Scope travels the PROJECTED-grant seam keyed by the verified email
                        # (design C5); the walkthrough's ``groups`` intent is mapped onto the
                        # email that holds the matching grant (Regio_Noord → Noord-scoped,
                        # else all-access). cognito:groups is still carried as ROLES.
                        "email": _email_for_scope_groups(groups),
                        "cognito:groups": list(groups),
                        "custom:entitlements": _entitlement(
                            tenant or self.tenant_id, list(capabilities)
                        ),
                    }
                }
            }
        return {
            "httpMethod": method,
            "path": path,
            "headers": {},
            "queryStringParameters": dict(query) if query else None,
            "body": json.dumps(body) if body is not None else None,
            "requestContext": request_context,
        }

    def _call_ai_improve(
        self, method: str, path: str, body: Any, extra_kwargs: Mapping[str, Any]
    ) -> dict[str, Any]:
        """Drive ``ai_improve_template`` with a fake OpenRouter transport (no network).

        The dispatch builds ``OpenRouterAdapter()`` with the real transport class, so the
        class is patched at its module for the duration of the call, and a dummy key +
        allow-listed model are set in the env. Nothing leaves the process.
        """
        from unittest import mock

        from sam.members.domain import ai_improve

        class _FakeTransport:
            def post_completion(self, *, api_key: str, payload: dict) -> dict:
                return {
                    "choices": [{"message": {"content": "<p>Warm {{first_name}}</p>"}}]
                }

        env = {
            ai_improve.API_KEY_ENV_VAR: "parity-fake-key",
            ai_improve.MODEL_ENV_VAR: ai_improve.DEFAULT_FREE_MODEL,
        }
        with (
            mock.patch.dict("os.environ", env),
            mock.patch.object(
                ai_improve, "RequestsOpenRouterTransport", _FakeTransport
            ),
        ):
            resp = self.call(method, path, body=body, **extra_kwargs)
        if resp["statusCode"] == 200:
            data = self.data(resp)
            assert data["body"] == "<p>Warm {{first_name}}</p>"
            assert data["subject"] == body["subject"]
        return resp

    def call(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        """Drive one request through the module edge and return the proxy response dict."""
        return app.handler(self.event(method, path, **kwargs))

    @staticmethod
    def data(resp: Mapping[str, Any]) -> Any:
        """Extract the ``data`` payload from a 200 response body."""
        return json.loads(resp["body"]).get("data")

    # -- member fixtures --------------------------------------------------------------
    def valid_member_body(
        self,
        member_id: str,
        *,
        region: str | None = None,
        member_number: str | None = None,
        status: str | None = None,
        membership_type: str = "erelid",
    ) -> dict[str, Any]:
        """A well-formed create body for the pilot tenant (mirrors the dispatch-test shape)."""
        membership: dict[str, Any] = {
            "membership_type": membership_type,
            "joined_date": "2024-01-01",
        }
        if member_number is not None:
            membership["member_number"] = member_number
        if status is not None:
            membership["status"] = status
        # S5d D1/R3.4: scope is a PLAIN member field now — the retired `scope_values` bucket is
        # gone. h-dcn's `region` dimension binds to the tenant-added `overlay.region` field, a
        # SCALAR (single-valued per scope field, R3.2).
        return {
            "member_id": member_id,
            "personal": {
                "first_name": "Alex",
                "last_name": "de Vries",
                "email": "alex@example.com",
            },
            "membership": membership,
            "overlay": {"region": region or self.region},
        }

    def _seed_member(self, member_id: str, **kwargs: Any) -> str:
        """Seed a fixture member with a STABLE, addressable ``member_id`` via the repository.

        s5k: the create ROUTE mints its own system uuid and strips any body ``member_id`` (the
        Lidnummer is just a field, the id is opaque/internal). The parity harness, however, needs
        FIXTURE members it can address by a known id (``API-1`` / ``AUTHZ-N`` / ``WF-1`` …) across
        many route checks. So fixtures are persisted straight through ``repo.save_member`` — which
        still honors an explicit id — rather than the create route. (The create ROUTE itself is
        still exercised for coverage + verify-before-trust, reading back the minted id there.)
        Returns the seeded ``member_id``.
        """
        record = self.valid_member_body(member_id, **kwargs)
        record["tenant_id"] = self.tenant_id
        self.repo.save_member(self.tenant_id, record)
        return member_id

    # ── Dimension 1: authz (incl. scope) ──────────────────────────────────────────────
    def walk_authz(self, report: ParityReport) -> None:
        """Walk the authz contract: 401 / 403 / scope narrowing / verify-before-trust.

        Mirrors h-dcn's access model: an unauthenticated caller is rejected (401), an
        authenticated-but-unentitled caller is forbidden (403), a region-scoped caller
        sees/acts only within their region (Property 4), an admin/``Regio_All`` caller is
        tenant-wide, and the tenant is derived from the verified token — a client-supplied
        body ``tenant_id`` can never redirect a write (verify-before-trust).
        """
        d = Dimension.AUTHZ

        # Unauthenticated → 401 (no verified token at the edge).
        resp = self.call("GET", "/members", authenticated=False)
        report.record(
            d,
            "reject unauthenticated caller",
            "list_members",
            Outcome.PASS if resp["statusCode"] == 401 else Outcome.FAIL,
            f"GET /members unauthenticated → {resp['statusCode']} (expected 401)",
        )

        # Authenticated but WITHOUT the required capability → 403.
        resp = self.call("GET", "/members", capabilities=("members:export",))
        report.record(
            d,
            "forbid caller lacking members:read",
            "list_members",
            Outcome.PASS if resp["statusCode"] == 403 else Outcome.FAIL,
            f"GET /members without members:read → {resp['statusCode']} (expected 403)",
        )

        # Seed one member per region (fixtures with stable ids), then check scope narrowing.
        self._seed_member("AUTHZ-N", region=PILOT_REGION, member_number="A-1001")
        self._seed_member("AUTHZ-Z", region=_SECOND_REGION, member_number="A-1002")

        # Admin / Regio_All → tenant-wide (sees both regions).
        resp = self.call("GET", "/members", groups=("Regio_All",))
        ids = (
            sorted(m["member_id"] for m in self.data(resp))
            if resp["statusCode"] == 200
            else []
        )
        report.record(
            d,
            "admin/Regio_All sees tenant-wide",
            "list_members",
            Outcome.PASS
            if resp["statusCode"] == 200 and ids == ["AUTHZ-N", "AUTHZ-Z"]
            else Outcome.FAIL,
            f"Regio_All GET /members → {resp['statusCode']} ids={ids} (expected both)",
        )

        # Region-scoped caller (Regio_Noord) → only their region's member (Property 4).
        resp = self.call("GET", "/members", groups=("Regio_Noord",))
        ids = (
            [m["member_id"] for m in self.data(resp)]
            if resp["statusCode"] == 200
            else []
        )
        report.record(
            d,
            "region-scoped caller sees only their region",
            "list_members",
            Outcome.PASS
            if resp["statusCode"] == 200 and ids == ["AUTHZ-N"]
            else Outcome.FAIL,
            f"Regio_Noord GET /members → {resp['statusCode']} ids={ids} (expected [AUTHZ-N])",
        )

        # A scoped caller reading an out-of-scope member → 404 (no existence leak).
        resp = self.call("GET", "/members/AUTHZ-Z", groups=("Regio_Noord",))
        report.record(
            d,
            "out-of-scope read is indistinguishable 404",
            "get_member",
            Outcome.PASS if resp["statusCode"] == 404 else Outcome.FAIL,
            f"Regio_Noord GET /members/AUTHZ-Z → {resp['statusCode']} (expected 404)",
        )

        # A scoped caller WRITING out of scope → 403 (Property 4 — honest denial on write).
        resp = self.call(
            "PUT",
            "/members/AUTHZ-Z",
            groups=("Regio_Noord",),
            body={"personal": {"name": "Nope"}},
        )
        report.record(
            d,
            "region-scoped caller cannot write out of region",
            "update_member",
            Outcome.PASS if resp["statusCode"] == 403 else Outcome.FAIL,
            f"Regio_Noord PUT /members/AUTHZ-Z → {resp['statusCode']} (expected 403)",
        )

        # Verify-before-trust: a body tenant_id can never redirect the write.
        body = self.valid_member_body(
            "AUTHZ-VBT", region="Noord", member_number="A-1003"
        )
        body["tenant_id"] = "evil-tenant"
        resp = self.call("POST", "/members", body=body)
        # The create route mints its own member_id (body id ignored, s5k) — read it back to
        # confirm WHERE the record landed. The point of the check is the TENANT, not the id.
        minted = self.data(resp).get("member_id") if resp["statusCode"] == 200 else None
        landed = self.repo.get_member(self.tenant_id, minted) if minted else None
        redirected = self.repo.get_member("evil-tenant", minted) if minted else None
        report.record(
            d,
            "verify-before-trust: body tenant_id ignored",
            "create_member",
            Outcome.PASS
            if resp["statusCode"] == 200 and redirected is None and landed is not None
            else Outcome.FAIL,
            "POST /members with body tenant_id='evil-tenant' persisted under verified "
            f"tenant only (evil={redirected is None}, pilot={landed is not None})",
        )

    # ── Dimension 2: data ──────────────────────────────────────────────────────────────
    def walk_data(self, report: ParityReport) -> None:
        """Walk the data contract: resolved field config, the plain `overlay.region` scope
        field (S5d D1), active-only dropdown, and a backfilled member (4.1 transform) round-trip
        through create → read.
        """
        d = Dimension.DATA

        # The resolved field config (fixed base ⊕ h-dcn overlay) is served.
        resp = self.call("GET", "/members/field-config")
        cfg = self.data(resp) if resp["statusCode"] == 200 else {}
        field_names = {f.get("key") or f.get("name") for f in cfg.get("fields", [])}
        has_personal_and_membership = bool(
            cfg.get("by_group", {}).get("personal")
        ) and bool(cfg.get("by_group", {}).get("membership"))
        report.record(
            d,
            "fixed base ⊕ overlay field config resolves",
            "get_field_config",
            Outcome.PASS
            if resp["statusCode"] == 200 and has_personal_and_membership
            else Outcome.FAIL,
            f"GET /members/field-config → {resp['statusCode']}, "
            f"{len(field_names)} fields, groups={sorted(cfg.get('by_group', {}))}",
        )

        # 03b CONTRACT (Task 10.5): membership_type is a normal enum field that owns its vocabulary
        # as the field's OWN inline `options` (the `membershiptype#` catalog + its routes are
        # retired). The field-config dropdown lists the field's options directly — there is no
        # separate catalog CRUD surface and no `GET /membership-types` route any more. A retired
        # type is an option carrying `allowed:false` (excluded from the picker, grandfathered).
        # Reuse the field-config `resp` fetched just above.
        options = []
        if resp["statusCode"] == 200:
            fields = self.data(resp).get("fields", [])
            mt = next((f for f in fields if f.get("key") == "membership_type"), None)
            if mt is not None:
                options = mt.get("options") or []
        option_codes = {o.get("value") for o in options}
        assignable = {o.get("value") for o in options if o.get("allowed", True)}
        report.record(
            d,
            "membership_type dropdown lists the field's own inline options",
            "get_field_config",
            Outcome.PASS if {"erelid", "donateur"} <= assignable else Outcome.FAIL,
            f"field options={sorted(option_codes)} assignable(allowed)={sorted(assignable)}",
        )

        # A backfilled member (4.1 transform on a REAL-shaped export row) round-trips create →
        # read. Uses the real Ledenbestand column headers; the transform MINTS a uuid4
        # member_id, READS member_number verbatim from the SAM Code column (identity change),
        # defaults status→active, derives joined_date, and canonicalizes region via an INJECTED
        # RegionCanonicalizer built from the synthetic sample vocabulary (D17 — tenant data
        # injected, never a core constant).
        region_lower = (
            PILOT_REGION.lower()
        )  # e.g. "north" — a case variant to canonicalize
        raw_row = {
            "SAM Code": "M09001",
            "Lidnummer": "9001",
            "Voornaam": "Bram",
            "Achternaam": "Backfilled",
            "E-mailadres": "bram@example.com",
            "Soort lidmaatschap": "Erelid",
            "Datum ondertekening": "2024-01-01T00:00:00.000Z",
            "Regio": region_lower,
            # `Type motor` maps to the canonical overlay key motor_type (s5m mapping contract),
            # which satisfies the h-dcn active-member hook (overlay.motor OR overlay.motor_type).
            "Type motor": "BMW R80",
        }
        canon = RegionCanonicalizer(_SAMPLE_REGION_VALUES)
        record = map_hdcn_row(
            raw_row,
            type_mapper=MembershipTypeMapper(),
            tenant_id=self.tenant_id,
            region_canonicalizer=canon,
        )
        # S5d D1/R9.2: region normalized onto the plain `overlay.region` scalar via the injected
        # canonicalizer (case-variant "north" → canonical "North").
        region_seeded = record.get("overlay", {}).get("region") == PILOT_REGION
        create = self.call("POST", "/members", body=record)
        # s5k: the create route mints its OWN member_id (the transform's uuid is stripped) — read
        # the created id back from the response to fetch it.
        minted_id = (
            self.data(create).get("member_id") if create["statusCode"] == 200 else None
        )
        read = (
            self.call("GET", f"/members/{minted_id}", groups=("Regio_All",))
            if minted_id
            else {"statusCode": 404}
        )
        read_data = self.data(read) if read["statusCode"] == 200 else {}
        stored_number = read_data.get("membership", {}).get("member_number")
        round_tripped = (
            create["statusCode"] == 200
            and read["statusCode"] == 200
            and stored_number == "M09001"  # SAM Code read verbatim as member_number
            and read_data.get("membership", {}).get("membership_type") == "erelid"
        )
        report.record(
            d,
            "backfilled member (4.1 transform) round-trips create→read",
            "create_member",
            Outcome.PASS if round_tripped else Outcome.FAIL,
            f"map_hdcn_row→POST /members→GET: create={create['statusCode']} "
            f"read={read['statusCode']} number={stored_number}",
        )

        # The scope field (region) is present + canonicalized on the stored record — a PLAIN
        # `overlay.region` field now (S5d D1), not a `scope_values` bucket.
        report.record(
            d,
            "overlay.region scope field present + canonicalized",
            "create_member",
            Outcome.PASS
            if region_seeded
            and read_data.get("overlay", {}).get("region") == PILOT_REGION
            else Outcome.FAIL,
            f"stored overlay.region={read_data.get('overlay', {}).get('region')!r} "
            f"(transform canonicalized {region_lower!r}→{PILOT_REGION!r}: {region_seeded})",
        )

    # ── Dimension 3: api contract (route-by-route parity checklist) ─────────────────────
    def walk_api_contract(self, report: ParityReport) -> None:
        """Walk EVERY declared route group and confirm the migrated module answers.

        The route map is h-dcn's ~18 handler behaviours, MINUS the two retired
        membership-transition routes (retire-members-status-lifecycle-engine) and MINUS the five
        Lidmaatschap Beheer catalog routes (03b CONTRACT, Task 10.5 — membership_type owns its
        vocabulary as inline field options, no standalone catalog surface). For each route the
        harness sends a
        representative request and records whether the module answered with an expected status
        (never 404 "no such route" and never 501 "not built"). Some behaviours (invitation
        delivery UX) are asserted at the "route answers" level and flagged MANUAL for the
        deeper hands-on review.
        """
        d = Dimension.API_CONTRACT

        # Seed a member (fixture with a stable id) + membership so read/lifecycle routes have
        # data addressable by "API-1". The member is seeded via the repository (the create ROUTE
        # mints its own uuid — s5k); the membership is created through the route under that id.
        self._seed_member(
            "API-1", region=self.region, member_number="C-1001", status="pending"
        )
        self.call(
            "POST",
            "/members/API-1/memberships",
            body={"membership_id": "MS-1", "status": "pending"},
        )
        # The delete_member route check targets "API-NEW"; seed it as an addressable fixture so
        # DELETE finds a real member (the create-route check below still mints its own uuid).
        self._seed_member("API-NEW", region=self.region, member_number="C-2001")
        # Payments are a READ-only surface in the migrated module (no write route creates
        # them), so get_member_payments answers 200 with whatever the repository holds
        # (an empty list for the pilot) — the parity point is that the route ANSWERS.

        # Each entry: (route_name, method, path, body, query, expected_ok_statuses, note)
        # expected statuses are the "route answered as designed" set — importantly NOT
        # {404 no-route, 501 not-implemented}. Where a request is intentionally minimal we
        # accept the module's honest client-error answer (e.g. 422/409) as "route answered".
        self.repo.create_mail_run(
            self.tenant_id,
            "PARITY-RUN",
            mode="per_recipient",
            triggered_by="admin-sub",
            recipient_count=1,
        )
        checks: list[tuple] = [
            # ── Member CRUD (8 h-dcn behaviours) ──
            (
                "create_member",
                "POST",
                "/members",
                self.valid_member_body("API-NEW", member_number="C-2001"),
                None,
                {200},
                {},
                "create a member",
            ),
            ("list_members", "GET", "/members", None, None, {200}, {}, "list members"),
            (
                "list_members_filtered",
                "POST",
                "/members/search",
                {"status": "active"},
                None,
                {200},
                {},
                "server-side filtered list",
            ),
            (
                "export_members",
                "GET",
                "/members/export",
                None,
                None,
                {200},
                {},
                "export members",
            ),
            (
                "get_self",
                "GET",
                "/members/me",
                None,
                None,
                {200, 404},
                {"sub": "admin-sub"},
                "own record (404 if the caller has no member record)",
            ),
            (
                "get_field_config",
                "GET",
                "/members/field-config",
                None,
                None,
                {200},
                {},
                "resolved field config + dropdown options",
            ),
            # (The server-side live-preview walkthrough step was RETIRED — spec 12 redesign C /
            #  R3, task 5.2: preview is now in-browser, no POST /members/application-preview route.)
            (
                "get_member",
                "GET",
                "/members/API-1",
                None,
                None,
                {200},
                {},
                "get one member",
            ),
            (
                "update_member",
                "PUT",
                "/members/API-1",
                {"personal": {"name": "Renamed"}},
                None,
                {200},
                {},
                "update a member",
            ),
            (
                "delete_member",
                "DELETE",
                "/members/API-NEW",
                None,
                None,
                {200},
                {},
                "delete a member",
            ),
            # ── Fee-catalog READ for the TenantAdmin fee editor (spec 50 Task 11.1 / R14.6) ──
            # The authoring read for config#membership_fees — the SAME record the derived
            # `membership_fee` field consumes. Gate: members:admin (the default admin caller
            # satisfies it); tenant comes from the verified token. The harness wires no fee
            # provider, so the seam answers 200 with the empty catalog ({} is valid — the
            # editor then lists every vocabulary type as "not configured", never a raise).
            (
                "get_membership_fees",
                "GET",
                "/members/config/membership_fees",
                None,
                None,
                {200},
                {},
                "read the tenant's fee catalog for the TenantAdmin fee editor",
            ),
            # ── SAM-owned config WRITE (members-config-sam-owned-write-path Task 1.6) ──
            # The generic write door for the SAM-owned config#* rows. Gate: members:admin
            # (Tenant_Admin) — the walkthrough's default admin caller (_ADMIN_CAPS) satisfies
            # it. A valid configId (scope) + a well-formed body writes config#scope to the
            # harness's fake table (the config-write service is wired over it in install()) and
            # answers 200 with {success, configId, version}. The literal /members/config prefix
            # is declared BEFORE /{member_id}, so it never collides.
            #
            # NOTE (spec 03 Task 2.7): config#fields now has its OWN route
            # (PUT /members/config/fields → write_config_fields, a Change-Op list body), declared
            # BEFORE this generic /{configId} route so the literal wins. This generic-door
            # walkthrough step therefore exercises `scope` (still served by write_config); the
            # config#fields Change-Op route has its own dedicated dispatch tests.
            (
                "write_config",
                "PUT",
                "/members/config/scope",
                {"dimensions": []},
                None,
                {200},
                {},
                "write a SAM-owned config row (config#scope) via the generic write door",
            ),
            # ── config#fields CHANGE-OP write (spec 03 Task 2.7 — design-review Q7a) ──
            # The dedicated identity-keyed Change-Op door for config#fields. Gate: members:admin
            # (the default admin caller satisfies it). A well-formed ops body dispatches each op
            # to the ConfigFieldsCrudService (the harness's in-memory stand-in records it) and
            # answers 200 with {success, results}. The literal /members/config/fields is declared
            # BEFORE the generic /{configId}, so it wins; the retired whole-overlay body is no
            # longer accepted here — a stale-bundle body returns the intelligible 409
            # `errors.api.staleClient` "reload the app" (Task 5.3a), covered by the dedicated
            # dispatch tests.
            (
                "write_config_fields",
                "PUT",
                "/members/config/fields",
                {
                    "ops": [
                        {"op": "set_group", "group": "personal", "attrs": {"order": 1}}
                    ]
                },
                None,
                {200},
                {},
                "apply a config#fields Change-Op list via the dedicated Change-Op door",
            ),
            # ── Application-form SLUG author/change (bugfix-slug-lifecycle task 3.1) ──
            # The MISSING client-reachable SAM slug WRITE (defect B): the SIBLING write to the
            # publish route below. Gate: members:admin (non-self-service, the default admin caller
            # satisfies it) — tenant AUTHORITATIVE from the verified token, the body trusted ONLY
            # for the slug VALUE. A well-formed `{slug}` body dispatches to
            # ConfigFieldsCrudService.set_form_slug (the harness's in-memory stand-in records it)
            # and answers 200 with the uniform {version, idempotent_replay} shape. The validate →
            # claim-marker → single-identity Change-Op mechanics (and the 422/409 reject/conflict
            # paths) have their own dedicated tests (test_config_fields_slug_author.py); the parity
            # point here is that the EDGE dispatches the slug body to the service (not a 404
            # no-route / 501 not-built). The literal /members/application-form/slug prefix is
            # declared BEFORE /{member_id}, so it never collides.
            (
                "set_application_form_slug",
                "POST",
                "/members/application-form/slug",
                {"slug": "h-dcn-aanmelden"},
                None,
                {200},
                {},
                "author the application form's public slug (members:admin, task 3.1)",
            ),
            # ── Application-form slug PREFIX author (slug-prefix SAM-owned) ──
            # The tenant's own public slug PREFIX author path (the SEC-4 stem every form slug must
            # sit under). Same members:admin gate + tenant-from-token contract as the slug route;
            # a well-formed `{prefix}` body dispatches to ConfigFieldsCrudService.set_public_prefix
            # (the stand-in records it) and answers 200. The validate → single-identity Change-Op
            # mechanics have dedicated tests (test_config_fields_slug_author.py); the parity point
            # is that the EDGE dispatches the prefix body to the service. The literal
            # /members/application-form/prefix is declared BEFORE /{member_id}, so it never collides.
            (
                "set_application_form_prefix",
                "POST",
                "/members/application-form/prefix",
                {"prefix": "h-dcn"},
                None,
                {200},
                {},
                "author the tenant's public slug prefix (members:admin, slug-prefix SAM-owned)",
            ),
            # The EXPLICIT application-form publish route (spec 12 Task 2.1, §C4/R5). Gate:
            # members:admin — the default admin caller satisfies it. The harness tenant has no
            # slug authored on config#fields, so the readiness gate refuses with the typed
            # NO_SLUG readiness refusal → a clear, admin-facing 409 (R5.4 show-don't-block). That
            # is the route ANSWERING AS DESIGNED (not a 404 no-route / 501 not-implemented): the
            # readiness gate is the real, testable behaviour of task 2.1; the live S3 write is
            # task 2.2 (dormant). The literal /members/application-form/publish prefix is declared
            # BEFORE /{member_id}, so it never collides.
            (
                "publish_application_form",
                "POST",
                "/members/application-form/publish",
                None,
                None,
                {409},
                {},
                "publish the application form — readiness-gated (409: no slug yet, task 2.1)",
            ),
            # ── Page look-and-feel — Layer-1 authoring (get / set) (spec 15 Task 8) ──
            # The admin-facing authoring surface for the application-form page's presentation
            # VALUES (the look_and_feel slice on config#fields). Gate: members:admin (the
            # default admin caller satisfies it), tenant AUTHORITATIVE from the verified token.
            # GET resolves the stored VALUES (absent → empty map = Layer-2 defaults); PUT
            # authors ONE attribute value via a single version-conditional Change-Op. Both
            # dispatch to the harness LookAndFeelSettingsService stand-in and answer 200. The
            # validation/placement + Change-Op mechanics have dedicated tests
            # (test_look_and_feel_*.py); the parity point is that the EDGE dispatches both
            # routes. The literal /members/look-and-feel is declared BEFORE /{member_id}.
            (
                "get_look_and_feel",
                "GET",
                "/members/look-and-feel",
                None,
                None,
                {200},
                {},
                "resolve the application form's stored look-and-feel VALUES (members:admin)",
            ),
            (
                "write_look_and_feel",
                "PUT",
                "/members/look-and-feel",
                {"attribute": "color_primary", "value": "#2D5F8A"},
                None,
                {200},
                {},
                "author one look-and-feel attribute value (members:admin, values-only)",
            ),
            # ── Membership lifecycle (5 h-dcn behaviours — transition routes retired) ──
            (
                "create_membership",
                "POST",
                "/members/API-1/memberships",
                {"membership_id": "MS-2", "status": "pending"},
                None,
                {200},
                {},
                "create a membership",
            ),
            (
                "list_memberships",
                "GET",
                "/members/API-1/memberships",
                None,
                None,
                {200},
                {},
                "list memberships",
            ),
            (
                "get_membership",
                "GET",
                "/members/API-1/memberships/MS-1",
                None,
                None,
                {200},
                {},
                "get one membership",
            ),
            (
                "update_membership",
                "PUT",
                "/members/API-1/memberships/MS-1",
                {"status": "suspended"},
                None,
                {200},
                {},
                "update a membership",
            ),
            (
                "delete_membership",
                "DELETE",
                "/members/API-1/memberships/MS-2",
                None,
                None,
                {200},
                {},
                "delete a membership",
            ),
            # ── Delegates (2 h-dcn behaviours) ──
            (
                "manage_delegates",
                "PUT",
                "/members/API-1/delegates",
                {"delegates": [{"email": "d@x.com"}]},
                None,
                {200},
                {},
                "manage delegates",
            ),
            (
                "send_delegate_invitation",
                "POST",
                "/members/API-1/delegates/invitations",
                {"delegate_email": "invite@x.com"},
                None,
                {200},
                {},
                "send delegate invitation",
            ),
            # ── Payments — member-scoped (1 h-dcn behaviour) ──
            (
                "get_member_payments",
                "GET",
                "/members/API-1/payments",
                None,
                None,
                {200},
                {},
                "get member payments",
            ),
            # ── Lidmaatschap Beheer catalog routes — RETIRED (03b CONTRACT, Task 10.5) ──
            # The five /membership-types catalog routes (list/get/create/update/deactivate) were
            # removed: membership_type owns its vocabulary as inline field options, authored and
            # read through the field-config surface (exercised in the data dimension), so there is
            # no standalone catalog route group to walk any more.
            # ── Member analytics-sets (new, F-012) ──
            # create first so the subsequent get/update/delete have an addressable id; the id
            # is server-generated, so those three target it via a mutable closure (see below).
            (
                "create_analytics_set",
                "POST",
                "/members/analytics-sets",
                {
                    "name": "Parity set",
                    "kind": "list",
                    "definition": {
                        "data_source": "members",
                        "group_columns": [],
                        "aggregate_measures": [],
                        "filters": {},
                    },
                },
                None,
                {200},
                {},
                "create a member analytics-set (empty group/measures, F-011)",
            ),
            (
                "list_analytics_sets",
                "GET",
                "/members/analytics-sets",
                None,
                None,
                {200},
                {},
                "list member analytics-sets",
            ),
            (
                "get_analytics_set",
                "GET",
                "/members/analytics-sets/__ASET_ID__",
                None,
                None,
                {200},
                {},
                "get one analytics-set",
            ),
            (
                "update_analytics_set",
                "PUT",
                "/members/analytics-sets/__ASET_ID__",
                {"name": "Parity set renamed"},
                None,
                {200},
                {},
                "update an analytics-set",
            ),
            # ── Analytics-set delivery block set/clear (new, pivot-output-actions R3 task
            # 3.3) ── Gate: members:export + existing scope (a stored delivery sends only what
            # the user could already export — no new permission, no audit-on-save). set then
            # clear, both BEFORE the delete below so the set still exists; the /delivery
            # sub-path is an extra segment past /{set_id} so it never collides.
            (
                "set_analytics_set_delivery",
                "PUT",
                "/members/analytics-sets/__ASET_ID__/delivery",
                {
                    "mode": "to_fixed",
                    "attachment": "csv",
                    "recipients": ["agent@example.com"],
                },
                None,
                {200},
                {},
                "store a saved set's delivery block (R3)",
            ),
            # ── Analytics-set DELIVER — run execute-and-deliver NOW (new,
            # pivot-output-actions R4 task 4.2) ── Gate: members:export + existing scope (same
            # as the delivery set/clear). Runs AFTER set_analytics_set_delivery (so the set now
            # carries a `to_fixed` block) and BEFORE clear/delete (so the block is still
            # present). The thin route delegates to the execute-and-deliver service — wired over
            # the harness's FAKE mail queue (never SQS) in install() — which resolves the set,
            # re-fetches rows (tenant-pinned), builds the output and ENQUEUES the send job(s),
            # then returns an ACCEPTED (202): the honest status for "enqueued, not yet sent"
            # (R4 — queued, not synchronous; the worker drains the queue later).
            (
                "deliver_analytics_set",
                "POST",
                "/members/analytics-sets/__ASET_ID__/deliver",
                None,
                None,
                {202},
                {},
                "run a saved set's stored delivery NOW — enqueues + returns 202 ACCEPTED (R4)",
            ),
            # ── Ad-hoc interactive send — stateless (new, mail-spec task 2.1) ──
            # The SIBLING of deliver_analytics_set: a stateless POST /members/mail/send that
            # carries the compose body itself (mode + current result rows + recipients /
            # template / attachment) rather than a saved set. Delegates to the SAME execute-
            # and-deliver service seam (send_ad_hoc) wired over the harness's FAKE mail queue in
            # install(), so it enqueues to the capturing queue (never SQS) and returns an
            # ACCEPTED (202). Gate: members:export (same as deliver). A minimal to_fixed body
            # (one recipient + a csv attachment) is enough for the route to answer 202. The
            # literal /members/mail/send path is disjoint from every /members/... route.
            (
                "send_ad_hoc_mail",
                "POST",
                "/members/mail/send",
                {
                    "mode": "to_fixed",
                    "attachment": "csv",
                    "recipients": ["agent@example.com"],
                    "result_rows": [{"personal": {"email": "a@example.com"}}],
                },
                None,
                {202},
                {},
                "send an ad-hoc compose NOW — enqueues + returns 202 ACCEPTED (R2)",
            ),
            (
                "list_mail_runs",
                "GET",
                "/members/mail-runs",
                None,
                None,
                {200},
                {},
                "list the tenant's send-run status records (R9)",
            ),
            (
                "get_mail_run",
                "GET",
                "/members/mail-runs/PARITY-RUN",
                None,
                None,
                {200},
                {},
                "get one send-run tally + failure drill-down (R9)",
            ),
            (
                "delete_mail_run",
                "DELETE",
                "/members/mail-runs/PARITY-RUN",
                None,
                None,
                {200},
                {},
                "manually delete a send-run status record (R9.6)",
            ),
            # ── Schedules (new, pivot-output-actions R5 task 5.2) ──
            # Gate: members:admin OR (members:write + ['*'] all-regions). The walkthrough's
            # default admin caller (Regio_All / _ADMIN_CAPS) satisfies it. A schedule can only
            # be CREATED for a set that HAS a delivery block (R5), so these run AFTER
            # set_analytics_set_delivery (the set now carries a `to_fixed` block) and BEFORE
            # clear/delete (so the block is still present). create first so get/update/delete
            # have an addressable id; the id is server-generated, so those three target it via
            # a mutable closure (mirrors the analytics-set / template id handling). The literal
            # /members/schedules prefix is declared BEFORE /{member_id}, so it never collides.
            (
                "create_schedule",
                "POST",
                "/members/schedules",
                {"set_id": "__ASET_ID__", "cron": "cron(0 9 1 * ? *)"},
                None,
                {200},
                {},
                "create a schedule for a set + delivery (R5)",
            ),
            (
                "list_schedules",
                "GET",
                "/members/schedules",
                None,
                None,
                {200},
                {},
                "list the tenant's schedules (R5)",
            ),
            (
                "get_schedule",
                "GET",
                "/members/schedules/__SCHEDULE_ID__",
                None,
                None,
                {200},
                {},
                "get a schedule by id (R5)",
            ),
            (
                "update_schedule",
                "PUT",
                "/members/schedules/__SCHEDULE_ID__",
                {"enabled": False},
                None,
                {200},
                {},
                "update a schedule (toggle enabled, R5)",
            ),
            (
                "delete_schedule",
                "DELETE",
                "/members/schedules/__SCHEDULE_ID__",
                None,
                None,
                {200},
                {},
                "delete a schedule (R5)",
            ),
            (
                "clear_analytics_set_delivery",
                "DELETE",
                "/members/analytics-sets/__ASET_ID__/delivery",
                None,
                None,
                {200},
                {},
                "clear a saved set's delivery block (R3)",
            ),
            (
                "delete_analytics_set",
                "DELETE",
                "/members/analytics-sets/__ASET_ID__",
                None,
                None,
                {200},
                {},
                "delete an analytics-set",
            ),
            # ── Per-user preferred list (new, R11.2) ──
            # Keyed server-side on the authenticated sub (user ≠ member, R11.1); an unset
            # list reads back empty refs. PUT is a full replace (one list per user). The
            # literal /preferred path is declared BEFORE /{set_id}, so it never collides.
            (
                "get_preferred_list",
                "GET",
                "/members/analytics-sets/preferred",
                None,
                None,
                {200},
                {},
                "get the caller's preferred list (empty when unset, R11.2)",
            ),
            (
                "save_preferred_list",
                "PUT",
                "/members/analytics-sets/preferred",
                {"refs": ["preset:membership-types"]},
                None,
                {200},
                {},
                "replace the caller's preferred list (full replace, one per user)",
            ),
            # ── Per-user column preferences (session-columns R6) ──
            # Keyed server-side on the authenticated sub (user ≠ member, R11.1); an unset
            # record reads back empty columns. PUT is a full replace (one per user). The
            # literal /column-preferences path is declared before /{member_id}.
            (
                "get_column_preferences",
                "GET",
                "/members/column-preferences",
                None,
                None,
                {200},
                {},
                "get the caller's chosen overview columns (empty when unset, R6.4)",
            ),
            (
                "save_column_preferences",
                "PUT",
                "/members/column-preferences",
                {"columns": ["years_member"]},
                None,
                {200},
                {},
                "replace the caller's chosen overview columns (full replace, one per user)",
            ),
            # ── Stored mail templates (new, pivot-output-actions R2 task 2.3) ──
            # Gate: members:export OR members:write. create first so the subsequent get/
            # update/delete have an addressable id; the id is server-generated, so those three
            # target it via a mutable closure (mirrors the analytics-set id handling). The
            # literal /members/templates path is declared BEFORE /{member_id}, so it never
            # collides.
            (
                "create_template",
                "POST",
                "/members/templates",
                {
                    "name": "Parity template",
                    "languages": {
                        "nl": {
                            "subject": "Dag {{first_name}}",
                            "body_html": "<p>Beste {{first_name}}</p>",
                        }
                    },
                },
                None,
                {200},
                {},
                "create a stored mail template (metadata + S3 body)",
            ),
            (
                "list_templates",
                "GET",
                "/members/templates",
                None,
                None,
                {200},
                {},
                "list the tenant's stored mail templates (metadata only)",
            ),
            (
                "get_template",
                "GET",
                "/members/templates/__TEMPLATE_ID__",
                None,
                None,
                {200},
                {},
                "get a stored mail template by id",
            ),
            (
                "update_template",
                "PUT",
                "/members/templates/__TEMPLATE_ID__",
                {"name": "Parity template renamed"},
                None,
                {200},
                {},
                "update a stored mail template",
            ),
            (
                "delete_template",
                "DELETE",
                "/members/templates/__TEMPLATE_ID__",
                None,
                None,
                {200},
                {},
                "delete a stored mail template (metadata + bodies)",
            ),
            # AI improve (members:admin). The OpenRouter transport is replaced by a canned
            # fake in the loop below (no network, no live key); the route is asserted to
            # answer 200 with the fake's content.
            (
                "ai_improve_template",
                "POST",
                "/members/templates/parity-template/ai-improve",
                {
                    "subject": "Dag {{first_name}}",
                    "body": "<p>Beste {{first_name}}</p>",
                    "instruction": "make it warmer",
                },
                None,
                {200},
                {},
                "improve a mail template with a free AI model (fake transport, no network)",
            ),
        ]

        # The analytics-set id is server-generated by the create route, so the get/update/
        # delete checks reference a placeholder path that is resolved to the created id once
        # the create check has run (keeps the checklist declarative while honouring the opaque
        # server-chosen id — mirrors how member fixtures are addressed by a known id).
        analytics_set_id: dict[str, str] = {}
        # The template id is likewise server-generated by the create route; the get/update/
        # delete checks reference a placeholder resolved to the created id once create has run.
        template_id: dict[str, str] = {}
        # The schedule id is likewise server-generated by the create_schedule route; the get/
        # update/delete checks reference a placeholder resolved to the created id once create
        # has run (mirrors the analytics-set / template id handling, R5).
        schedule_id: dict[str, str] = {}

        for name, method, path, body, _q, expected, extra_kwargs, note in checks:
            if "__ASET_ID__" in path:
                path = path.replace(
                    "__ASET_ID__", analytics_set_id.get("id", "missing")
                )
            if "__TEMPLATE_ID__" in path:
                path = path.replace("__TEMPLATE_ID__", template_id.get("id", "missing"))
            if "__SCHEDULE_ID__" in path:
                path = path.replace("__SCHEDULE_ID__", schedule_id.get("id", "missing"))
            # The create_schedule body references the server-generated analytics-set id (R5 —
            # a schedule names the set it runs); resolve the body placeholder too, not just the
            # path, so the schedule points at the real (delivery-bearing) set.
            if isinstance(body, Mapping) and body.get("set_id") == "__ASET_ID__":
                body = {**body, "set_id": analytics_set_id.get("id", "missing")}
            if name == "ai_improve_template":
                resp = self._call_ai_improve(method, path, body, extra_kwargs)
            else:
                resp = self.call(method, path, body=body, **extra_kwargs)
            if name == "create_analytics_set" and resp["statusCode"] == 200:
                analytics_set_id["id"] = self.data(resp)["set_id"]
            if name == "create_template" and resp["statusCode"] == 200:
                template_id["id"] = self.data(resp)["template_id"]
            if name == "create_schedule" and resp["statusCode"] == 200:
                schedule_id["id"] = self.data(resp)["schedule_id"]
            status = resp["statusCode"]
            # A route "answered as designed" when the status is in the expected set and is
            # neither a routing miss (404 where a route should exist) nor a 501 stub.
            answered = status in expected and status != 501
            report.record(
                d,
                note,
                name,
                Outcome.PASS if answered else Outcome.FAIL,
                f"{method} {path} → {status} (expected one of {sorted(expected)})",
            )

        # Verify the checklist covered every declared route exactly once — the report is the
        # union of h-dcn's behaviours, so a missing route is a parity gap.
        declared = set(route_names())
        covered = {c.migrated_route for c in report.by_dimension(d)}
        missing = declared - covered
        report.record(
            d,
            "every declared route is exercised",
            None,
            Outcome.PASS if not missing else Outcome.FAIL,
            f"{len(covered)}/{len(declared)} routes exercised; missing={sorted(missing)}",
        )

        # Look & feel / UX parity (the frontend renders the same, invitation email delivery,
        # export file formatting) can only be confirmed by a human walkthrough — flagged for
        # task 6.2's hands-on review, not asserted here.
        report.record(
            d,
            "frontend look & feel / UX parity",
            None,
            Outcome.MANUAL,
            "requires hands-on review (task 6.2): the module serves the contract; the "
            "presentation-only frontend rendering is confirmed by a human walkthrough",
        )

    # ── Dimension 4: workflow (lifecycle end-to-end through the engine) ─────────────────
    def walk_workflow(self, report: ParityReport) -> None:
        """Walk a member's status change as an ORDINARY field edit (engine retired).

        retire-members-status-lifecycle-engine (design §A/§F): the membership lifecycle state
        engine is gone. ``status`` is now a plain, tenant-driven OPEN enum changed via an
        ordinary ``update_membership`` (PUT) — ANY value → ANY value, with no transition
        graph, guards, approval flag, or transition route. This dimension-4 walk therefore
        proves exactly that: a status change the old graph forbade (e.g. ``active →
        application``) now succeeds as a plain field edit and persists.
        """
        d = Dimension.WORKFLOW
        mid = "WF-1"
        # Seed a member + membership at an arbitrary starting status, addressable by "WF-1"
        # (the create ROUTE mints its own uuid — s5k; the status edit below is what this
        # dimension exercises).
        record = self.valid_member_body(
            mid, region=self.region, member_number="W-1001", status="active"
        )
        record["overlay"] = {**record.get("overlay", {}), "motor": "Honda CB500"}
        record["tenant_id"] = self.tenant_id
        self.repo.save_member(self.tenant_id, record)
        self.call(
            "POST",
            f"/members/{mid}/memberships",
            body={"membership_id": "MS-1", "status": "active"},
        )

        def current_status() -> str | None:
            resp = self.call(
                "GET", f"/members/{mid}/memberships/MS-1", groups=("Regio_All",)
            )
            if resp["statusCode"] != 200:
                return None
            return self.data(resp).get("status")

        # A status change the OLD engine graph forbade (active → application, an undeclared
        # "backwards" edge) is now an ordinary field edit via update_membership → 200, and the
        # new value persists. No graph, no guard, no approval flag.
        resp = self.call(
            "PUT", f"/members/{mid}/memberships/MS-1", body={"status": "application"}
        )
        report.record(
            d,
            "status change active→application is a plain field edit (no engine)",
            "update_membership",
            Outcome.PASS
            if resp["statusCode"] == 200 and current_status() == "application"
            else Outcome.FAIL,
            f"PUT status active→application → {resp['statusCode']} (expected 200), "
            f"status now {current_status()!r}",
        )

        # A tenant-authored status value the old CLOSED set rejected (e.g. "died"/Overleden) is
        # accepted as a plain any→any edit — the open-enum behaviour the retirement delivers.
        resp = self.call(
            "PUT", f"/members/{mid}/memberships/MS-1", body={"status": "died"}
        )
        report.record(
            d,
            "status change to a tenant-authored value (open enum) succeeds",
            "update_membership",
            Outcome.PASS
            if resp["statusCode"] == 200 and current_status() == "died"
            else Outcome.FAIL,
            f"PUT status → 'died' → {resp['statusCode']} (expected 200), "
            f"status now {current_status()!r}",
        )

    # ── Orchestration ──────────────────────────────────────────────────────────────────
    def run(self) -> ParityReport:
        """Walk all four R7.1 dimensions and return the assembled parity report.

        Installs the wired service for the duration of the walk (context-managed) so the
        module edge dispatches into the harness's in-memory service + repository. Each
        dimension walker appends its route-by-route / behaviour-by-behaviour checks.
        """
        report = ParityReport(tenant_id=self.tenant_id, region=self.region)
        with self:
            self.walk_authz(report)
            self.walk_data(report)
            self.walk_api_contract(report)
            self.walk_workflow(report)
        return report


def run_parity_walkthrough(
    tenant_id: str = PILOT_TENANT, region: str = PILOT_REGION
) -> ParityReport:
    """Build + run the parity walkthrough for the pilot tenant/region and return the report.

    The single entry point a runnable script or a test can call. Constructs a fresh
    :class:`MembersParityHarness` (in-memory, no live AWS/Google/h-dcn-app) and walks all
    four dimensions.
    """
    return MembersParityHarness(tenant_id=tenant_id, region=region).run()
