# Members Overview

**Status**: Active
**Purpose**: Membership management — config projection, application forms (builder, rendering,
serving), the application app, and member analytics. Numbered prefixes indicate build order.

## Specs in this area

| Spec | Status | Description | Link |
| --- | --- | --- | --- |
| 01 - members-config-projection-and-cleanup | Complete *(done)* | Members config projection and cleanup. | [_archive/01 - members-config-projection-and-cleanup](_archive/01%20-%20members-config-projection-and-cleanup) |
| 02 - members-config-sam-owned-write-path | Complete *(done)* | SAM-owned write path for members config. | [_archive/02 - members-config-sam-owned-write-path](_archive/02%20-%20members-config-sam-owned-write-path) |
| 03 - config-fields-foolproof-crud | active | Foolproof CRUD for config fields. | [03 - config-fields-foolproof-crud](03%20-%20config-fields-foolproof-crud) |
| 03a - enum-vocab-roundtrip-and-no-silent-fallbacks | Complete *(done)* | Enum vocab round-trip; no silent fallbacks. | [_archive/03a - enum-vocab-roundtrip-and-no-silent-fallbacks](_archive/03a%20-%20enum-vocab-roundtrip-and-no-silent-fallbacks) |
| 03b - admin-driven-field-form-model | active | Admin-driven field/form model. | [03b - admin-driven-field-form-model](03b%20-%20admin-driven-field-form-model) |
| 10 - application-app | active | Application app. | [10 - application-app](10%20-%20application-app) |
| 11 - application-form-builder | active | Application form builder. | [11 - application-form-builder](11%20-%20application-form-builder) |
| 12 - application-form-serving-redesign | active | Application form serving redesign. | [12 - application-form-serving-redesign](12%20-%20application-form-serving-redesign) |
| 13 - application-form-rendering-polish | active | Application form rendering polish. | [13 - application-form-rendering-polish](13%20-%20application-form-rendering-polish) |
| 14 - public-pages-multi-tenant-serving | Complete *(done)* | Public pages multi-tenant serving. | [_archive/14 - public-pages-multi-tenant-serving](_archive/14%20-%20public-pages-multi-tenant-serving) |
| 15 - sam-page-look-and-feel | Complete *(done)* | SAM page look and feel. | [_archive/15 - sam-page-look-and-feel](_archive/15%20-%20sam-page-look-and-feel) |
| 20 - member-analytics | active | Member analytics. | [20 - member-analytics](20%20-%20member-analytics) |
| 21 - scope-slug-merge-variable | Complete *(done)* | `{{scope_slug}}`: frozen scope-value → email-safe slug, shipped as a **derived field** (pickable in the pivot selector); vocabulary validated at config load + authoring; unresolved placeholder refuses the send. | [_archive/21 - scope-slug-merge-variable](_archive/21%20-%20scope-slug-merge-variable) |
| 23 - Mail distribution in members analytics | active | One explicit mail operation (`target` / `merge` / `extras`) incl. layered CC; consolidates the two parked backlog candidates. | [23 - Mail distribution in members analytics](23%20-%20Mail%20distribution%20in%20members%20analytics) |
| 50 - memberships | Complete *(done)* | Membership-type vocabulary + fee catalog; derived fee calculated field. | [_archive/50 - memberships](_archive/50%20-%20memberships) |
| 51 - years-member-rejoin | active | Prior tenure via `previous_years`; `years_member` = prior + current. | [51 - years-member-rejoin](51%20-%20years-member-rejoin) |
| members-overview-tweaks | Complete *(done)* | Members overview tweaks. | [_archive/01 - members-config-projection-and-cleanup/members-overview-tweaks](_archive/01%20-%20members-config-projection-and-cleanup/members-overview-tweaks) |

> Note: a loose working note lives at
> `_archive/01 - members-config-projection-and-cleanup/members-overview-tweaks/root-cause-analysis.md` — it is
> not a spec folder.

## Conventions

Active-vs-completed placement and archiving follow steering
[`40-spec-workflow.md`](../../steering/40-spec-workflow.md) §"Spec tree, areas and status".
Active specs sit directly in this folder; the tree index is [`.kiro/specs/README.md`](../README.md).
