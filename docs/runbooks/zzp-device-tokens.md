# Runbook — ZZP device tokens (`zzp_device_tokens`)

**Spec:** `.kiro/specs/ZZP/rittenregistratie-device-intake/` (session-hardening **B2**)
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
3. Check whether anything was written with it. In B2 the credential has **no consumer**, so nothing can be
   written. Once the paired-device intake (B4b) ships, review that path's rows for the prefix.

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

## 6. What this runbook does NOT cover

- Slower/expired Cognito sessions, "log out everywhere" — see the session-hardening A1 work
  (`Common/app-session-idle`).
- Login-free trip writing and its rate limits — that is **B4b**, a separate spec with its own runbook
  section once it ships.