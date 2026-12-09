# Requirements Document — Scoped runner: plane-safe selection & honest exit codes

**Status:** Complete & **archived** 2026-12-09 — graduated from a `myBacklog` candidate whose
report is preserved in `tasks.md` → `## Origin` (the candidate was retired on release).
**✅ ALL DECISIONS MADE** (D1–D6
approved 2026-12-09 — `design.md` §2).
**Workflow:** design-first. Phase 0–6 gates closed 2026-12-09; contract v1 frozen (`design.md` §4);
acceptance + suite evidence in `tasks.md` → `## Completion`. **Archived 2026-12-09** after the
`test -> main` release (steering 40, T6.6).

**Subset/follow-up of** `.kiro/specs/Common/Frameworks/test-maintenance-framework/` (the Test
Maintenance Framework). This spec re-scopes that framework's **Requirement 3.5** (the directory
fallback); it does not rebuild the mapper, the scanner, the frontend runner, or the full-suite path.

## Introduction

`scoped_runner` is the framework's "run only the tests my change affects" entry point, and it is
wired into two places that make a false red expensive: the documented developer flow (steering 34)
and **Gate 4a of the pre-push hook** (`scripts/hooks/pre-push`), where any non-zero exit **blocks the
push**. On 2026-12-09 (Members/05 T5.5) a deliberately green change came back as
`Tests executed: 1 / Failed: 1`, because the runner's no-map fallback selected test paths from **both**
planes in **one** `pytest` process, and the SAM plane's conftest guard correctly aborts on the first
`mysql` import. The red belonged to the tool, not to the change.

This spec makes the runner *plane-safe* and *honest*: it may never mix planes in one invocation, it
may never present a tooling limitation as a test failure, and when it cannot scope a change it says
so and names the command that removes the cause.

## Glossary

- **Plane** — one of `FLASK` (`backend/**`), `SAM` (`sam/**`), `FRONTEND` (`frontend/**`), `OTHER`.
- **Scoped selection** — the set of test files the runner derives for a set of changed files.
- **Map** — the generated artifact `backend/tests/reports/dependency-map.json` (source→tests index;
  **gitignored**, `.gitignore:81`, therefore absent in a clean checkout).
- **Refusal** — the runner declining to invent a selection, printing the reason + the exact command
  that removes the reason, and exiting `3` (never `1`).
- **Exact self-selection** — a changed file that *is* a test file selects itself; no map needed.
- **Tooling error** — a runner/child *infrastructure* outcome (missing executable, timeout,
  collection error, usage error) as opposed to a test that ran and failed.
- **False red** — a non-zero exit (or a `Failed: N`) that does not correspond to a failing test.

## User Stories

### As a developer running the scoped runner before pushing

**I want** a filtered subset of tests that runs in the plane(s) my change actually touches, one
`pytest` process per plane,
**so that** a green change is green, and a red result always points at something I changed.

**Acceptance criteria**
- [ ] A change touching `backend/**` **and** `sam/**` never produces one `pytest` argv containing
      paths from both planes (correctness property **P1**).
- [ ] Every selected test path lies inside the plane root it was selected for (**P2**).
- [ ] A change that only edits test files runs exactly those files, with or without a map.
- [ ] With a valid map present, the existing map-driven selection is unchanged (no regression).

### As a developer whose change cannot be scoped

**I want** the runner to refuse with an actionable message instead of silently running something
huge, mixed, or unrelated,
**so that** I spend a minute building the map rather than an hour chasing a phantom failure.

**Acceptance criteria**
- [ ] No map + at least one changed non-test file ⇒ exit `3`, zero child processes spawned, message
      naming the map path and **both** build commands (`scoped_runner --build-map`,
      `scanner --baseline`).
- [ ] The refusal is distinguishable in the summary from "tests failed" and from "untested change".
- [ ] The message does not blame the change under review.

### As a developer on a second checkout / fresh clone

