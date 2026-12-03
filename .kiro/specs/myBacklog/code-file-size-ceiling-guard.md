# SPEC CANDIDATE: Enforce the 800-line ceiling (make the code-quality file-size rule fail, not report)

**Found 2026-12-03 while closing `code-quality-fixes-2026-12-01` task 14.** That spec drove the
tree to **zero** non-test source files over 800 lines (backend `src/`, `sam/`, `frontend/src/`), but
nothing in the repo *enforces* the ceiling: the scan prompt only MEASURES it (`prompt-code-quality.md`
dimension 1, added by task 16: files >800 + the mass in the 500-1000 band), and every guard script
that exists checks something else. So the debt can silently return with the next convenient append,
exactly the failure mode task 14 spent a cycle removing.

## Evidence (verified on 2026-12-03)

- `grep` for a line-count check across `scripts/`, `backend/scripts/` and `.github/workflows/` →
  **nothing** (no max-lines rule anywhere).
- Current state (the baseline this guard would pin): `find backend/src sam frontend/src -name '*.py'
  -o -name '*.ts' -o -name '*.tsx'`, tests/vendored excluded → **0 files > 800**. The largest are
  `MemberPivotViews.tsx` 797, `ApplicationFormBuilder.tsx` 763,
  `backend/src/routes/str_routes.py` 622 and `scalability_routes.py` 528.
- Existing enforcement pattern to copy: `backend/scripts/check_db_imports.py` /
  `check_raw_connection.py` / `check_projection_config_authorship.py` / `scripts/check_sam_config_crud.py`
  — stdlib-only, resolve scan paths relative to `.`, run from the repo root in the nightly lint job
  AND in `pr-gate.yml`'s `Static guards` step.

## Goal

A file that GROWS past 800 lines fails CI with a message naming the file, its count and the split
guidance (cohesion seam + stable public surface, per steering 37; task 14's records are the worked
examples). The 500–1000 band stays advisory (measurement only) — only the 800 ceiling is hard.

## Direction (to design in the spec)

- New `backend/scripts/check_file_length_ceiling.py`: stdlib only, scans `backend/src`, `sam`
  (excluding `sam/.aws-sam`, `tests/`), `frontend/src`; skips `*.test.ts(x)`, `__tests__`,
  `__mocks__`, `*.d.ts`, generated artifacts; prints every offender with path + line count; exits 1.
- Threshold as a module constant (`CEILING = 800`) plus an explicit, reviewed allow-list for a
  grandfathered exception — following steering 39's rule that a sanctioned site is an allow-list
  entry, never a suppression comment.
- Wire it in two places, both sub-second: the nightly lint job (next to the existing stdlib guards)
  and `pr-gate.yml`'s `Static guards` step, so a PR that pushes a file over the line is red before
  merge rather than a nightly surprise.
- Paired test: a unit test that feeds synthetic file trees (over/at/under the ceiling, test-file
  exclusion, allow-list honoured) — assert exit codes, not process output.

## Why it's a separate candidate, not another task in the closing spec

`code-quality-fixes-2026-12-01` is `Complete` (24/24 + 8/8, meta parity 24/24). Enforcement was
never in its scope (task 14 splits, task 16 measures), so adding an open task there would make the
`Complete` marker false. Small and self-contained: one script + one test + two CI steps.

## Pointers

- The closing record with the per-file before→after numbers:
  `.kiro/specs/code-quality-maintenance/code-quality-fixes/code-quality-fixes-2026-12-01/tasks.md`
  (task 14 + `## Completion` → "Residual ledger").
- Guard-script precedents: `backend/scripts/check_db_imports.py`, `scripts/check_sam_config_crud.py`;
  wiring: `.github/workflows/pr-gate.yml` (`Static guards`) and `.github/workflows/full-test-suite.yml`
  (`Backend Lint & Static Analysis`).
- Measurement half (advisory): task 16 of the same spec —
  `.kiro/specs/code-quality-maintenance/prompts/prompt-code-quality.md` dimension 1.