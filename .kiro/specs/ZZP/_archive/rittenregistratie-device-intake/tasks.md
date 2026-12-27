# B2 — Device pairing: Tasks

**Scope:** B2 only. **Estimate:** 3–5 days. **No public endpoint, no change to trip logic.**

**Status:** **Complete** (2026-12-27) — shipped in the combined session-hardening promote (PR #378,
merge commit `4ff2fec1`); its consumer B4b is archived beside it. Archived to
`.kiro/specs/ZZP/_archive/rittenregistratie-device-intake/`.

## Phase 0 — Confirm and prepare (done)

- [x] 0.1 Owner decisions recorded (`requirements.md` §9): 180 days, 5 devices, `["trips:create"]`,
      revoke = columns only, **one ACTIVE device per vehicle** (pairing = change the vehicle's device).
      **Amended 2026-12-11 by B4b:** the minted scope set is now `["trips:create", "context:read"]` —
      the paired phone must be able to prefill before it can create (R1.4).
- [x] 0.2 Decisions carried into `design.md` §8 (DD1–DD7) and session-hardening §B.2 marked *spec started*.
- [x] 0.3 Release: B2 and B4b ship in the same combined promote → **no feature flag**, button visible.

## Phase 1 — Data model (done except TEST run)

- [x] 1.1 `backend/scripts/database/apply_zzp_device_tokens_migration.py` — probes `information_schema`,
      `CREATE TABLE IF NOT EXISTS zzp_device_tokens` (incl. `active_vehicle_id` + its unique index), prints
      a summary. Nothing else touched; syntax-checked.
- [x] 1.2 `SCHEMA_CHANGES.md` entry (DDL, invariants, rollback `DROP TABLE`).
- [x] 1.3 **Run 2026-12-10 on the local Docker MySQL (= the test database)** —
      `cd backend && .venv/bin/python scripts/database/apply_zzp_device_tokens_migration.py`:
      `Created table 'zzp_device_tokens'` · `Guarantee indexes present: ['uq_active_device_per_vehicle',
      'uq_device_token_hash']` · `Rows: 0` · re-run says "already exists - nothing to do" (idempotent).
      **Railway is production** — not touched here; the only Railway run is 6.2, inside the promote window.

## Phase 2 — Token service (done)

- [x] 2.1 `backend/src/services/zzp_device_token_service.py`: `mint(administration, vehicle_id, label,
      created_by)` → `(plaintext, row)`; `list(administration)`; `revoke(administration, id, revoked_by)`;
      `verify(token)` (used by B4b, tested here). Formats: `secrets.token_urlsafe(32)` → `zzpd_v1_<43>`,
      SHA-256 hex, prefix = first 8 chars of the digest's source.
- [x] 2.2 Unit tests `backend/tests/unit/test_zzp_device_token_service.py`: only a hash is stored; the
      plaintext is returned once; cap (5); expired/revoked rows excluded; tenant binding; idempotent
      revoke.

## Phase 3 — API (done)

- [x] 3.1 `backend/src/routes/zzp_device_token_routes.py`: `POST /api/zzp/device-tokens`,
      `GET /api/zzp/device-tokens`, `DELETE /api/zzp/device-tokens/<int:id>`; register in `app.py`;
      gates `@cognito_required(["zzp_crud"])` + `@tenant_required()` + `@module_required("ZZP")`;
      `@limiter.limit(DEVICE_MINT_RATE_LIMIT)` on the mint only.
- [x] 3.2 API tests `backend/tests/api/test_zzp_device_tokens_routes.py`: 3 routes happy path, 401/403,
      module gate, `GET` exposes neither hash nor token, cross-tenant id → 404, cap → 409, rate limit →
      429. **7 API tests pass.**
- [x] 3.3 **Replace flow (one active device per vehicle):** mint revokes the vehicle's active row first
      (same transaction) and the unique index rejects a second active row; test the lost-phone case — pair
      the same vehicle from another logged-in device → old row `revoked`, new row active.
      **`tests/integration/test_zzp_device_pairing_flow.py` — 5 tests pass against local MySQL
      (hash-only storage, replace retires the old row, the unique index rejects a second active row,
      revoke kills the token and is idempotent, list reports state). Self-skips without a DB.**

## Phase 4 — Frontend (done)

- [x] 4.1 `services/deviceTokenService.ts` (mint/list/revoke + local storage under
      `myadmin.zzp.deviceToken.v1`).
- [x] 4.2 `components/zzp/DevicePairingPanel.tsx`: label + vehicle → mint → store → confirmation card;
      device list with state; revoke behind a confirmation dialog.
- [x] 4.3 `pages/ZZPTrips.tsx`: **one additional button** "Apparaat koppelen" opening the panel.
      `ZZPTripQuick.tsx` untouched. No feature flag (0.3); **contingency only**: if B4b slips out of the
      release, gate this button on `VITE_ZZP_DEVICE_PAIRING` before promoting.
- [x] 4.4 Tests: panel (mint → stored → confirmation, re-pair revokes old, unpair clears, revoke),
      button hidden when the flag is off, and the `ZZPTripQuick` regression (GPS **To only**, prefill,
      presets). i18n keys nl + en.
      **Done: 8 service tests + 5 panel tests + 6 page/regression source assertions = 19 green;
      eslint 0 warnings; tsc 72 baseline / 0 new.**

## Phase 5 — Docs (done)

- [x] 5.1 Short admin/help section (nl + en): what pairing is, what it can and cannot do **in this
      release** (no login-free entry yet), how to revoke, what a lost phone means.
      **`docs/docs/zzp/apparaten.md` + `.en.md`; nav entry added; `mkdocs build` exit 0 (nl + /en/ pages
      render).**
- [x] 5.2 Runbook: revoke a device; find a device by prefix; what to do when a token leaks.
      **`docs/runbooks/zzp-device-tokens.md`** — revoke (UI + break-glass SQL), lookup by prefix, forced
      expiry, migration/rollback, and what it does not cover (A1, B4b).

## Phase 6 — Delivery ✅

- [x] 6.1 PR gate on the branch - **PR #367 merged into `test`, all six checks green** (Backend Gate,
      CodeQL x3, GitGuardian). The FTS on `test` is the gate for the combined promote (6.3).
