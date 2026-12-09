# Tasks Document — Scoped runner: plane-safe selection & honest exit codes

**Status:** Complete & **archived** 2026-12-09 (shipped in `2b788d7e`, PR #344). Phase 0–6 all
closed (contract v1 frozen); evidence: `## Reproduction evidence`, `## Completion`.
**Source of truth for behaviour:** `requirements.md` (Req 1–5) and `design.md` (§3 selection,
§4 CLI/exit codes, **D1–D6**).
**Plane legend:** **FL** = Flask/MySQL-plane *tooling* (`backend/scripts/test_maintenance/**`), **SAM**
= module plane (only its invocation contract changes; no `sam/**` source edit is planned), **FE** =
frontend (no change), **OPS** = hook/CI/docs.
Checkbox markers: `- [ ]` not started, `- [x]` done, `- ❌` blocked. Each task is < 1 day.

**Change-with-tests contract (steering 30/34):** every code task below that changes behaviour names
its paired unit/property test in the same task. Do not close a task with a red or absent pair.

## Phase 0 — Decision gates and reproduction (CLOSED 2026-12-09; unblocks Phase 1+)

- [x] **T0.1** Confirm **D1–D6** in `design.md` §2 (refuse vs directory fallback; one child per
  plane; `--build-map` + `--baseline` persistence; SAM reported untested; exit codes `0/1/2/3`;
  pre-push keep-and-align). **APPROVED 2026-12-09 — all six recommendations confirmed as written.**
  The §2 headings now read `APPROVED 2026-12-09` and the table in `requirements.md` is renamed from
  "Open Decisions" to "Decisions — APPROVED". (T0.2 and T0.3 were still open at that point; both
  closed 2026-12-09 — see below.)
- [x] **T0.2** Reproduce the 2026-12-09 false red on a scratch branch and capture it as the baseline
  evidence in this file (`## Reproduction evidence`): **DONE 2026-12-09 — reproduced**; see that
  section for the selection dump, the exact command/output (`Tests executed : 1 / Failed : 1`, exit
  `1`, 3.27 s), both order-dependent first casualties, and the exit-code finding that refines T0.3.
- [x] **T0.3** Freeze the CLI + exit-code contract (design §4) as the accepted surface: flags
  (`--build-map` new; `--map`/`--full`/`--git-diff` unchanged), exit codes `0/1/2/3`, summary keys
  (`plane`, `selected`, `executed`, `passed`, `failed`, `rc`, `reason`, `exit`). Any later change to
  it re-opens this task.
  **FROZEN v1 — 2026-12-09.** `design.md` §4 now carries the change-control clause, the surface
  inventory (`--build-map` marked NEW; the four existing flags marked kept), mode precedence + usage
  errors, the four exit codes with derivation rules (incl. the T0.2 `rc 1`-with-`errors` case), the
  frozen summary keys (T0.3's eight **plus** `errors`, `outcome`, `untested`, which the T0.2 finding
  made necessary), the stdout/stderr split, and the caller obligations for pre-push.

## Phase 1 — FL: plane classification and exact self-selection (COMPLETE 2026-12-09)

- [x] **T1.1** Add `Plane` (enum: `FLASK`/`SAM`/`FRONTEND`/`OTHER`) + `classify(path)` and
  `is_test(path, plane)` to `scoped_runner.py`; paths are repo-root-relative, `/`-separated.
  *Requirements 1.1, 1.2* — **Done.** `Plane`, `_normalise_path`, `classify`, `is_test` (+ the shared
  reason constants) at the top of the module; classification ignores the cwd by construction.
  Parametrised coverage in `TestPlaneClassification` (7 plane cases, `./`-prefix, 10 `is_test` cases).
- [x] **T1.2** Introduce `Selection` (`backend`, `sam`, `frontend`, `untested: list[tuple[str, str]]`,
  `refusal: str | None`) and rewrite `_select_tests` to return it; map entries may only fill the
  bucket of the plane that produced them. SAM source changes → `untested` with the plane reason
  (design **D4**). *Requirements 1.2–1.5* — **Done.** `Selection` + `RunResult.refusal`;
  `_select_tests` returns per-plane buckets and never unions. **Two refinements recorded:**
  (a) a **docs/config path (`OTHER`) is reported, not refused** — Req 4.1 was narrowed to "code file
  in a map-covered plane" and design §3's pseudocode now says so, because a docs-only change must not
  demand a map; (b) **P2 is enforced on map entries** — an entry pointing outside `flask` is dropped
  with a warning, so a bad map cannot pollute another plane.
- [x] **T1.3** Delete `_fallback_tests` and its call path (superseded by exact self-selection +
  refusal, design **D1**); keep a one-line comment pointing at Req 3.5's superseding note so a future
  reader does not "restore" it. *Requirement 3.4* — **Done.** `_fallback_tests` removed; the
  superseding note lives in the module docstring and `_select_tests`' docstring; both now-false
  "using directory fallback" log lines rewritten.
- [x] **T1.4** Tests, `backend/tests/unit/test_maintenance/test_scoped_runner.py`: classification
  (incl. `OTHER`), test-file self-selection for all three planes, map-driven selection staying
  in-plane, SAM source → untested-with-reason, and the 2026-12-09 regression case (two test files,
  two planes, no map ⇒ two buckets). *Requirement 5.5* — **Done.** Section 3 rewritten
  (`TestPlaneClassification`, `TestExactSelfSelection` incl. the two-planes-two-buckets regression,
  the refusal case, the SAM-reported case, the docs-informational case and `run()` surfacing the
  refusal without spawning); section 4 and the edge-case/duplicate tests migrated to `Selection`.
  `pytest tests/unit/test_maintenance/test_scoped_runner.py -q` → **64 passed**;
  whole `tests/unit/test_maintenance` dir → **466 passed**.
- [x] **T1.5** Property **P2** in `test_scoped_runner_props.py` (Hypothesis): every selected test path
  sits in its bucket's plane root. Verify it fails against the pre-change implementation.
  *Requirements 1.4, 5.5* — **Done.** `TestPlaneContainment` (P2 over generated maps + injected
  test-file/SAM cases + a deliberately inconsistent map entry) plus a concrete
  "inconsistent entry is dropped" test. **Mutation-checked**: with the plane filter removed both
  tests fail (`2 failed`), restored → `67 passed` for the two runner suites.

**Validation note for Phase 2/3 (found while exercising the real hook path).** Invoked the way
`pre-push` does it — `cd backend && python -m scripts.test_maintenance.scoped_runner backend/tests/…`
— the selection is right but the child is spawned with root-relative argv under `cwd=backend`, so
pytest finds nothing: `Tests executed : 0`, exit `0` (silent). Design §4's new **Path base** rule and
T2.1/T3.1 now carry it: store root-relative, re-base at spawn, resolve inputs against the repo root.

## Phase 2 — FL: one child process per plane (COMPLETE 2026-12-09)

- [x] **T2.1** `_run_backend_tests`: add `cwd=<repo>/backend`; argv unchanged (`-x -q --tb=short`).
  **Also re-base every argv path to `backend/`-relative** (design §4 "Path base") — the T1
  validation note shows a `cwd=backend` spawn with root-relative argv collects 0 tests and exits 0,
  which is the silent failure this task must not leave behind. *Requirement 2.1* — **Done.**
  `_repo_root()` (module-file-derived, never cwd), `_PLANE_DIRS`, `_rebase_paths()` added;
  `_run_pytest_plane` spawns with `cwd=<repo>/backend`, `check=False`, and per-plane counts.
- [x] **T2.2** New `_run_sam_tests`: `cwd=<repo>/sam`, env `PYTHONPATH=<repo>:<inherited>`, same
  pytest flags; returns a `PlaneResult` with `plane=SAM`. Never called with backend paths.
  *Requirement 2.2* — **Done.** `_plane_env()` gives only the SAM plane a `PYTHONPATH` override
  (flask/frontend inherit); `PlaneResult` carries `plane`, `selected`, counts, `failed`/`errors`,
  `returncode` and the child `process`.
- [x] **T2.3** `run()` orchestrates: refuse-first (Req 4.1), then one child per non-empty bucket,
  frontend unchanged; both planes attempted even when one fails. *Requirements 2.3–2.5* — **Done.**
  Refusal returns `exit_code = 3` **before any spawn** (contract §4) and `main()` now honours a
  runner-set code, so there is no false-green window between this phase and T4.1; children run
  FLASK → SAM → FRONTEND, each attempted regardless of an earlier failure. `_aggregate_counts` was
  replaced by per-plane parsing (`_pytest_counts` splits `failed`/`errors`; `tests_*` are read-only
  aggregates). Frontend: same `--related` strategy, argv now re-based onto `frontend/` (Req 2.5
  updated accordingly).
- [x] **T2.4** Property **P1** + the argv/cwd regression test: a recording fake `subprocess.run`
  asserts (a) no argv spans two planes, (b) the FLASK child's `cwd` ends in `/backend`, (c) the SAM
  child's `cwd` ends in `/sam` and carries the repo root on `PYTHONPATH`.
  *Requirements 2.1–2.3, 5.5* — **Done.** `TestOneChildPerPlane` (5 tests: two-process split, only
  the selected plane spawned, frontend re-basing, both planes attempted when the first fails, refusal
  spawns nothing + CLI returns `3`) and property `TestNoMixedPlaneInvocation` (re-roots every argv
  path and asserts it classifies to the child's own plane). **74 runner tests green**;
  `tests/unit/test_maintenance` → **473 passed**.

**End-to-end validation (the incident shape, real children, no map).**
`scoped_runner --map /nonexistent.json backend/tests/unit/test_maintenance/test_scoped_runner_props.py sam/tests/test_applicant_locale.py`
→ two children (`cwd=…/backend`, `cwd=…/sam`), `Tests executed : 4`, `Passed : 4`, `Failed : 0`,
exit `0` — **no** `SAM plane must not import mysql.connector` abort, no mixed argv. The same change
through the pre-push shape (`cd backend && … scoped_runner backend/tests/…`) now executes **70
tests** instead of the old silent `0` (map still not found from `backend/` — that is T3.1).
  `cd backend && source .venv/bin/activate && pytest tests/unit/test_maintenance/test_scoped_runner_props.py -v`

## Phase 3 — FL: map lifecycle (build, persist, resolve) (COMPLETE 2026-12-09)

- [x] **T3.1** Add `_repo_root()` (derived from `Path(__file__)`, never `os.getcwd()`) and resolve the
  default map path + positional file paths + a relative `--map` against it. *Requirement 3.3*
  **Includes normalising incoming paths to repo-root-relative form** for classification: from
  `backend/`, `pre-push` passes `backend/tests/…` (fine) but a `--git-diff` run started in
  `backend/` yields `tests/…`, which classifies `OTHER` (T1 validation note). — **Done.**
  `repo_root()` / `resolve_map_path()` live in `dependency_mapper` (the map's own module);
  `ScopedTestRunner.__init__` stores the **resolved absolute** map path; `_normalise` re-roots an
  absolute path under the repo; `DependencyMapper._to_relative` no longer consults the cwd, so a map
  built from `backend/` keeps root-relative keys.
- [x] **T3.2** Add `_build_and_save_map(map_path)` using `DependencyMapper().build_backend_map()` +
  `save_map()`; prints `saved <path> (<n> entries)`; used by the new `--build-map` CLI mode.
  *Requirement 3.1* — **Done.** `--build-map` builds from absolute `backend/src`/`backend/tests`
  (cwd-independent), persists via the shared `save_dependency_map()`, prints the frozen line, exits
  `0`; `--build-map --full` is a usage error (`2`); a write failure exits `2`.
- [x] **T3.3** `scanner --baseline`: persist the map it already builds at `scanner.py:307` via the
  same helper (no second scan). *Requirement 3.2* — **Done.** `scan()` remembers
  `self._last_dependency_map`; `generate_baseline()` persists it through
  `save_dependency_map(self._dep_mapper)`. Guard: a scan that could not build a map **or built an
  empty one** leaves the existing artifact untouched (an empty map would silently downgrade later
  runs from "refuse" to "untested").
- [x] **T3.4** Tests: `--build-map` writes a parseable map at the default path from a tmp repo;
  `scanner --baseline` leaves a map behind; default/relative `--map` resolve identically when
  invoked from `<repo>`, `<repo>/backend` and `<repo>/sam`. *Requirements 3.1–3.3, 3.5* — **Done.**
  `TestMapPathResolution` (4), `TestBuildMapMode` (3), `TestBaselineMapPersistence` (3: persists,
  skips-instead-of-unknown, skips-empty). **484 test_maintenance tests green.**
- [x] **T3.5** Property **P4** (cwd independence) in `_props.py`: same changed-file set + same tmp
  repo ⇒ identical `Selection` and identical resolved map path for every cwd.
  *Requirements 3.3, 5.5* — **Done.** `TestCwdIndependence` patches `os.getcwd` to **raise** and
  asserts the selection and both map-path forms are unchanged — any cwd consultation fails loudly
  rather than silently differing.

**End-to-end validation.**
- `--build-map` from the repo root and from `backend/` produce **byte-identical maps** (344 entries,
  root-relative keys, only `generated_at` differs); `resolve_map_path()` from `<repo>`,
  `<repo>/backend` and `<repo>/sam` all yield the same absolute default path.
- `--build-map` (default path) → `saved …/backend/tests/reports/dependency-map.json (344 entries)`.
- Pre-push shape from `backend/` now logs **`Loaded dependency map (version 1.0.0)`** (was "not
  found"): 77 selected tests executed, exit `0`.
- Real `scanner --baseline` with the map **deleted** recreated it (`Dependency map saved` once, after
  the scan's own write) and the result equals the previous map (ignoring `generated_at`); the tracked
  classification registry it rewrites was restored byte-identically afterwards.

## Phase 4 — FL: refusal, exit codes and the summary (COMPLETE 2026-12-09)

- [x] **T4.1** Refusal: no usable map + ≥1 unresolved non-test change ⇒ print the message (map path,
  `--build-map`, `--baseline`), return `3` **before** any spawn. *Requirement 4.1* — **Done.** The
  frozen `REFUSED: …` line prints **inside the summary block on stdout** (also logged at ERROR), the
  three plane lines carry `outcome=skipped  reason=no usable dependency map`, and nothing is spawned.
  (The refuse-first *flow* landed with T2.3; this task adds the message and its place in the block.)
- [x] **T4.2** `outcome`/exit derivation from `returncode` **+** the `failed`/`errors` split (design
  §4/§5; evidence `## Reproduction evidence` §4): `failed > 0` → failed (exit `1`); `errors > 0` with
  `failed == 0`, rc ∉ {0,1}, timeout or spawn failure → `tooling_error` (exit `2`); otherwise passed.
  Stop letting the regex alone decide `tests_failed > 0 → exit 1`, and stop reporting `N error` as a
  test failure. *Requirement 4.3* — **Done.** `_classify_plane_outcome` + `_stamp_outcome` (each child
  stamps its plane), `_exit_code_from_planes` (2 > 1 > 0), `RunResult.tests_failed` counts **real
  failures only** (`tests_errors` carries the split), and `main()` returns `result.exit_code`.
- [x] **T4.3** Summary rework: per-plane lines + `untested` reasons + `exit=`, and the rule that
  `Failed: <n>` is printed **only** for a real failing-test count (a collection error prints
  `could not run/collect (rc=n)` instead). *Requirements 4.4–4.6* — **Done.** `_summary_lines()` emits
  the frozen block: three `plane=` lines in fixed order (`detail=` on tooling/failed planes), one
  `untested=<path> (<reason>)` per unrunnable change, `Failed: <n>` only for real failures,
  `duration=`, `exit=` last. `RunResult.untested_changes` became `(path, reason)` pairs so the reason
  survives to the summary.
- [x] **T4.4** Tests: refusal spawns nothing (fake `subprocess.run` call count = 0, exit `3`); rc `2`
  ⇒ exit `2` with no `Failed:` line; rc `1` **with `1 failed`** ⇒ exit `1` + `Failed: 1`; rc `1` with
  **`1 error`, `0 failed`** ⇒ exit `2` + no `Failed:` line (the T0.2 finding); mixed precedence
  (`2` > `1` > `0`); summary text snapshot. *Requirements 4.1–4.6* — **Done.**
  `TestExitClassification` (7) + `TestSummaryBlock` (4, incl. the refusal block shape).
- [x] **T4.5** Properties **P3** and **P5** in `test_scoped_runner_props.py`; both must fail on the
  pre-change code. *Requirements 4.1, 4.3, 5.5* — **Done + mutation-checked.**
  `TestRefusalProperty` (P3 — no map + a source change **plus a selectable test file** ⇒ exit `3`,
  zero spawns; the ride-along test file is what makes the property bite) and
  `TestExitClassificationProperty` (P5 — over generated rc/passed/failed/errors, the exit class and
  the `Failed:`-line rule). **Mutation A** (old text-only rule) → P5 failed; **Mutation B** (no
  refuse-first) → P3 failed; restored → green. `tests/unit/test_maintenance` → **497 passed**.

**Defect found by the T4 acceptance run (fixed here).** The SAM child was invoked with
`-q --tb=short` on top of `sam/pytest.ini`'s `addopts = -q --tb=short` — i.e. **`-qq`, which deletes
the summary line**. Every SAM plane silently reported `executed=0 passed=0`, and a real SAM failure
would have been classified as *tooling* (exit `2`). Fix: the child now adds only `-x` and lets each
plane's ini own verbosity (design §4 updated); a green child with no parseable results logs a
warning. Verified live: `plane=sam selected=1 executed=30 passed=30 failed=0 rc=0 outcome=passed`.

## Phase 5 — OPS: hook, docs, gates (COMPLETE 2026-12-09)

- [x] **T5.1** `scripts/hooks/pre-push` Gate 4a: branch the message on the exit code — `1` → "scoped
  tests failed"; `2` → "runner could not execute tests (tooling)"; `3` → "runner refused: no
  dependency map — run …--build-map once". Keep the block-on-non-zero behaviour (a gate stays a
  gate). *Requirement 5.1* — **Done.** `if [ "$RC" -ne 0 ]` became a `case` over `0/1/2/3/*` with a
  message per class (`3` names the exact `--build-map` command). The Gate-4 header comment — which
  still described the removed directory fallback — now states the real mechanism (repo-root map, one
  child per plane, meaningful exit codes, 4b as an independent safety net). `bash -n` → OK.
- [x] **T5.2** Steering `34-backend-testing.md`, "Test Maintenance Framework": document the map as a
  prerequisite for source-file scoping, `--build-map`, one-child-per-plane, and the exit codes.
  *Requirement 5.2* — **Done, within the always-on budget.** The section names the plane-safe runner,
  annotates `--baseline` ("also persists the dep map"), and states repo-root map / test-file self-
  selection / refusal / one child per plane / `0·1·2·3`. Kept at exactly **100 lines** so
  `check_steering_frontmatter.py` stays at its pre-existing 4 warnings.
- [x] **T5.3** Framework spec `.kiro/specs/Common/Frameworks/test-maintenance-framework/requirements.md`
  Requirement 3.5: append a **SUPERSEDED** note pointing at this spec (do not rewrite the original
  criterion); note it in that spec's `tasks.md` too. *Requirement 5.3* — **Done.** Req 3.5 keeps its
  wording with a block-quoted `SUPERSEDED 2026-12-09 — do not implement this criterion` note (why: it
  could never map `backend/src/**`, and it caused the cross-plane false red); that spec's `tasks.md`
  gained a "Superseded by a follow-up spec" section naming the replacement contract.
- [x] **T5.4** **OPS — quality gates (steering 43), stated explicitly so nobody looks for a deploy:**
  this change touches neither `backend/src/**`, `sam/**`, `frontend/src/**`, `samconfig.toml` nor any
  workflow file, so **no** `deploy-sam-*` / `deploy-frontend` / branch→env deploy path is triggered
  and there is no promote `test`→`main` step for it. The gates that judge it:
  `pr-gate.yml` (`Static guards` + SAM `ruff check . --config ../backend/ruff.toml`) on the PR, and
  the **nightly Full Test Suite** as the authoritative full-suite gate. Locally reproduce:
  `cd /home/peter/projects/myAdmin && source backend/.venv/bin/activate && ruff check backend/scripts/test_maintenance/scoped_runner.py`
  *Requirement 5.4* — **Verified.** `git diff --stat -- .github/ samconfig.toml sam/ frontend/` is
  **empty**; no workflow references `scoped_runner`; the steering front-matter check is OK; ruff on the
  touched modules is unchanged vs `HEAD` except `scoped_runner.py`, which dropped 23 → 3 findings. The
  nightly FTS remains the authoritative gate — this change adds no CI step.
- [x] **T5.5** grep-verify no mixed one-invocation path remains and no caller expects the old 3-tuple:
  `grep -rn '_fallback_tests\|backend_tests, frontend_files, untested' backend/scripts backend/tests`
  → only the superseding comment survives. *Requirement 1.3 (design invariant)* — **Verified.**
  `_fallback_tests` → none; `be_tests, fe_files, untested` / `selected_be, selected_fe, untested` /
  `be_tests, _, _` → none; `tests_failed > 0` (the old text-only exit rule) → none.

## Phase 6 — Validation, governance and completion (COMPLETE & ARCHIVED 2026-12-09)

- [x] **T6.1** **Acceptance (Req acceptance):** with the map moved away, run the T0.2 change set →
  expect **two** children, no `SAM plane must not import mysql.connector` abort, exit `0` (test-file
  change) or exit `3` with both build commands (add one `backend/src/**` touch to force the refusal),
  and **never** `Tests executed: 1 / Failed: 1`. — **PASSED, both branches.**
  **(a) Refusal branch** — live tree via `--git-diff` (12 changed files, including
  `backend/scripts/**`) with the map removed: exit **3**, the frozen `REFUSED: …` line naming the map
  path and both builder commands, three `plane=` lines `outcome=skipped  reason=no usable dependency
  map`, **no child spawned**, and no `Tests executed: 1` anywhere.
  **(b) Green branch** — the incident's own shape (one `backend/tests` + one `sam/tests` test file)
  with the map removed: **two children** (`flask 7 executed/7 passed`, `sam 30/30`), no cross-plane
  abort, **exit 0**. The 2026-12-09 false red is unreachable.
- [x] **T6.2** With a map built by `--build-map`, run the Members/05-shaped change (two paired test
  files) → expect the map-driven selection and a passing run; compare against T0.2's recorded
  baseline. — **PASSED.** `--build-map` → `saved … (344 entries)`; then
  `backend/src/services/_projection_source.py` (map key →
  `backend/tests/unit/test_projection_status_service.py`) + `sam/tests/test_applicant_locale.py` →
  `Loaded dependency map (version 1.0.0)`, flask **17/17**, sam **30/30**, exit `0` — the test file
  came from the **map**, not self-selection, i.e. the T0.2 baseline shape ("34 executed / 34 passed")
  reproduced in kind. *(First attempt of this pair raced a concurrently running `--build-map` and
  refused; re-run as the documented single command it passes. Harness artifact, not a defect.)*
- [x] **T6.3** Full runner suites green → **95 passed** (88 unit + 7 property);
  `tests/unit/test_maintenance` → **497 passed**. Recorded in `## Completion`.
- [x] **T6.4** **Governance definition-of-done (steering 40/00):** the framework's Req 3.5 and
  steering 34's documented commands were updated in T5.2/T5.3; **no ADR** is created (no architecture
  decision escapes this scope — D1–D6 live in `design.md` §2, `docs/decisions/` untouched). Grep of
  `.kiro/steering/` shows 34 as the only file that mentions the runner and **no remaining "directory
  fallback" / "same directory" claim**.
- [x] **T6.5** Completion bookkeeping — **document statuses only.** `requirements.md`, `design.md` and
  this file now read `Complete`; `.config.kiro` **stays `active`** and the folder is **not archived**,
  because archiving is the post-release step (steering 40: "do it once the release has shipped").
- [x] **T6.6** **(post-ship)** Flipped `.config.kiro` `status` to `done` and `git mv`-ed this folder to
  `_archive/` (steering 40) on 2026-12-09, after `test -> main` shipped (`2b788d7e`, PR #344).

## Origin

Filed 2026-12-09 during Members/05 T5.5 as the backlog candidate `scoped-runner-cross-plane-fallback`.
It graduated the same day and the candidate file was **retired** (deleted) on release, mirroring the
T5.8 housekeeping: this section preserves its report. The technical analysis lives in `design.md` §1 —
what follows is the *report as filed* plus the options weighed before the spec existed.

**Reported.** `scoped_runner --git-diff` → `Tests executed: 1 / Failed: 1` on a change whose focused
suites were green. `backend/tests/reports/dependency-map.json` (generated, gitignored) did not exist,
so the runner took its documented directory fallback ("Req 3.5") and selected the ENTIRE
`backend/tests/**` plus `sam/tests/**` tree. That fallback hands backend **and** `sam/` paths to ONE
`pytest -x -q` process, and `sam/tests/conftest.py`'s guard raises on any `mysql` import in-process, so
the run aborted at 1 "test" and looked like a failure in the change under review. After building the
map by hand (`DependencyMapper().build_backend_map()` → `save_map(...)`) the same command selected
exactly the two paired test files: **34 executed / 34 passed**.

**Why it mattered.** The red accused a green change, and the workaround (reading the guard message) was
non-obvious; it also hid that "scoped" was not scoped at all until the map existed.

**Options weighed (backlog A/B/C).** (A) split the planes into two invocations → became **D2**;
(B) refuse and instruct with the map-build command → became **D1**; (C) build/persist the map from the
scanner's `--baseline` plus a `--build-map` flag → became **D3**. All three landed, with **D4–D6** on top.

## Reproduction evidence

**Captured 2026-12-09** (branch `feature/members-projection-dimension-fallback`) for gate **T0.2**,
now closed. Method: map moved out of the workspace (clean-checkout state), one backend test file and
one SAM test file appended a comment line (no behaviour change), then the documented command. Both
edits and the map were restored **byte-identically** afterwards — `git diff -- backend/tests sam/`
is empty. Raw logs (gitignored, ephemeral): `.agent-output/t02-repro.log`,
`t02-mixed-pytest.log`, `t02-guard.log`, probe `t02-selection-probe.py`.

### 1. Selection — deterministic, no tests executed

`ScopedTestRunner(dependency_map_path=<nonexistent>)._select_tests([…])` on
`backend/tests/unit/test_maintenance/test_scoped_runner.py`,
`sam/tests/test_applicant_locale.py` and `backend/src/services/parameter_service.py`:

```text
map_loaded                = False
selected backend list size= 230
  by plane                = {'backend/': 27, 'sam/': 203, 'frontend/': 0, 'other': 0}
  mixed planes in ONE argv= True
frontend selections       = 0
untested changes          = ['backend/src/services/parameter_service.py']
```

27 backend + **203** SAM test paths land in **one** bucket — P1 violated by construction — and the
backend **source** change selects nothing at all (so fix D1/D4's premise is exact, not theoretical).

### 2. The command — symptom shape matches the 2026-12-09 report

```bash
cd /home/peter/projects/myAdmin && backend/.venv/bin/python -m backend.scripts.test_maintenance.scoped_runner --git-diff
```

```text
WARNING: Dependency map not found at backend/tests/reports/dependency-map.json — using directory fallback.
INFO: Running backend tests: …/python -m pytest -x -q --tb=short <27 backend paths> <203 sam paths>
Detected 4 changed file(s) from git.

============================================================
Scoped Test Runner — Summary
============================================================
  Tests executed : 1
  Passed         : 0
  Failed         : 1
  Duration       : 3.27s

  Untested changes (no test coverage):
    - .kiro/specs/Members/05 - projection-status-banner-truth/tasks.md
    - .kiro/specs/myBacklog/scoped-runner-cross-plane-fallback.md
============================================================
exit=1
```

Same shape as the incident: **`Tests executed : 1 / Failed : 1`, exit 1, 3.27 s**, with the runner
printing **no cause** (the child's stdout is captured and discarded — `_aggregate_counts` only
parses counts).

### 3. The cause — two distinct first casualties, both from the mixed process

With today's sorted argv (backend collected first, SAM second), the first casualty is the **reverse**
of the incident's:

```text
ERROR collecting test session
ImportError while importing test module '…/sam/tests/test_copy_prod_to_test.py'.
scripts/test-environment/copy-prod-to-test.py:85: from scripts.onboarding._lib.paths import …
E   ModuleNotFoundError: No module named 'scripts.onboarding'
1 error in 1.80s
```

`backend/tests/conftest.py` inserts `backend/` at the front of `sys.path`, so `import scripts`
resolves to the `backend/scripts` package instead of the repo-root `scripts/` package.

The incident's casualty reproduces with the planes' **order reversed** (SAM conftest loads first):

```bash
backend/.venv/bin/python -m pytest -q sam/tests/test_scope_access.py \
    backend/tests/unit/test_maintenance/test_isolation_layer.py
```
```text
E   ModuleNotFoundError: SAM plane must not import mysql.connector (cross-plane leak). …
ERROR sam::TestMockCognito::test_custom_return_value - ModuleNotFoundError: …
exit=1
```

**Both planes poison each other**, and which one breaks first is decided by argument order — i.e. by
which conftest loads first. The root cause is one process serving two planes, exactly as `design.md`
§1 states; the incident's guard message and today's `scripts.onboarding` message are two symptoms of
it.

### 4. Exit-code finding — feeds T0.3 (contract freeze)

- A plain **collection error returns pytest rc 2** (verified with a throwaway module:
  `Interrupted: 1 error during collection`, `collection_error_pytest_exit=2`).
- The 230-file mixed run reported `1 error in 1.80s` and returned **rc 1** → the runner mapped it to
  exit `1` and printed `Failed : 1`.
- `-x` + a SAM-guard import error likewise returns **rc 1** (5 `ERROR` entries, `0 failed`).

⇒ **The child return code alone cannot tell a tooling error from a failing test** — a collection
error can arrive as `rc 1`. T0.3 must freeze the classification as *summary-aware*:
`failed > 0 ⇒ exit 1`; else `errors > 0` or `rc ∉ {0,1} ⇒ exit 2`; else `rc ≠ 0 ⇒ exit 2`; else `0`.
This is a detection refinement inside the approved D5 vocabulary (not a change to it); it is folded
into `design.md` §4/§6/§7 and T4.2.

## Completion

**Complete 2026-12-09** (branch `feature/members-projection-dimension-fallback`). Every Phase 0–6 task
is closed except the post-ship bookkeeping (**T6.6**).

| Gate | Result |
| --- | --- |
| `pytest tests/unit/test_maintenance -q` | **497 passed** |
| runner suites (`test_scoped_runner.py` + `_props.py`) | **95 passed** (88 unit + 7 property) |
| `--build-map` | `saved …/backend/tests/reports/dependency-map.json (344 entries)` |
| T6.1 refusal branch — no map, mixed tree (`--git-diff`) | exit **3**, **zero spawns**, frozen `REFUSED: …` message |
| T6.1 green branch — no map, 2 planes, test files only | 2 children (**7 + 30 passed**), exit **0**, no guard abort |
| T6.2 map-driven (Members/05 shape) | `Loaded dependency map`, flask **17/17** + sam **30/30**, exit **0** |
| ruff vs `HEAD` | `scoped_runner` **23 → 3**; `dependency_mapper` 51 → 51; `scanner` 42 → 42 |
| `check_steering_frontmatter.py` | OK — 4 pre-existing warnings (34 kept at exactly 100 lines) |
| CI/CD surface | **untouched** (`.github/`, `samconfig.toml`, `sam/`, `frontend/` diffs empty) |

**Incident status:** the 2026-12-09 false red (`Tests executed: 1 / Failed: 1` from one mixed-plane
invocation) cannot recur. Selection is plane-partitioned, each plane runs in its own child under its
own `pytest.ini`, a source change without a map is refused with the fix command, and a
collection/tooling error is reported as exit `2` — never as a failing test.

**Post-ship (T6.6) — done 2026-12-09:** `.config.kiro` is `"status": "done"` and this folder lives
in `_archive/` (steering 40), after the `test -> main` promotion (`2b788d7e`, PR #344).