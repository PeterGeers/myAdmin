# B4b — Paired-device trip edge (public Flask route) — Requirements

**Status:** Draft · owner scope: **B4b only** (session-hardening §B.2, option B4b)
**Trigger:** `.kiro/specs/myBacklog/session-hardening.md` **§B.2** — issue **A3** (road capture is
login-bound; a 60-minute idle logout logs a driver out mid-shift)
**Depends on:** `ZZP/rittenregistratie-device-intake` (**B2**, merged to `test`): the credential this edge
consumes
**Delivers:** a paired phone can **write a trip without logging in**, through a narrow, token-authenticated
public edge that uses the existing trip validation. Nothing in the app's trip logic changes.

## 0. What this is, and what it is not

B2 minted a per-vehicle credential (`zzpd_v1_…`, hashed at rest, one ACTIVE per vehicle). **B4b is the door
that credential opens** — until this ships, a paired phone holds a key nothing accepts.

| Is | Is not |
| --- | --- |
| A **new** `/api/public/zzp/*` route family on the Flask plane, authenticated by `X-Device-Token` | Not a session: no roles, no app access, no refresh |
| Create-only, idempotent, scoped to the token's tenant + vehicle | Not a ledger read: no listing, no export, no edits |
| A consumer of `TripService.create_trip` — same validation, same audit trail | Not a second write path with its own rules |
| A phone page (`/zzp/device`) that pairs, prefills and queues offline entries | Not a PWA rewrite; not the authenticated quick entry |

**Explicitly unchanged:** `ZZPTripQuick.tsx` (GPS on To only, From prefill, presets, draft), every
`/api/zzp/*` route and decorator, `TripService`/`TripCrudService` validation, the gap rule, the audit
actions used by the app, and the idle-session policy.

## 1. Locked decisions (from the B2 spec and the backlog)

| # | Decision | Why |
| --- | --- | --- |
| **D1** | Token resolves **tenant + vehicle + label**; the body never carries a tenant | SEC-3: identity from the credential, never the payload |
| **D2** | **Create-only** (`trips:create`) plus a **scoped context read** | blast radius = "extra rows, reviewable", never silent edits to tax evidence |
| **D3** | Idempotent by `client_uuid` (unique per administration) | a phone in a tunnel retries; kilometres must not double-book |
| **D4** | Throttling is **per process** and documented as such | `shared_limiter` is `memory://`, production is one waitress process — never claim a global limit |
| **D5** | The edge writes through `TripService`, never raw SQL | no drift between device and app validation |
| **D6** | `source='device'` on the trip row, audit action `device_create` | Belastingdienst review + corrections stay distinguishable |

## 2. R1 — Device authentication

1. THE public routes SHALL authenticate **only** by the `X-Device-Token` header — never a query
   parameter, cookie or body field.
2. THE verifier SHALL hash the presented token and accept it only while `revoked_at IS NULL` and
   `expires_at > UTC_TIMESTAMP()`, using the B2 service (`DeviceTokenService.verify`).
3. IF the token is missing, malformed, unknown, revoked or expired, THEN THE answer SHALL be `401` with
   one identical body (`DEVICE_TOKEN_INVALID`) — no oracle.
4. THE required scope SHALL be enforced per route (`trips:create`, `context:read`) and a missing scope
   SHALL answer `403 DEVICE_SCOPE_DENIED`.
5. THE token SHALL never appear in a URL, a log line, an error envelope or an audit row; only
   `token_prefix` may be logged.
6. ON a successful create, THE system SHALL update `last_used_at` (best effort).

## 3. R2 — Create a trip

1. `POST /api/public/zzp/trips` SHALL reject a body larger than **8 KiB**, measured **before** JSON
   parsing (`413 PAYLOAD_TOO_LARGE`).
2. THE server SHALL derive `administration`, `vehicle_id` and `created_by` (`device:<label>`) from the
   token and SHALL ignore or refuse those keys in the body.
3. THE edge SHALL answer `403 MODULE_INACTIVE` when module `ZZP` is not active for the token's tenant
   (mirroring `@module_required("ZZP")`).
