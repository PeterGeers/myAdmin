# B4b — Paired-device trip edge: Tasks

**Estimate:** 3–4 days · **Plane:** Flask + MySQL + frontend · **No new AWS resource, no new workflow**
**Prerequisite:** B2 on `test` (merged) — this spec consumes its token service.

## Phase 0 — Decide (~0.25 day)

- [ ] 0.1 Owner confirms: ADR `0011` wording, the R11 AC 7/AC 9 amendment text, and whether the
      least-privilege MySQL user (`DB_DEVICE_USER`) is in v1 or a documented follow-up (DD5).
- [ ] 0.2 Record the release: B4b joins the **single combined session-hardening `test → main`** (R10.2).

## Phase 1 — Schema (done 2026-12-11)

- [x] 1.1 `backend/scripts/database/apply_zzp_trip_device_columns_migration.py`: probe, add
      `client_uuid` + `source` + `uq_trip_client_uuid`, idempotent, summary output. **Written.**
- [x] 1.2 `SCHEMA_CHANGES.md` entry with the rollback (drop index + columns). **`### 1. Add the device
      columns to zzp_trips (B4b)`** — DDL, why the unique index is safe with many `NULL`s, idempotency,
      and the rollback.
- [x] 1.3 Run on the **local Docker MySQL** (Railway is production); verify
      `SHOW CREATE TABLE zzp_trips`. **Run 2026-12-11:** added both columns and the index; a re-run prints
      `already exists - skipped` ×3. `SHOW CREATE TABLE` reads
      `` `client_uuid` char(36) DEFAULT NULL `` · `` `source` enum('app','device') NOT NULL DEFAULT 'app' ``
      · `` UNIQUE KEY `uq_trip_client_uuid` (`administration`,`client_uuid`) ``. 386 existing rows keep
      `client_uuid = NULL`.
- [x] 1.4 `TripCrudService.create_trip` accepts optional `client_uuid` / `source`; the authenticated route
      keeps passing `NULL`/`'app'` (assert unchanged behaviour in an existing test). **Both layers done**
      (`zzp_trip_crud_service` writes the two columns; `zzp_trip_service` passes them through;
      `zzp_trip_routes` is untouched and keeps using the defaults). **3 new tests** in
      `tests/unit/test_zzp_trip_crud_operations.py` (app path passes `(None, 'app')`; device path passes
      the uuid + `'device'`; an unknown source is rejected). `create_gap_fill`'s identical INSERT is
      **untouched** (gap fills stay app-only). Scoped run: **164 passed**; `ruff` clean on both files.

## Phase 2 — Token guard + context (done 2026-12-11)

