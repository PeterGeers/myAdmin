# Backlog candidate — GRADUATED

**Status:** GRADUATED (2026-12-09) →
`.kiro/specs/Common/Frameworks/test-maintenance-framework/_archive/scoped-runner-plane-safe-selection/`.
The plan (requirements / design / tasks, decisions **D1–D6**) now lives in that spec — this file is
kept only as the historical origin plus the evidence the spec was built from. **Do not edit the plan
here**; the single source is the spec.

## Scoped runner: cross-plane fallback can never pass

**Where:** `backend/scripts/test_maintenance/scoped_runner.py` (+ `dependency_mapper.py`)

**What happened (2026-12-09, Members/05 T5.5).** `scoped_runner --git-diff` reported
`Tests executed: 1 / Failed: 1` on a change whose focused suites were green. Cause chain:

1. `backend/tests/reports/dependency-map.json` did **not** exist in the workspace (it is a
   generated, gitignored artifact and nothing in the normal workflow builds it), so the runner took
   its documented **directory fallback** ("Req 3.5") and selected the ENTIRE `backend/tests/**` plus
   `sam/tests/**` tree.
2. That fallback passes backend **and** `sam/` test paths to ONE `pytest -x -q` invocation.
   `sam/tests/conftest.py` installs a cross-plane import guard that raises on any `mysql` import in
   the process, so the very first backend test errors with
   `ModuleNotFoundError: SAM plane must not import mysql.connector (cross-plane leak)` — the run
   aborts at 1 "test" and looks like a failure in the change under review.
3. After building the map by hand
   (`DependencyMapper().build_backend_map()` → `save_map("backend/tests/reports/dependency-map.json")`)
   the same command selected exactly the two paired test files: **34 executed / 34 passed**.

**Why it matters.** The misleading red is expensive: it accuses a green change, and the workaround
(reading the guard message) is non-obvious. It also hides the fact that the "scoped" path is not
scoped at all until the map exists.

**Candidate fixes (pick one; first is cheapest).**

- **A.** Fallback should split planes: run backend paths and `sam/tests` in TWO invocations (backend
  from `backend/`, SAM with `PYTHONPATH=..` and the SAM conftest), never one mixed command.
- **B.** Fallback should refuse and instruct: "no dependency map — run
  `python -m backend.scripts.test_maintenance.scanner --baseline` (or build the map) first", instead
  of silently running everything.
- **C.** Build/persist the map as part of the scanner's `--baseline` run and document that
  `scoped_runner` requires it (plus a `--build-map` convenience flag).

**Acceptance:** a deliberately green change yields zero red from `scoped_runner --git-diff` with no
map present, either by correct plane separation or by a clear, actionable refusal.

**Related:** `34-backend-testing.md` (Test Maintenance Framework), `43-cicd-deploys.md` (the nightly
FTS as the authoritative full-suite gate — the runner is a convenience, not the gate).

## What the graduation verified beyond the note above

Verified in code while writing the spec (dated 2026-12-09); the detail lives in the spec's
`design.md` §1, not here:

- `_fallback_tests` is a **flat per-directory** scan of `Path(changed_file).parent`
  (`scoped_runner.py:380-402`) — so the "entire tree" is really "every directory that the change
  touched, each expanded to its whole directory", and a source-file change (`backend/src/**`) selects
  **nothing** there.
- The default map path is repo-root-relative but resolved against the **cwd**
  (`scoped_runner.py:54` vs `:494-504`), so the pre-push invocation (`cd backend && …`,
  `scripts/hooks/pre-push:267-268`) always misses it.
- `save_map()` has **zero** callers; `scanner.py:307` builds the map and discards it — so fix **C**
  needed a caller added, not just a flag.
- `_aggregate_counts` regex-counts `N error` as a failure and `main()` returns `1` from the text
  count (`scoped_runner.py:619-634`, `:906-909`), ignoring the child's return code — which is how a
  **collection error** became `Failed: 1`.
- The map never covers `sam/` (`dependency_mapper.build_backend_map` defaults to
  `backend/src`/`backend/tests`) — so SAM-plane coverage is an explicit design decision (**D4**), not
  an implied gap.