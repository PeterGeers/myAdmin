# Code Quality Maintenance — area overview

**Purpose**: Cross-cutting code-quality and test-suite upkeep. Two recurring families of specs — one
for the **local source-level scan**, one for the **nightly Full Test Suite triage** — plus the tooling
and prompts that drive them.

Each spec is **one cycle**: it records a point-in-time finding (the scan or CI snapshot) and the fix
tasks derived from it. A cycle's findings are a HISTORICAL snapshot and are not rewritten after the
fact — a re-measured count belongs in that cycle's own `tasks.md`, never written back over the
finding (a re-measurement is evidence about the fix, not a correction of the scan).

## `code-quality-fixes/` — local source-level scan cycles

| Spec | Status | Open | Link |
| --- | --- | --- | --- |
| 2026-06-27 | Complete | 0 | [code-quality-fixes-2026-06-27](code-quality-fixes/code-quality-fixes-2026-06-27) |
| 2026-06-29 | Complete | 0 | [code-quality-fixes-2026-06-29](code-quality-fixes/code-quality-fixes-2026-06-29) |
| 2026-08-03 | Complete | 0 | [code-quality-fixes-2026-08-03](code-quality-fixes/code-quality-fixes-2026-08-03) |
| 2026-09-03 | Complete | 0 | [code-quality-fixes-2026-09-03](code-quality-fixes/code-quality-fixes-2026-09-03) |
| 2026-10-04 | Complete | 0 | [code-quality-fixes-2026-10-04](code-quality-fixes/code-quality-fixes-2026-10-04) |
| 2026-10-15 | Complete | 0 | [code-quality-fixes-2026-10-15](code-quality-fixes/code-quality-fixes-2026-10-15) |
| 2026-10-28 | Complete | 0 | [code-quality-fixes-2026-10-28](code-quality-fixes/code-quality-fixes-2026-10-28) |
| 2026-11-12 | In Progress | 1 | [code-quality-fixes-2026-11-12](code-quality-fixes/code-quality-fixes-2026-11-12) |
| 2026-12-01 | Complete *(done)* | 0 | [code-quality-fixes-2026-12-01](code-quality-fixes/code-quality-fixes-2026-12-01) |
| 2026-12-03 | Complete *(done)* | 0 | [code-quality-fixes-2026-12-03](code-quality-fixes/code-quality-fixes-2026-12-03) |

## `full-test-suite-fixes/` — nightly Full Test Suite triage cycles

| Spec | Status | Open | Link |
| --- | --- | --- | --- |
| 2026-08-12 | Complete | 0 | [2026-08-12](full-test-suite-fixes/full-test-suite-fixes-2026-08-12) |
| 2026-08-18 | Complete | 0 | [2026-08-18](full-test-suite-fixes/full-test-suite-fixes-2026-08-18) |
| 2026-09-26 | Complete | 0 | [2026-09-26](full-test-suite-fixes/full-test-suite-fixes-2026-09-26) |
| 2026-09-27 | In Progress | 3 | [2026-09-27](full-test-suite-fixes/full-test-suite-fixes-2026-09-27) |
| 2026-09-28 | Complete | 0 | [2026-09-28](full-test-suite-fixes/full-test-suite-fixes-2026-09-28) |
| 2026-09-29 | In Progress | 3 | [2026-09-29](full-test-suite-fixes/full-test-suite-fixes-2026-09-29) |
| 2026-09-30 | Complete | 0 | [2026-09-30](full-test-suite-fixes/full-test-suite-fixes-2026-09-30) |
| 2026-10-02 | Complete | 0 | [2026-10-02](full-test-suite-fixes/full-test-suite-fixes-2026-10-02) |
| 2026-10-03 | Complete | 0 | [2026-10-03](full-test-suite-fixes/full-test-suite-fixes-2026-10-03) |
| 2026-10-04 | Complete | 0 | [2026-10-04](full-test-suite-fixes/full-test-suite-fixes-2026-10-04) |
| 2026-10-05 | Complete | 0 | [2026-10-05](full-test-suite-fixes/full-test-suite-fixes-2026-10-05) |
| 2026-10-10 | Complete | 0 | [2026-10-10](full-test-suite-fixes/full-test-suite-fixes-2026-10-10) |
| 2026-10-13 | Complete | 0 | [2026-10-13](full-test-suite-fixes/full-test-suite-fixes-2026-10-13) |
| 2026-10-15 | Complete | 0 | [2026-10-15](full-test-suite-fixes/full-test-suite-fixes-2026-10-15) |
| 2026-10-15b | In Progress | 1 | [2026-10-15b](full-test-suite-fixes/full-test-suite-fixes-2026-10-15b) |
| 2026-10-17 | Complete | 0 | [2026-10-17](full-test-suite-fixes/full-test-suite-fixes-2026-10-17) |
| 2026-10-28 | In Progress | 1 | [2026-10-28](full-test-suite-fixes/full-test-suite-fixes-2026-10-28) |
| 2026-11-18 | Complete | 0 | [2026-11-18](full-test-suite-fixes/full-test-suite-fixes-2026-11-18) |
| 2026-11-26 | Complete | 0 | [2026-11-26](full-test-suite-fixes/full-test-suite-fixes-2026-11-26) |