- [x] 2.1 `backend/src/routes/zzp_device_public_routes.py`: `device_token_required(scope)` decorator over
      `DeviceTokenService.verify` — fail-closed, one identical `401` body, `token_prefix` only in logs.
      **Written.** Order is the contract: token validity (`401`, one body) → scope (`403
      DEVICE_SCOPE_DENIED`) → module (`403 MODULE_INACTIVE`); `g.device` carries the resolved
      tenant/vehicle/label so a view never re-derives them. Rejections log a **hash fingerprint**
      (first 8 of the SHA-256) for invalid tokens and `token_prefix` where a row exists — never the
      token. `verify()` now also returns `token_prefix` for that log line (B2's service, one column
      added to the SELECT; no B2 test pinned the row's keys).
- [x] 2.2 `GET /api/public/zzp/trips/context` (4 bounded queries, app's "most recent trip by date" rule,
      `Cache-Control: no-store`). **Written.** Reads: vehicle (`id`, `license_plate`,
      `start_odometer`) → last trip → tenant display name → categories/purposes; the last-trip SELECT is
      `` WHERE administration AND vehicle_id AND is_cancelled = FALSE ORDER BY trip_date DESC, id DESC
      LIMIT 1 `` (the app's own rule, pinned by a test so it cannot drift). No trip rows, no other
      vehicle, no monetary field; `no-store`. A token whose vehicle has disappeared answers the **same
      `401`** rather than becoming a read path.
- [x] 2.3 Register the blueprint in `app.py`; `@limiter.limit` from `design.md` §10. **Done** —
      `app.register_blueprint(zzp_device_public_bp)` next to B2's; context limit
      `DEVICE_CONTEXT_RATE_LIMIT` (default `120 per hour`) keyed **per token** with an IP fallback
      (`key_func=device_rate_key`), documented as per-process (memory://, D4).
- [x] 2.4 API tests: 401 variants indistinguishable, scope denial, module gate, context shape + no other
      vehicle/trip data. **`tests/api/test_zzp_device_public_routes.py`, 9 tests, all green:** missing
      header / malformed / unknown-or-revoked-or-expired all return the **identical** body; scope denial;
      module gate; context shape with an exact key set (no extra vehicle/trip/money) and every tenant read
      scoped to the token's tenant; `no-store`; the app-rule drift guard; the first-trip fallback; the
      vehicle-gone `401`. Verified live too: the app boots, `/api/public/zzp/trips/context` is in the URL
      map, and a token-less request answers `401 {'code': 'DEVICE_TOKEN_INVALID'}`.
      Scoped run across the touched suites: **197 passed**; `ruff` clean.

## Phase 3 — Create edge (~1 day)

- [ ] 3.1 `POST /api/public/zzp/trips`: body cap before parse, whitelist + protected keys, `client_uuid`
      validation, module gate, replay probe, `TripService.create_trip`, `source='device'`,
      `device_create` audit, `touch()`.
- [ ] 3.2 API tests: every row of the error matrix, `413` before parsing (parser spy), 200-duplicate vs
      201-first, warnings passthrough.
- [ ] 3.3 Property tests P1–P4.
- [ ] 3.4 Integration test (self-skipping): pair via B2 → context → create → replay → revoke → `401`.

## Phase 4 — Frontend: Quick Trip in device mode (~1.25 days · shape decided 2026-12-11, requirements §12)

- [ ] 4.1 `services/deviceTripService.ts` + `hooks/useDeviceTripQueue.ts` (token header, stable
      `client_uuid`, queue/retry, `401` recovery).
- [ ] 4.2 `hooks/useDeviceMode.ts` + `pages/ZZPDeviceTrips.tsx` (the route shell): device mode is on only
      when a token is stored **and** there is no session; unpaired state points at the B2 pairing panel.
      The shell renders `ZZPTripQuick`, it does **not** ship a second form.
- [ ] 4.3 `pages/ZZPTripQuick.tsx`: the **mode branch only** — in device mode the context/categories/create
      come from the device hooks, presets/corrections/import-export are hidden (no dead controls), and the
      queue chip ("send now") is shown; **logged-in behaviour is untouched**. Prefill **From** from the
      context on every open and after each save; GPS on **To** only; i18n nl + en.
- [ ] 4.4 Route wiring: `'zzp-device'` in `appPages.tsx` + an early branch in `App.tsx` **before** the auth
      gate.
- [ ] 4.5 Tests: device mode on/off (token + no session), prefill, GPS placement, queue/retry with a
      stable uuid, `401` drops the token, and the **`ZZPTripQuick` regression kept green** (GPS To-only,
      previous-end prefill, presets, draft).

## Phase 5 — Governance and docs (~0.5 day)

- [ ] 5.1 ADR `docs/decisions/0011-device-credential-flask-public-edge.md`.
- [ ] 5.2 `ZZP/rittenregistratie` R11 AC 7 / AC 9 amended (device page is the mobile entry point; the app
      keeps the idle policy).
- [ ] 5.3 Steering `22` (device-credential surface), `30`/`31` (public route family + per-process throttle).
- [ ] 5.4 End-user docs nl + en: record a trip on the paired phone, offline behaviour, what a revoked
      device does to a queued entry.
- [ ] 5.5 Runbook section: identify device trips (`source='device'`), revoke mid-shift, queued entries.

## Phase 6 — Delivery (steering `43`)

- [ ] 6.1 PR into `test`; Backend Gate + CodeQL + GitGuardian green.
- [ ] 6.2 Full Test Suite on `test` green.
- [ ] 6.3 **No own promote**: joins the single combined session-hardening `test → main` with A1/A2-client
      and B2; production migration + smoke (pair → context → create → replay → revoke → 401).
- [ ] 6.4 After that promote ships: mark this spec `Complete`, archive under `ZZP/_archive/`,
      `.config.kiro` `status: done`, update the ZZP README and session-hardening §B.0/§B.2.

## Gates per phase

| Gate | Command |
| --- | --- |
| Backend scoped | `python -m backend.scripts.test_maintenance.scoped_runner backend/src/routes/zzp_device_public_routes.py` |
| Frontend | `cd frontend && npm run test:run -- <paths>` · `npx eslint <files>` · `npx tsc --noEmit` |
| Migration | `cd backend && .venv/bin/python scripts/database/apply_zzp_trip_device_columns_migration.py` (local Docker only) |
| Never | do not run the full backend suite locally (steering `34`) |
