# Implementation Plan: File size ceiling guard

## Overview

Turn the 800-line ceiling from a scan measurement into a failing gate. Effort: **S** ≤ 30 min /
**M** ≤ 2 h / **L** > 2 h. Total ≈ 1 day, most of it the one split.

**Status: Complete (2026-12-09)** — 15 of 15 tasks done; shipped to `test` then PRODUCTION and archived.

Ordering rationale: the script and its tests come first so the baseline can be MEASURED with the real
tool; the split (task 4) clears the only offender; only then do the blocking gates land (tasks 7–9 →
design D7 / Requirement 5.4). Wiring before the split would ship a red required check.

Verification baseline for every task below (run from the repo root, bash per steering 41):

```bash
python backend/scripts/check_file_length_ceiling.py            # the guard
cd backend && pytest tests/unit/test_check_file_length_ceiling.py -q
cd sam && python -m pytest tests -q                            # the split's proof
```

## Execution log (2026-12-09)

Done and verified this session — every claim below is backed by a run, not inference:

- **1 (guard): DONE.** `backend/scripts/check_file_length_ceiling.py` (345 lines): `CEILING = 800`,
  `SCAN_ROOTS`, `PRUNED_DIRS`, `EXCLUDED_FILENAMES`, `TEST_PATTERNS`, an EMPTY `ALLOW_LIST`, `count_lines`
  by newline bytes, `is_source_file` (the D2 table), `scan` / `check_paths` / `stale_allow_list` /
  `report` / `main`. Full-tree run: **0.215 s**, exit 0; on the pre-split tree it reported exactly one
  offender (`sam/members/domain/execute_and_deliver.py` 802, over by 2) and exited 1.
- **2 + 3 (tests): DONE.** `backend/tests/unit/test_check_file_length_ceiling.py` — **65 tests green in
  0.31 s**: the 800/801/1200 boundary + the no-trailing-newline count, one case per classification rule,
  the allow-list contract (honoured / missing / now-under / non-source / drift-warns), hook mode,
  determinism, the CLI exit codes (0/1/0-with-`--report-only`/2/2), and the real-tree sweep.
- **4 (split): DONE.** `sam/members/domain/execute_and_deliver.py` **802 → 581** lines: the whole helper
  block moved byte-verbatim (a script asserted the slices) into the new
  `sam/members/domain/_execute_and_deliver_helpers.py` (276) as `DeliveryHelpersMixin`, and
  `ExecuteAndDeliverService` now subclasses it — every `self._x` / `cls._x` call site unchanged, `cls`
  resolving through the MRO exactly as before. Verified: full `pytest sam/tests` **rc=0** (no failures;
  the mail-delivery subset 577 green on its own), `ruff check` + `ruff format --check` clean under
  `backend/ruff.toml`, guard → 0 offenders. Deviation recorded in `design.md` (§"The one pre-existing
  offender"): the module is `_execute_and_deliver_helpers.py` (underscore-internal, like its neighbour
  `_delivery_models.py`) and the shape is a mixin, not loose functions.
- **5 (real-tree sweep): DONE.** `TestRealTree::test_repo_tree_has_no_offender` + five real exclusion
  cases (`MemberPivotViews.test.tsx` 1866, `membersApiService.test.ts` 1323, the `.aws-sam` `idna`
  build copy, a barrel `__init__.py`, this test file itself).
- **6 (mutation check): DONE.** Four mutations, each failing exactly its own tests and nothing else —
  `>` → `>=` (1 failed), pruning the `tests` segment (3 failed), ignoring the allow-list (1 failed),
  `--report-only` returning 1 (1 failed); the source was restored **byte-identical** (sha256 match).
- **7 + 8 + 9 (gates): DONE.** `pr-gate.yml` `Static guards` gains the command (one occurrence);
  `full-test-suite.yml` gains a named `File length ceiling guard` step with the why-comment;
  `.githooks/pre-commit` gains the staged-source block before the backend-only early exit (so a
  frontend-only commit is still checked). Verified: `sh -n .githooks/pre-commit` clean, both YAMLs
  parse, one occurrence in each file, and hook mode (`... backend/src/app.py <a test file> ...`) prints
  `OK — 0 files` and exits 0.
