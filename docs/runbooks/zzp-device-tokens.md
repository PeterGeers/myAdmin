# Runbook — ZZP device tokens (`zzp_device_tokens`)

**Spec:** `.kiro/specs/ZZP/_archive/rittenregistratie-device-intake/` (session-hardening **B2**)
**Table:** `zzp_device_tokens` — one **ACTIVE** row per vehicle (`active_vehicle_id` + unique index)
**Invariant:** only the SHA-256 hash is stored; `token_prefix` (e.g. `zzpd_v1_xxxxxxxxx`) is the only
token-derived value that may appear in logs, support tickets or the UI.

---

## 1. Revoke a device

**Preferred — as the tenant user:** ZZP → Rittenregistratie → *Dit apparaat koppelen* → **Intrekken**.
This sets `revoked_at`/`revoked_by` and the token stops verifying immediately.

**Break-glass — directly in the database** (production is the Railway MySQL; use the wrapper so it never
runs with local Docker settings):

```bash
backend/scripts/railway-db.sh -q \
  "UPDATE zzp_device_tokens
      SET revoked_at = UTC_TIMESTAMP(), revoked_by = 'ops:runbook'
    WHERE administration = '<TENANT>' AND token_prefix = 'zzpd_v1_xxxxxxxxx'
      AND revoked_at IS NULL"
```

Revoking is **idempotent** and never deletes the row — the history is the point.

## 2. Find a device

A support ticket carries the prefix from the UI, never the token.

```bash
backend/scripts/railway-db.sh -q \
  "SELECT id, administration, vehicle_id, label, token_prefix, created_at, expires_at,
          last_used_at, revoked_at, revoked_by
     FROM zzp_device_tokens
    WHERE token_prefix = 'zzpd_v1_xxxxxxxxx'"
```

Which devices does a tenant have?

```bash
backend/scripts/railway-db.sh -q \
  "SELECT id, vehicle_id, label, token_prefix, last_used_at, revoked_at
     FROM zzp_device_tokens
    WHERE administration = '<TENANT>'
    ORDER BY created_at DESC"
```

"Is this vehicle paired, and to what?"

```bash
backend/scripts/railway-db.sh -q \
  "SELECT id, label, token_prefix, created_at
     FROM zzp_device_tokens
    WHERE administration = '<TENANT>' AND vehicle_id = <ID> AND revoked_at IS NULL"
```

At most one row can come back — a second active row is impossible by index.

## 3. Token leak

A token is only exposed if it left the browser (device handed over, backup, screen capture). There is no
"rotate" call: **revoke, then re-pair**.

1. Revoke (§1). The old token fails verification immediately; nothing else has to change.
2. Re-pair the device from the app on that device — the new pairing takes the vehicle's active slot, the
   revoked row stays as history.
3. Check what was written with it. The credential now **has a consumer** (B4b — see §6): list the trips the
   device created (the audit rows carry `created_by = 'device:<label>'`, so the writer is identifiable even
   after the token row is revoked) and decide with the owner whether they are legitimate.

## 4. Force expiry (planned rotation)

```bash
backend/scripts/railway-db.sh -q \
  "UPDATE zzp_device_tokens SET expires_at = UTC_TIMESTAMP()
    WHERE administration = '<TENANT>' AND revoked_at IS NULL"
```

The next call fails verification and the user must pair again. Equivalent to revoking, but keeps
`revoked_at` empty — prefer §1 for incident work.

## 5. Migration and rollback

- Apply: `backend/scripts/database/apply_zzp_device_tokens_migration.py` (idempotent; prints a summary).
  Local Docker MySQL first, production only inside the promote window, then:
  `backend/scripts/railway-db.sh -f …` or the same script with the Railway env wrapper.
- Verify: `SHOW CREATE TABLE zzp_device_tokens` — expect `uq_device_token_hash` and
  `uq_active_device_per_vehicle`.
- Rollback: `DROP TABLE zzp_device_tokens;` — safe at any time; no other feature reads the table, and the
  routes fail closed (`500`) rather than silently allowing access.

## 6. Device trips (B4b) — identify, review, revoke mid-shift

Device writes are ordinary `zzp_trips` rows, marked so they can be told apart.

**Which trips came from a paired phone at <TENANT>?**

```bash
backend/scripts/railway-db.sh -q \  "SELECT id, vehicle_id, trip_date, created_by, created_at
     FROM zzp_trips
    WHERE administration = '<TENANT>' AND source = 'device'
      AND trip_date >= '<YYYY-MM-DD>'
    ORDER BY created_at DESC"
```

**Who wrote with a given device?** (works after the token row is revoked — the label is on the trip):

```bash
backend/scripts/railway-db.sh -q \  "SELECT id, vehicle_id, trip_date, created_at
     FROM zzp_trips
    WHERE administration = '<TENANT>' AND created_by = 'device:<LABEL>'"
```

**The audit trail.** Device creates use their own action, so a reviewer can separate them from in-app
edits:

```bash
backend/scripts/railway-db.sh -q \  "SELECT trip_id, changed_at, changed_by, notes
     FROM zzp_trip_audit
    WHERE administration = '<TENANT>' AND action = 'device_create'
    ORDER BY changed_at DESC LIMIT 50"
```

**Did a retry double-book?** It cannot: `UNIQUE(administration, client_uuid)` plus the edge's replay probe.
Confirm with — the result must be empty:

```bash
backend/scripts/railway-db.sh -q \  "SELECT client_uuid, COUNT(*) AS n
     FROM zzp_trips
    WHERE administration = '<TENANT>' AND client_uuid IS NOT NULL
    GROUP BY client_uuid HAVING n > 1"
```

**A trip the phone still claims is queued.** Queued entries live in the phone's browser storage — nothing
server-side to clean. When the device sends again (after re-pairing) it uses the **same** `client_uuid`, so a
row that already landed is answered `200 duplicate` and no second row appears. To settle a dispute, look the
uuid up (`WHERE client_uuid = '<UUID>'`): a row present means the trip did arrive.

**Revoking mid-shift.** Revoking during a working day is safe and expected: the device's next send gets the
identical `401`, the driver re-pairs in the app, and the queue then flushes with its original `client_uuid`s
— no duplicates, no lost kilometres. Tell the driver to re-pair rather than re-enter trips by hand.

**Rate limits are per process.** `shared_limiter` is `memory://`: `DEVICE_CREATE_RATE_LIMIT`
(`120 per hour;20 per minute`, env-overridable) and `DEVICE_CONTEXT_RATE_LIMIT` (`120 per hour`) count per
token (falling back to client IP — `device_rate_key`). With more than one process the effective ceiling
multiplies; a global limit needs Redis or an edge rule.

**Schema/rollback for the device columns.** Applied by `apply_zzp_trip_device_columns_migration.py`
(`client_uuid`, `source`, `uq_trip_client_uuid`, and `device_create` appended to the
`zzp_trip_audit.action` ENUM). Rollback drops the index + columns and the ENUM **loses only the appended
value** — rows already written by devices keep `source='device'` only if the column is kept, so prefer
*not* rolling back when device rows exist.

### Post-promote smoke (owner, production) — B4b

Run **once** after the combined `test → main` promote: pair → context → create → replay (`200
duplicate`) → revoke → identical `401` (spec task 6.3). The same sequence runs against the local
Docker MySQL as `tests/integration/test_zzp_device_trip_flow.py`; this is the production pass, with
a real pairing.

Use a tenant/vehicle where one extra trip row is acceptable: the device edge is **create-only**, so
the smoke trip has to be cancelled in the app afterwards. `API` is the production Railway base URL
(`https://<RAILWAY_APP>.up.railway.app`); `TOKEN` is the plaintext `zzpd_v1_…`, shown **once** by the
pairing call and stored only in that phone's browser — copy it from the mint response (phone browser
devtools on the pairing request). It must never be pasted into a ticket or a log.

```bash
API=https://<RAILWAY_APP>.up.railway.app
TOKEN=zzpd_v1_...            # from the mint response of step 1
UUID=$(uuidgen)              # one client_uuid, reused by the replay in step 4
```

1. **pair** — app on the phone: ZZP → Rittenregistratie → *Dit apparaat koppelen* → vehicle →
   *Koppelen*. `POST /api/zzp/device-tokens` → `201`, `data.token` + `data.token_prefix`; the row is
   ACTIVE (at most one per vehicle).
2. **context** — `curl -sS -H "X-Device-Token: $TOKEN" "$API/api/public/zzp/trips/context"` → `200`
   with `Cache-Control: no-store` and `data.vehicle` / `data.last_end_odometer` filled (that is the
   prefill the phone shows).
3. **create** — the app's own trip body, with `client_uuid` set to `$UUID`:

   ```bash
   curl -sS -X POST "$API/api/public/zzp/trips" \
     -H "X-Device-Token: $TOKEN" -H 'Content-Type: application/json' \
     -d '{"client_uuid":"'$UUID'","trip_date":"<YYYY-MM-DD>","start_time":"08:15","end_time":"09:02",
          "start_address":"<FROM>","end_address":"<TO>","start_odometer":<N>,"end_odometer":<N+1>,
          "trip_category":"<CATEGORY>","trip_purpose":"<PURPOSE>"}'
   ```

   → `201` with `data.trip_id`.
4. **replay** — send the **identical** body again → `200` with `"duplicate": true` and the **same**
   `data.trip_id`; no second row (`uq_trip_client_uuid` + the replay probe).
5. **revoke** — app *Intrekken* (§1), or the break-glass SQL.
6. **identical `401`** — the same POST again →
   `401 {"success": false, "error": "Device token is invalid", "code": "DEVICE_TOKEN_INVALID"}`,
   byte-identical to a garbage token's answer. On the phone the queue stops flushing and the page
   says the device is no longer paired (re-pair in the app).

Then check the write side (read-only, §6):

- the row is `source = 'device'` with `created_by = 'device:<LABEL>'`;
- `zzp_trip_audit` has one `device_create` row for that `trip_id`;
- `zzp_device_tokens.last_used_at` is set on the (now revoked) row;
- the duplicate-count query in §6 returns nothing.

## 7. What this runbook does NOT cover

- Slower/expired Cognito sessions, "log out everywhere" — see the session-hardening A1 work
  (`Common/app-session-idle`).
- The device edge's application behaviour (`/api/public/zzp/*`, its scopes and the device-mode screen) —
  see `.kiro/specs/ZZP/_archive/rittenregistratie-device-edge/` (B4b) and ADR 0011.