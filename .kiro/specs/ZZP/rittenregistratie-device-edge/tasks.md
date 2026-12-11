# B4b — Paired-device trip edge: Tasks

**Estimate:** 3–4 days · **Plane:** Flask + MySQL + frontend · **No new AWS resource, no new workflow**
**Prerequisite:** B2 on `test` (merged) — this spec consumes its token service.

## Phase 0 — Decide (~0.25 day)

- [ ] 0.1 Owner confirms: ADR `0011` wording, the R11 AC 7/AC 9 amendment text, and whether the
      least-privilege MySQL user (`DB_DEVICE_USER`) is in v1 or a documented follow-up (DD5).
- [ ] 0.2 Record the release: B4b joins the **single combined session-hardening `test → main`** (R10.2).

## Phase 1 — Schema (~0.5 day)

- [ ] 1.1 `backend/scripts/database/apply_zzp_trip_device_columns_migration.py`: probe, add
      `client_uuid` + `source` + `uq_trip_client_uuid`, idempotent, summary output.
- [ ] 1.2 `SCHEMA_CHANGES.md` entry with the rollback (drop index + columns).
- [ ] 1.3 Run on the **local Docker MySQL** (Railway is production); verify
      `SHOW CREATE TABLE zzp_trips`.
- [ ] 1.4 `TripCrudService.create_trip` accepts optional `client_uuid` / `source`; the authenticated route
      keeps passing `NULL`/`'app'` (assert unchanged behaviour in an existing test).

## Phase 2 — Token guard + context (~0.75 day)

- [ ] 2.1 `backend/src/routes/zzp_device_public_routes.py`: `device_token_required(scope)` decorator over
      `DeviceTokenService.verify` — fail-closed, one identical `401` body, `token_prefix` only in logs.
- [ ] 2.2 `GET /api/public/zzp/trips/context` (4 bounded queries, app's "most recent trip by date" rule,
      `Cache-Control: no-store`).
- [ ] 2.3 Register the blueprint in `app.py`; `@limiter.limit` from `design.md` §10.
- [ ] 2.4 API tests: 401 variants indistinguishable, scope denial, module gate, context shape + no other
      vehicle/trip data.

## Phase 3 — Create edge (~1 day)

- [ ] 3.1 `POST /api/public/zzp/trips`: body cap before parse, whitelist + protected keys, `client_uuid`
      validation, module gate, replay probe, `TripService.create_trip`, `source='device'`,
      `device_create` audit, `touch()`.
- [ ] 3.2 API tests: every row of the error matrix, `413` before parsing (parser spy), 200-duplicate vs
      201-first, warnings passthrough.
- [ ] 3.3 Property tests P1–P4.
- [ ] 3.4 Integration test (self-skipping): pair via B2 → context → create → replay → revoke → `401`.

## Phase 4 — Frontend device page (~1.25 days)

- [ ] 4.1 `services/deviceTripService.ts` + `hooks/useDeviceTripQueue.ts` (token header, stable
      `client_uuid`, queue/retry, `401` recovery).
- [ ] 4.2 `pages/ZZPDeviceTrips.tsx`: its own mobile form; prefill **From** from the context on every open
      and after each save; GPS on **To** only; i18n nl + en.
- [ ] 4.3 Route wiring: `'zzp-device'` in `appPages.tsx` + an early branch in `App.tsx` **before** the auth
      gate; unpaired state points at the B2 pairing panel.
- [ ] 4.4 Tests: prefill, GPS placement, queue/retry with a stable uuid, `401` drops the token, and the
      `ZZPTripQuick` regression (GPS To-only, previous-end prefill, presets).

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
