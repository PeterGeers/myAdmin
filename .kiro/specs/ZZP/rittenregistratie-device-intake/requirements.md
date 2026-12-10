# Paired-Device Trip Intake — Requirements

**Status:** Draft (created 2026-12-10) · **decisions locked in §0** · owner sign-off pending on §16
**Area:** ZZP — special (module) spec · **Planes:** Flask + MySQL, frontend, data migration, ADR
**Source:** `.kiro/specs/myBacklog/session-hardening.md` §B.2 (options **B1** hashed device token + **B2**
pairing flow + **B4b** token-less Flask edge), issue **A3**
**Amends:** `.kiro/specs/ZZP/rittenregistratie/requirements.md` R11 AC 7 / AC 9 (§10)

---

## 0. Context and locked decisions

### 0.1 Why this exists

`Common/app-session-idle` shipped a 60-minute idle logout and a 24-hour ceiling. That is correct for
an office browser and **wrong for a phone in a van**: `/zzp/ritten/quick` lives *inside* the
authenticated app (`frontend/src/appPages.tsx:98` → `App.tsx`), so a driver who is driving for an hour
is logged out mid-shift, and a driver who was logged out cannot record the trip he just finished.

The data is tax evidence (odometer continuity, an audit trail, no silent edits), so "let anonymous
phones post trips" is not acceptable: anyone could pollute a tenant's Belastingdienst evidence. The
fix is a **credential, not anonymity** — a per-device, revocable, tenant+vehicle-scoped token minted
by an authenticated pairing step. "No login" then means "**no login after pairing**".

### 0.2 What this spec builds (one sentence)

A ZZP user pairs a phone once from the authenticated app; the phone then records trips through a
narrow, token-authenticated Flask edge that writes the *same* `zzp_trips` rows with the *same*
validation, without any user session.

### 0.3 Locked decisions (do not re-open in design)

| # | Decision | Rationale |
| --- | --- | --- |
| **D1** | Token is **opaque, high-entropy, hashed at rest**; scope = *create trip* + *read own context* only | A long-lived Cognito client (option B3) would grant a full user session to a possibly-shared phone; rejected in §B.2 |
| **D2** | **Self-pairing on the device**: the token is minted into the browser that is already logged in there (no QR, no code) | The secret never crosses a screen; pairs the device the user actually holds. A device that never logged in cannot be paired — accepted, QR deferred (§14) |
| **D3** | The edge is **Flask**, writing Flask data through the existing `TripService` | Steering `35` rule 5a forbids one plane persisting another plane's data; trips are Flask (`backend/src/services/module_registry.py:23, 285` — no `backing` key) |
| **D4** | Token resolves **tenant + vehicle + `created_by`**; the request body never carries a tenant | Mirrors SEC-3 (tenant from the credential, never from payload) |
| **D5** | **Create-only.** No update / cancel / gap-fill / import / commit / export scope | Blast radius must be "extra rows, reviewable", never "silent edits to tax evidence" |
| **D6** | Idempotent by `client_uuid` (unique per administration) | A phone in a tunnel retries; a duplicate must not double-book kilometres |
| **D7** | Revocation is immediate and admin-driven (`revoked_at`); no "undelete" | Lost/stolen phone is the main threat |
| **D8** | The device token is **not a session**: no roles, no module UI, no refresh, no expiry extension | It must not become a weaker second door into the application |

### 0.4 What this spec does NOT change (UI guarantee)

**The authenticated app keeps its current trip UI, byte for byte.** This spec adds a *second* entry; it
does not touch the first. Concretely, `/zzp/ritten/quick` (`frontend/src/pages/ZZPTripQuick.tsx`) and
everything it composes stay exactly as they are today:

