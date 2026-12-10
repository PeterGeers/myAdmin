# Paired-Device Trip Intake — Design

**Status:** Draft · pairs with `requirements.md` (this spec) · **Flask plane + MySQL + frontend**
**Reads with:** steering `30` (routes/services), `31` (backend DB), `32` (frontend), `35` rule 5a,
`40` (all-planes delivery), `43` (CI/CD), `44` (public-edge fence), ADR `0004` / `0008` / `0010`.

---

## 1. Architecture

```
  Phone browser (/zzp/device, NO session)          Same phone, once: the app (authenticated)
            │                                             │
            │ (the token below was minted HERE,          │ 1. POST /api/zzp/device-tokens  (once)
            │  on this device, while logged in)          │    {label, vehicle_id}  (+JWT, X-Tenant)
            │                                             │    → {token}  (returned ONCE)
            │                                             │    → localStorage: myadmin.zzp.deviceToken.v1
            │                                             │
            │ 2. GET  /api/public/zzp/trips/context       │
            │    X-Device-Token → van, last end km+addr   │
            │                                             │
            │ 3. POST /api/public/zzp/trips               │
            │    X-Device-Token → TripService.create_trip │
            ▼                                             ▼
   ┌──────────────────────────────────────────────────────────────────┐
   │ Flask (single waitress process)                                  │
   │  routes/zzp_device_public_routes.py  ← token decorator           │
   │  services/zzp_device_token_service.py ← mint/hash/verify/revoke  │
   │  services/zzp_trip_service.py (UNCHANGED) ← validation + write   │
   └──────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼
                       MySQL: zzp_device_tokens, zzp_trips(+client_uuid,+source),
                              zzp_trip_audit(action='device_create')
```

**Nothing on the authenticated path changes.** The app keeps `@cognito_required` + `@tenant_required()`
+ `@module_required("ZZP")`; the device edge is a *sibling* route family under `/api/public/zzp/*`,
which already exists as a CORS resource (`backend/src/app.py:344-356`).

### 1.1 Sequence — self-pairing (owner decision 2026-12-10)

| Step | Actor | Call | Result |
| --- | --- | --- | --- |
| 1 | Phone browser, **logged in** | `/zzp/ritten/quick` → selects the van → presses **"Dit apparaat zonder login gebruiken"** | — |
| 2 | Phone browser | `POST /api/zzp/device-tokens {label, vehicle_id}` (JWT + `X-Tenant`) | row created **active**: `token_hash`, `token_prefix`, `expires_at = now+180d`; plaintext token returned **once** |
| 3 | Phone browser | stores `localStorage['myadmin.zzp.deviceToken.v1'] = {token, id, vehicle, expiresAt}` | paired |
| 4 | Phone browser | `/zzp/device` reads the key, no session needed | the form, prefilled |
| 5 | Phone, installed PWA | same origin → same `localStorage` | works with no extra step |
| 6 | Any device, logged in | `/zzp/ritten/quick` → device list | shows label, vehicle, pairing date, last use, **Revoke** |

No QR, no code, no pending state: the secret is minted into the browser that will use it, so it never
crosses a screen. Re-pairing revokes the previous token first (R2.4), so a browser never leaves an
orphan row behind.

## 2. Data model

### 2.1 New table `zzp_device_tokens`

