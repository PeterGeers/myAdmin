# Tasks Document — Events Phase 0: Inventory (Events 001 / Phase 0)

**Status:** In Progress — inventory survey complete (T0.1–T0.11, T0.13, T0.14 done); **owner review (T0.12) pending**. Checkbox markers: `- [ ]` not started, `- [x]` done,
`- ❌` blocked.

Plane legend: **FL** = Flask/MySQL, **SAM** = module plane, **FE** = React frontend, **OPS** =
CI/CD, **AWS** = read-only AWS. This phase is **read-only**: no plane is changed.

**Gate (analysis §10):** Phase 0 depends on the S5 Members **Go** decision; further app migrations
are gated on it.

## Phase 0 — Inventory (read-only survey)

- [x] **T0.1** **Admin route inventory** — enumerate the auth'd admin endpoints (events CRUD, clone,
  `/admin/events/{id}/access`, lock/unlock, dashboard/reports/PDF, claims) with method(s), path,
  handler, required role(s). → `inventory.md` §Routes (admin).
- [x] **T0.2** **Public/fenced route inventory** — `GET /events-public`,
  `GET /events/public/{slug}`, `POST /events/{event_id}/verify-password` (throttled 10/10),
  `GET /events/{event_id}/registry`, `POST /events/{event_id}/onboard`,
  `POST /events/{event_id}/registry-logo` — auth model + fenced status. → `inventory.md` §Routes
  (public).
- [x] **T0.3** **Event entity fields** — enumerate the `Events` record fields, required-vs-optional,
  and the status enum (`draft|open|closed|archived`). → §Entities.
- [x] **T0.4** **Shared-table ownership** — `Orders` (key, GSI `event-member-index`), `Products`,
  `Members`, `Payments` — key/GSI/fields + classify owner per D1–D4. → §Entities (ownership).
- [x] **T0.5** **Roles → capabilities + region scope** — list the `cognito:groups` gating Events and
  map to `events_read/write/financial/export/full` + the `region` scope dimension. → §Roles.
- [x] **T0.6** **Integrations** — Mollie (`mollie_webhook`), S3 (`h-dcn-data-506221081911`,
  `events/*`), Google Calendar (`sync_google_calendar`), EventBridge hourly rule →
  `event_status_scheduler`. → §Integrations.
- [x] **T0.7** **Secrets / env** — list the env vars/secrets the Events handlers use (names only),
  their source, and target. → §Secrets.
- [x] **T0.8** **Hardcoded constants → ladder** — taxonomy, participation, order_flow, regions,
  fees, email templates, register settings — classify config/rule/hook (per steering 38).
  → §Constants.
- [x] **T0.9** **Data volumes** — read-only counts per entity (events, registrations/orders,
  payments, claims, products, members); record query + time + account. → §Volumes.
- [x] **T0.10** **Boundary confirmation (D1–D4) + ladder sweep (D9)** — reconcile against the settled
  boundary; record any contradiction or new data-model need as a **finding**. → §Boundary + findings.
- [x] **T0.13** **Frontend business-logic audit (R10)** — enumerate the logic done in the h-dcn
  events frontend (`frontend/src/modules/events`, `frontend/src/modules/eventBooking`):
  aggregations/totals (`AnalyticsDashboard`), price/total calc (`priceCalculator`), access
  (`accessControl`), version/optimistic-lock (`versionCheck`), file validation
  (`eventPosterUpload`), client-only derived fields — and note any backend counterpart
  (`shared/event_validation.py`). → §Frontend logic.
- [x] **T0.14** **Classify FE logic + owner/target (R10)** — for each: presentation-only /
  must-become-server-authoritative (Phase 3) / duplicated; note owning module (D1–D4) and target
  API shape. → §Frontend logic.
- [x] **T0.11** **Compile `inventory.md`** — assemble T0.1–T0.14 into one `inventory.md`, evidence on
  every entry; verify (routes vs handlers/template, keys/GSI vs `describe-table`, counts
  reproducible).
- [ ] **T0.12** **Owner review & agreement** — owner reviews `inventory.md` and signs off (phase
  exit criterion *Inventory reviewed and agreed*); record the agreement here.

## Notes

- Read-only throughout: no h-dcn code/data change, no myAdmin code/infra change, no secrets printed.
- Any finding from T0.10 that changes the boundary/data model is surfaced to `../analysis.md`
  (owner decision), not decided in this phase.

- Result 2026-12-29: `inventory.md` produced (sections 1–10). Open findings for owner review: **F1** status vocabulary (`published` vs `VALID_STATUSES`), **F2** `events_crud`/`system_crud` permission strings not in the map, **F3** `JWT_SECRET_BASE` hardcoded default, **F4** poster validation frontend-only, **F5** Google Photos museum upload (rides on `sync_google_calendar`; SSM OAuth token), **F6** `counting_rule` name (`count_distinct_rows` vs `count_distinct_clubs`). Owner scope decision **D10**: no automated triggers — the h-dcn EventBridge status scheduler is out of scope (open/close is manual; public visibility is a read-time filter). Owner scope decision **D11**: Google Photos (museum) NOT supported (posters stay in S3 only). T0.12 awaits owner agreement. Owner scope decision **D12**: no financial role/capability in Events (event cost/revenue are ordinary event fields; FIN cross-module only when the FIN module is activated). Owner decision **D13**: Google Calendar sync = optional function (tenant-admin activated, with parameters). Findings **F7** added: event fields/enums live only in the frontend; the backend does not validate the enums.
