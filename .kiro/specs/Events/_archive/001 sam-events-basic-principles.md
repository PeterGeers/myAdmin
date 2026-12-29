# SPEC CANDIDATE: Events module — basic principles + migration approach (h-dcn → myAdmin SAM plane)

**Status:** BACKLOG — plan of approach. Not started. Graduates into the `Events` area (or `Common/Serverless-applications/`) when work begins (steering 40, "Spec tree, areas and status").

**One line:** migrate h-dcn's single-tenant **event administration** (SPA + SAM + DynamoDB) into the myAdmin platform as a multi-tenant **`events` SAM-backed module**, keeping DynamoDB and the serverless stack, re-keying all data by `tenant_id`, and adding only the module's own domain behaviour on top of the platform's auth/tenancy seams.

**Decision of record this implements:** ADR 0003 (myAdmin is the platform base; evolve in place; import apps as SAM-backed modules) + the S1 module plug-in contract (`.kiro/specs/Common/Serverless-applications/multi-tenant/s1-prepare-platform/module-contract.md`).

**Precedent this follows:** S5 — the **Members** first migration (`.kiro/specs/Members/_archive/01 - members-config-projection-and-cleanup/s5-members-first-migration/`, verdict **Conditional-Go**). Events is the **next** app after Members; per the roadmap (`multi-tenant/Analysis/overall_roadmap.md` S5), further app migrations are **gated on the Go decision**.

**Related backlog items:** `sam-data-migration-framework.md` (the ledgered, pipeline-run migration discipline this migration should ride on — never hand-run backfills), `sqs-analysis.md` (the h-dcn account footprint, incl. the `h-dcn-EventStatusSchedulerFunctionScheduleRule` EventBridge rule).

---

## 1. Goal and scope

Migrate the **Events administration** of the h-dcn workspace to the myAdmin **SAM plane** as a multi-tenant **`events` module**, on the myAdmin platform tooling, without a big-bang rewrite.

- **In scope:** event CRUD (create/read/list/update/delete/clone), event configuration (products, password, register settings), the operational **Event Dashboard** (registration progress, payment overview, reports/CSV, preparation PDFs), booking lock/unlock, manual payment registration, **claim management** (registry), access management per event, and the **public** event surface (public list, public page, verify-password session).
- **Boundary (decide up front — see §5):** events **share a stack and data** with **Members** (event access via `allowed_events`) and **Webshop** (products, orders, Mollie payments). This migration covers the Events-owned domain; the Members and Webshop modules own theirs. The **cross-module contract is the single biggest design decision here** (hint list does not address it).
- **Out of scope (this candidate):** the frontend consolidation (S7–S9 — pilot is backend-first, UI stays on h-dcn until parity, exactly as S5 did), AWS-footprint/account consolidation (S6, deferred past the first migration), and Mollie/Order-module payment work beyond what the event dashboard *reads*.

**Relation to earlier work:** the S1–S4 platform capabilities (verified JWT, tenant claims + projection, entitlement-in-token, module registry) are **prerequisites**, already delivered. The Events module **consumes** them; it does **not** redefine tenancy or auth (module contract: "a module never invents its own tenancy or its own auth").

---

## 2. Lessons learned + best practices from `sam/members` (the proven recipe to reuse)

Source: S5 `go-no-go.md`, `migration-plan.md`, and steering `35`/`38`/`39`. These are what the Members pilot demonstrated. Events should **reuse the recipe**, not re-derive it.

### 2.1 Structure — one module, not N handlers

h-dcn Events is **one-Lambda-per-action** (create_event, get_events, update_event, delete_event, …). That granularity is a h-dcn learning-curve artifact, **not a design to preserve**. Members consolidated ~18 handlers into **ONE module Lambda with internal routing by `(method, path)`**; the go/no-go recorded this consolidation as **held**, with `routes.py` the auditable union of behaviours. **Events migrates straight to that shape** — no port-then-refactor double work.

