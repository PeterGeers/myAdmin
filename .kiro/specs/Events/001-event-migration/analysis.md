# Events module migration — analysis (h-dcn → myAdmin SAM plane)

- **Status:** Analysis — ✅ **ALL DECISIONS MADE** (Draft; not started).
- **Spec:** `001-event-migration` (this folder) · **Area:** [`Events`](../README.md).
- **One line:** migrate h-dcn's single-tenant **event administration** (SPA + SAM + DynamoDB)
  into the myAdmin platform as a multi-tenant **`events` SAM-backed module** — keep DynamoDB and
  the serverless stack, re-key all data by `tenant_id`, and add only the module's own domain
  behaviour on top of the platform's auth/tenancy seams.
- **Decision of record this implements:** **ADR 0003** (myAdmin is the platform base; evolve in
  place; import apps as SAM-backed modules) + the S1 module plug-in contract
  (`../../Common/Serverless-applications/multi-tenant/s1-prepare-platform/module-contract.md`).
- **Precedent this follows:** **S5 — the Members first migration**
  (`../../Members/_archive/01 - members-config-projection-and-cleanup/s5-members-first-migration/`,
  verdict **Conditional-Go**). Events is the **next** app after Members; per the roadmap
  (`.../multi-tenant/Analysis/overall_roadmap.md` S5), further app migrations are **gated on the
  Go/No-Go decision**.
- **Related backlog items:** `../../myBacklog/sam-data-migration-framework.md` (the ledgered,
  pipeline-run migration discipline this migration rides on — never hand-run backfills),
  `../../myBacklog/sqs-analysis.md` (the h-dcn account footprint, incl. the
  `h-dcn-EventStatusSchedulerFunctionScheduleRule` EventBridge rule).
- **Sources (now archived):** this analysis consolidates and supersedes the two backlog candidates
  `001 plan of approach to migrate events` and `001 sam-events-basic-principles.md`, both moved to
  [`../_archive/`](../_archive/). See **Appendix A** for provenance.

---

## Executive summary

Events is **not self-contained** in h-dcn: bookings are `Orders` shared with the **Webshop**
module, "a shop per event" is `event.product_ids` → `Products`, event **access** is a field on
`Members` (`allowed_events[]`), and payments are shared. That entanglement — one stack, one set of
tables — is an artefact of the single-tenant origin, **not** a design to preserve.

This analysis keeps the parts that are sound (**DynamoDB + SAM/Lambda + API Gateway**, the
serverless stack) and replaces the one thing that must change for a platform: **tenancy**. It
adopts the proven `sam/members` recipe wholesale (one module Lambda with internal routing, verified
identity at the edge, a tenant-pinned repository as the only DynamoDB touch-point, fixed ⊕ variable
config, expand→migrate→contract, a ledgered/reconciled backfill), and it **settles the
cross-module boundary first** so no table is created before ownership is agreed.

**The settled boundary (§2):** **Events owns only its own domain** — events, event config, event
access grants, and registry claims. **Orders / Products / Payments belong to the Webshop
(Order/Payment) module**; Events references them **by id** and reads them through the Webshop API,
never by reaching into a sibling's table. Event access is an **Events-owned** grant
(`event#<id>#access#<principal>`), with the **Members directory** supplying the principal list.
This gives **one writer per aggregate**, honours per-module tables (steering 35 rule 5a), and
matches ADR 0003's "one SAM stack hosting three modules, **each entitled independently**".

**Shape of the work:** a **multi-step migration** — a **0→7 phase programme** (§10, the h-dcn
migration hints), *not* a single switchover. It is **parallel-run, additive, reversible**: the
**live h-dcn keeps running unchanged** while **all planes** are built — SAM module + Flask/MySQL
governance + **React frontend** + new data/migrations — and nothing is cut over until frontend +
backend + data are all ready (**Phase 6**). Each phase ships on its own and is reversible. The old
table is never modified in place; cutover avoids live events. Per-phase detail lands in
`requirements.md` / `design.md` / `tasks.md` (all-planes + CI/CD) once the S5 Members **Go**
decision clears.

---

## 1. Goal and scope

Migrate the **Events administration** of the h-dcn workspace to the myAdmin **SAM plane** as a
multi-tenant **`events` module**, on the myAdmin platform tooling, without a big-bang rewrite.

- **In scope:** event CRUD (create/read/list/update/delete/clone), event configuration (password,
  register settings, the `product_ids` **reference** to the Webshop catalog), the operational
  **Event Dashboard** (registration progress, payment overview, reports/CSV, preparation PDFs),
  **claim management** (registry), access management per event, and the **public** event surface
  (public list, public page, verify-password session). **Not Events-owned:** `booking lock/unlock`
  and `manual payment registration` are **Order/Payment (Webshop) actions** surfaced on the event
  dashboard via that module's API (D4) — Events reads, does not own.
- **Boundary (decided up front — see §2):** events **share a stack and data** with **Members**
  (event access via `allowed_events`) and **Webshop** (products, orders, Mollie payments). This
  migration covers the **Events-owned** domain; the Members and Webshop modules own theirs. The
  **cross-module contract** is settled in §2 (D1) and recorded as an ADR.
- **Out of scope (this spec):** the **platform-wide SPA consolidation** (S7–S9: merge the h-dcn
  portal and myAdmin SPAs into one React-19/Vite product — this is **not** the events feature
  module, which **is** in scope at **Phase 4**), the **AWS-footprint/account consolidation** (S6,
  deferred past the first migration), and the **Mollie/Order-module payment *write* path** beyond
  what the event dashboard *reads* (the Order/Payment aggregate is owned by Webshop — D1/D4).

