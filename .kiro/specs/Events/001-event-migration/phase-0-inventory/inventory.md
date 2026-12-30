# Inventory — Events Phase 0: Inventory (Events 001 / Phase 0)

**Status:** Draft — Phase 0 inventory output (read-only survey). Owner review pending (T0.12).
**Snapshot:** 2026-12-29 UTC · h-dcn `main` @ `6c62daf` (2026-12-11) · AWS nonprofit `506221081911`,
`eu-west-1`, profile `nonprofit-deploy`.

**Sources:** `h-dcn/backend/template.yaml` (SAM API routes), `backend/handler/*/app.py`,
`backend/layers/auth-layer/python/shared/auth_utils.py` + `event_access.py`,
`frontend/src/config/eventFields/eventTypes.ts`, `frontend/src/modules/events/*`,
`frontend/src/modules/eventBooking/*`, read-only DynamoDB scans (`nonprofit-deploy`, 2026-12-29).

## 1. Routes (R1)

### 1.1 Admin / auth'd (Events-owned)

| Method | Path | Handler (CodeUri) | Auth / permission |
| --- | --- | --- | --- |
| POST | `/events` | `handler/create_event` | `events_create`; also handles **clone** via body `clone_from` (`_handle_clone`) |
| GET | `/events` | `handler/get_events` | `events_read` |
| GET | `/events/{event_id}` | `handler/get_event_byid` | `events_read` OR `hdcnLeden` OR `Regio_Pressmeet`/`Regio_All`/`event_participant` |
| PUT | `/events/{event_id}` | `handler/update_event` | `events_update`; also manual status override when body = `{status}` only |
| DELETE | `/events/{event_id}` | `handler/delete_event` | `events_delete` |
| GET | `/admin/events/{event_id}/access` | `handler/manage_event_access` | `events_crud` / `system_crud` (see F2) |
| POST | `/admin/events/{event_id}/access` | `handler/manage_event_access` | `events_crud` / `system_crud` |
| GET | `/admin/events/{event_id}/dashboard` | `handler/admin_event_dashboard` | ADMIN_ROLES `{Products_CRUD, Regio_All, System_CRUD, Events_CRUD}` |
| GET | `/admin/events/{event_id}/export-csv` | `handler/admin_export_orders_csv` | ADMIN_ROLES `{Products_CRUD, Regio_All, System_CRUD, Events_CRUD}` |
| GET | `/admin/events/{event_id}/preparation-pdf` | `handler/generate_preparation_pdf` | ADMIN_ROLES `{Products_CRUD, Regio_All, System_CRUD, Events_CRUD}` |
| GET | `/admin/events/{event_id}/claims` | `handler/admin_event_claims` | ADMIN_ROLES `{Products_CRUD, Regio_All, System_CRUD}` |
| POST | `/admin/events/{event_id}/claims/{row_id}` | `handler/admin_event_claims` | ADMIN_ROLES `{Products_CRUD, Regio_All, System_CRUD}` |
| DELETE | `/admin/events/{event_id}/claims/{row_id}` | `handler/admin_event_claims` | ADMIN_ROLES `{Products_CRUD, Regio_All, System_CRUD}` |
| GET | `/presmeet/clubs` | `handler/get_club_registry` | `events_read` |
| POST | `/presmeet/clubs/assign` | `handler/assign_club` | `events_read` |
| POST | `/sync-google-calendar` | `handler/sync_google_calendar` | admin-only / internal invocation (called by update/delete event) |

### 1.2 Public / fenced (Events-owned)

