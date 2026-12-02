# Requirements Document

Code Quality Fixes — 2026-12-01 (local, source-level scan).

## Introduction

This spec captures the findings of a **local, static, source-level** code-quality review (no
test-suite execution, no CI) run on 2026-12-01, and the prioritized improvement tasks derived
from them. Each requirement below is a scan dimension with its findings, counts, and the delta
vs the previous run (`code-quality-fixes-2026-11-12`). The actionable work lives in `tasks.md`.

No PRODUCT code was changed during this scan. Its one change is the scan tooling itself (task 19:
`scripts/dead_code_scan.py`), which had to land for §2's dead-code number to be reproducible.
Otherwise this document is the analysis; `tasks.md` is the plan.

## Status after partial execution (2026-12-01)

Nine of the 21 tasks have been executed since this analysis was written. The findings below are
kept as the ORIGINAL scan snapshot; this block records what has moved, so the two documents stay
consistent.

- **§1a critical-length debt is CLOSED** (task 6): `sam/members/handler/app.py` went
  **1036 -> 725** and the repo now has **0** non-test files over 1000 lines (a fresh sweep finds only
  `MemberPivotViews.test.tsx` 1866 + `membersApiService.test.ts` 1323 above it; test files are
  excluded from these counts by construction). The plan named the route table
  and the stale-bundle rejection as the remaining seams; BOTH were already extracted by the prior
  cycle (`handler/routes_table.py` 941, re-exported via `handler/routes.py`; `handler/stale_bundle.py`
  owning the 409 policy). The real bulk was the **344-line ordered exception -> response chain**
  inside `handler()` — now `handler/error_mapping.py` (`map_dispatch_error`), moved verbatim with
  its 32 branches in the original order and each branch comment intact.