- **10 (steering 12): DONE.** §"File size ceiling" added (53 → 65 lines, inside the 100-line report-only
  ceiling); it names only extant artefacts, so the front-matter guard's rule (e) passes for the file.
- **11 (scan prompt): DONE.** `prompt-code-quality.md` §1 now points at the script + steering 12 + this
  spec, keeps the advisory commands and the mass metric, and adds the "if the scan sees > 800 the guard
  is broken" line. Nothing under `code-quality-maintenance/` references the `myBacklog` path any more.
- **12 (indexes + pointer): DONE.** Area README lists the spec under "Other contents (not spec cycles)"
  (both cycle tables untouched); the `myBacklog` file is the GRADUATED pointer with no plan text.
- **13 (release verification): DONE.** Guard clean from the repo root; the new test module **65 passed**
  standalone and beside its sibling guard suites (**149 passed** with the db-imports / raw-connection /
  steering-frontmatter modules); `sam/tests` rc=0; both workflows parse; the hook passes `sh -n`; the
  exact `Static guards` step (all five commands in `pr-gate.yml` order) exits 0.
  Measured caveat, corrected: the full `pytest tests/unit/` run is NOT hung — it is SLOW, because
  `test_initial_admin_preservation.py` alone takes **223 s** (13 Hypothesis property tests at
  `max_examples=30`, `deadline=None`) and the run therefore sits at ~34 % for minutes. All 65 of this
  spec's tests PASS inside that run (verified with `-v`: the 65 PASSED lines precede the slow file).
- **Cross-spec repair found while verifying (2026-12-09): DONE.** The steering guard was RED on a
  pre-existing, unrelated defect: `33-frontend-testing.md` still included
  `test-maintenance-framework/frontend/vitest-guide.md` after that guide was moved to
  `test-maintenance-framework/_archive/frontend/`. The include was repointed to the archived path (and
  the two historical path references in `chakra-test-mock-framework/{design,tasks}.md` updated with it),
  so `check_steering_frontmatter.py` is now **`OK (all files checked, 4 over-ceiling warning(s))`** with
  **0 violations** — the four warnings are the pre-existing always-on budget list, not defects.
- **Stray duplicate removed (2026-12-09).** `.kiro/specs/myBacklog/_archive/code-file-size-ceiling-guard.md`
  (an untracked CRLF copy of the pre-graduation candidate) was deleted: the GRADUATED pointer at
  `.kiro/specs/myBacklog/code-file-size-ceiling-guard.md` is the single surviving entry, so no duplicate
  plan text remains.
- **14 (promote `test` → `main`): DONE (2026-12-09).** Landed on `test` as PR **#348** (merge commit
  `d9b919d0`), whose `Backend Gate` ran the new guard green on CI; the TEST deploy of the split
  succeeded (`Deploy SAM Members`, 1 m 33 s). The promotion rode the already-open `test → main` PR
  **#347**, merged by the owner as **`7c71645e`** (22:40 UTC) after all 13 checks went green, with the
  release contents recorded as a comment on that PR. PRODUCTION verified, not assumed:
  `aws cloudformation describe-stacks --stack-name sam-members --profile nonprofit-deploy` →
  **`UPDATE_COMPLETE`** (22:41:41 UTC); `Deploy SAM Members` (main) success; `Deploy Frontend to GitHub
  Pages` success (a no-op rebuild — the only frontend edits were the two `@see` comments);
  `CodeQL Advanced` on `main` success. Backend/Railway is a manual deploy and changed nothing runtime
  (the guard is CI-only).
- **15 (completion bookkeeping): DONE (2026-12-09).** `.config.kiro` → `"status": "done"`, the three
  documents → `Complete`, and the folder `git mv`-ed to
  `.kiro/specs/code-quality-maintenance/_archive/file-size-ceiling-guard/` (steering 40: archiving is
  the last bookkeeping step, and the release has shipped). The `myBacklog` pointer now points at the
  archive; the area README row was repointed to the archived path.