### 2.2 Adopt the platform seams ONCE, at the edge

- **Verified auth** (`sam/shared/auth_utils.py` — `get_verified_identity`/`get_verified_claims`/`get_groups`): adopt once at the handler edge. h-dcn's per-handler `extract_user_credentials` reads **unverified** credential material with a fallback — that is **replaced**, never ported (module contract Seam 3: "trust only the verified token").
- **Entitlement** (`get_entitlements`/`has_capability`, `tenant_modules`, the S3 projection): read authorization from the **verified token claims**, never a request-time MySQL read from a Lambda. Fail-safe: empty projection → empty entitlement is a valid handled outcome.

### 2.3 Tenancy is structural, enforced in the repository

- **`tenant_id` is the DynamoDB partition key** on every table the module owns, **pinned in the repository on every read/write, no `.scan()`** (steering 35 rule 5). Cross-tenant reads are not addressable.
- **There is NO IAM `dynamodb:LeadingKeys` backstop deployed** — it is a documented *plan* (`sam/members/repository/table_design.py` `LEADING_KEYS_IAM_POLICY_PLAN`), because the Lambda is a single shared principal. What actually enforces isolation are the boundary tests (`test_members_repository_tenant_invariant.py`, `test_handler_repository_boundary.py`). **Port those two test shapes to Events.** Do **not** cite `LeadingKeys` as an existing control.
- **Tables are per-environment with a `test_` prefix**, resolved from a per-module env var with **no default** (fail-fast, `MEMBERS_TABLE` / `test_sam-members` model). The hard boundary is **IAM scoped to the exact resolved ARNs**. A module's data is **never** persisted via another plane's storage endpoint (steering 35 rule 5a).

### 2.4 Data-access discipline (steering 39)

- **The repository is the only DynamoDB touch-point.** No `boto3`/DynamoDB outside a declared data-access layer (ast-guarded by `test_handler_repository_boundary.py`).
- **Resolved-view reads, writes by domain identity.** Raw record shape never crosses the boundary into a domain service, an API response, or the frontend.
- **Change-Op writes (ADR 0009), no whole-record replace.** A write addresses ONE domain identity via a single-path `update_item` (SET/REMOVE), version-conditional.


### 2.5 Config — fixed ⊕ variable, SAM-authored, versioned

- Model the module's fields as **fixed base registry ⊕ per-tenant overlay**, catalog-first, guarded by a drift test (steering 38). Members proved this; Events follows (event type taxonomy, regions, etc. → tenant-configurable, not hardcoded).
- **`config#*` rows are authored by the SAM module itself** (`PUT /<module>/config/*`, Change-Op for field config), **not projected from MySQL** (Members spec-02). First-class, versioned per-row, with a read-side loaded/delivered status — ship observability from day one.
- **i18n:** a tenant-editable label is a plain per-language value stored in config and resolved at runtime; shipped `locales/*` files are a **seed/default only**, never the runtime authority. Enum `value` is language-neutral.

### 2.6 The generic / tenant-specific ladder (Rung 1–4) — and "did the model hold"

Members landed **mostly on Rung 1 (config/data)**, a little on Rung 2 (declarative rules), only **2/5 Rung-3 hooks**, and **zero Rung-4 (tenant-specific service)**. The discipline: **a difference is only a hook when it is neither config nor a declarative rule; prefer staying below Rung 3; Rung 4 is a last resort.**

- For Events, aim for the same low-Rung-3 footprint. Map h-dcn's hardcoded constants and per-tenant policies (event taxonomy, regions, fees, email templates, register settings) down the ladder; watch for any concept that is genuinely **data-model** (like the Members "household" gap) and decide it up front rather than as a hook.

### 2.7 Migration mechanics + transition discipline