- **§3a duplicates D1-D4 are ALL RESOLVED** (tasks 2, 8): `evaluateShowWhen` and
  `buildInitialValues` exist once, in `frontend/src/shared/fieldModel.ts`, re-exported by both
  forms; `formatAmount` exists once, in `utils/financialReportUtils.ts` (its `format` arg now
  defaults to `2dec`), with `hooks/useBankingState.ts` re-exporting it; `isValidEmail` exists once,
  in `utils/validationHelpers.ts` (it now trims, absorbing the mail flow's tolerance), with the
  member-mail helpers re-exporting it — the third inline copy in `ContactBlock.tsx` went with it.
  Local page-level copies outside the measured pairs remain (7 `formatAmount`, 2 email regexes) and
  are inventoried under task 8's residue note because each needs a per-view display decision.
- **§3b route error envelope is PARTIALLY closed** (task 1): the 50 generic `except Exception`
  envelopes in the three worst files are gone (banking 16 / zzp_routes 17 / zzp_trip 17) behind
  the shared `handle_route_errors`; the ~298 `error_response()` call sites elsewhere and the
  remaining multi-`except` files are unchanged, so the systemic duplication still stands for the
  rest of the tree.
- **§2 dead code is now REPRODUCIBLE** (task 19): canonical `python3 scripts/dead_code_scan.py`
  reports **0** findings; `--include-tests` reports **341** fixture/build hits. The number this
  spec published can now be re-derived by anyone.
- **1b the three backend 900+ files are SPLIT** (task 11): `str_database.py` 926 -> 630,
  `services/projection_sync.py` 919 -> 615, `auth/cognito_utils.py` 908 -> 515, via eight new
  cohesive modules (2-3 per file, 96-244 lines each). Each original file stays the facade / class,
  so every public import, the sole-writer guarantee (`ProjectionSync`), the fail-closed JWT path
  (`cognito_utils`) and the tenant-isolation/DDL habits (`STRDatabase`) are unchanged. A dual-tree
  comparison against pristine HEAD is identical (219/219 projection, 85/85 cognito); the only
  STR deltas are 2 api tests that die on a root-owned `backend/uploads/` dir before any refactored
  code runs.
- **1b task 10 is DONE** (all three files): `services/members/membersResourceApi.ts`
  994 -> **305** behind a one-line `export *` barrel over four per-family modules
  (`membersAnalyticsApi` 378 / `membersMailRunsApi` 175 / `membersSchedulesApi` 178 /
  `membersPreferredListApi` 88). `tsc` stays at the 68-error baseline with 0 in touched files and
  `src/services/members` is 118/118 green. `ApplicationFormBuilder.tsx` 938 -> **763** via
  `useApplicationFormLoad.ts` (137, the fetch/seed sequence),
  `applicationFormLookAndFeel.model.ts` (47, the shared seven/extra split) and
  `useApplicationFormWrites.ts` (188, the four contiguous write handlers), with its whole test
  directory **44 files / 520 tests green** and 0 lint problems.
  `MemberPivotViews.tsx` 843 -> **797** via `usePivotModalState.ts` (160, the modal-open state
  cluster) with its 96 paired tests green, and the builder's four write handlers moved to
  `useApplicationFormWrites.ts` (188). Closing sweep: full `vitest` **374 files / 4,643 passed,
  12 skipped, exit=0** (identical to pre-change) and `tsc` at the **68** baseline. Both big
  components remain in the 500-1000 band (763 / 797) - the pivot's delivery/schedule handler
  (`ApplicationFormBuilder.tsx` 938, `MemberPivotViews.tsx` 843) - both are already decomposed into
  sub-components, so the remaining split is hook extraction from their stateful bodies,
  cluster is the next increment if the band matters more than it does today.
- **Discovered while executing task 1** (not by the scan): 37 pre-existing failures in
  `backend/tests/api` (banking 3, zzp 34) that CI never runs — tracked as task 20.
- **§4d frontend service-layer bypass is CLOSED** (task 7): the one real bypass,
  `pages/ZZPTripQuick.tsx:285`, turned out NOT to be a backend call — it is a THIRD-PARTY Nominatim
  reverse-geocode, so it cannot move into `apiService` (that helper prepends the Flask
  `API_BASE_URL` and attaches JWT/tenant headers: wrong origin AND an auth-header leak to a third
  party). It moved into the NEW `services/geocodingService.ts` (`reverseGeocode` +
  `formatAddressLine`), which is exactly the layer the ESLint raw-fetch guard exempts and the same
  precedent it documents for `services/publicLandingService.ts`. The guard now reports **0**
  raw-fetch errors; a plain `grep` outside `src/services` finds only the exempt `*.example.tsx`
  demo and one `*.test.tsx` (both inside the guard's `ignores`).

## Glossary

- **Plane** — one of the three code areas: `backend` (Flask/MySQL), `sam` (Lambda/DynamoDB
  members app), `frontend` (React/Chakra).
- **Bypass** — hand-rolled code that re-implements a shared building block instead of using it.
- **Critical file** — a source file > 1000 lines.
- **Missing-test candidate** — a source file whose basename is referenced by no test file
  (filename heuristic; see §8 for the verification caveat and the path-level refinement).
- **Test-exempt-via-parent** — a private `_`-prefixed (or helper) module exercised through its
  public parent module's tests.
- **Covered-indirectly** — a route module with no test that names it, but whose registered
  route PATH is exercised by an existing `backend/tests/api/*` test (verified by path grep).

## Scan methodology / environment

- Run from `/home/peter/projects/myAdmin` (WSL Ubuntu), bash only (steering 41).
- Global excludes applied: test files, `.venv/`, `node_modules/`, `__pycache__/`, `build/`,
  `dist/`, `.hypothesis/`, `mysql_data/`, `.agent-output/`, and SAM build artifacts
  (`sam/**/.aws-sam/**`). §8 is the one section that reads test files.
- Excludes were applied to **file-length** counting this run (`*/tests/*`, `__tests__`, `*.test.*`,
  `__init__.py`), which is why the SAM critical list no longer contains its 2.8k-line test files.
- `vulture` is not on the root PATH (it lives in `backend/.venv`, pinned `vulture==2.16`). The
  prompt now calls `python3 scripts/dead_code_scan.py`, which resolves the binary and scopes
  the scan — see §2 and `tasks.md` task 19.
- Raw scan dumps were written under `.agent-output/cq/` (git-ignored): `loc3.txt`, `dup.txt`,
  `dead.txt`, `bypass.txt`, `missing_{backend,sam,frontend}.txt`, `route_coverage.txt`,
  `frontend_orphans.txt`, `followups*.txt`.
- Counts marked *(heuristic)* are pattern matches that over-count by construction (multi-line
  signatures, comments/docstrings, test mocks) and must be re-verified before acting. Each such
  count below records the refinement that was applied.

## Summary

> This table is the **scan snapshot** (state before any task ran). For what the executed tasks
> have since moved — duplicates D1/D2 resolved, the route-error envelope partly closed, the
> dead-code number made reproducible — read the status block near the top.

| Dimension | Count (this run) | Delta vs 2026-11-12 |
| --- | --- | --- |
| Files 500-1000 lines | **134** (be 71 / fe 42 / SAM 21) | UP 122 -> 134 (expected: last cycle's splits moved big files into this band) |
| Files > 1000 lines (critical) | **1** (SAM 1 / be 0 / fe 0) | DOWN 11 -> 1 (-10) |
| Dead code (vulture >= 80) | **0** source (SAM hits are test-only unused vars) / 1 orphan file to verify | = 0 (vulture); 3 prior orphans stay deleted |
| Duplicate patterns | **4 real helper pairs** + **1 systemic** (route error envelope, 298 call sites, no decorator) | auth-guard dup (32) RESOLVED -> 0 |
| Framework/reusable-block bypasses | be 0 DB / 1 fe fetch / SAM 0 | stable; ESLint fetch guard is bypassed at one site |
| SAM raw-shape boundary leaks (steering 39) | **0 real** (70 raw hits refined -> repository/domain-owned constants + comments) | = 0 |
| SAM foolproof-CRUD violations (ADR 0009) | **0** (56 raw hits refined -> sanctioned repo/migrations) | = 0 |
| Type safety | fe `any` **96** prod (218 raw incl. mocks) / be hints **1253** whole-src (**571** in services+routes) / SAM **461** | fe DOWN 113 -> 96; be/SAM flat |
| Mobile not-optimized | **428** TSX w/o breakpoint marker *(heuristic)* / **168** hover / **13** fixed-px / **0** exempt | approx stable (420 / 166) |
| Stale documentation | **0** live (2 hits are `docs/archive/**` history) | DOWN 2 -> 0 |
| Missing tests | be **78** raw -> **8** real route gaps + **14** service gaps; SAM **44** raw -> **6** to verify; fe **125** raw -> **11** logic gaps | raw UP (splits created private modules), real gaps DOWN |

**Headline**

1. **Critical-length debt collapsed: 11 -> 1.** The last cycle's SAM decomposition tasks landed
   (1726/1712/1653/1551/1236/1172/1171/1119/1074/1073-line files are gone). One residual remains:
   `sam/members/handler/app.py` is **still 1036** after task 5 extracted `handler/authorization.py`
   (756) — the split was done but the handler itself stayed over the line.
2. **The prior cycle's headline duplication is genuinely fixed.** `is_tenant_admin(` in
   `backend/src/routes` is **0** (was 32 inline guards across 8 files) and route modules
   consistently use the shared decorators.
3. **NEW — frontend form-model duplication.** `evaluateShowWhen` and `buildInitialValues` exist
   TWICE: `components/members/fieldForm.ts:110` / `fieldFormModel.ts:66` and
   `components/public/application/applicationForm.model.ts:53,164`. The PUBLIC form re-implements
   the members field-model logic instead of consuming it — the exact "two models of the same
   field" shape spec `03b - admin-driven-field-form-model` set out to remove.
4. **NEW — no shared route-error decorator.** `backend/src/routes/error_responses.py` exports
   `error_response` / `error_payload` but no handler decorator, while route modules carry up to
   **20** `except Exception as` blocks each (`zzp_routes.py` 20, `zzp_trip_routes.py` 17,
   `banking_routes.py` 16, ...) around **298** `error_response()` call sites.
5. **RECURRING — last cycle's task 15 (opportunistic 500-1000 splits) was never started.** Every
   file it named is unchanged or bigger: `str_database.py` 926 (was 926), `auth/cognito_utils.py`
   908 (was 894, **grew**), `membersResourceApi.ts` 994 (was 994),
   `domain/application_form_render.py` 957 (was 957).

**WINS (verified, not assumed)**

1. **Auth-guard duplication eliminated** — `grep -rn 'is_tenant_admin(' backend/src/routes` = 0.
2. **Frontend production `any` is down** 113 -> **96** (the 218 raw count is dominated by
   `__mocks__/chakra-ui-react.tsx` at 107 + `setupTests.ts` + `*.d.ts`).
3. **Backend DB/type discipline held** — 0 `mysql.connector` imports outside the abstraction
   (the `check_db_imports.py` guard works), and no new un-hinted surface (1253 vs 1248 is noise).
4. **SAM layering + CRUD guards held** — 0 DynamoDB bypasses outside the repository, 0 inline
   `boto3.resource`, 0 JWT decoding outside `sam/shared`, and the 3 raw-write sites are exactly the
   guard's sanctioned allow-list (`projection_config_write_repository.py`, the two migrations).
5. **Frontend orphans cleaned** — the 3 components deleted last cycle stay deleted; only
   `TemplateManagement/chakraMock.tsx` shows as unreferenced now, and it is a mock helper (verify
   the vitest `moduleNameMapper` before touching it).
6. **Stale docs: 0 live** — the two path hits live under `docs/archive/**` and document the
   deletion itself (history, not drift).

---

## Requirement 1 — File length (split candidates)

**Totals:** **134** files in 500-1000 lines / **1** file over 1000 (critical).
Critical: SAM 1 / backend 0 / frontend 0. Test files are excluded from these counts.

### 1a. Critical file (> 1000 lines) — 1

- `sam/members/handler/app.py` — **1036**. Residual of last cycle's task 5: the auth/authorize
  helpers were extracted to `handler/authorization.py` (756) but the handler itself stayed over
  the line. Remaining seams: the route table, the stale-bundle rejection, and `lambda_handler`.

### 1b. Largest files in the 500-1000 band (per plane, top 12)

**backend (71 files)**

| Lines | File | Extraction seam |
| --- | --- | --- |
| 926 | `str_database.py` | STR SQL/DDL vs row mapping vs booking aggregation |
| 919 | `services/projection_sync.py` | orchestration vs the diff/delete reconcile vs the `config#views` cleanup |
| 908 | `auth/cognito_utils.py` | token verify vs user/group reads vs admin ops |
| 852 | `services/media_asset/lifecycle.py` | retention policy vs transition rules vs the sweep driver |
| 852 | `scalability_routes.py` | metrics vs pool-control vs worker-control endpoints |
| 841 | `routes/str_routes.py` | booking CRUD vs pricing/quote vs report endpoints |
| 800 | `services/cognito_service.py` | pool ops vs user ops vs group ops |
| 793 | `pattern_analyzer.py` | pattern detection vs scoring vs persistence |
| 792 | `services/budget_mutation_service.py` | create/update vs line handling vs totals |
| 777 | `services/tenant_provisioning_service.py` | provisioning steps vs module enablement vs rollback |
| 763 | `services/parameter_service.py` | resolution chain vs caching/revision vs seeding |
| 748 | `database.py` | connection/pool vs dialect helpers vs query helpers |

**sam (21 files)**

| Lines | File | Extraction seam |
| --- | --- | --- |
| 1036 | `handler/app.py` | see 1a (critical) |
| 957 | `domain/application_form_render.py` | block renderers vs style/theme resolution vs public DTO shaping |
| 941 | `handler/routes_table.py` | analytics-set routes vs table/look-and-feel routes vs shared guards |
| 828 | `repository/projection_config_write_repository.py` | Change-Op apply vs version/conditional write vs skeleton ensure |
| 819 | `domain/application_publish.py` | publish pipeline vs artifact write vs slug lifecycle |
| 817 | `domain/attribute_catalog.py` | catalog definitions vs lookup/normalisation |
| 775 | `domain/fixed_fields.py` | platform field definitions vs per-field handlers |
| 762 | `domain/_membership_writes_fieldconfig.py` | field-write ops vs validation hooks |
| 756 | `handler/authorization.py` | capability resolution vs scope routing vs admin/schedule variants |
| 722 | `domain/_membership_writes_validation.py` | input validation per write family |
| 720 | `repository/_fields_overlay_reader.py` | overlay read vs resolved-view assembly |
| 670 | `repository/slug_marker_store.py` | marker write vs lifecycle lookups |

**frontend (42 files)**

| Lines | File | Extraction seam |
| --- | --- | --- |
| 994 | `services/members/membersResourceApi.ts` | resource families (members/sets/templates/mail) -> per-family modules |
| 938 | `components/TenantAdmin/MembersConfig/ApplicationFormBuilder.tsx` | block editor vs preview vs publish controls |
| 843 | `components/members/analytics/MemberPivotViews.tsx` | the last cycle split it 1054 -> 843; dissolve remains |
| 790 | `components/members/analytics/MemberMailCompose.tsx` | compose form vs recipient/template selection |
| 786 | `types/members.ts` | split by domain (field / membership / mail / analytics) |
| 740 | `components/TenantAdmin/MembersConfig/MembersFieldModal.tsx` | field editor vs override/validation panels |
| 736 | `components/members/analytics/MemberFieldPicker.tsx` | picker list vs drag/sort vs persistence |
| 726 | `components/members/analytics/MemberTemplateManager.tsx` | list vs editor vs import/export |
| 700 | `components/TenantAdmin/MembersConfig/ApplicationFieldModal.tsx` | field editor vs show-when/section config |
| 664 | `components/TenantAdmin/MembersConfig/MembersTypedField.tsx` | per-type renderers vs input/value adapters |
| 645 | `src/App.tsx` | providers vs route mounting |
| 643 | `components/pivot/PivotResultTable.tsx` | table vs cell renderers |

## Requirement 2 — Dead code

**Totals: 0 source findings at vulture >= 80** (backend 0 / SAM 0).

- Canonical run after the fix below: `python3 scripts/dead_code_scan.py` -> **0 findings**
  (backend 0 / SAM 0, source only, exit 0).
- The raw prompt command was UNREPRODUCIBLE in two ways, now fixed at source:
  (a) vulture lives in `backend/.venv` (pinned `vulture==2.16` in
  `backend/requirements-test.txt`, next to ruff) and is NOT on the root `.venv` PATH, so the
  bare command fails depending on which venv is active — and CI used to install a FLOATING
  vulture (now pinned to 2.16 in both workflows), the exact overnight-red failure mode the
  ruff pin documents;
  (b) `vulture sam --min-confidence 80` also walks `sam/tests`, whose fixtures emit
  100%-confidence `unused variable` hits (`test_hdcn_backfill.py:1023 'members_env'`,
  `test_field_config_endpoint.py` x7, ...). `--include-tests` reproduces that view:
  **341 findings**, all test/build noise — hence the source-only canonical scope.
- Frontend orphan heuristic (`frontend_orphans.txt`): **1** file with no reference elsewhere —
  `components/TenantAdmin/TemplateManagement/chakraMock.tsx`. It is a **mock helper**, so verify the
  vitest `moduleNameMapper` / `vi.mock` wiring before treating it as dead (likely exempt).

## Requirement 3 — Duplicate / near-duplicate code

### 3a. Real duplicate helper pairs — 4

| # | Symbol | Locations | Note |
| --- | --- | --- | --- |
| D1 | `evaluateShowWhen` | `components/members/fieldForm.ts:110` vs `components/public/application/applicationForm.model.ts:53` | same show-when semantics implemented twice — the PUBLIC form should consume the members model (spec `03b`) |
| D2 | `buildInitialValues` | `components/members/fieldFormModel.ts:66` vs `components/public/application/applicationForm.model.ts:164` | same "seed form state from field defs" logic twice |
| D3 | `formatAmount` | `utils/financialReportUtils.ts:13` vs `hooks/useBankingState.ts:61` | two formatters with different signatures (`format` arg vs none) — consolidate on one |
| D4 | `isValidEmail` | `utils/validationHelpers.ts:51` vs `components/members/analytics/memberMailHelpers.ts:27` | two regex validators; mail flow is the riskier one |

Not a duplicate (name clash only): `resolveConfig` in `config/appEnv.ts:81` (env config) vs
`components/members/analytics/memberPivotViewsHelpers.ts:78` (pivot set config).

### 3b. Systemic duplication — route error envelope (NEW, largest duplication in the repo)

`backend/src/routes/error_responses.py` provides `error_response()` / `error_payload()` but **no
handler decorator**, so every route re-writes the same envelope by hand:

- `error_response()` call sites: **298** across `backend/src`.
- `except Exception as` blocks per file: `routes/zzp_routes.py` **20**, `routes/zzp_trip_routes.py`
  **17**, `routes/banking_routes.py` **16**, `services/template_service.py` **15**,
  `scalability_routes.py` **15**, `pdf_decision_helpers.py` **14**, `routes/tenant_admin_storage.py`
  **13**, `routes/str_routes.py` **13**, `routes/zzp_debtor_routes.py` **11**, 6 more files with 9-10.
- Every copy can drift on status code, log level, and payload shape — the same class of risk the
  32 inline auth guards carried before last cycle fixed them.

### 3c. Resolved since last cycle (do not re-open)

- The 32 inline tenant-admin auth guards -> **0** (`is_tenant_admin(` absent from
  `backend/src/routes`).
- `resolveLabel` shims: no duplicate implementations found (2 remaining export sites are the shared
  source + a delegate, as documented last cycle).
- Frontend repeated exports are all `count == 2` icon/barrel re-exports (e.g. `WarningIcon`,
  `SunIcon`) — not duplication.

## Requirement 4 — (Non-)use of frameworks / reusable building blocks

### 4a. Backend — DB / service layer: 0 bypasses

- `mysql.connector` imports outside `database.py` / `scalability_manager.py`: **0** (guard holds).
- Raw SQL f-string sites: **8**, all of the form
  `cursor.execute(query, [f"{administration}%", year])` (`report_generators/financial_report_generator.py`
  50/61/96, `services/year_end_journal_entries.py:337,379`, plus 3 more). These are **bound
  parameters, not interpolation** — no injection risk; they are a `dialect_helpers`/LIKE-pattern
  helper candidate only.
- Route modules without a shared auth decorator: **14 files**, but 13 are legitimate: `__init__.py`
  barrels, `service_accessors.py`, `error_responses.py`, `static_routes.py`,
  `tenant_admin_template_constants.py`, the two `_tenant_admin_users_*` helpers,
  `landing_page_routes/public_endpoints.py` (public), `signup_routes.py` (public signup),
  `environment_routes.py` (health/version), `config_routes.py` (**documented public** ledger/members
  params), `media_asset_routes/__init__.py`, `landing_page_routes/__init__.py`,
  `routes/__init__.py`. `sysadmin_routes.py` is a blueprint **aggregator** with no handlers.
  -> **0 real bypasses.**

### 4b. SAM — DynamoDB boundary (steering 35/39): 0 bypasses

- `boto3` / direct DynamoDB verbs outside `/repository/`, tests, `dynamodb_client.py`: **2**, both in
  the guard's sanctioned migrations (`migration/membership_type_catalog_to_field_options.py:585`,
  `migration/functional_groups_list_to_map.py:336` — both listed in
  `scripts/check_sam_config_crud.py:RAW_WRITE_ALLOWED_FILES`).
- Inline `boto3.resource('dynamodb')`: **0**. JWT/JWKS decoding outside `sam/shared`: **0**.
- Raw-shape keys (`field_overlay` / `fixed_overrides` / `'overrides'`) outside `/repository/`: **70
  raw hits, refined to 0 leaks** — they are the repository/domain-owned wire-container constants
  (`domain/_config_fields_shared.py:87,94`), deliberate read/validate sites
  (`domain/_config_write_validation.py:91,309`, `domain/config_write_service.py:267`) and docstrings.
  The response-shape guard (`RESPONSE_SHAPE_ALLOWED_FILES`) already own the wire boundary.
- Raw accessors `get_raw_*` / `*_overlay`: **9**, all inside repository modules
  (`_fields_overlay_reader.py`, `members_repository` split family) — allowed by design (the
  repository is the owner of the shape).

### 4c. SAM — foolproof-CRUD (ADR 0009 / steering 39 / spec 03): 0 violations

- Raw governance writes outside the Change-Op repository + C6 migration: **56 raw hits, refined to
  0 violations** — the code-only filter shows `sam/members/repository/_members_repository_*.py`
  (members-table writes, not the governance projection) and the 2 sanctioned migrations; the
  remaining hits are comments/docstrings explaining the atomic `update_item` path write.
- Whole `functional_groups` assembly outside repository/tests: **5** hits, all in the Change-Op
  wire-key constants / `field_resolver` / `projection_config_reader` allow-list.

### 4d. Frontend — shared service / UI layer: 1 real bypass

- `axios`/`fetch` outside `src/services/`: **2** — `pages/ZZPTripQuick.tsx:285` (**real bypass** of
  the shared api layer; also violates the ESLint raw-fetch guard added last cycle) and
  `components/examples/TenantAwareComponent.example.tsx:137` (documentation example — exempt).
- Raw overlay shape in frontend: **119 raw hits**, none of them a write bypass — they are the
  READ-side mapping in `services/membersConfigService.ts` (`MEMBERS_PARAM_KEYS`, the
  `field_overlay -> fields` adapter, and the "Phase-5 replacement" comments) plus `types/members.ts`
  declarations. `saveMembersParameter('field_overlay', ...)` write path: **0 live call sites**
  (the 23 hits are retired-path comments and the replacement `writeFieldConfig` helper).
- Hardcoded hex colours in TSX: **149** *(heuristic)* — theme-token candidates, not a correctness
  issue; report-only.

## Requirement 5 — Type safety

| Plane | Measure | Count | Delta |
| --- | --- | --- | --- |
| frontend | `: any` / `as any` / `<any>` in **production** code (mocks, `setupTests`, `*.d.ts` excluded) | **96** | DOWN 113 -> 96 |
| frontend | same grep including mocks/setup (raw) | 218 | dominated by `__mocks__/chakra-ui-react.tsx` (107) |
| backend | `def` lines without `->` in `services/` + `routes/` *(heuristic)* | **571** | method differs from last cycle; not comparable |
| backend | `def` lines without `->` across all of `backend/src` *(heuristic)* | **1253** | FLAT vs 1248 |
| SAM | `def` lines without `->`, non-test *(heuristic)* | **461** | FLAT vs 463 |

Concentration of production `any` (excluding mocks): `components/TenantAdmin/**` **58**,
`components/pivot/**` 12, `components/filters/**` 8, `components/charts/**` 4 — the tenant-admin
surface remains the single biggest concentration (60% of the total).

## Requirement 6 — Mobile compliance (frontend)

| Check | Count | Delta |
| --- | --- | --- |
| Fixed pixel width/min-width (non-exempt) | **13** | new measurement |
| TSX files with **no** responsive marker *(heuristic)* | **428** | approx stable vs 420 |
| Hover-only interactions (non-exempt) | **168** | approx stable vs 166 |
| Explicitly exempt (`mobile-exempt`) | **0** | = 0 |
| `index.html` viewport meta | **present** (`width=device-width, initial-scale=1`) | OK |

The raw TSX count is a proxy, not a violation list: it flags every file without `sm:`/`md:`/`lg:`/
`useMediaQuery`/`useBreakpointValue`, which includes small leaf components that inherit a responsive
container. The prior cycle's real fix (the 4 data-dense table pages wrapped in
`TableContainer`/`overflow`) still holds; the actionable subset is the **13 fixed-pixel** sites plus
any primary-flow file in the raw 428 with no container fallback.

## Requirement 7 — Stale documentation (light pass)

**Totals: 0 live stale docs** (2 path hits, both historical).

- `docs/archive/status-2026/manualsSysAdm/PERFORMANCE_IMPLEMENTATION_SUMMARY.md` and
  `docs/archive/BACKEND_RBAC_UPDATE_PLAN.md` reference `backend/src/debug_routes.py` and
  `backend/src/duplicate_performance_routes.py`, which no longer exist — but both files are in
  `docs/archive/**` and say so explicitly ("the performance REST endpoints no longer exist").
  Archive drift is history, not stale documentation -> not counted.
- No live doc references a deleted module, retired endpoint, or removed framework.

## Requirement 8 — Missing tests (coverage gaps)

Method: basename-reference heuristic (prompt §8), then TWO refinements applied here:
(a) **route-path verification** — a route module with no naming test is "covered-indirectly" when a
registered route path appears in `backend/tests/**` (`route_coverage.txt`: **18 covered-indirectly /
12 uncovered**); (b) **private-module rule** — `_`-prefixed children created by last cycle's splits are
**test-exempt-via-parent**.

| Plane | Raw NO-TEST | Real gaps (High/Medium/Low) | Exempt / covered |
| --- | --- | --- | --- |
| backend | **78** | **8** route modules (High) + **14** services (Medium) + **11** utils/renderers (Low) | 11 private-via-parent, 9 migrations, 2 entrypoints (`wsgi.py`, `gunicorn.conf.py`), 4 route helpers, 2 root route modules with tests, 18 covered-indirectly |
| SAM | **44** | **6** to verify (High: `handler/routes_table.py` + `handler/public_submission.py`) | ~38 private-via-parent (split children of `_membership_*`, `_config_*`, `_mail_*`, `_members_repository_*`, `_auth_*`) |
| frontend | **125** | **~10** logic files (High 2 / Medium 5 / Low 3) | ~115 presentational/type/exempt (see below) |

### 8a. Backend — High risk (untested route modules), 8

`routes/tenant_admin_details.py`; `routes/landing_page_routes/` **six**: `sysadmin_endpoints.py`,
`domain_endpoints.py`, `draft_endpoints.py`, `version_endpoints.py`, `branding_endpoints.py`,
`slug_endpoints.py`; `routes/environment_routes.py`.

(18 further route modules are covered-indirectly by a path-level test — e.g. `tenant_admin_config.py`,
`sysadmin_tenants.py`, `chart_of_accounts_routes.py`, `user_routes.py`, `system_health_routes.py`,
`media_asset_routes/*` — no task needed.)

### 8b. Backend — Medium risk (untested services / money / cache), 14

`services/media_asset/{lifecycle,reconcile,helpers,import_ops,store_register}.py` (5 — asset lifecycle
+ reconciliation); `xlsx_report_generators.py`, `xlsx_styles.py`, `xlsx_download_helpers.py` (3 —
financial exports); `mutaties_cache_{loader,models,queries}.py` (3 — cached financial mutations);
`services/zzp_trip_calculation_service.py`, `services/template_pdf_renderer.py`,
`scalability_workers.py`.

### 8c. Backend — Low risk / mostly exempt, 11

`services/landing_page_renderers/{cta_faq,testimonials,media,dispatch,pricing,hero}.py` (6 —
presentational HTML), `services/invoice_test_ai_rerun.py`, `pdf_decision_handler.py`,
`file_cleanup_actions.py`, `api_schemas.py`, `services/_projection_*`-style private helpers already
counted as exempt.

### 8d. SAM — 6 to verify (rest private-via-parent)

High: `handler/routes_table.py` (941 lines of analytics-set/table routes — **largest untested
handler module in the repo**), `handler/public_submission.py` (public intake = unauthenticated
surface). Medium: `handler/stale_bundle.py` (the stale-client guard itself),
`repository/mail_send_queue.py`, `repository/template_body_store.py`,
`domain/application_messages.py`. Everything else (`_membership_*`, `_config_*`, `_mail_*`,
`_members_repository_*`, `_pool_registry`/`_verifier`/`_jwks`/`_auth_errors`) is a split child
covered by its parent's suite (`test_members_repository`, `test_mail_send_worker`,
`test_auth_utils`, `test_config_fields_*`, ...).

