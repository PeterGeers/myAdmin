# Specs — area map

Index of the spec tree. **This file is a map, not a rulebook.**

- **Tree, areas, lifecycle and archiving rules** (one area per spec, active-vs-archived,
  `.config.kiro` `status`, `myBacklog` graduation, `git mv`) → steering
  [`40-spec-workflow.md`](../steering/40-spec-workflow.md), §"Spec tree, areas and status".
- **Document conventions** (requirements/design/tasks structure, status vocabulary, checkboxes) →
  the `#specs-reference` skill, `.kiro/skills/specs-reference.md`.

## Areas

Each area's `README.md` is its own at-a-glance index (one-line status + link per spec).

| Area | Purpose | Index |
| --- | --- | --- |
| FIN | Financial transaction processing, reporting, tax declarations. | [FIN/README.md](FIN/README.md) |
| STR | Short-term-rental bookings, revenue/pricing, tourist tax. | [STR/README.md](STR/README.md) |
| Members | Membership config, application forms, member analytics. | [Members/README.md](Members/README.md) |
| Events | Multi-tenant event administration (SAM-backed module migrated from h-dcn). | [Events/README.md](Events/README.md) |
| Commerce | Public landing pages and custom domains. | [Commerce/README.md](Commerce/README.md) |
| ZZP | Sole-trader invoicing, debtors, trip registration. | [ZZP/README.md](ZZP/README.md) |
| WEBSITE | SaaS marketing/website surface. | [WEBSITE/README.md](WEBSITE/README.md) |
| support-feedback | In-app support and user feedback. | [support-feedback/README.md](support-feedback/README.md) |
| code-quality-maintenance | Cross-cutting code-quality and test-suite upkeep. | [code-quality-maintenance/README.md](code-quality-maintenance/README.md) |
| Common | Cross-cutting platform concerns. Holds `Serverless-applications/` — the SAM plane, including the `multi-tenant/` platform-evolution tree (start at `Common/Serverless-applications/multi-tenant/Analysis/overall_roadmap.md`). | [Common/README.md](Common/README.md) |

## Working entries (not areas)

| Entry | Role |
| --- | --- |
| `myBacklog` | Unstarted spec candidates, kept flat. Graduates into an area when work starts (rule in steering 40). |
| `BUGS solved` | Legacy global archive of completed bug work, left as-is. Redistributing it into the owning areas' `_archive/` is future backlog work, not a rule. |

## Working with specs

1. **Before starting** — look for an existing spec: the area's `README.md`, or a candidate in
   `myBacklog/`; then check whether the platform/SAM-plane capability already has a spec under
   `Common/Serverless-applications/` (module specs consume those; they do not redefine them — see
   steering 40 and `35-sam-module-architecture-sam.md`).
2. **Creating** — pick the area and follow steering `40-spec-workflow.md` for structure, the
   all-planes rule and the CI/CD tasks; use the `#specs-reference` skill for document conventions.
3. **Completing** — the `.config.kiro` status flip and the `<area>/_archive/` move are part of the
   definition of done (steering `40-spec-workflow.md`, §"Spec tree, areas and status").
