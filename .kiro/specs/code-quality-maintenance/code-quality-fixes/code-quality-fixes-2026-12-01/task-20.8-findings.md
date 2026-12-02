# Task 20.8 — `tests/api` sweep findings & the nightly-gate work (2026-12-02)

Code-quality-fixes-2026-12-01, sub-task **20.8** ("put these surfaces into the
nightly gate"). This file is the legible record of the whole-directory sweep the
task asked for: what was found, what was fixed, what remains, and the two CI
surfaces. Everything here is working-tree, uncommitted.

## Why 20.8 exists

`backend/tests/api` (92 files) and `backend/tests/integration` had **never run
in CI**: `full-test-suite.yml`'s backend job only ran `tests/unit/`. That blind
spot is how the drift tasks 20.1–20.7 triaged accumulated unseen — and it bit us
again this cycle (20.1's app-fixture regression was invisible until the suite was
revived). The fix is to RUN these surfaces nightly and, once green, make them
required.

## The sweep (file-by-file, `timeout 150 pytest <file>`)

Run: `.agent-output/task20/api-sweep/summary.txt` (92 files, ~5s/file).

- **No infinite HANG was reproduced** in `tests/api`: every file completed well
  inside the per-file timeout (no `rc=124`). The hang risk lives in
  `tests/integration`, which asserts against a real MySQL — a black-holed host
  blocks `DatabaseManager()` on connect. That is what the **bounded DB guard**
  (below) defends against.
- Baseline at sweep time: **~25 files red**, ~200 failing/erroring cases. The
  failure set is dominated by **five drift classes**, not by product bugs:

  | Class | Symptom | Root cause | Fixed by |
  | --- | --- | --- | --- |
  | A. DB-backed role resolution | `RoleDivergenceError` at `@cognito_required` | `auth.role_cache.get_tenant_roles` hits MySQL | **central** conftest fixture |
  | B. module/function guard | 403 "Module 'X' is not active" | `services.module_registry.has_module` / `TenantFunctionService` hit MySQL | **central** conftest fixture |
  | C. stale patch targets | `AttributeError: ... does not have the attribute 'X'` | symbol moved (e.g. `get_current_tenant`, `DuplicateChecker`, `reporting_routes.aangifte_ib_*`) | per-file |
  | D. contract drift | `KeyError: 'success'`, wrong blueprint (404), source-string asserts | route envelope / module layout changed | per-file |
  | E. app-level middleware | 400 "Invalid request headers" | `SecurityAudit` rejects header-less POSTs | **central** conftest fixture |

## Landed (working tree, uncommitted)

**Central (one fixture, `backend/tests/api/conftest.py`)** — pins the DB-backed
role / module / function-toggle lookups AND neutralises the SecurityAudit header
middleware for the whole API tree, so each test exercises the ROUTE, not the
infra. Deliberately EXCLUDES the wildcard roles (SysAdmin/Administrators/
System_CRUD) so negative permission cases still 403.

**Per-file:** `test_bnb_routes_tenant` (43 pass), `test_str_channel_routes_tenant`
(6), `test_mutaties_table_tenant`, `test_reporting_routes_tenant` (register
`financial_reporting_bp` too), `test_asset_routes` (patch targets + multi-tenant
token), `test_admin_surfaces_routes` (cursor kwargs), `test_product_routes` /
`test_contact_routes` (`success`-key drift), the four `test_aangifte_ib_*`
(imports moved to `routes/aangifte_ib_routes`), `test_route_auth_coverage`
(`/api/environment` is a justified public route).

**Bounded DB guard:** extracted task 20.7's inline probe to
`backend/tests/db_availability.py` and a `db_available` fixture in
`backend/tests/integration/conftest.py`; `test_multitenant_isolation.py` now uses
it (verified: **1 skipped in 0.41s** with no DB).

**CI:** `full-test-suite.yml` backend job now runs `tests/api/` and
`tests/integration/` — currently **report-only** (`continue-on-error`) with an
in-file flip-note.

## Remaining (the backlog, still red)

Deferred — each needs a focused per-file pass (they are deep mock-contract
rewrites, not one-liners):

- `test_cache_routes.py` (22) — routes read `get_cursor_only()` / a service whose
  attributes the mocks don't set → `MagicMock is not JSON serializable`.
- `test_str_routes.py` (14) — same mock-contract drift + `uploads/` is
  root-owned on this box (`PermissionError`, environment).
- `test_str_invoice_routes_tenant.py` (7) — 401 because JWT verification is
  ENABLED locally (real `COGNITO_*` from `.env`); a clean env (CI) falls back to
  base64. Needs a deterministic verifier seam.
- `test_signup_routes.py` (20) — patches `services.signup_service.mysql.connector`
  (gone); the service now uses `DatabaseManager().transaction()`.
- `test_duplicate_api.py` (~13) — patches `app.DuplicateChecker` /
  `tenant_admin_routes.get_current_tenant` (both moved).
- `test_template_management_api.py` (~23) + `test_tenant_admin_template_api_integration.py`
  + `test_tenant_admin_template_preview.py` — patch `tenant_admin_routes.get_current_tenant` (gone).
- `test_str_error_handling.py` (4) — no auth mocking (bare app, 401).
- `test_str_limit_param.py` (1) — asserts `> 20` real bookings; needs the DB guard.
- `test_api_alignment.py` — a live-server script with no `test_` functions
  (pytest collects 0 → `rc=5`); rename out of `test_*.py` or add a module-level skip.
- `test_tenant_admin_storage.py` (3) — pre-existing boto3/S3-behind-mock
  failures, re-confirmed on HEAD (environment, per task 11).

## KEY BLOCKER for "`pytest tests/api -q` → 0 failed"

The suite is **NOT isolated**: many files pass ALONE but fail when run in ONE
process with others, because a global JWT verifier / pool-registry cache is
initialised by whichever file first touches real `COGNITO_*` (loaded from `.env`
on a dev box). Proof: `test_reporting_routes.py` → **21 passed alone**, 12 × 401
in a combined run. Clearing this needs a `tests/api` autouse fixture that resets
the verifier/pool cache between tests (and/or forbids `.env` in tests — steering
34). Until then a one-process `-q` run can be red even with every file green in
isolation. In a clean CI env (no `.env`) the pollution should not fire — but that
must be confirmed on the runner.

## Gate status

- Workflow: **done** (report-only).
- Rulesets (`release-main.json` / `release-test.json`): **unchanged** — flipping
  red checks to required would block every PR to `main`/`test`. Flip (and re-run
  `scripts/apply_branch_rulesets.sh`, owner-run) only once `pytest tests/api -q`
  and `pytest tests/integration -q` are green.