**Relation to earlier work:** the S1–S4 platform capabilities (verified JWT, tenant claims +
projection, entitlement-in-token, module registry) are **prerequisites**, already delivered. The
Events module **consumes** them; it does **not** redefine tenancy or auth (module contract: "a
module never invents its own tenancy or its own auth").

---

## 2. Decisions settled (the decision record)

The single biggest design question is the **Events ↔ Members ↔ Webshop boundary**. It is settled
**first**, before any table is created. Each decision below uses Context → Options → Decision →
Rationale → Consequences.

### D1 — Cross-module boundary: **Events owns only events**

**Context.** h-dcn's Events is entangled with Members and Webshop *because they share one stack and
one set of tables* (`Orders.source_id = <event_id> | "webshop"`; `event.product_ids` → `Products`;
event access as `Members.allowed_events[]`; shared `Payments`). Under the platform's per-module
model, each module owns its data.

**Options considered.**

1. **Events owns only events; Orders/Products are the Webshop module's** — events reference them by
   id, read via the Webshop API.
2. **Events owns its own orders for event bookings; Webshop owns catalog/shop orders** — split
   `Orders` by `source_id`. Risks two writers to one booking lifecycle and duplicated lock/payment
   logic.
3. **A shared "orders" capability extracted to `sam/shared/`** — only on the **rule of three**
   (steering 35/37). Booking lifecycle is currently only Events + Webshop (two consumers) — do
   **not** extract prematurely.

**Decision.** **Option 1 — Events = events + event config + event access + registry claims.**
Bookings/orders/payments/products belong to the **Webshop (Order/Payment) module**; the
event→product link is a stored `product_ids` **reference**.

**Rationale.** Cleanest ownership; **one writer per aggregate**; honours per-module tables (steering
35 rule 5a); matches ADR 0003's "one SAM stack hosting three modules, **each entitled
independently**". Option 2 is lighter to port but risks a **split-brain booking lifecycle**;
option 3 is premature (two consumers, not three). The trade-off is recorded as an **ADR**.

**Consequences.**

- Events **never** reaches into a sibling's table. Cross-module reads go through the **Webshop
  module's API** (passing the token) — never a shared DynamoDB read.
- This is a **larger scope split than the incoming hints imply**; it must be agreed before any table
  is created (hence: decision first).
- Events' dashboard **reads** payment/registration totals via the Webshop API; it does not own a
  payment store (D4).

### D2 — Event access is an **Events-owned grant**

**Context.** Event access currently lives as `Members.allowed_events[]` — a field written into the
Members record.

**Decision.** The grant belongs to **Events**: `event#<event_id>#access#<principal_id>`. The
**Members directory provides the principal list** — Events does **not** write into the Members
record.

**Rationale.** Keeps one writer per aggregate; access is an Events concern; the Members module stays
the authority on *who the principals are*.

**Consequences.** Access management per event is an Events-domain write (today `GET`/`POST`
`/admin/events/{event_id}/access` — `manage_event_access`; the target API shape is settled in Phase
1). The principal id comes from the Members directory (read via its API / the tenant-scoped
principal list).

### D3 — Registry claims are **Events-owned**

**Context.** The registry records which club/row a member claimed for an event.

**Decision.** Claims are **Events-owned**: `event#<event_id>#claim#<row_id>`.

**Rationale.** Claims are event-scoped domain data; they have no meaning outside the event.

### D4 — Payments (Mollie + manual) belong to the **Order/Payment aggregate**

**Context.** h-dcn shares `Payments` (Mollie webhook + manual registration) across events and the
webshop.

**Decision.** Payments are the **Order/Payment (Webshop) module's** aggregate. **Events' dashboard
reads totals** — it does **not** own the payment store.

**Rationale.** Consistent with D1 (one writer per aggregate). Manual payment registration is a write
against the Order/Payment aggregate, surfaced through the event dashboard as a *view/action*, not
as Events-owned state.

**Consequences.** The event dashboard's payment overview and CSV/report totals are **read** from the
Order/Payment module (via its API). Any manual-payment write is routed to that module.

> **Net effect of D1–D4:** Events owns `event#*`, `eventconfig#*`, `event#*#access#*`, and
> `event#*#claim#*`. Orders/Products/Payments are **referenced by id** and read through the Webshop
> API. Recorded as an ADR and reflected in section 6.

---

## 3. Lessons learned + best practices from `sam/members` (the proven recipe to reuse)

Source: S5 `go-no-go.md`, `migration-plan.md`, and steering 35/38/39. These are what the Members
pilot demonstrated. Events should **reuse the recipe**, not re-derive it.

### 3.1 Structure — one module, not N handlers

h-dcn Events is **one-Lambda-per-action** (create_event, get_events, update_event, delete_event, …).
That granularity is a h-dcn learning-curve artefact, **not a design to preserve**. Members
consolidated ~18 handlers into **ONE module Lambda with internal routing by `(method, path)`**; the
go/no-go recorded this consolidation as **held**, with `routes.py` the auditable union of behaviours.
**Events migrates straight to that shape** — no port-then-refactor double work.

### 3.2 Adopt the platform seams ONCE, at the edge

- **Verified auth** (`sam/shared/auth_utils.py` — `get_verified_identity`/`get_verified_claims`/
  `get_groups`): adopt once at the handler edge. h-dcn's per-handler `extract_user_credentials` reads
  **unverified** credential material with a fallback — that is **replaced**, never ported (module
  contract Seam 3: "trust only the verified token").
- **Entitlement** (`get_entitlements`/`has_capability`, `tenant_modules`, the S3 projection): read
  authorization from the **verified token claims**, never a request-time MySQL read from a Lambda.
  Fail-safe: empty projection → empty entitlement is a valid handled outcome.

### 3.3 Tenancy is structural, enforced in the repository

- **`tenant_id` is the DynamoDB partition key** on every table the module owns, **pinned in the
  repository on every read/write, no `.scan()`** (steering 35 rule 5). Cross-tenant reads are not
  addressable.
- **There is NO IAM `dynamodb:LeadingKeys` backstop deployed** — it is a documented *plan*
  (`sam/members/repository/table_design.py` `LEADING_KEYS_IAM_POLICY_PLAN`), because the Lambda is a
  single shared principal. What actually enforces isolation are the boundary tests
  (`test_members_repository_tenant_invariant.py`, `test_handler_repository_boundary.py`). **Port
  those two test shapes to Events.** Do **not** cite `LeadingKeys` as an existing control.
- **Tables are per-environment with a `test_` prefix**, resolved from a per-module env var with **no
  default** (fail-fast, `MEMBERS_TABLE` / `test_sam-members` model). The hard boundary is **IAM
  scoped to the exact resolved ARNs**. A module's data is **never** persisted via another plane's
  storage endpoint (steering 35 rule 5a).

### 3.4 Data-access discipline (steering 39)

- **The repository is the only DynamoDB touch-point.** No `boto3`/DynamoDB outside a declared
  data-access layer (ast-guarded by `test_handler_repository_boundary.py`).
- **Resolved-view reads, writes by domain identity.** Raw record shape never crosses the boundary
  into a domain service, an API response, or the frontend.
- **Change-Op writes (ADR 0009), no whole-record replace.** A write addresses ONE domain identity via
  a single-path `update_item` (SET/REMOVE), version-conditional.

### 3.5 Config — fixed ⊕ variable, SAM-authored, versioned

- Model the module's fields as **fixed base registry ⊕ per-tenant overlay**, catalog-first, guarded
  by a drift test (steering 38). Members proved this; Events follows (event type taxonomy, regions,
  etc. → tenant-configurable, not hardcoded).
- **`config#*` rows are authored by the SAM module itself** (`PUT /<module>/config/*`, Change-Op for
  field config), **not projected from MySQL** (Members spec-02). First-class, versioned per-row, with
  a read-side loaded/delivered status — ship observability from day one.
- **i18n:** a tenant-editable label is a plain per-language value stored in config and resolved at
  runtime; shipped `locales/*` files are a **seed/default only**, never the runtime authority. Enum
  `value` is language-neutral.

### 3.6 The generic / tenant-specific ladder (Rung 1–4) — and "did the model hold"

Members landed **mostly on Rung 1 (config/data)**, a little on Rung 2 (declarative rules), only
**2/5 Rung-3 hooks**, and **zero Rung-4 (tenant-specific service)**. The discipline: **a difference
is only a hook when it is neither config nor a declarative rule; prefer staying below Rung 3; Rung 4
is a last resort.**

- For Events, aim for the same low-Rung-3 footprint. Map h-dcn's hardcoded constants and per-tenant
  policies (event taxonomy, regions, fees, email templates, register settings) down the ladder;
  watch for any concept that is genuinely **data-model** (needs a new entity/relationship that
  config/rule/hook cannot express) and decide it up front rather than as a hook. Note: the Members
  "household" candidate — the pilot's only *candidate* data-model gap — was **resolved to config**
  (family = a membership type `gezins_lid`, **no household entity**; `Members/_archive/50 -
  memberships` R6), so default to a type/rule/hook unless a new entity/relationship is genuinely
  required.

### 3.7 Migration mechanics + transition discipline

- **Parallel-run, additive, reversible.** New tenant-scoped tables; the **live h-dcn keeps running
  unchanged**; nothing cut over until a pilot-tenant soak passes. Each step deploys on its own.
- **Idempotent, `--dry-run`-first, reconciled backfill**; the old table is never modified in place
  (S5 used the `migrationHDCNLedenbestand` transform as prior art). Ride the **ledgered,
  pipeline-run migration framework** (`sam-data-migration-framework.md`) so a backfill cannot be
  forgotten per environment (the motivating C7 incident).
- **Expand → migrate → contract** for any reader/writer contract change: tolerate both shapes for one
  release, ship the backfill, retire the legacy read in a LATER release. (This is what would have
  prevented the `choices → options` PROD incident.)
- **Fail-safe auth:** a resolution failure must degrade (omit the claim / authoritative fallback),
  never break login.
- **Go/No-Go gate** with **parity** (authz incl. regional, data, API contract, workflow),
  **toolkit-held**, **operational** (deploy/rollback), and **effort/ROI** — recorded, feeding the
  roadmap. The one Members item no automated harness could assert was the **live look & feel / UX
  walkthrough** (human).

### 3.8 Governance is part of done

Every step that changes the model updates the steering it invalidates, in the same step (roadmap
"definition-of-done clause"). The Events migration must fold its conventions into myAdmin's steering
(not fork a new set) and record an ADR for the cross-module contract (D1).

---

## 4. Current state — h-dcn event administration (single tenant, to be migrated)

Source: `/home/peter/projects/h-dcn` (`backend/`, `frontend/src/modules/events`, `docs/events/`,
`.kiro/steering/aws-dynamodb.md`). This is the **inventory** the plan firms up in Phase 0.

### 4.1 Stack today

- **Backend:** AWS SAM; **one Lambda per action** under `backend/handler/*` behind **API Gateway
  (REST)**; `boto3` DynamoDB (pay-per-request).
- **Auth:** h-dcn's own `shared.auth_utils.extract_user_credentials` (unverified credential
  extraction + a maintenance fallback) + a **session JWT** (`JWT_SECRET_BASE`) for the
  verify-password/registry public flow. No shared tenant context.