| App behaviour (must stay identical) | Where it lives today | This spec |
| --- | --- | --- |
| **GPS** button, **destination only** (never on From): reverse-geocodes the current position into the To field | `ZZPTripQuick.tsx:396-443, 560-575` | untouched; the device page gets the same button, same placement |
| **"Start with previous end"**: From address = previous trip's end address, From odometer = previous `end_odometer`, else the vehicle's `start_odometer` (with the "Vorige: … km (…)" hint). Definition: `ZZP/rittenregistratie` R11 AC 11–14 | `ZZPTripQuick.tsx:215-245, 615-625` | untouched; the device page implements the **same** contract (R4, R5.9) |
| Route **preset cards** (`zzp_route_presets`, one-tap fill) | `components/zzp/RoutePresetCards.tsx` | untouched |
| Draft restore ("Concept hersteld") and the idle-draft flow | `Common/app-session-idle` + `hooks/useIdleSessionDraft.ts` | untouched |
| Gap warnings, validation, category/purpose lists, correction/audit flows in `ZZPTrips` | `ZZPTripQuick.tsx`, `services/zzp_trip_service.py` | untouched |
| The authenticated route family (`/api/zzp/*`) and its decorators | `routes/zzp_trip_routes.py` | untouched |

Two consequences, both deliberate:

- **No component is extracted from `ZZPTripQuick`.** An earlier draft of this spec proposed lifting its
  form into a shared `TripQuickForm`. That is exactly the kind of refactor that can change a working
  screen, so it is **forbidden here**: the device page gets its own (smaller) form, and `ZZPTripQuick`
  is guarded by a regression test that asserts GPS, the previous-end prefill and the preset cards still
  render (R5.9).
- **The device page is a subset.** It has no route presets (they are tenant ledger rows; giving the
  public path that read contradicts O1) and no correction/import/export actions. Those stay in the app.

Other invariants: `/zzp/ritten/quick` (authenticated quick entry) keeps its session and its idle policy;
the idle policy in `Common/app-session-idle` is untouched (60 min / 24 h / 5-min warning); the SAM plane
is untouched — no `ZZP_TRIPS` module key, no intake pipeline, no sync (rejected, §C.4.6).

## 1. Glossary

| Term | Meaning |
| --- | --- |
| **Device token** | Opaque bearer secret (`zzpd_v1_…`), hashed in MySQL, scoped to one administration + one vehicle |
| **Pairing code** | Short, single-use, 5-minute code that exchanges for a device token |
| **Device edge** | The token-authenticated `/api/public/zzp/*` routes that accept trip creates |
| **Device label** | Human name for a phone ("Peter – bus"), server-stamped into `created_by` and the audit trail |
| **Context** | Vehicles + last end-odometer *inside the token's scope*, so the phone can pre-fill without read access to the ledger |

---

## 2. Requirement 1 — Device credential

**User story:** As a ZZP user, I want my phone to hold a credential that only lets it add trips for my
own van, so that a lost phone cannot read or rewrite my administration.

#### Acceptance criteria

1. THE system SHALL store a device token **only as a SHA-256 hash** (`token_hash`), never in plaintext,
   and SHALL show the plaintext exactly once at pairing time.
2. THE token SHALL be generated from a CSPRNG with **≥ 256 bits** of entropy and carry a version
   prefix (`zzpd_v1_`).
3. THE token row SHALL be bound to exactly one `administration`, one `vehicle_id`, one `created_by`
   label, and a scope set fixed at `["trips:create", "context:read"]`.
4. A token SHALL be accepted only while `revoked_at IS NULL` **and** `expires_at > NOW()`.
5. THE system SHALL record `last_used_at` on every accepted call and SHALL NOT write the token itself
   to any log, audit row, error message or response body.
6. IF a request presents a token that is unknown, revoked or expired, THEN THE system SHALL answer
   `401` with the standard error envelope and SHALL NOT reveal which of the three applies.
7. THE token SHALL have a default lifetime of **180 days**, renewable only by pairing again (D8).
8. A token SHALL NOT grant any capability outside its scope set — every other `/api/zzp/*` route
   SHALL ignore it (they sit behind `@cognito_required`).

---

## 3. Requirement 2 — Pairing flow (self-pairing on the device)

**User story:** As a ZZP user, I want to keep using trip registration on my phone after I have logged in
there once, without logging in again on the road.

> **Owner decision (2026-12-10):** pairing happens **on the device itself**, from a normal authenticated
> session there. There is **no QR, no code and no second screen** in v1. The token is minted into the
> browser that asked for it, so the secret never crosses a screen — the simplest and the strongest
> variant. Consequence, accepted: a device that has never logged in cannot be paired (a code/QR flow for
> that case is recorded as a future option, §14).

