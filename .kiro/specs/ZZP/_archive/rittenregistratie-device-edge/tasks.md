# B4b — Paired-device trip edge: Tasks

**Estimate:** 3–4 days · **Plane:** Flask + MySQL + frontend · **No new AWS resource, no new workflow**
**Prerequisite:** B2 on `test` (merged) — this spec consumes its token service.

**Status (2026-12-27):** **Complete.** Phases 1–5 built and merged into `test` via
PRs #372/#373/#374/#376 (six checks green); Full Test Suite green on the code head `e8ecb07`
(run `48899727905`); **promoted to `main`** in the combined session-hardening promote (PR #378,
merge commit `4ff2fec1`) after the production DDL was applied in the window. Shape (requirements §12):
the paired phone uses **the Quick Trip screen itself** — the app's own URL (`/zzp/ritten/quick`) with a
device credential instead of a session (`/zzp/device` redirects; parity corrected in §Phase 4b).
**The production smoke ran 2026-12-27** (6.3) and **6.4 archived this spec** to
`ZZP/_archive/rittenregistratie-device-edge/` with `.config.kiro` `status: done`.

## Phase 0 — Decide (~0.25 day)

- [x] 0.1 **Shape decided 2026-12-11** (owner): the paired phone uses the **Quick Trip screen in device
      mode** — the existing quick-entry component with a device token instead of a session
      (requirements §12, design §4, Phase 4). No second form, no rebuilt app. *(URL updated 2026-12-12 by
      the parity correction: the phone opens the app's own `/zzp/ritten/quick`; `/zzp/device` redirects —
      see §Phase 4b.)*
- [x] 0.1b Done in Phase 5: the ADR `0011` wording (5.1) and the R11 AC 7/AC 9 amendment (5.2). The
      least-privilege MySQL user (`DB_DEVICE_USER`) is **not** in v1 — `design.md` DD5 records that the
      grant is the documented follow-up, which is what R6.4 permits.
