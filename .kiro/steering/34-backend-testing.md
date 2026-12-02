---
inclusion: fileMatch
fileMatchPattern: "**/test_*.py"
---

# Testing Standards (backend, both planes)

> **Scope: pytest standards for the whole backend — both planes.** Markers, naming,
> what-to-test, and coverage apply to Flask/MySQL tests (`backend/tests`) and SAM tests
> (`sam/tests`) alike. Two subsections are plane-specific and labelled inline: the
> **Test Isolation Layer** (MySQL fixtures) and the **Test Maintenance Framework** are
> **Flask/MySQL-plane** tooling; the SAM plane runs its own pytest via `sam/pytest.ini`
> with its own fixtures (see `35-sam-module-architecture-sam.md` / `sam/tests`). Frontend
> testing is separate: `33-frontend-testing.md`.

## Backend (pytest) — shared

Applies to both planes.

### Markers

Tests are auto-marked by directory, but you can also add explicit markers:

- `@pytest.mark.unit` — fast, isolated, no external dependencies
- `@pytest.mark.integration` — database, file system, external services
- `@pytest.mark.api` — requires a running app with authentication
- `@pytest.mark.e2e` — full stack testing
- `@pytest.mark.slow` — tests that take > 10 seconds

### Test Naming

Format: `test_{function}_{scenario}_{expected}` — e.g.:

```python
def test_process_transaction_valid_csv_returns_success():
def test_process_transaction_missing_iban_raises_error():
def test_check_duplicate_existing_record_returns_true():
```

**File names name the BEHAVIOUR or the module under test — never a rollout ordinal.**
No `phase1` / `phase12` / `step2` / `task7` / `_v2` / `_old` / `_new` in a test filename: an
ordinal encodes the order a feature happened to ship, which is meaningless to the next reader and
rots the moment the roadmap moves. It also hides what a failure is about (a red
`test_zzp_phase4_routes.py` tells you nothing; `test_zzp_debtor_routes.py` tells you the domain) and
invites the gaps this repo actually accumulated (`phase1/3/4/5/12/13` — with no 2 or 6-11).
Name by domain, e.g. `test_zzp_field_config_routes.py`, `test_zzp_debtor_routes.py`,
`test_multitenant_isolation.py`, `test_branding_renderer.py`. Same rule for the `describe(...)`
title inside a frontend suite (`32-frontend-ui.md` / `33-frontend-testing.md`). Historical phase
names were swept on 2026-12-01 (code-quality-fixes task “zzp-phase naming”); a new
ordinal-named file is a review finding, not a style preference.

### Directory Structure

Place tests in the matching directory — markers are auto-applied:

- `tests/unit/` — unit tests
- `tests/unit/test_maintenance/` — test maintenance framework tests (382 tests)
- `tests/integration/` — integration tests
- `tests/api/` — API endpoint tests
- `tests/e2e/` — end-to-end tests

(Module-plane tests live under `sam/tests/` and run via `sam/pytest.ini` — see
`12-project-structure.md`.)

### Test Isolation Layer (Flask / MySQL plane)

> Flask/MySQL-plane only — these fixtures mock `DatabaseManager` / MySQL. SAM tests use
> their own fixtures under `sam/tests`.

Unit tests are protected by an isolation layer that prevents accidental real connections. This is enforced automatically — no opt-in required.

**Connection guard** (`tests/unit/conftest.py`): An `autouse` fixture patches `mysql.connector.connect` to raise `RuntimeError`. Any unit test that accidentally tries a real DB connection fails immediately.

**Required fixtures** — use these instead of creating ad-hoc mocks:

| Fixture             | What it mocks                     | Key methods                                                           |
| ------------------- | --------------------------------- | --------------------------------------------------------------------- |
| `mock_db`           | `database.DatabaseManager`        | `execute_query`, `execute_batch_queries`, `transaction`, `get_cursor` |
| `mock_env`          | `os.environ` via `patch.dict`     | All standard env vars (DB*HOST, COGNITO*\*, etc.)                     |
| `mock_cognito`      | `auth.cognito_utils.boto3.client` | `admin_get_user` with test user attributes                            |
| `mock_google_drive` | `google_drive_service.build`      | `files().list()`, `files().get()`                                     |

**Usage example:**

```python
def test_my_service(mock_db, mock_env):
    mock_db.execute_query.return_value = [{"id": 1, "name": "test"}]
    result = my_service.get_items()
    assert len(result) == 1
```

**Legacy fixtures** (still available in `tests/conftest.py`):

- `mock_database` — older mocked MySQL connection + cursor
- `test_environment` / `production_environment` — sets TEST_MODE
- `sample_transaction_data`, `sample_str_data`, `sample_csv_content`
- `temp_dir` / `temp_file` — temporary filesystem

### Anti-Patterns (enforced by compliance checker)

- **No direct `mysql.connector` imports** in unit tests — use `mock_db`
- **No `os.environ` access** to real DB names without `patch.dict` — use `mock_env`
- **No `DatabaseManager(test_mode=True)`** without mocking — use `mock_db`
- **No `load_dotenv()`** in test files — hardcode test values or use `mock_env`
- **No `sys.path` manipulation** in test files — conftest handles it

