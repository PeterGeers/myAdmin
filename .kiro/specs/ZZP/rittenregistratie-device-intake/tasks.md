# Paired-Device Trip Intake — Tasks

**Status:** Draft · requirements + design written, **Phase 0 needs owner sign-off before code**
**Estimate:** 1–2 weeks (one senior dev) · **Plane:** Flask + MySQL + frontend · **No new AWS resource**

Order rule: **data → token service → public edge → frontend → admin UI → docs → release.** Each phase
ships with its tests (steering `33`/`34`); nothing is "backend first, UI later" (steering `40`).

---

## Phase 0 — Decisions and governance (~0.5 day)

- [ ] 0.1 Owner signs off §16 of `requirements.md` (O1–O6). Defaults are pre-filled as *recommended*;
      a change is far cheaper now than after Phase 3.
- [ ] 0.2 Write `docs/decisions/0011-device-credential-flask-public-edge.md` (outline: `design.md` §9.1).
- [ ] 0.3 Amend `ZZP/rittenregistratie/requirements.md` R11 AC 7 / AC 9 (device page + idle policy kept).
- [ ] 0.4 Steering: `22-authentication.md` gains the device-credential surface; `30`/`31` reference
      `/api/public/zzp/*`; record the per-process throttle reality in `31`.
- [ ] 0.5 Mark session-hardening §B.2 as **spec started** and link this folder.

## Phase 1 — Data model (~1 day)

- [ ] 1.1 `backend/scripts/database/apply_zzp_device_tokens_migration.py`: probe + create
      `zzp_device_tokens`, add `zzp_trips.client_uuid` / `zzp_trips.source`, add `uq_trip_client_uuid`.
      Idempotent, prints a summary, no data rewrite.
- [ ] 1.2 `SCHEMA_CHANGES.md` entry (DDL + rollback) and the reverse statements.
- [ ] 1.3 Apply on TEST via `backend/scripts/railway-db.sh`; verify with `SHOW CREATE TABLE`.
- [ ] 1.4 Least-privilege MySQL user (`DB_DEVICE_USER`) + `GRANT` script + docs note.

## Phase 2 — Token service (~1.5 days)

- [ ] 2.1 `backend/src/services/zzp_device_token_service.py`: `mint(administration, vehicle_id, label,
      created_by) -> (plaintext, row)`, `verify(token) -> context | None`, `revoke`, `list_devices`.
      Format `secrets.token_urlsafe(32)` → `zzpd_v1_<43>`; sha256 hex; the plaintext is returned once and
      never persisted (self-pairing, R2).
- [ ] 2.2 Unit tests `test_zzp_device_token_service.py` (R1: hashing, scopes, expiry, revocation;
      R2.4: re-pair revokes the previous token; no pending state).
- [ ] 2.3 Properties P4 + P6 in `test_zzp_device_intake_properties.py`.

## Phase 3 — Public edge (~2 days)

- [ ] 3.1 `backend/src/routes/zzp_device_public_routes.py`: `GET /api/public/zzp/trips/context`,
      `POST /api/public/zzp/trips`; register the blueprint in `app.py`; `@limiter.limit` with the
      `design.md` §10 values. (No public pairing route — minting is authenticated, Phase 4.)
- [ ] 3.2 Token decorator `device_token_required(scope)` in the same module — fail-closed, no oracle.
- [ ] 3.3 Payload cap before JSON parse (`DEVICE_MAX_BODY_BYTES`); `Cache-Control: no-store`.
- [ ] 3.4 Extend `TripCrudService.create_trip` with `client_uuid` / `source` (optional, default
      `NULL` / `'app'`), the replay probe and the `device_create` audit action; the authenticated route
      keeps its current call unchanged.
- [ ] 3.5 CORS: add `X-Device-Token` to the `/api/public/*` resource `allow_headers` only.
- [ ] 3.6 API tests `test_zzp_device_public_routes.py` (every error status, protected keys, body cap,
      scope denial, module-gating 403, indistinguishability of the 401s).
- [ ] 3.7 Properties P1, P2, P3, P5.
- [ ] 3.8 Integration test (self-skipping) `test_zzp_device_intake_flow.py`.

## Phase 4 — Authenticated management (~1 day)

- [ ] 4.1 `POST /api/zzp/device-tokens` (mints + returns the plaintext **once** — the self-pairing call),
      `GET /api/zzp/device-tokens`, `DELETE /api/zzp/device-tokens/<id>`, all behind
      `@cognito_required(["zzp_crud"])` + `@tenant_required()` + `@module_required("ZZP")`;
      `max_devices` check + per-user mint rate limit.