- **Frontend:** React 18/CRA SPA (Chakra UI v2) — `frontend/src/modules/events/`
  (`EventAdminPage.tsx` + sections `EventCoreSection`, `EventConfigSection`,
  `EventRegistrationSection`, `EventFinancialSection`, `EventAccessManager`, `EventForm`,
  `EventList`), plus `modules/eventBooking/` (public booking + `admin/EventDashboard.tsx`).
- **Scheduled job (OUT OF SCOPE — D10):** h-dcn has an **EventBridge hourly rule** →
  `event_status_scheduler` Lambda (draft→open on `registration_open`; open→closed on
  `registration_close`, auto-locking submitted orders) — but it is **not in scope** (D10): no
  automated triggers; open/close is a manual admin action / read-time filter. See
  `sqs-analysis.md` (`h-dcn-EventStatusSchedulerFunctionScheduleRule`).
- **Integrations:** **Mollie** (online payment via `mollie_webhook`), **S3**
  (`h-dcn-data-506221081911`, `events/*` posters/logos/registry files), **Google Calendar**
  (`sync_google_calendar`), **OpenRouter** (`analyze_poster`, `POST /analyze-poster` — **public, no
  auth**; model regime settled in **D14** — free-only via the AI-Service building block). The same
  Lambda also uploads posters to **Google Photos** (museum) — **out of scope,
  D11**. In the target, the Calendar sync is an **optional function** the tenant administrator
  activates — with its parameters (D13).