#### Acceptance criteria

1. WHEN the user is authenticated **on that device** and opens the quick-entry page, THE app SHALL offer
   a clearly labelled action "Dit apparaat zonder login gebruiken" for the currently selected vehicle.
2. THE action SHALL require `zzp_crud` + `@tenant_required()` + `@module_required("ZZP")` and SHALL mint
   a fully active device token server-side (no pending state), returning the plaintext **exactly once**
   in that response.
3. THE browser SHALL store the token in `localStorage['myadmin.zzp.deviceToken.v1']` together with its
   `device_token_id`, vehicle label and expiry, and SHALL confirm in-place: device label, vehicle,
   expiry date, and where to revoke it.
4. WHEN a token for this device already exists locally, THE action SHALL **revoke the previous token
   first** and then mint a new one, so a paired browser never leaves an orphan credential behind.
5. THE minting endpoint SHALL be rate-limited per user (default **10 per hour**) and SHALL refuse a
   vehicle that is inactive or not in the caller's tenant.
6. THE device page (`/zzp/device`) SHALL render **without any session** (same pattern as `/apply`,
   `frontend/src/App.tsx:584-615`); WHEN no token is stored locally, it SHALL say plainly that the
   device must be paired from the app **on this device** and SHALL deep-link there — it SHALL NOT offer
   a code input or a QR scanner.
7. Pairing in the browser SHALL make the **installed PWA work too**: same origin, same `localStorage`,
   no separate pairing step for the installed icon.
8. WHEN the authenticated app is refreshed after pairing, THE device list SHALL show the device as
   **active** with its label, vehicle, pairing date and last use.
9. THE action SHALL be **reversible from the same screen**: "koppeling opheffen" revokes the current
   device token and clears the local key (steering `32`: no hidden destructive action).

## 4. Requirement 3 — Public create-trip edge

**User story:** As a ZZP user on the road, I want to save a trip in a few taps without logging in, so
that my tax log is complete at the end of the day.

#### Acceptance criteria

1. THE system SHALL expose `POST /api/public/zzp/trips`, authenticated **only** by the `X-Device-Token`
   header (never a query parameter, never a cookie, never a body field).
2. THE request body SHALL be limited to **8 KiB**, measured *before* JSON parsing; a larger body SHALL
   be rejected with `413` without being parsed.
3. THE server SHALL derive `administration`, `vehicle_id` and `created_by` from the token and SHALL
   ignore those keys if a client sends them (D4).
4. THE edge SHALL refuse the request with `403` when module `ZZP` is not active for the token's tenant,
   mirroring `@module_required("ZZP")` (`backend/src/services/module_registry.py:378-410`).
5. THE edge SHALL validate and write through the **existing** `TripService.create_trip(...)`
   (`backend/src/services/zzp_trip_service.py:84`), so field configuration, category/purpose lists,
   vehicle ownership and `end_odometer > start_odometer` behave exactly as in the app.
6. THE edge SHALL require a `client_uuid` (UUIDv4) and SHALL enforce `UNIQUE(administration,
   client_uuid)`; a replay SHALL return `200` with the existing `trip_id` and `duplicate: true`, while
   a first write returns `201` (D6).
7. THE trip row SHALL be marked `source = 'device'` and the audit row SHALL use action
   `device_create` with `changed_by = 'device:<label>'`.
8. THE response SHALL be `201 {success, data:{trip_id, distance_km}, next_start_km, warnings[]}` — the
   gap warning is informative, never blocking (append-only ledger).
9. IF validation fails, THEN THE system SHALL answer `400` with field-level errors in the standard
   envelope and SHALL NOT create a row or an audit entry.
10. THE edge SHALL NOT expose any read of the ledger beyond Requirement 4.

---

## 5. Requirement 4 — Scoped context endpoint

**User story:** As a ZZP user, I want the phone to pre-fill the van and the kilometre reading, so that
entry stays a few taps.

#### Acceptance criteria

1. THE system SHALL expose `GET /api/public/zzp/trips/context` returning **only**: the token's vehicle
   (`id`, `label`, `plate`, `start_odometer`), the token's `last_end_odometer`, `last_end_address`, the
   tenant display name, and the tenant's configured `trip_categories` / `trip_purposes` lists.
