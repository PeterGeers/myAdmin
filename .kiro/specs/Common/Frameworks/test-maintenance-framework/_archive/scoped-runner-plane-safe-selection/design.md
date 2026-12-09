# Design Document — Scoped runner: plane-safe selection & honest exit codes

**Status:** Complete & **archived** 2026-12-09 — D1–D6 approved, contract **v1 frozen** (§4), all
phases implemented and validated (evidence in `tasks.md` → `## Completion`).
**Parent:** `.kiro/specs/Common/Frameworks/test-maintenance-framework/` (Requirement 3.5 re-scoped here).

## 1. Architecture and data flow

Today the runner is a single-threaded pipeline with one selection step feeding one `pytest` child:

```text
git diff / argv files
   └─> _select_tests()  ──(map present)──> dep_map.backend[f] / dep_map.frontend[f]
                        ──(map absent)───> _fallback_tests(f) = every test_*.py in Path(f).parent
   └─> _run_backend_tests(union_of_all_backend_paths)   # ONE process, cwd = the caller's cwd
   └─> _run_frontend_tests(changed_frontend_sources)
   └─> _aggregate_counts()  # regex over stdout — the child's exit code is ignored
```

The failure is structural, not incidental:

1. **One child, two planes.** `_fallback_tests()` is parameterised by the *parent directory* of the
   changed file (`scoped_runner.py:380-402`), so a change that edits a test file selects that whole
   directory. When the change touches `backend/tests/**` **and** `sam/tests/**`, both path sets are
   concatenated into one argv (`scoped_runner.py:195`).
2. **`cwd` is not set for that child.** `_run_backend_tests` passes no `cwd` and no `PYTHONPATH`
   (`scoped_runner.py:199-211`), so neither `backend/pytest.ini` nor `sam/pytest.ini` is the one in
   effect; the repository has no root ini (`ls pytest.ini` → absent). Both planes' conftests are
   loaded per collected directory, and `sam/tests/conftest.py` installs a `sys.meta_path` finder that
   raises `ModuleNotFoundError` on any `mysql` import (`sam/tests/conftest.py:42-77`). The first
   backend module that transitively imports `mysql.connector` aborts the single process.
   **The poisoning is bidirectional and order-dependent** (verified in T0.2): whichever conftest
   loads first breaks the other plane. With backend collected first, `backend/tests/conftest.py`
   puts `backend/` at the front of `sys.path`, so a SAM test's `import scripts.onboarding` resolves
   to the `backend/scripts` package and dies with `No module named 'scripts.onboarding'`; with SAM
   collected first, the mysql guard kills backend modules instead. One process, two planes, either
   order breaks.
3. **The abort is then reported as a test failure.** `_aggregate_counts` regex-counts
   `N error` as failed (`scoped_runner.py:619-634`) and `main()` returns `1` whenever
   `tests_failed > 0` (`scoped_runner.py:906-909`); the child's return code is never consulted.
   That is exactly the observed `Tests executed: 1 / Failed: 1`.
4. **The map is unreachable from two of the three documented call sites.** `_DEFAULT_MAP_PATH` is
   repository-root-relative (`scoped_runner.py:54`) but `_load_dependency_map` resolves it with
   `Path(self._map_path)` — against the process cwd (`scoped_runner.py:494-504`). Invoked from
   `backend/` (pre-push Gate 4a, `scripts/hooks/pre-push:267-268`), the runner looks for
   `backend/backend/tests/reports/…`, finds nothing, and falls back to the directory heuristic whose
   relative paths (`backend/tests/unit/…`) also do not resolve from `backend/` — every file becomes
   untested and the step silently contributes nothing.
5. **Nothing persists the map.** `save_map()` exists (`dependency_mapper.py:387-411`) and has **zero**
   callers; the scanner builds the map in memory only (`scanner.py:307`). Combined with
   `.gitignore:81` (`backend/tests/reports/*`), the map is absent in a clean checkout, so the fallback
   is the *default* mode, not the exception.