## Phase 1: The guard and a clean baseline (tasks 1–6)

- [x] 1. **Write the ceiling guard.** [M]
  File: new `backend/scripts/check_file_length_ceiling.py`.
  Action: module docstring in the house style of `check_steering_frontmatter.py` (why the rule exists,
  the 2026-12-03 → 2026-12-09 reopening as the motivating evidence, usage, exit codes); constants
  `CEILING = 800`, `SCAN_ROOTS = ("backend/src", "sam", "frontend/src")`, `PRUNED_DIRS`,
  `EXCLUDED_FILENAMES`, `TEST_PATTERNS`, `ALLOW_LIST = {}`; `count_lines()` by newline-byte count (design
  D5); `is_source_file()` implementing the design D2 table (prune dirs before suffix); `scan()`,
  `report()` (per-plane grouping, overage, stale allow-list block, fix guidance naming
  `.kiro/steering/12-project-structure.md`), `main()` with `--report-only` and positional paths;
  `__all__` for the public surface.
  Verification: `python backend/scripts/check_file_length_ceiling.py --report-only` prints exactly one
  offender (`sam/members/domain/execute_and_deliver.py` 802) and exits 0; the blocking form exits 1;
  `python -c "import ast,sys; ast.parse(open(...).read())"` clean; observed runtime < 1 s
  (`time python backend/scripts/check_file_length_ceiling.py --report-only`).

- [x] 2. **Unit tests: boundary + classification.** [M]
  File: new `backend/tests/unit/test_check_file_length_ceiling.py`.
  Action: `tmp_path` trees + `sys.path` insert of `backend/scripts` (the
  `test_check_steering_frontmatter.py` pattern). Boundary: 800 passes, 801 fails, 1200 fails, and the
  no-trailing-newline count. Classification: one case per D2 rule (`*.test.tsx`, `*.spec.ts`,
  `__tests__/`, `__mocks__/`, `*.d.ts`, `__init__.py`, `conftest.py`, `test_*.py`, `*_test.py`, `tests/`,
  `.aws-sam/`, `node_modules/`, `.venv/`).
  Verification: `cd backend && pytest tests/unit/test_check_file_length_ceiling.py -q` green; the
  classifier cases assert BOTH that the excluded file is absent from the violation list AND that a
  sibling over-ceiling source file in the same tmp tree IS listed (a bare "no violations" assertion
  would pass if the scan silently found nothing).

- [x] 3. **Unit tests: allow-list, CLI, determinism.** [S]
  File: same test module.
  Action: allow-list honoured when over the ceiling; stale entry (missing path) fails; stale entry (now
  under) fails; non-source entry fails; recorded-count drift warns only. CLI: no args, `--report-only`
  (exit 0 while printing), positional paths, unknown flag → exit 2, missing root → exit 2 (monkeypatch
  `SCAN_ROOTS` into a tmp dir). Determinism: two runs byte-identical (P5).
  Verification: same pytest command green; `capsys` assertions pin the exit-code mapping, not just the
  text.

- [x] 4. **Split `execute_and_deliver.py` under the ceiling.** [M]
  File: `sam/members/domain/execute_and_deliver.py` (**802**) + new
  `sam/members/domain/execute_and_deliver_values.py`.
  Action: move the pure-helper tail (design §"The one pre-existing offender": `_recipient_field`,
  `_normalize_cc`, `_resolve_cc_default`, `_resolve_operation`, `_validate_operation`,
  `_find_named_row`, `_count_mailable`, `_resolve_address`, `_enrich_rows`, `_flatten_merge_values`,
  `_stable_job_id`) with a script that asserts the slices reconstruct the original — byte-verbatim, no
  retyping — and keep `ExecuteAndDeliverService` working through thin delegation (or a barrel with an
  explicit `__all__`). No signature, no behaviour, no log-line change.
  Verification: `wc -l sam/members/domain/execute_and_deliver.py` < 800 (target ≈ 650);
  `cd sam && python -m pytest tests -q` green (was 4086 passed / 41 skipped on the 2026-12-03 baseline);
  `ruff check` + `ruff format --check` clean on both files under `backend/ruff.toml`; an AST surface
  sweep (temporary) shows every name the pre-split module defined is still reachable through it;
  `python backend/scripts/check_file_length_ceiling.py` → 0 offenders, exit 0.