```sql
CREATE TABLE IF NOT EXISTS zzp_device_tokens (
  id                      INT AUTO_INCREMENT PRIMARY KEY,
  administration          VARCHAR(100) NOT NULL,
  vehicle_id              INT          NOT NULL,
  created_by              VARCHAR(255) NOT NULL,            -- user email that started pairing
  label                   VARCHAR(100) NOT NULL,            -- "Peter – bus"
  token_hash              CHAR(64)     NOT NULL,            -- sha256 hex, set at mint
  token_prefix            VARCHAR(16)  NOT NULL,            -- 'zzpd_v1_ab12cd34' for support/UI
  scopes                  JSON         NOT NULL,            -- ["trips:create","context:read"]
  last_used_at            DATETIME     NULL,
  revoked_at              DATETIME     NULL,
  revoked_by              VARCHAR(255) NULL,
  expires_at              DATETIME     NOT NULL,            -- now + 180 days, set on redeem
  created_at              TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_device_token_hash (token_hash),
  KEY idx_device_admin (administration, revoked_at),
  CONSTRAINT fk_device_vehicle FOREIGN KEY (vehicle_id) REFERENCES zzp_vehicles(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

Notes:
- A row exists only in the **active** state: it is created by the mint call itself (self-pairing), so
  there is no pending/pairing-code lifecycle to clean up.
- `token_prefix` is the **only** token-derived value that may be logged or displayed.
- No slow-KDF work factor is needed: 256 bits of CSPRNG entropy makes a fast hash sufficient, and it
  keeps verification a single indexed lookup on the hot path.

### 2.2 Changes to existing tables (additive only)

```sql
ALTER TABLE zzp_trips
  ADD COLUMN client_uuid CHAR(36) NULL AFTER created_by,
  ADD COLUMN source ENUM('app','device') NOT NULL DEFAULT 'app' AFTER client_uuid,
  ADD UNIQUE KEY uq_trip_client_uuid (administration, client_uuid);
```

- Existing rows: `client_uuid = NULL`, `source = 'app'` — no read path changes, `get_trip` untouched.
- `INSERT` in `TripCrudService.create_trip` gains two optional values; the authenticated route keeps
  passing `NULL` / `'app'`, so the app path keeps its current behaviour exactly.
- `ADD COLUMN IF NOT EXISTS` is not portable across every MySQL 8/9 build, so the migration script
  probes `information_schema.COLUMNS` first (pattern copied from `backend/scripts/database/apply_*.py`).

### 2.3 Audit for device writes and revocations

- Trip create: `zzp_trip_audit(action='device_create', changed_by='device:<label>', version=1)`.
  `changed_fields` carries `{"source":"device","client_uuid":"…"}` so provenance is queryable.
- Revocation has no trip to attach to, so it is recorded **twice**: `revoked_at`/`revoked_by` on the row
  (operational truth) and a structured log line (audit trail). A dedicated `zzp_device_token_audit`
  table is deliberately **not** introduced in v1 — a second append-only table for one action is
  overkill; the row is never deleted, only revoked.

---

## 3. API contracts

All device routes live in `backend/src/routes/zzp_device_public_routes.py` (blueprint
`zzp_device_public_bp`), registered in `app.py` beside the other blueprints. Error envelope = the
existing `{"success": false, "error": "…", "code": "…"}` shape from `legacy_handle_route_errors`.

### 3.1 `POST /api/zzp/device-tokens` (authenticated — mints, self-pairing)

```
Headers: Authorization: Bearer <idToken>, X-Tenant: <administration>
Body:    {"label": "iPhone Peter", "vehicle_id": 3}
201      {"success": true,
          "data": {"device_token_id": 12, "token": "zzpd_v1_…", "label": "iPhone Peter",
                   "vehicle_id": 3, "expires_at": "2027-06-08T…",
                   "revoke_hint": "zzp-ritten → Gekoppelde apparaten"}}
```
- Decorators: `@cognito_required(["zzp_crud"])` + `@tenant_required()` + `@module_required("ZZP")`.
- Mints an **active** row immediately; the plaintext token appears in **this response only** and is never
  readable again (only `token_prefix` is).
- Rejects an inactive vehicle, an empty/over-long label, and more than `zzp_ritten.max_devices`
  (default 5) active devices per tenant.
- Rate-limited per user (`DEVICE_MINT_RATE_LIMIT`, default `10 per hour`).
- The client stores `{token, device_token_id, vehicle, expires_at}` under
  `localStorage['myadmin.zzp.deviceToken.v1']`; re-pairing calls `DELETE` for the stored id first (R2.4).
- **No public pairing endpoint exists** in v1: there is no code to redeem and nothing unauthenticated
  ever receives a token.

### 3.2 `GET /api/public/zzp/trips/context` (device token)

```
Headers: X-Device-Token: zzpd_v1_…
200 {"success": true,
     "data": {"vehicle": {"id": 3, "label": "Bus", "plate": "1-ABC-23", "start_odometer": 128000},
              "last_end_odometer": 128450, "last_end_address": "Hoofdstraat 1, Utrecht",
              "tenant_name": "…",
              "trip_categories": ["Zakelijk","Privé","Woon-werk"],
              "trip_purposes": ["Klantbezoek","Vergadering","Materiaal ophalen","Overig"]}}