- **Parallel-run, additive, reversible.** New tenant-scoped tables; the **live h-dcn keeps running unchanged**; nothing cut over until a pilot-tenant soak passes. Each step deploys on its own.
- **Idempotent, `--dry-run`-first, reconciled backfill**; the old table is never modified in place (S5 used the `migrationHDCNLedenbestand` transform as prior art). Ride the **ledgered, pipeline-run migration framework** (`sam-data-migration-framework.md`) so a backfill cannot be forgotten per environment (the motivating C7 incident).
- **Expand → migrate → contract** for any reader/writer contract change: tolerate both shapes for one release, ship the backfill, retire the legacy read in a LATER release. (This is what would have prevented the `choices → options` PROD incident.)
- **Fail-safe auth:** a resolution failure must degrade (omit the claim / authoritative fallback), never break login.
- **Go/No-Go gate** with **parity** (authz incl. regional, data, API contract, workflow), **toolkit-held**, **operational** (deploy/rollback), and **effort/ROI** — recorded, feeding the roadmap. The one Members item no automated harness could assert was the **live look & feel / UX walkthrough** (human).

### 2.8 Governance is part of done

Every step that changes the model updates the steering it invalidates, in the same step (roadmap "definition-of-done clause"). The Events migration must fold its conventions into myAdmin's steering (not fork a new set) and record an ADR for the cross-module contract.


---

## 3. Current state — h-dcn event administration (single tenant, to be migrated)

Source: `/home/peter/projects/h-dcn` (`backend/`, `frontend/src/modules/events`, `docs/events/`, `.kiro/steering/aws-dynamodb.md`). This is the **inventory** the plan will firm up in Phase 0.

### 3.1 Stack today

- **Backend:** AWS SAM; **one Lambda per action** under `backend/handler/*` behind **API Gateway (REST)**; `boto3` DynamoDB (pay-per-request).
- **Auth:** h-dcn's own `shared.auth_utils.extract_user_credentials` (unverified credential extraction + a maintenance fallback) + a **session JWT** (`JWT_SECRET_BASE`) for the verify-password/registry public flow. No shared tenant context.
- **Frontend:** React 18/CRA SPA (Chakra UI v2) — `frontend/src/modules/events/` (`EventAdminPage.tsx` + sections `EventCoreSection`, `EventConfigSection`, `EventRegistrationSection`, `EventFinancialSection`, `EventAccessManager`, `EventForm`, `EventList`), plus `modules/eventBooking/` (public booking + `admin/EventDashboard.tsx`).
- **Scheduled job:** **EventBridge hourly rule** → `event_status_scheduler` Lambda (draft→open on `registration_open`; open→closed on `registration_close`, auto-locking submitted orders). See `sqs-analysis.md` (`h-dcn-EventStatusSchedulerFunctionScheduleRule`).
- **Integrations:** **Mollie** (online payment via `mollie_webhook`), **S3** (`h-dcn-data-506221081911`, `events/*` posters/logos/registry files), **Google Calendar** (`sync_google_calendar`).

### 3.2 Data (h-dcn DynamoDB tables — nonprofit account 506221081911, eu-west-1)

| Table | Key | Role for Events |
| --- | --- | --- |
| `Events` | `event_id` (S) | the event records (owned by Events) |
| `Orders` | `order_id` (S) (+ GSI `event-member-index`: PK `source_id`, SK `member_id`) | bookings; `source_id = <event_id>` or `"webshop"` (**shared with Webshop**) |
| `Products` | `product_id` (S) | event-linked products (**owned by Webshop**) |
| `Members` | `member_id` (S) | event **access** via `allowed_events[]` and registry claims (**owned by Members**) |
| `Payments` | `payment_id` (S) | Mollie/manual payments (**shared**) |

> **The cross-cutting fact:** Events is **not** self-contained. Bookings are `Orders` shared with Webshop; "a shop per event" is `event.product_ids` → `Products`; event access is a field on `Members`; payments are shared. This is the design decision §5 must settle.

### 3.3 Event record (from `create_event`)