- [x] 5. **Real-tree regression test.** [S]
  File: `backend/tests/unit/test_check_file_length_ceiling.py`.
  Action: one test runs the guard's full scan against the REAL repo root (`Path(__file__).parents[3]`)
  and asserts zero offenders — the tripwire that fails `pytest` too if someone re-grows a file.
  Verification: green on the current tree; temporarily append 900 filler lines to a scratch copy of a
  source file and confirm the test's scan reports it (revert immediately, `git status` clean).

- [x] 6. **Mutation-check the suite.** [S]
  File: the test module only (no source change survives this task).
  Action: in turn disable `> CEILING` (→ `>=`), drop the `tests` prune, drop the allow-list skip, and
  force `--report-only` to exit 1; each must fail its own tests and nothing else.
  Verification: four mutation runs recorded in the task note; every mutation reverted and the script
  restored byte-identically (`git diff --stat backend/scripts/check_file_length_ceiling.py` empty).

## Phase 2: The gates (tasks 7–9 — one PR, after the baseline is clean)

- [x] 7. **PR gate.** [S]
  File: `.github/workflows/pr-gate.yml` (`Static guards` step, currently lines 59–65).
  Action: append `python backend/scripts/check_file_length_ceiling.py` to the step's `run:` block;
  `working-directory: .` unchanged.
  Verification: `python -c "import yaml; yaml.safe_load(open('.github/workflows/pr-gate.yml'))"` parses;
  `grep -c 'check_file_length_ceiling'` → 1; `Static guards` is a required check on `test` (steering 43),
  so a PR that pushes a file to 801 lines goes red at that step.

- [x] 8. **Nightly.** [S]
  File: `.github/workflows/full-test-suite.yml` (`Backend Lint & Static Analysis` job — beside the
  `DB abstraction guards` step ~67–71 and `.kiro steering/skills guard` ~79–81).
  Action: its own named step (`File length ceiling guard`) with `working-directory: .` and a one-line
  comment naming this spec and the reason (a length measurement nobody gates on decays — the 802-line
  reopening).
  Verification: YAML parses; the step appears once; a local dry run of the same command is green.

