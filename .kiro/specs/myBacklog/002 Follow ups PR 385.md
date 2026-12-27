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
- **Open, owner‑run — B4b production smoke** (spec B4b task 6.3 → blocks 6.4 archive): needs a real
  pairing in production, so it cannot be done from the repo. The exact procedure (pair → context →
  create → replay → revoke → identical 401, with the calls and the DB checks) is now written down in
  `docs/runbooks/zzp-device-tokens.md` §6 *Post-promote smoke*. Evidence gathered locally: the same
  sequence passes against the local Docker MySQL (`tests/integration/test_zzp_device_trip_flow.py`:
  pair → context → create → replay `200 duplicate` → revoke → identical `401`), so the only unproven
  part is the production pairing itself.