### Target data flow

```text
changed files ──> classify plane (FLASK | SAM | FRONTEND | OTHER)
                    │
                    ├─ test file? ────────────────> exact self-selection (no map needed)
                    ├─ map loaded? ──────────────> dep_map lookup inside that plane only
                    └─ otherwise ────────────────> REFUSAL (exit 3, no child spawned)

per-plane buckets ──> at most one child per plane:
    FLASK    pytest  cwd=<repo>/backend   argv = backend paths only
    SAM      pytest  cwd=<repo>/sam       argv = sam paths only, PYTHONPATH=<repo>
    FRONTEND npx vitest --related --run   cwd=<repo>/frontend   (unchanged)

child return codes ──> per-plane outcome ──> summary + exit code (0/1/2/3)
```

The invariant that makes the failure unreachable is **P1: no child process ever receives a path from
two planes.** Everything else in this design exists to keep selection honest around that invariant.

### New/changed units (all inside `backend/scripts/test_maintenance/`)

| Unit | Change |
| --- | --- |
| `scoped_runner.Plane` (enum) | `FLASK`, `SAM`, `FRONTEND`, `OTHER` — with `classify(path)`. |
| `Selection` (dataclass) | `backend: set[str]`, `sam: set[str]`, `frontend: set[str]`, `untested: list[str]`, `refusal: str \| None`. |
| `ScopedTestRunner._select_tests` | returns `Selection` instead of a 3-tuple; no cross-plane unions. |
| `ScopedTestRunner._fallback_tests` | **removed** (superseded by exact self-selection + refusal). |
| `ScopedTestRunner._run_sam_tests` | new: the SAM-plane child (`cwd=<repo>/sam`, `PYTHONPATH=<repo>`). |
| `ScopedTestRunner._run_backend_tests` | gains `cwd=<repo>/backend`; argv unchanged otherwise. |
| `ScopedTestRunner._repo_root` | new: root derived from `Path(__file__)`, never from cwd. |
| `scoped_runner._build_and_save_map` | new shared helper: `DependencyMapper().build_backend_map()` + `save_map()`. |
| `scoped_runner --build-map` | new CLI mode: build, save, print path + entry count, exit 0. |
| `scanner --baseline` | persists the map it already builds (same helper). |
| `scoped_runner.main` | maps child return codes → `0/1/2`; refusal → `3`; per-plane summary. |
| `scripts/hooks/pre-push` Gate 4a | message split: failing tests vs refusal/tooling. |

## 2. Decisions

Each decision was a Phase 0 gate (see `tasks.md` T0.1). **All six were approved as written on
2026-12-09**, so each "Decision" line below is the accepted behaviour and `tasks.md` Phases 1–6 are
what implements it. Options and rejected alternatives are kept for reviewability; changing one now
re-opens T0.1 and the tasks that depend on it.

### D1 — Refuse instead of guessing (APPROVED 2026-12-09: refuse + exact self-selection)

**Context.** The framework's Requirement 3.5 promises "fall back to running all tests in the same
directory as the changed file". That promise is a leftover from a layout where tests sit next to
sources. In this repository, backend sources live in `backend/src/**` and their tests in
`backend/tests/**`, so the promise is *never* useful for a source-file change — and for a test-file
change it expands one edited file to a whole directory (hundreds of tests).

**Options.** (a) keep the directory fallback, splitting planes (backlog A only); (b) refuse with an
actionable message (backlog B); (c) build the map automatically on demand.

**Decision.** Refuse for any change that contains a non-test file, and run exact self-selection when
every changed file is itself a test file. (c) stays available through `--build-map`, and the refusal
message names it — auto-building was rejected because a silent multi-second scan behind a "quick"
runner hides cost and can pick up a half-written tree.

**Rationale.** A refusal is a fact the developer can act on in one command; a wrong run is a fact
they must *investigate*. The backlog's own acceptance criterion allows either, and this is the
cheapest path that is still honest.