- [x] 9. **Pre-commit (staged files).** [S]
  File: `.githooks/pre-commit`.
  Action: before the backend-only early exit (the steering guard's placement pattern, ~lines 45–60),
  collect staged `.py`/`.ts`/`.tsx` under `backend/src/`, `sam/`, `frontend/src/`
  (`git diff --cached --name-only --diff-filter=ACM`), skip when empty, else run the guard with those
  paths through the existing venv-interpreter fallback (`KPY`); print the same "commit blocked /
  `--no-verify`" tail as the siblings.
  Verification: `sh -n .githooks/pre-commit` clean; stage a scratch 801-line source file and confirm the
  hook blocks, then park it and confirm the hook passes (nothing left behind in the tree).

## Phase 3: One documented home (tasks 10–12)

- [x] 10. **Steering 12 — the rule.** [S]
  File: `.kiro/steering/12-project-structure.md` (53 lines today; the added section stays ≤ 10 lines so
  the file remains inside `check_steering_frontmatter.py`'s 100-line report-only ceiling).
  Action: new §"File size ceiling" — 800 hard ceiling on non-test source (`backend/src`, `sam`,
  `frontend/src`); the executable definition of "source file" lives in the guard's constants; a reviewed
  allow-list entry is the only exception (never a suppression comment); split along a cohesion seam and
  keep the original module as the facade; the 500–800 band + mass metric stay advisory in
  `prompt-code-quality.md` §1.
  Verification: `python backend/scripts/check_steering_frontmatter.py` → 0 violations, 0 over-ceiling
  warnings; every artefact the file names still exists (the guard path is now real, so rule (e) passes).

- [x] 11. **Scan prompt points at the rule, keeps the measurement.** [S]
  File: `.kiro/specs/code-quality-maintenance/prompts/prompt-code-quality.md` (~lines 25–33).
  Action: replace the pointer to the `myBacklog` candidate with this spec folder + steering `12`; drop
  the duplicated enforcement rationale; keep the advisory commands, the 500–1000 / > 1000 / > 800
  counters and the mass metric verbatim.
  Verification: the prompt names the guard, steering `12` and this spec folder, and no longer points at
  the `myBacklog` candidate; the advisory commands, the 500–1000 / > 1000 / > 800 counters and the mass
  metric are unchanged.

- [x] 12. **Indexes and the graduated pointer.** [S]
  Files: `.kiro/specs/code-quality-maintenance/README.md` (new bullet under "Other contents (not spec
  cycles)" — tooling, not a dated scan cycle); `.kiro/specs/myBacklog/code-file-size-ceiling-guard.md`
  (GRADUATED pointer per the `spec02-config-builder-end-of-band-cleanup.md` precedent: status line +
  origin + the one validated fact — the ceiling reopened from 0 to 1 in six days — and no plan text).
  Verification: the area README's two cycle tables are untouched; the pointer file contains no task or
  design content (`grep -c 'ALLOW_LIST\|CEILING'` → 0); `.kiro/specs/README.md` needs no edit (it maps
  areas, not individual specs).

## Phase 4: Release (tasks 13–15)

- [x] 13. **Pre-release verification.** [S]
  Action: full local gate rehearsal — guard clean on the repo root; the new pytest module green inside
  `pytest tests/unit/`; the `sam` suite green after the split; both changed YAMLs parse; `sh -n` on the
  hook; `python backend/scripts/check_steering_frontmatter.py` clean.
  Verification: every command's exit code recorded in the task note (0 for all); the guard's blocking form
  run on a deliberately over-ceiling scratch copy exits 1, and the copy is then removed.

- [x] 14. **Promote `test` → `main`.** [S]
  Action: land phases 1–3 on `test`, confirm the PR gate and the nightly are green there, then promote per
  steering `43-cicd-deploys.md`. This spec changes NO deploy workflow, `samconfig.toml` or IAM wiring —
  the changed files are two quality-gate workflows + a hook + a script + tests + docs.
  Verification: `test` and `main` CI green; the `Static guards` step log shows the ceiling command; the
  nightly's `File length ceiling guard` step log shows `0 files over the 800-line ceiling`.

- [x] 15. **Completion bookkeeping.** [S]
  Files: this folder's `.config.kiro`, the folder itself, `.kiro/specs/myBacklog/code-file-size-ceiling-guard.md`.
  Action: set the top-of-file status to `Complete`, flip `.config.kiro` to `"status": "done"`, and — only
  once the release has shipped (steering 40: archiving is the last bookkeeping step) — `git mv` the folder
  into `.kiro/specs/code-quality-maintenance/_archive/`, repoint the area README row, and trim the
  `myBacklog` pointer to the archive link.
  Verification: `done` agrees with `Complete`; the area README link resolves; the `myBacklog` file survives
  only as a pointer (no duplicate plan text anywhere in the tree).

## Dependencies

- 2, 3 → 1. 5 → 4 (a real-tree sweep cannot pass while 802 > 800). 6 → 2, 3.
- 7, 8, 9 → 1 and 4 (never wire blocking before the baseline is clean — Requirement 5.4 / D7).
- 10 → 1 (the steering text names the script's constants); 11, 12 → 10.
- 13 → 1–12; 14 → 13; 15 → 14.

## Out of scope (do not drift into it)

Auto-splitting, ESLint/ruff equivalents, a ceiling on `scripts/`/`.kiro/`/`docs/`, or changing the
advisory band (500 / 1000) — see `requirements.md` §"Out of scope for this spec".