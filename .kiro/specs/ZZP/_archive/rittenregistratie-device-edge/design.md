# B4b — Paired-device trip edge: Design

**Scope:** the public `/api/public/zzp/*` edge that consumes the B2 credential, plus the `/zzp/device`
page. No change to authenticated routes, `TripService` validation or `ZZPTripQuick`.

## 1. Architecture

```
  Phone (/zzp/device, NO session, holds the B2 token)
        │  X-Device-Token: zzpd_v1_…
        ├─▶ GET  /api/public/zzp/trips/context   → van + last end km/addr + lists
        └─▶ POST /api/public/zzp/trips           → TripService.create_trip(…)
                                                     │
        ┌────────────────────────────────────────────┴────────────┐
        │ Flask: routes/zzp_device_public_routes.py               │
        │   device_token_required(scope)  ← B2 DeviceTokenService │
        │   body cap 8 KiB → whitelist → module gate → idempotency│
        │ services/zzp_trip_service.py (UNCHANGED)                │
        └────────────────────────────────────────────────────────┘
                     MySQL: zzp_trips (+client_uuid, +source), zzp_trip_audit
```

## 2. Schema delta (additive)

```sql
ALTER TABLE zzp_trips
  ADD COLUMN client_uuid CHAR(36) NULL AFTER created_by,
  ADD COLUMN source ENUM('app','device') NOT NULL DEFAULT 'app' AFTER client_uuid,
  ADD UNIQUE KEY uq_trip_client_uuid (administration, client_uuid);

-- R2.8 needs an audit action the app never writes. Appended at the END, so MySQL 8+ does it in place.
ALTER TABLE zzp_trip_audit
  MODIFY COLUMN action ENUM('created','updated','cancelled','device_create')
    CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci NOT NULL;
```

Existing rows: `client_uuid NULL`, `source 'app'`, no audit row with the new action — no read-path
change. The migration probes `information_schema` first and is idempotent; rollback drops the index and
the two columns, and shrinks the ENUM (only once no row carries the value).

## 3. Contracts

### 3.1 `GET /api/public/zzp/trips/context`

```
Headers: X-Device-Token: zzpd_v1_…
200 {"success": true, "data": {
       "vehicle": {"id": 3, "license_plate": "BUS-01", "start_odometer": 128000},
       "last_end_odometer": 128450, "last_end_address": "Hoofdstraat 1, Utrecht",
       "tenant_name": "…", "trip_categories": [...], "trip_purposes": [...]}}
```
Four bounded queries; `last_*` from the vehicle's most recent trip by date (the app's own rule).

### 3.2 `POST /api/public/zzp/trips`

```
Headers: X-Device-Token, Content-Type: application/json
Body (≤ 8 KiB): {"client_uuid":"<uuid4>", "trip_date":"2026-12-10", "start_time":"08:15",
                 "end_time":"09:02", "start_address":"…", "end_address":"…",
                 "start_odometer":128450, "end_odometer":128487,
                 "trip_category":"Zakelijk", "trip_purpose":"Klantbezoek", "notes":null}
201 {"success":true,"data":{"trip_id":4711,"distance_km":37},"next_start_km":128487,"warnings":[]}
200 (replay) {"success":true,"duplicate":true,"data":{"trip_id":4711,"distance_km":37}}
```

Server steps, each a test:
1. header present + shape-valid → else `401`.
2. hash → active row (`verify`) → else `401` (identical body).
3. scope `trips:create` → else `403`.
4. body ≤ 8 KiB **before** `request.get_json()` → else `413`.
5. `has_module(db, administration, 'ZZP')` → else `403`.
6. whitelist + protected-key refusal.
7. `client_uuid` UUIDv4 → else `400`.
8. replay probe (`administration`, `client_uuid`) → `200 duplicate`.
9. `TripService.create_trip(administration, data, created_by='device:<label>')` → `201`.
10. `touch(device_token_id)` best effort; one structured log line.

## 4. Frontend (`/zzp/device` = the Quick Trip screen in device mode)

**Shape decided 2026-12-11 (requirements §12): the route renders the existing quick-entry component.**
No second form is written; the server edge is identical either way.

| File | Role |
| --- | --- |
| `pages/ZZPDeviceTrips.tsx` | the **route shell**: outside `AuthProvider`, decides the state (no token → point at pairing; token → render the form; `401` → drop the token) |
| `hooks/useDeviceMode.ts` | `isDeviceMode` = *token present **and** no session*; exposes the device context/categories, the create call and the queue to the shared component |
| `pages/ZZPTripQuick.tsx` | **one page, both modes.** Logged-in path byte-identical; in device mode the *data/actions* come from the device hooks while the rendered fields/controls are the same (presets, Klant, vehicle selector included), plus a "send now"/queue chip |
| `services/deviceTripService.ts` | `getDeviceContext`, `createDeviceTrip` (sends `X-Device-Token`) |
| `hooks/useDeviceTripQueue.ts` | localStorage queue, stable `client_uuid`, retry, `401` handling |
| `appPages.tsx` / `App.tsx` | the app's own `/zzp/ritten/quick` path; `AppContent` renders the same page with the device credential when there is **no session** (`/zzp/device` redirects there) |