### 4.2 Data (h-dcn DynamoDB tables — nonprofit account 506221081911, eu-west-1)

Table names are the actual h-dcn names (`Producten`; `Products` in prose = that table).

| Table | Key | Role for Events |
| --- | --- | --- |
| `Events` | `event_id` (S) | the event records (**owned by Events**) |
| `Orders` | `order_id` (S) (+ GSI `event-member-index`: PK `source_id`, SK `member_id`) | bookings; `source_id = <event_id>` or `"webshop"` (**owned by Webshop**, per D1) |
| `Producten` | `product_id` (S) | event-linked products (**owned by Webshop**) |
| `Members` | `member_id` (S) | event **access** via `allowed_events[]` and the principal list (**owned by Members**) |
| `Payments` | `payment_id` (S) | Mollie/manual payments (**owned by the Order/Payment aggregate**, per D4) |

> **The cross-cutting fact (now resolved by D1–D4):** Events is **not** self-contained in h-dcn.
> Bookings are `Orders` shared with Webshop; "a shop per event" is `event.product_ids` →
> `Products`; event access is a field on `Members`; payments are shared. Under the platform model
> these each have a single owner; Events keeps only its own domain and references the rest by id.

### 4.3 Event record (from `create_event`)

Generated `event_id` (uuid4); `status ∈ {draft, open, closed, archived}` (create forces `draft`) —
**but live data is `published` (167/170) and code reads `published` (inventory F1)**;
`created_at`/`created_by`. Copied allowed fields:
`name`, `event_type`, `event_category`, `participation`, `linked_regio`, `location`, `slug`,
`poster_url`, `start_date`, `end_date`, `registration_open`, `registration_close`,
`payment_deadline`, `constraints`, `product_ids`, `landing_page`, `event_password` (bcrypt hash,
≥4 chars), `registry_config`, `participants`, `cost`, `revenue`, `notes`. Required: `name`,
`event_type`, `start_date`, `end_date`, `linked_regio`. h-dcn shows a **single-`event_id` table with
no tenant key and no GSI** (tables are managed outside CFN). `description` exists on the record too
(set via `update_event`'s `updatable_fields`; **not** in `create_event`'s allowed list). **Claims
storage:** a `registry_claims` **map on the event** (`row_id → {member_id, email, name, claimed_at}`,
atomic conditional write — `event_onboard` L251-261) — D3/§6.1 moves it to
`event#<event_id>#claim#<row_id>`.

**Taxonomy (hardcoded, in `frontend/src/config/eventFields/eventTypes.ts` — the tenant-specific part
to move up the ladder):** categories `vergadering|rally|rit|overig` → types (`presmeet, alv, rlv,
vbv, vergader_queue, internationaal_treffen, nationaal_treffen, openingsrit, regio_rit, tourweekend,
sluitingsrit, webshop, other`); `participation ∈ {open, members, closed}`; `order_flow ∈ {catalog,
attendee}`; `regios` (`regio_all` + 10 H-DCN regions, matching the Members `region` scope values);
only `rlv`/`regio_rit` require `linked_regio`.

### 4.4 Route surface (admin + public) — the union to preserve

Auth'd admin: `POST /events` (also **clone** via body `clone_from`), `GET /events`,
`GET`/`PUT`/`DELETE` `/events/{event_id}`, `GET`/`POST` `/admin/events/{event_id}/access`,
`GET /admin/events/{event_id}/dashboard`, `GET /admin/events/{event_id}/export-csv`,
`GET /admin/events/{event_id}/preparation-pdf`, `GET` + `POST`/`DELETE`
`/admin/events/{event_id}/claims[/{row_id}]`, `GET /presmeet/clubs`, `POST /presmeet/clubs/assign`,
`POST /sync-google-calendar`. Booking lock/unlock (`/admin/booking/lock`,
`/admin/booking/{id}/unlock`, `/admin/booking/unlock`) are **Order/Payment (Webshop) actions**
(inventory §1.3).

Public / fenced (steering 44): `GET /events-public`, `GET /events/public/{slug}`,
`POST /events/{event_id}/verify-password` (throttled 10/IP/min), `GET /events/{event_id}/registry`
(session token OR member `allowed_events`), `POST /events/{event_id}/onboard` (closed-community
atomic registration), `POST /events/{event_id}/registry-logo`, `POST /analyze-poster` (**NO auth** —
OpenRouter poster analysis).

### 4.5 Roles (h-dcn `cognito:groups`) — to map onto platform entitlement

Read: `Events_Read|Events_CRUD|Events_Export|Regio_All|` regional board roles. Write:
`Events_CRUD|Webmaster|Tour_Commissioner|Regional_Chairman_*`. Financial:
`Events_CRUD|National_Treasurer|Regional_Treasurer_*`. Full (incl. Toegangsbeheer):
`Events_CRUD|Webmaster|Tour_Commissioner|System_User_Management`. Export:
`Events_CRUD|Events_Export|National_Secretary|Regional_Secretary_*`. **Regional scoping**
(`Regional_*` limited to their region) is the same concept as the Members `region` scope dimension.

**No financial role in Events (D12):** the h-dcn `National_Treasurer` / `Regional_Treasurer_*`
financial roles are **not carried** — event `cost`/`revenue` are ordinary event-related fields; a
Finance (FIN) cross-module read is only possible when the **FIN module is activated** for the
tenant, within the platform cross-module guidelines.

**Verification note (inventory §3.1):** the h-dcn `auth_utils` `role_permissions` map contains
`Events_CRUD/Read/Export`, `Products_*`, `Webshop_Management`, `Members_*`, `hdcnLeden`,
`event_participant`, `System_*` — but **not** `Webmaster`, `Tour_Commissioner`, `National_Treasurer`,
`Regional_Treasurer_*`, `National_Secretary`, `Regional_Secretary_*`, `Regional_Chairman_*` (and
`Regio_Pressmeet` appears as a special case in `get_event_byid`). Verify where these board roles are
enforced (Phase 1) before mapping them.

---

## 5. Target architecture (Events as a SAM-backed module)