Generated `event_id` (uuid4); `status ∈ {draft, open, closed, archived}` (create forces `draft`); `created_at`/`created_by`. Copied allowed fields:
`name`, `event_type`, `event_category`, `participation`, `linked_regio`, `location`, `slug`, `poster_url`, `start_date`, `end_date`, `registration_open`, `registration_close`, `payment_deadline`, `constraints`, `product_ids`, `landing_page`, `event_password` (bcrypt hash, ≥4 chars), `registry_config`, `participants`, `cost`, `revenue`, `notes`. Required: `name`, `event_type`, `start_date`, `end_date`, `linked_regio`. So far the code shows a **single-`event_id` table with no tenant key and no GSI** (h-dcn greps for `event-member-index`; no definition in the stack template — tables are managed outside CFN).

**Taxonomy (hardcoded, in `frontend/src/config/eventFields/eventTypes.ts` — the tenant-specific part to move up the ladder):** categories `vergadering|rally|rit|overig` → types (`presmeet, alv, rlv, vbv, vergader_queue, internationaal_treffen, nationaal_treffen, openingsrit, regio_rit, tourweekend, sluitingsrit, webshop, other`); `participation ∈ {open, members, closed}`; `order_flow ∈ {catalog, attendee}`; `regios` (`regio_all` + 10 H-DCN regions, matching the Members `region` scope values); only `rlv`/`regio_rit` require `linked_regio`.

### 3.4 Route surface (admin + public) — the union to preserve

Auth'd admin (post/get/put/delete on `/events`, `/events/{event_id}`, clone, `/admin/events/{id}/access`, lock/unlock, dashboard/reports/PDF, claims). Public / fenced (steering 44):
`GET /events-public`, `GET /events/public/{slug}`, `POST /events/{event_id}/verify-password` (throttled 10/10), `GET /events/{event_id}/registry` (session token OR member `allowed_events`), `POST /events/{event_id}/onboard` (closed-community atomic registration), `POST /events/{event_id}/registry-logo`.

### 3.5 Roles (h-dcn `cognito:groups`) — to map onto platform entitlement

Read: `Events_Read|Events_CRUD|Events_Export|Regio_All|` regional board roles. Write: `Events_CRUD|Webmaster|Tour_Commissioner|Regional_Chairman_*`. Financial: `Events_CRUD|National_Treasurer|Regional_Treasurer_*`. Full (incl. Toegangsbeheer): `Events_CRUD|Webmaster|Tour_Commissioner|System_User_Management`. Export: `Events_CRUD|Events_Export|National_Secretary|Regional_Secretary_*`. **Regional scoping** (`Regional_*` limited to their region) is the same concept as the Members `region` scope dimension.


---

## 4. Target architecture (Events as a SAM-backed module)

Keep DynamoDB and the serverless stack (hint §1: tenancy, not the database engine, is the change that matters). Layer per steering 35:

```
React / TS (myAdmin SPA, lazy-loaded feature module)   presentation only; DTO over HTTPS, never DynamoDB
   │
API Gateway → Lambda HANDLER (thin adapter): parse · verified identity + tenant context · authorize
   │           (entitlement + regional) · shape HTTP        ← sam/shared toolkit adopted ONCE
Domain SERVICE  event rules · validation · authorization · workflow (storage-agnostic)
   │
Repository      the ONLY DynamoDB touch-point; pins tenant_id; domain ops not get_raw_item
   │
DynamoDB        tenant_id PK, GSIs, conditional writes, transactions
```

- **Auth:** the **same myAdmin Cognito pool + JWT authorizer** as the platform; tenant identity **only** from the verified token (never body/path/query). The module registers a `MODULE_REGISTRY` entry with `backing.kind = "sam"` (+ `api_base_env`, `data_namespace`).
- **Entitlement:** `tenant_modules` row (the module is enabled per tenant like any module); per-tenant authorization read from **token claims**, not MySQL.
- **Frontend:** a lazy-loaded `events` feature module in the myAdmin SPA using the shared UI (steering 32), `apiService`, `AuthContext`/`TenantContext`, routing guards and i18n — exactly the Members frontend-standard list in the S5 migration plan §"Frontend + UI framework". **Pilot is backend-first; UI stays on h-dcn until parity** (S5 precedent).
- **Scheduled job:** re-home the EventBridge hourly status scheduler as the module's own scheduled Lambda (same stack), tenant-aware (iterate tenants/intervals deterministically; the current global `scan()` is incompatible with the tenant-pinned repository).

