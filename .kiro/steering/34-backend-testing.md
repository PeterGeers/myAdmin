---
inclusion: fileMatch
fileMatchPattern: "**/test_*.py"
---

# Testing Standards (backend, both planes)

> pytest standards for BOTH planes (Flask `backend/tests` + SAM `sam/tests`). The Isolation Layer and
> the Test Maintenance Framework are Flask-plane tooling; the SAM plane runs `sam/pytest.ini` with
> its own fixtures (`35-sam-module-architecture-sam.md`). Frontend → `33-frontend-testing.md`.

## Markers

Tests are auto-marked by directory; explicit markers: `unit` (fast, isolated), `integration`
(DB/FS/services), `api` (running app + auth), `e2e` (full stack), `slow` (>10s).

## Test naming

`test_{function}_{scenario}_{expected}`; file names name the BEHAVIOUR or the module — **never a
rollout ordinal** (`phase1`, `step2`, `task7`, `_v2`, `_old`): an ordinal encodes ship order, rots with
the roadmap, and hides what a red test is about. Name by domain (`test_zzp_debtor_routes.py`,
`test_multitenant_isolation.py`). Same rule for a frontend `describe(...)` title. Phase-named files
were swept on 2026-12-01; a new ordinal-named file is a review finding, not a style preference.

## Directory structure (markers auto-applied)

`tests/unit/`, `tests/unit/test_maintenance/`, `tests/integration/`, `tests/api/`, `tests/e2e/`.
Module-plane tests live in `sam/tests/` and run via `sam/pytest.ini` (`12-project-structure.md`).

## Test Isolation Layer (Flask/MySQL plane)

Unit tests are protected automatically — no opt-in. `tests/unit/conftest.py` carries an `autouse`
fixture that patches `mysql.connector.connect` to raise, so an accidental real connection fails
immediately. Use the required fixtures, never ad-hoc mocks:

| Fixture | Mocks | Key methods |
| --- | --- | --- |
| `mock_db` | `database.DatabaseManager` | `execute_query`, `execute_batch_queries`, `transaction`, `get_cursor` |
| `mock_env` | `os.environ` via `patch.dict` | all standard env vars |
| `mock_cognito` | `auth.cognito_utils.boto3.client` | `admin_get_user` + test attributes |
| `mock_google_drive` | `google_drive_service.build` | `files().list()`, `files().get()` |

Usage: set `mock_db.execute_query.return_value = [{"id": 1}]`, call the service, assert the result.
Legacy fixtures still in `tests/conftest.py`: `mock_database`, `test_environment` /
`production_environment`, `sample_transaction_data` / `sample_str_data` / `sample_csv_content`,
`temp_dir` / `temp_file`.

## Anti-patterns (enforced by the compliance checker)

No direct `mysql.connector` imports (use `mock_db`); no real-DB `os.environ` reads without
`patch.dict` (use `mock_env`); no `DatabaseManager(test_mode=True)` without mocking; no
`load_dotenv()` in test files; no `sys.path` manipulation (conftest handles it). Rules:
`backend/tests/test-compliance-rules.json` (required / recommended / forbidden).

## Split-child coverage (test-exempt-via-parent)

A file extracted from a larger module is NOT a missing-test finding only if its parent's suite
exercises it. **Importing is not covering** — the parent's tests must reach the child's branches; a
split that creates a new seam (provider, unconditional path, private helper with a failure branch)
adds its test in the SAME change; **verify with coverage, not grep** (zero-miss is the bar). Failing
that bar is a finding, not an exemption — extend the parent's suite or give the child its own. (`35`
rule 7 states the same for the SAM plane; source: code-quality 2026-12-01 task 17 — ~38 private SAM
children, raw gap count 17 → 44.)

## Coverage / what to test

Target 80% for new code (`pytest --cov=src tests/`). Test service-layer business logic, validation +
edge cases, error paths, and tenant isolation (queries carry the tenant key). Do NOT test route
wiring (API tests cover it), third-party internals, or trivial getters/setters.

## Local runs are scoped; the full suite is CI's job

A laptop does NOT run the full suite — `tests/unit` is **8,219 tests** with 33 `slow`-marked ones, and
one property file alone takes 223 s. Run the CHANGE's tests (Scoped Runner, or the affected files
directly); when the whole tree is genuinely wanted, `pytest tests/unit -n auto -m "not slow"` drops the
>10 s tier and parallelizes. The AUTHORITATIVE full runs are CI's — the nightly Full Test Suite (daily
on `main`, plus dispatch on `test`); `pr-gate.yml` deliberately runs no `tests/unit` (`43`, `#commands`).

## Test Maintenance Framework (Flask/MySQL + frontend; + plane-safe Scoped Runner)

`backend/scripts/test_maintenance/` provides test-health analysis (Scanner, Scoped Runner, Dependency
Mapper, compliance/mock/drift detectors, Frontend Scanner, Flaky Quarantine, Report Generator); the
Scoped Runner also executes `sam/tests` in its own child. Commands → `#commands` (Test Maintenance Tools).

**Scoped Runner** — map anchored at the repo root (`--build-map`, or any `scanner --baseline`); a
changed *test* file runs itself, a *source* change without a map is **refused** (never expanded); one
child per plane (FLASK/SAM); exit `0` passed / `1` tests failed / `2` tooling / `3` refused. Rules:
`Common/Frameworks/test-maintenance-framework/_archive/scoped-runner-plane-safe-selection/`.

Reports land in `backend/tests/reports/` (timestamped; trends vs the previous report).
`backend/tests/test-classification-registry.json` tracks status/triage: a failing test needs a
`triage_decision`, and >14 days unfixed is flagged stale. Full spec:
`.kiro/specs/Common/Frameworks/test-maintenance-framework/design.md`.

## Keep tests in sync with product code

A behavior change in a route/service MUST update its allocated test(s) in the SAME change — the full
rule (finding the paired test, fixtures under `backend/tests/fixtures/`, never weakening assertions,
surfacing contradicting tests) lives in `30-backend-api-flask-mysql.md` → "Change-With-Tests
Contract". Stale tests are the top recurring Full Test Suite failure.