Keep DynamoDB and the serverless stack (tenancy, not the database engine, is the change that
matters). Layer per steering 35:

```
React / TS (myAdmin SPA, lazy-loaded feature module)   presentation only; DTO over HTTPS, never DynamoDB
   |
API Gateway -> Lambda HANDLER (thin adapter): parse . verified identity + tenant context . authorize
   |           (entitlement + regional) . shape HTTP        <- sam/shared toolkit adopted ONCE
Domain SERVICE  event rules . validation . authorization . workflow (storage-agnostic)
   |
Repository      the ONLY DynamoDB touch-point; pins tenant_id; domain ops not get_raw_item
   |
DynamoDB        tenant_id PK, GSIs, conditional writes, transactions
```

- **Auth:** the **same myAdmin Cognito pool + JWT authorizer** as the platform; tenant identity
  **only** from the verified token (never body/path/query). The module registers a `MODULE_REGISTRY`
  entry with `backing.kind = "sam"` (+ `api_base_env`, `data_namespace`).
- **Entitlement:** a `tenant_modules` row (the module is enabled per tenant like any module);
  per-tenant authorization read from **token claims**, not MySQL.
- **Frontend:** a lazy-loaded `events` feature module in the myAdmin SPA using the shared UI
  (steering 32), `apiService`, `AuthContext`/`TenantContext`, routing guards and i18n — exactly the
  Members frontend-standard list in the S5 migration plan section "Frontend + UI framework". **Pilot
  is backend-first; UI stays on h-dcn until parity** (S5 precedent).
- **Scheduled job — OUT OF SCOPE (D10):** h-dcn's EventBridge hourly status scheduler is **not
  re-homed**; there are **no automated triggers**. Open/close is a manual admin action, and the
  public "show only published events after the current date" is a read-time filter.
- **Optional function — Google Calendar sync (D13):** a tenant-activated **optional function** of
  the Events module (`FUNCTION_REGISTRY` entry, parent module `EVENTS`, e.g. `events_google_calendar`,
  `default_enabled: false`; toggled by the **Tenant_Admin** via `/api/tenant/functions`; enforced by
  `function_guard`). All relevant parameters (calendar target/id, credential/auth, timezone, event
  mapping) are **tenant parameters**. Off → no calendar sync.
- **Cross-module reads (D1/D4):** orders/products/payments are reached through the **Webshop
  module's API**, passing the caller's token — never a shared DynamoDB read.

---

## 6. DynamoDB key design + data model

One table when the module owns its data — `sam-events` (D6) (steering 35 rule 5a — a module keeps
its OWN table; never reuses another plane's store). The shared-event/order question is **settled by
D1**.

### 6.1 Parties and events (module-owned)

| Record | PK | SK |
| --- | --- | --- |
| Event | `tenant_id` (= `<t>`) | `event#<event_id>` |
| Event config / register settings | `<t>` | `eventconfig#<event_id>` (or attributes on the event item) |
| Access grant | `<t>` | `event#<event_id>#access#<principal_id>` |
| Registry claim | `<t>` | `event#<event_id>#claim#<row_id>` |

- **Listing GSI:** `GSI1PK = tenant_id`, `GSI1SK = gsikey` where a record's `gsikey` is
  `event#<start_date>#<event_id>` → events by date within a tenant.
- Include the entity id in the sort key (not the partition key only) so one busy tenant does not
  hot-spot the partition.
- **Tenant in the PK is the whole boundary** — a query can never cross tenants.
- Event field layout follows **fixed ⊕ variable** (steering 38): the platform base event fields
  (name, type, dates, status) ⊕ a per-tenant overlay (taxonomy labels, regions, register settings,
  fee/notes) held in `config#*` rows authored by the module.

### 6.2 Table choice

- Orders/Products/Payments are **not** in an Events table (D1/D4) — they live in the **Webshop
  module's** table and are read through the Webshop module's API (cross-plane/module call passing
  the token) — **never** by reaching into a sibling's table.
- Events keeps its own table — **settled (D6): `sam-events` / `test_sam-events`** — managed
  **outside CloudFormation with `DeletionPolicy: Retain`** (h-dcn `aws-dynamodb.md`: a past
  CFN-managed table deletion lost production data), `test_`-prefixed per env, pinned in
  `sam/events/samconfig.toml`.

---

## 7. Tenant safety by construction

- **One data-access layer is the only code allowed to call DynamoDB** (steering 35/39). Every
  repository method requires `tenant_id` and builds keys itself.
- **CI check:** fail the build on direct DynamoDB calls outside the repository (mirror
  `test_handler_repository_boundary.py` + `check_sam_config_crud.py`).
- **Leakage tests written first:** create data as tenant A and prove tenant B can never read/update/
  delete it, on every endpoint (mirror `test_members_repository_tenant_invariant.py`). Cross-tenant
  read → indistinguishable 404 for reads, 403 for writes (Members Property 4).
- **S3 files** (posters, logos, registry artefacts) use a **tenant-prefixed key** and per-tenant
  serving — no shared public prefix that leaks across tenants.
- **Structural-only caveat (steering 35 rule 5):** isolation is the repository-pinned partition key;
  the `LeadingKeys` IAM backstop stays an **undeployed plan**. State this honestly; do not claim IAM
  enforcement.

---

## 8. Authorization

- **Global roles** (`System_CRUD`, `SysAdmin`, `Administrators` — `entitlement_resolver.GLOBAL_ROLES`)
  read from `cognito:groups`; their remit is system + tenant/module management, **not** tenant Events
  data. `Webmaster` / `System_User_Management` are h-dcn roles → the **tenant administrator**
  (`events:admin`). **Per-tenant** roles from the projected token entitlement (`has_capability`).
- **Map h-dcn roles → module roles/capabilities** per the Members convention: roles `Events_Read` /
  `Events_CRUD` / `Events_Export` → capabilities `events:read`, `events:write`, `events:export`,
  `events:admin` (**no `events:financial`** — D12). **Regional scope** → a tenant-configurable
  **scope dimension** (`region`), the Members `resolve_scope_access` pattern (`Regio_All`/`*` →
  all; `Regional_*` → subset; capability `required_for` without a grant → deny). This is Rung 2
  (declarative rule), **not** a tenant-specific service.
- **Reuse platform audit logging, rate limiting and security middleware** — the public endpoints
  (`/events-public`, verify-password, registry) keep their throttling and become the fenced
  public-intake exception per steering 44.
- **The session JWT** (verify-password → registry) is a module concern; keep it isolated behind the
  repository/domain, with the secret from env (fail-fast), never hardcoded.

---

## 9. Configuration

Move h-dcn's hardcoded constants into the platform's **tenant parameters / `config#*` rows**
(steering 36/38):

| Was hardcoded in h-dcn | Becomes |
| --- | --- |
| Event type taxonomy (`eventTypes.ts`), categories, participation modes, order flows | tenant config (labels per-language; values language-neutral) — **Rung 1** |
| Regions / `linked_regio` set | the tenant's **scope dimension** values (shared with Members' `region`) — **Rung 1–2** |
| Register settings (row label, claim mode, logo-upload flag), event password policy | event config / tenant config |
| Email templates (confirmation, admin notification, …) | tenant mail config + template store (S3 body) |
| Currency / format (`formatCurrency`, nl-NL EUR), branding — **no fee/rounding constant found in the Events code** (inventory §6) | tenant parameters |
| Payment provider (Mollie) | tenant-driven config; never hardcoded |