4. THE body SHALL be whitelisted: `client_uuid`, `trip_date`, `start_time`, `end_time`, `start_address`,
   `end_address`, `start_odometer`, `end_odometer`, `trip_category`, `trip_purpose`,
   `route_description`, `notes`. `client_name` / `project_name` SHALL be **app-only**.
5. `client_uuid` SHALL be a valid UUIDv4 (`400 CLIENT_UUID_INVALID` otherwise).
6. THE write SHALL go through `TripService.create_trip(...)`, so field configuration, category/purpose
   lists, vehicle ownership and `end_odometer > start_odometer` behave exactly as in the app.
7. THE system SHALL enforce `UNIQUE(administration, client_uuid)`; a replay SHALL answer `200` with the
   existing `trip_id` and `duplicate: true`, a first write `201`.
8. THE trip row SHALL carry `source = 'device'` and the audit row action `device_create` with
   `changed_by = 'device:<label>'`.
9. THE response SHALL be `201 {success, data:{trip_id, distance_km}, next_start_km, warnings[]}`; an
   odometer gap is reported as a warning, never blocking.
10. IF validation fails, THEN NO trip row and NO audit row SHALL be created (`400 VALIDATION_FAILED` with
    `errors[]`).

## 4. R3 — Scoped context (prefill without a ledger read)

1. `GET /api/public/zzp/trips/context` SHALL return **only**: the token's vehicle (`id`, `license_plate`,
   `start_odometer`), `last_end_odometer`, `last_end_address`, the tenant display name, and the tenant's
   `trip_categories` / `trip_purposes` lists.
2. `last_end_odometer` / `last_end_address` SHALL come from that vehicle's **most recent trip by date**
   (`trip_date DESC, id DESC LIMIT 1`) — the **same** rule the app uses through
   `getTrips({vehicle_id, limit:1})`; if the vehicle has no trips, the vehicle's `start_odometer` and
   `null`.
3. THE response SHALL contain no other vehicle, no trip rows, no other addresses and no monetary field.
4. THE endpoint SHALL require `context:read` and SHALL be `Cache-Control: no-store`.

## 5. R4 — Data model (additive only)

1. `zzp_trips` SHALL gain `client_uuid CHAR(36) NULL` and `source ENUM('app','device') NOT NULL DEFAULT
   'app'`, plus `UNIQUE(administration, client_uuid)`.
2. THE change SHALL be additive and idempotent, with a documented rollback and a `SCHEMA_CHANGES.md`
   entry; existing rows read as `source='app'`, `client_uuid=NULL`.
3. `TripCrudService.create_trip` SHALL accept the two optional values; the authenticated route SHALL keep
   passing `NULL`/`'app'`, so the app's behaviour is byte-identical.

## 6. R5 — Frontend device page

1. THE frontend SHALL serve `/zzp/device` **outside** `AuthProvider` (the `/apply` pattern).
2. WHEN no token is stored, THE page SHALL point the user at pairing **on that device** in the app; it
   SHALL NOT offer a code input or QR scanner.
3. WITH a token, THE page SHALL show its own small trip form (start/end address, category, purpose,
   odometer, optional notes) — **not** an extracted `ZZPTripQuick` component.
4. **On open, every time**, THE page SHALL read the context and prefill the **From** fields (From address =
   `last_end_address`, From odometer = `last_end_odometer`); after a successful save it SHALL refresh the
   context so the next entry starts at the new reading.
5. THE GPS button SHALL fill the **To** field only, reusing `services/geocodingService.ts`; the From field
   is never filled from GPS.
6. WHEN a save fails for network reasons, THE page SHALL queue the entry with the **same** `client_uuid`
   and retry; the queue SHALL survive a reload and show its count plus a manual "send now".
7. WHEN the edge answers `401`, THE page SHALL drop the token and tell the user the device is no longer
   paired (re-pair in the app).
8. THE page SHALL meet the mobile rules (44 px targets, single screen, dark-theme contrast) and SHALL be
   translated in **nl + en**.
9. Route **presets**, corrections and import/export are **out of scope** for the device page; it SHALL NOT
   render dead controls for them.

## 7. R6 — Edge security fence

1. CORS for `/api/public/zzp/*` SHALL fail closed (no wildcard, no `null` origin) and SHALL allow the
   `X-Device-Token` header for that resource only.