- [x] 0.2 Release recorded: B4b joins the **single combined session-hardening `test → main`** (R10.2) —
      and **the promote waits for this spec** (R10.4, owner 2026-12-11): shipping the programme without B4b
      gives every driver A1's 60-minute logout with no login-free path.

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
      vehicle/trip data. **`tests/api/test_zzp_device_public_routes.py`, 11 tests, all green:** missing
      header / malformed / unknown-or-revoked-or-expired all return the **identical** body; scope denial;
      module gate; context shape with an exact key set (no extra vehicle/trip/money) and every tenant read
      scoped to the token's tenant; `no-store`; the app-rule drift guard; the first-trip fallback; the
      vehicle-gone `401`; **plus two that prove no log line ever contains the token** (`token_prefix` when
      a row exists, a SHA-256 fingerprint otherwise). Verified live too: the app boots,
      `/api/public/zzp/trips/context` is in the URL map, and a token-less request answers
      `401 {'code': 'DEVICE_TOKEN_INVALID'}`. Scoped run across the touched suites: **200 passed**; the
      auth-coverage guard passes **on its own** (3 tests). *Local trap, pre-existing:* combining the
      mocked-auth API files (`test_zzp_routes.py`, `test_zzp_device_tokens_routes.py`) with the guard in one
      process makes the guard report unrelated `zzp.*` invoice routes — it patches the auth decorators at
      import, so run the guard separately (CI does; Backend Gate green on #372). **Guard note:** the S2 T6
      route-auth-coverage guard rejected this route until it was justified in `PUBLIC_ENDPOINTS`
      (`tests/api/test_route_auth_coverage.py`) — the device token *is* its authentication (ADR 0011).
      Phase 3's create route needs the same entry.

## Phase 3 — Create edge (done 2026-12-11)

- [x] 3.1 `POST /api/public/zzp/trips`: body cap before parse, whitelist + protected keys, `client_uuid`
      validation, module gate, replay probe, `TripService.create_trip`, `source='device'`,
      `device_create` audit, `touch()`. **Written.** Order is the contract: cap (Content-Length *and*
      actual bytes, both before any parse) → whitelist (unknown/protected keys **refused**, never
      dropped) → UUIDv4 → replay probe → the app's own service → `touch()` (best effort) + one
      structured line. `administration`/`vehicle_id` are **injected from the token**, never read from the
      body. Also added the create route to the S2 T6 `PUBLIC_ENDPOINTS` allowlist.
- [x] 3.2 API tests: every row of the error matrix, `413` before parsing (parser spy), 200-duplicate vs
      201-first, warnings passthrough. **12 create tests** in `tests/api/test_zzp_device_public_routes.py`
      (23 in the file): narrow 201 payload + the service call's kwargs/args, warnings passthrough, replay
      `200 duplicate` with the same `trip_id` and no second write, the **lost-race** path (unique index →
      answer as a replay), protected/unknown keys, the **parser spy** proving the oversized body never
      reaches `json.loads`, every bad `client_uuid`, invalid JSON, `VALIDATION_FAILED` for plain and
      domain errors, scope denial writing nothing, and `touch()` being called.
- [x] 3.3 Property tests P1–P4. **`tests/unit/test_zzp_device_edge_properties.py`, 5 tests, green:**
      P1 a foreign tenant/vehicle in the body is refused; P2 replaying N times writes exactly one row and
      returns one `trip_id`; P3 unresolvable tokens and under-scoped tokens never write; P4 over-cap bodies
      never reach the parser. (P3's generator excludes CR/LF — HTTP itself refuses those as header values.)
- [x] 3.4 Integration test (self-skipping): pair via B2 → context → create → replay → revoke → `401`.
      **`tests/integration/test_zzp_device_trip_flow.py`, green against the local Docker MySQL:** real
      route + real services + real DB, scratch tenant, cleans up after itself; skips cleanly without a DB.
      **It found two real defects the mock suite could not see** — both fixed here:
      1. B2's mint issued only `["trips:create"]`, so the context read was `403` for a genuinely paired
         phone. Scopes are now `["trips:create", "context:read"]` (B2 requirements R1.4 explicitly
         allowed this; B2's spec + tests were updated with the change).
      2. The route did not pass the token's `vehicle_id`, and the app's own `validate_fields` requires it —
         every create was a `400`. The route now injects it from the token (R2.2), with a mock-level
         assertion so CI catches it without a database.

## Phase 4 — Frontend: Quick Trip in device mode (done 2026-12-11 · shape per requirements §12)

- [x] 4.1 `services/deviceTripService.ts` + `hooks/useDeviceTripQueue.ts` (token header, stable
      `client_uuid`, queue/retry, `401` recovery). **Done.** The service talks to `/api/public/zzp/*`
      with `X-Device-Token` and `skipAuth` (no session, and no Cognito refresh attempt on a 401), and
      maps failures to `DeviceUnpairedError` (drop the token) or `DeviceRequestError` (carrying the
      edge's `code` — retrying an invalid body is pointless). The queue keeps entries in
      `localStorage` (versioned key) **with their `client_uuid`**, survives a reload, exposes
      count + "send now", bumps `attempts` on a network failure, drops what the edge accepted
      (including a `200 duplicate`), and stops the flush on a 401. **19 tests** (8 + 11).
- [x] 4.2 `hooks/useDeviceMode.ts` + `pages/ZZPDeviceTrips.tsx` (the route shell): device mode is on only
      when a token is stored **and** there is no session; unpaired state points at the B2 pairing panel.
      The shell renders `ZZPTripQuick`, it does **not** ship a second form. **Done.** `useDeviceMode()`
      is a context read — `null` means the normal app, so device mode cannot leak into a session, and
      the route lives outside `AuthProvider` (no session by construction). The shell has four states
      (checking · unpaired → pairing pointer · error → retry · ready → the form) and owns
      `save`/`refreshContext`, so the page stays a form.
- [x] 4.3 `pages/ZZPTripQuick.tsx`: the **mode branch only** — in device mode the context/categories/create
      come from the device hooks, presets/corrections/import-export are hidden (no dead controls), and the
      queue chip ("send now") is shown; **logged-in behaviour is untouched**. Prefill **From** from the
      context on every open and after each save; GPS on **To** only; i18n nl + en. **Done.** Branches at
      the three data touchpoints (load · prefill · submit) plus render: the vehicle becomes a read-only
      line, presets and the app-only Klant field are not rendered in device mode, the queue chip appears
      when something is pending, the category/purpose lists come from the context (falling back to the
      app's), and the draft is skipped (the offline queue replaces it). New copy in `nl` **and** `en`.
- [x] 4.4 Route wiring: `'zzp-device'` in `appPages.tsx` + an early branch in `App.tsx` **before** the auth
      gate. **Done** — page id + `/zzp/device` in `urlPageMap`, and an early return in `App.tsx`
      alongside the `/apply` and landing-page branches.
- [x] 4.5 Tests: device mode on/off (token + no session), prefill, GPS placement, queue/retry with a
      stable uuid, `401` drops the token, and the **`ZZPTripQuick` regression kept green**. **Done — 74
      tests green across the affected files:** 11 for the device page (four shell states, context prefill,
      no presets/Klant, no GPS on open, the save payload without `client_name`, queue-on-network-failure,
      retry with the **same** uuid, drop-the-credential on a save 401), 19 for the device layer, and the
      **25-test `ZZPTripQuick` regression** (quick entry · GPS · draft) untouched and green, plus the B2
      pairing panel and the routing suite.
      **This suite caught a real bug:** the device branch set fresh array identities in an effect that can
      re-run per render, so **typing in device mode looped the renderer until the tab froze** — the app
      path only escaped it because its array identity happened to be stable. Fixed with idempotent
      functional updates (`setVehicles(current => …)`) and proven by the tests above.
      GPS *placement* stays covered by the shared component's own suite (device mode uses it unchanged);
      the device test asserts the prefill is context-derived and that no geocoding runs on open.
      `eslint`: 0 errors (warnings identical in kind to the sibling test files); `tsc` clean for the new
      files.

## Phase 4b — parity correction (owner, 2026-12-11)

The device page rendered the same *component* but a **reduced** screen: presets and the Klant field were
hidden behind a mode flag (my own spec text — R4.4/R5.9/§12 (3) — required that reduction). The owner
rejected it: *it must be the same code, not two similar versions.* Corrected as approved:

- [x] The page hides **no** field: presets, Klant and the vehicle selector render in both modes. What
      differs is the data — the edge now returns what the screen renders (`context.route_presets`,
      `context.vehicles`) and accepts the app's own body (`client_name`, a `vehicle_id` validated to the
      token's administration). One page, one URL: `/zzp/ritten/quick` (the app's own); `/zzp/device`
      redirects there. `ZZPDeviceTrips` (the second shell page) is gone; its states moved into the page
      (`DeviceTripGate`) beside the credential provider (`DeviceModeProvider`).
- [x] Tests: `ZZPTripQuick.device.test.tsx` asserts the **parity** (both modes expose the same controls)
      plus the states/queue/uuid rules; backend `test_zzp_device_public_routes.py` covers the context
      shape and `client_name`/`vehicle_id` acceptance **and** refusal; P1 restated (identity from the
      token; the vehicle only when the administration owns it).
- [x] Record corrected with the code: R4.4 + R5.9 + §12 (3), `design.md` §4 rows, ADR 0011 points 2/8,
      steering 22/30, and the nl+en user docs (which now describe what the screen actually does).

## Phase 5 — Governance and docs (~0.5 day)

- [x] 5.1 ADR `docs/decisions/0011-device-token-flask-public-edge.md` (filename avoids the
      `.gitignore` secret-hygiene rule `**/*credential*`; the ADR is titled *device credential*).
- [x] 5.2 `ZZP/rittenregistratie` R11 AC 7 / AC 9 amended (the **Quick Trip screen in device mode** is the
      mobile entry point; the app keeps the idle policy).
- [x] 5.3 Steering `22` (device-credential surface), `30`/`31` (public route family + per-process throttle).
- [x] 5.4 End-user docs nl + en: record a trip on the paired phone, offline behaviour, what a revoked
      device does to a queued entry.
- [x] 5.5 Runbook section: identify device trips (`source='device'`), revoke mid-shift, queued entries.

## Phase 6 — Delivery (steering `43`)

- [x] 6.1 PR into `test`; Backend Gate + CodeQL + GitGuardian green. **Done** — four PRs, all merged into
      `test` with the six checks green: #372 (Phases 1–5), #373 (frontend guard after the 800-line split),
      #374 (device-edge properties made hermetic), #376 (parity correction, §Phase 4b).
- [x] 6.2 Full Test Suite on `test` green. **Done** — run `48899727905` on the code head `e8ecb07`:
      Backend ✓ Frontend ✓ SAM ✓ Backend lint ✓ (earlier runs on the same line, `48891200892` and
      `48894132574`, also green). Both defects the FTS caught were fixed in-window: the B2 GPS source
      guard broken by the page split (#373) and the process-wide limiter poisoning the properties (#374).
- [x] 6.3 **No own promote**: joins the single combined session-hardening `test → main` with A1/A2-client
      and B2; production migration + smoke (pair → context → create → replay → revoke → 401). **Promoted** —
      PR #378 (`test → main`), merge commit `4ff2fec1`, merged 2026-12-12T00:04:38Z; owner approval and the
      gate evidence are recorded on that PR. Production DDL ran **before** the merge
      (`railway-db.sh` → `apply_zzp_device_tokens_migration.py`: table created, both indexes present;
      `apply_zzp_trip_device_columns_migration.py`: `uq_trip_client_uuid` added, audit ENUM now
      `[created, updated, cancelled, device_create]`, `source` default `app`, 188 existing rows untouched).
      **Production smoke RAN 2026-12-27** (procedure: `docs/runbooks/zzp-device-tokens.md` §6
      *Post-promote smoke*) against `https://invigorating-celebration-production.up.railway.app`, tenant
      `kimgeers`, on a scratch vehicle `SMOKE-01` so the owner's phone pairing on vehicle 1 (row 2,
      `zzpd_v1_jnqxlkm9`) stayed active — minting retires a vehicle's incumbent token. Results:
      context `200` + `Cache-Control: no-store`; create `201` (`trip_id 197`, 12 km, no warnings);
      replay of the identical body `200` with `"duplicate": true` and the **same** `trip_id`; revoke
      through `DeviceTokenService.revoke`; the next create **and** the context read then answered the
      identical `401 {"success": false, "error": "Device token is invalid", "code":
      "DEVICE_TOKEN_INVALID"}`, byte-for-byte equal to a garbage token's answer. DB side confirmed
      `source='device'`, `created_by='device:smoke-b4b'`, one `zzp_trip_audit` row with action
      `device_create`, and `last_used_at` set. The smoke rows (trip 197, its audit row, the smoke token
      `zzpd_v1_dyi231jv` and the scratch vehicle) were deleted afterwards — `kimgeers` is back at 181
      trips / 0 device trips / 1 vehicle / the two original device rows. The *pair* and *revoke* steps
      used the real `DeviceTokenService` (not the HTTP routes, which need a user session): the pairing
      **route** is already evidenced in production by the owner's own pairing of 2026-12-23 (row 2,
      created after PR #385 shipped), and both routes have their own regression tests.
- [x] 6.4 After that promote ships: mark this spec `Complete`, archive under `ZZP/_archive/`,
      `.config.kiro` `status: done`, update the ZZP README and session-hardening §B.0/§B.2. **Done
      (2026-12-27)** — moved to `.kiro/specs/ZZP/_archive/rittenregistratie-device-edge/`,
      `.config.kiro` `status: done`, ZZP README row marked `Complete (done)`, session-hardening §B.0/§B.2
      updated, and every inbound reference to the spec path repointed at `_archive/`.

## Gates per phase

| Gate | Command |
| --- | --- |
| Backend scoped | `python -m backend.scripts.test_maintenance.scoped_runner backend/src/routes/zzp_device_public_routes.py` |
| Frontend | `cd frontend && npm run test:run -- <paths>` · `npx eslint <files>` · `npx tsc --noEmit` |
| Migration (local) | `cd backend && .venv/bin/python scripts/database/apply_zzp_trip_device_columns_migration.py` |
| Migration (production) | `backend/scripts/railway-db.sh backend/.venv/bin/python scripts/database/apply_<name>_migration.py` — command mode; `-f` is for `.sql` files only (a `.py` path is piped as SQL and fails). The wrapper's `DB_*` exports win over `backend/.env`, and the scripts are idempotent, so re-running is a no-op. |
| Never | do not run the full backend suite locally (steering `34`) |