2. THE response SHALL contain no other vehicle, no trip rows, no other addresses, no client/project
   names and no monetary field.
3. THE endpoint SHALL be readable with `context:read` scope only, throttled per token.
4. `last_end_odometer` / `last_end_address` SHALL come from the **one** non-cancelled trip of that
   vehicle with the **highest `end_odometer`** (mirroring the server's own gap rule,
   `zzp_trip_query_service.py:244-271` — `ORDER BY end_odometer DESC LIMIT 1`), so the "From" kilometre
   reading can never move backwards when someone back-dates a trip. WHEN that vehicle has no trips, THE
   endpoint SHALL return the vehicle's `start_odometer` and `null` for the address.
5. The endpoint SHALL be `Cache-Control: no-store` (per-device, changes with every save).

---

## 6. Requirement 5 — Frontend device mode

**User story:** As a ZZP user, I want a small phone page that pairs once and then records trips without
a login screen.

#### Acceptance criteria

1. THE frontend SHALL serve `/zzp/device` **outside** `AuthProvider`, following the `/apply` pattern.
2. WHEN no token is stored, THE page SHALL show a pairing hint: "koppel dit apparaat in myAdmin, op dit
   apparaat" with a deep link to the quick-entry page, and SHALL NOT show a code input or QR scanner
   (R2.6).
3. WHEN a token is stored, THE page SHALL show the quick-entry form with the **same fields and
   validation** as `ZZPTripQuick` (start/end address, category, purpose, odometer, optional notes).
4. THE token SHALL be stored in `localStorage` under `myadmin.zzp.deviceToken.v1`, and the page SHALL
   state plainly that **unpairing happens in myAdmin** (steering `32`: no hidden destructive action).
5. WHEN a save fails because of the network, THE page SHALL keep the entry in a local queue and retry
   with the **same** `client_uuid`; a queued trip SHALL survive a page reload.
6. WHEN the queue is non-empty, THE page SHALL show the count and a manual "send now" action.
7. WHEN the edge answers `401` (revoked/expired), THE page SHALL drop the token, show "this device is
   no longer paired", and offer re-pairing.
8. THE page SHALL meet the existing mobile requirements (44 px targets, single screen, dark-theme
   contrast) and SHALL be translated in **nl + en**.
9. **On open — every time, before the user types anything** — THE page SHALL read the context (R4) and
   prefill the **From** fields: From address = `last_end_address`, From odometer = `last_end_odometer`
   (vehicle `start_odometer` when the vehicle has no trips). The prefill is **re-read on each open**; the
   page SHALL NOT cache a previous vehicle's reading across sessions and SHALL NOT leave the From fields
   empty when the context is available.
10. WHEN a save succeeds, THE page SHALL refresh the context so the **next** entry starts at the new end
    reading, and SHALL clear the form's destination fields for the next trip.
11. THE page SHALL offer a **GPS** button on the **destination (To) field only** — never on From: From
    is "where the last trip ended" (R5.9) and is only ever typed over, exactly like the app
    (`ZZPTripQuick.tsx:396-443`, one button bound to the end address). It SHALL reuse
    `services/geocodingService.ts` (`reverseGeocode`) — no new server endpoint, no camera, no location
    permission request until the button is pressed.
12. Route **presets** are explicitly **out of scope** for the device page in v1: they are tenant ledger
    rows and would need a read grant the device token does not have. The page SHALL NOT show a disabled
    or broken preset control.
13. `frontend/src/pages/ZZPTripQuick.tsx` SHALL NOT be modified by this spec, and a regression test
    SHALL assert that it still renders the GPS button, the previous-end prefill and the preset cards
    (steering `33`: mock the service boundary, no network).

## 7. Requirement 6 — Admin management and auditability

**User story:** As a ZZP user or tenant admin, I want to see and revoke paired devices, so that a lost
phone stops working immediately.

#### Acceptance criteria

1. THE authenticated app SHALL list paired devices per tenant with: label, vehicle, paired date,
   `last_used_at`, state (active / revoked / expired).
