# B2 — Device pairing: Design

**Scope:** B2 only (session-hardening §B.2). Nothing in the existing trip logic changes.

## 1. Flow

```
  Phone, myAdmin app OPEN AND LOGGED IN
        │
        │ 1. Rittenregistratie tab → button "Apparaat koppelen"
        │    (new panel; ZZPTripQuick untouched)
        ├─▶ POST /api/zzp/device-tokens  {label, vehicle_id}      (JWT + X-Tenant)
        │      ↳ row created ACTIVE: token_hash, token_prefix, expires_at
        │      ↳ plaintext token returned ONCE
        │
        │ 2. app stores {token, device_token_id, label, vehicle_id, expires_at}
        │    in localStorage['myadmin.zzp.deviceToken.v1']  (+ confirmation card)
        │
        │ 3. same panel lists paired devices, with Revoke
        ├─▶ GET    /api/zzp/device-tokens
        └─▶ DELETE /api/zzp/device-tokens/<id>
```

No QR, no code, no second device, no public endpoint. The token is minted into the browser that will
hold it, so it never crosses a screen.

## 2. Data model — one new table, additive

```sql
CREATE TABLE IF NOT EXISTS zzp_device_tokens (
  id            INT AUTO_INCREMENT PRIMARY KEY,
  administration VARCHAR(100) NOT NULL,
  vehicle_id     INT          NOT NULL,
  created_by     VARCHAR(255) NOT NULL,   -- user who paired
  label          VARCHAR(100) NOT NULL,   -- "Mijn telefoon"
  token_hash     CHAR(64)     NOT NULL,   -- sha256 hex, never the token
  token_prefix   VARCHAR(16)  NOT NULL,   -- zzpd_v1_xxxxxxxxx (display/log only)
  scopes         JSON         NOT NULL,   -- ["trips:create","context:read"] ("context:read" added by B4b)
  last_used_at   DATETIME     NULL,       -- set by B4b
  revoked_at     DATETIME     NULL,
  revoked_by     VARCHAR(255) NULL,
  expires_at     DATETIME     NOT NULL,
  created_at     TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP,
  active_vehicle_id INT AS (CASE WHEN revoked_at IS NULL THEN vehicle_id END) STORED,
  UNIQUE KEY uq_device_token_hash (token_hash),
  UNIQUE KEY uq_active_device_per_vehicle (active_vehicle_id),   -- one ACTIVE device per vehicle
  KEY idx_device_admin (administration, revoked_at),
  CONSTRAINT fk_device_vehicle FOREIGN KEY (vehicle_id) REFERENCES zzp_vehicles(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
```

`zzp_trips`, `zzp_trip_audit` and `zzp_vehicles` are **not** altered. Migration script probes
`information_schema` first (pattern: `backend/scripts/database/apply_*.py`), idempotent, with rollback
(`DROP TABLE`).

## 3. API — three authenticated calls, no public route

### 3.1 `POST /api/zzp/device-tokens` (mint)

```
Body: {"label": "Mijn telefoon", "vehicle_id": 3}
201   {"success": true, "data": {"device_token_id": 12, "token": "zzpd_v1_…",
        "label": "Mijn telefoon", "vehicle_id": 3, "expires_at": "2027-06-08T…"}}
```
- Gates: `@cognito_required(["zzp_crud"])` + `@tenant_required()` + `@module_required("ZZP")`.
- Creates an **active** row; plaintext appears here only.
- Rejects inactive vehicle, empty/long label, and > `zzp_ritten.max_devices` (5) active rows.
- Rate limit per user (`DEVICE_MINT_RATE_LIMIT`, `10 per hour`).

### 3.2 `GET /api/zzp/device-tokens`

```
200 {"success": true, "data": [{"id":12,"label":"Mijn telefoon","vehicle_id":3,
      "vehicle_label":"Bus","token_prefix":"zzpd_v1_xxxxxxxxx",
      "created_at":"…","expires_at":"…","last_used_at":null,"state":"active"}]}
```
Never returns `token_hash` or a full token.

### 3.3 `DELETE /api/zzp/device-tokens/<id>`