Everything tenant-varying is **data**, authored by the module, resolved at runtime — no per-tenant
code branch (steering 38).

### 9.1 Field & enum management — standardize on the Members field-config pattern

The h-dcn `frontend/src/config/eventFields/` registry (fields + `eventTypes.ts` enums) is a frontend
TypeScript constant and the **backend does not validate the enums**. Do NOT port that — follow the
proven Members **"fixed ⊕ variable"** field config (steering 38) and copy its **shape** into
`sam/events/domain/` (rule of three — no `sam/shared` library until a third module (Webshop) needs
it; keep the shapes module-neutral so extraction is mechanical):

- **fixed base registry** (`fixed_fields.py` analogue) — canonical `snake_case` keys, `{nl,en}`
  labels, `FieldType`, `EnumOption`, `FieldFormat`; the Events base fields from the `EVENT_FIELDS`
  groups (core/dates/config/financial/landing_page/booking/metadata).
- **per-tenant overlay ⊕ resolver** (`_field_models.py` / `field_resolver.py`) — the overlay may add
  variable fields and override presentation (label/visible/order/required-for-optional) but never
  weaken a platform invariant (`OverlayError`, fail fast).
- **catalog-first + drift test** (`attribute_catalog.py`) — derived from the registries, never a
  second hand-maintained list.
- **config rows + Change-Op authoring** (`config#fields` via the module's own typed path, ADR 0009;
  first-class, versioned, observable; one save → one re-projection; never projected from MySQL).
- **i18n** — labels are per-language values stored in config (runtime); enum `value` is
  language-neutral; shipped locale files seed only.
