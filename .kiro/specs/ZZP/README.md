# ZZP Overview

**Purpose**: ZZP (Zelfstandige Zonder Personeel / freelancer) module — invoicing, time tracking and
debtor/creditor management — plus its trip/mileage registration (`rittenregistratie`) sub-area.

The **module spec itself is complete and archived**: [`_archive/zzp-module/`](_archive/zzp-module/)
(requirements · design · tasks · the parameter-enhancements addendum). Of its 22 requirements only AC
11.12/11.13 (timesheet import, calendar import) are unmet, plus one skipped `branding` cleanup — all
recorded there as **intentionally not implemented** (owner decision, 2026-12-27).

**Active specs sit directly in this folder**; completed ones live under `_archive/` (steering
[`40-spec-workflow.md`](../../steering/40-spec-workflow.md)). The tree index is
[`.kiro/specs/README.md`](../README.md).

## Specs in this area

| Spec | Status | Description | Link |
| --- | --- | --- | --- |
| zzp-module | Complete *(done)* | The ZZP module itself — invoicing, time tracking, debtor/creditor management (22 requirements, 18 phases). AC 11.12/11.13 and the legacy `branding` cleanup are **intentionally not implemented**. | [_archive/zzp-module](_archive/zzp-module) |
| rittenregistratie | active | Trip/mileage registration sub-spec of the ZZP module spec. Its 19 tasks are done, but its requirements/design are still **live and amended** (billing removed by the tax-log redesign; R11 AC 7/9 amended by B4b) and 34 files cite it as their design reference — so it stays live rather than archived. | [rittenregistratie](rittenregistratie) |
| zzp-invoice-pdf-preview | Complete *(done)* | Invoice PDF preview for ZZP. | [_archive/zzp-invoice-pdf-preview](_archive/zzp-invoice-pdf-preview) |
| debtors-overdue-reconciliation-fix | Complete *(done)* | Overdue-debtor reconciliation fix (ledger-balance-driven debtors). | [_archive/debtors-overdue-reconciliation-fix](_archive/debtors-overdue-reconciliation-fix) |
| rittenregistratie-device-intake | Complete *(done)* | **B2**: device pairing — hashed per-vehicle token, pairing panel, revoke (session-hardening §B.2). Shipped in the combined promote (PR #378); production pairing smoke 2026-12-23. | [_archive/rittenregistratie-device-intake](_archive/rittenregistratie-device-intake) |
| rittenregistratie-device-edge | Complete *(done)* | **B4b**: the public token-authenticated Flask edge (`/api/public/zzp/*`) + `/zzp/device` rendering the **Quick Trip screen in device mode** — the consumer of the B2 credential. Shipped in the combined session-hardening promote (PR #378); production smoke passed 2026-12-27. | [_archive/rittenregistratie-device-edge](_archive/rittenregistratie-device-edge) |

### Archived sub-specs (formerly nested under `rittenregistratie/`)

All five were completed and moved to `_archive/` on 2026-12-27 (`status: done`):

| Spec | Description | Link |
| --- | --- | --- |
| quick-entry-gps | GPS/geocoding on the quick-entry screen (destination lookup → To field). | [_archive/quick-entry-gps](_archive/quick-entry-gps) |
| rittenregistratie-tax-log-redesign | Tax-log redesign — replaced the approval workflow, removed trip billing (Req 6). | [_archive/rittenregistratie-tax-log-redesign](_archive/rittenregistratie-tax-log-redesign) |
| rittenregistratie-billing-teardown-completion-fix | Finished the trip-side billing teardown the redesign left behind. | [_archive/rittenregistratie-billing-teardown-completion-fix](_archive/rittenregistratie-billing-teardown-completion-fix) |
| trip-import-preview-empty-fix | Import preview rows rendered empty (`_status`/`_row_number` mapping + date parsing). | [_archive/trip-import-preview-empty-fix](_archive/trip-import-preview-empty-fix) |
| zzp-quick-trip-silent-save-failure | `{success:false}` on create was treated as a silent success. | [_archive/zzp-quick-trip-silent-save-failure](_archive/zzp-quick-trip-silent-save-failure) |

## Conventions

Active-vs-completed placement and archiving follow steering
[`40-spec-workflow.md`](../../steering/40-spec-workflow.md) §"Spec tree, areas and status".
Active specs sit directly in this folder; the tree index is [`.kiro/specs/README.md`](../README.md).