**Consequences.** Requirement 3.5 of the framework spec is **superseded** (Req 5.3). A developer who
edits `backend/src/foo.py` and runs the runner without a map now gets exit `3` instead of an
expensive unrelated run — the intended outcome.

### D2 — One child process per plane (APPROVED 2026-12-09)

**Context.** `cwd` is per-process; the SAM import guard is process-global and installed at conftest
collection time. Any single-process scheme must therefore either drop the guard (unacceptable — it
caught a real leak, `sam/tests/conftest.py:42-49`) or reproduce both planes' import environments in
one interpreter (impossible: the flask plane *must* import `mysql.connector`, the SAM plane *must not*).

**Decision.** At most one `pytest` child per plane, each with its own `cwd`/`PYTHONPATH`, run
sequentially (not concurrently — the machine is a laptop and the two suites touch different
resources, but sequential keeps output attributable and matches today's behaviour).

**Consequences.** Selection becomes a `Selection` of per-plane buckets rather than a flat set;
aggregation becomes per-plane. Requirement 2.4 (attempt the other plane even when one fails) forces
both children to run before the exit code is computed.

### D3 — The tooling owns map creation (APPROVED 2026-12-09: `--build-map` + `--baseline`, both)

**Context.** The map is generated and gitignored, so it must be produced locally. Today only a
hand-written snippet produced it; the scanner builds it and discards it.

**Decision.** One shared helper (`_build_and_save_map`) used by the new `scoped_runner --build-map`
mode and by `scanner --baseline`. Relative map paths resolve against the repository root
(`_repo_root`), never the cwd.

**Consequences.** The pre-push invocation (`cd backend && …`) and the documented root invocation find
the same file. `--map` keeps its override role; an explicitly passed **relative** `--map` is resolved
against the repo root too, so the flag behaves identically from any cwd.

### D4 — SAM changes are reported, not mapped (APPROVED 2026-12-09)

**Context.** `DependencyMapper` maps `backend/src` → `backend/tests` and `frontend/src` →
`frontend/tests`; it contains no reference to `sam/`. Giving it one means teaching the name/import
index about the module plane's layout (and the SAM suite is the authority in CI anyway).

**Decision.** A SAM-plane source change is reported as `untested by the runner (SAM plane; run the
SAM suite)` — a reason string, not a silent omission. SAM **test** files still self-select and run in
the SAM child, which is what makes the incident's second plane runnable at all.

**Consequences.** No false "no coverage" red; the map's `untested` list is not polluted for SAM.
Mapping `sam/` becomes a separate candidate.

### D5 — Exit-code vocabulary (APPROVED 2026-12-09: 0/1/2/3)

**Context.** Pre-push treats every non-zero as a blocker, so the codes must be *distinguishable* in
their messages even where the blocking effect is the same.

**Decision.** `0` passed / nothing to run; `1` ≥1 test failed; `2` tooling error (child rc 2/3/4,
timeout, missing executable, internal); `3` refusal (no map for a non-test change). The child's
return code is authoritative; text parsing supplies only the counts.

**Consequences.** The `Failed: N` line is emitted only when a real test failed. A collection error
becomes `plane=flask: pytest could not collect (rc=2)` with exit `2` — a distinct line that names the
plane and points at the tooling, not at the change.

### D6 — Keep scoped_runner as pre-push Gate 4a (APPROVED 2026-12-09: keep + align)

**Context.** Pre-push runs 4a (scoped_runner) and 4b (a basename→test mapper) today; 4b exists
precisely because 4a could not map sources without a map. With D3 the map becomes normal, so 4a
becomes the better step.

**Decision.** Keep both. Split the failure messages: `1` → "scoped tests failed", `2`/`3` → "runner
could not scope/failed to run — this is a tooling result, not a test result". Do not delete 4b: it is
a cheap independent safety net and covers SAM-adjacent cases the map does not.

**Consequences.** Gate 4 stays a gate; its text no longer claims "CI will fail the same way" for a
tooling error (that claim was never true for exit `2`/`3`).

## 3. Selection algorithm (contract)

```python
def classify(path: str) -> Plane:            # path is repo-root-relative, '/'-separated
    if path.startswith("backend/"):  return Plane.FLASK
    if path.startswith("sam/"):      return Plane.SAM
    if path.startswith("frontend/"): return Plane.FRONTEND
    return Plane.OTHER

def is_test(path: str, plane: Plane) -> bool:
    if plane is Plane.FLASK:    return path.startswith("backend/tests/") and PurePosixPath(path).name.startswith("test_") and path.endswith(".py")
    if plane is Plane.SAM:      return path.startswith("sam/tests/")     and PurePosixPath(path).name.startswith("test_") and path.endswith(".py")
    if plane is Plane.FRONTEND: return path.endswith((".test.ts", ".test.tsx"))
    return False

def select(changed: list[str], dep_map: DependencyMap | None) -> Selection:
    for f in changed:
        plane = classify(f)
        if is_test(f, plane):
            buckets[plane].add(f)                       # exact, map-free
        elif plane is Plane.SAM:
            untested.append((f, SAM_NOT_MAPPED))        # reported, never guessed
        elif plane is Plane.OTHER:
            untested.append((f, OTHER_PATH))            # docs/config: no expectation
        elif plane is Plane.FLASK and dep_map and dep_map.backend.get(f):
            # P2: a map entry may never leave its plane (bad entry -> dropped + logged)
            buckets[FLASK].update(
                t for t in dep_map.backend[f] if classify(t) is Plane.FLASK
            )
        elif plane is Plane.FRONTEND and dep_map and dep_map.frontend.get(f):
            frontend_sources.add(f)                     # vitest --related wants the source
        else:
            unresolved.append(f)                        # a code file the map cannot resolve
    if dep_map is None and unresolved:
        return Selection(buckets, untested, refusal=NO_MAP_MESSAGE.format(map_path=..., build="…--build-map", baseline="…--baseline"))
    untested.extend((f, NO_MAPPED_TEST) for f in unresolved)   # real "no coverage" finding
    return Selection(buckets, untested, refusal=None)
```

Two rules that pseudocode encodes (and that the prose above states less bluntly): `unresolved` only
ever holds **code files in a map-covered plane** — a docs/config path is reported, never a reason to
refuse; and an inconsistent map entry (a `backend/` key pointing at a test outside `backend/`) is
dropped with a warning, so **P2 holds even for a bad map**.

Rules that fall straight out of this contract: a map entry can only ever land in the bucket of the
plane that produced it (P2); a SAM source change can never cause a backend or SAM test to run (so
the incident's trigger is unreachable); and the missing-map path either proceeds with exact
self-selection or refuses — it never expands a directory.

## 4. CLI, invocation and exit-code contract — **FROZEN v1 (T0.3, 2026-12-09)**

**Change control.** Any change to a flag name or semantics, an exit-code meaning, or a frozen summary
key **re-opens T0.3** and the tasks that depend on it (T1.2–T6.5). *Additive* summary keys are
allowed and must be recorded here; renaming or removing one is a contract change.

### Surface (what a caller may rely on)

```text
prog      : scoped_runner   (python -m backend.scripts.test_maintenance.scoped_runner)
positional: files…          changed file paths, repo-root-relative                 [kept]
--git-diff                  changed files := git diff --name-only HEAD              [kept]
--map <path>                dependency-map override                                 [kept]
--full                      complete suites; ignores positional files and the map  [kept]
--build-map                 build + persist the map, print `saved <path> (<n> entries)`, exit 0   [NEW]
```

### Mode precedence and usage errors

- `--build-map` ⇒ build-and-exit. It ignores positional files and `--git-diff`; `--map` sets the
  target path. Combined with `--full` ⇒ **usage error**.
- `--full` ⇒ complete suites (map not consulted; a `--map` given with it is accepted but unused —
  today's behaviour, kept).
- `--git-diff` ⇒ scoped run on the git-detected set; it prints `Detected <n> changed file(s) from git.`
- positional files ⇒ scoped run on those paths.
- No mode and no files ⇒ print help, exit `2` (today's behaviour, kept).
- `--git-diff` detecting **zero** files ⇒ print `No changed files detected from git diff.`, exit `0`
  (nothing to run — explicitly *not* a refusal).

### Child invocations

| Plane | argv | cwd | env |
| --- | --- | --- | --- |
| FLASK | `<py> -m pytest -x <backend paths>` | `<repo>/backend` | inherited |
| SAM | `<py> -m pytest -x <sam paths>` | `<repo>/sam` | `PYTHONPATH=<repo>:<inherited>` |
| FRONTEND | `npx vitest --related --run <sources>` | `<repo>/frontend` | inherited (unchanged) |

**No verbosity flags (learned in T4).** The child adds only `-x`; output verbosity comes from each
plane's own `pytest.ini` (`backend` sets `-v`, `sam` sets `-q`). Passing `-q` on top of
`sam/pytest.ini`'s `-q` gives `-qq`, which **deletes the summary line the counts are parsed from** —
that silently reported every SAM plane as `executed=0` until the Phase 4 acceptance run caught it. A
green child that reports no results while files were selected now logs a warning instead of a quiet
zero.

`-x` is kept: inside one plane it fails fast on the first *real* failure, which is the useful
behaviour; cross-plane pollution is gone by construction. `-p no:cacheprovider` is **not** added —
the shared `.pytest_cache` already exists and disabling it changes nothing that ails.

**Path base.** A `Selection` holds repo-root-relative paths (`backend/tests/unit/test_x.py`). At spawn
each argv path is re-based to the child's `cwd` (`tests/unit/test_x.py` for `cwd=<repo>/backend`),
because pytest resolves arguments against the cwd, not the root. Storage stays root-relative so
selection, the map and `--git-diff` all agree on one form (implemented in T2.1/T2.2; input
normalisation lands with T3.1 — without it a `cwd=backend` invocation silently collects nothing).

### Exit codes (a pure function of the per-plane outcomes)

| Code | Meaning | Derived from |
| --- | --- | --- |
| `0` | success — every plane `passed`, or nothing selected to run | all planes clean |
| `1` | **tests failed** | `failed > 0` in ≥1 plane |
| `2` | **tooling** — tests could not be run/collected, or the CLI was misused | `errors > 0` with `failed == 0`; child `rc ∉ {0,1}`; timeout (600 s per child); missing executable; internal exception; usage error |
| `3` | **refused** — scoping is impossible without a map | no usable map **and** ≥1 unresolved non-test change; computed before any spawn |

Rules that are part of the freeze:

1. `failed` / `errors` are the per-plane pytest summary counts; `rc` is that child's return code. A
   collection/session/guard error **can** arrive as `rc 1` (verified in T0.2), so the class is decided
   by `failed`/`errors` **first** and `rc` second — never by `rc` alone.
2. Precedence across planes: `2 > 1 > 0`. `3` cannot co-occur with results (no child was spawned).
3. A refusal or tooling result **must not** print `Failed: <n>`; that line is printed only when `n`
   came from real failing tests (Requirement 4.6).
4. Exit `0` is never returned while any executed child has `rc ≠ 0`.
5. A plane with **both** a red test and an error exits `1` (the table's `2` row requires
   `failed == 0`): a proven failure outranks an unrun one, and the summary still shows `errors=N`.

### Summary contract (stdout; stable keys)

```text
Scoped Test Runner — Summary
  plane=flask    selected=34  executed=34  passed=34  failed=0  errors=0  rc=0  outcome=passed
  plane=sam      selected=2   executed=0   passed=0   failed=0  errors=0  rc=-   outcome=skipped  reason=no dependency map
  plane=frontend selected=0   executed=0   passed=0   failed=0  errors=0  rc=-   outcome=skipped
  untested=backend/src/services/x.py (no mapped test)
  exit=0
```

**Frozen keys** (exact spelling, `key=value`): `plane`, `selected`, `executed`, `passed`, `failed`,
`errors`, `rc`, `outcome`, `reason`, `untested`, `exit` — i.e. the eight named at T0.3 plus the three
the T0.2 finding made necessary (`errors`, `outcome`, `untested`), plus the additive `duration` and
the per-plane `detail` (the human cause on a tooling/failed plane). **Exactly three `plane=` lines, one
per plane in the fixed order `FLASK`, `SAM`, `FRONTEND`** (`outcome=skipped` when nothing was
selected, so the shape never depends on the change); one `untested=` line per unrunnable change;
`exit=` is always the last line. Additional keys are allowed (recorded here); renames/removals are a
contract change.

- `outcome` ∈ {`passed`, `failed`, `tooling_error`, `skipped`} — it, not the parsed text counts,
  decides the exit class (design §5). A plane with no spawned child prints `rc=-`.
- Streams: results, the summary and the refusal block → **stdout**; diagnostics/logging → **stderr**;
  usage errors → help text on **stdout**, exit `2` (today's behaviour, kept).
- `--build-map` success prints exactly `saved <path> (<n> entries)` on stdout. It writes even an
  empty map (an explicit request, and the count says so); **`scanner --baseline` skips** an unbuilt
  or empty map, because an empty artifact would silently downgrade later runs from "refuse" to
  "no mapped test".
- Refusal block (stdout, exit `3`), verbatim shape:
  `REFUSED: no dependency map at <path>; build it with 'python -m backend.scripts.test_maintenance.scoped_runner --build-map' (or '… .scanner --baseline')`

### Caller obligations (pre-push today, anything else later)

- Callers may rely on the four exit codes and on `outcome=`; they must **not** assume "non-zero ⇒
  tests failed" (that assumption is what made the 2026-12-09 false red expensive) and must not claim
  "CI will fail the same way" for `2`/`3`.
- The documented invocations in steering 34 stay valid: `--git-diff` and `--full`.

## 5. RunResult and aggregation

`RunResult` gains per-plane fields and a refusal reason; the public `run()` signature stays
(`changed_files`, `full`) so callers (pre-push) need no change:

```python
@dataclass
class PlaneResult:
    plane: Plane
    selected: int = 0
    executed: int = 0
    passed: int = 0
    failed: int = 0                  # real test failures (parsed)
    errors: int = 0                  # collection/session/guard errors (parsed)
    returncode: int | None = None
    outcome: str = "skipped"         # passed | failed | tooling_error | skipped (T4.2)
    detail: str = ""
    process: subprocess.CompletedProcess | None = None   # kept for RunResult.backend_result

@dataclass
class RunResult:
    backend_result: subprocess.CompletedProcess | None = None    # compat
    frontend_result: subprocess.CompletedProcess | None = None   # compat
    planes: list[PlaneResult] = field(default_factory=list)
    untested_changes: list[str] = field(default_factory=list)   # T4.3 adds the reasons
    refusal: str | None = None
    exit_code: int = 0               # set by the runner (3 on refusal); T4.2 adds 1/2
    duration_seconds: float = 0.0
    # tests_executed / tests_passed / tests_failed are read-only properties that
    # aggregate over `planes` (tests_failed includes errors until T4.2 splits them)
```

**Shipped in T2** — differences from the first sketch, all additive: the counts split
`failed`/`errors` (needed by §4 rule 1), and `process` keeps the `RunResult.backend_result` /
`frontend_result` compatibility fields populated for existing readers.

Aggregation rules: counts still come from the existing pytest/vitest text parsers
(`_parse_pytest_summary`, `_parse_vitest_summary`) because they are proven, but `outcome` comes from
`returncode`: `0 → passed`, `1 → failed`, anything else (or a spawn/exception path) →
`tooling_error`. A plane whose `returncode` is `None` because no child was spawned is `skipped`.

## 6. Correctness properties under test

| ID | Property | How it is asserted |
| --- | --- | --- |
| **P1** | For any changed-file set, no child argv contains paths from two planes. | Hypothesis over generated path lists + a recording fake `subprocess.run`: assert per-argv plane prefix set size ≤ 1. |
| **P2** | Every selected test path lies in the bucket's plane root (`backend/tests/`, `sam/tests/`, frontend test suffixes) — including when the map itself is inconsistent. | Assert over generated maps + changed files, with an injected SAM test planted as a `backend/` map value (T1.5; mutation-checked). |
| **P3** | No map + any non-test change ⇒ exit `3`, zero `subprocess.run` calls. | Fake-runner call-count assertion. |
| **P4** | Selection/exit identical from any cwd. | Parametrise the module's `_repo_root`; simulate cwd by monkeypatching `os.getcwd` and re-resolving; assert equal `Selection` and equal resolved map path. |
| **P5** | `failed > 0` ⇒ exit `1` with a `Failed:` line; an `errors`-only run (any rc, incl. `1`) or rc ∉ {0,1} ⇒ exit `2` with no `Failed:` line; clean run ⇒ exit `0`. | Fake `CompletedProcess(returncode=n, stdout=…)` per case (rc `1`+`1 failed`, rc `1`+`1 error`, rc `2`, rc `0`), assert `main()` return + captured stdout. |

Plus concrete regression tests (not properties): the 2026-12-09 shape — changed
`backend/tests/unit/test_maintenance/test_x.py` + `sam/tests/test_y.py`, no map ⇒ **two** children,
one per plane, `backend`-only argv and `sam`-only argv; and with a map ⇒ the paired-file selection
equals today's map-driven result.

## 7. Error handling

| Situation | Detection | Behaviour |
| --- | --- | --- |
| Map absent | `Path.is_file()` on the resolved path | exact self-selection or refusal `3` |
| Map unparseable | `json.JSONDecodeError` / `KeyError` / `TypeError` | treated as absent (as today) + refusal message says "unusable" |
| pytest missing | `FileNotFoundError` on spawn | `2`, `plane=…: pytest not found` |
| Timeout | `subprocess.TimeoutExpired` (`_TEST_TIMEOUT=600`) | `2`, names plane + timeout |
| Child rc `2/3/4` | `CompletedProcess.returncode` | `2`, `could not run/collect (rc=n)` — never `Failed:` |
| Collection/guard error reported as rc `1` | parsed summary has `N error` and `0 failed` (verified in T0.2) | `2`, `could not run/collect (rc=1, N errors, 0 failed)` |
| One plane fails, other passes | per-plane results | both reported; exit = precedence (`2`>`1`>`0`) |
| `--build-map` cannot write | `OSError` from `save_map` | `2` with the target path and the dir it could not create |

## 8. Testing strategy

- **Unit** (`backend/tests/unit/test_maintenance/test_scoped_runner.py`, real files in `tmp_path`):
  classification, exact self-selection, refusal, map-path resolution, `--build-map` persistence,
  summary text, exit-code mapping.
- **Property** (`…/test_scoped_runner_props.py`, Hypothesis — the file and its profile already exist):
  P1–P5 as above; every property must fail on the pre-change code (Req 5.5) — verified by running the
  new suite against `git stash`-ed source once in T1.4/T4.4.
- **Integration-ish** (no DB, tmp trees): a two-plane change with a fake `pytest` script on `PATH`
  that echoes its `cwd`/argv, asserting the children's `cwd` values are `<repo>/backend` and
  `<repo>/sam`.
- **Not tested**: the real `pytest`/`vitest` binaries' behaviour; the frontend selection strategy;
  `sam/tests/conftest.py` (its guard is the reason the design is shaped this way, not a unit under
  change).

## 9. Compatibility, rollout and risks

**Backward compatibility.** `ScopedTestRunner.run(changed_files, full)` keeps its signature and its
`RunResult` (aggregate counters kept as properties). `--full` is untouched. The `--git-diff` and
positional-file modes keep their meaning; only what they *resolve to* changes.

| Risk | Why it matters | Mitigation |
| --- | --- | --- |
| Refusal annoys a developer mid-task | they expected a run, got exit `3` | the message carries the exact two commands; `--build-map` is sub-second for `backend/src`…`backend/tests` |
| Pre-push now blocks on a refusal that used to "pass" silently | Gate 4a used to be a no-op from `backend/`; after D1/D3 it refuses without a map | T5.1 message split + T5.2 documentation of the one-time `--build-map`; 4b still guards the push |
| Stale map silently mis-scopes | map is a generated snapshot; renamed files linger | `--build-map` prints the entry count; `generated_at` is in the JSON; refusal message tells the user to rebuild when entries look wrong. Staleness detection beyond this is out of scope |
| SAM source changes get less local coverage than before | today they *sometimes* ran `sam/tests` via the accident; after D4 they are reported untested | the SAM suite in CI is the authority (steering 35/43); the runner says so explicitly instead of pretending |
| Sequential per-plane children double wall-clock on mixed changes | mixed changes are rarer than single-plane ones | acceptable; parallelism would interleave output and complicate the exit-code aggregation |
| `PYTHONPATH` prepend leaks into the SAM child's imports | could re-mask a leak | the guard is a `sys.meta_path` finder, so it wins over `PYTHONPATH` resolution — verified by the guard's own design (`sam/tests/conftest.py:52-64`) |

**Rollout.** Single change set (tooling only, no runtime surface). Order: selection (Phase 1) →
invocation (Phase 2) → map lifecycle (Phase 3) → exit codes/refusal (Phase 4) → hook + docs (Phase 5).
Phases 1–2 alone already make the incident unreachable; 3–4 make the tool *useful* and *honest*.
No branch→env deploy path is triggered (no `backend/src/**`, `sam/**`, `frontend/src/**`,
`samconfig.toml` or workflow change — steering 43); the per-PR static gates and the nightly Full Test
Suite remain the gates that judge this change.

**Alternatives rejected.** (i) Adding `sam` to the dependency map now — grows the spec and the mapper
risk for no acceptance-test gain. (ii) Dropping the SAM tests from selection whenever the map is
missing (silent narrowing) — that hides coverage loss; refusal is louder and safer. (iii) Wrapping
`pytest` in `-p no:cacheprovider --import-mode=importlib` to dodge the conftest clash — treats the
symptom and breaks backend test import conventions.

## 10. Cross-references

- Parent framework: `.kiro/specs/Common/Frameworks/test-maintenance-framework/` —
  `requirements.md` Requirement 3 (3.5 superseded here), `design.md` (fallback table), `tasks.md`.
- Origin + evidence: `.kiro/specs/myBacklog/scoped-runner-cross-plane-fallback.md` (graduated
  pointer), incident `.kiro/specs/Members/05 - projection-status-banner-truth/tasks.md` T5.5.
- Code: `backend/scripts/test_maintenance/scoped_runner.py`,
  `backend/scripts/test_maintenance/dependency_mapper.py`,
  `backend/scripts/test_maintenance/scanner.py`, `sam/tests/conftest.py`, `backend/pytest.ini`,
  `sam/pytest.ini`, `scripts/hooks/pre-push` (Gate 4), `.gitignore:81`.
- Rules: steering `34-backend-testing.md` (Test Maintenance Framework section),
  `43-cicd-deploys.md` (nightly FTS = authoritative gate), `41-shell-environment.md` (command forms),
  `40-spec-workflow.md` (this spec's lifecycle).