| Method | Path | Handler | Auth |
| --- | --- | --- | --- |
| GET | `/events-public` | `handler/get_events_public` | public (status = `published`) |
| GET | `/events/public/{slug}` | `handler/get_event_public` | public |
| POST | `/events/{event_id}/verify-password` | `handler/verify_event_password` | public; API GW throttle 10 req/IP/min; returns a short-lived JWT session token (`JWT_SECRET_BASE`) |
| GET | `/events/{event_id}/registry` | `handler/get_event_registry` | session token (`X-Session-Token`) OR member `allowed_events` OR admin role |
| POST | `/events/{event_id}/onboard` | `handler/event_onboard` | public (closed-community registration) |
| POST | `/events/{event_id}/registry-logo` | `handler/upload_registry_logo` | member own registry row OR `{Products_CRUD, Webshop_Management}` |
| POST | `/analyze-poster` | `handler/analyze_poster` | public — **NO auth** (OpenRouter poster analysis) |

### 1.3 Booking / Order-Payment routes (Order/Payment (Webshop)-owned — referenced by the event flows)

These live in the same API and are called by the event-booking UI but belong to the **Order/Payment
(Webshop)** module (D1/D4); Events will read via that module's API:

- `/booking` (GET `get_order`), `/booking/{id}/submit` (`submit_order`), `/booking/{id}/pay`
  (`create_payment`), `/booking/{id}/delegates` (POST/DELETE `manage_delegates`),
  `/booking/{id}/invite-email` (`send_delegate_invitation`).
- `/admin/booking/lock`, `/admin/booking/{id}/unlock`, `/admin/booking/unlock` (`lock_orders` —
  booking lock/unlock, event-admin operation).
- `/orders/*`, `/payments/*`, `/admin/orders/*`, `/admin/payments/*`, `/products/*`,
  `/admin/products/*` (Webshop + order/payment admin).
- POST `/mollie-webhook` (`mollie_webhook`) — payment provider callback (Order/Payment).

## 2. Entities & ownership (R2)

### 2.1 `Events` table (Events-owned)

- **Key:** `event_id` (S) — partition key only; **no GSI** (`aws dynamodb describe-table Events`).
- **Generated** (`create_event` L254-260): `event_id` (uuid4), `status` = `draft`, `created_at`
  (utcnow iso), `created_by` (user email).
- **Allowed fields** (`create_event` L262-274): `name`, `event_type`, `event_category`, `participation`,
  `linked_regio`, `location`, `slug`, `poster_url`, `start_date`, `end_date`, `registration_open`,
  `registration_close`, `payment_deadline`, `constraints`, `product_ids`, `landing_page`,
  `event_password`, `registry_config`, `participants`, `cost`, `revenue`, `notes`.
- **Required:** `name`, `event_type`, `start_date`, `end_date`, `linked_regio` (L34).
- **Status vocabulary:** `VALID_STATUSES = {draft, open, closed, archived}` (create_event L35,
  update_event L40); manual transitions `draft→open`, `open→closed`, `closed→open`
  (`ALLOWED_MANUAL_TRANSITIONS`, update_event L109-113). **But live data is `published`** (167 of
  170) and code reads `published` (`get_events` L88, `get_event_public` L86, `get_order` L257/336,
  `update_event` L413, `get_events_public` L8/98) → **finding F1**.
- **`constraints[]`** (event capacity limits, enforced at order submit): each
  `{key, label, max>0, counting_rule, product_id?, field_name?}` (`event_constraints.py` L45-48);
  `VALID_COUNTING_RULES = {count_items_by_product, count_distinct_clubs, sum_field}` (create_event
  L36 / update_event L108). Enforced by `submit_order` → `validate_submission` →
  `validate_event_constraints` (counts orders in status `{submitted, locked}`; the current row is
  excluded on resubmit). Hidden from public payloads (`get_event_public`, `get_events_public`
  whitelist). See **finding F6** on the `counting_rule` name (`count_distinct_rows` vs
  `count_distinct_clubs`).
- **`registry_config` keys read:** `s3_path`, `row_label` (default `row`), `claim_mode` (default
  `first_come_first_served`; also `email_restricted`) — `event_onboard` L535-552,
  `get_event_registry` L210-230, `admin_event_claims` L151/301.