## 5. DynamoDB key design + data model

Two tables when the module owns its data (hint §3 + steering 35 rule 5a — a module keeps its OWN table; never reuses another plane's store). **Decide the shared-event/order question in §6 first.**

### 5.1 Parties and events (module-owned)

| Record | PK | SK |
| --- | --- | --- |
| Event | `tenant_id` (= `<t>`) | `event#<event_id>` |
| Event config / register settings | `<t>` | `eventconfig#<event_id>` (or attributes on the event item) |
| Access grant | `<t>` | `event#<event_id>#access#<principal_id>` |
| Registry claim | `<t>` | `event#<event_id>#claim#<row_id>` |

- **Listing GSI:** `GSI1PK = tenant_id`, `GSI1SK = gsikey` where a record's `gsikey` is `event#<start_date>#<event_id>` → events by date within a tenant.
- Include the entity id in the sort key (not the partition key only) so one busy tenant does not hot-spot the partition.
- **Tenant in the PK is the whole boundary** — a query can never cross tenants.
- Event field layout follows **fixed ⊕ variable** (steering 38): the platform base event fields (name, type, dates, status) ⊕ a per-tenant overlay (taxonomy labels, regions, register settings, fee/notes) held in `config#*` rows authored by the module.

### 5.2 Table choice

- If Events shares `Orders`/`Products` with Webshop (§6), those live in the **Webshop module's** table; Events reads them through the Webshop module's API (cross-plane/module call passing the token) — **never** by reaching into a sibling's table.
- Otherwise Events keeps its own table(s), managed **outside CloudFormation with `DeletionPolicy: Retain`** (h-dcn `aws-dynamodb.md`: a past CFN-managed table deletion lost production data). `test_`-prefixed per env, pinned in `sam/events/samconfig.toml`.

## 6. Cross-module boundary — the decision to settle FIRST (open)

h-dcn's Events is entangled with Members and Webshop **because they share one stack and one set of tables**. Under the platform's per-module model, each module owns its data; the boundary options are:

1. **Events owns only events; Orders/Products are the Webshop module's** (events reference them by id, read via the Webshop API). Cleanest ownership; matches ADR 0003's "one SAM stack hosting three modules, **each entitled independently**".
2. **Events owns its own orders for event bookings; Webshop owns catalog/shop orders** (split `Orders` by `source_id`). Risks two writers to one booking lifecycle and duplicated lock/payment logic.
3. **A shared "orders" capability extracted to `sam/shared/`** — **only on the rule of three** (steering 35/37); do **not** extract prematurely. Booking lifecycle is currently only Events+Webshop (two consumers) — keep it module-local until a third needs it.

**Recommendation (to confirm):** option **1** — Events = events + event access + registry claims; **bookings/orders/payments/products belong to the Webshop module**; event→product link is a stored `product_ids` reference. This keeps one writer per aggregate and honours per-module tables. **It is a larger scope split than the hints imply and must be agreed before any table is created.** The alternative (option 2) is lighter to port but risks a split-brain booking lifecycle — record the trade-off in an ADR.

Related sub-decisions:
- **Event access** currently lives as `Members.allowed_events[]`. Under the platform model, the grant belongs to **Events** (`event#<id>#access#<principal>`), with the Members directory providing the principal list — not a field written into the Members record.
- **Registry claims** (which club/row a member claimed) are Events-owned.
- **Payments** (Mollie + manual) are the Order/Payment aggregate's — Events' dashboard **reads** totals, does not own the payment store.


---

## 7. Tenant safety by construction

- **One data-access layer is the only code allowed to call DynamoDB** (hint §4 + steering 35/39). Every repository method requires `tenant_id` and builds keys itself.
- **CI check:** fail the build on direct DynamoDB calls outside the repository (mirror `test_handler_repository_boundary.py` + `check_sam_config_crud.py`).
- **Leakage tests written first:** create data as tenant A and prove tenant B can never read/update/delete it, on every endpoint (mirror `test_members_repository_tenant_invariant.py`). Cross-tenant read → indistinguishable 404 for reads, 403 for writes (Members Property 4).
- **S3 files** (posters, logos, registry artifacts) use a **tenant-prefixed key** and per-tenant serving — no shared public prefix that leaks across tenants.
- **Structural-only caveat (steering 35 rule 5):** isolation is the repository-pinned partition key; the `LeadingKeys` IAM backstop stays an **undeployed plan**. State this honestly; do not claim IAM enforcement.

## 8. Authorization

- **Global roles** (`Webmaster`, `System_User_Management`, `SysAdmin`) read from `cognito:groups`; **per-tenant** roles from the projected token entitlement (`has_capability`).
- **Map h-dcn roles → module capabilities** (`events_read`, `events_write`, `events_financial`, `events_export`, `events_full`) and **regional scope** → a tenant-configurable **scope dimension** (`region`), exactly the Members `resolve_scope_access` pattern (`admin`/`Regio_All` → all; `Regional_*` → subset; capability `required_for` without a grant → deny). This is Rung 2 (declarative rule), **not** a tenant-specific service.
- **Reuse platform audit logging, rate limiting and security middleware** (hint §5) — the public endpoints (`/events-public`, verify-password, registry) keep their throttling and become the fenced public-intake exception per steering 44.
- **The session JWT** (verify-password → registry) is a module concern; keep it isolated behind the repository/domain, with the secret from env (fail-fast), never hardcoded.

## 9. Configuration

Move h-dcn's hardcoded constants into the platform's **tenant parameters / `config#*` rows** (hint §6, steering 36/38):

| Was hardcoded in h-dcn | Becomes |
| --- | --- |
| Event type taxonomy (`eventTypes.ts`), categories, participation modes, order flows | tenant config (labels per-language; values language-neutral) — **Rung 1** |
| Regions / `linked_regio` set | the tenant's **scope dimension** values (shared with Members' `region`) — **Rung 1–2** |
| Register settings (row label, claim mode, logo-upload flag), event password policy | event config / tenant config |
| Email templates (confirmation, admin notification, …) | tenant mail config + template store (S3 body) |
| Fee/rounding/currency, branding | tenant parameters |
| Payment provider (Mollie) | tenant-driven config; never hardcoded |