- **enums = tenant config** — `eventTypes.ts` (categories/types, participation, order_flow, regios)
  becomes tenant-configurable options with a base seed (like Members' open `gender`/`status` enums).
- **scope dimension** — `region` is the tenant's `ScopeDimension`, not part of `config#fields`.
- **domain validates, React renders** — the Lambda is authoritative (also fixes the enum-validation
  gap and F1).

---

## 10. Phased plan (each phase independently deployable)

The migration is a **multi-step programme**, not one switchover. Phase names + exit criteria follow
the h-dcn migration hints; the finer sub-steps are folded into the Work column. Each phase ships on
its own and is reversible; the **live h-dcn keeps running unchanged** throughout, and nothing is cut
over until the frontend + backend + data are all ready (Phase 6).

| Phase | Work | Exit criterion |
| --- | --- | --- |
| 0. Inventory | List routes, entities, roles, integrations, secrets, hardcoded constants, data volumes, **frontend-held business logic (R10)**; **confirm the Events↔Members↔Webshop boundary (D1–D4)**; decide the data-model-vs-hook items | Inventory reviewed and agreed |
| 1. Design | Key schema, table choice, module registration, permission/capability map, scope dimension | Design signed off |
| 2. Tenancy layer | Register + entitle `events` (`MODULE_REGISTRY` `backing.kind=sam`; `tenant_modules`; projection carries `events` + roles); **wire the live Pool A PreTokenGen trigger (D8)**; data-access module + repository (tenant-pinned, no `.scan()`); verified-identity + tenant-context at the edge; leakage tests | All leakage tests pass |
| 3. Backend port | Re-implement endpoints on the tenant-aware layer — READ first (dashboard, lists, reports/CSV; cross-module totals via the Webshop API), then WRITE/lifecycle (create/update/delete/clone, config Change-Op, claims, access) — booking lock/unlock + manual payment are Order/Payment (Webshop) actions reached via its API (D4) | Feature parity on staging |
| 4. Frontend port | Move the event screens into the myAdmin SPA feature module (React, steering 32), behind a feature flag | Screens usable end to end |
| 5. Data migration | Idempotent converter + ledger, dry run, staging run | Reconciliation matches source |
| 6. Cutover | Freeze, delta migration, flip routes; keep the old stack read-only for one full event cycle | Production verified |
| 7. Hardening | Alarms, backups/PITR, docs, tenant entitlements; fold conventions into steering + ADR | Handover complete |

**Sub-steps** (work *inside* the phases above, kept from the source candidate — not extra phases):
Phase 2 splits into *register + entitle* then *tenancy layer (read)*; Phase 3 splits into
*backend port — read* and *backend port — write* (the *scheduled job* sub-step is dropped —
D10). **Phase 2 also wires the live Pool A PreTokenGen trigger (D8 — test-pool-validated,
detach-to-rollback).**

**Gate:** Phase 0 depends on the S5 Members **Go** decision (roadmap: further app migrations are
gated on it).

**Phase specs:** Phase 0 → [`phase-0-inventory/`](phase-0-inventory/) (requirements · design ·
tasks). Later phases follow the same pattern.

---

## 11. Data migration method

1. **Export** the source table (DynamoDB export to S3, or a parallel Scan) — the old table is
   **never** modified in place.
2. **Convert** each item: rewrite keys with the tenant prefix and the new SK shape; transform fields
   (e.g. taxonomy/labels → config; `allowed_events[]` → access grants).
3. **Idempotent:** conditional puts + an **old-key → new-key mapping** table (re-running is a no-op).
4. **Dry-run mode** (`--dry-run` default) that reports what would be written.
5. **Ledgered + pipeline-run** (`sam-data-migration-framework.md`): `sam/events/migration/0001_*.py`
   scripts recorded per environment, run AFTER the Lambda deploy so contract+data ship together
   (expand→migrate→contract).
6. **Reconcile before sign-off:** item counts per entity type, registrations per event, payment
   totals, claim counts.
7. **Create the existing customer as a normal tenant** with its configuration moved into tenant
   parameters.

Primary source: the h-dcn `Events` table (plus the event-scoped slices of access) — **not** a
hand-built fixture (steering 39 "prove round-trips against REAL data"). Orders/Products/Payments
are **not** migrated by Events (D1/D4) — they move with the Webshop/Order/Payment module.

---

## 12. Cutover plan

1. Build the key schema + data-access layer. 2. Pass cross-tenant leakage tests. 3. Dry-run into
staging. 4. Full staging migration + reconcile. 5. Freeze the old app; run the final delta
migration. 6. Reconcile again; switch the SPA routes to the new module. 7. **Keep the old stack
read-only for one full event cycle** before decommissioning — **avoid cutover near a live event**.

---

## 13. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| **Cross-tenant data exposure** | Single data-access layer; CI boundary check; leakage tests as a release gate (steering 35/39) |
| **Split-brain booking lifecycle** if Events/Webshop both write orders (D1) | Decide the boundary up front; **one writer per aggregate**; reference, don't reach into a sibling's table |
| **Data loss / mismatch in migration** | Idempotent converter + ledger, dry run, reconciliation, old table kept intact (steering 39 / migration framework) |
| **Reader/writer contract drift during transition** | **Expand → migrate → contract**; the C7 `choices→options` PROD incident is the cautionary case |
| **Hidden hardcoded behaviour** | Phase 0 inventory of every constant; push down the Rung ladder |
| **Frontend-held business logic ported as-is** | Phase 0 **R10** audit — classify FE logic; authoritative rules move server-side (Lambda) per steering 35 rule 1, same spec / all-planes (steering 40) |
| **Hot partitions** | Entity id in the sort key; load test before cutover |
| **Cutover during a live event** | **D7: current state has no live events at risk** — cutover can proceed; still avoid a live event if one is scheduled at cutover time; keep the old stack read-only + rollback path |
| **Unverified-auth migration gap** | Replace `extract_user_credentials` with `sam/shared` verified identity from the first handler; fail-safe |
| **Scheduled job without tenant context** | **D10: OUT OF SCOPE — no automated triggers** (the h-dcn EventBridge scheduler is not re-homed; open/close is manual / read-time filtered) |

---

## 14. Decisions settled (formerly open questions)

The cross-module boundary is settled — section 2 (D1–D4). The five residual questions were
closed **2026-12-29** (owner decision) as **D5–D9**, plus the scope decisions **D10** (no automated
triggers), **D11** (no Google Photos museum), **D12** (no financial role in Events) and **D13**
(Google Calendar = optional function):

- **D5 — Ticket/invoice PDFs are owned by Order/Payment.** Ticket/invoice PDFs belong to the
  Order/Payment (Webshop) module (consistent with D4); their storage medium (S3 pointer vs
  DynamoDB item) is that module's concern, not Events'. Events keeps its own artefacts (event
  admin/preparation PDFs, posters/logos).
- **D6 — Table choice: dedicated Events table `sam-events`.** Per steering 35 rule 5a, Events keeps
  its OWN DynamoDB table — name **`sam-events`** (test: `test_sam-events`), pinned in
  `sam/events/samconfig.toml`, IAM scoped to the exact ARN, `DeletionPolicy: Retain` / outside CFN.
- **D7 — Cutover: no blackout needed (current state).** Based on the current state there are no
  live events at risk, so the cutover can proceed; keep the "avoid a live event" guard if an event
  is scheduled at cutover time.
- **D8 — Events needs the live Pool A PreTokenGen trigger.** Events authorization (capabilities +
  regional scope) must be enforced in-Lambda **from the token** → wire the cross-account Pool A
  PreTokenGen trigger (same conditional as S5 Step 7: test-pool-validated first,
  detach-to-rollback, and widen the S3 projection to carry ordinary Pool A tenants).
- **D9 — No new data-model entity/relationship ("no household-class gap").** No joins expected —
  every Events concept fits config/rule/hook (Rung 1–3); there is no analog of the Members
  "household" gap (which itself resolved to a membership type, no entity: `50 - memberships` R6).
- **D10 — No automated triggers (the EventBridge status scheduler is OUT OF SCOPE).** Event
  open/close is a **manual admin action**, and "show only published events after the current date"
  is a **coded read-time filter** — **no automated triggers are needed at this moment**. The h-dcn
  hourly `event_status_scheduler` (draft→open / open→closed / auto-lock submitted orders) is **not
  re-homed**; its auto-lock-on-close side effect is therefore also dropped (the admin
  lock/unlock endpoints remain).
- **D11 — Google Photos (museum) is NOT supported (OUT OF SCOPE).** The h-dcn poster → Google
  Photos upload (Photos Library API via the SSM OAuth token, plus the Drive CLI backfill) is
  **dropped to reduce complexity**. Posters stay in **S3 only** (tenant-scoped); the
  `poster_uploaded_to_photos` field and the `/h-dcn/google-photos-oauth` SSM parameter are not
  carried.
- **D12 — No financial role/capability in Events.** h-dcn's `National_Treasurer` /
  `Regional_Treasurer_*` financial roles are **not carried**; there is no `events:financial`
  capability. Event financial data (`cost`, `revenue`, `participants`) are ordinary event-related
  fields. Cross-module Finance data is only reachable when the **FIN module is activated** for the
  tenant, following the platform's cross-module guidelines.
- **D13 — Google Calendar sync is an optional function (tenant-activated), not always-on.** Under
  the platform's optional-function layer (`FUNCTION_REGISTRY` + `tenant_functions` +
  `function_guard`; toggled by the **Tenant_Admin** via `/api/tenant/functions`), the Events module
  registers the calendar sync as an **optional function** (parent module `EVENTS`, e.g.
  `events_google_calendar`, `default_enabled: false`). The tenant administrator activates it per
  tenant, incl. **all relevant parameters** (calendar target/id, credential/auth, timezone, event
  mapping) held as tenant parameters. When off → no calendar sync.
