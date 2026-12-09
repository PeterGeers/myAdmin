# Requirements Document

Enforce the 800-line ceiling — make the code-quality file-size rule **fail CI**, not merely report a
count.

**Status: Complete (2026-12-09)** — graduated from
`.kiro/specs/myBacklog/code-file-size-ceiling-guard.md` (found 2026-12-03 while closing
`code-quality-fixes-2026-12-01` task 14). All 15 tasks done: the guard, its tests and the three gates
shipped to `test` (PR #348, merge `d9b919d0`) and to PRODUCTION (`test → main` PR #347, merge
`7c71645e`; `sam-members` verified `UPDATE_COMPLETE`). Archived per steering 40.

## Introduction

`code-quality-fixes-2026-12-01` task 14 drove the tree to **zero** non-test source files over 800
lines (backend `src/`, `sam/`, `frontend/src/`). Nothing in the repo *enforces* that: the scan prompt
MEASURES it (`.kiro/specs/code-quality-maintenance/prompts/prompt-code-quality.md` dimension 1 — files
> 800 plus the mass in the 500–800 band) and every existing guard script checks something else
(`check_db_imports.py`, `check_raw_connection.py`, `check_sam_config_crud.py`,
`check_steering_frontmatter.py`).

**The gap is not theoretical — it reopened in six days.** Re-measured on 2026-12-09 (the date this
spec was written), non-test source files over 800 lines:

| Plane | > 800 | Largest file |
| --- | --- | --- |
| `backend/src` | **0** | `routes/tenant_admin_credentials.py` 753 |
| `sam` | **1** | `members/domain/execute_and_deliver.py` **802** |
| `frontend/src` | **0** | `components/members/analytics/MemberMailCompose.tsx` 794 |

The 2026-12-03 scan recorded **0** in all three planes. The single new offender appeared with a feature
PR, silently — exactly the "next convenient append" failure mode task 14 spent a cycle removing. That
is the whole argument for this spec: a measurement nobody gates on decays at the speed of the next
feature.

## Glossary

- **Ceiling** — the hard limit: a source file MAY NOT exceed **800** lines. 800 passes, 801 fails.
- **Source file** — a `.py` / `.ts` / `.tsx` file inside the scanned roots that is not excluded by
  Requirement 2 (the exact rule set is design D2). Test files are never source files for this rule.