### 8e. Frontend — 11 logic gaps (High 2 / Medium 5 / Low 4)

High: `components/TenantAdmin/MembersConfig/MembershipFeeEditModal.tsx` and
`MembershipFeeViewModal.tsx` (money; landed with spec 50 with no test),
`components/settings/PasskeySettings.tsx` (auth surface).
Medium: `MembersTypedField.tsx` (664 — per-type input/value adapters), `MembersParamSubEditor.tsx`,
`pivot/PivotBuilderModels.tsx`, `pivot/PivotBuilderMeasures.tsx`,
`TenantAdmin/TemplateManagement/FieldMappingEditor.tsx`.
Low: `filters/utils/yearGenerator.ts`, `SysAdmin/TenantTable.tsx`, `TenantAdmin/UserTable.tsx`,
`AppRoutes.tsx`.

**Test-exempt (recorded, NOT gaps):** `pages/public/blocks/*` (10 leaf blocks), public
layout/theme/meta components (6), `*.example.tsx` (2), `types/*` (5), `appPages.tsx` (prior-cycle
decision), `chakraMock.tsx` (mock helper), `NotFound`/`NotFoundPage`, the remaining MediaAsset admin
Tabs (presentational, driven by a tested service), and the SAM/backend private-module families above.

---

## Lessons / Recurring Issues