**I want** the runner to behave identically whatever directory I invoke it from and whether or not
the (gitignored) map exists,
**so that** "works on my machine" is not the runner's mode of operation.

**Acceptance criteria**
- [ ] Invoked from the repo root, from `backend/`, or from `sam/`, the same change yields the same
      selection and the same exit code (**P4** — path resolution is anchored at the repo root).
- [ ] The pre-push invocation (`cd backend && python -m scripts.test_maintenance.scoped_runner …`,
      `scripts/hooks/pre-push` 4a) finds the map at the same path as a repo-root invocation.

### As a maintainer / operator of the test tooling

**I want** the runner's exit codes to mean one thing each, and the map to be produced by the tooling
itself,
**so that** the pre-push gate and any CI reuse react to a real signal, and "scoped" is scoped by
default rather than only after a hand-built artifact.

**Acceptance criteria**
- [ ] Exit codes: `0` all selected tests passed; `1` ≥1 test failed; `2` tooling error; `3` refusal
      (frozen in `design.md` §4).
- [ ] A child `pytest` exit code of `2` (collection/internal error) maps to runner exit `2` and is
      **never** summarised as `Failed: 1` (**P5**).
- [ ] `scoped_runner --build-map` writes the map; `scanner --baseline` persists it too (today the
      scanner builds it in memory and drops it — `scanner.py:307`; `save_map` has **zero** callers).
- [ ] The refined behaviour is documented where developers look (steering 34's Test Maintenance
      Framework section) and the framework spec's Requirement 3.5 is marked **superseded** (never
      silently rewritten).

## Requirements

### Requirement 1: Plane-partitioned selection

**User Story:** As a developer, I want the runner to know which plane each changed file belongs to,
so that it can never build an invocation that mixes planes.

#### Acceptance Criteria

1. WHEN a changed file is provided, THE Scoped_Runner SHALL classify it as `FLASK`, `SAM`,
   `FRONTEND`, or `OTHER`, by its path prefix, independent of the current working directory.
2. WHEN a changed file is itself a test file, THE Scoped_Runner SHALL select exactly that file as
   its own coverage, whatever the map state.
3. WHEN a map is available, THE Scoped_Runner SHALL resolve source→test mappings from it, adding
   only `FLASK` matches to the `FLASK` bucket and only `FRONTEND` matches to the `FRONTEND` bucket.
4. THE Scoped_Runner SHALL NOT place a selected test path in a bucket other than the plane of the
   path itself (property **P2**).
5. WHEN a changed file is `SAM`-plane and not a test file, THE Scoped_Runner SHALL report it as
   untested-by-the-runner with the SAM-plane reason (the map does not cover `sam/`; the SAM suite is
   the authority) rather than resolving it through the `FLASK` heuristics.

### Requirement 2: One invocation per plane

**User Story:** As a developer, I want each plane's tests to run under that plane's own pytest
configuration, so that each plane's conftest and import guard apply only to its own tests.

#### Acceptance Criteria

1. WHEN `FLASK` tests are selected, THE Scoped_Runner SHALL invoke `pytest` with `cwd` = the
   repository's `backend/` directory, so `backend/pytest.ini` and `backend/tests/conftest.py` are
   the ones in effect.
2. WHEN `SAM` tests are selected, THE Scoped_Runner SHALL invoke `pytest` in a **separate** process
   with `cwd` = the repository's `sam/` directory and the repository root on `PYTHONPATH`, so
   `sam/pytest.ini` and `sam/tests/conftest.py` are the ones in effect.
3. THE Scoped_Runner SHALL NOT pass `FLASK` and `SAM` test paths to the same `pytest` process
   (property **P1**).
4. WHEN one plane's invocation fails, THE Scoped_Runner SHALL still attempt the other selected
   plane, and SHALL report both outcomes separately.
5. THE Scoped_Runner SHALL run frontend selection exactly as today (one `vitest --related` process
   in `frontend/`); the selection strategy is unchanged — only the argv path base follows `design.md`
   §4 (paths re-based onto `frontend/`).