- [ ] 4.2 API tests `test_zzp_device_manage_routes.py` (permissions, module gate, idempotent revoke,
      mint returns the token once and only a hash is stored, re-pair revokes the old id).

## Phase 5 — Frontend device page (~2.5 days)

- [ ] 5.0 **Regression guard first:** a test on `pages/ZZPTripQuick.tsx` asserting the GPS button, the
      previous-end prefill (address + odometer, vehicle `start_odometer` fallback) and the preset cards
      still render. `ZZPTripQuick` is **not modified** by this spec (requirements §0.4, R5.12) — if a
      change to it ever looks necessary, stop and re-scope instead.
- [ ] 5.1 `pages/ZZPDeviceTrips.tsx`: its **own** form (no extraction from `ZZPTripQuick`), reusing only
      `types/zzpTrips.ts`, the existing GPS reverse-geocode helper (**To field only**), and the
      previous-end prefill rule fed by the context endpoint (`last_end_address`, `last_end_odometer`,
      `vehicle.start_odometer`). Prefill runs on **every open** and again after each successful save
      (R5.9/R5.10).
- [ ] 5.2 `services/deviceTripService.ts` + `hooks/useDeviceTripQueue.ts` (token storage, queue with a
      stable `client_uuid`, retry, `401` handling).
- [ ] 5.3 Route wiring: `'zzp-device'` in `appPages.tsx`, early branch in `App.tsx` **before** the auth
      gate, i18n keys nl + en.
- [ ] 5.4 Tests: queue/retry, pairing states, `401` recovery, prefill (previous end / no-trips
      fallback), GPS button present on **To only** and absent on From, next entry prefilled after a save
      (steering `33`: mock at the service boundary, no network).
- [ ] 5.5 Mobile pass: 44 px targets, single screen, dark-theme contrast (`sx={{ color: … }}` for
      ghost/outline buttons — steering `32` standing trap).
- [ ] 5.6 Confirm the authenticated quick entry is visually and behaviourally unchanged in the browser
      (GPS, prefill, presets, draft) and record it as the QA row for this phase.

## Phase 6 — Admin UI (~1.5 days)

- [ ] 6.1 `components/DeviceLinkCard.tsx` on the quick-entry page: vehicle + label → **"Dit apparaat
      zonder login gebruiken"** → mint → store the token → confirm (device, vehicle, expiry, where to
      revoke) + **"koppeling opheffen"**. No QR, no code (R2.1–R2.4, R2.9).
- [ ] 6.2 "Gekoppelde apparaten" list with revoke + confirmation dialog (steering `32`).
- [ ] 6.3 `ZZPTrips` badge for `source='device'` (R6.5) + i18n.
- [ ] 6.4 Tests for the modal, the list and the revoke flow.

## Phase 7 — Documentation (~1 day)

- [ ] 7.1 End-user manual (nl + en): pair a phone, record a trip, what the phone can and cannot do,
      revoke, lost phone, and what happens when a device is revoked mid-trip (the queue keeps the
      entry, sends fail with 401).
- [ ] 7.2 FAQ + troubleshooting rows; correct the R11 wording in the ZZP docs pages.
- [ ] 7.3 Runbook: revoke a device, find trips from a device, token-leak response (R10.3).

## Phase 8 — CI/CD and release (~0.5 day, steering `43`)

- [ ] 8.1 No new workflow: confirm the route enters `pr-gate.yml` (Backend Gate) and the FTS backend job,
      and the frontend page enters the FTS frontend job.
- [ ] 8.2 Migration runs on TEST before the `test` deploy is verified; the production migration runs in
      the promote window, never ad hoc.
- [ ] 8.3 Full Test Suite dispatched on `test` (`scope=all`) and green.
- [ ] 8.4 `test → main` promote PR (owner approval); production migration + smoke: pair, create, replay,
      revoke.
- [ ] 8.5 Mark this spec `Complete`, archive to `ZZP/_archive/`, set `.config.kiro` `status: done`,
      update the ZZP area README and session-hardening §B.2 / §B.0.

---

## Validation gates (per phase, before the next one starts)

| Gate | Command |
| --- | --- |
| Backend scoped | `python -m backend.scripts.test_maintenance.scoped_runner backend/src/routes/zzp_device_public_routes.py` |
| Backend lint | activate `.venv` → `ruff check backend/src tests` (blocking on `sam/**`; report-only elsewhere) |
| Frontend | `cd frontend && npm run test:run -- <paths>` · `npx eslint <files>` · `npx tsc --noEmit` |
| Docs | `cd docs && mkdocs build --site-dir /tmp/mkdocs-site` |
| Never | do not run the full backend suite locally (steering `34`) |