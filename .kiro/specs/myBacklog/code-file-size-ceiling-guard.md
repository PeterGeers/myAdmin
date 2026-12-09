# Backlog candidate — GRADUATED

**Status:** GRADUATED (2026-12-09) →
`.kiro/specs/code-quality-maintenance/file-size-ceiling-guard/` (`requirements.md` / `design.md` /
`tasks.md`). The enforcement plan — the scan-set rules, the reviewed allow-list contract, the
output/CLI contract, the CI wiring and the baseline split — now lives in that spec. This file is kept
only as the historical origin pointer. **Do not edit the plan here**; the single source is the spec.

## Origin (historical)

Found 2026-12-03 while closing `code-quality-fixes-2026-12-01` task 14. That spec drove the tree to
**zero** non-test source files over 800 lines (backend `src/`, `sam/`, `frontend/src/`), but nothing in
the repo *enforced* the ceiling: the scan prompt only MEASURES it
(`prompts/prompt-code-quality.md` dimension 1), and every guard script that exists checks something
else. The debt could therefore return silently with the next convenient append — exactly the failure
mode task 14 spent a cycle removing.

## The fact that justified graduating it (not just a tidy-up)

Re-measured on **2026-12-09**, six days after the "0 files > 800" claim:

| Plane | > 800 | Largest file |
| --- | --- | --- |
| `backend/src` | 0 | `routes/tenant_admin_credentials.py` 753 |
| `sam` | **1** | `members/domain/execute_and_deliver.py` **802** |
| `frontend/src` | 0 | `components/members/analytics/MemberMailCompose.tsx` 794 |

The ceiling had already reopened, quietly, through one feature PR. That is the whole case for a gate:
a measurement nobody fails on decays at the speed of the next feature.

## Cross-reference

- The graduated spec: `.kiro/specs/code-quality-maintenance/file-size-ceiling-guard/`.
- The closing record with the per-file before→after numbers:
  `.kiro/specs/code-quality-maintenance/code-quality-fixes/code-quality-fixes-2026-12-01/tasks.md`
  (task 14 + `## Completion` → "Residual ledger"); the re-measure: `...-2026-12-03/requirements.md`
  Requirement 1.
- The measurement (advisory) half stays with the scan: `prompts/prompt-code-quality.md` dimension 1.