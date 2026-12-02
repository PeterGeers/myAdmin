"""Analytics / mail surface (sets, delivery, deliver, templates, schedules, mail runs)
plus column preferences and the publish action. Part of the route map: one
cohesion slice of the table, composed by ``routes_table.ROUTES`` in ORIGINAL
DECLARATION ORDER (task 14 split).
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
    # ── Column preferences — per-user overview columns (session-columns R6) ──────────
    #
    # The per-user chosen-column list for the Members overview, mirroring the preferred-list
    # route pair end to end. Keyed by the verified ``sub`` at the edge (NOT a path param, NOT a
    # body owner — user ≠ member, R11.1). DECLARED BEFORE the ``/members/{member_id}`` routes so
    # the LITERAL ``column-preferences`` segment wins over the ``{member_id}`` placeholder (the
    # router returns the first matching route in declaration order for a method); the literal
    # path is also disjoint from the ``/members/analytics-sets...`` and other ``/members/...``
    # literal routes. GET = members:read; PUT = members:export OR members:write (R6.3 — any user
    # who can run/export sets may curate their own columns).
    RouteSpec(
        name="get_column_preferences",
        method=HttpMethod.GET,
        path="/members/column-preferences",
        group=RouteGroup.ANALYTICS,
        capability=CAP_MEMBERS_READ,
        self_service=False,
        summary=(
            "Get the calling user's chosen overview columns (empty when unset, R6.4)."
        ),
    ),
    RouteSpec(
        name="save_column_preferences",
        method=HttpMethod.PUT,
        path="/members/column-preferences",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_EXPORT, CAP_MEMBERS_WRITE),
        self_service=False,
        summary=(
            "Replace the calling user's chosen overview columns (ordered field keys, R6.5). "
            "Gate: members:export OR members:write."
        ),
    ),
    # ── Analytics-sets — CRUD (5), F-012 ───────────────────────────────────────────
    #
    # Tenant-scoped member analytics-sets: saved pivot/list definitions owned by the Members
    # module (DynamoDB), replacing the Flask /api/pivot/models store. The literal
    # `/members/analytics-sets` prefix is disjoint from `/members/{member_id}` and the other
    # `/members/...` literal routes (field-config, export, me, search) so no (method, path)
    # collision or shadowing. DECLARED BEFORE the `{member_id}` routes so the literal prefix
    # matches FIRST (the router returns the first matching route in declaration order for a
    # method).
    #
    # Gates (R11.3 — any-of): the analytics-set surface is NOT admin-only. Reads use
    # `members:read`. CREATE is allowed for an EXPORT user OR a CRUD/write user
    # (`members:export` | `members:write`). EDIT/DELETE of a (shared) set is allowed for a
    # CRUD/write user OR a tenant admin (`members:write` | `members:admin`) — not restricted to
    # the set's creator (`created_by` is attribution only). A predefined (code) preset has no
    # stored item and is never a DELETE/UPDATE target.
    RouteSpec(
        name="create_analytics_set",
        method=HttpMethod.POST,
        path="/members/analytics-sets",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_EXPORT, CAP_MEMBERS_WRITE),
        self_service=False,
        summary=(
            "Create a member analytics-set (saved pivot/list definition, F-012). "
            "Gate: members:export OR members:write (R11.3)."
        ),
    ),
    RouteSpec(
        name="list_analytics_sets",
        method=HttpMethod.GET,
        path="/members/analytics-sets",
        group=RouteGroup.ANALYTICS,
        capability=CAP_MEMBERS_READ,
        self_service=False,
        summary="List the tenant's member analytics-sets (the shared library).",
    ),
    # Per-user PREFERRED LIST (R11.2 layer 2). Keyed by the verified sub at the edge (NOT a
    # path param). DECLARED BEFORE the `/{set_id}` routes so the LITERAL `preferred` segment
    # wins over the `{set_id}` placeholder (the router returns the first matching route in
    # declaration order for a method). GET = members:read; PUT = members:export OR members:write
    # (R11.3 — any user who can run/create sets may curate their own preferred list).
    RouteSpec(
        name="get_preferred_list",
        method=HttpMethod.GET,
        path="/members/analytics-sets/preferred",
        group=RouteGroup.ANALYTICS,
        capability=CAP_MEMBERS_READ,
        self_service=False,
        summary="Get the calling user's preferred analytics-set list (empty when unset, R11.2).",
    ),
    RouteSpec(
        name="save_preferred_list",
        method=HttpMethod.PUT,
        path="/members/analytics-sets/preferred",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_EXPORT, CAP_MEMBERS_WRITE),
        self_service=False,
        summary=(
            "Replace the calling user's preferred analytics-set list (ordered tagged refs, "
            "R11.2). Gate: members:export OR members:write."
        ),
    ),
    RouteSpec(
        name="get_analytics_set",
        method=HttpMethod.GET,
        path="/members/analytics-sets/{set_id}",
        group=RouteGroup.ANALYTICS,
        capability=CAP_MEMBERS_READ,
        self_service=False,
        summary="Get a single member analytics-set by its set_id (404 if absent).",
    ),
    RouteSpec(
        name="update_analytics_set",
        method=HttpMethod.PUT,
        path="/members/analytics-sets/{set_id}",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_WRITE, CAP_MEMBERS_ADMIN),
        self_service=False,
        summary=(
            "Update a member analytics-set by its set_id (404 if absent). "
            "Gate: members:write OR members:admin (R11.3)."
        ),
    ),
    RouteSpec(
        name="delete_analytics_set",
        method=HttpMethod.DELETE,
        path="/members/analytics-sets/{set_id}",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_WRITE, CAP_MEMBERS_ADMIN),
        self_service=False,
        summary=(
            "Delete a member analytics-set (hard delete; 404 if absent). "
            "Gate: members:write OR members:admin (R11.3)."
        ),
    ),
    # ── Analytics-set DELIVERY block — set/clear (2), R3 (pivot-output-actions 3.3) ──
    #
    # The optional stored "what to do with the result" block on a saved set (design §2.1/§3).
    # Two routes set / clear it on an EXISTING set (the delivery block is an additive field on
    # the `analyticsset#<set_id>` item — task 3.1/3.2 — not a new record type). The literal
    # `/delivery` sub-path carries an EXTRA segment past `/{set_id}`, so it can never collide
    # with (or be shadowed by) the `/{set_id}` CRUD routes; it is also disjoint from the
    # `preferred` literal. Declared right after the set CRUD for cohesion.
    #
    # Gate (R3, design §3/§8): `members:export` + the EXISTING scope — the SAME gate the
    # analytics-set surface already carries. A stored delivery can only send what the user
    # could already export within their scope, so it introduces NO new permission and NO
    # audit-on-save (normal send-time auditing per R4 still applies, elsewhere). This is the
    # single-capability `members:export` gate (not an any-of), distinct from the create
    # (export OR write) / edit (write OR admin) gates: storing a delivery is an export-class
    # action, so export alone is both necessary and sufficient.
    RouteSpec(
        name="set_analytics_set_delivery",
        method=HttpMethod.PUT,
        path="/members/analytics-sets/{set_id}/delivery",
        group=RouteGroup.ANALYTICS,
        capability=CAP_MEMBERS_EXPORT,
        self_service=False,
        summary=(
            "Set/replace a saved set's stored delivery block (R3; 404 if the set is absent, "
            "422 on an invalid block). Gate: members:export + existing scope."
        ),
    ),
    RouteSpec(
        name="clear_analytics_set_delivery",
        method=HttpMethod.DELETE,
        path="/members/analytics-sets/{set_id}/delivery",
        group=RouteGroup.ANALYTICS,
        capability=CAP_MEMBERS_EXPORT,
        self_service=False,
        summary=(
            "Clear a saved set's stored delivery block (set delivery back to None, R3; "
            "404 if the set is absent). Gate: members:export + existing scope."
        ),
    ),
    # ── Analytics-set DELIVER — run execute-and-deliver NOW (1), R4 (task 4.2) ───────
    #
    # The interactive "run this set's stored delivery now" action (design §3/§4). It invokes
    # the execute-and-deliver service (task 4.1), which resolves the set, builds the send
    # job(s), and ENQUEUES them to the SQS send queue (`members-mail-send[-test]`); a worker
    # Lambda (task 4.3/4.4 — the consumer side) drains the queue and performs the actual SES
    # send. The route is THIN (steering 35): it never blocks on the send — it returns an
    # ACCEPTED (202-style, enqueued) result, so a long per-recipient run cannot time out the
    # request (R4: queued, not synchronous).
    #
    # The literal `/deliver` sub-path carries an EXTRA segment past `/{set_id}` (exactly like
    # `/delivery`), so it can never collide with or be shadowed by the `/{set_id}` CRUD routes;
    # it is disjoint from the `preferred` + `delivery` literals. Declared right after the
    # delivery set/clear routes for cohesion.
    #
    # Gate (R4, design §3/§8): `members:export` + the EXISTING scope — the SAME gate the
    # stored delivery (set/clear, task 3.3) carries. A send can only dispatch what the user
    # could already export within their scope, so it introduces NO new permission (normal
    # send-time auditing per R4 happens in the worker). Single-capability `members:export`,
    # matching the delivery set/clear gate.
    RouteSpec(
        name="deliver_analytics_set",
        method=HttpMethod.POST,
        path="/members/analytics-sets/{set_id}/deliver",
        group=RouteGroup.ANALYTICS,
        capability=CAP_MEMBERS_EXPORT,
        self_service=False,
        summary=(
            "Run a saved set's stored delivery NOW — enqueues the send job(s) and returns an "
            "ACCEPTED (202) result (R4; 404 if the set is absent, 422 if it has no delivery "
            "block). Gate: members:export + existing scope."
        ),
    ),
    # ── Ad-hoc interactive send — stateless (1), R2 (mail-spec task 2.1) ──────────────
    #
    # The SIBLING of the saved-set `deliver` route (design "two thin routes, ONE shared send
    # service"). Where `/deliver` runs a SAVED set + its stored delivery block, this stateless
    # route carries the COMPOSE body itself — the current result rows + the typed recipients /
    # template / attachment (an `AdHocMailBody`, mail-spec task 2.2) — so the interactive
    # `per_recipient` compose can send WITHOUT first saving a set. Both routes delegate to the
    # ONE execute-and-deliver service (`send_ad_hoc` here, `execute_and_deliver` there),
    # converging on the SAME pre-send certification gate, fan-out, MailJob shape, and MailQueue.
    #
    # The LITERAL `/members/mail/send` path is disjoint from `/members/{member_id}` (the first
    # segment past `/members/` is the literal `mail`, which is matched by its own route before
    # the `{member_id}` placeholder could capture it — the router returns the first matching
    # route in declaration order, and this is declared BEFORE the `{member_id}` routes) and from
    # every other `/members/...` literal (analytics-sets / templates / schedules / field-config /
    # export / me / search / column-preferences / membership-types), so there is no (method,
    # path) collision or shadowing.
    #
    # Gate (R2, design §3/§8): `members:export` — the SAME single-capability gate the saved-set
    # `deliver` route carries. An ad-hoc send can only dispatch what the user could already
    # export within their scope, so it introduces NO new permission; it is an export-class
    # action (export alone is both necessary and sufficient), matching the deliver gate.
    RouteSpec(
        name="send_ad_hoc_mail",
        method=HttpMethod.POST,
        path="/members/mail/send",
        group=RouteGroup.ANALYTICS,
        capability=CAP_MEMBERS_EXPORT,
        self_service=False,
        summary=(
            "Send an ad-hoc interactive compose NOW (current result rows + typed recipients / "
            "template / attachment) — enqueues the send job(s) and returns an ACCEPTED (202) "
            "result (R2; 422 on a malformed body or an un-certified tenant). Gate: "
            "members:export + existing scope."
        ),
    ),
    # ── Send-run STATUS — read (2), R9 (mail-spec task 3.2) ──────────────────────────
    #
    # The pull-model status/history SURFACE (R9.6): the React screen READS the send-run
    # records the enqueue path + worker write (task 3.1) and renders them — a list of runs
    # ("Newsletter — 198 sent, 2 failed") with per-run drill-down to the FAILURE sub-records.
    # TWO thin reads back it: a LIST of the tenant's runs, and a SINGLE run + its failures.
    # Both are keyed by `tenant_id` in the repository (Property 3 — no cross-tenant read); the
    # ROLE-SCOPING (R9.3 — a plain user sees only their OWN sends, a Tenant_Admin sees ALL the
    # tenant's) is resolved in the dispatch from the verified sub + the members:admin
    # entitlement, then applied by the thin MailRunStatusService (the handler stays thin).
    #
    # The literal `/members/mail-runs` prefix is disjoint from `/members/{member_id}` (the
    # first segment past `/members/` is the literal `mail-runs`, matched by its own route
    # before the `{member_id}` placeholder could capture it — the router returns the first
    # matching route in declaration order, and these are declared BEFORE the `{member_id}`
    # routes) and from every other `/members/...` literal (analytics-sets / templates /
    # schedules / mail / field-config / export / me / search / column-preferences /
    # membership-types), so there is no (method, path) collision or shadowing. `mail-runs`
    # (hyphen) is also distinct from the `mail` literal (`/members/mail/send`), so neither
    # shadows the other.
    #
    # Gate (R9, design §Components): `members:export` + the active tenant — the SAME mail
    # capability the send routes carry. Reading the status of a send is a mail-class action
    # for anyone who could trigger a send; it introduces NO new permission. The user-vs-admin
    # SCOPING is NOT a capability gate (both a plain export user and an admin pass the gate) —
    # it is the data-visibility narrowing applied AFTER the gate, in the dispatch/service.
    RouteSpec(
        name="list_mail_runs",
        method=HttpMethod.GET,
        path="/members/mail-runs",
        group=RouteGroup.ANALYTICS,
        capability=CAP_MEMBERS_EXPORT,
        self_service=False,
        summary=(
            "List the send-run status records (R9.2/R9.6) — a plain user sees only their OWN "
            "sends (triggered_by == sub), a Tenant_Admin sees ALL the tenant's. "
            "Gate: members:export + active tenant; role-scoped by members:admin."
        ),
    ),
    RouteSpec(
        name="get_mail_run",
        method=HttpMethod.GET,
        path="/members/mail-runs/{run_id}",
        group=RouteGroup.ANALYTICS,
        capability=CAP_MEMBERS_EXPORT,
        self_service=False,
        summary=(
            "Get one send-run's tally + its per-recipient FAILURE drill-down (R9.2), subject "
            "to the same scope: a plain user may drill only into their OWN run (else 404, no "
            "probe), a Tenant_Admin into any tenant run. Gate: members:export + active tenant."
        ),
    ),
    # ── Send-run RETENTION — manual delete (1), R9.6 (mail-spec task 3.3) ─────────────
    #
    # The manual-delete half of the R9 retention model (design "Resolved implementation
    # choices" → retention = a manual delete action + a DynamoDB TTL auto-delete). The user /
    # Tenant_Admin may purge a run from the status screen before the 90-day TTL fires; the
    # repository's `delete_mail_run` (task 3.1) removes the `mailrun#` tally AND all its
    # `mailrecipient#` FAILURE sub-records in one tenant-pinned op (no orphaned failures).
    #
    # Same literal `/members/mail-runs/{run_id}` path as the single-run GET, distinguished by
    # the DELETE method (the router keys on `(method, path)`), so it neither collides with nor
    # is shadowed by the GET read; `mail-runs` (hyphen) stays distinct from the `mail` literal
    # (`/members/mail/send`). Declared right after the status reads for cohesion.
    #
    # Gate (R9, design §Components): `members:export` + the active tenant — the SAME mail
    # capability the status reads carry; deleting a run you can see is a mail-class action,
    # no new permission. The user-vs-admin SCOPING (a plain user may delete only their OWN
    # run; a Tenant_Admin any tenant run) is NOT a capability gate — it is the same
    # data-visibility narrowing applied AFTER the gate, in the dispatch/service (an
    # out-of-scope run is reported absent → 404, no probe), mirroring `get_mail_run`.
    RouteSpec(
        name="delete_mail_run",
        method=HttpMethod.DELETE,
        path="/members/mail-runs/{run_id}",
        group=RouteGroup.ANALYTICS,
        capability=CAP_MEMBERS_EXPORT,
        self_service=False,
        summary=(
            "Manually delete a send-run status record (R9.6 retention) — removes the run tally "
            "AND all its FAILURE sub-records, tenant-pinned. Subject to the same scope: a plain "
            "user may delete only their OWN run (else 404, no probe), a Tenant_Admin any tenant "
            "run. Gate: members:export + active tenant."
        ),
    ),
    # ── Templates — CRUD (5), R2 (pivot-output-actions task 2.3) ────────────────────
    #
    # Tenant-scoped stored mail templates (metadata on-plane `template#<id>`; body HTML +
    # logo binaries in S3 `myadmin-shared`, task 2.1/2.2). The literal `/members/templates`
    # prefix is disjoint from `/members/{member_id}` and the other `/members/...` literal
    # routes (analytics-sets, field-config, export, me, search, column-preferences) so there
    # is no (method, path) collision or shadowing. DECLARED BEFORE the `{member_id}` routes
    # so the literal prefix matches FIRST (the router returns the first matching route in
    # declaration order for a method).
    #
    # Gate (design §3 / R2): the template CRUD surface is gated `members:export` OR
    # `members:write` (an any-of gate, same shape as the analytics-set create gate) — an
    # export user OR a CRUD/write user may manage templates. The AI-improve route (task 2.4)
    # carries its own stricter gate and is NOT part of this task. A server-generated uuid4
    # `template_id` means a create never collides; `{template_id}` addresses one template.
    RouteSpec(
        name="create_template",
        method=HttpMethod.POST,
        path="/members/templates",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_EXPORT, CAP_MEMBERS_WRITE),
        self_service=False,
        summary=(
            "Create a stored mail template (R2). Gate: members:export OR members:write."
        ),
    ),
    RouteSpec(
        name="list_templates",
        method=HttpMethod.GET,
        path="/members/templates",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_EXPORT, CAP_MEMBERS_WRITE),
        self_service=False,
        summary=(
            "List the tenant's stored mail templates (metadata only, R2). "
            "Gate: members:export OR members:write."
        ),
    ),
    RouteSpec(
        name="get_template",
        method=HttpMethod.GET,
        path="/members/templates/{template_id}",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_EXPORT, CAP_MEMBERS_WRITE),
        self_service=False,
        summary=(
            "Get a single stored mail template by its template_id (404 if absent, R2). "
            "Gate: members:export OR members:write."
        ),
    ),
    RouteSpec(
        name="update_template",
        method=HttpMethod.PUT,
        path="/members/templates/{template_id}",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_EXPORT, CAP_MEMBERS_WRITE),
        self_service=False,
        summary=(
            "Update a stored mail template by its template_id (404 if absent, R2). "
            "Gate: members:export OR members:write."
        ),
    ),
    RouteSpec(
        name="delete_template",
        method=HttpMethod.DELETE,
        path="/members/templates/{template_id}",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_EXPORT, CAP_MEMBERS_WRITE),
        self_service=False,
        summary=(
            "Delete a stored mail template (metadata + bodies; 404 if absent, R2). "
            "Gate: members:export OR members:write."
        ),
    ),
    RouteSpec(
        name="ai_improve_template",
        method=HttpMethod.POST,
        path="/members/templates/{template_id}/ai-improve",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_ADMIN,),
        self_service=False,
        summary=(
            "Improve a stored mail template with a free OpenRouter model. "
            "The request carries only the template content + instruction."
        ),
    ),
    # ── Schedules — CRUD (4), R5 (pivot-output-actions task 5.2) ─────────────────────
    #
    # Tenant-scoped recurring runs of a saved set + delivery (metadata on-plane
    # `schedule#<id>`, task 5.1). A schedule runs a set's stored delivery on a cron/rate
    # expression (EventBridge Scheduler wiring is task 5.3). The literal `/members/schedules`
    # prefix is disjoint from `/members/{member_id}` and the other `/members/...` literal
    # routes (analytics-sets, templates, field-config, export, me, search, column-preferences)
    # so there is no (method, path) collision or shadowing. DECLARED BEFORE the `{member_id}`
    # routes so the literal prefix matches FIRST (the router returns the first matching route
    # in declaration order for a method). A server-generated uuid4 `schedule_id` means a
    # create never collides; `{schedule_id}` addresses one schedule.
    #
    # GATE (R5, design §3/§8 — the CRITICAL rule): `members:admin` OR (`members:write` AND the
    # `["*"]` all-regions scope grant). A region-NARROWED members:write caller (e.g. region
    # ["Oost"]) must be REJECTED (403) — an unattended scheduled run must never replay a
    # partial regional slice. This is NOT a plain capability any-of; it needs a SCOPE check, so
    # it is marked `schedule_gate=True` and the edge's `_authorize_schedule_route` enforces the
    # combined capability+scope gate. `capabilities_any` lists the two involved capabilities so
    # the route is never "ungated" (the import-time integrity check passes), but the edge does
    # NOT treat it as a plain any-of for a schedule_gate route.
    RouteSpec(
        name="create_schedule",
        method=HttpMethod.POST,
        path="/members/schedules",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_ADMIN, CAP_MEMBERS_WRITE),
        schedule_gate=True,
        self_service=False,
        summary=(
            "Create a schedule for a saved set + delivery (R5; 422 if the set has no delivery "
            "block). Gate: members:admin OR (members:write + the ['*'] all-regions grant)."
        ),
    ),
    RouteSpec(
        name="list_schedules",
        method=HttpMethod.GET,
        path="/members/schedules",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_ADMIN, CAP_MEMBERS_WRITE),
        schedule_gate=True,
        self_service=False,
        summary=(
            "List the tenant's schedules (R5). Gate: members:admin OR (members:write + the "
            "['*'] all-regions grant)."
        ),
    ),
    RouteSpec(
        name="get_schedule",
        method=HttpMethod.GET,
        path="/members/schedules/{schedule_id}",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_ADMIN, CAP_MEMBERS_WRITE),
        schedule_gate=True,
        self_service=False,
        summary=(
            "Get a single schedule by its schedule_id (404 if absent, R5). Gate: members:admin "
            "OR (members:write + the ['*'] all-regions grant)."
        ),
    ),
    RouteSpec(
        name="update_schedule",
        method=HttpMethod.PUT,
        path="/members/schedules/{schedule_id}",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_ADMIN, CAP_MEMBERS_WRITE),
        schedule_gate=True,
        self_service=False,
        summary=(
            "Update a schedule by its schedule_id (404 if absent; 422 if a new set_id has no "
            "delivery block, R5). Gate: members:admin OR (members:write + ['*'] all-regions)."
        ),
    ),
    RouteSpec(
        name="delete_schedule",
        method=HttpMethod.DELETE,
        path="/members/schedules/{schedule_id}",
        group=RouteGroup.ANALYTICS,
        capability=None,
        capabilities_any=(CAP_MEMBERS_ADMIN, CAP_MEMBERS_WRITE),
        schedule_gate=True,
        self_service=False,
        summary=(
            "Delete a schedule (hard delete; 404 if absent, R5). Gate: members:admin OR "
            "(members:write + the ['*'] all-regions grant)."
        ),
    ),
    # ── Application-form PUBLISH — explicit, readiness-gated (spec 12 §C4 / R5, OQ1=opt 1) ──
    #
    # The EXPLICIT publish action (NOT save-triggered): a deliberate, readiness-gated control that
    # renders the tenant's current config#fields/config#mail into the static form artifact and
    # (task 2.2) writes it to the shared public-pages bucket + invalidates CloudFront. Saving the
    # draft (`PUT /members/config/{configId}`) NEVER republishes — editing and going-live are
    # distinct steps (R5.1a); the in-browser preview covers "see before commit". The route +
    # readiness gate are REAL here (task 2.1); the live S3 render/write/invalidation is task 2.2
    # and stays DORMANT until the owner-run hosting migration (task 0.1) cuts over.
    #
    # Gate: members:admin (CAP_MEMBERS_ADMIN), self_service=False — publishing a tenant's public
    # form is an administrative concern (like write_config / the catalog writes / delete_member),
    # never something a plain member/write caller may do. Group MEMBER — it sits with the
    # admin-config surface (write_config), the same grouping choice write_config made.
    #
    # The LITERAL `/members/application-form/publish` path is disjoint from `/members/{member_id}`
    # (the first segment past `/members/` is the literal `application-form`, a NEW first segment
    # matched by this route before the `{member_id}` placeholder could capture it) and from every
    # other `/members/...` literal route (config / analytics-sets / templates / schedules / mail /
    # mail-runs / field-config / column-preferences / me / search / export). DECLARED BEFORE the
    # `{member_id}` routes so the literal prefix matches FIRST (the router returns the first
    # matching route in declaration order for a method).
    RouteSpec(
        name="publish_application_form",
        method=HttpMethod.POST,
        path="/members/application-form/publish",
        group=RouteGroup.MEMBER,
        capability=CAP_MEMBERS_ADMIN,
        self_service=False,
        summary=(
            "Publish the tenant's application form as a static slug-addressed artifact "
            "(explicit, readiness-gated: slug + certified sender + ≥1 on-form field, R5.4). "
            "Gate: members:admin. Live S3 write is task 2.2 (dormant until the hosting migration)."
        ),
    ),
)