Everything tenant-varying is **data**, authored by the module, resolved at runtime — no per-tenant code branch (steering 38).


---

## 10. Phased plan (each phase independently deployable; mirror S5)

| Phase | Work | Exit criterion |
| --- | --- | --- |
| 0. Inventory + boundary | List routes, entities, roles, integrations, secrets, hardcoded constants, data volumes; **settle the Events↔Members↔Webshop boundary (§6)**; decide the data-model-vs-hook items | Inventory reviewed; boundary decided (ADR) |
| 1. Design | Key schema, table choice, module registration, permission/capability map, scope dimension | Design signed off |
| 2. Register + entitle | `events` in `MODULE_REGISTRY` (`backing.kind=sam`); entitle the pilot tenant via `tenant_modules`; confirm projection carries `events` + roles; `has_capability` resolves | Entitlement answers for `events` |
| 3. Tenancy layer (read) | Data-access module + repository (tenant-pinned); verified-identity + tenant-context at the edge; leakage tests | All leakage tests pass |
| 4. Backend port — read | Re-implement READ routes on the tenant-aware layer (dashboard, lists, reports/CSV) | Read parity on staging |
| 5. Backend port — write | Create/update/delete/clone, config writes (Change-Op), lock/unlock, claims, access, manual payment | Write parity on staging |
| 6. Scheduled job | Re-home the EventBridge hourly status scheduler, tenant-aware | Scheduler transitions verified per tenant |
| 7. Frontend port | Move event screens into the myAdmin SPA feature module, behind a feature flag | Screens usable end to end |
| 8. Data migration | Idempotent converter + ledger, dry run, staging run | Reconciliation matches source |
| 9. Cutover | Freeze, delta migration, flip routes | Production verified |
| 10. Hardening + governance | Alarms, backups/PITR, docs, entitlements; fold conventions into steering + ADR | Handover complete |