2. THE list SHALL offer **Revoke** with a confirmation dialog (steering `32` destructive-action rule).
3. WHEN a device is revoked, THE next call with its token SHALL fail with `401` and the device SHALL
   disappear from the active list.
4. THE revocation SHALL write an audit trail entry (who revoked, when, which device) — revocations are
   part of the tax-evidence story, not just operational hygiene.
5. Device-created trips SHALL be visually distinguishable in `ZZPTrips` (badge "apparaat") and SHALL be
   correctable **only** in the authenticated app.

---

## 8. Requirement 7 — Security controls specific to the Flask edge

**User story:** As the platform owner, I want the public edge to be as narrow as the SAM intake fence,
so that the new door cannot become the way in.

#### Acceptance criteria

1. CORS for `/api/public/zzp/*` SHALL fail closed: no wildcard, no `null` origin, and
   `X-Device-Token` SHALL be added to `allow_headers` for that resource only
   (`backend/src/app.py:344-356`).
2. Throttling SHALL be implemented and **documented as per-process**: `shared_limiter` uses
   `memory://` (`backend/src/shared_limiter.py:24-26`) and production is a single waitress process, so
   the docs SHALL NOT claim a global rate limit; a shared store (Redis) or an edge proxy rule is the
   follow-up if replicas appear.
3. THE device path SHALL use a **least-privilege MySQL user** (`INSERT` on `zzp_trips` +
   `zzp_trip_audit`, `SELECT` on the vehicle/last-trip/parameter tables it needs) — not the app's full
   grant.
4. THE token SHALL never appear in: URL, logs, error envelopes, audit rows, support output or crash
   reports; access logging SHALL record `token_prefix` only.
5. THE edge SHALL reject: a body without `client_uuid`, unknown `trip_category`/`trip_purpose` values,
   a `vehicle_id` that is not the token's vehicle, and any attempt to set `administration`,
   `created_by`, `source` or `is_gap_fill` from the body.
6. THE response SHALL include `Cache-Control: no-store` in addition to the app-wide security headers.

---

## 9. Requirement 8 — Data model and migration

**User story:** As the maintainer, I want the schema change to be additive, reversible and recorded, so
that production can be migrated without a freeze.

#### Acceptance criteria

1. A new table `zzp_device_tokens` SHALL exist with: `id`, `administration`, `vehicle_id`,
   `created_by`, `label`, `token_hash` (UNIQUE, NOT NULL), `token_prefix`, `scopes`,
   `last_used_at`, `revoked_at`, `revoked_by`, `expires_at`, `created_at`. Rows are created **active**
   (self-pairing, R2) — there is no pending/pairing-code state.
2. `zzp_trips` SHALL gain `client_uuid CHAR(36) NULL` with `UNIQUE(administration, client_uuid)`, and
   `source ENUM('app','device') NOT NULL DEFAULT 'app'`.
3. Both changes SHALL be **additive** (no existing column altered, no data rewritten) and SHALL ship
   with a migration script in `backend/scripts/database/` plus a `SCHEMA_CHANGES.md` entry.
4. THE migration SHALL be idempotent (`IF NOT EXISTS`) and SHALL have a documented rollback.
5. Existing rows SHALL behave as `source='app'` / `client_uuid=NULL` with no read-path change.

## 10. Requirement 9 — Governance

1. `ZZP/rittenregistratie` R11 AC 7 (PWA) and AC 9 ("persistent Cognito session on mobile") SHALL be
   amended: the mobile entry point is the **device page**, and the authenticated app keeps the idle
   policy.
2. A new ADR `docs/decisions/0011-device-credential-flask-public-edge.md` SHALL record: the second
   exception to ADR 0004's verified-only rule, why the fence is reused but anonymity is not, and the
   create-only scope (steering `44` covers the SAM edge only).
3. Steering `22-authentication.md` SHALL gain the device-credential surface; steering `30` / `31` SHALL
   reference the new route family.
4. End-user documentation (nl + en) SHALL explain pairing, what the phone can and cannot do, how to
   revoke, and what to do when the phone is lost
   (`.kiro/specs/Common/end-user-documentation/`).

---

## 11. Requirement 10 — Operations

