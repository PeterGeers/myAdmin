## Two follow‑ups worth noting

- __`/api/admin/users` and `/api/admin/groups`__ still have the identical explicit‑OPTIONS bug (`OPTIONS /api/admin/users → 401`), so those SysAdmin screens would show the same “Load failed” on the phone. Same one‑line fix — I can do it as a scoped PR on your go‑ahead.
- The B4b production smoke with a real pairing is still the open spec item: pair → context → create → replay (200 duplicate) → revoke → identical 401. Your pairing test above effectively starts it.

Local repo: back on `test` at `625711ec`, pre‑existing uncommitted edits untouched throughout.

## Status (2026‑12‑27)

- **Done — `/api/admin/*` preflight** (scoped fix, same shape as #384): `@admin_bp.route("/users"|"/groups",
  methods=["GET"])` — `OPTIONS` dropped from both routes and the now‑dead in‑view
  `if request.method == "OPTIONS"` branches removed, so Flask answers the preflight itself with 200 and
  `@cognito_required` applies to `GET` only. Regression tests
  `TestAdminCorsPreflight::test_list_route_preflight_returns_200_and_allows_headers` in
  `backend/tests/api/test_admin_routes.py` drive the real `src.app` preflight for both paths and assert
  200 + `Access-Control-Allow-Origin`/`-Credentials`/`-Methods`/`-Headers`; they fail (403 under test
  mocks, 401 in production) before the change. No other backend route has this pattern with an auth
  decorator on the view: the `/api/upload`, `/api/str/upload`, `/api/str/import-payout` and
  `/api/signup*` wrappers answer `OPTIONS` in an **undecorated** wrapper (they delegate to a decorated
  inner view), so their preflight already works.
- **Done (2026‑12‑27) — B4b production smoke ran** (spec B4b task 6.3), so **task 6.4 archived the spec**:
  `.kiro/specs/ZZP/_archive/rittenregistratie-device-edge/` with `.config.kiro` `status: done`, ZZP README
  row `Complete (done)`, session‑hardening §B.0/§B.2 updated, every inbound spec‑path reference repointed
  at `_archive/`. The run itself (procedure: `docs/runbooks/zzp-device-tokens.md` §6 *Post‑promote smoke*),
  against `https://invigorating-celebration-production.up.railway.app`, tenant `kimgeers`, on a **scratch
  vehicle `SMOKE-01`** so the owner's own phone pairing (row 2, `zzpd_v1_jnqxlkm9`) stayed active — minting
  retires a vehicle's incumbent token:
  - context `200`, `Cache-Control: no-store`, `last_end_odometer` = the scratch vehicle's reading;
  - create `201` (`trip_id 197`, 12 km, no warnings); replay of the identical body `200` with
    `"duplicate": true` and the **same** `trip_id`; DB showed `source='device'`,
    `created_by='device:smoke-b4b'`, one `zzp_trip_audit` row `device_create`, `last_used_at` set;
  - revoke, then both the create **and** the context read answered
    `401 {"success": false, "error": "Device token is invalid", "code": "DEVICE_TOKEN_INVALID"}`,
    byte‑identical to a garbage token's answer;
  - all smoke rows (trip 197, its audit row, token `zzpd_v1_dyi231jv`, scratch vehicle) deleted afterwards
    — `kimgeers` is back at 181 trips / 0 device trips / 1 vehicle / the two original device rows.
  Caveat recorded in 6.3: the *pair* and *revoke* steps used the real `DeviceTokenService` rather than the
  HTTP routes (those need a user session). The pairing **route** is already evidenced in production by the
  owner's pairing of 2026‑12‑23 (row 2, created after #385 shipped).