2. Throttling SHALL be implemented per token and per IP and SHALL be **documented as per process**;
   a shared store (Redis) or an edge rule is the follow-up if replicas appear.
3. THE body cap SHALL be enforced before parsing; the edge SHALL reject protected keys and unknown
   categories/purposes.
4. THE device path MAY use a least-privilege MySQL user (INSERT on `zzp_trips`/`zzp_trip_audit`, minimal
   SELECT) — if not adopted in v1, the spec SHALL state that and why.

## 8. R7 — Governance

1. A new ADR `docs/decisions/0011-device-credential-flask-public-edge.md` SHALL record the second
   exception to ADR 0004's verified-JWT-only rule and the create-only scope.
2. `ZZP/rittenregistratie` R11 AC 7 / AC 9 SHALL be amended: the mobile entry point is the **device page**,
   and the authenticated app keeps the idle policy.
3. Steering `22` SHALL gain the device-credential surface; steering `30`/`31` SHALL reference the public
   route family and its per-process throttle.

## 9. R8 — Operations

1. THE edge SHALL log one structured line per accepted create (`device_token_id`, `token_prefix`,
   `administration`, `trip_id`, `duplicate`, `duration_ms`).
2. THE runbook SHALL explain: how a device trip is identified (`source='device'`), how to revoke the
   credential mid-shift, and what happens to a queued offline entry when the device is revoked.
3. `/api/health` SHALL NOT change shape for this feature.

## 10. R9 — Testing

1. Unit: token verification/scope/expiry, body whitelist, UUID validation, idempotency replay logic.
2. API: every status in the error matrix, including the indistinguishable `401`s and the `413` before
   parsing.
3. Integration: pair (B2) → context → create → replay → revoke, against MySQL (self-skips without a DB).
4. Property: a create is never attributed to another administration; replaying an accepted payload never
   creates a second row.
5. Frontend: prefill on open, GPS on To only, queue/retry with a stable `client_uuid`, `401` recovery, and
   the `ZZPTripQuick` regression (unchanged GPS/prefill/presets).

## 11. R10 — CI/CD (steering `43`)

1. No new workflow and no new secret: the routes ride the PR gate and the Full Test Suite.
2. **Release:** this is part of the **session-hardening programme**, so it ships in the **single combined
   `test → main`** with A1/A2-client and B2 — not on its own.
3. B2's pairing button becomes meaningful on the same day, because both land together.

## 12. Open decision — the delivery shape of the paired-phone entry (owner, pending)

The owner asked, fairly: *"why specify an app that already works?"* Nothing that works is being
re-specified — `/zzp/ritten/quick` is untouched — but the entry point for a phone **without a session** is a
real choice, not a given. Three options, none chosen yet:

| # | Shape | Cost | Risk |
| --- | --- | --- | --- |
| **a** | A separate small page `/zzp/device` (what §6 specifies) | one page + its own form (~1 day) | the working app is untouched |
| **b** | Make `/zzp/ritten/quick` session-optional (device token accepted there) | no new page | requires editing `ZZPTripQuick`, `tripService` and the auth layer — the `ZZP/rittenregistratie-device-intake` guarantee ("that page is not modified") would have to be lifted, and the daily screen comes under regression risk |
| **c** | Drop B4b: drivers log in only | cheapest | the 60-minute idle logout keeps kicking drivers out mid-shift (issue A3), and B2's credential has no consumer — it should then not be promoted |

**Why a page is needed at all:** `ZZPTripQuick` reads and writes through `tripService` / `vehicleService`,
which send a Cognito `Authorization` + `X-Tenant`; without a session it cannot list the van, read the last
odometer or POST a trip. Recommendation: **a**. Nothing below is implemented until this is decided.

## 13. Out of scope

- Updating, cancelling, gap-fill, import, commit, export from a device (create-only).
- Billing/invoicing from the device path (that model was removed in `fa5bf1e9`/tax-log redesign).
- Any SAM/DynamoDB intake or sync (rejected, session-hardening §C.4.6).
- MFA/passkeys and shorter Cognito refresh lifetimes — `Common/cognito-token-hardening`.
- Native app, push notifications, automatic GPS trip detection.
- Route presets on the device page.