- **`event_password`:** bcrypt hash; raw password **≥ 4 chars** (create_event L241-250, update_event
  L349-360).
- **`landing_page`:** object with `enabled` + `slug` (slug uniqueness check in create_event).
- **Set by other handlers:** `updated_at`, `status_changed_at`, `status_changed_by` (scheduler /
  update_event), `google_calendar_event_id` (Google Calendar sync), `poster_uploaded_to_photos`
  (Google Photos upload dedupe marker — `sync_google_calendar` L546-554; **not carried — D11**).
- **`registry_claims`** (claims storage): a **map on the event record** —
  `row_id → {member_id, email, name, claimed_at}` — written atomically (`event_onboard` L251-261,
  `admin_event_claims` L408-421: `SET registry_claims.#row = :claim` with `attribute_not_exists`).
  **D3/§6.1 design change:** the target moves claims to `event#<event_id>#claim#<row_id>`.
- **`description`** — on the record (set via `update_event` `updatable_fields`, used in the
  calendar-sync payload); **not** in `create_event`'s allowed list.
- **Clone** (`create_event` `_handle_clone` L296-332): `POST /events` with `clone_from` copies
  `event_type`, `product_ids`, `constraints`, `location`; new event `draft`, dates cleared.

### 2.2 Shared tables (ownership per D1–D4)

| Table | Key / GSI | Owner | Fields seen | Notes |
| --- | --- | --- | --- | --- |
| `Orders` | PK `order_id`; GSIs `CustomerOrdersIndex`, `OrderStatusIndex`, **`event-member-index`** (PK `source_id`, SK `member_id`) | **Order/Payment (Webshop)** | `source_id` (`<event_id>` or `"webshop"`), `member_id`, `items[]`, `status`, `payment_status`, `total_amount`, `total_paid`, `registry_row_id`, `mollie_payment_id`, `version`, `created_at/updated_at`, `status_history` | event bookings: `source_id = event_id` |
| `Payments` | PK `payment_id` | **Order/Payment (Webshop)** | `order_id`, `amount`, `status`, `provider`, `method`, `mollie_payment_id`, `registry_row_id`, `variant_items`, `created_at`, `created_by` | 1 Order : N Payments |
| `Producten` | PK `product_id` | **Order/Payment (Webshop)** | product price etc. | referenced by `event.product_ids`, `order.items[].product_id` |
| `Members` | PK `member_id` | **Members** | `allowed_events[]`, `email`, `registry_row_id`, … | event access today via `allowed_events` (D2 → Events-owned grant) |
| `Counters` | — | shared/Order | — | order-number counter |
| `Memberships`, `Carts`, `StockMovements` | — | Members/Webshop | — | 9 / 0 / 0 items |

### 2.3 Relations

```
Events.product_ids[]       → Producten.product_id
Orders.source_id           → Events.event_id | "webshop"
Orders.member_id           → Members.member_id
Orders.registry_row_id     → registry row (registry_config.s3_path JSON)
Payments.order_id          → Orders.order_id
Members.allowed_events[]   → Events.event_id  (D2 → becomes Events-owned access grant)
event.registry_config.s3_path → S3 registry file (invitee_registry.json)
event.registry_claims[row_id] → {member_id, email, name, claimed_at}   (current claims storage)
```

## 3. Roles → capabilities + regional scope (R3)

### 3.1 h-dcn role → permission map (`auth_utils.py` L337-380)

- `System_CRUD` → `*` (full) · `System_User_Management` → users_manage, roles_assign ·
  `System_Logs_Read` → logs_read, audit_read
- `Events_CRUD` → events_create, events_read, events_update, events_delete, events_export
- `Events_Read` → events_read, events_list · `Events_Export` → events_export, events_read
- `Products_CRUD` / `Products_Read` / `Products_Export` → products_* · `Webshop_Management` →
  products_* + orders_manage + webshop_access
- `Members_CRUD` / `Members_Read` / `Members_Export` (Members)
- `hdcnLeden` → profile, members_self, events_read/list, products_*, webshop, carts_*,
  orders_create/read_own, payments_create/read_own
