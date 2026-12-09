# Members Overview

**Status**: Active
**Purpose**: Membership management — config projection, application forms (builder, rendering,
serving), the application app, and member analytics. Numbered prefixes indicate build order.

## Specs in this area

| Spec | Status | Description | Link |
| --- | --- | --- | --- |
| 05 - projection-status-banner-truth | In Progress *(docs done; release gates open)* | The projection-status banner tells the truth: drop the SAM-authored `config#*` rows (Veldoverlay / Scope-dimensies / E-mail) that have had zero Flask projection since spec 04, and report the two genuinely projected record classes — `role#` (user-tenant roles) and `scopegrant#` (scope grants) — as expected-vs-delivered drift. | [05 - projection-status-banner-truth](05%20-%20projection-status-banner-truth) |
| 04 - config-builder-end-of-band-cleanup | Complete *(done)* | End-of-band removal of the near-dead Flask `config#*` projection builders + their spent migrations/tests, the `choices` fallback (→ `options`-only), and the now-moot authorship guard; PROD `members` MySQL params retired to DDB. | [_archive/04 - config-builder-end-of-band-cleanup](_archive/04%20-%20config-builder-end-of-band-cleanup) |
| 01 - members-config-projection-and-cleanup | Complete *(done)* | Members config projection and cleanup. | [_archive/01 - members-config-projection-and-cleanup](_archive/01%20-%20members-config-projection-and-cleanup) |
| 02 - members-config-sam-owned-write-path | Complete *(done)* | SAM-owned write path for members config. | [_archive/02 - members-config-sam-owned-write-path](_archive/02%20-%20members-config-sam-owned-write-path) |
| 03 - config-fields-foolproof-crud | Complete *(done)* | Foolproof CRUD for config fields. | [_archive/03 - config-fields-foolproof-crud](_archive/03%20-%20config-fields-foolproof-crud) |
| 03a - enum-vocab-roundtrip-and-no-silent-fallbacks | Complete *(done)* | Enum vocab round-trip; no silent fallbacks. | [_archive/03a - enum-vocab-roundtrip-and-no-silent-fallbacks](_archive/03a%20-%20enum-vocab-roundtrip-and-no-silent-fallbacks) |
| 03b - admin-driven-field-form-model | Complete *(done)* | Admin-driven field/form model. | [_archive/03b - admin-driven-field-form-model](_archive/03b%20-%20admin-driven-field-form-model) |
| 10 - application-app | Complete *(done)* | Application app. | [_archive/10 - application-app](_archive/10%20-%20application-app) |
| 11 - application-form-builder | Complete *(done)* | Application form builder. | [_archive/11 - application-form-builder](_archive/11%20-%20application-form-builder) |
| 12 - application-form-serving-redesign | Complete *(done)* | Application form serving redesign. | [_archive/12 - application-form-serving-redesign](_archive/12%20-%20application-form-serving-redesign) |
| 13 - application-form-rendering-polish | Complete *(done)* | Application form rendering polish. | [_archive/13 - application-form-rendering-polish](_archive/13%20-%20application-form-rendering-polish) |
| 14 - public-pages-multi-tenant-serving | Complete *(done)* | Public pages multi-tenant serving. | [_archive/14 - public-pages-multi-tenant-serving](_archive/14%20-%20public-pages-multi-tenant-serving) |
| 15 - sam-page-look-and-feel | Complete *(done)* | SAM page look and feel. | [_archive/15 - sam-page-look-and-feel](_archive/15%20-%20sam-page-look-and-feel) |
| 20 - member-analytics | Complete *(done)* | Member analytics. | [_archive/20 - member-analytics](_archive/20%20-%20member-analytics) |
| 21 - scope-slug-merge-variable | Complete *(done)* | `{{scope_slug}}`: frozen scope-value → email-safe slug, shipped as a **derived field** (pickable in the pivot selector); vocabulary validated at config load + authoring; unresolved placeholder refuses the send. | [_archive/21 - scope-slug-merge-variable](_archive/21%20-%20scope-slug-merge-variable) |
| 23 - Mail distribution in members analytics | Complete *(done)* | One explicit mail operation (`target` / `merge` / `extras`) incl. layered CC; consolidates the two parked backlog candidates. | [_archive/23 - Mail distribution in members analytics](_archive/23%20-%20Mail%20distribution%20in%20members%20analytics) |
| 50 - memberships | Complete *(done)* | Membership-type vocabulary + fee catalog; derived fee calculated field. | [_archive/50 - memberships](_archive/50%20-%20memberships) |
| 51 - years-member-rejoin | Complete *(done)* | Prior tenure via `previous_years`; `years_member` = prior + current. | [_archive/51 - years-member-rejoin](_archive/51%20-%20years-member-rejoin) |
| member-field-search | Complete *(done)* | Member field search — design options + the session-columns user column chooser (per-user persisted preferred columns). | [_archive/member-field-search](_archive/member-field-search) |
| members-overview-tweaks | Complete *(done)* | Members overview tweaks. | [_archive/01 - members-config-projection-and-cleanup/members-overview-tweaks](_archive/01%20-%20members-config-projection-and-cleanup/members-overview-tweaks) |

> Note: a loose working note lives at
> `_archive/01 - members-config-projection-and-cleanup/members-overview-tweaks/root-cause-analysis.md` — it is
> not a spec folder.

## Conventions

Active-vs-completed placement and archiving follow steering
[`40-spec-workflow.md`](../../steering/40-spec-workflow.md) §"Spec tree, areas and status".
Spec `05 - projection-status-banner-truth` is the one **active** spec here (Draft, not started);
every earlier spec is complete and archived under `_archive/`.
The tree index is [`.kiro/specs/README.md`](../README.md).