Shares with the app: `types/zzpTrips.ts`, `services/geocodingService.ts` (GPS on **To** only), the
prefill rule, the rendered form **including** presets/Klant/vehicle selector, and the server-side
validation. Lacks, deliberately: corrections, import/export, `project_name`, draft restore (the offline
queue replaces it). *(Amended 2026-12-11: presets + Klant are part of the device form.)*

## 5. Security

| Threat | Control |
| --- | --- |
| Cross-tenant write | administration/vehicle from the token; protected keys refused (property test) |
| Replay / double entry | `client_uuid` + unique index; `200 duplicate` |
| Ledger pollution | create-only, no edit scope, `source='device'` for review |
| Token leak | header only, never logged, `token_prefix` in logs, `no-store` |
| Brute force | token is 256-bit; per-token/per-IP throttle (per process, documented) |
| Body abuse | 8 KiB cap before parse; whitelist; unknown values rejected |
| Impersonation in audit | `changed_by = 'device:<label>'`, server-stamped |

What the edge does **not** inherit from the SAM fence: a global rate limit (Flask has no API Gateway) —
stated as a limitation, with Redis/edge-proxy as the follow-up.

## 6. Error matrix

| Case | Status | `code` |
| --- | --- | --- |
| Missing/malformed header · unknown · revoked · expired | 401 | `DEVICE_TOKEN_INVALID` (identical) |
| Missing scope | 403 | `DEVICE_SCOPE_DENIED` |
| Module ZZP inactive | 403 | `MODULE_INACTIVE` |
| Body > cap | 413 | `PAYLOAD_TOO_LARGE` |
| Bad/missing `client_uuid` | 400 | `CLIENT_UUID_INVALID` |
| Field validation | 400 | `VALIDATION_FAILED` + `errors[]` |
| Replay | 200 | — (`duplicate: true`) |
| Rate limited | 429 | `RATE_LIMITED` + `Retry-After` |
| Unexpected | 500 | `INTERNAL_ERROR` (no stack, no token, no SQL) |

## 7. Correctness properties

| # | Property |
| --- | --- |
| P1 | For any accepted create, the stored `administration` equals the token's (a foreign tenant in the body is ignored/refused) |
| P2 | Replaying an accepted payload N times yields exactly one row and the same `trip_id` |
| P3 | A revoked or expired token never writes; a pending/unknown token never authenticates |
| P4 | A body over the cap never reaches the JSON parser |

## 8. Testing

| Layer | File |
| --- | --- |
| Unit | `tests/unit/test_zzp_device_public_routes.py` (verifier, whitelist, uuid, replay) |
| API | `tests/api/test_zzp_device_public_routes.py` (every status, cap-before-parse, indistinguishable 401s) |
| Integration | `tests/integration/test_zzp_device_trip_flow.py` (pair → context → create → replay → revoke; self-skips) |
| Property | `tests/unit/test_zzp_device_edge_properties.py` (P1–P4) |
| Frontend | `pages/__tests__/ZZPDeviceTrips.test.tsx` (unpaired → pairing pointer; `401` → token dropped), `hooks/__tests__/useDeviceTripQueue.test.ts`, `hooks/__tests__/useDeviceMode.test.ts` (device mode only when token **and** no session), plus the **`ZZPTripQuick` regression** (GPS To-only, From prefill, presets, draft) which must stay green |

## 9. Decisions

| # | Decision | Alternative | Consequence |
| --- | --- | --- | --- |
| DD1 | Reuse `TripService.create_trip` | a device-specific writer | no validation drift; device trips are ordinary trips |
| DD2 | Replay → `200 duplicate` | `409` | the queue cannot distinguish retry from first try |
| DD3 | Own small form on the device page | extracting `TripQuickForm` | `ZZPTripQuick` stays untouched (its own spec forbids the refactor) |
| DD4 | `source` column | infer from `created_by` prefix | queryable provenance for review/export |
| DD5 | Least-privilege DB user **optional in v1** | mandatory now | fewer moving parts; the grant is documented as the follow-up |

## 10. Config

| Key | Default | Where |
| --- | --- | --- |
| `DEVICE_MAX_BODY_BYTES` | 8192 | backend env |
| `DEVICE_CREATE_RATE_LIMIT` | `120 per hour;20 per minute` | `shared_limiter` (per process) |
| `DEVICE_CONTEXT_RATE_LIMIT` | `120 per hour` | `shared_limiter` |

No frontend secret, no new AWS resource, no Cognito change.

## 11. Rollout and rollback

1. Migration (additive) on the local Docker DB, then production in the combined promote window.
2. Code + migration ship together in the **single combined `test → main`** of the session-hardening
   programme (B2 + B4b + A1/A2-client).
3. Smoke: pair a phone → context → create → replay → revoke → create fails `401`.
4. Rollback: revert the routes; the two columns are nullable and harmless, or drop them with the
   documented reverse statements.