**Gate:** Phase 0 depends on the S5 Members **Go** decision (roadmap: further app migrations are gated on it).

## 11. Data migration method

1. **Export** the source table (DynamoDB export to S3, or a parallel Scan) — the old table is **never** modified in place.
2. **Convert** each item: rewrite keys with the tenant prefix and the new SK shape; transform fields (e.g. taxonomy/labels → config; `allowed_events[]` → access grants).
3. **Idempotent:** conditional puts + an **old-key → new-key mapping** table (re-running is a no-op).
4. **Dry-run mode** (`--dry-run` default) that reports what would be written.
5. **Ledgered + pipeline-run** (`sam-data-migration-framework.md`): `sam/events/migration/0001_*.py` scripts recorded per environment, run AFTER the Lambda deploy so contract+data ship together (expand→migrate→contract).
6. **Reconcile before sign-off:** item counts per entity type, registrations per event, payment totals, claim counts.
7. **Create the existing customer as a normal tenant** with its configuration moved into tenant parameters (hint §8.6).

Primary source: the h-dcn `Events` table (plus the event-scoped slices of `Orders`/access) — **not** a hand-built fixture (steering 39 "prove round-trips against REAL data").

## 12. Cutover plan

1. Build the key schema + data-access layer. 2. Pass cross-tenant leakage tests. 3. Dry-run into staging. 4. Full staging migration + reconcile. 5. Freeze the old app; run the final delta migration. 6. Reconcile again; switch the SPA routes to the new module. 7. **Keep the old stack read-only for one full event cycle** before decommissioning (hint §10) — **avoid cutover near a live event**.


---

## 13. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| **Cross-tenant data exposure** | Single data-access layer; CI boundary check; leakage tests as a release gate (steering 35/39) |
| **Split-brain booking lifecycle** if Events/Webshop both write orders (§6) | Decide the boundary up front; **one writer per aggregate**; reference, don't reach into a sibling's table |
| **Data loss / mismatch in migration** | Idempotent converter + ledger, dry run, reconciliation, old table kept intact (steering 39 / migration framework) |
| **Reader/writer contract drift during transition** | **Expand → migrate → contract**; the C7 `choices→options` PROD incident is the cautionary case |
| **Hidden hardcoded behaviour** | Phase 0 inventory of every constant; push down the Rung ladder |
| **Hot partitions** | Entity id in the sort key; load test before cutover |
| **Cutover during a live event** | Avoid cutover near active events; keep the old stack read-only + rollback path |
| **Unverified-auth migration gap** | Replace `extract_user_credentials` with `sam/shared` verified identity from the first handler; fail-safe |
| **Scheduled job without tenant context** | Re-home the EventBridge status scheduler as tenant-aware; never a global `.scan()` |

## 14. Open questions / decisions to settle

- **§6 boundary:** Events-only vs Events-owns-bookings vs shared orders capability — **the first decision**.
- **Payments / ticket PDFs:** S3 or DynamoDB-only, and which module owns them (hint §12).
- **Table choice:** dedicated Events table(s) vs a shared serverless table (recommendation: per-module own table, steering 35 rule 5a) (hint §12).
- **Which dates/events the cutover must avoid.**
- **Does Events need the live Pool A PreTokenGen trigger,** or does the authoritative fallback suffice (same conditional as S5 Step 7)?
- **Is any Events concept genuinely data-model** (a Members-"household"-class gap) rather than config/rule/hook?