### Requirement 3: Map lifecycle — build it, persist it, find it

**User Story:** As a developer, I want a documented, one-command way to produce the map in the place
the runner looks, so that scoped runs are scoped by default.

#### Acceptance Criteria

1. WHEN `scoped_runner --build-map` is invoked, THE Scoped_Runner SHALL build the backend map via
   `DependencyMapper.build_backend_map()` and persist it with `save_map()` at the default map path,
   printing the path and the entry count.
2. WHEN `scanner --baseline` runs, THE Test_Health_Scanner SHALL persist the map it already builds
   (`scanner.py:307`) to the default map path, so a baseline scan leaves a usable map behind.
3. WHEN the runner resolves the map path (default or `--map`), THE Scoped_Runner SHALL resolve a
   relative path against the repository root discovered from the module location, **not** against
   the process cwd (property **P4**).
4. WHEN the map is missing or unparseable, THE Scoped_Runner SHALL fall back to exact
   self-selection (Requirement 1.2) and refuse anything else (Requirement 4.1) — it SHALL NOT
   expand a source-file change into its sibling directory's test files.
5. THE Scoped_Runner SHALL keep the map path overridable via `--map` for tests and ad-hoc use.

### Requirement 4: Refusal instead of guessing; honest exit codes

**User Story:** As a developer, I want the tool to tell me the truth about what it could not do, so
that a tooling limitation never masquerades as a failing test.

#### Acceptance Criteria

1. WHEN no usable map exists AND at least one changed file is a **code file in a map-covered plane**
   (`backend/**` or `frontend/**`) that is not itself a test file, THE Scoped_Runner SHALL refuse:
   spawn no child process, print the map path plus the `--build-map` and `--baseline` commands, and
   exit `3`. A docs/config path outside those planes is reported in the untested list, never a
   reason to refuse.
2. WHEN every changed file is an exact self-selection (test file) in one or more planes, THE
   Scoped_Runner SHALL proceed without a map.
3. THE Scoped_Runner SHALL derive each plane's exit class from the child's **return code together
   with the `failed`/`errors` split** in its summary — a collection/session/guard error can return
   rc `1` (verified in T0.2), so the code alone is not sufficient: `failed > 0` ⇒ `1`;
   `errors > 0` with `failed == 0`, or rc ∉ {0,1} ⇒ `2` (tooling); otherwise `0` (property **P5**).
4. WHEN a child returns a collection/internal-error code, THE Scoped_Runner SHALL NOT print it as
   `Failed: N`; it SHALL name the plane and the tooling cause.
5. THE Scoped_Runner SHALL print a per-plane summary line (plane, selected count, executed, passed,
   failed, refusal/untested reason) so a reader can tell "did not run" from "ran and failed" — the
   **frozen** key set, fixed plane order and stream split are `design.md` §4.

6. WHEN the runner refuses or errors, THE Scoped_Runner SHALL NOT emit the string `Failed: 1` (the
   exact misleading shape of the 2026-12-09 incident).

### Requirement 5: Call-sites, docs and gates stay true

**User Story:** As a maintainer, I want the hook, the steering and the framework spec to describe
the behaviour that actually ships, so that the next person is not misled by stale instructions.

#### Acceptance Criteria

1. WHEN the pre-push hook runs Gate 4a, its treatment of the runner's exit codes SHALL distinguish
   `1` (failing tests — block) from `3`/`2` (refusal/tooling — block with the tooling message, not
   "CI will fail the same way").
2. WHEN the change ships, steering 34's "Test Maintenance Framework" section SHALL document: the
   map is required for source-file scoping, `--build-map`, the plane separation, and the exit codes.
3. THE framework spec's Requirement 3.5 SHALL be marked **SUPERSEDED** by this spec, with a pointer
   (appended note, original text not rewritten).