### How the Status / Open columns are derived

`Status` is **derived, not restated**: **Complete** = no unchecked top-level task checkbox; **In
Progress** = at least one. Only the two newest cycles additionally carry the machine-readable
`"status": "done"` in `.config.kiro` (shown in *italics*) — the flag is new, the older cycles predate
it. `Open` counts the `- [ ]` items in that spec's `tasks.md`. Re-read the spec before relying on a
row: this table is a map, and it can lag.

### Notes worth knowing before picking a row up

- **`2026-09-27` and `2026-09-29` were GREEN CI runs** — nothing to repair. Their open items are
  opportunistic *Low* follow-ups only, not CI blockers; prefer running them through
  `prompt-code-quality.md`, not as a CI runbook. 2026-09-27's **L1 (drain the SAM ruff backlog) was
  done 2026-12-04** — 493 recorded → 30 measured → 0 — which is also why SAM's lint gate is now
  **blocking in both** `pr-gate.yml` (`Backend Gate`, a required check on `test`) and the nightly
  `full-test-suite.yml`; the gate policy itself lives in `43-cicd-deploys.md`.
- **`code-quality-fixes-2026-11-12`, `full-test-suite-fixes-2026-10-15b` and `-10-28`** each hold one
  single open item.
- **`code-quality-fixes-2026-12-03`** is the newest scan and the only cycle that closed every task and
  *retired* one rather than fixing it — hex-colour retirement became a standing rule in
  [`32-frontend-ui.md`](../../steering/32-frontend-ui.md) §"Theme & Colour"; the residual is recorded
  inline in its `tasks.md`.

## Other contents (not spec cycles)

- **`Tooling upgrades/node.js/`** — Node.js runtime upgrade spec, remediating **CVE-2026-111497**
  ("Node2Shell": a Brotli-decoder buffer overflow allowing unauthenticated remote code execution).
- **`_archive/file-size-ceiling-guard/`** — turns the 800-line ceiling from a scan MEASUREMENT into a
  failing gate: `backend/scripts/check_file_length_ceiling.py` + its unit test, wired into `pr-gate.yml`,
  the nightly lint job and `.githooks/pre-commit`. Found 2026-12-03 when the tree was driven to zero;
  re-justified 2026-12-09 when one file had already reopened it (802 lines). **Complete *(done)*** —
  shipped to PRODUCTION via the `test → main` merge `7c71645e`, then archived per steering 40. Not a
  dated cycle — it is tooling, so it has no row in either table above.
- **`prompts/`** — the reusable per-cycle prompts that produce each cycle's `requirements.md`:
  `prompt-code-quality.md` (local source-level scan), `prompt-test-suite-results.md` (CI triage), and
  `prompt-security.md`.

## Conventions

Active-vs-completed placement and archiving follow steering
[`40-spec-workflow.md`](../../steering/40-spec-workflow.md) §"Spec tree, areas and status". Completed
cycles here are **not yet archived** — archiving is the last bookkeeping step of Completion and waits
for the release to ship; until then `Complete` specs sit in place with `"status": "done"` in their
`.config.kiro`. The tree index is [`.kiro/specs/README.md`](../README.md).