- `event_participant` → profile, members_self, events_read/list
- Region roles `Regio_*` grant no permission by themselves (scoping only).

### 3.2 Regional scope (`determine_regional_access`, auth_utils ~L240)

- `System_CRUD` / `System_User_Management` → all (admin) *(h-dcn only — in the platform `System_CRUD` is a global role, not tenant-data access; see §3.3)*
- `Regio_All` → all (national)
- `Regio_<region>` → subset (regional)
- else none

Region values (`eventTypes.ts`): `regio_all`, Noord-Holland, Zuid-Holland, Friesland, Utrecht, Oost,
Limburg, Groningen/Drenthe, Brabant/Zeeland, Duitsland, Overig.

`regio_all` is the **wildcard** (`*` = `Regio_All`) — not a `ScopeDimension.values` entry; the 10
named regions are the dimension values.

Event-level regional scoping: `linked_regio` on the event; only `rlv` / `regio_rit` require it
(`REGIO_LINKED_EVENT_TYPES`).

**Platform model** (`sam/members/domain/scope_dimensions.py`, Members): a tenant-configurable
**scope dimension** — for h-dcn: **`region`** (`values` = the 10 regions, `enabled`, `required_for`
lists the capabilities that require a scope grant). A user's grant is either **all** (`*`) or
**specific** value(s) (`Regio_<region>`); stored as `scopegrant#<email>#<dimension>` and resolved by
`resolve_scope_access`; a `required_for` capability held with **no** grant → **deny**.
(In the platform `System_CRUD`/`SysAdmin`/`Administrators` are *global* roles — not the h-dcn
`System_User_Management` admin shortcut — see §3.3.)

### 3.3 Current → planned mapping (to settle in Phase 1)

**Platform convention** (from Members — `backend/src/auth/cognito_roles.py`,
`sam/members/handler/_routes_spec.py`, `MODULE_REGISTRY`):

