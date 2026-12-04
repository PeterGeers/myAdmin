---
inclusion: auto
---

# Spec Reference Guide

Load with `#specs-reference` when creating or managing specs.

## Progress tracking

Status at the top of a spec doc: `Draft` (created) → `In Progress` (active) → `Ready for
Implementation` (design approved) → `Complete` (all tasks done); plus `✅ ALL DECISIONS MADE` when
analysis is settled. Task markers: `- [ ]` not started, `- [x]` / `- ✅` done, `- ❌` blocked/failed.

## Phase organisation

```markdown
## Phase 1: Foundation (3-4 days)
- [x] Task 1
- [ ] Task 2
```

## Cross-referencing

Between specs (`.kiro/specs/Common/Railway migration/TASKS.md` — Phase 2.6; related
`.kiro/specs/Common/templates/analysis.md`), to code (`backend/src/services/template_service.py`,
tests `backend/tests/unit/test_template_service.py`), and to docs (`backend/templates/README.md`).

## Common patterns

- **Multi-phase implementation:** Foundation → Core → Integration → UI → Testing → Deployment.
- **Decision documentation:** Context (why) → Options → Decision → Rationale → Consequences.
- **Testing strategy per spec:** unit requirements, integration scenarios, API cases, E2E flows,
  acceptance-criteria validation.

## Lifecycle

`Draft → In Progress → Ready for Implementation → Complete` (archive per steering 40); each step:
create → analyse/decide → design/review/approve → implement/test → deploy.

## Finding relevant specs

By domain (`Common/` auth+infra, `FIN/` financial, `STR/` rental), by feature (search folder names), by
status (README header), by cross-reference (links from related specs/code comments).

## Multi-tenant platform specs (reasoning vs rules vs decisions)

`.kiro/specs/Common/Serverless-applications/multi-tenant/` has three layers — keep them distinct:

- **Analysis** (`Analysis/`, start at `overall_roadmap.md`) — the reasoning and open decisions (the
  *why*).
- **ADRs** (`docs/decisions/`) — the durable, append-only decision log (supersede, never rewrite).
  The settled model is **ADR 0003** (myAdmin is the platform base; evolve in place; import apps as
  SAM-backed modules), superseding 0001/0002.
- **Steering** (`.kiro/steering/`) — the active rules tracking current truth (`architecture.md`,
  `identity.md`, `aws-accounts.md`, `product.md`).

When a decision settles: record an ADR, distil the rule into steering, and mark the superseded framing
visibly in the Analysis doc.

### Roadmap linkage

Each roadmap step (S1, S2, …) gets its own step folder (`s1-prepare-platform/`, `s2-jwt-verification/`)
with `requirements.md` / `design.md` / `tasks.md` (optional `README.md` index; steering 40).
Migration/execution docs tag each gate/phase back to the step it belongs to or depends on (see
`Analysis/migration_plan.md`). The roadmap is the index; per-step docs carry the detail.

### Cross-referencing to code (platform)

```markdown
Implementation (Flask plane): `backend/src/...`
Implementation (SAM-backed module): the module's own Lambda repo/subtree
Module registry: `backend/src/services/module_registry.py`
```
