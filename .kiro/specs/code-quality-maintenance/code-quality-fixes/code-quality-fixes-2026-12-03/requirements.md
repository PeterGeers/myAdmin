# Requirements Document

Code Quality Fixes — 2026-12-03 (local, source-level scan).

**Status: Complete (2026-12-04)** — the findings below are the ORIGINAL scan snapshot, not a
post-fix re-measure; that is deliberate, so a re-measured count is recorded against the TASK
(`tasks.md`) rather than written back over the historical finding — e.g. the hex-colour finding still
reads 149 while its task note carries the 202-literals / 34-file production re-measure and the
styling-vs-data split. All 13 High, 8 Medium (14–21) and 5 Low (22–26) tasks are closed; evidence and
per-task status live in `tasks.md` (execution log + task notes). The scan itself changed no product
code; everything the execution changed is listed there.

## Introduction

This spec captures the findings of a **local, static, source-level** code-quality review (no
test-suite execution, no CI, no artifact download) run on 2026-12-03, and the prioritized
improvement tasks derived from them. Each requirement below is one scan dimension with its
findings, counts, and the delta against the previous run
(`code-quality-fixes-2026-12-01`, whose own tasks.md is **24/24 complete**).

Executing the Full Test Suite and triaging test/lint failures is a SEPARATE job
(`prompt-test-suite-results.md`) — it is out of scope here.

## Scan methodology / environment

- Run from `/home/peter/projects/myAdmin` (WSL Ubuntu), bash only (steering `41`).
- Global excludes applied to every dimension except §8: test files, `.venv/`, `node_modules/`,
  `__pycache__/`, `build/`, `dist/`, `.hypothesis/`, `mysql_data/`, `.agent-output/`, and SAM
  build artifacts (`sam/**/.aws-sam/**`).
- File-length counting excludes tests by construction (`*/tests/*`, `__tests__`, `*.test.*`,
  `*.spec.*`, `*.d.ts`, `__init__.py`, `conftest.py`, `test_*.py`, `*_test.py`).
- Dead code: canonical wrapper `python3 scripts/dead_code_scan.py` (resolves the pinned vulture
  2.16 in `backend/.venv`, source-only, >= 80 % confidence).
- SAM CRUD/shape guard: `python3 scripts/check_sam_config_crud.py` (the executable steering-39
  guard) run in report mode — it returned `[OK]` (rules a/b/d clean).
- Heuristic counts (§3/§4/§5/§6/§8) over-count by construction (comments, docstrings, mocks,
  multi-line signatures). Each is recorded together with the refinement applied. Two heuristics
  were refined differently from the 2026-12-01 run (backend NO-TEST matching, frontend `any`
  matching) — those deltas are NOT like-for-like and are labelled as such.
- Raw scan dumps: `.agent-output/cq-2026-12-03/` (git-ignored): `file-length.txt`,
  `file-length-counts.txt`, `dead-code.txt`, `duplicates.txt`, `bypasses.txt`, `sam-guard.txt`,
  `type-safety*.txt`, `mobile*.txt`, `missing-tests.txt`, `backend-missing-any.txt`,
  `missing-refined.txt`, `steering-health.txt`, `stale-docs.txt`.

## Glossary

- **Plane** — `backend` (Flask/MySQL), `sam` (Lambda/DynamoDB members app), `frontend`
  (React/Chakra).
- **Bypass** — hand-rolled code that re-implements a shared building block instead of using it.
- **Critical file** — a non-test source file > 1000 lines. **Mid-band** — 500–800 lines.
- **Missing-test candidate** — a source file whose basename no test file mentions
  (filename heuristic; §8 records the refinement per plane).
- **Test-exempt** — barrels/indexes, types-only, generated code, entrypoints, migrations, or a
  `_`-private split child exercised through its parent module's suite.

## Summary