- module **roles** follow `<Module>_<Action>`: `Members_CRUD` / `Members_Read` / `Members_Export`
  (the module's `required_roles`); for Events: **`Events_CRUD` / `Events_Read` / `Events_Export`**.
- module **capabilities** are colon-namespaced: `members:read`, `members:write`,
  `members:export`, `members:admin` → for Events: **`events:read`, `events:write`,
  `events:export`, `events:admin`**.
- `ROLE_PERMISSIONS` expands: `_Read` → read; `_Export` → read + export; `_CRUD` → read + write +
  export + **admin**.

| h-dcn today | platform role | platform capability |
| --- | --- | --- |
| `Events_Read` | `Events_Read` | `events:read` |
| `Events_CRUD` | `Events_CRUD` | `events:read`, `events:write`, `events:export`, **`events:admin`** |
| `Events_Export` | `Events_Export` | `events:read`, `events:export` |
| h-dcn `System_User_Management` (Toegangsbeheer) / `Webmaster` / `Tour_Commissioner` | **tenant administrator** | **`events:admin`** (the tenant-admin capability — the Members `members:admin` pattern) |
| `National_Treasurer` / `Regional_Treasurer_*` (h-dcn financial) | — | **no financial role/capability in Events (D12)** — event `cost`/`revenue` are ordinary event fields; FIN cross-module read only when the FIN module is activated (platform guidelines) |
| `Regio_All` / `Regio_<region>` / `Regional_Chairman_*` / `Regional_Secretary_*` | — | **not a capability** — a **scope grant** on the **`region`** dimension (§3.2) |

**Corrections to the earlier draft mapping** (owner review, 2026-12-29):

- **`System_CRUD` is NOT a tenant-data role.** `System_CRUD` / `SysAdmin` / `Administrators` are
  *global* roles (`cognito:groups`; `entitlement_resolver.GLOBAL_ROLES`) — they are **not** module
  `required_roles` and do **not** grant per-tenant module capabilities (`events:*`). Their remit is
  **system + tenant/module management** (e.g. `Tenant_Admin`'s `tenant_admin` / `tenant_config` /
  `tenant_users` / `tenant_modules`), **not** tenant-specific Events data.
- **Tenant administrator for Events** = the **`events:admin`** capability (tenant-admin level;
  mirrors Members' `members:admin`).
- **No `events_financial` / `events_full` capability names** — align to the Members vocabulary
  (`events:read`, `events:write`, `events:export`, `events:admin`); **no financial role in Events
  (D12)** — event `cost`/`revenue` are ordinary event fields; Finance cross-module only when the
  FIN module is activated.

**Scope applies to these capabilities** — tenant h-dcn scope == **`region`** (same as Members):

- a capability is scope-gated when listed in the `region` dimension's **`required_for`**;
- the grant is **all** (`*`, e.g. `Regio_All`) or **specific** (`Regio_<region>` → subset);
- a scoped capability held with **no** matching grant → **deny**;
- so `Regional_*` = `events:*` capability + a **scope grant** for their region; `Regio_All` /
  tenant-wide = capability + `*`.

## 4. Integrations (R4)

Integrations that **touch** the h-dcn Events app, with their **owner** (D1–D13). A row owned by
another module (Order/Payment · Webshop · Members) or marked OUT OF SCOPE is **not part of the
Events migration** — it is listed only so the boundary is visible.

| Integration | Code / handler | What it uses | Owner |
| --- | --- | --- | --- |
| **Mollie** — *not Events scope (D4)* | `pay_order`, `mollie_webhook` (POST `/mollie-webhook`), `create_payment` — called from the event-booking flow (`/booking/{id}/pay`) | payment provider (`mollie_payment_id`, webhook) | **Order/Payment (Webshop)** — Events only **reads** payment totals via the Webshop API |
| **S3** | events handlers, `upload_registry_logo`, `s3_file_manager` | `h-dcn-data-506221081911` (`events/*` posters/logos/registry), `h-dcn-reports`, `h-dcn-webshop-reports`, `h-dcn-frontend-506221081911` | Events (own artefacts); reports/public → platform |
| **Google Calendar — optional function (D13)** | `sync_google_calendar` (POST `/sync-google-calendar`; invoked from `update_event`/`delete_event` via `SYNC_GOOGLE_CALENDAR_FUNCTION`) | WIF (no static key); field `google_calendar_event_id` on Event. **Planned: tenant-activated optional function** (`FUNCTION_REGISTRY`, parent module `EVENTS`, `events_google_calendar`, `default_enabled: false`; toggled by Tenant_Admin via `/api/tenant/functions`; `function_guard`); all relevant parameters as tenant config (calendar id, credential/auth, timezone, event mapping). | **Events** (optional function) |
| **Google Photos (museum) — OUT OF SCOPE (D11)** | `sync_google_calendar` `_upload_poster_to_photos` (L376+; after calendar sync) → Photos Library API `/v1/uploads` → `mediaItems:batchCreate`; CLI backfill `scripts/sync_poster_to_google_photos.py` (Drive API, service account, folder "H-DCN Event Posters", `--all-published --dry-run`) | OAuth refresh token in **SSM `/h-dcn/google-photos-oauth`** (`GOOGLE_PHOTOS_OAUTH_PARAMETER`); dedupe via `poster_uploaded_to_photos`; poster archived permanently. **Not supported — D11 (dropped to reduce complexity); posters stay in S3 only.** | — (out of scope) |
| **EventBridge — OUT OF SCOPE (D10)** | `EventStatusSchedulerFunction` → `event_status_scheduler`, `Schedule: rate(1 hour)` | `draft→open` on `registration_open`; `open→closed` on `registration_close`; auto-locks submitted orders (`status` submitted→locked) + `status_history`. **Not re-homed — D10: no automated triggers; open/close is manual; public visibility is a read-time filter.** | — (out of scope) |
| **OpenRouter** | `analyze_poster` (POST `/analyze-poster`, **public**) | env `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` (free-model allow-list) | Events (or platform AI) |
| **Cognito** | user pool `eu-west-1_fcUkvwjH5` | auth (replaced by myAdmin Pool A on the platform) | Platform |

## 5. Secrets / env (R5) — names only

From events handlers (`os.environ.get`):

- **Tables:** `EVENTS_TABLE_NAME`, `ORDERS_TABLE_NAME`, `PAYMENTS_TABLE_NAME`, `PRODUCTEN_TABLE_NAME`,
  `MEMBERS_TABLE_NAME`, `COUNTERS_TABLE_NAME`
- **S3:** `FRONTEND_BUCKET`, `FRONTEND_BUCKET_NAME`, `REGISTRY_BUCKET_NAME`, `REPORTS_BUCKET_NAME`
- **Auth:** `JWT_SECRET_BASE` (session-token signing; **has a hardcoded default** → finding F3),
  `COGNITO_USER_POOL_ID`
- **Integrations:** `SYNC_GOOGLE_CALENDAR_FUNCTION`, `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`,
  `GOOGLE_PHOTOS_OAUTH_PARAMETER` (default `/h-dcn/google-photos-oauth` — **SSM parameter holding an
  OAuth refresh token** `{client_id, client_secret, refresh_token}` for the Google Photos museum;
  `SyncGoogleCalendarRole` grants `ssm:GetParameter` on it — **OUT OF SCOPE (D11)**, not migrated)
- **Template params:** `DataBucket`=`h-dcn-data-506221081911`, `S3ReportsBucket`=`h-dcn-reports`,
  `ReportsBucketName`=`h-dcn-webshop-reports`, `FRONTEND_BUCKET`=`h-dcn-frontend-506221081911`,
  table-name params (`EventsTable`=Events, `OrdersTable`=Orders, …), `ExistingUserPoolId`=`eu-west-1_fcUkvwjH5`.

Target on the platform: module env vars, fail-fast (no default) — steering 36.

## 6. Hardcoded constants → ladder (R6)

| Constant | Value / source | Ladder |
| --- | --- | --- |
| Event categories | `vergadering \| rally \| rit \| overig` (`eventTypes.ts` `EVENT_CATEGORIES`) | **R1** config |
| Types by category | vergadering: presmeet, alv, rlv, vbv, vergader_queue · rally: internationaal_treffen, nationaal_treffen · rit: openingsrit, regio_rit, tourweekend, sluitingsrit · overig: webshop, other | **R1** |
| `participation` | open, members, closed | **R1** |
| `order_flow` | catalog, attendee (+ labels) | **R1** |
| `regios` | regio_all + 10 (see §3.2) | **R1–R2** (scope dimension) |
| `linked_regio`-required types | rlv, regio_rit (`REGIO_LINKED_EVENT_TYPES`) | **R2** rule |
| counting rules | count_items_by_product, count_distinct_clubs, sum_field (+ `count_distinct_rows` accepted by enforcement — F6) | **R2** rule |
| labels (nl) | `EVENT_CATEGORY_LABELS`, `EVENT_TYPE_LABELS`, `PARTICIPATION_MODE_LABELS` | **R1** config (i18n) |
| statuses + manual transitions | draft/open/closed/archived; draft→open, open→closed, closed→open | domain **rule (R2)** |
| scheduler thresholds — OUT OF SCOPE (D10) | draft→open on registration_open; open→closed on registration_close — **no automated triggers** | — (dropped) |
| register settings | `registry_config`: s3_path, row_label (default `row`), claim_mode (first_come_first_served / email_restricted) | **R1** (per-event data) + rule |
| password policy | min 4 chars, bcrypt | **R1–R2** |
| email templates | `backend/email-templates/templates/{lang}/*.html` (e.g. delegate-invitation) | **R1** (template store) |
| currency / format | FE `formatCurrency` nl-NL EUR; `cost`/`revenue` numeric | **R1** |

## 7. Data volumes (R7)

Read-only scans (`nonprofit-deploy`, eu-west-1), 2026-12-29 (no writes):

| Table | Items | Note |
| --- | --- | --- |
| `Events` | **170** | status: `published` 167, `archived` 1, `draft` 2 (see F1) |
| `Orders` | **29** | `source_id`: `webshop` 26, event-orders 3 (3 distinct event ids) |
| `Payments` | **21** | |
| `Producten` | **104** | |
| `Members` | **1229** | Members module |
| `Counters` | 5 | |
| `Memberships` | 9 | Members module |
| `Carts` | 0 | |
| `StockMovements` | 0 | |

(`describe-table ItemCount` agrees for static tables; Events validated by scan.)

## 8. Frontend business logic (R10)

| Logic | h-dcn file | Class | Owner | Backend counterpart |
| --- | --- | --- | --- | --- |
| Cross-event aggregations: `totalEvents`, `totalParticipants`, `totalRevenue`, `totalCosts`, `totalProfit`, `avgAttendance`, `profitMargin` (L88-96, 164-165) | `frontend/src/modules/events/components/AnalyticsDashboard.tsx` | **must-become-server-authoritative** (cross-event aggregation) | Events | partial: `admin_event_dashboard` computes per-event `revenue_collected`/`revenue_expected`/`total_rows`/`registration_pct` (L175-251) — not cross-event |
| Order totals: `calculateTotal`, `calculateTotalFromProducts`, `calculateOutstanding` | `eventBooking/utils/priceCalculator.ts` | **must-become-server-authoritative** (price/total) | Order/Payment (Webshop) | `update_order_items` recalcs `total_amount` + version (L9, L212-256) |
| Access decision `checkEventAccess` (allowed_events + primary/secondary delegate) | `eventBooking/utils/accessControl.ts` | **duplicated** → React feedback; server authoritative | Events | `shared/event_access.py` (`has_event_access`, `verify_order_event_access`) |
| Optimistic lock: `checkVersion`, `simulateSaveSequence` | `eventBooking/utils/versionCheck.ts` | **duplicated** → client UX; server authoritative | Order/Payment | `update_order_items` enforces `version` → 409 (L185-191) |
| Poster file validation (type / 10MB) `validatePosterFile` | `events/services/eventPosterUpload.ts` | **presentation-only** (no server-side check found → server should enforce) | Events | none found (`s3_file_manager` accepts any content-type) |
| Form ↔ order-item mapping (`formStateToOrderItems`, `orderItemsToFormState`) | `eventBooking/utils/orderTransformer.ts` | presentation-only | — | — |
| Person form state helpers (`getMaxPersons`, `syncPersonName`, `getProductLinesWithNames`, `removePerson`) | `eventBooking/utils/personManagement.ts` | presentation-only | — | — |
| Taxonomy/regions hardcoded | `frontend/src/config/eventFields/eventTypes.ts` | **config** (R1–R2) | Events | — |

## 9. Boundary confirmation + findings (R8)

- **D1–D4 reconfirmed** against code: Events owns the `Events` table + claims/access; `Orders` /
  `Producten` / `Payments` are a separate aggregate (Order/Payment · Webshop); `Members.allowed_events`
  is today the access grant (D2 → Events-owned). No new cross-module coupling beyond the analysis.
- **D9 confirmed** — no join/entity concept (no household-like gap); relations are plain references
  (`product_ids`, `source_id`, `member_id`, `order_id`).

### Findings (for owner review — owner decides; not decided here)

- **F1 — Event status vocabulary mismatch.** `VALID_STATUSES = {draft, open, closed, archived}`
  (create_event L35, update_event L40) but live data has **167/170 `published`**, and code reads
  `published` (get_events L88, get_event_public L86, get_order L257/336, update_event L413,
  get_events_public L8/98, sync_google_calendar); `open` is treated as backward-compat. Decide the
  canonical status set in Phase 1. **Owner scope decision (D10):** no automated triggers — event
  open/close is a manual admin action; public visibility is a read-time filter ("show only published
  events after the current date"). So the canonical status set is decided without the automated
  `draft→open→closed` scheduler.
- **F2 — Permission-string mismatch.** `manage_event_access` / `lock_orders` call
  `validate_permissions_with_regions(..., ['events_crud'])` and `['system_crud']`, but the permission
  map has neither string (only `events_create/read/update/delete/export`; role `System_CRUD` → `*`).
  `System_CRUD` passes via `*`; `Events_CRUD` would be denied. Verify in Phase 1.
- **F3 — `JWT_SECRET_BASE` has a hardcoded default** (`'h-dcn-event-session-secret'`,
  get_event_registry L47) — fail-fast gap (steering 36) to fix on the platform.
- **F4 — Poster validation is frontend-only** (`validatePosterFile`: type + 10MB) — no server-side
  check found.
- **F5 — Google Photos museum upload rides on `sync_google_calendar` (easy to miss).** After the
  Calendar sync, `_upload_poster_to_photos` (L376+) posts the poster to the **Google Photos Library
  API** (`/v1/uploads` → `mediaItems:batchCreate`), deduped by the event field
  `poster_uploaded_to_photos` (L546-554). Auth = OAuth refresh token in **SSM
  `/h-dcn/google-photos-oauth`** (`GOOGLE_PHOTOS_OAUTH_PARAMETER`; user-consent scope — WIF cannot
  replace it). A separate CLI backfill exists: `scripts/sync_poster_to_google_photos.py` (Google
  **Drive** API, service account, folder "H-DCN Event Posters", `--all-published --dry-run`).
  Decide in Phase 1 whether the platform keeps this museum (and how — no Google Photos equivalent on
  the platform). **Owner decision (D11): NOT supported — out of scope; posters stay in S3 only.**
- **F6 — `counting_rule` naming mismatch (`count_distinct_rows` vs `count_distinct_clubs`).**
  `event_constraints.py` documents `count_distinct_rows` as the rule and `count_distinct_clubs` as a
  backward-compat alias (L11-13, L128); but `VALID_COUNTING_RULES` in create_event (L36) /
  update_event (L108) only allows `count_distinct_clubs` (+ `count_items_by_product`, `sum_field`).
  So the API rejects `count_distinct_rows` even though enforcement accepts it (and it is the
  documented canonical name). Decide the canonical name in Phase 1.
- **F7 — Event fields/enums live only in the frontend; the backend does not validate the enums.**
  `frontend/src/config/eventFields/` (`EVENT_FIELDS` + `eventTypes.ts`) is the authoritative field
  and enum definition (~42 field defs in 7 groups; enums via `enumOptions`: `event_type`,
  `event_category`, `participation`, `linked_regio`, `order_flow`, `status` = `draft/published/
  archived`). The backend only requires `event_type` present — `event_category` / `participation` /
  `order_flow` / `linked_regio` are enforced only by the frontend `<select>`; `eventTypes.ts` is a
  TS constant (not tenant config). Target: the Members field-config pattern (analysis §9.1).

- **F8 — No input sanitation on the public poster analyzer (`analyze_poster`).** The handler takes
  `image_data` / `s3_key` from an **unauthenticated** `POST /analyze-poster` and sends the image
  straight to the vision model: no server-side size/type validation (F4 — frontend-only check), no
  prompt-injection pre-flight and no throttle (steering 44). Cross-ref
  `.kiro/specs/Common/Frameworks/ai-service/` — the shared AI seam sanitises **text** paths only.
  **D14** owns the fix for the Events port: image payload validation + public-endpoint throttle.

## 10. Notes

- Read-only: no h-dcn or myAdmin data/infra changed.
- Owner review (T0.12) pending.
