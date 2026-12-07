# Members 50 — memberships

## Status: Complete — released to production 2026-11-30

Implementation and release are done: all tasks 1–11 are merged to `test`, promoted to `main`
(PR #287 → `9e725961`), and `deploy-sam-members` (prod) + the production Pages build are green.
Archiving (`.config.kiro` `"status": "done"` is already set) follows steering
`40-spec-workflow.md` §"Spec tree, areas and status" — the folder moves to `Members/_archive/`.

## Summary

A member's fee is a **derived, read-only Members calculated field** (`membership_fee`) computed on
read from a tenant-authored fee catalog — **no billing, no payment record, no invoices**.

- **Catalog** — one small tenant record, `config#membership_fees`, in the existing
  `governance_projection` partition (same partition as `config#fields`; **not** the `sam-members`
  table). Keyed by membership-type code: `{ registration_fee, periods[] }` where each period is
  `{ period, fee_per_period, start_date, end_date, split_type: monthly|none }`. Periods must be
  **contiguous and non-overlapping** (validated on write → 4xx).
- **Vocabulary** — reused, not rebuilt: `membership_type` owns its inline `options` on
  `config#fields` (03b). The type code is a **soft FK** validated in the domain layer.
- **Derivation (R12.10 / R5.3)** — a member joining **in the current period** → prorated
  `fee_per_period` (`HALF_UP`, join month counts as full) **+ registration_fee**; an existing member
  → the current period's `fee_per_period`, no proration, no registration. No covering period / no
  entry → the field is simply absent (never a raise).
- **Read path** — the catalog is loaded ONCE per invocation with the field config and computed in
  memory; no per-member DB read. `Decimal` money throughout (multiply before divide).
- **Authoring UI (R14)** — a **Membership fees** tab on the Members config surface: one row per
  membership type (vocabulary ⊕ catalog), row → read-only view modal → explicit Edit; the edit
  modal authors registration + effective-dated period rows and writes the **whole** catalog
  (siblings preserved). Every column is filterable + sortable.

## Reading order

1. `requirements.md` — R1–R14 (vocabulary, catalog record, reference integrity, fee rules, periods,
   storage, versioning, multi-tenancy, docs/CI, the calculated field, resolved decisions, the editor).
2. `design.md` — record shapes, the derivation/read-path/caching design, the authoring UI section,
   decisions and cross-references.
3. `tasks.md` — tasks 1–11 with their paired tests, the dependency graph, and the notes.

## Key decisions (and where they live)

| Decision | Recorded in |
| --- | --- |
| Catalog lives in `governance_projection`, not `sam-members` | `design.md` §2 / §Why the Same Table Is a Good Fit |
| `periods[]` effective-dated; calendar-year season is the default shape | `design.md` §Period / Season Billing; R2.3/R5 |
| `registration_fee` is **per type**, one-off (not per period) | `design.md` §2; R4 |
| Tenure rule: proration + registration only for a join inside the current period | R4 / R5.3 / R12.10; `sam/members/domain/membership_fees.py` |
| `HALF_UP` (proved vs `HALF_EVEN`: 29.33 vs 29.32) | R4.7 worked-example matrix |
| Whole-object config write (`PUT /members/config/membership_fees`) | R2.7, R9 |
| Read once + in-memory; version-aware cache | R12.11; `design.md` §Derived Fee — Read Path, Caching & Algorithm |
| Editor mirrors the Members table/view/edit flow; **Add period appends contiguously** | R14, R14.9; `design.md` §Fee Catalog Authoring UI |
| Status tri-state (current / planned-only / not configured); all columns filter + sort | R14.2; `design.md` §Fee Catalog Authoring UI |

## Out of scope

Payment/billing and payment storage; VAT/tax (an invoicing concern); a per-type `counts_as_member`
flag; historical-period splitting of a member's fee; retroactive rate application. Also deferred:
CAS/409-on-stale for config writes (scope/mail share the same last-writer-wins behaviour today).

## Implementation map

- Backend (SAM Members plane): `sam/members/repository/{projection_config_reader.py,
  _membership_fees_reader.py, projection_config_write_repository.py}`,
  `sam/members/domain/{membership_fees.py, calculated_fields.py, _config_write_shaping.py,
  _config_write_validation.py, _membership_reads.py}`, `sam/members/handler/{routes_table.py,
  _dispatch_config.py, app.py}`.
- Frontend: `frontend/src/components/TenantAdmin/MembersConfig/{MembershipFeesEditor.tsx,
  MembershipFeeViewModal.tsx, MembershipFeeEditModal.tsx, membershipFeesModel.ts}`,
  `frontend/src/services/members/membersConfigApi.ts`, `frontend/src/types/members.ts`,
  EN/NL `membersConfig.fees.*`.
- Docs: `sam/members/docs/data-model.md`, `sam/members/docs/config-guide.md`.
- Tests: `sam/tests/test_membership_fees_{reader,write,calc,readpath,route,realdata_roundtrip}.py`,
  `sam/tests/test_membership_fee_calcfield.py`, plus
  `frontend/src/components/TenantAdmin/MembersConfig/__tests__/{membershipFeesModel,
  MembershipFeesEditor}.test.*`.

## Shipped (on `test`)

| Ref | What |
| --- | --- |
| PR #280 → `da9a4480` | spec 50 core: catalog record, write path, calc, derived field, read path, docs + naming alignment; **Deploy SAM Members success** |
| PR #281 → `7b89f18a` | `nextPeriodAfter()` — Add period seeds a **contiguous** next period (multi-period authoring) |
| PR #282 → `646524f5` | `+ Add period` beside the Periods heading, helper line, empty state; `periods: []` stays empty |
| PR #283 → `2cb38573` | status badge tri-state, incl. "no period for today" |
| PR #284 → `c255048d` | modals: ghost Cancel/Close dropped (light-mode ghost = black-on-black), dates widened, remove-icon visible |
| PR #285 → `14e246cf` | every fee-table column filterable + sortable (numeric money sort, ISO period sort, status enum filter) |

Full Test Suite (dispatch, `scope=all`) green on `test` @ `da9a4480`; a re-run was dispatched on
`14e246cf`. No SAM deploy for #281–#285 — frontend + docs only.

## Open item

- **Task 10.3 — promote `test → main`.** Runbook: steering 43 §Promote `test` → `main`. Requires FTS
  green on the `test` tip and a `test`-head PR (`main-source-guard.yml` enforces the source branch).
  The merge IS the release: it fires `deploy-sam-members` (prod) and the production Pages build.
  After it ships, archive this folder per the area conventions.

## Change log

| Date | Change |
| --- | --- |
| 2026-11-30 | Spec authored; core implementation (PR #280) merged to `test` and deployed. |
| 2026-11-30 | Fee-authoring UI completed (PRs #281–#285): multi-period append, discoverable Add period, status tri-state, readable modals, per-column filter/sort. |
| 2026-11-30 | This README (spec index) added; the promotion `test → main` remains the single open item. |