## 15. All-planes delivery + CI/CD tasks (when this graduates to a spec)

Per steering 40, the eventual `requirements.md` / `design.md` / `tasks.md` must:

- **Enumerate every plane** and write a task per affected plane: the SAM module plane (`sam/events/**`), the Flask/MySQL plane where governance changes (`backend/src/**` — module registry entry, provisioning/entitlement), the React frontend (`frontend/src/**`), the **stored DATA / migrations** (`sam/events/migration/**`), and the **admin-facing UI**. "Backend done" is not "feature done".
- **Include the CI/CD surface explicitly** (steering 43): the quality gates (per-PR CodeQL + GitGuardian; nightly Full Test Suite); the **branch→env deploy** path (`test`→TEST, `main`→PRODUCTION) and WHICH deploy workflow(s) its paths trigger (`deploy-sam-events` — a **new** workflow mirroring `deploy-sam-members.yml`, OIDC → `NonprofitDeployRole`), deployed via the codified `sam/events/samconfig.toml` — **never a hand-typed deploy**; the new workflow + `samconfig.toml` + IAM/OIDC wiring as its **own** task; and the **promote `test`→`main`** step as the production-release gate.
- **Include a task for the migration ledger/pipeline step** (`sam-data-migration-framework.md`) so backfills are not hand-run.

## 16. Cross-references

- **Module contract:** `.kiro/specs/Common/Serverless-applications/multi-tenant/s1-prepare-platform/module-contract.md` (four seams: Register, Entitle, Authorize, Scope).
- **Roadmap:** `.kiro/specs/Common/Serverless-applications/multi-tenant/Analysis/overall_roadmap.md` (S5 = Members pilot; Events is the next app; further migrations gated on the Go/No-Go).
- **Precedent (Members):** `.kiro/specs/Members/_archive/01 - members-config-projection-and-cleanup/s5-members-first-migration/` (`go-no-go.md`, `migration-plan.md`).
- **Backlog:** `.kiro/specs/myBacklog/sam-data-migration-framework.md`, `sqs-analysis.md`.
- **Steering:** `35-sam-module-architecture-sam.md`, `38-sam-module-field-config.md`, `39-backend-data-access-sam-dynamodb.md`, `40-spec-workflow.md`, `43-cicd-deploys.md`, `44-sam-public-intake.md`, `22-authentication.md`, `36-config-and-parameters.md`.
- **Source of state:** `/home/peter/projects/h-dcn` — `backend/handler/*`, `backend/template.yaml`, `frontend/src/modules/events/`, `frontend/src/config/eventFields/eventTypes.ts`, `docs/events/`, `.kiro/steering/aws-dynamodb.md`.
- **h-dcn Events specs:** `.kiro/specs/Events/*` (generic-event-booking, closed-community-booking, public-event-calendar, etc.).

---

## Appendix A — The Claude hints, reconciled

The incoming hints (files `001 plan of approach to migrate events `) are directionally correct; this candidate adopts them and adds what they under-weight:

- **Keep DynamoDB + serverless; re-key by tenant; single tenant-aware data-access layer; attach to myAdmin Cognito; phased parallel-run; idempotent converter + dry-run + reconcile; old table never modified; alarms/PITR/Retain; avoid cutover near a live event** — all adopted (hints §1–§12).
- **Added by this candidate:** the **cross-module boundary** (Events↔Members↔Webshop share orders/products/access today — §6), the **one-module-not-N-handlers** structure and the `sam/members` recipe (§2), **expand→migrate→contract** + the **ledgered migration framework**, the **fixed⊕variable field model / Rung ladder**, the **per-module-own-table** rule (rule 5a), the **all-planes + CI/CD** definition of done, and the honest **structural-only isolation** caveat (no deployed `LeadingKeys`).

