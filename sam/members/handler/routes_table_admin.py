"""Member-admin + config surface (CRUD, config writes, fees, slug/prefix, look-and-feel).
Part of the route map: one cohesion slice of the table, composed by
``routes_table.ROUTES`` in ORIGINAL DECLARATION ORDER (task 14 split).
"""

from __future__ import annotations

from ._routes_spec import (
    CAP_MEMBERS_ADMIN,
    CAP_MEMBERS_EXPORT,
    CAP_MEMBERS_READ,
    CAP_MEMBERS_WRITE,
    HttpMethod,
    RouteGroup,
    RouteSpec,
)

ROUTES: tuple[RouteSpec, ...] = (
    # ── Member CRUD (8) ──────────────────────────────────────────────────────────────
    RouteSpec(
        name="create_member",
        method=HttpMethod.POST,
        path="/members",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_WRITE,
        self_service=False,
        summary="Create a new member for the current tenant.",
    ),
    RouteSpec(
        name="list_members",
        method=HttpMethod.GET,
        path="/members",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_READ,
        self_service=False,
        summary="List members for the current tenant (scope-filtered).",
    ),
    RouteSpec(
        name="list_members_filtered",
        method=HttpMethod.POST,
        path="/members/search",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_READ,
        self_service=False,
        summary="List members with server-side filters (scope-filtered).",
    ),
    RouteSpec(
        name="export_members",
        method=HttpMethod.GET,
        path="/members/export",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_EXPORT,
        self_service=False,
        summary="Export the tenant's members (scope-filtered).",
    ),
    RouteSpec(
        name="get_self",
        method=HttpMethod.GET,
        path="/members/me",
        group=RouteGroup.MEMBER,
        capability=None,
        self_service=True,
        summary="Get the calling member's own record.",
    ),
    RouteSpec(
        name="get_field_config",
        method=HttpMethod.GET,
        path="/members/field-config",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_READ,
        self_service=True,
        summary=(
            "Resolved field config (fixed ⊕ overlay) for the current tenant, incl. the "
            "membership_type dropdown = the tenant's active catalog entries."
        ),
    ),
    # ── Application Form Builder — live preview is IN-BROWSER (spec 12, redesign C / R3) ──
    #
    # The former server-side preview route `POST /members/application-preview` (spec 11 R7.2) has
    # been RETIRED. Preview is now entirely in-browser: the builder feeds its WORKING draft through
    # a pure client filter that reproduces `get_public_field_config`'s applicant-facing selection and
    # renders it with the shared `ApplicationFormRenderer` — no server round-trip, no debounce
    # (spec 12 design §C2 / D4, task 5.2). The PUBLIC `get_public_field_config` read + the publish
    # path remain the authoritative server filter; only the authenticated preview round-trip is gone.
    #
    # ── Config write — SAM-owned config#* rows (spec 02, Task 1.6) ───────────────────
    #
    # The single WRITE entry point for the three SAM-owned governance_projection config rows
    # (`config#fields` / `config#scope` / `config#mail`). The frontend PUTs
    # `/members/config/{configId}`; the edge verifies the bearer JWT, resolves `tenant_id` from
    # the verified token (NEVER the body), enforces the Tenant_Admin entitlement, and the
    # dispatch validates `configId ∈ {scope, mail}` (reject `fields`/`views`/unknown with a 400,
    # no write) before delegating to the config-write domain service (Component 1/2, design §API).
    #
    # `config#fields` is DELIBERATELY NOT served by this generic whole-object door (spec 03 Task
    # 7.1 — R1.5/R11.1): the dangerous whole-row `put_config` replace is structurally unreachable
    # from a client here; `config#fields` writes go ONLY through the Change-Op route below
    # (`write_config_fields` → `apply_ops`). This is belt-and-braces with the literal-route-wins
    # ordering — even a request that somehow reaches this generic branch with `configId=fields` is
    # rejected with a 400 before any `put_config`. `scope`/`mail` keep their whole-object contract.
    #
    # Gate (design §API contract): Tenant_Admin for the resolved tenant_id → `members:admin`
    # (CAP_MEMBERS_ADMIN), the module's admin capability. A single-capability gate, NOT an
    # any-of and NOT self-service — authoring tenant config is an administrative concern (like
    # the catalog writes / delete_member, which are also admin-gated). Authoring the row is
    # never something a plain member/write caller may do.
    #
    # The literal `/members/config` prefix (two segments past `/members/`) is disjoint from the
    # single-segment `/members/{member_id}` and from every other `/members/...` literal route
    # (analytics-sets / templates / schedules / mail / field-config / column-preferences / me /
    # search / export), so there is no (method, path) collision or shadowing. DECLARED BEFORE
    # the `{member_id}` routes so the literal prefix matches first (the router returns the first
    # matching route in declaration order for a method).
    #
    # ── config#fields CHANGE-OP write (spec 03 Task 2.7 — design-review Q7a) ─────────
    #
    # The LITERAL `PUT /members/config/fields` route carries a **Change-Op list** body — a list
    # of identity-keyed ops (`set_field` / `set_field_application` / `reset_field` /
    # `delete_field` / `set_group` / `delete_group`), each with its domain identity + attrs — NOT
    # a whole overlay. The edge dispatches each op to the matching `ConfigFieldsCrudService`
    # method (which decides storage placement server-side and issues a single version-conditional
    # `update_item` path write, so a partial payload can NEVER truncate the catalog — spec 03
    # root cause). The whole-overlay body is NO LONGER accepted on this route.
    #
    # DECLARED BEFORE `write_config` (the `/members/config/{configId}` generic route): both are
    # PUT and `/members/config/fields` ALSO matches `{configId}=fields`, so the LITERAL must win
    # (the router returns the first matching route in declaration order for a method). The generic
    # `write_config` still serves `scope`/`mail`. Because the literal `/members/config/fields`
    # route wins, a `PUT /members/config/fields` ALWAYS resolves HERE (write_config_fields), never
    # to the generic door — so the stale-SPA deprecation guard (Task 5.3a, design Slice 3) lives
    # in the Change-Op dispatch (`_dispatch_config_fields_ops`): a cached old bundle that sends the
    # retired whole-overlay body (`fields`/`overrides`/`fixed_overrides`/`functional_groups`/
    # `field_overlay`, no `ops` list) is rejected with a distinct `StaleClientBundleError` → a
    # caller-safe 409 `errors.api.staleClient` "reload the app", NOT the generic empty-ops 400.
    #
    # Gate: members:admin (Tenant_Admin), same as `write_config` — authoring field config is an
    # administrative concern; `tenant_id` is resolved from the verified token (NEVER the body,
    # steering 39), a single-capability gate (not any-of, not self-service).
    RouteSpec(
        name="write_config_fields",
        method=HttpMethod.PUT,
        path="/members/config/fields",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_ADMIN,
        self_service=False,
        summary=(
            "Apply a Change-Op list to config#fields (set_field / set_field_application / "
            "reset_field / delete_field / set_group / delete_group); server-owned placement, "
            "version-conditional. Gate: members:admin (Tenant_Admin)."
        ),
    ),
    # ── Fee catalog READ — the TenantAdmin fee editor's load (spec 50, R14) ────────────
    #
    # GET /members/config/membership_fees — the SAME `config#membership_fees` record the derived
    # `membership_fee` calculated field consumes, returned in the reader's shape so the editor can
    # seed its per-type rows. Gate: members:admin (Tenant_Admin) — fee authoring is an
    # administrative concern (like `write_config`), so its READ is admin-gated too; `tenant_id`
    # comes from the verified token, never the query/body (steering 39). The literal path is
    # distinct from the PUT-only `/members/config/{configId}` generic door (no method collision).
    RouteSpec(
        name="get_membership_fees",
        method=HttpMethod.GET,
        path="/members/config/membership_fees",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_ADMIN,
        self_service=False,
        summary=(
            "Read the tenant's fee catalog (config#membership_fees) for the TenantAdmin fee "
            "editor; one row per membership type. Gate: members:admin (Tenant_Admin)."
        ),
    ),
    RouteSpec(
        name="write_config",
        method=HttpMethod.PUT,
        path="/members/config/{configId}",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_ADMIN,
        self_service=False,
        summary=(
            "Write a SAM-owned config row (configId ∈ {scope, mail}); rejects "
            "fields/views/unknown with 400, no write (config#fields is Change-Op-only, "
            "spec 03 Task 7.1). Gate: members:admin (Tenant_Admin)."
        ),
    ),
    # ── Application-form SLUG author/change (bugfix-slug-lifecycle task 3.1) ──────────
    #
    # The MISSING client-reachable SAM slug WRITE (bugfix defect B). A `members:admin`-gated
    # POST carrying `{"slug": "<slug>" | null}` that authors / changes / clears the application
    # form's own public `slug` on `config#fields`. The edge verifies the JWT, resolves
    # `tenant_id` from the verified token (NEVER the body — steering 39), enforces members:admin,
    # and delegates to `ConfigFieldsCrudService.set_form_slug`, which validates (format/reserved
    # then SEC-4 prefix-ownership), claims the shared `_slugs/{slug}` marker, and persists the
    # slug via a SINGLE identity Change-Op (an explicit `null` CLEARS it). publish-state
    # (`published_*`) is carried through by construction, never authored here.
    #
    # This is DISTINCT from `publish_application_form`: publish CLAIMS an already-stored slug; this
    # route AUTHORS one in the first place (so a no-SAM-slug tenant like h-dcn can clear the
    # publish NO_SLUG readiness gate from the SAM plane). The literal `/members/application-form/`
    # prefix is disjoint from `/members/{member_id}` and every other `/members/...` literal, and
    # the `.../slug` leaf is distinct from the `.../publish` leaf — no (method, path) collision.
    #
    # Gate: members:admin (Tenant_Admin) — authoring a tenant's public address is an
    # administrative concern (mirrors write_config / the catalog writes), never self-service.
    RouteSpec(
        name="set_application_form_slug",
        method=HttpMethod.POST,
        path="/members/application-form/slug",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_ADMIN,
        self_service=False,
        summary=(
            "Author / change / clear the application-form public slug on config#fields "
            "(body {slug: str | null}); validates format + SEC-4 prefix-ownership, claims "
            "_slugs/{slug}, persists via an identity Change-Op. Gate: members:admin "
            "(Tenant_Admin)."
        ),
    ),
    # ── Application-form slug PREFIX author (slug-prefix SAM-owned) ───────────────────
    #
    # The tenant's own public slug PREFIX (e.g. "h-dcn") — the stem under which every authored
    # form slug must sit (SEC-4 prefix-ownership). SAM-OWNED: persisted as config#fields.public_prefix
    # via ConfigFieldsCrudService.set_public_prefix (an identity Change-Op; null/blank CLEARS it).
    # The prefix is read by get_public_prefix off the SAME config#fields row — Flask no longer
    # stores or projects it. Same (method, path) disjointness + members:admin gate rationale as
    # the slug route above; `tenant_id` is AUTHORITATIVE from the verified token, never the body.
    RouteSpec(
        name="set_application_form_prefix",
        method=HttpMethod.POST,
        path="/members/application-form/prefix",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_ADMIN,
        self_service=False,
        summary=(
            "Author / change / clear the tenant's SAM-owned public slug prefix on "
            "config#fields (body {prefix: str | null}); validates slug-safe format, persists "
            "via an identity Change-Op. Gate: members:admin (Tenant_Admin)."
        ),
    ),
    # ── Page look-and-feel — Layer-1 authoring (get / set / copy) (spec 15 Task 8) ───
    #
    # The Layer-1 `Look_And_Feel_Capability` authoring surface (design C3 / C6, DD-2): the admin
    # reads and authors the application-form PAGE's presentation VALUES — the distinct named
    # `look_and_feel` slice on `config#fields` — never generated CSS (that is Layer 2). Two thin
    # routes back it:
    #   * GET  /members/look-and-feel — resolve the tenant's current stored VALUES (absent slice
    #     / key → empty map; Layer 2 then applies its own SAM-owned defaults, Req 3.3/4.4/5.4);
    #   * PUT  /members/look-and-feel — author ONE attribute value OR copy a page's values onto
    #     another (one body carries the action: `{attribute, value}` to set/clear, `{op:"copy",
    #     source_page, target_page}` to snapshot). The write is a single version-conditional
    #     Change-Op via `LookAndFeelSettingsService` → the shared `config#fields` `apply_ops`
    #     seam, so untouched attributes / unrelated slices survive by construction (steering 39).
    #
    # The literal `/members/look-and-feel` path (one segment past `/members/`) is disjoint from
    # `/members/{member_id}` and from every other `/members/...` literal (application-form /
    # config / analytics-sets / templates / schedules / mail / field-config / column-preferences
    # / me / search / export), so there is no (method, path) collision or shadowing. DECLARED
    # BEFORE the `{member_id}` routes so the literal prefix matches first (the router returns the
    # first matching route in declaration order for a method).
    #
    # Gate: members:admin (Tenant_Admin), same as write_config / slug / prefix — authoring a
    # tenant's page presentation is an administrative concern, never self-service. `tenant_id` is
    # AUTHORITATIVE from the verified token, NEVER the body (verify-before-trust, steering 39); a
    # rogue body tenant can never redirect the read/author target. The GET is admin-gated too (the
    # authoring surface, not the applicant-facing published page — that is served by publish).
    RouteSpec(
        name="get_look_and_feel",
        method=HttpMethod.GET,
        path="/members/look-and-feel",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_ADMIN,
        self_service=False,
        summary=(
            "Resolve the application-form page's stored look-and-feel VALUES (the look_and_feel "
            "slice on config#fields; absent → empty = Layer-2 defaults). VALUES only, never CSS. "
            "Gate: members:admin (Tenant_Admin), verified tenant."
        ),
    ),
    RouteSpec(
        name="write_look_and_feel",
        method=HttpMethod.PUT,
        path="/members/look-and-feel",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_ADMIN,
        self_service=False,
        summary=(
            "Author ONE look-and-feel attribute value ({attribute, value}; null clears) OR copy "
            "({op:'copy', source_page, target_page}) via a single version-conditional Change-Op "
            "into the look_and_feel slice. Gate: members:admin (Tenant_Admin), verified tenant."
        ),
    ),
)