```
Reads: the token's vehicle row; the vehicle's trip with the highest `end_odometer`
(`ORDER BY end_odometer DESC LIMIT 1`, the same rule as `detect_gap`,
`zzp_trip_query_service.py:244-271`) to supply **both** the end odometer and its end address — so the From
fields can never move backwards after a back-dated entry; the tenant display name and the `zzp_ritten.*`
parameter lists. Four bounded, indexed queries; no ledger scan, no second vehicle, `Cache-Control: no-store`.

### 3.3 `POST /api/public/zzp/trips` (device token)

```
Headers: X-Device-Token: zzpd_v1_…     Content-Type: application/json
Body (≤ 8 KiB): {"client_uuid": "…uuid4…", "trip_date": "2026-12-10",
                 "start_time": "08:15", "end_time": "09:02",
                 "start_address": "…", "end_address": "…",
                 "start_odometer": 128450, "end_odometer": 128487,
                 "trip_category": "Zakelijk", "trip_purpose": "Klantbezoek",
                 "route_description": null, "notes": null}
201 {"success": true, "data": {"trip_id": 4711, "distance_km": 37}, "next_start_km": 128487,
     "warnings": [{"type":"odometer_gap", …}]}
200 (replay) {"success": true, "duplicate": true, "data": {"trip_id": 4711, "distance_km": 37}}
```

Server-side steps, in order (each one gets a test):
1. `X-Device-Token` present and shape-valid (`zzpd_v1_` + 43 url-safe chars) → else `401`.
2. hash → row lookup → active (`revoked_at IS NULL`, `expires_at > now`) → else `401`.
3. scope `trips:create` present → else `403`.
4. body size ≤ 8 KiB **before** `request.get_json()` → else `413`.
5. `has_module(db, administration, 'ZZP')` → else `403` (mirrors `@module_required("ZZP")`).
6. body whitelist: unknown keys ignored; protected keys (`administration`, `created_by`, `source`,
   `is_gap_fill`) refused; `vehicle_id` in the body must match the token.
7. `client_uuid` a valid UUIDv4 → else `400`.
8. replay probe `SELECT id FROM zzp_trips WHERE administration=%s AND client_uuid=%s` → `200`.
9. `TripService.create_trip(administration, data, created_by=f"device:{label}")` → `201`.
10. `UPDATE zzp_device_tokens SET last_used_at = NOW()` (best effort, after a successful write).
11. one structured log line.

### 3.4 Device management (authenticated)

```
GET    /api/zzp/device-tokens           → list (label, vehicle, paired_at, last_used_at, state)
DELETE /api/zzp/device-tokens/<id>      → 200 {success, data:{id, revoked_at, revoked_by}}
```
- Both `@cognito_required(["zzp_crud"])` + `@tenant_required()` + `@module_required("ZZP")`.
- `DELETE` is a soft revoke (`revoked_at`, `revoked_by`), idempotent (revoking twice = `200`).
- The list never returns `token_hash` or a full token — `token_prefix` at most.

---

## 4. Frontend design

### 4.1 Route placement

`/zzp/device` must render **without** `AuthProvider`, exactly like `/apply`
(`frontend/src/App.tsx:584-615`). `resolveInitialPage` / the page-type union in
`frontend/src/appPages.tsx` gains `'zzp-device'`; `App.tsx` gains an early branch **before** the auth
gate, so an unpaired phone never sees a login form it cannot use.

### 4.2 Components

| File | Responsibility |
| --- | --- |
| `frontend/src/pages/ZZPDeviceTrips.tsx` | pairing state machine + the trip form (mobile-first) |
| `frontend/src/services/deviceTripService.ts` | `pairWithCode`, `getDeviceContext`, `createDeviceTrip`, token storage, queue |
| `frontend/src/hooks/useDeviceTripQueue.ts` | localStorage queue, retry, stable `client_uuid` |
| `frontend/src/pages/ZZPSettings.tsx` *(existing settings surface)* | "Gekoppelde apparaten" list + revoke |
| `frontend/src/components/DeviceLinkCard.tsx` | authenticated side: label + vehicle → mint → store + confirm (and "koppeling opheffen") |

State machine (unpaired → paired → revoked):

```
emitpair ▶ minting ──ok──▶ ready ◀──retry── queue
            │ error           │ 401
            ▼                 ▼
        error(retry)      unpaired (token dropped, "koppel opnieuw in myAdmin")