- **D14 — AI poster analysis: Events owns the consumer; model regime is free-only (h-dcn parity).**
  `POST /analyze-poster` (public, no auth) is ported as an Events consumer that calls the platform
  **AI-Service building block** (`.kiro/specs/Common/Frameworks/ai-service/` — decision **D11** there):
  this migration adds the profile `poster_analysis` to the shared manifest (vision, `json_out`,
  timeout 30, temperature 0.2, `chain`/`allowed_models = ["openrouter/free"]`, `max_cost_tier = "free"`,
  `policy = "cost"`) → **h-dcn parity** (`openrouter/free` — a zero-price, modality-filtered router).
  Widening to a paid vision model is a Phase-B tenant/system decision (data, not code). The migration
  also owns: including `sam/shared/ai/` in the Events layer, the public-endpoint **throttle**
  (steering 44) and the image payload validation (size/type) via the AI-Service minimal sanitiser
  (its D12) — today's h-dcn handler has no sanitation at all.

---

## 15. All-planes delivery + CI/CD tasks (when this graduates to a spec)

Per steering 40, the eventual `requirements.md` / `design.md` / `tasks.md` must:

- **Enumerate every plane** and write a task per affected plane: the SAM module plane
  (`sam/events/**`), the Flask/MySQL plane where governance changes (`backend/src/**` — module
  registry entry, provisioning/entitlement), the React frontend (`frontend/src/**`), the **stored
  DATA / migrations** (`sam/events/migration/**`), and the **admin-facing UI**. "Backend done" is
  not "feature done".
- **Include the CI/CD surface explicitly** (steering 43): the quality gates (per-PR CodeQL +
  GitGuardian; nightly Full Test Suite); the **branch→env deploy** path (`test`→TEST, `main`→
  PRODUCTION) and WHICH deploy workflow(s) its paths trigger (`deploy-sam-events` — a **new**
  workflow mirroring `deploy-sam-members.yml`, OIDC → `NonprofitDeployRole`), deployed via the
  codified `sam/events/samconfig.toml` — **never a hand-typed deploy**; the new workflow +
  `samconfig.toml` + IAM/OIDC wiring as its **own** task; and the **promote `test`→`main`** step as
  the production-release gate.
- **Include a task for the migration ledger/pipeline step** (`sam-data-migration-framework.md`) so
  backfills are not hand-run.

---

## 16. Cross-references

- **Module contract:** `../../Common/Serverless-applications/multi-tenant/s1-prepare-platform/module-contract.md`
  (four seams: Register, Entitle, Authorize, Scope).
- **Roadmap:** `../../Common/Serverless-applications/multi-tenant/Analysis/overall_roadmap.md`
  (S5 = Members pilot; Events is the next app; further migrations gated on the Go/No-Go).
- **Precedent (Members):** `../../Members/_archive/01 - members-config-projection-and-cleanup/s5-members-first-migration/`
  (`go-no-go.md`, `migration-plan.md`).
- **Backlog:** `../../myBacklog/sam-data-migration-framework.md`, `../../myBacklog/sqs-analysis.md`.
- **Steering:** `35-sam-module-architecture-sam.md`, `38-sam-module-field-config.md`,
  `39-backend-data-access-sam-dynamodb.md`, `40-spec-workflow.md`, `43-cicd-deploys.md`,
  `44-sam-public-intake.md`, `22-authentication.md`, `36-config-and-parameters.md`.
- **Source of state:** `/home/peter/projects/h-dcn` — `backend/handler/*`, `backend/template.yaml`,
  `frontend/src/modules/events/`, `frontend/src/config/eventFields/eventTypes.ts`, `docs/events/`,
  `.kiro/steering/aws-dynamodb.md`.
- **h-dcn Events specs:** h-dcn workspace `.kiro/specs/Events/*` (generic-event-booking,
  closed-community-booking, public-event-calendar, etc.).

---

## Appendix A — Source documents (archived)

This analysis **consolidates and supersedes** two backlog candidates, both moved to
[`../_archive/`](../_archive/) once this spec was created (steering 40: a candidate graduates into
its area when work starts):

1. `../_archive/001 plan of approach to migrate events` — the incoming **Claude migration hints**
   (§1–§12 of the original file). Directionally correct; adopted, with the additions noted in
   Appendix B.
2. `../_archive/001 sam-events-basic-principles.md` — the detailed **spec candidate** (goal/scope,
   the `sam/members` recipe, h-dcn current state, target architecture, key design, boundary options,
   safety, authz, config, phased plan, migration, cutover, risks, open questions). Its content is
   carried forward here, with **section 2 now the settled decision record** (previously "open").

## Appendix B — The Claude hints, reconciled

The incoming hints (source 1) are directionally correct; this analysis adopts them and adds what
they under-weight:

- **Keep DynamoDB + serverless; re-key by tenant; single tenant-aware data-access layer; attach to
  myAdmin Cognito; phased parallel-run; idempotent converter + dry-run + reconcile; old table never
  modified; alarms/PITR/Retain; avoid cutover near a live event** — all adopted (hints §1–§12).
- **Added by this analysis:** the **cross-module boundary now settled** (Events↔Members↔Webshop
  share orders/products/access today — **D1–D4**), the **one-module-not-N-handlers** structure and
  the `sam/members` recipe (§3), **expand→migrate→contract** + the **ledgered migration framework**,
  the **fixed⊕variable field model / Rung ladder**, the **per-module-own-table** rule (rule 5a), the
  **all-planes + CI/CD** definition of done, and the honest **structural-only isolation** caveat (no
  deployed `LeadingKeys`).