### Compliance Rules

Rules are defined in `backend/tests/test-compliance-rules.json` and checked by the compliance checker. Categories: `required`, `recommended`, `forbidden`.

### Split-child coverage (test-exempt-via-parent)

A file extracted from a larger module is **not** a new missing-test finding IF — and only if —
its parent's suite actually exercises it. The rule:

- **importing is not covering.** A child module imported by the parent is a gap unless the
  parent's tests reach the child's branches. "It is tested through the parent" is a claim that
  must be true of the SUITE, not of the import graph.
- **a split drags its tests along.** When a split moves a branch behind a new seam (a new
  provider, a new unconditional code path, a new private helper with its own failure branch),
  add the test in the SAME change — a structural move needs no test change, but a move that
  creates a new reachable path does.
- **verify the claim with coverage, not with grep.** Run the parent's suite with coverage and
  look at the child's lines. Zero-miss is the bar for a split child with no dedicated suite.
- A split child that fails this bar is a **finding**, not an exemption: either extend the
  parent's suite or give the child its own.

Source: `.kiro/specs/code-quality-maintenance/code-quality-fixes/code-quality-fixes-2026-12-01/`
task 17 — last cycle's splits added ~38 `_`-private SAM children and the raw missing-test count
rose 17 → 44. Steering `35-sam-module-architecture-sam.md` non-negotiable rule 7 states the same
rule on the SAM plane.

### Coverage

- Target: 80% for new code
- Run: `pytest --cov=src tests/`
- Focus on business logic in services, not boilerplate routes

### What to Test

- Service layer business logic
- Data validation and edge cases
- Error handling paths
- Tenant isolation (verify queries include tenant_id)

### What NOT to Test

- Route/handler wiring (covered by API tests)
- Third-party library internals
- Simple getters/setters

## Test Maintenance Framework (Flask / MySQL plane + frontend)

> This framework scans `backend/tests` and the React frontend. It is **not** wired to
> `sam/tests`; the SAM plane runs its suite directly via `sam/pytest.ini`.

The project includes a test maintenance framework in `backend/scripts/test_maintenance/` that provides automated test health analysis.

### Tools

| Tool                        | Purpose                                      | CLI                                                        |
| --------------------------- | -------------------------------------------- | ---------------------------------------------------------- |
| **Scanner**                 | Orchestrates all analysis, produces reports  | `python -m backend.scripts.test_maintenance.scanner`       |
| **Scoped Runner**           | Runs only tests affected by code changes     | `python -m backend.scripts.test_maintenance.scoped_runner` |
| **Dependency Mapper**       | Maps source files to their test files        | Used by scanner and scoped runner                          |
| **Mock Violation Detector** | Finds direct DB/env access in unit tests     | Used by scanner                                            |
| **Compliance Checker**      | Checks tests against coding conventions      | Used by scanner                                            |
| **Drift Detector**          | Finds source-test signature/key mismatches   | Used by scanner                                            |
| **Frontend Scanner**        | Finds missing MSW, provider, stale imports   | Used by scanner                                            |
| **Flaky Quarantine**        | Tracks and quarantines intermittent failures | Used by scanner                                            |
| **Report Generator**        | JSON + Markdown reports with trend tracking  | Used by scanner                                            |

### Common Commands

```bash
# Full health scan
python -m backend.scripts.test_maintenance.scanner

# Maintenance session (prioritised fix list)
python -m backend.scripts.test_maintenance.scanner --maintenance-session

# Generate baseline snapshot
python -m backend.scripts.test_maintenance.scanner --baseline

# Frontend-only scan
python -m backend.scripts.test_maintenance.scanner --frontend-only

# Run tests for changed files only
python -m backend.scripts.test_maintenance.scoped_runner --git-diff

# Run tests for specific files
python -m backend.scripts.test_maintenance.scoped_runner backend/src/services/my_service.py

# Run full suite via scoped runner
python -m backend.scripts.test_maintenance.scoped_runner --full
```

### Reports

Reports are stored in `backend/tests/reports/` with timestamped filenames. The scanner automatically compares against the latest previous report to show trends (fixed, newly broken, newly quarantined).

### Classification Registry

`backend/tests/test-classification-registry.json` tracks test status, triage decisions, and failure reasons. Failing tests require a `triage_decision` before being added. Tests failing > 14 days without a fix are flagged as stale.

### Full Spec

#[[file:.kiro/specs/Common/Frameworks/test-maintenance-framework/design.md]]

## Keep tests in sync with product code

A behavior change in a route/service MUST update its allocated test(s) in the SAME change — the full rule (how to find the paired test, fixtures under `backend/tests/fixtures/`, never weaken assertions, surface contradicting tests) lives in `30-backend-api-flask-mysql.md` → "Change-With-Tests Contract", and is reinforced by the `test-sync-on-source-change` hook. Stale tests that lag an intentional code change are the top recurring Full Test Suite failure.