```

**`ZZPTripQuick` is not touched.** An earlier draft proposed extracting its form into a shared
`TripQuickForm`; that is dropped deliberately — the device page writes its own smaller form. The app's
GPS button, "start with previous end" prefill (address **and** odometer, with the vehicle
`start_odometer` fallback and the "Vorige: … km (…)" hint), preset cards and draft restore stay exactly
as they are, and a regression test pins them (R5.12). What the device page shares with the app:

| Shared | How |
| --- | --- |
| Types | `frontend/src/types/zzpTrips.ts` (import only) |
| GPS reverse geocoding | `services/geocodingService.ts` via the **To field only** (From is the previous trip's end, typed over manually) — the same helper `ZZPTripQuick.tsx:396-443` uses, no new endpoint |
| Previous-end prefill | the same rule, fed by `last_end_address` / `last_end_odometer` / `vehicle.start_odometer` from R4 |
| Validation rules | enforced **server-side** by `TripService.create_trip`; the page surfaces the 400 `errors[]` |

Deliberately absent on the device page (and the page must not render dead controls for them): route
presets (tenant ledger read), correction/import/export, client/project name, draft restore (the offline
queue replaces it).

- Pairing from the device: a single confirm dialog that names the device label and the van, then stores
  the token and shows where to revoke it. **No QR generator, no camera permission, no code entry.**
- Contrast: the dark theme has no `initialColorMode`, so `variant="ghost"/"outline"` buttons get
  `color: gray.800` and vanish — use `sx={{ color: … }}` (steering `32` standing trap).

---

## 5. Security analysis

### 5.1 What the fence inherits from the SAM intake (ADR 0008 / 0010, steering `44`)

| Control | SAM application form | This Flask edge |
| --- | --- | --- |
| Payload cap before parse | API Gateway + handler check | route-level cap (8 KiB) before JSON parse |
| Fail-closed CORS | per-tenant embed origins | `/api/public/zzp/*` resource, allowlist only |
| Throttle | stage throttle + usage plan (global) | `shared_limiter` — **per process**, documented as such |
| Least privilege | per-function IAM role | **new**: single-purpose MySQL user |
| Non-probeable errors | 404 for unknown slugs | identical 401/400 bodies; no oracle |
| No session | no `Authorization` at all | token, not a session; no cookies, no roles |

### 5.2 Threat table

| Threat | Control | Residual |
| --- | --- | --- |
| Lost/stolen phone | hashed token, admin revoke, `last_used_at`, 180-day expiry | until revoked the phone can add trips (never read or edit) |
| Cross-tenant write | administration from the token, never the body; one tenant per token | none by construction (property P1) |
| Minting on a shared browser | the action lives on the authenticated quick-entry page, is labelled with the device, is rate-limited and is always revocable; the confirm step names the device + vehicle | someone at an unlocked, logged-in machine can pair that browser — visible in the device list, one Revoke away |
| Token leak via URL/log/referrer | header only; `token_prefix` logged; `Cache-Control: no-store` | a debug proxy that logs headers would leak it — never enable header logging |
| Replay / double entry | `client_uuid` + unique index; replay returns the same `trip_id` | none |
| Ledger pollution | create-only, no delete/edit scope, `source='device'` for review | extra rows are possible — accepted blast radius |
| Impersonation in the audit trail | `changed_by` server-stamped as `device:<label>` | label is user-chosen but bound to the tenant |
| Privilege creep into the app | separate route family; `@cognito_required` routes ignore the header | review needed whenever a new `/api/public/zzp/*` route appears |
| Leaked device token | revoke (immediate), 180-day expiry, `last_used_at` to spot surprise use | until revoked the holder can add trips for that one vehicle |

### 5.3 What this design does **not** claim

- The device page is not a boundary for the phone's own storage: like any `localStorage` token it can be
  copied off an unlocked/rooted device. Revocation, not storage, is the control.
- The throttle is **per process**. Production is one waitress process today; if that becomes two, the
  effective limit doubles. Documented, not hidden.
- The device token is **not** a session: no roles, no app access, no self-refresh.

---

## 6. Error handling

| Situation | Status | Body `code` |
| --- | --- | --- |
| Missing/malformed header | 401 | `DEVICE_TOKEN_INVALID` |
| Unknown / revoked / expired | 401 | `DEVICE_TOKEN_INVALID` (identical) |
| Scope missing | 403 | `DEVICE_SCOPE_DENIED` |
| Module ZZP inactive | 403 | `MODULE_INACTIVE` |
| Body too large | 413 | `PAYLOAD_TOO_LARGE` |
| Missing/invalid `client_uuid` | 400 | `CLIENT_UUID_INVALID` |
| Field validation failure | 400 | `VALIDATION_FAILED` + `errors[]` |
| Duplicate replay | 200 | — (`duplicate: true`) |
| Rate limited | 429 | `RATE_LIMITED` + `Retry-After` |
| Unexpected exception | 500 | `INTERNAL_ERROR` (no stack, no token, no SQL) |

Fail-closed: if the token lookup itself raises, the answer is `401`, never "proceed".

---

## 7. Correctness properties (property-based, `hypothesis`)

| # | Property | How |
| --- | --- | --- |
| **P1** | For any accepted create, the stored `administration` equals the token's | generate tokens across tenants + bodies carrying a foreign `administration` |
| **P2** | Replaying an accepted payload N times yields exactly one row, same `trip_id` | N ∈ 2..5 with one `client_uuid` |
| **P3** | A revoked or expired token never writes | revoked/expired rows, assert no row appears |
| **P4** | A pending (unpaired) row never authenticates | mint pending rows, assert 401 |
| **P5** | A body over the cap never reaches the JSON parser | oversize bodies + parser spy |
| **P6** | A minted token is bound to the vehicle and tenant of the minting call, and its plaintext is never stored server-side | mint with random (vehicle, tenant) pairs; assert the stored row + that only a hash exists |

---

## 8. Testing strategy

| Layer | Location | Focus |
| --- | --- | --- |
| Unit — token service | `backend/tests/unit/test_zzp_device_token_service.py` | mint/hash/verify/revoke, scopes, expiry, failure counter |
| Unit — crud delta | `backend/tests/unit/test_zzp_trip_crud_operations.py` (extend) | `client_uuid`/`source` written, replay probe, `device_create` audit |
| API — public | `backend/tests/api/test_zzp_device_public_routes.py` | every status in §6, body cap, protected keys, indistinguishability |
| API — manage | `backend/tests/api/test_zzp_device_manage_routes.py` | pair create, list, revoke, module gating, permissions |
| Integration | `backend/tests/integration/test_zzp_device_intake_flow.py` | pair → context → create → replay → revoke (self-skips without DB) |
| Property | `backend/tests/unit/test_zzp_device_intake_properties.py` | P1–P6 |
| Frontend | `pages/__tests__/ZZPDeviceTrips.test.tsx`, `hooks/__tests__/useDeviceTripQueue.test.ts`, `components/__tests__/DeviceLinkCard.test.tsx` | state machine, queue/retry with a stable uuid, 401 recovery, revoke |
| E2E (optional) | `frontend/e2e/zzp-device-intake.spec.ts` | pair on desktop → record on a mobile viewport |

Do **not** run the backend suite in full locally (steering `34`): use
`python -m backend.scripts.test_maintenance.scoped_runner backend/src/routes/zzp_device_public_routes.py`
and the paired test files; the Full Test Suite covers the rest.

---

## 9. Decisions

| # | Decision | Alternatives rejected | Consequence |
| --- | --- | --- | --- |
| **DD1** | **Self-pairing**: the token is minted into the browser that will use it, from its own authenticated session | QR + code on a second screen (deferred, §14 of requirements) | no secret ever crosses a screen; the cost is that a never-logged-in device cannot be paired |
| **DD2** | SHA-256 of a 256-bit random token, no KDF | bcrypt/argon2 | single indexed lookup; entropy carries the security |
| **DD3** | Reuse `TripService.create_trip` | a new device write path | device writes inherit every validation; no drift |
| **DD4** | `client_uuid` on `zzp_trips` + unique index | separate idempotency table | one column, one index, atomic with the insert |
| **DD5** | Replay → `200 duplicate:true` | `409 Conflict` | the phone cannot tell "retry worked" from "first try worked"; simpler queue |
| **DD6** | Soft revoke only | hard delete | audit trail and "who revoked" survive |
| **DD7** | `source` column on `zzp_trips` | infer provenance from a `created_by` prefix | queryable provenance for review/export |
| **DD8** | Device page is a **separate route**, not a logged-out mode | "app without a session" | the device page cannot inherit any app capability |

### 9.1 ADR outline — `docs/decisions/0011-device-credential-flask-public-edge.md`

1. **Context** — idle logout breaks road capture; tax evidence needs a credential, not anonymity; the
   SAM migration is rejected (session-hardening §C.4.6).
2. **Decision** — a second exception to ADR 0004's verified-only rule: a token-authenticated **Flask**
   public edge, create-only, scoped to one administration + vehicle.
3. **Why not** — long-lived Cognito client (B3: full session on a shared phone), anonymous write
   (pollutes evidence), SAM intake (rule 5a).
4. **Consequences** — a new route family and table to operate; per-process throttling; a second place
   where tenant isolation must be proven (P1/P3).
5. **Amends** — `ZZP/rittenregistratie` R11 AC 7 / AC 9.

---

## 10. Configuration

| Key | Default | Where |
| --- | --- | --- |
| `DEVICE_TOKEN_TTL_DAYS` | 180 | backend env |
| `DEVICE_MAX_BODY_BYTES` | 8192 | backend env |
| `DEVICE_MINT_RATE_LIMIT` | `10 per hour` (per user) | `shared_limiter` string |
| `DEVICE_CREATE_RATE_LIMIT` | `120 per hour;20 per minute` | `shared_limiter` string |
| `zzp_ritten.max_devices` | 5 | parameter service (tenant-scoped) |
| `DB_DEVICE_USER` / `DB_DEVICE_PASSWORD` | — | backend env (least-privilege grant) |

No frontend secret, no new AWS resource, no Cognito change.

---

## 11. Migration and rollback

1. `backend/scripts/database/apply_zzp_device_tokens_migration.py` — probes `information_schema`, then
   `CREATE TABLE IF NOT EXISTS` + the two `zzp_trips` columns + the unique index, and prints a summary.
2. `backend/scripts/database/SCHEMA_CHANGES.md` — new dated entry (purpose, DDL, rollback).
3. Run order: TEST first (`railway-db.sh` against TEST), verify, then production inside the promote
   window.
4. **Rollback:** drop the index, drop the two columns, drop the table. Nothing existing is altered, and
   the routes fail closed (`500`) if the table is missing — code ships after the migration.