- **Scanned roots** — `backend/src`, `sam`, `frontend/src`. Nothing else.
- **Allow-list entry** — an explicitly REVIEWED, named exception recorded in the guard script with its
  reason and expected line count. Never a suppression comment, never a `# noqa`-style bypass (steering
  `39-backend-data-access-sam-dynamodb.md`: *"a new egress is a REVIEWED allow-list entry — never a
  suppression"*).
- **Advisory band** — every other file-length signal (files 500–800, files > 1000, and the total MASS
  in lines inside > 500-line files). Stays with the scan; it must never become a gate.

## Scope

**In scope:** one stdlib-only guard script, its unit + real-tree tests, three CI/hook wiring points,
and the one steering/prompt pointer that makes the rule discoverable.

**Out of scope (explicitly):**

- Any change to product code except the single pre-existing offender in Requirement 5.
- Enforcing a length rule on tests, `scripts/`, `.kiro/`, `docs/`, `infrastructure/` (`.kiro` already
  has its own report-only 100-line ceiling in `check_steering_frontmatter.py`).
- The 500–1000 advisory band, the > 1000 "critical" tier, and the mass metric — those stay
  measurement-only in the code-quality scan.
- A lint-tool equivalent (ESLint `max-lines`, ruff line-count rules) — see design D4.

## Requirement 1 — A file that grows past 800 lines fails the build

**User story:** as a reviewer, I want a PR that pushes a source file over the ceiling to go red before
merge, so that decomposition is a decision someone makes rather than an accident someone discovers a
cycle later.

**Acceptance criteria**

1. A new `backend/scripts/check_file_length_ceiling.py` exists at exactly that path (the scan prompt
   already names it — Requirement 6.2).
2. With no arguments it scans the scanned roots, prints **every** offender as
   `<line-count> <repo-relative-path>` plus the overage, and exits **1**. It exits **0** when no file
   exceeds 800.
3. The threshold is a single module constant (`CEILING = 800`), not a magic number repeated in prose.
4. `810`-line → 1 violation; `801`-line → 1 violation; `800`-line → 0 violations (strict `>`, matching
   the scan's "files > 800" vocabulary).
5. Line counting is identical to the scan's measurement (`wc -l` semantics: the number of newline
   characters), so the guard and the prompt can never disagree by one at the boundary (design D5).
6. Runtime is sub-second on the current tree; the script imports stdlib only (`sys`, `pathlib`, `os`),
   opens no socket, and never touches a database — the same contract as its sibling guards.

## Requirement 2 — Zero false positives: "source file" is defined once

**User story:** as a maintainer, I want the guard to name exactly the files the code-quality scan calls
source, so a split task and a red build always agree about what counts.

**Acceptance criteria**

1. Exclusions are module constants in the guard (a pruned-directory set + a filename/suffix set),
   mirroring `prompt-code-quality.md`'s global excludes and its file-length exclusion list: `*/tests/*`,
   `__tests__`, `__mocks__`, `*.test.*`, `*.spec.*`, `*.d.ts`, `conftest.py`, `test_*.py`, `*_test.py`,
   `__init__.py`, and `sam/**/.aws-sam/**` (build output), plus `.venv`, `node_modules`, `__pycache__`,
   `build`, `dist`, `.hypothesis`.
2. A 1866-line `MemberPivotViews.test.tsx` and a 17117-line
   `sam/members/.aws-sam/build/MembersLayer/python/idna/uts46data.py` produce **no** violation — both
   exist in the tree today, so these are verified cases, not hypotheticals.
3. `__init__.py` / barrel re-export files are excluded: a barrel's line count is an import list, and
   splitting it would only move the list (design D3).
4. Allow-list entries are a dict keyed by repo-relative POSIX path whose value carries a reason and the
   line count at the time of the exemption; the dict is **empty when the spec ships** (Requirement 5).
   Adding an entry is a reviewed change to a checked-in file, visible in the PR diff.
5. The guard fails when an allow-list entry names a path that no longer exists or is no longer over the
   ceiling — a stale exemption is a lie and must be retired, not left to rot (the exact failure
   `code-quality-fixes-2026-12-03` Requirement 9a C4 found in steering 39).

## Requirement 3 — The failure teaches the fix

**User story:** as the developer who just went 2 lines over, I want the error to state the count, the
overage and where the split convention lives, so the fastest available action is the right one.

**Acceptance criteria**

1. Each offender line states path, actual count and overage (`802 (over by 2)`), grouped per plane
   (backend / sam / frontend) so a reader can tell the plane at a glance.
2. The closing summary names the total offender count and points at the ONE home of the split
   convention — steering `12-project-structure.md` §"File size ceiling" — with the rule in one line:
   split along a cohesion seam, keep the original module as the facade so every public import still
   resolves, zero behaviour change.
3. The message explicitly refuses the two wrong fixes: a suppression comment is not an allow-list entry,
   and deleting a test to get under the line is not a split.
4. Exit codes are stable: `0` clean, `1` violations, `2` usage/IO error — a reader in CI must be able to
   tell a violation from a crash (design §"Error handling").

## Requirement 4 — Wired where the other stdlib guards already run

**User story:** as the maintainer of the gates, I want the ceiling check to run in the same three places
as its siblings, so it inherits their reputation and cannot be forgotten when a workflow is edited.

**Acceptance criteria**

1. **PR gate** — added to `.github/workflows/pr-gate.yml` `Static guards` step (currently
   `check_db_imports.py`, `check_raw_connection.py`, `check_sam_config_crud.py`,
   `check_steering_frontmatter.py`), run from the repo root (`working-directory: .`) because the script
   resolves its scan paths relative to `.`.
2. **Nightly** — added to the `Backend Lint & Static Analysis` job in
   `.github/workflows/full-test-suite.yml` beside the `DB abstraction guards` and
   `.kiro steering/skills guard` steps, same working directory and interpreter.
3. **Pre-commit** — `.githooks/pre-commit` runs it in staged-file mode when a staged path is a
   `.py`/`.ts`/`.tsx` under a scanned root, placed before the backend-only early exit so the hook stays a
   useful fast signal; `git commit --no-verify` remains the documented bypass (the nightly and the PR gate
   are authoritative — steering `43-cicd-deploys.md`).
4. Staged-file mode is the SAME check applied to the given paths, not a weaker one: a staged 801-line file
   fails even when the rest of the tree is clean, and a staged sub-800 file does not fail because a
   neighbour is over the ceiling.
5. Each wiring change is its own task with the workflow diff named in `tasks.md` (steering 40: CI/CD is
   part of the work, not an afterthought), and the YAML is validated (parses; the step appears once).

## Requirement 5 — The gate ships green: clean the baseline first, then block

**User story:** as the person merging this, I want the blocking flag flipped only once the tree satisfies
the rule, so the gate never starts life as a known-red check people learn to ignore.

**Acceptance criteria**

1. `sam/members/domain/execute_and_deliver.py` (**802** lines today) is reduced below the ceiling
   **before** the guard becomes blocking — by a behaviour-preserving split, not by an allow-list entry.
   Recorded seam (design §"The one pre-existing offender"): the pure static helpers at the tail of the
   class (`_flatten_merge_values`, `_resolve_address`, `_stable_job_id` and the neighbouring address /
   merge helpers, ~lines 573–802) move byte-verbatim into a sibling module that the original imports,
   leaving `ExecuteAndDeliverService`'s public surface unchanged.
2. The split keeps every existing public import resolving (the mail-delivery suites and the archived
   `Members/23 - Mail distribution in members analytics` design reference this module) and changes no
   behaviour: `sam/tests` stays green (4086 passed / 41 skipped was the 2026-12-03 baseline).
3. If — and only if — the split proves impossible without changing behaviour, the fallback is an
   allow-list entry (Requirement 2.4) carrying the reason and the count, and this spec records WHY. An
   allow-list entry is a last resort decided at review, not a convenience.
4. Only after the full-tree run is clean does the guard get added to `pr-gate.yml` /
   `full-test-suite.yml` in blocking form (steering 39: *"Introduce a guard report-only, clear the
   baseline, then flip to blocking"*). The script therefore keeps a report-only invocation
   (`--report-only`, exit 0) in its CLI contract, even though CI only ever calls the blocking form.

## Requirement 6 — The rule has exactly one documented home

**User story:** as an AI assistant or a new maintainer, I want to find the ceiling rule in steering and
the enforcement in one script, so I never re-derive a threshold from a prompt or a code comment.

**Acceptance criteria**

1. Steering `12-project-structure.md` gains a short §"File size ceiling" (≤ 10 lines, staying inside the
   file's own 100-line report-only ceiling): the 800 hard ceiling, what a source file is (pointer to the
   guard's constants as the executable definition), the reviewed allow-list rule, the split convention,
   and a pointer to the advisory half. Governance discipline (`00-index.md` §"Governance discipline")
   forbids forking the rule set — the rule is folded into the existing structure file, not a new steering
   file.
2. `prompt-code-quality.md` dimension 1 stops restating the enforcement sentence and points at this spec
   folder + `12-project-structure.md`; it keeps its advisory measurement commands and the mass metric
   (its actual job).
3. `.kiro/specs/code-quality-maintenance/README.md` lists this spec under "Other contents (not spec
   cycles)" — it is tooling, not a scan cycle, so it must not claim a dated row in either cycle table.
4. `.kiro/specs/myBacklog/code-file-size-ceiling-guard.md` becomes the GRADUATED pointer to this spec
   (the `spec02-config-builder-end-of-band-cleanup.md` precedent): origin + the one fact that validated
   the need (debt returned in six days), and no plan text — the single source of the plan is here.

## Requirement 7 — The guard is itself tested, and stays tested

**User story:** as the next person editing this script, I want a failing test to tell me which rule I
broke, so the guard cannot silently stop guarding.

**Acceptance criteria**

1. `backend/tests/unit/test_check_file_length_ceiling.py` covers, per rule, with `tmp_path` synthetic
   trees: 800 passes / 801 fails / far-over fails; each exclusion class (test files, `__tests__`,
   `__mocks__`, `*.d.ts`, `__init__.py`, `conftest.py`, `test_*.py`, `*_test.py`, `.aws-sam` build output,
   `node_modules`, `.venv`); allow-list honoured; stale allow-list entry rejected; `--report-only` exits 0
   while still printing; positional-argument (hook) mode; exit codes 0/1.
2. One test sweeps the REAL tree and asserts zero offenders, so a future 801-line file fails `pytest` too
   — the script is not the only witness (the `test_check_steering_frontmatter.py` precedent).
3. Each test is mutation-checked during implementation: disabling the rule makes exactly that test fail,
   and the source is restored byte-identically.
4. The tests need no new infrastructure: `cd backend && pytest tests/unit/test_check_file_length_ceiling.py`
   is green, and the file is picked up by the nightly `pytest tests/unit/` run.

## Out of scope for this spec

- Auto-fixing or auto-splitting a file (a guard may refuse, never rewrite).
- A frontend build-time or ESLint mirror of the rule.
- Extending the ceiling to `scripts/`, `.kiro/`, `docs/`.
- Changing the advisory band thresholds (500 / 1000) or retiring the mass metric.

## Success metrics

| Metric | Target |
| --- | --- |
| Non-test source files > 800 lines | **0**, and a PR that creates one exits 1 at the gate |
| Time added to the `Static guards` step | **< 1 s** |
| False positives on the current tree | **0** |
| Places the 800 number is stated as a rule | **1** (steering `12`); the script holds it as a constant |
| Stale allow-list entries | **0** (enforced by Requirement 2.5) |

## Risks

- **The allow-list becomes a dumping ground.** Mitigation: empty at ship, every entry carries a reason
  and a count, stale entries fail, a new entry is a reviewed diff — the discipline
  `check_db_imports.py`'s `ALLOWED_FILES` already has.
- **A guard nobody runs locally.** Mitigation: pre-commit wiring plus a one-line invocation documented in
  the script docstring and steering `12`.
- **Gate fatigue from a red nightly.** Mitigation: Requirement 5 — baseline first, block second.
- **A legitimately long TEST file misclassified as source.** Mitigation: Requirement 2.1/2.2 pin the
  exclusion rules against the real offenders (`MemberPivotViews.test.tsx` 1866,
  `membersApiService.test.ts` 1323), so the classification is evidence, not opinion.