1. THE edge SHALL log one structured line per accepted create: `device_token_id`, `token_prefix`,
   `administration`, `trip_id`, `duplicate`, `duration_ms` — never the token.
2. `/api/health` SHALL NOT change shape; device-path counters SHALL be exposed only if a cheap
   aggregate already exists (no new per-request DB read).
3. A runbook section SHALL describe: how to revoke a device, how to find trips from a device, and what
   to do when a device token leaks.

---

## 12. Requirement 11 — Testing

1. Unit tests SHALL cover: token generation/hashing, scope enforcement, code expiry/single-use,
   revocation, idempotency replay, body-cap rejection, tenant isolation.
2. API tests SHALL cover every acceptance criterion of R2–R4 with a mocked DB, including the `401`
   indistinguishability rule.
3. Integration tests SHALL cover a full pairing → create → context → revoke cycle against MySQL (they
   self-skip without a DB, like the existing `tests/api` suite).
4. Property tests SHALL cover: (a) a create is never attributed to another administration,
   (b) replaying any accepted payload never creates a second row.
5. Frontend tests SHALL cover: pairing states, queue-and-retry with a stable `client_uuid`, `401`
   recovery, the revoke flow, the previous-end prefill (including the no-trips fallback) and the GPS
   button.
6. A regression test SHALL pin the authenticated quick entry: `ZZPTripQuick` still renders the GPS
   button, the previous-end prefill and the preset cards (R5.12) — this spec must not change that page.

---

## 13. Requirement 12 — CI/CD (steering `43`)

1. No new workflow: the backend route enters `pr-gate.yml` (Backend Gate) and the nightly/dispatched
   Full Test Suite; the frontend page enters the FTS frontend job.
2. The deploy path is the existing branch→env one: `test` → Railway TEST backend + Pages preview;
   `main` → production. No hand-typed deploy, no new secrets (the edge needs none).
3. THE spec SHALL name the `test → main` promote as the production gate, and SHALL require a Full Test
   Suite run on `test` before it.

---

## 14. Out of scope

- Updating, cancelling, gap-filling, importing, committing or exporting from a device (D5).
- Billing/invoicing from the device path (that model was removed in the tax-log redesign, `fc31b179f`).
- Any SAM/DynamoDB intake or sync (rejected, session-hardening §C.4.6).
- MFA, passkeys, or shorter Cognito refresh lifetimes — that is `Common/cognito-token-hardening`.
- A native app, push notifications, GPS/automatic trip detection.
- Multi-user device sharing (one device token = one vehicle + one label).
- **QR / pairing-code flow** for a device that has never logged in. Deferred on purpose (owner,
  2026-12-10): it needs a pending state, a short-lived code and a second screen; the self-pairing flow
  (R2) covers the real case. If it comes back, it is an additive endpoint plus a `pending` state.

## 15. Success metrics

- A driver records a trip end-to-end **without a login** after one pairing, in ≤ 20 s.
- Zero device-created trips attributed to a wrong administration (property test + production review).
- A revoked device fails the very next call (`401`) with no cached-success path.
- Device-created trips are visible in `ZZPTrips`, badged, and correctable in the app.
- No new secrets, no new workflow, no new plane; the SAM decision stands untouched.

## 16. Open decisions needing owner sign-off (session-hardening §C.6 items 6–8, 10)

| # | Question | Recommendation |
| --- | --- | --- |
| **O1** | Create-only, or a minimal read too? | **Create + context only** (D1/R4) — no ledger reads |
| **O2** | Free-text `route_description` / `notes` from the device? | Yes, but `client_name` / `project_name` **app-only** (they touch invoicing/dossiers) |
| **O3** | Corrections and provenance | Device trips correctable only in the app; `source='device'` badge in the UI |
| **O4** | Does the Belastingdienst export need a visible "device" marker? | Defer to the export spec; the `source` column is ready either way |
| **O5** | Token lifetime | **180 days** with re-pairing; revoke is the real control |
| **O6** | Who signs the ADR (R9.2)? | Owner, in the same session as the Phase 0 sign-off |
| **O7** | Pairing model | **Decided 2026-12-10: self-pairing on the device** (R2) — no QR/code in v1 |