| Dimension | Count (this run) | Delta vs 2026-12-01 |
| --- | --- | --- |
| Files 500–1000 lines | **130** (be 69 / sam 23 / fe 38) | DOWN 134 → 130 (be 71→69, fe 42→38, SAM 21→23) |
| Files > 1000 lines (critical) | **0** | DOWN 1 → 0 (`sam/handler/app.py` 1036 → 725) |
| Files > 800 lines | **0** | DOWN 3 → 0 (task 14 splits held: PR #301, `a7afbd08`) |
| Total lines inside > 500-line files | **80,376** (be 42,738 / sam 14,736 / fe 22,902) | new metric — the MASS, not just the count |
| Dead code (vulture >= 80, source) | **0** (be 0 / sam 0); 0 frontend orphans | = 0 (the last orphan, `chakraMock.tsx`, is gone) |
| Duplicate patterns | **1 residue group** (`formatAmount` ×7 local copies) + **1 systemic** (route error envelope, **283** `error_response()` sites) | helper pairs D1–D4 stay resolved; envelope 298 → 283 |
| Framework/reusable-block bypasses | be 0 / SAM 0 / fe 0 | fe fetch 1 → **0** (real bypass closed) |
| SAM raw-shape boundary leaks (steering 39) | **0 real** (raw hits = wire-key constants, deliberate read/validate sites, docstrings) | = 0 |
| SAM foolproof-CRUD violations (ADR 0009) | **0** (`check_sam_config_crud.py` → `[OK]`) | = 0 |
| Type safety | fe prod `any` **38** (46 raw incl. 8 `react-i18next.d.ts`) / be hints **1,262** whole-src (**580** services+routes) / SAM **462** | fe 96 → 38 *(method differs — broader prior match)*; be/SAM flat |
| Mobile not-optimized | fixed-px **13 raw → 0 real** / no breakpoint **243 TSX** *(heuristic)* / hover-only **164** / exempt **0** | fixed-px 13 → 13 raw but 0 real (all inside one responsive CSS generator); 428 → 243 *(tests now excluded)* |
| Stale documentation (live) | **0** | = 0 (2 archive hits + 2 doc placeholders) |
| Missing tests | be **42** raw → **18** refined → **8** real gaps; SAM **51** raw → **18** refined → **6** to verify; fe **128** raw → **10** logic gaps | be 78 → 42 raw; SAM 44 → 51; fe 125 → 128 (raw counts moved with splits/added tests; real gaps DOWN) |

### Headline

1. **The critical-length debt is closed AND the mid-band trigger holds.** 0 non-test source files
   are over 800 lines in any plane (backend max **800**, SAM max **775**, frontend max **797**).
   The 2026-12-01 task 14 claim is verified, not assumed.
2. **The mass barely moved.** 130 files × 500–800 lines = **80,376 lines** inside > 500-line files.
   Decomposition relocates bulk into the band; the next cycle must reduce TOTAL lines, not the
   headline count (the Goodhart guard from last cycle's lesson 2).
3. **NEW — three always-on steering files silently do not load.** `30-backend-api-flask-mysql.md`
   opens with `" ---"` (leading space), `43-cicd-deploys.md` opens with a stray `Yes`, and
   `41-shell-environment.md` declares `inclusion: always` (not a legal Kiro mode). All three fail
   closed and inject ZERO context on every turn — `30` is the ONLY file carrying the API
   conventions, `43` the only CI/CD rules, `41` the only terminal rules.
4. **NEW — steering 39 claims enforcement that does not exist.** It names
   `scripts/check_sam_service_access.py` as "a committed guard ... wired into `.githooks/pre-commit`
   and CI". No such file exists anywhere in the repo; the real guard is
   `scripts/check_sam_config_crud.py` (`.githooks/pre-commit:133`, `pr-gate.yml:64`,
   `full-test-suite.yml:359`). A steering file that describes a guard that isn't there is worse
   than silence — it makes removals look safe.
5. **RECURRING — the route error envelope is only 15 sites smaller** (298 → 283). Last cycle's
   task 1 migrated 3 files (50 handlers); every other route file still hand-writes the envelope.
6. **RECURRING — `formatAmount` local copies are exactly the residue last cycle recorded** (7).

**WINS (verified, not assumed)**

1. `check_sam_config_crud.py` → `[OK]`; `backend/scripts/check_projection_config_authorship.py`
   exists and is wired in `backend-code-quality.yml:61`, `pr-gate.yml:63`, `full-test-suite.yml:82`;
   0 raw governance writes outside the sanctioned Change-Op repo/migrations.
2. Backend DB discipline holds: **0** `mysql.connector` imports outside
   `database.py`/`scalability_manager.py`; the 2 raw-SQL f-string hits are **bound parameters**
   (`cursor.execute(query, [administration, f"Opening Balance {year}"])`), not interpolation.
3. SAM layering holds: 0 inline `boto3.resource('dynamodb')`, 0 JWT/JWKS decoding outside
   `sam/shared`, 0 raw-shape key in a response (guard rule b).
4. Frontend service-layer bypass is closed: the only `fetch(` outside `src/services/` is
   `components/examples/TenantAwareComponent.example.tsx:137` (documentation example, guard-exempt).
5. Dead code stays at 0 source findings, and the last orphan (`chakraMock.tsx`) is gone.

---

## Requirement 1 — File length (split candidates)

**Totals:** **130** non-test source files in 500–1000 lines; **0** over 1000; **0** over 800;
**80,376** total lines inside files > 500 lines.

| Plane | 500–800 | > 800 | > 1000 | Lines inside > 500 files |
| --- | --- | --- | --- | --- |
| backend | 69 | 0 | 0 | 42,738 |
| sam | 23 | 0 | 0 | 14,736 |
| frontend | 38 | 0 | 0 | 22,902 |
| **total** | **130** | **0** | **0** | **80,376** |

### 1a. Critical (> 1000 lines) — 0

Nothing to split at the critical band. (2026-12-01: SAM 1 — `handler/app.py` 1036; now 725.)

### 1b. Over the mid-band trigger (> 800 lines) — 0

Nearest to the line: `services/cognito_service.py` **800** (exactly at it),
`components/members/analytics/MemberPivotViews.tsx` **797**, `pattern_analyzer.py` **793**,
`services/budget_mutation_service.py` **792**, `types/members.ts` **786**, `database.py` **782**.

### 1c. Largest files in the band, with the extraction seam

**backend (top 12 of 69)**

| Lines | File | Extraction seam |
| --- | --- | --- |
| 800 | `services/cognito_service.py` | pool ops vs user ops vs group ops |
| 793 | `pattern_analyzer.py` | detection vs scoring vs persistence |
| 792 | `services/budget_mutation_service.py` | create/update vs line handling vs totals |
| 782 | `database.py` | connection/pool vs dialect helpers vs query helpers |
| 777 | `services/tenant_provisioning_service.py` | provisioning steps vs module enablement vs rollback |
| 763 | `services/parameter_service.py` | resolution chain vs caching/revision vs seeding |
| 739 | `pattern_detection.py` | detectors per pattern family |
| 739 | `hybrid_pricing_optimizer.py` | scoring vs constraints vs output shaping |
| 736 | `services/template_service.py` | template CRUD vs preview vs validation |
| 728 | `services/invoice_email_service.py` | message assembly vs transport vs retry |
| 727 | `app.py` | app factory vs error handlers vs blueprint registration |
| 722 | `routes/chart_of_accounts_routes.py` | chart CRUD vs import/export endpoints |

**sam (all 23)**

| Lines | File | Extraction seam |
| --- | --- | --- |
| 775 | `domain/fixed_fields.py` | platform field definitions vs per-field handlers |
| 762 | `domain/_membership_writes_fieldconfig.py` | field-write ops vs validation hooks |
| 756 | `handler/authorization.py` | capability resolution vs scope routing vs variants |
| 725 | `handler/app.py` | dispatch wiring vs handler entry |
| 722 | `domain/_membership_writes_validation.py` | validation per write family |
| 720 | `repository/_fields_overlay_reader.py` | overlay read vs resolved-view assembly |
| 693 | `repository/projection_config_write_repository.py` | Change-Op apply vs conditional write |
| 670 | `repository/slug_marker_store.py` | marker write vs lifecycle lookups |
| 666 | `domain/_membership_writes_application.py` | application write families |
| 660 | `domain/attribute_catalog.py` | catalog definitions vs lookup/normalisation |

**frontend (top 12 of 38)**

| Lines | File | Extraction seam |
| --- | --- | --- |
| 797 | `components/members/analytics/MemberPivotViews.tsx` | stateful body vs sub-views (hook extraction) |
| 790 | `components/members/analytics/MemberMailCompose.tsx` | compose form vs recipient/template selection |
| 786 | `types/members.ts` | split by domain (field / membership / mail / analytics) |
| 763 | `components/TenantAdmin/MembersConfig/ApplicationFormBuilder.tsx` | block editor vs preview vs publish |
| 740 | `components/TenantAdmin/MembersConfig/MembersFieldModal.tsx` | field editor vs override panels |
| 736 | `components/members/analytics/MemberFieldPicker.tsx` | picker list vs drag/sort vs persistence |
| 726 | `components/members/analytics/MemberTemplateManager.tsx` | list vs editor vs import/export |
| 700 | `components/TenantAdmin/MembersConfig/ApplicationFieldModal.tsx` | field editor vs show-when config |
| 664 | `components/TenantAdmin/MembersConfig/MembersTypedField.tsx` | per-type renderers vs value adapters |
| 645 | `src/App.tsx` | providers vs route mounting |
| 643 | `components/pivot/PivotResultTable.tsx` | table vs cell renderers |
| 598 | `components/members/analytics/addressLabelService.ts` | formatting vs label layout |

## Requirement 2 — Dead code

**Totals: 0 source findings at vulture >= 80** (backend 0 / SAM 0), exit 0.

- Canonical: `python3 scripts/dead_code_scan.py` → `TOTAL: 0 dead-code finding(s); scope=source only`.
- `--include-tests` reproduces the noisy fixture view (341 hits on 2026-12-01) and remains
  non-canonical.
- Frontend orphans: the single 2026-12-01 candidate
  (`components/TenantAdmin/TemplateManagement/chakraMock.tsx`) **no longer exists** (verified: the
  path is gone and a repo-wide grep for `chakraMock` returns nothing). **0 orphans.**
- No new unused-export candidates: the repeated-export scan returns only `count == 2` icon
  re-exports (e.g. `WarningIcon`, `SunIcon`) plus `buildInitialValues` / `resolveLocale`
  (both triaged in §3).

## Requirement 3 — Duplicate / near-duplicate code

### 3a. Helper duplication — 1 residue group

| # | Symbol | Locations | Verdict |
| --- | --- | --- | --- |
| D1 | `formatAmount` | shared `utils/financialReportUtils.ts:15` + **7 local copies**: `pages/CheckReferencePage.tsx:39`, `pages/BudgetDashboard.tsx:32`, `pages/STRChannelRevenuePage.tsx:41`, `components/reports/BudgetDashboardTab.tsx:26`, `components/reports/BnbYearMonthMatrix.tsx:49`, `components/reports/BnbActualsReport.tsx:90`, `components/DuplicateWarningDialog.tsx:73` | **RECURRING** — unchanged since 2026-12-01 (recorded there as residue needing a per-view display decision) |

**Resolved and NOT to be re-opened**

- `buildInitialValues` — the members copy in `components/members/fieldFormModel.ts:70` is a thin
  WRAPPER over the shared `seedFlatValues` (adds the always-present `region` key + the member
  reader); the public form re-exports the shared function
  (`components/public/application/applicationForm.model.ts:52`). Not a duplicate.
- `evaluateShowWhen` — one home, `shared/fieldModel.ts`; both forms re-export it.
- `isValidEmail` — one home (`utils/validationHelpers.ts`); the scan finds no second definition.
- Name clash only (different semantics, do not merge): `resolveLocale` in
  `utils/pivotFormatting.ts:108` (language → BCP 47 for `Intl`) vs
  `components/public/application/applicationForm.model.ts:40` (input → `SupportedLocale`).

### 3b. Systemic duplication — the route error envelope

`backend/src/routes/error_responses.py` now provides `handle_route_errors()` /
`legacy_handle_route_errors()`; only four files adopt it:

- decorator call sites: **61** lines total in `error_responses.py` (8), `zzp_routes.py` (18),
  `zzp_trip_routes.py` (18), `banking_routes.py` (17) — i.e. ~50 handlers.
- `error_response()` call sites **outside** the decorator: **283** (was 298).
- Worst remaining `except Exception` files: `services/template_service.py` **15**,
  `routes/tenant_admin_storage.py` **13**, `routes/zzp_debtor_routes.py` **11**,
  `routes/system_health_routes.py` **11**, `routes/pivot_routes.py` **10**,
  `routes/budget_routes.py` **10**, `routes/budget_ai_routes.py` **10**,
  `services/banking_service.py` **9**, `routes/asset_routes.py` **9**,
  `routes/aangifte_ib_routes.py` **9**.

Each copy can drift on status code, log level, and payload shape — the same drift class the 32
inline auth guards carried before they were collapsed.

### 3c. Schema-level duplication (checked, not duplicated)

`types/members.ts` `field_overlay` declarations and `services/membersConfigService.ts`
`MEMBERS_PARAM_KEYS` / `MEMBERS_PARAM_TO_CONFIG_KEY` are the READ-side adapter to the SAM wire
contract, not a second model (steering 39 permits the documented adapter).

## Requirement 4 — (Non-)use of frameworks / reusable building blocks

### 4a. Backend — DB / auth / route layer: 0 real bypasses

- Raw `mysql.connector` outside `database.py` / `scalability_manager.py`: **0**.
- SQL f-string sites: **2** (`services/year_end_journal_entries.py:337,379`) — both
  `cursor.execute(query, [administration, f"...{year}"])`, i.e. **bound parameters**. No
  injection risk; no action.
- Route modules without a shared auth decorator: **15 files**, all legitimate:
  `routes/__init__.py`, `media_asset_routes/__init__.py`, `landing_page_routes/__init__.py`,
  `service_accessors.py`, `static_routes.py`, `security_headers.py`, `str_blueprint.py`
  (aggregator), `sysadmin_routes.py` (aggregator), `tenant_admin_template_constants.py`,
  `_tenant_admin_users_shared.py` / `_tenant_admin_users_notifications.py` (helpers),
  `signup_routes.py` (public), `environment_routes.py` (health/version), `config_routes.py`
  (documented public ledger/members params), `landing_page_routes/public_endpoints.py` (public).
  → **0 real bypasses.**
- `is_tenant_admin(` inline guards in `backend/src/routes`: **0** (holds from last cycle).

### 4b. SAM — DynamoDB boundary (steering 35/39): 0 bypasses

- `boto3` / direct DynamoDB verbs outside `/repository/`, tests, `dynamodb_client.py`: **2**, both
  sanctioned migrations (`migration/membership_type_catalog_to_field_options.py:585`,
  `migration/functional_groups_list_to_map.py:336`).
- Inline `boto3.resource('dynamodb')`: **0**. JWT/JWKS decoding outside `sam/shared`: **0**.
- Raw accessors `get_raw_*` / `*_overlay`: **9**, all repository-owned
  (`repository/_fields_overlay_reader.py:92,142` and the `members_repository` family) — by design.

### 4c. SAM — foolproof-CRUD (ADR 0009 / steering 39 / spec 03): 0 violations

- `python3 scripts/check_sam_config_crud.py` → `[OK] … no raw governance-table writes outside the
  Change-Op write repository, no raw storage-shape key in an API response, and no 03a
  anti-reintroduction findings (rules a/b/d clean)`.
- The 56-raw-hit triage of 2026-12-01 still applies: members-table writes in
  `repository/_members_repository_*.py`, the 2 sanctioned migrations, and comments describing the
  atomic `update_item` path write.
- Whole `functional_groups` assembly outside repository/tests: **5**, all Change-Op wire-key
  constants, `field_resolver` and the `projection_config_reader` allow-list.

### 4d. Frontend — shared service / UI layer: 0 real bypasses

- `axios`/`fetch` outside `src/services/`: **1**,
  `components/examples/TenantAwareComponent.example.tsx:137` (documentation example, inside the
  ESLint raw-fetch guard's `ignores`). **0 real.**
- Retired whole-overlay write path (`saveMembersParameter('field_overlay', …)` /
  `writeFieldConfig` as a live call): **0 live call sites** — the 30+ hits are the Phase-5
  replacement comments and the `resolveWriteTarget` authoring-key helper (per-identity Change-Op).
- Hardcoded hex colours in TSX: **149** *(heuristic, report-only — theme-token candidates, no
  correctness impact).*

## Requirement 5 — Type safety

| Plane | Measure | Count | Delta |
| --- | --- | --- | --- |
| frontend | `: any` / `as any` / `<any>` in **production** code (tests, `__mocks__`, `setupTests`, `*.d.ts`, `examples/` excluded) | **38** | 96 → 38 *(NOT comparable: last cycle's match was broader)* |
| frontend | same grep including `*.d.ts` | 46 | 8 of them are `react-i18next.d.ts` resource typings |
| backend | `def` lines without `->` across `backend/src` *(heuristic)* | **1,262** | FLAT vs 1,253 |
| backend | same, `services/` + `routes/` only *(heuristic)* | **580** | FLAT vs 571 |
| SAM | `def` lines without `->`, non-test *(heuristic)* | **462** | FLAT vs 461 |

Production `any` concentration: `components/pivot/**` **10** (`PivotViewsTab` 4, `usePivotConfig` 2,
`PivotResultTablePivoted` 2, `PivotBuilderFilters` 2), `components/charts/ViolinChart.tsx` **4**,
`components/filters/**` **6** (`GenericFilter` 3, `FilterPanel` 3), `YearEndClosureSection.tsx` **3**.
No `any` in `services/members`, `membersConfigService`, or any SAM-mirroring type module.

Top un-hinted backend files: `database.py` 37, `security_audit.py` 24,
`performance_optimizer.py` 23, `database_migrations.py` 19, `auth/tenant_context.py` 17,
`services/cognito_service.py` 16, `routes/zzp_routes.py` 16.
Top un-hinted SAM files: `repository/members_repository.py` 65, `_config_fields_field_ops.py` 15,
`_config_fields_slug_ops.py` 14, `domain/template_service.py` 13.

## Requirement 6 — Mobile compliance (frontend)

| Check | Count | Delta |
| --- | --- | --- |
| Fixed pixel width/min-width (non-exempt) | **13 raw → 0 real** | = 13 raw; all inside one responsive CSS generator |
| TSX files with **no** responsive marker *(heuristic)* | **243** | 428 → 243 *(tests now excluded by the global rule)* |
| Hover-only interactions (non-exempt) | **164** | approx stable (168) |
| Explicit `mobile-exempt` markers | **0** | = 0 |
| `index.html` viewport meta | **present** (`width=device-width, initial-scale=1`) | OK |

- All 13 fixed-pixel matches are inside `components/TenantAdmin/MembersConfig/pageStyles.ts`
  (`buildPageCss`, lines 308–383) — the PUBLISHED-page CSS string. It carries
  `@media (max-width: 768px)` / `(max-width: 480px)` breakpoints and uses `max-width` plus
  `flex:1; min-width:280px` children, so the widths are responsive by construction. **0 violations.**
  The other 2 matches (`ApplicationFormPreview.tsx:49,172`) are comments.
- The 243 no-breakpoint count is a proxy, not a violation list: it includes leaf components that
  inherit a responsive container. The actionable subset is the primary-flow surface where a wide
  table/grid or full-page layout could overflow on mobile: `pages/Login.tsx`,
  `pages/TransactionsPage.tsx`, `pages/CheckAccountsPage.tsx`, `pages/BudgetLinesPage.tsx`,
  `pages/ZZPInvoices.tsx`, `pages/ZZPTripQuick.tsx`, `pages/ZZPDebtors.tsx`,
  `pages/STRChannelRevenuePage.tsx`, `pages/MembersPage.tsx`, `pages/MemberAnalyticsPage.tsx`,
  `components/BankingProcessor.tsx`, `components/BankingPatternPanel.tsx`.
- Hover-only: 164 `_hover` sites with no tap-equivalent check — cosmetic unless on a primary
  action; no exemptions recorded.

## Requirement 7 — Stale documentation (light pass)

**Totals: 0 live stale docs.**

- Automated path check over `docs/**`, `README.md`, `SETUP.md`, `.kiro/steering`,
  `.kiro/skills`: 4 misses — `backend/src/debug_routes.py`,
  `backend/src/duplicate_performance_routes.py` (both only under `docs/archive/**`, which document
  the deletion itself = history), and `backend/src/services/my_service.py` / `some_file.py`
  (illustrative placeholders in a how-to guide). No live doc names a deleted module, retired
  endpoint, or removed framework.

## Requirement 8 — Missing tests (coverage gaps)

Method: basename heuristic per plane, then refined. Backend uses the **any-mention** heuristic
(the same method as 2026-12-01; the import-only variant yields 265 false gaps because tests
`patch()` modules by dotted string). SAM uses any-mention. Frontend uses basename-mention inside
`*.test.ts(x)`.

| Plane | Raw NO-TEST | Refined | Real gaps (risk tier) | Test-exempt |
| --- | --- | --- | --- | --- |
| backend | **42** | **18** | **8** (High 4 route/auth, Medium 2 money, Low 2) | 9 migrations, 2 entrypoints (`wsgi.py`, `gunicorn.conf.py`), `_`-private split children (11), `api_schemas.py`, `security_headers.py`, `service_accessors.py`, the 2 blueprint aggregators, `tenant_admin_template_constants.py` |
| SAM | **51** | **18** | **6** to verify (High 3 handlers, Medium 3) | `_`-private split children (`_membership_*`, `_config_*`, `_members_repository_*`) covered by parent suites; migration children |
| frontend | **128** | — | **10** logic files (High 3 / Medium 5 / Low 2) | ~118 presentational/type/example files (`pages/public/blocks/*` 10, `LandingPage/*` 25, `MediaAssetAdmin/*` 6, `types/*` 5, `*.example.tsx`) |

### 8a. Backend — High (untested route / auth surface), 4

`routes/landing_page_routes/image_endpoints.py`; `routes/media_asset_routes/admin_endpoints.py`,
`admin_maintenance_endpoints.py`, `user_endpoints.py`; plus **auth** modules
`auth/cognito_roles.py` and `auth/cognito_responses.py` (name-level gaps; they are exercised
indirectly via `test_cognito_utils` / `test_auth_*` — verify before writing a new suite).

### 8b. Backend — Medium (money / booking logic), 2

`str_bookings_insert.py`, `str_bnb_aggregation.py` (booking insert + B&B aggregation:
money-adjacent, and no test names either module).

### 8c. Backend — Low, 2

`services/invoice_test_ai_rerun.py`, `services/media_asset/unregistered_ops.py`
(`services/landing_page_renderers/cta_faq.py` is presentational HTML).

### 8d. SAM — 6 to verify

High: `handler/routes_table_admin.py`, `handler/routes_table_member.py`,
`handler/routes_table_analytics.py` (route surfaces — likely dispatched through
`test_members_routes` / `test_handler_repository_boundary` by PATH, not by name).
Medium: `handler/error_mapping.py`, `handler/stale_bundle.py`, `worker/mail_send_ses.py`
(+ its `mail_send_audit` / `mail_send_render` siblings are exercised through
`test_mail_send_worker`'s worker-level suite). `handler/public_submission.py` is referenced
(`test_public_app_edge.py`) — covered.
Repository-layer gaps to check while there: `projection_change_op_paths.py`,
`projection_change_op_contracts.py`, `mail_send_queue.py`, `template_body_store.py`.

### 8e. Frontend — 10 logic gaps

High: `components/TenantAdmin/MembersConfig/useApplicationFormWrites.ts` (the four write handlers —
the Change-Op commit path), `components/TenantAdmin/UserRoleEditor.tsx` (role assignment),
`components/members/analytics/usePivotModalState.ts` (extracted this cycle; covered indirectly by
`MemberPivotViews.test.tsx` — verify, do not duplicate).
Medium: `MembersConfig/MembersParamSubEditor.tsx`, `MembersConfig/useApplicationFormLoad.ts`,
`MembersConfig/applicationFormLookAndFeel.model.ts`, `pivot/PivotBuilderModels.tsx`,
`pivot/PivotBuilderMeasures.tsx`, `TemplateManagement/FieldMappingEditor.tsx`.
Low: `filters/utils/yearGenerator.ts`.
Also: `services/members/{membersAnalyticsApi,membersMailRunsApi,membersSchedulesApi,membersPreferredListApi}.ts`
(the task-10 per-family split children) are covered through `membersApiService.test.ts` at the
barrel — record as test-exempt-via-parent.

## Requirement 9 — Steering & skills health

Scope: `.kiro/steering/*.md` (23 files) + `.kiro/skills/*.md` (4 files). Order of judgement:
correctness → relevance → compactness. These files are written for the AI tooling as the prime
audience, so a defect here is a correctness bug, not a doc nit.

### 9a. Correctness — 5 defects (each blocks or misleads every relevant turn)

| # | File | Defect | Effect |
| --- | --- | --- | --- |
| C1 | `steering/30-backend-api-flask-mysql.md` | line 1 is `" ---"` (leading space, byte-verified with `cat -A`) | front-matter never parses → the ONLY API-conventions file **never loads** |
| C2 | `steering/43-cicd-deploys.md` | line 1 is `Yes` (stray text before the fence) | `inclusion: auto` never parses → the ONLY CI/CD + promote-to-prod runbook **never loads** |
| C3 | `steering/41-shell-environment.md` | `inclusion: always` — not a legal Kiro mode (`auto`/`fileMatch`/`manual`) | file **never loads**, and it owns the terminal rules the scan prompt itself depends on |
| C4 | `steering/39-backend-data-access-sam-dynamodb.md:128` | names `scripts/check_sam_service_access.py` as a committed, pre-commit/CI-wired guard — **no such file exists**; the real guard is `scripts/check_sam_config_crud.py` (`.githooks/pre-commit:133`, `pr-gate.yml:64`, `full-test-suite.yml:359`) | a false enforcement claim in a `fileMatch` rule file → future edits trust a guard that cannot fail |
| C5 | `skills/commands.md:75` | `python scripts/database/fix_database_views.py` (repo-root path) — the file is `backend/scripts/database/fix_database_views.py` | the documented command fails from the documented working directory |

All other artifacts a file names exist: the other 4 `MISSING-SCRIPT` candidates resolve to
`backend/scripts/…` (present); 0 missing workflows; 0 dangling `.kiro/**.md` references;
0 `fileMatch` files without a `fileMatchPattern`.

### 9b. Relevance — 2 issues

| # | Item | Verdict |
| --- | --- | --- |
| R1 | Mode disagreement: `steering/39-…` is `fileMatch` (pattern `sam/**/*.py`) but is listed in **neither** the `00-index.md` mode table nor `.clinerules` | add `39` to both (`fileMatch`) — keep the file, fix the registry |
| R2 | One fact in two homes: `## The rules` (×2), `## Related` (×2), `## Reference` (×2), `## Keep tests in sync with product code` (×2) across steering files | **trim to pointer** in one of each pair; the duplicated `## Keep tests in sync with product code` sections are the Change-With-Tests Contract restated in `30` and `32` |

Orphan skills: none (all four `.kiro/skills/*.md` are listed in `.clinerules`, and every
`.clinerules` skill exists). Superseded prose: the `no longer` / `placeholder` hits in `41`, `23`,
`31` are live rules, not drift — no action. `35-sam-module-architecture-sam.md:14` mentions
`inclusion: auto` inside a rationale sentence (a scan false positive, not a mode).

### 9c. Compactness — 19 files over the 100-line ceiling

| Lines | File | Mode | Verdict / plan |
| --- | --- | --- | --- |
| 320 | `steering/35-sam-module-architecture-sam.md` | auto | **split**: layers+responsibility+non-negotiables (17–124) and "how this composes" (143–155) stay in `35`; TEST/PROD stack split (125–142) → pointer to `43`; public-intake fence (156–255) → its own `fileMatch` file; "why generic" (256–291) trim |
| 284 | `steering/43-cicd-deploys.md` | auto (broken — C2) | **split**: rulesets-as-code + quality gates vs deploy workflows vs promote runbook (220–246) |
| 226 | `steering/20-platform-architecture.md` | auto | **trim to pointer**: S-step status → `00-index` (single source); keep the two-plane model |
| 212 | `steering/34-backend-testing.md` | fileMatch | **trim**: worked examples + marker tables densify; keep conventions |
| 188 | `steering/41-shell-environment.md` | auto (broken — C3) | **trim** after C3: keep the 10 rules, drop the AWS-access narrative (point to `#database`) |
| 186 | `steering/36-config-and-parameters.md` | auto | **trim to pointer**: DB connection detail → `#database`; keep parameter/flag rules |
| 163 | `skills/specs-reference.md` | auto | **trim**: the three worked spec examples collapse to 3 lines; keep lifecycle + statuses |
| 158 | `steering/23-aws-accounts.md` | auto | **trim**: Cognito-pool history → `00-index` status block; keep the account/pool registry |
| 157 | `steering/39-backend-data-access-sam-dynamodb.md` | fileMatch | **trim** after C4: the enforcement section restates the guard's rules — keep the command + allow-list pointer |
| 147 | `skills/database.md` | auto | **trim**: Railway CLI recipes vs wrapper recipes dedupe; keep one path |
| 136 | `steering/31-backend-database-flask-mysql.md` | fileMatch | **trim**: connection/wrapper how-to → `#database` |
| 134 | `steering/30-backend-api-flask-mysql.md` | fileMatch | **trim** after C1: the route-error-envelope guidance duplicates `37`'s registry entry |
| 127 | `steering/12-project-structure.md` | auto | **trim**: directory listing → the tree itself |
| 122 | `skills/commands.md` | auto | **trim/densify** after C5: Docker + DB + Railway blocks into one table |
| 121 | `steering/40-spec-workflow.md` | auto | **trim**: lifecycle prose → `#specs-reference` pointer |
| 121 | `steering/10-product.md` | auto | **trim**: the product narrative to one paragraph + pointers |
| 111 | `steering/00-index.md` | auto | **trim**: the one-paragraph model is its ONLY home — keep it, cut the reading-order rationale |
| 102 | `steering/38-sam-module-field-config.md` | auto | **trim**: 2 lines to get under the ceiling; fold duplicate bullets |
| 101 | `steering/37-shared-building-blocks.md` | auto | **trim**: 1 line; the registry table is the value — cut the intro prose |

Under the ceiling (no action): `11-tech-stack`, `21-identity`, `22-authentication`,
`32-frontend-ui`, `33-frontend-testing`, `42-local-dynamodb-testing`, `skills/pr-checklist`.
---

## Compare with the previous run (`code-quality-fixes-2026-12-01`)

1. **Counts going down:** critical files 1 → 0; over-800 files 3 → 0; mid-band 134 → 130;
   dead code 0 = 0; bypasses 1 → 0; raw-shape leaks 0 = 0; CRUD violations 0 = 0;
   stale docs 0 = 0; backend missing-test raw 78 → 42; frontend prod `any` down (method differs).
2. **Recurring items (planned last cycle, still present):**
   - **Route error envelope** — task 1 was scoped to 3 files by design; 283 `error_response()`
     sites remain across ~20 route/service files. The count fell only 298 → 283.
   - **`formatAmount` local copies** — recorded as residue in 2026-12-01 §3a; still 7.
   - **Mid-band splits** — the "opportunistic" task is the only kind that can never finish:
     130 files, 80,376 lines. It needs a MASS target, not a file count.
3. **New debt since the last run:**
   - **3 steering files that do not load** (C1–C3) — all `auto`-critical topics, all silent.
   - **Steering 39** describes a guard that was never committed (C4) and is missing from both
     mode registries (R1).
   - **SAM mid-band grew** 21 → 23 (split children); frontend shrank 42 → 38; backend 71 → 69.
   - **SAM raw NO-TEST grew** 44 → 51 (payment for more private split children; the refined
     real-gap set stayed at 6, so no regression in the refined view).

## Lessons / Recurring Issues

1. **Verify the always-on layer first.** Three steering files were silently dead — one of them
   (`30`) owns the API conventions every backend change is supposed to follow, and one (`41`) owns
   the terminal rules. A one-line front-matter guard in pre-commit is cheaper than any refactor and
   would have caught all three. Correctness of the context layer outranks every cosmetic task.
2. **A guard that is described but absent is worse than no guard.** Steering 39's enforcement
   paragraph has been false for at least two cycles while the REAL guard
   (`scripts/check_sam_config_crud.py`) sits unmentioned in the neighbouring sentence. Fix the
   fact, and let the executable guard own the rule list.
3. **Decomposition relocates mass; it does not remove it.** Critical 1→0 and >800 3→0 are real
   wins, but the same code now sits as 130 files / 80,376 lines in the 500–800 band. Next cycle
   must target TOTAL lines inside >500-line files, and treat any band growth as a regression.
4. **Half-migrated patterns drift.** The route error envelope has been "in progress" for two
   cycles; until the remaining ~280 sites move, new handlers copy whichever neighbour they see.
   Scope the migration to completion (one file family per PR) or retire the plan.
5. **Splits create name-level test gaps.** SAM raw NO-TEST 44 → 51 is mostly `_`-private children;
   keep the test-exempt-via-parent rule, and add its sibling: a split child NOT exercised by the
   parent's suite is a Medium gap (`projection_change_op_paths.py`, `mail_send_queue.py`).
6. **Feature PRs still land without their paired tests.** `useApplicationFormWrites.ts` (the
   Change-Op commit path), `UserRoleEditor.tsx`, and the landing-page admin surface (25 untested
   files) arrived with no suite — the Change-With-Tests Contract is not being enforced at review.

## Notes

- Static/local only — CI and the test suite were NOT run. `python3 scripts/check_sam_config_crud.py`
  and `python3 scripts/dead_code_scan.py` are static guards, not test runs.
- Do NOT fix these findings here — this document is the analysis; `tasks.md` is the plan.
- Raw scan dumps: `.agent-output/cq-2026-12-03/` (git-ignored). vulture lives at
  `backend/.venv/bin/vulture` (not the root `.venv`).
- Heuristic counts must be re-verified before acting; each requirement records its refinement.
| Steering & skills health | **5 correctness**, **2 relevance**, **19** files over the 100-line ceiling | new dimension measurement |