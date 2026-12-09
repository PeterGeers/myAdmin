# Design Document — File size ceiling guard

**Status: In Progress (2026-12-09)** — requirements settled (`requirements.md`); this document is the
implementation design, and the "AS BUILT" notes below record where the building differed from the plan.

## Overview

One stdlib-only script, one test module, three wiring points, two doc pointers. Nothing else moves.

```
                     ┌──────────────────────────────────────────────┐
  repo tree ────────▶│ backend/scripts/check_file_length_ceiling.py │──▶ exit 0 (clean)
                     │   CEILING=800 · SCAN_ROOTS · EXCLUSIONS ·    │
                     │   ALLOW_LIST · count_lines()                 │──▶ exit 1 (violations)
                     └──────────────────────────────────────────────┘
                        ▲                 ▲                 ▲
                        │                 │                 │
             .githooks/pre-commit   pr-gate.yml      full-test-suite.yml
             (staged files)        (Static guards)   (Backend Lint & Static Analysis)
```

The script is a **pure measurement + verdict**: it never edits a file, never opens a socket, never
imports a third-party package. It mirrors `check_db_imports.py` / `check_raw_connection.py` /
`check_steering_frontmatter.py` in shape (constants at the top, a `check_file`/`scan` core, a `main`
returning an exit code, a sibling unit test), because a guard is only as trustworthy as its siblings.

## The scan set — the executable definition of "source file" (D2)

Given `SCAN_ROOTS = ("backend/src", "sam", "frontend/src")`, a path is a **source file** when ALL hold:

| Rule | Detail |
| --- | --- |
| Suffix | `.py`, `.ts`, `.tsx` |
| Not pruned directory | no path segment in `PRUNED_DIRS` = `{.venv, venv, node_modules, __pycache__, build, dist, .hypothesis, .aws-sam, tests, __tests__, __mocks__}` |
| Not pruned filename | `EXCLUDED_FILENAMES` = `{__init__.py, conftest.py}` |
| Not test-pattern | `TEST_PATTERNS` = `test_*.py`, `*_test.py`, `*.test.*`, `*.spec.*` |
| Not type-declaration | suffix `.d.ts` |
| Not allow-listed | path not a key in `ALLOW_LIST` (Requirement 2.4) |

This is the same set `prompt-code-quality.md` §1 excludes (`*/tests/*`, `__tests__`, `*.test.*`,
`*.spec.*`, `*.d.ts`, `__init__.py`, `conftest.py`, `test_*.py`, `*_test.py`) plus the global scan
excludes (`sam/**/.aws-sam/**` build output, `.venv`, `node_modules`, `__pycache__`, `build`, `dist`,
`.hypothesis`). The guard's constants are the single executable statement of the rule; the prompt keeps
the prose list only as the human-readable echo (Requirement 6.2 removes the enforcement sentence, not
the measurement).

`__mocks__` is pruned too: a mock factory is test scaffolding even when it is not named `*.test.*`.

## Line counting (D5)

```python
def count_lines(path: Path) -> int:
    """wc -l semantics: number of newline bytes (a final line without '\n' does not count)."""
    return path.read_bytes().count(b"\n")
```

Why not `len(text.splitlines())`: (a) it counts a trailing partial line, so the guard would disagree by
one with the scan's `wc -l` at exactly the boundary that matters (800 vs 801); (b) it decodes, so a
non-UTF-8 byte would raise. Counting newline bytes is cheap (a single `count` over bytes), handles CRLF
correctly (the `\n` is still counted), and never raises on encoding.

Blank lines and comments **do** count. A file is long because it is long; excluding comments would
tempt a "compress the docstrings" fix, which is not the behaviour the rule wants.

## Algorithm

```python
def scan(roots, allow_list) -> list[Violation]:
    for root in roots:                        # deterministic order: as declared
        for path in sorted(root.rglob("*")):  # sorted -> stable output
            if not is_source_file(path):      # the D2 table
                continue
            n = count_lines(path)
            if n > CEILING:
                yield Violation(path, n, n - CEILING, plane_of(path))
```

Then `report()` groups by plane, prints offenders, prints stale allow-list entries (Requirement 2.5),
prints the summary + split guidance; `main()` maps `--report-only` to exit 0 and otherwise
`0 if clean else 1`. A usage/IO error exits 2 (Requirement 3.4).