4. THE nightly Full Test Suite SHALL remain the authoritative full-suite gate (steering 43); this
   spec changes neither workflow files nor `samconfig.toml`, and SHALL state that explicitly in
   `tasks.md`.
5. THE runner's unit + property suites (including `_props.py`) SHALL cover every new property
   (P1–P5) with a test that fails on the pre-change code.

## Success Metrics

- On a green mixed-plane change with **no** map: either exit `0`, or exit `3` with both build
  commands named — and the string `Failed: 1` never appears.
- On the same change with a map built by `--build-map`: the map-driven selection runs the paired
  files and passes (the 2026-12-09 "34 executed / 34 passed" shape).
- Runner unit + property suites green; `ruff` clean (per-PR static gate).
- Zero remaining callers of a mixed one-invocation path (grep-verified).

## Out of Scope

- Extending `DependencyMapper` heuristics (`import_analyzer`, naming conventions) or giving the map a
  `sam` key. SAM coverage by the map is a *follow-up candidate*, deliberately not assumed here.
- Re-enabling or re-wiring CI workflows; changing `backend/pytest.ini`, `sam/pytest.ini`, or any
  conftest guard (the guard behaved correctly — it *found* the leak).
- The frontend `vitest --related` selection strategy.
- Making the map a committed artifact. It stays generated and gitignored.
- Replacing the runner with `pytest --lf` / `-k` heuristics or a third-party selection tool.

## Decisions — APPROVED 2026-12-09 (gate T0.1 closed; recorded in `design.md` §2)

**All six recommendations below were approved as written on 2026-12-09.** The alternatives are kept
so the reasoning stays reviewable; the approved form is what `design.md` §2/§4 and `tasks.md` assume.

| # | Decision | Approved decision |
| --- | --- | --- |
| **D1** | Fallback shape: split planes *and keep* a directory fallback, or **refuse** when a source-file change cannot be scoped? | **Refuse** (backlog option B) + exact self-selection for test-file changes. The directory fallback only ever helped test-file edits and hurt everywhere else. |
| **D2** | Invocation: one process with per-plane `cwd` juggling, or **one child per plane**? | **One child per plane** (backlog option A) — `cwd` is per-process and the SAM guard is process-global. |
| **D3** | Map creation ownership: `--build-map` flag, scanner `--baseline` persistence, or both (backlog option C)? | **Both**, one shared helper, plus repo-root-relative path resolution. |
| **D4** | SAM-plane coverage in the map (map `sam/` too, or report untested)? | **Report untested** with a plane-specific reason; map coverage for SAM is a separate candidate. |
| **D5** | Exit-code vocabulary, incl. refusal `3` and collection-error → `2`. | **Adopt**; the alternative (exit `1` for tooling) is exactly the incident. |
| **D6** | Pre-push Gate 4a: keep scoped_runner as the preferred step (now with a map), or drop it for the existing basename mapper (4b)? | **Keep + align messages**; with a persisted map it becomes the better step, and 4b already runs as a safety net. |

## Cross-references

- Origin: `tasks.md` → `## Origin` (the backlog candidate was retired on release; its report is
  preserved there).
- Framework: `.kiro/specs/Common/Frameworks/test-maintenance-framework/` — `requirements.md`
  Req 3 (esp. **3.5**), `design.md` (fallback table, ~L962-963), `tasks.md`.
- Incident record: `.kiro/specs/Members/05 - projection-status-banner-truth/tasks.md` T5.5.
- Code: `backend/scripts/test_maintenance/scoped_runner.py`,
  `backend/scripts/test_maintenance/dependency_mapper.py`,
  `backend/scripts/test_maintenance/scanner.py`.
- Gates: `scripts/hooks/pre-push` (Gate 4), steering `34-backend-testing.md`,
  `43-cicd-deploys.md`, `41-shell-environment.md`.
- Contract: `design.md` §4 — **FROZEN v1** (T0.3, 2026-12-09); changing a flag, an exit-code meaning
  or a summary key re-opens T0.3 and the dependent tasks.
