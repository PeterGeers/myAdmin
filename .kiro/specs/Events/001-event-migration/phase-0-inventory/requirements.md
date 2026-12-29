# Requirements Document — Events Phase 0: Inventory (Events 001 / Phase 0)

**Status:** In Progress — `inventory.md` produced (T0.1–T0.11, T0.13–T0.14); **owner review (T0.12) pending**.

**Derived from:** `../analysis.md` §10 Phase 0 — the first phase-spec of the Events migration
(`001-event-migration`; area [`Events`](../../README.md)).

## Introduction

Phase 0 is the **read-only inventory** of h-dcn's Events administration — the app this migration
moves onto the myAdmin SAM plane. It produces the evidence base the later phases (Design → Tenancy
layer → Backend port → Frontend port → Data migration → Cutover → Hardening; `../analysis.md` §10)
rely on, and it **confirms against the code** the boundary already settled in the analysis
(**D1–D4**: Events owns events / event config / event access / registry claims; Orders, Products and
Payments belong to the Webshop/Order-Payment module; the event access grant is Events-owned;
registry claims are Events-owned; ticket/invoice PDFs are Order/Payment's — D5).

It changes nothing: **no h-dcn code/data, no myAdmin code/infra**. The output is one written
**inventory artefact** (`inventory.md`) that the owner reviews and agrees.

**Exit criterion (analysis §10):** *Inventory reviewed and agreed*.

## Glossary

- **Inventory artefact** — the single output document this phase produces (`inventory.md`), with
  evidence (file:line / command output) for every entry.
- **Union to preserve** — the complete set of h-dcn Events behaviours/endpoints the migrated module
  must reproduce (the API-contract seam — see `../analysis.md` §2/§3).
- **Fenced public** — an unauthenticated endpoint allowed on the public-intake edge (steering 44).
- **Ladder** — config (Rung 1) → declarative rule (Rung 2) → hook (Rung 3) → tenant service (Rung 4)
  (`../analysis.md` §3.6; steering 38).
- **Ownership (D1–D4)** — Events-owned vs Order/Payment (Webshop)-owned vs Members-owned.

## Requirements

### R1 — Route inventory (admin + public)

**User story:** As the migration owner, I want the complete list of h-dcn Events endpoints with
their method, path, handler, auth and role, so the migrated module's route union is known.

Acceptance criteria:

1. Every **admin/auth'd** endpoint is listed — `/events`, `/events/{event_id}`, clone,
   `/admin/events/{id}/access`, lock/unlock, dashboard/reports/PDF, claims — with method(s), handler
   file and required role(s).
2. Every **public/fenced** endpoint is listed — `GET /events-public`, `GET /events/public/{slug}`,
   `POST /events/{event_id}/verify-password` (throttled 10/10), `GET /events/{event_id}/registry`
   (session token OR member `allowed_events`), `POST /events/{event_id}/onboard`,
   `POST /events/{event_id}/registry-logo` — with auth model + fenced status.
3. Each entry cites the handler (`backend/handler/<name>/app.py`) and, where known, the SAM template
   route.
4. The list is reconciled against the handler directories so a missing route is visible.

### R2 — Entity / data-model inventory

**User story:** As the migration owner, I want every h-dcn table and field the Events app touches,
classified by owner (D1–D4), so the design phase has the exact field set.

Acceptance criteria:

1. `Events` table enumerated: key (`event_id`), the fields (`name`, `event_type`, `event_category`,
   `participation`, `linked_regio`, `location`, `slug`, `poster_url`, `start_date`, `end_date`,
   `registration_open`, `registration_close`, `payment_deadline`, `constraints`, `product_ids`,
   `landing_page`, `event_password`, `registry_config`, `participants`, `cost`, `revenue`, `notes`,
   `status`, `created_at`, `created_by`), required-vs-optional, and the status enum
   (`draft|open|closed|archived`).
2. Shared tables enumerated with ownership — `Orders` (`order_id`; GSI `event-member-index`
   PK `source_id` / SK `member_id`; `source_id = <event_id> | "webshop"`), `Products`, `Members`,
   `Payments` — marked Order/Payment (Webshop) / Members as per D1–D4.
3. Any **other** table the Events handlers read/write is listed (so nothing is missed).
4. Relations/keys are captured — e.g. `product_ids` → `Products`, `source_id` → event,
   `member_id` → `Members`, `registry_row_id`.

### R3 — Roles → capabilities + regional scope

**User story:** As the migration owner, I want h-dcn's Events roles mapped to the planned module
capabilities + regional scope dimension.

Acceptance criteria:

1. List the h-dcn `cognito:groups` that gate Events (`Events_Read` / `Events_CRUD` /
   `Events_Export`, `Regio_All`, `Webmaster`, `Tour_Commissioner`, `Regional_Chairman_*`,
   `National_Treasurer` / `Regional_Treasurer_*`, `National_Secretary` / `Regional_Secretary_*`,
   `System_User_Management`).
2. Map them to the planned capabilities `events_read`, `events_write`, `events_financial`,
   `events_export`, `events_full`.
3. Identify the regional scope dimension (regions; `Regio_All` → all; `Regional_*` → subset) — the
   Members `region` scope concept.

### R4 — Integrations inventory

**User story:** As the migration owner, I want the integrations the Events app uses, so each is
assigned to the right module.

Acceptance criteria:

1. Each integration is listed with the code that uses it — **Mollie** (`mollie_webhook`), **S3**
   (`h-dcn-data-506221081911`, `events/*` posters/logos/registry files), **Google Calendar**
   (`sync_google_calendar`), **EventBridge** hourly rule → `event_status_scheduler` Lambda.
2. For each: whether it stays a module concern or moves to the owning module (e.g. the Mollie
   payment provider → Order/Payment module per D4).

### R5 — Secrets / environment inventory

**User story:** As the migration owner, I want the env vars / secrets the Events handlers depend on.

Acceptance criteria:

1. List every env var / secret the Events handlers depend on (e.g. `JWT_SECRET_BASE`, Mollie key,
   table-name env vars, calendar credentials) — **names only, never values**.
2. Note where each comes from (SAM template parameter / env / secret store) and its target on the
   platform (module env var, fail-fast).

### R6 — Hardcoded constants → ladder classification

**User story:** As the migration owner, I want h-dcn's hardcoded Events constants enumerated and
classified on the ladder.

Acceptance criteria:

1. Enumerate the hardcoded constants — event taxonomy (categories → types), `participation`
   ∈ {open, members, closed}, `order_flow` ∈ {catalog, attendee}, `regios` (`regio_all` + 10 H-DCN
   regions), fees/rounding/currency, email templates, register settings (row label, claim mode,
   logo-upload flag), event password policy.
2. Classify each on the ladder — config (Rung 1) / declarative rule (Rung 2) / hook (Rung 3) /
   service (Rung 4) — per steering 38, defaulting to "prefer below Rung 3".
3. Flag anything that cannot be expressed as config/rule/hook (expected: none — D9).

### R7 — Data volumes

**User story:** As the migration owner, I want the live data volumes to plan the migration.

Acceptance criteria:

1. Record counts per entity (events, registrations/orders for events, payments, claims, products,
   members) and the source (live read-only count vs estimate).
2. Note the table(s)/account (`506221081911`) counted and the date/time.
3. No data is modified.

### R8 — Boundary confirmation (D1–D4) + ladder sweep (D9)

**User story:** As the migration owner, I want the settled boundary and the "no data-model gap"
decision confirmed against the code.

Acceptance criteria:

1. Reconfirm against the code the settled boundary (D1–D4) — no new cross-module coupling
   contradicting it; if one is found, record it as a **finding** for owner review.
2. Reconfirm **D9**: no Events concept needs a new data-model entity/relationship (no joins expected);
   if one is found, record it as a finding.

### R9 — Inventory artefact + owner agreement

**User story:** As the migration owner, I want a single reviewable inventory artefact.

Acceptance criteria:

1. A single `inventory.md` is produced in this folder containing R1–R10, each entry with evidence
   (file:line or command output).
2. The owner **reviews and agrees** (the phase-0 exit criterion) — recorded in `tasks.md`.
3. The inventory is consistent with `../analysis.md`; any new finding is surfaced for the analysis.

### R10 — Frontend business-logic inventory

**User story:** As the migration owner, I want the logic currently done in the h-dcn events frontend
enumerated and classified, so the authoritative server-side behaviour is decided rather than silently
ported as-is.

Acceptance criteria:

1. Enumerate the logic currently in the h-dcn events frontend (`frontend/src/modules/events`,
   `frontend/src/modules/eventBooking`) — e.g. aggregations/derived numbers (`AnalyticsDashboard`:
   `totalRevenue`/`totalCosts`/`totalProfit`/`avgAttendance`/`profitMargin`), price/total
   calculation (`priceCalculator`: `calculateTotal`, `calculateTotalFromProducts`,
   `calculateOutstanding`), access decisions (`accessControl`: `checkEventAccess`), optimistic-lock /
   version checks (`versionCheck`), file validation (`eventPosterUpload`), client-only derived fields.
2. Classify each: **presentation-only** (stays in React) · **must become authoritative server-side**
   (moves to Lambda in Phase 3 — steering 35 rule 1) · **duplicated** (React feedback + server
   authoritative).
3. For each "must become server-side": note the owning module per D1–D4 (price/total/payment-related
   → Order/Payment (Webshop); event aggregates / claims / access → Events) and the target API shape
   (e.g. the dashboard reads server-computed totals).
4. Note where a backend counterpart already exists (e.g.
   `backend/layers/auth-layer/python/shared/event_validation.py`: `validate_submission`,
   `validate_purchase_rules`, `validate_item_fields`) and where the logic is frontend-only.

## Non-functional requirements

- **Read-only:** no h-dcn code/config/data changes; no myAdmin code/infra changes; no secrets
  exposed.
- **Evidence-based:** every entry cites where it was read from; assumptions are marked.
- **Dated snapshot:** the inventory states the date + the source commit/branch it was taken from.

## Out of scope (this phase)

- Any code, infrastructure, or data change.
- New design decisions beyond the settled D1–D9 (findings surface them; they do not decide them).
- The Design phase (Phase 1) and later phases.
- Tenant provisioning / entitlement (Phase 2).

## Success criteria

- [x] `inventory.md` covers R1–R10 with evidence.
- [ ] Owner has reviewed and agreed the inventory (exit criterion).

## Dependencies

- `../analysis.md` (decisions D1–D9; §4 current state; §10 the phase plan).
- h-dcn source (`/home/peter/projects/h-dcn` — `backend/handler/*`, `backend/template.yaml`,
  `frontend/src/modules/events`, `frontend/src/config/eventFields/eventTypes.ts`, `docs/events/`,
  `.kiro/steering/aws-dynamodb.md`).
- Read-only AWS access (`nonprofit-deploy` profile) for the data-volume counts.