Cost: one `read_bytes()` per candidate. The roots currently hold **748** `.py` + **879** `.ts(x)` files
(measured 2026-12-09, before exclusions); expected runtime is a few hundred milliseconds warm and well
under a second cold — the same budget the sibling guards live in.

## Output contract

```
File length ceiling — 800 lines (non-test source: backend/src, sam, frontend/src)

sam (1 file over the ceiling)
  802  (over by 2)  sam/members/domain/execute_and_deliver.py

1 file over the 800-line ceiling.

How to fix — split, do not suppress:
  · extract a cohesive helper/sub-module and keep the original module as the facade, so every public
    import still resolves and behaviour is unchanged; the split seam convention lives in
    .kiro/steering/12-project-structure.md §"File size ceiling".
  · a suppression comment (# noqa / an inline exemption) is NOT an allow-list entry; a reviewed
    ALLOW_LIST entry in this script is the only sanctioned exception.
  · do not delete or shrink a test to get under the line — test files are already out of scope.
```

Grouped by plane, so a reader sees "backend 2 / sam 0 / frontend 1" without sorting by hand. The message
ends with the fix because a gate's job is to make the right action the cheapest one.

## CLI contract

```bash
python backend/scripts/check_file_length_ceiling.py                 # full scan (CI + local)
python backend/scripts/check_file_length_ceiling.py --report-only   # print, always exit 0
python backend/scripts/check_file_length_ceiling.py FILE ...        # staged-file mode (pre-commit)
```

- No args: full blocking scan, run from the repo root (the script resolves paths relative to `.`, like
  its siblings).
- Positional paths: check only those files (hook mode); a path outside the scanned roots, or one the D2
  table excludes, is silently skipped — the hook must not fail because a test file was staged.
- `--report-only` exists for the rollout (Requirement 5.4) and local triage; CI calls the blocking form.
- Unknown flag → usage on stderr, exit 2.

## Allow-list contract (Requirement 2.4/2.5)

```python
#: Reviewed exceptions — path -> (reason, line count at exemption time).
#: EMPTY at ship (Requirement 5). Adding an entry is a reviewed change; a stale entry FAILS.
ALLOW_LIST: dict[str, tuple[str, int]] = {}
```

The guard polices its own list:

| Situation | Verdict |
| --- | --- |
| Entries empty | fine |
| Entry path does not exist | **violation** — `stale allow-list entry: <path> does not exist` |
| Entry path now `<= CEILING` lines | **violation** — `stale allow-list entry: <path> is 742 lines — retire it` |
| Entry path over the ceiling | allowed; not an offender, printed once under "grandfathered" |
| Entry path is not a source file per D2 | **violation** — `<path> is not in the scan set — the entry exempts nothing` |
| Recorded count `!=` current count | warning only (the entry still exempts; drift inside a grandfathered file is expected) |

The recorded count's only job is to make the exception visible at review time.

## The one pre-existing offender (Requirement 5)

`sam/members/domain/execute_and_deliver.py` — **802** lines:

| Lines | Content |
| --- | --- |
| 1–108 | module docstring (the design-rationale block) |
| 109–572 | `ExecuteAndDeliverService`: `execute_and_deliver`, `send_ad_hoc`, `_deliver_per_recipient`, `_deliver_to_fixed` — the orchestration behaviour |
| 573–802 | pure helpers: `_recipient_field`, `_normalize_cc`, `_resolve_cc_default`, `_resolve_operation`, `_validate_operation`, `_find_named_row`, `_count_mailable`, `_resolve_address`, `_enrich_rows`, `_flatten_merge_values`, `_stable_job_id` |

Recorded seam (AS BUILT, 2026-12-09): the whole helper block (lines 572–802: `_recipient_field`,
`_normalize_cc`, `_resolve_cc_default`, `_resolve_operation`, `_validate_operation`,
`_find_named_row`, `_count_mailable`, `_resolve_address`, `_enrich_rows`, `_flatten_merge_values`,
`_stable_job_id`) moved **byte-verbatim** into
`sam/members/domain/_execute_and_deliver_helpers.py`, as the bodies of a new
`DeliveryHelpersMixin` — and `ExecuteAndDeliverService` now subclasses it:

```python
class ExecuteAndDeliverService(DeliveryHelpersMixin): ...
```

A mixin rather than loose module functions because every helper is invoked as `self._x(...)` /
`cls._x(...)`, and the helpers call each other that way (`_validate_operation` →
`cls._resolve_operation` / `cls._find_named_row` / `cls._count_mailable`). Keeping them as class
members means the bodies needed **no** `self.`/`cls.` rewrites and every call site is unchanged; the
MRO resolves them exactly as before. Same shape as
`_membership_writes_fieldconfig_public.FieldConfigPublicMixin`. The module is underscore-prefixed
(internal, like its neighbour `_delivery_models.py`); the spec proposed the unprefixed name, and this
is the recorded deviation.

Result: `execute_and_deliver.py` **802 → 581** lines; helper module 276. `ruff format` also re-wrapped
two pre-existing long call sites in the service (lines that were already over the formatter's limit)
— formatting only, no logic touched.

The seam is a recommendation, not a constraint: the hard constraints are the ceiling and zero behaviour
change. A different seam is acceptable if recorded here.

## Decisions

| # | Decision | Why | Alternative rejected |
| --- | --- | --- | --- |
| D1 | One ceiling, **800**, uniform across planes | It is the number the scan, the specs and the splits already use; per-plane numbers would need a second rulebook and invite "my plane is special" | 1000 everywhere (critical tier), or 600/800/1000 per plane |
| D2 | Source set = the scan's exclusion list, in constants | Guard and scan must never disagree about what a "source file" is | A separate `.ceilingignore` file (a second place to look; the allow-list already covers exceptions) |
| D3 | `__init__.py` and barrels excluded | A barrel's line count is an import list; splitting it relocates the list without reducing it (the `types/members.ts` barrel precedent) | Count everything (would flag legitimate barrels forever) |
| D4 | No ESLint `max-lines` / ruff line rule | ESLint covers only `frontend/src`; ruff has no file-length rule (only per-function complexity), and neither could enforce one shared number across `.py`+`.ts(x)` in three roots | Two rules, two numbers, two failure modes |
| D5 | Count newline bytes (`wc -l`) | Identical to the scan's measurement; encoding-safe; no boundary off-by-one | `splitlines()`, token counting, non-blank-line counting |
| D6 | Pre-commit included | The siblings all have it; it makes the ceiling a 5-second local signal instead of a nightly surprise | CI-only (the "forgot to run it" failure mode) |
| D7 | Gate flips to blocking only after the baseline is clean | A gate that ships red teaches people to ignore gates (steering 39's report-then-block rule) | Ship blocking, break `main` for a day |

## Correctness properties

- **P1 — Boundary exactness.** For any `n ≥ 0`, a synthetic file of `n` newline-terminated lines yields a
  violation iff `n > 800`. No off-by-one at 800/801 (D5 + the `wc -l` equivalence).
- **P2 — Classification is total and disjoint.** Every path under a scanned root is either a source file
  or rejected by exactly one D2 rule; the `PRUNED_DIRS` check runs before the suffix check, so a
  `backend/src/**/tests/fixture.py` is never counted.
- **P3 — Allow-list is sound.** A listed path is never an offender; a listed path that is no longer over
  the ceiling is always a violation (no exemption outlives its reason).
- **P4 — Report-only never fails the build.** `--report-only` exits 0 for every tree, including one full
  of offenders, while printing the identical report.
- **P5 — Determinism.** Two runs over the same tree print byte-identical output (sorted paths, declared
  root order) — so CI logs diff cleanly and a reviewer can compare runs.

## Error handling & edge cases

| Case | Behaviour |
| --- | --- |
| A scanned root is missing (e.g. a partial checkout) | exit **2** with `<root> not found — run from the repo root`; silently scanning nothing would be a false green |
| File unreadable mid-scan (`OSError`) | report the path, exit **2** (a measurement that cannot read a file must not claim "clean") |
| File disappears between `rglob` and read | skip it (a race with a build step is not a violation) |
| Empty file / no trailing newline | `count_lines` returns the newline count, so a 800-line file without a final newline counts 799 — matches `wc -l` exactly |
| CRLF line endings | counted correctly (`\n` is present) |
| Symlinks | `rglob` does not follow directory symlinks by default; a file symlink is read through, which is the `wc -l` behaviour |
| A path passed by the hook that is not in the scan set | silently skipped (Requirement 4.4) — the hook's file list is filtered by git, not by the guard |
| Duplicate positional paths | checked once (deduped) |

## Testing strategy

Per steering `34-backend-testing.md` conventions: `backend/tests/unit/test_check_file_length_ceiling.py`,
`sys.path` insert of `backend/scripts` (the `test_check_steering_frontmatter.py` pattern), `tmp_path`
synthetic trees, and `capsys` for output assertions.

| Layer | Coverage |
| --- | --- |
| Unit — boundary | 800 passes, 801 fails, 1200 fails; no-trailing-newline count |
| Unit — classification | one case per D2 rule: `*.test.tsx`, `*.spec.ts`, `__tests__/`, `__mocks__/`, `*.d.ts`, `__init__.py`, `conftest.py`, `test_*.py`, `*_test.py`, `tests/`, `.aws-sam/`, `node_modules/`, `.venv/` |
| Unit — allow-list | honoured when over; stale (missing path) fails; stale (now under) fails; non-source entry fails; count-drift warns |
| Unit — CLI | no args, `--report-only`, positional paths, unknown flag → exit 2, missing root → exit 2 |
| Unit — determinism | two runs, identical output (P5) |
| Regression | real-tree sweep asserts 0 offenders (after the split) — the 801-line tripwire |
| Mutation check | disable `> CEILING`, the exclusion prunes, the allow-list skip, and `--report-only` in turn; each must fail its own tests; restore byte-identically |

Run: `cd backend && pytest tests/unit/test_check_file_length_ceiling.py -q`; also
`python backend/scripts/check_file_length_ceiling.py` from the repo root must print the clean summary.

## Rollout & CI/CD surface (steering 40 + 43)

1. **Local only** — script + tests land first; nothing is wired, so a broken guard cannot block anyone.
2. **Baseline clean** — split `execute_and_deliver.py`; full-tree run → `0 files over`.
3. **Blocking** — one PR adds the `pr-gate.yml` step and the nightly step together, so the gate appears in
   both surfaces at once; the pre-commit entry can land in the same PR (it only adds a local signal).
4. **Branch → env** — `test` branch → TEST, `main` → PRODUCTION; this spec changes NO deploy workflow
   (`deploy-sam-*`, `deploy-frontend`) and no `samconfig.toml`, so the deploy path is untouched. The
   changed workflows are the two quality gates; the `Static guards` step is a required check on `test`
   (steering 43), so the guard becomes required automatically once it is in that step.
5. **Promote** — `test` → `main` is the production-release gate for the split + wiring, per steering 43.
6. **Bookkeeping** — flip `.config.kiro` `"status": "done"` and archive the spec folder with `git mv`
   once the release has shipped (steering 40), and trim the `myBacklog` pointer to the archive link.

## Cross-references

- Origin candidate: `.kiro/specs/myBacklog/code-file-size-ceiling-guard.md` (now a GRADUATED pointer).
- The closing record with the per-file before→after numbers:
  `.kiro/specs/code-quality-maintenance/code-quality-fixes/code-quality-fixes-2026-12-01/tasks.md`
  (task 14 + `## Completion` → "Residual ledger"); the re-measure that reopened the gap:
  `.../code-quality-fixes-2026-12-03/requirements.md` Requirement 1.
- Guard precedents: `backend/scripts/check_db_imports.py` (allow-list shape),
  `backend/scripts/check_steering_frontmatter.py` (stdlib-only, report-only tier, sibling test),
  `scripts/check_sam_config_crud.py`; their tests: `backend/tests/unit/test_check_db_imports.py`,
  `backend/tests/unit/test_check_steering_frontmatter.py`.
- Wiring: `.github/workflows/pr-gate.yml` (`Static guards`), `.github/workflows/full-test-suite.yml`
  (`Backend Lint & Static Analysis`), `.githooks/pre-commit`.
- Rule home: `.kiro/steering/12-project-structure.md` §"File size ceiling"; advisory half:
  `.kiro/specs/code-quality-maintenance/prompts/prompt-code-quality.md` dimension 1.
- Split discipline: `code-quality-fixes-2026-12-03` tasks 22–24 (byte-verbatim move + facade + green
  paired suites).