- [x] 6.2 **Production migration happens only inside the combined promote window** (Railway =
      production; local Docker = test). Order: promote PR merges → run
      `backend/scripts/railway-db.sh` with the same migration script → smoke on production: pair on a
      phone, see it listed, revoke it, confirm the row is inactive. **Done** — the production DDL ran
      before the promote merge (`apply_zzp_device_tokens_migration.py`: table created, both indexes
      present — recorded in the B4b tasks 6.3). Production smoke through the app: the owner paired a
      phone on 2026-12-23 (row 1 `zzpd_v1_uganh8hj`, minted 10:38:11), **revoked it from the panel**
      (10:38:23, `revoked_by = kimengerbrand@gmail.com`) and paired again (row 2 `zzpd_v1_jnqxlkm9`,
      active) — the panel lists the tenant's devices through `GET /api/zzp/device-tokens`, so listing
      + revoke are proven in production. The revoke-then-`401` half was re-verified on 2026-12-27 in the
      B4b production smoke (revoked token → `401 DEVICE_TOKEN_INVALID`, byte-identical to a garbage
      token's answer).
- [x] 6.3 **No own promote.** B2 joins the **single combined `test → main`** release of the whole
      session-hardening programme (owner, 2026-12-10): accumulate on `test`, run the FTS there, and let
      the one promote PR ship it together with A1/A2-client. Archive this spec only **after** that
      promote has shipped: `Complete`, `.config.kiro` `status: done`, move under `ZZP/_archive/`,
      update the ZZP area README and session-hardening §B.2. **Gate met 2026-12-11:** Full Test Suite run
      **48862588511** at `2a342d55` (the #370 merge) — Frontend, SAM, Backend Full and Backend Lint all
      green. **Shipped 2026-12-12** in PR #378 (`test → main`, merge commit `4ff2fec1`). **Archived
      2026-12-27** — `Complete`, `.config.kiro` `status: done`, moved to `ZZP/_archive/`, ZZP README and
      session-hardening §B.0/§B.2 updated.

## Gates per phase

| Gate | Command |
| --- | --- |
| Backend scoped | `python -m backend.scripts.test_maintenance.scoped_runner backend/src/routes/zzp_device_token_routes.py` |
| Frontend | `cd frontend && npm run test:run -- <paths>` · `npx eslint <files>` · `npx tsc --noEmit` |
| Never | do not run the full backend suite locally (steering `34`) |