1. **Plan discipline — last cycle's task 15 was never started.** The "opportunistic split" task was
   the only unfinished item, and every file it named is unchanged or larger
   (`cognito_utils.py` 894 -> 908). Either schedule it as real work or stop listing it.
2. **The metric moved, it did not shrink.** Critical files 11 -> 1, but the 500-1000 band grew
   122 -> 134: decomposition necessarily populates the mid band. Track **files > 800 lines** and
   **lines inside >500-line files** next cycle, not just the critical count (avoid Goodhart).
3. **Splits create untested seams.** SAM raw NO-TEST went 17 -> 44 because each split added
   `_`-private children. The `test-exempt-via-parent` rule is now explicit in §8 — keep it, and add
   the sibling rule: a split child that is NOT exercised by its parent's tests is a Medium gap.
4. **The auth-guard shape repeated itself as the error envelope.** 32 inline auth guards were
   collapsed last cycle; the same anti-pattern now exists at ~298 `error_response()` sites with no
   decorator. Introduce the shared decorator BEFORE the count doubles (this cycle's High task).
5. **Two field models persisted through two cycles.** `evaluateShowWhen` / `buildInitialValues` are
   duplicated between the members form model and the public application form because spec `03b`
   scoped the admin editor only. This cycle closes it (High task 2).
6. **New debt arrived with new features (not from refactors):** spec 50 (`MembershipFee*` modals,
   untested, money) and the landing-page admin surface (6 route modules, 1 fetch bypass). Feature
   PRs are landing without their paired tests (steering "Change-With-Tests Contract").

## Notes

- This review is static/local only — it did NOT run CI or the test suite. Executing and triaging
  the Full Test Suite is the separate `prompt-test-suite-results.md` job.
- Do NOT fix these findings as part of generating this spec. This document is the analysis and
  `tasks.md` is the plan; the only thing executed here is task 19 (scan tooling), which had to
  land for §2's dead-code number to be reproducible.
- Raw scan outputs live under `.agent-output/cq/` (git-ignored).
- `vulture` lives at `backend/.venv/bin/vulture` (not the root `.venv`).
- Heuristic counts (file length excepted) must be re-verified before acting; §3/§4/§8 record the
  refinement applied to each.