```
200 {"success": true, "data": {"id":12, "revoked_at":"…", "revoked_by":"user@…"}}
```
Soft revoke, idempotent, tenant-scoped (404 for another tenant's id).

## 4. Frontend

| File | Role |
| --- | --- |
| `frontend/src/pages/ZZPTrips.tsx` | gains **one additional button** "Apparaat koppelen" in its existing actions area |
| `frontend/src/components/zzp/DevicePairingPanel.tsx` (new) | modal/panel: label + vehicle → mint → store → confirmation; list + revoke |
| `frontend/src/services/deviceTokenService.ts` (new) | `mintDeviceToken`, `listDeviceTokens`, `revokeDeviceToken`, local storage helpers |

- Stable local key: `myadmin.zzp.deviceToken.v1`.
- The button is always rendered: no feature flag, because B2 ships in the same combined promote as its
  consumer B4b (DD6, requirements §9).
- `ZZPTripQuick.tsx` is **not** touched — GPS on To, From prefill, presets, draft stay as they are.
- Dark theme: no `initialColorMode`, so ghost/outline buttons need `sx={{ color: … }}` (steering `32`).
- Destructive action (revoke) uses a confirmation dialog (steering `32`).

## 5. Security

| Concern | Control |
| --- | --- |
| DB dump | only `token_hash` + `token_prefix` exist |
| Token in logs / support | prefix only; the plaintext is never logged or returned after mint |
| Shared browser | mint requires a live authenticated session on that device; the row is labelled, listed and revocable |
| Lost phone | revoke is immediate; `revoked_at` + `revoked_by` recorded |
| Privilege creep | the token authenticates **no** existing route; `/api/zzp/*` keeps ignoring it |
| Caps | per-user mint rate limit; per-tenant max active devices |

## 6. Errors

| Case | Status | `code` |
| --- | --- | --- |
| Not logged in / no permission | 401 / 403 | existing middleware behaviour |
| Module ZZP inactive | 403 | `MODULE_INACTIVE` |
| Vehicle inactive / other tenant | 400 / 404 | `VEHICLE_INVALID` |
| Label empty or > 100 chars | 400 | `VALIDATION_FAILED` |
| Device cap reached | 409 | `DEVICE_LIMIT_REACHED` |
| Mint rate limited | 429 | `RATE_LIMITED` |
| Unknown / other tenant's id | 404 | `NOT_FOUND` |

## 7. Testing

| Layer | File | Covers |
| --- | --- | --- |
| Unit | `backend/tests/unit/test_zzp_device_token_service.py` | mint (hash stored, prefix), revoke idempotency, cap, expiry filter, tenant binding |
| API | `backend/tests/api/test_zzp_device_tokens_routes.py` | 3 routes, permissions, module gate, no hash/token in GET, 404 cross-tenant |
| Frontend | `components/zzp/__tests__/DevicePairingPanel.test.tsx` | mint → key stored → confirmation; re-pair revokes old; unpair clears; list + revoke dialog |
| Frontend | `pages/__tests__/ZZPTrips.pairingButton.test.tsx` | button visible only with the flag; `ZZPTripQuick` regression (GPS To-only, prefill, presets) |

## 8. Decisions

| # | Decision | Alternative rejected | Consequence |
| --- | --- | --- | --- |
| DD1 | Self-pairing from the app on the device | QR/code from a desktop | no secret on a screen; a never-logged-in device cannot be paired (accepted) |
| DD2 | SHA-256 of a 256-bit random token, no KDF | bcrypt/argon2 | one indexed lookup; entropy carries the security |
| DD3 | Plaintext returned once, never stored server-side | server-side "show again" | re-pairing is the only recovery |
| DD4 | Soft revoke only | delete row | `revoked_by`/`revoked_at` survive |
| DD5 | Button on the Rittenregistratie tab | quick-entry page / settings page | no change to `ZZPTripQuick`; discoverable where trips live |
| DD6 | **No feature flag**: B2 and its consumer B4b ship in the same combined promote | shipping a credential with no consumer | the button is visible and works on the day it ships; no env switch to remember |
| DD7 | **Separate table** `zzp_device_tokens` with **one ACTIVE row per vehicle** (generated column + unique index) | embedding columns on `zzp_vehicles`; or unlimited active devices per vehicle | history is kept, the old phone dies on re-pair, and no existing vehicle code changes |

## 9. Config

| Key | Default | Where |
| --- | --- | --- |
| `DEVICE_TOKEN_TTL_DAYS` | 180 | backend env |
| `DEVICE_MINT_RATE_LIMIT` | `10 per hour` | `shared_limiter` |
| `zzp_ritten.max_devices` | 5 | parameter service (tenant-scoped) |
| *(no flag)* | — | contingency only, see DD6 |

## 10. Migration and rollback

1. `backend/scripts/database/apply_zzp_device_tokens_migration.py` — probe, `CREATE TABLE IF NOT EXISTS`,
   summary output. Nothing else touched.
2. `SCHEMA_CHANGES.md` entry with the DDL and the rollback (`DROP TABLE zzp_device_tokens;`).
3. **Local Docker MySQL is the test database; Railway is production.** Run the script locally first and
   verify with `SHOW CREATE TABLE`; the production run happens only inside the combined promote window
   (`backend/scripts/railway-db.sh`), never before it. Reverting the code while the table exists is safe
   (the routes 404/500, no other feature reads it).

### 8.1 Why the credential is a table and not vehicle columns (R4 question, 2026-12-10)

| # | Reason |
| --- | --- |
| 1 | **History.** A table keeps every pairing (`revoked_at`, `revoked_by`, prefix). Columns overwrite: the record of an old phone being cut off disappears — bad for an evidence-grade domain. |
| 2 | **More than one phone.** Replacing a phone, or a phone plus a tablet, needs N rows. With columns you either silently replace the old credential or need `device1_*`, `device2_*` columns. |
| 3 | **No touch to working code.** `zzp_vehicle_service.update_vehicle` builds its UPDATE from the request data and `get_vehicle` feeds the vehicle API — adding credential columns would mean editing that service and auditing every vehicle SELECT/response for leakage. A new table changes nothing. |
| 4 | **Accidental revocation.** Any future `UPDATE zzp_vehicles` that writes a wide column set could blank the credential. |
| 5 | **Scope may widen.** Today it is one device = one vehicle; if a later spec ties one device to a tenant instead, a FK on a child table is a small change, embedded columns are not. |

**Decided (2026-12-10, owner): pairing is the action that *changes the device of a vehicle* — exactly one
ACTIVE device per vehicle.** A new pairing for that vehicle revokes the active one first (recorded with
`revoked_at`/`revoked_by`), then mints the new row, so history accumulates while only one credential works.
Enforced at the database level by the generated `active_vehicle_id` column plus its unique index, and in
the UI by a confirmation that names the device being replaced. A lost phone is therefore replaced by
pairing again from any logged-in device that can see that vehicle — no administrator needed.
