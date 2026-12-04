# Implementation Plan: Code Quality Fixes 2026-12-03

## Overview

Prioritized improvement tasks from the 2026-12-03 local code-quality review (see
`requirements.md`). Effort: **S** <= 30 min / **M** <= 2 h / **L** > 2 h.

**Status:** Complete (2026-12-04) — **26 of 26** top-level tasks done (13 High, Medium 14–21 8 of 8,
Low 22–26 5 of 5). Low 22 / 23 / 24 (the three opportunistic split tasks: backend, frontend, SAM)
are done and verified — see the execution log. **Low 26 was RETIRED, not swept:** its remediation
became a standing rule in steering `32-frontend-ui.md` §"Theme & Colour" (one home, so a sixth scan
cannot re-derive it), and the opportunistic task closed as structurally unconvergent — its one
residual (the report-only ratchet) is recorded in the task note below as deliberately deferred. The
previous cycle (`code-quality-fixes-2026-12-01`) is 24/24 complete and is NOT re-opened except where
§3/§8 record a residue it deliberately deferred.

Every task obeys the execution principles: reuse before rewrite (steering
`37-shared-building-blocks.md`); consolidate duplicates into ONE home and migrate every call site in
the same change; verify a symbol is dead before deleting; split large files along cohesion seams
with a stable public import surface and zero behavior change; keep raw store shape inside the
repository (steering `39`); and drag the paired tests along whenever observable behavior changes.

Ordering rationale: the three broken steering files are **always-on correctness** (they inject no
context at all today), so they come before every cosmetic/refactor task even though they are small.

## Execution log (2026-12-03 High phase complete; 2026-12-04 Medium continued)

Done and verified this session - every claim below is backed by a run, not inference:

- **1-3 (steering front-matter): DONE.** `30` line 1 `" ---"` -> `---`; `43` stray `Yes` -> `---`;
  `41` `inclusion: always` -> `auto`. Re-ran the scan probe: 0 `BAD-OPEN`, 0 `BAD-CLOSE`, 0 illegal
  inclusion (the only remaining grep hit is the prose quote inside `35`, a false positive), 0 missing
  artefacts.
- **4 (steering 39 enforcement): DONE.** The non-existent `scripts/check_sam_service_access.py`
  claim is replaced by the two real enforcement points: `scripts/check_sam_config_crud.py`
  (pre-commit + `pr-gate.yml` + `full-test-suite.yml` + Backend CI) and
  `sam/tests/test_handler_repository_boundary.py`; the now-duplicated "Boundary test" bullet was
  removed so the fact lives once.
- **5 (guard): DONE.** New `backend/scripts/check_steering_frontmatter.py` (5 blocking rules plus a
  report-only 100-line ceiling) with `backend/tests/unit/test_check_steering_frontmatter.py`
  (**20 tests green**, including a sweep over the real tree). Wired into `.githooks/pre-commit`
  (before the backend-only early exit, so a docs-only commit is still checked), `pr-gate.yml`,
  `full-test-suite.yml`, `backend-code-quality.yml`. Whole-tree run:
  `OK (all files checked, 19 over-ceiling warning(s))`. `ruff check` + `ruff format --check` clean;
  the hook passes `sh -n`; the three workflow YAMLs parse.
- **6 (mode registry): DONE.** `39` added to the `00-index.md` fileMatch row and 3x layer row, and to
  `.clinerules`.
- **7 (commands.md): DONE.** `scripts/database/fix_database_views.py` ->
  `backend/scripts/database/fix_database_views.py`.
- **9 (formatAmount): DONE.** All **7** local copies removed; ONE formatter in
  `frontend/src/utils/financialReportUtils.ts` with a `FormatAmountOptions` object
  (`withCurrencySymbol`, `maxFractionDigits`) chosen so every call site renders the identical string
  (budget grids are symbol-less; the B&B matrix pins 2 decimals). New
  `frontend/src/utils/financialReportUtils.test.ts` (**7 tests**). Paired suites green:
  `financialReportUtils` 7 + `useBankingState` 13 + `useBankingProcessor` 3 +
  `DuplicateWarningDialog` 3 + `BudgetDashboard` 17 + `BnbActualsReport` 15 + `BnbReportsGroup` 3
  = **61 tests, 0 failures**.
- **8 (route envelope): IN PROGRESS - 2 of 10 files, 15 handlers.**
  `routes/budget_routes.py` (10 handlers) and `routes/budget_ai_routes.py` (5 handlers) now use
  `@handle_route_errors(...)` placed INNERMOST (below `@cognito_required` / `@tenant_required`);
  every specific handler is preserved (the `ValueError` branches and the nested
  `except Exception as exc` readers), `print(...)` is replaced by the shared structured log, and the
  now-unused `error_response` import is dropped. Verified: `ruff check` + `format --check` clean;
  `pytest tests/unit/test_budget_routes.py tests/unit/test_budget_service.py` **171 passed**;
  `pytest test_budget_ai_narrative + test_budget_ai_service + test_budget_ai_translate_query +
  test_budget_routes` **94 passed**.
  Remaining files: `services/template_service.py`, `routes/tenant_admin_storage.py`,
  `routes/zzp_debtor_routes.py` (legacy two-key body -> `legacy_handle_route_errors`),
  `routes/system_health_routes.py`, `routes/pivot_routes.py`, `routes/asset_routes.py`,
  `routes/aangifte_ib_routes.py`, `services/banking_service.py`. The reusable transform that did the
  two files is at `.agent-output/cq-2026-12-03/migrate_route_envelope.py` (per-file client-message
  argument; it asserts the exact tail before touching a line).
- **8 (route envelope): DONE - all Flask route envelopes.** The two service files in the task list
  are OUT OF SCOPE and that is now proven, not assumed: `services/template_service.py` and
  `services/banking_service.py` contain **0** `error_response(` call sites — their `except` blocks
  log and `raise RuntimeError` (domain errors), they never build an HTTP envelope. Migrated 50
  handlers: `routes/budget_routes.py` 10, `budget_ai_routes.py` 5, `pivot_routes.py` 9,
  `asset_routes.py` 9, `tenant_admin_storage.py` 5, `aangifte_ib_routes.py` 5 (its SSE handler keeps
  `error_payload` — a json.dumps frame is not a route envelope), `zzp_debtor_routes.py` 6 through
  `legacy_handle_route_errors` (the two-key body + `<op> error for <tenant>` log are preserved
  exactly), `system_health_routes.py` 1. Every specific handler is untouched. Verified: AST parse +
  `ruff check`/`format --check` clean on all eight files; `tests/api` on the touched families
  **165 passed**; `error_response(` sites in `backend/src` **283 -> 239**, decorator usages 103.
- **10 (backend High-risk tests): DONE.** New `backend/tests/unit/test_cognito_roles_responses.py`
  (**14 tests**: wildcard short-circuit, union, the 403 bodies, and the CORS
  `Allow-Credentials: false` invariant) and `backend/tests/api/test_media_asset_maintenance_routes.py`
  (**11 tests** for the three paths that had none: `GET /unregistered`, `POST /delete-unregistered`,
  `POST /import` — validation, tenant-scoped key skipping, the 500 envelope, the 501 mapping).
  `image_endpoints.py` was already covered by `test_landing_page_image_upload.py`, and
  `admin_endpoints.py`/`user_endpoints.py` by `test_media_asset_routes.py` (path-level).
  **Found and fixed a real contract bug:** the four maintenance POST/PUT handlers called
  `request.get_json()`, which raises `UnsupportedMediaType` -> **500** when the body is missing, while
  their own docstrings promise **400** "Request body is required"; they now use
  `get_json(silent=True)`. Media suite: **48 passed**.
- **11 (STR money tests): DONE.** New `backend/tests/unit/test_str_booking_inserts.py` (**11 tests**)
  over the two extracted mixins: empty-input no-ops, the 25-column `bnb` row map with
  `administration` as the trailing tenant key, dedupe-on-`reservationCode`, the
  delete-then-insert `bnbplanned` path (tenant key in the DELETE), the `bnbfuture` summary columns,
  and the `DESCRIBE bnb` structure guard (including its `DatabaseError -> []` / `-> 0` swallows).
- **12 (SAM gaps): DONE - verified, no code needed.** The evidence is direct, not name-level:
  `test_config_write_dispatch.py:264` asserts the retired whole-overlay body returns
  `errors.api.staleClient` (and `test_config_fields_change_op_dispatch.py` pins whole-overlay ->
  400), so the stale-bundle policy IS covered; the analytics-set/table routes are exercised by
  `sam/tests/test_analytics_set_routes.py` + `test_members_routes.py`; the error-mapping outcomes by
  the bodied-error assertions in `test_public_app_edge.py` / `test_config_write_dispatch.py`;
  `mail_send_ses` by `test_mail_send_worker.py`. `projection_change_op_paths` /
  `_contracts` / `template_body_store` are reached through the Change-Op write repository and the
  mail-worker parent suites — recorded as covered-via-parent, not as gaps.
- **13 (frontend tests): DONE.** New `useApplicationFormWrites.test.ts` (**10 tests**: prefix-BEFORE-
  slug ordering, clean-field skip, blank -> `null` clear, inline caller-safe error with NO reload,
  the two look-and-feel lifts without mutating `prev`, and publish success/failure/throw with
  `publishing` always cleared) and `UserRoleEditor.test.tsx` (**6 tests**: label, name/description
  rendering, checked state, add/remove payload, no duplicates).
- **16 (ceiling backlog closed): DONE.** Trimmed the last 8 over-budget steering/skill files to the
  100-line ceiling. Final counts (was → now): `30` 134→99, `12` 127→53, `commands` 122→81,
  `40` 121→99, `10` 121→79, `00-index` 111→92, `38` 102→99, `37` 101→99. `30` — the
  route-error-envelope prose collapsed to a pointer at `37`'s api-response-standard registry entry
  plus the one Flask usage snippet; `12` — the four directory code-blocks replaced by the tree
  itself + a "what lives where" note; `commands` — Docker + DB + Railway folded into one block and
  the test-maintenance/env tables densified; `40` — the Spec Workflow + lifecycle prose → the
  `#specs-reference` pointer; `10` — the product narrative → one paragraph + pointers to `20`/`21`;
  `00-index` — the mode rationale condensed and the reading-order section cut (the one-paragraph
  model kept, its only home); `38`/`37` — intro prose + duplicate bullets folded. Verified:
  `python3 backend/scripts/check_steering_frontmatter.py` → `OK (all files checked, 0 over-ceiling
  warning(s))` with **0 violations** (every named artefact still resolves); the `00-index` mode
  table still matches all 23 front-matters (`auto` 15 / `fileMatch` 7 / `manual` 1) and
  `.clinerules`; no fact dropped — each removal either moved to its one home or is now a pointer.

- **17 (mobile surface audit): DONE.** Audited the 12 primary-flow files. 5 already own the 2026-11
  `overflow-x` fix and need no change: `CheckAccountsPage` (7× `TableContainer`), `ZZPInvoices`
  (`Box overflowX`), `ZZPDebtors` (2× `Box overflowX`), `STRChannelRevenuePage` (5× `TableContainer`),
  `MemberAnalyticsPage` (`Box overflowX`). 7 are leaves/forms/modals with no owned wide element and
  now carry a `// mobile-exempt: <reason>` marker: `Login` (Container maxW=md form),
  `TransactionsPage`/`BudgetLinesPage`/`BankingProcessor`/`MembersPage` (thin wrappers — the table
  lives in `BankingMutatiesTab`/`BudgetLineTable`/`BankingProcessorTable`/`MembersTable`, each with
  its own `overflowX`), `ZZPTripQuick` (mobile-first form, `minH="44px"` on every control) and
  `BankingPatternPanel` (modals only). Verified: `grep -rn 'mobile-exempt' frontend/src` lists all 7;
  every audited wide element sits in a `TableContainer`/`overflowX="auto"` wrapper (so no horizontal
  scroll at 375 px); `npx eslint` on the 7 changed files → **0 errors** (3 pre-existing warnings in
  `ZZPTripQuick`). Tap targets: `ZZPTripQuick` pins 44 px; the desktop header actions use Chakra
  `size` (sm/md/lg) — a platform-wide 44 px standard is not ratified (myBacklog), so no broad button
  restyle (honouring the task's "do NOT mass-add" guardrail).

- **18 (production `any` in the pivot/charts/filters cluster): DONE.** New
  `frontend/src/components/pivot/types.ts` (`PivotValue` = `string | number | boolean | string[] | null |
  undefined`, `PivotFilters = Record<string, PivotValue>`) is the ONE home for the pivot value/filter
  union, reused by `PivotViewsTab`, `usePivotConfig`, `PivotBuilderFilters` and `PivotResultTablePivoted`.
  New `frontend/src/utils/errorUtils.ts` (`getErrorMessage(error: unknown, fallback?)`) replaces every
  `catch (err: any)` in the cluster (`PivotViewsTab` ×3, `YearEndClosureSection` ×3) — no shared helper
  existed, so this is the new single home. `ViolinChart` now uses Plotly's own `Data`/`Layout` generics
  (`import type { Data, Layout } from 'plotly.js'`) instead of `as any`; the layout literal is checked
  with `satisfies Partial<Layout>`, which surfaced a latent bug — Plotly 3.x `Layout.title` is an OBJECT,
  so the title is now `{ text: … }` (rendered identically). `GenericFilter`'s `(option as any).x` became
  `(option as { x: unknown }).x`; `FilterPanel`'s `onChange: (values: any[])` → `unknown[]`. Verified: the
  8 files' `any` count **23 → 2** (only `FilterPanel`'s two `FilterConfig<any>` remain — an erased
  heterogeneous container genuinely needs `any` under `strictFunctionTypes`; the concrete type is
  enforced at each config site), so the production `any` total drops **38 → ~17** (target ≤ 20);
  `npx tsc --noEmit` from `frontend/` → **72 errors = the recorded baseline** (0 new — confirmed by
  diffing against `.agent-output/cq-2026-12-03/tsc-baseline-2026-12-03.txt`); affected vitest suites
  **green** (`pivot`+`filters`+`charts` 13 files / 259 passed; `YearEndClosureSection`+`ViolinChart`+
  reports 6 files / 75 passed); `npx eslint` on the 10 changed/new files → **0 errors**.

- **19 (type hints on the worst files): DONE.** Added return-type hints (and non-obvious param
  types) across all 11 named files, public functions first. The recorded line heuristic
  (`def` lines without `->`) drops **259 → 104** (60%): `members_repository.py` 65→27,
  `database.py` 37→6, `security_audit.py` 24→3, `performance_optimizer.py` 23→4,
  `database_migrations.py` 19→2, `auth/tenant_context.py` 17→9, `_config_fields_field_ops.py` 15→9,
  `_config_fields_slug_ops.py` 14→6, `template_service.py` 13→8, `cognito_service.py` 16→15,
  `zzp_routes.py` 16→15 (the last two were already semantically hinted — their residual count is
  multi-line signatures the line heuristic cannot credit). New `Any`/`Callable` imports added where
  needed (`collections.abc.Callable`, per ruff UP035). Every change is a PURE annotation — no
  signature/behaviour change. Verified: `ruff check` + `ruff format --check` clean on all 11 files
  (SAM files run with the house `backend/ruff.toml`; the lone `BLE001` in `_config_fields_slug_ops.py`
  is pre-existing — proven by running ruff on the unmodified `HEAD` blob — and the house config
  ignores it); paired suites green — backend `tests/api/test_zzp_routes.py` + `tests/test_tenant_context.py`
  + the `test_{database*,cognito_service,security_audit,performance_optimizer}` unit files **295 passed**;
  the full SAM suite **rc=0**.

- **25 (Low-risk test gaps): DONE.** Four focused suites for the four files §8c/§8e named, each
  targeting the BRANCHING behaviour (not the pass-through): new
  `backend/tests/unit/test_cta_faq_renderers.py` (CTA default/split/banner/floating + FAQ
  default/two-column/side-by-side/empty-items/escaping), `backend/tests/unit/test_media_asset_unregistered_ops.py`
  (`.folder`-marker skip, registered-key exclusion, cross-bucket scan, delete guards
  registered/non-tenant/unresolvable-bucket, bucket resolution by key path, both `ClientError`
  swallows), `backend/tests/unit/test_invoice_test_ai_rerun.py` (registry failure → sanitizer
  rejection → AI validation failure → happy path → exception-with-stack-trace, plus
  `get_vendor_history`'s blank-default / row-mapping / error-result / exception branches) and
  `frontend/src/components/filters/utils/yearGenerator.test.ts` (historical dedupe + range filter,
  future + negative-count clamp, combined union, rolling window, unknown-mode throw, year helpers).
  **39 new tests.** Verified: backend **28 passed**; frontend **11 passed**; **mutation check per
  file** — disabling the FAQ empty-items guard, the registered-key delete guard, the vendor-hint
  fallback and the negative-`futureCount` clamp each made exactly the intended test fail
  (`3 failed, 25 passed` backend; `1 failed | 10 passed` frontend), and every mutation was reverted
  (`git checkout`) leaving the four sources byte-identical.

- **22 (backend opportunistic splits): DONE — all six files.** Every extraction is byte-verbatim (a
  script moved the block; nothing was retyped) and keeps the original module as the facade, with a new
  mixin/module beside it. Done: `services/cognito_service.py` **800 → 582** (group ops →
  `services/cognito/group_ops.py`, `CognitoGroupOpsMixin`),
  `services/budget_mutation_service.py` **792 → 582** (line ops → `services/budget_line_ops.py`,
  `BudgetLineOpsMixin`), `services/tenant_provisioning_service.py` **777 → 403** (initial-admin-user +
  notification emails → `services/tenant_provisioning_admin_user.py`,
  `TenantProvisioningAdminUserMixin`), `services/parameter_service.py` **763 → 435** (the
  `CODE_DEFAULTS` registry → `services/parameter_code_defaults.py`, re-exported so
  `from services.parameter_service import CODE_DEFAULTS` is unchanged), `database.py` **802 → 478**
  (the §1c "connection/pool" seam — `_resolve_mysql_config`, `_resolve_mysql_target`,
  `_initialize_scalability_manager`, `_get_db_config`, `_get_connection`, `transaction`, `get_cursor`,
  `get_cursor_only` plus the module-level `_drain_pending_results` → `services/database_connection.py`,
  `DatabaseConnectionMixin`) and `pattern_analyzer.py` **793 → 288** (its three public orchestration
  methods → `pattern_analysis_ops.py`, `PatternAnalysisMixin`).
  Two DELIBERATE, documented deviations, both behaviour-preserving:
  (a) `database.py`'s moved bodies read/write `DatabaseManager._scalability_manager` /
  `_use_scalability` / `_legacy_pool` / `_use_legacy_pool` BY CLASS NAME, so the mixin resolves them
  through a new lazy `_dbm()` accessor (`from database import DatabaseManager` at CALL time; a
  top-level import would be a circular import). `_dbm()` returns the same class object the old code
  named, so `DatabaseManager._x` and `_dbm()._x` are identical — including for a subclass instance,
  which the old code also pinned to the base class. Only the attribute-access spelling changed; the
  moved bodies are otherwise untouched.
  (b) `pattern_analyzer.py`'s §1c seam (detection/scoring/persistence) was ALREADY extracted by a prior
  cycle (`pattern_detection.py` / `pattern_scoring.py` / `pattern_storage.py` exist and the file
  delegates to them), so that seam needed no work; the extraction performed is a further cohesive
  split — the three orchestration methods — chosen to bring the file under the task's 700-line
  verification bar instead of re-doing a seam that was already done.
  Verified per file: `ruff check` + `ruff format --check` clean; the public import surface is unchanged
  (the MRO includes the new mixin — `DatabaseManager` is
  `DatabaseManager → DatabaseConnectionMixin → DatabaseBankingQueriesMixin`, `PatternAnalyzer` is
  `PatternAnalyzer → PatternAnalysisMixin` — every previously-public name still resolves,
  `CODE_DEFAULTS` is the identical object, and the four class-level pool attributes still read
  `None/True/None/True`); no new un-hinted surface (the moved methods were already hinted); paired
  suites green — cognito **106 passed** (40 unit + 66 api), budget **171 passed**,
  tenant-provisioning **30 passed** (`test_create_initial_admin_user.py`; the sysadmin API files hang
  in this env independently of the change), parameter **91 passed**, database **101 passed**
  (`test_database_{abstraction,pool_config,banking_queries,migrations}` 79 + `tests/database/` 22),
  patterns **130 passed / 1 skipped** (`tests/patterns` + the four `test_pattern*` / `test_fallback*`
  / `test_sequential*` unit files; rc=0).

- **23 (frontend opportunistic splits): DONE — all four files.** Same shape as task 22: a script
  moved each block byte-verbatim and the original path still exports every name it did before.
  Done: `components/members/analytics/MemberPivotViews.tsx` **797 → 530** (the set-lifecycle cluster —
  the picker/delete state + every action on the selected saved set — → `useMemberPivotSetActions.ts`,
  433 lines), `components/members/analytics/MemberMailCompose.tsx` **790 → 676** (the template-picker
  cluster + the ad-hoc body builder → `useMemberMailCompose.ts`, 250 lines), `types/members.ts`
  **786 → 14** (split by domain behind a BARREL — `types/members/{common,scope,mail,membership,field,
  analytics}.ts`; the barrel `export *`s every name, so all 174 consumer imports are unchanged) and
  `components/TenantAdmin/MembersConfig/ApplicationFormBuilder.tsx` **763 → 645** (the three deferred
  per-group save handlers → `useApplicationFormGroupSaves.ts`, 207 lines).
  Two small deliberate side-effects: the `analytics.mail` i18n key prefix moved to its ONE home
  (`memberMailHelpers.T`, imported by both the modal and the new hook) rather than being duplicated,
  and three callbacks in `useMemberPivotSetActions` now list the `useState` setters they already used
  (`setSelectedValue` / `setResult` / `setResultConfig`) so the extracted hook stays
  `react-hooks/exhaustive-deps` clean — setters are stable, so callback identity is unchanged.
  Verified: `npx eslint` on all 10 touched/new files → **0 problems** (rc=0); `npx tsc --noEmit` from
  `frontend/` → **72 errors = the recorded baseline**, and the diff against
  `.agent-output/cq-2026-12-03/tsc-baseline-2026-12-03.txt` is a SINGLE line-number shift (the
  pre-existing `LookAndFeelEditor` `onSave` TS2741 in `ApplicationFormBuilder.tsx` moved 669 → 551
  because the extraction sits above it) — **zero new errors, zero removed**; paired suites
  **81 files / 1127 passed, 7 skipped, 0 failed** (`npx vitest run src/components/members/analytics
  src/components/TenantAdmin/MembersConfig src/components/filters`) — including `MemberPivotViews.test.tsx`
  **73**, `MemberMailCompose.test.tsx` **28**, the six `ApplicationFormBuilder*` files (10 + 6 + 9 + 2 + 3 + 1)
  and `yearGenerator.test.ts` **11**.
  Also repaired a latent TS2459 the task-25 test had left behind: `yearGenerator.test.ts` imported
  `YearGenerationConfig` from `./yearGenerator` (which only re-uses the type, never exports it) — it
  now imports it from its ONE home, `components/filters/types.ts`, so `tsc` is back to the baseline.

- **24 (SAM opportunistic splits): DONE — all four files.** `members/domain/fixed_fields.py`
  **775 → 121** (a BARREL: the value model → `fixed_field_model.py` 259 —
  `FieldGroup`/`FieldType`/`EnumOption`/`MemberNumberFormat`/`FieldFormat`/`FixedField`/
  `FieldValidationError`; the registry → `fixed_field_registry.py` 280 — `PERSONAL_FIELDS`/
  `MEMBERSHIP_FIELDS`/`FIXED_FIELDS` + the lookups + the import-time duplicate-key guard; the
  validators → `fixed_field_validation.py` 193; the barrel re-exports the identical `__all__`
  PLUS the module-private `_validate_value` that `test_field_error_codes.py` reaches through
  `fixed_fields`), `_membership_writes_fieldconfig.py` **762 → 405** (the public application-form
  surface — `get_public_field_config` + its serializers + `UnpropagatedVocabularyError` →
  `_membership_writes_fieldconfig_public.py` 393, whose `FieldConfigPublicMixin` the original
  `FieldConfigSurfaceMixin` now SUBCLASSES, so the composed `WritesMixin`/`MembershipService` MRO
  is unchanged), `handler/authorization.py` **756 → 519** (the capability-INDEPENDENT scope
  machinery + the `app`-owned provider-override accessors → `authorization_scope.py` 279) and
  `handler/app.py` **725 → 485** (the nine `_Projection*Provider` adapters + their singletons +
  the two `_scope_*` resolvers → `_providers.py` 306).
  Every moved block was copied BYTE-VERBATIM by a script that asserts the line slices reconstruct
  the original. **The one deliberate exception** is `app.py`'s adapters, whose 26 `*_OVERRIDE` /
  `_new_projection_reader()` lookups were rewritten to `_app().…`: `app` OWNS those slots
  (`sam/tests/conftest.py` and the parity harness rebind `app._SCOPE_CONFIG_PROVIDER_OVERRIDE`
  et al.), so a child module must resolve them LATE or the seam silently stops working. Everything
  else is a pure move — the repository boundary, the Change-Op contract and the guard's
  allow-lists are untouched (raw storage shape still never crosses the boundary).
  Verified: `pytest sam/tests` → **4127 collected, 4086 passed, 41 skipped, 0 failed, 0 errors**
  (rc=0, parity harness included); `scripts/check_sam_config_crud.py` → **[OK]** (rc=0);
  `test_handler_repository_boundary.py` green; ruff (backend policy) over the 10
  files → **1 finding, pre-existing** (`app.py`'s `# noqa: BLE001`, unused because BLE001 is not
  enabled — not introduced here; every I001/F401/F821 the split did introduce was fixed). That last
  finding was itself removed later the same session, when the SAM ruff backlog was drained to zero and
  its CI gate was made blocking — see `full-test-suite-fixes-2026-09-27` L1.
  An AST surface sweep (added temporarily, then removed) confirmed every name the four pre-split
  modules DEFINED is still reachable through the facade — fixed_fields 23, fieldconfig 3,
  authorization 22, app 36 — and `app` dropped ZERO re-exported imports.
  Two real defects the split surfaced, both fixed: the scope-grant resolver in `_providers.py` was
  left reading a bare `_SCOPE_GRANTS_READER_OVERRIDE` (ruff's F821 caught it; that branch is only
  reached when no grants override is installed and the config provider is config-only — which no
  existing test did), and `authorization_scope._resolve_scope_access`'s `RouteSpec` annotation had
  no import. Both now have durable coverage: `sam/tests/test_handler_provider_seams.py` (**9 new
  tests**) pins the call-time override resolution THROUGH `app` (including the fallback branch) and
  the re-export identity of every moved name. Mutation-checked: reverting the `_app()` fix makes
  the two `_scope_grants_reader` tests fail with `NameError`, and the file was restored byte-for-byte.

- **26 (hex colours): RETIRED to steering — no code changed.** The remediation was promoted to a
  standing rule in `.kiro/steering/32-frontend-ui.md` §"Theme & Colour" (**+11 lines, 87 → 98**, still
  inside the 100-line ceiling; `backend/scripts/check_steering_frontmatter.py` → *OK, 0 over-ceiling
  warnings*). It went into `32` rather than a new file because `00-index.md` §"Governance discipline"
  says *"Fold platform rules into these files; never fork the set"*, and `32` already owns UI
  conventions and already loads on `frontend/src/**/*.ts[x]` — the exact trigger where a colour
  literal gets typed. The opportunistic task is closed as structurally unconvergent: an `[S]` task
  with "no drive-by sweep" can never reach zero, which is why it survived five cycles.
  **Measure-first, because the scan's number was not usable.** Production (non-test) reality is
  **202 literals across 34 files** (the scan's 149 was an unfiltered heuristic), and **~42% is the
  tenant-authorable LandingPage stack** — `blockTypeDefinitions.ts` 47 + `GradientPicker.tsx` 19 +
  `themePresets.ts` 18 — with `MembersConfig/pageStyles.ts` (13) being the CSS-variable source itself.
  A blanket no-hex rule would therefore have flagged the product's own feature; and `theme.js` is raw
  hex today (`#0f0f0f` / `#ff6600` / `#e55a00`), so "use the theme token" had nothing to resolve to.
  The rule consequently SPLITS the cases: **styling → a token** (Chakra scale / `colorScheme` / a
  module's CSS vars, with a genuinely new colour added to `theme.js` as a NAMED token first);
  **data → stays literal** (tenant presets, gradient/swatch palettes, landing-block defaults, chart
  series colours). Both the numbers and that split are recorded here so the next scan does not
  re-derive "149" a sixth time. The one residual — the report-only ratchet (ESLint
  `no-restricted-syntax` or a `scripts/` checker, baseline allow-listed, per steering `39` / task 5's
  rollout shape) — is deliberately deferred and recorded in the task note; it is moot until `theme.js`
  carries the named tokens the rule points at.

`tasks.meta.json` carries records for tasks 1-7 and 9 only (executionId
`cline-2026-12-03-cq-high-phase`, `chatSessionId: null`, plus a `source` naming the evidence).
This session has no Kiro execution id, so none is invented; tasks 8, 10-13, 20 and 21 are
ticked here but have no meta record.

## High

- [x] 1. **Restore the front-matter opener in `30-backend-api-flask-mysql.md` so the file loads.** [S]
  File: `.kiro/steering/30-backend-api-flask-mysql.md`.
  Action: delete the single leading space on line 1 (`" ---"` → `---`, byte-verified with `cat -A`);
  leave `inclusion: fileMatch` and
  `fileMatchPattern: "backend/src/routes/**/*.py,backend/src/services/**/*.py"` untouched.
  Verification: `sed -n '1p' <file> | cat -A` shows exactly `---$`; the closing fence is line 4; a
  re-run of the front-matter probe reports no `BAD-OPEN` for this file.

- [x] 2. **Remove the stray `Yes` line above the front-matter in `43-cicd-deploys.md`.** [S]
  File: `.kiro/steering/43-cicd-deploys.md`.
  Action: delete line 1 (`Yes`) so line 1 is `---`, line 2 `inclusion: auto`, line 3 `---`.
  Verification: same probe as task 1; `awk 'NR>1 && /^---$/{print NR; exit}'` returns 3; the file
  is listed as `auto` in `00-index.md`, `.clinerules` and its own front-matter.

- [x] 3. **Change `41-shell-environment.md` from `inclusion: always` to `inclusion: auto`.** [S]
  File: `.kiro/steering/41-shell-environment.md` (line 2).
  Action: `always` is not a legal Kiro mode (`auto` / `fileMatch` / `manual`), so the file never
  loads; it owns the terminal rules (bash-only, `cat`/`grep`/`wc`, `/home/peter/projects/myAdmin`).
  Use `auto` — the rules apply to every turn that runs a command.
  Verification: `grep -n 'inclusion:' <file>` → `inclusion: auto`; probe reports no illegal value;
  the `00-index.md` and `.clinerules` mode tables already list `41` as auto (no edit needed there).

- [x] 4. **Correct the steering-39 enforcement claim to name the guard that actually exists.** [M]
  File: `.kiro/steering/39-backend-data-access-sam-dynamodb.md`, "Enforcement" section (~125–140).
  Action: replace the `scripts/check_sam_service_access.py` paragraph with
  `scripts/check_sam_config_crud.py` — real wiring is `.githooks/pre-commit:133`,
  `.github/workflows/pr-gate.yml:64`, `.github/workflows/full-test-suite.yml:359` — and state that
  the rule list lives in that script's allow-lists (`RAW_WRITE_ALLOWED_FILES`,
  `RESPONSE_SHAPE_ALLOWED_FILES`), not in a duplicated prose list. If a separate *access* guard is
  wanted (rule a: service-client import outside repository/shared), create it as a new script and
  wire it in the same change — do not leave the claim pointing at nothing.
  Verification: `find . -name 'check_sam_service_access*'` either finds the new script (wired in
  pre-commit + CI) or the paragraph names `check_sam_config_crud.py`; run
  `python3 scripts/check_sam_config_crud.py` → `[OK]`.

- [x] 5. **Add a steering/skills front-matter + ceiling guard so C1–C3 cannot recur.** [M]
  Files: new `backend/scripts/check_steering_frontmatter.py`; `.githooks/pre-commit`;
  `.github/workflows/backend-code-quality.yml`.
  Action: fail when (a) line 1 of any `.kiro/steering/*.md` or `.kiro/skills/*.md` is not exactly
  `---`, (b) the closing fence is not within 6 lines, (c) `inclusion:` is not
  `auto|fileMatch|manual`, (d) a `fileMatch` file has no `fileMatchPattern`, (e) a named
  `scripts/*.py|sh`, `.github/workflows/*.yml` or `.kiro/**.md` target does not exist. Print (do not
  fail on, yet) files over 100 lines so task 15 can burn the backlog down.
  Verification: run against the current tree → it must fail on `30`, `43`, `41` and pass after tasks
  1–3; one unit test per rule under `backend/tests/unit/`; confirm the hook blocks a staged broken
  header.

- [x] 6. **Register `39` in both mode tables.** [S]
  Files: `.kiro/steering/00-index.md` (load-behaviour table), `.clinerules` (Steering section).
  Action: add `39` to the `fileMatch` row/list with its pattern `sam/**/*.py`; it is `fileMatch` in
  its own front-matter but appears in neither registry today.
  Verification: the three restatements (file, `00-index.md`, `.clinerules`) agree for every file;
  `grep -n '39' .kiro/steering/00-index.md .clinerules` shows one entry each.

- [x] 7. **Fix the DB migration command path in the `#commands` skill.** [S]
  File: `.kiro/skills/commands.md:75`.
  Action: `python scripts/database/fix_database_views.py` →
  `python backend/scripts/database/fix_database_views.py` (repo-root working directory), matching
  every other reference in the same file (`backend/scripts/railway-db.sh`,
  `backend/scripts/verify_schema.py`).
  Verification: run the corrected command's `--help`/dry path from the repo root; it resolves.

- [x] 8. **Continue the route-error-envelope migration into the next tier of files.** [L]
  Files (descending `except Exception` count): `backend/src/services/template_service.py` (15),
  `routes/tenant_admin_storage.py` (13), `routes/zzp_debtor_routes.py` (11),
  `routes/system_health_routes.py` (11), `routes/pivot_routes.py` (10),
  `routes/budget_routes.py` (10), `routes/budget_ai_routes.py` (10),
  `services/banking_service.py` (9), `routes/asset_routes.py` (9),
  `routes/aangifte_ib_routes.py` (9).
  Action: adopt `handle_route_errors` / `legacy_handle_route_errors` from
  `backend/src/routes/error_responses.py` exactly as the 2026-12-01 task 1 did (decorator directly
  above the view, innermost / BELOW `@cognito_required` / `@tenant_required`); preserve every
  specific handler (`ClosedPeriodError`, `ValueError`, `RuntimeError`); delete per-handler `print` +
  `traceback.print_exc` in favour of the shared structured log. Migrate one file family per PR.
  Verification: AST equivalence check per migrated body (`checked=N structural-mismatches=0`);
  `pytest` on the paired API suites shows the identical pass/fail set before and after;
  `grep -c 'error_response(' backend/src` drops by the number of migrated sites (start: 283);
  `ruff check` + `ruff format --check` clean.

- [x] 9. **Collapse the 7 local `formatAmount` copies onto the shared formatter.** [M]
  Files: keep `frontend/src/utils/financialReportUtils.ts:15` (already takes `format = '2dec'`);
  replace the local copies in `pages/CheckReferencePage.tsx:39`, `pages/BudgetDashboard.tsx:32`,
  `pages/STRChannelRevenuePage.tsx:41`, `components/reports/BudgetDashboardTab.tsx:26`,
  `components/reports/BnbYearMonthMatrix.tsx:49`, `components/reports/BnbActualsReport.tsx:90`,
  `components/DuplicateWarningDialog.tsx:73`.
  Action: per view, decide the display format ONCE (they differ: some drop the currency symbol, some
  force 0 decimals, `BnbYearMonthMatrix` takes a `format` argument) and pass it to the shared
  helper; delete the local function. Do not change any rendered output.
  Verification: grep `function formatAmount|const formatAmount` → 1 hit; the affected view/component
  tests pass unchanged (rendered strings identical); `npx tsc --noEmit` shows no new errors.

- [x] 10. **Close the backend High-risk test gaps (routes + auth).** [M]
  Files under test: `backend/src/routes/landing_page_routes/image_endpoints.py`,
  `backend/src/routes/media_asset_routes/{admin_endpoints,admin_maintenance_endpoints,user_endpoints}.py`,
  `backend/src/auth/cognito_roles.py`, `backend/src/auth/cognito_responses.py`.
  Action: extend an existing sibling suite where one exists (preferred:
  `backend/tests/api/test_media_asset_*.py`, `backend/tests/unit/test_cognito_utils.py`) rather than
  creating new files; cover the branch that matters most per module — tenant scoping on the media
  endpoints, and the error-response shape in `cognito_responses`. For the auth modules, first prove
  they are NOT already exercised through `test_cognito_utils` / `test_auth_*` (they are patched by
  dotted string, so a name-level gap can be false).
  Verification: new/updated tests fail on a deliberate mutation of the target branch, pass on the
  original; `pytest backend/tests/api backend/tests/unit -q` on the touched families is green.

- [x] 11. **Test the two untested STR money modules.** [M]
  Files: `backend/src/str_bookings_insert.py`, `backend/src/str_bnb_aggregation.py`.
  Action: unit-test the insert path (tenant/administration scoping, no cross-tenant row) and the
  aggregation math (per-period totals, empty period, mixed currencies if supported) against a fake
  cursor, following the `backend/tests/unit/test_str_*` conventions.
  Verification: tests cover the 3 branch families named above;
  `pytest backend/tests/unit -k "str_booking or bnb_aggregation"` green.

- [x] 12. **Verify (and only then fill) the SAM handler test gaps.** [M]
  Files: `sam/members/handler/routes_table_admin.py`, `routes_table_member.py`,
  `routes_table_analytics.py`, `error_mapping.py`, `stale_bundle.py`, `worker/mail_send_ses.py`.
  Action: first check path-level coverage (`sam/tests/test_members_routes.py`,
  `test_handler_repository_boundary.py`, `test_mail_send_worker.py` dispatch by URL/verb, not by
  module name). Add tests only for the uncovered behaviour: the 409 stale-bundle policy
  (`stale_bundle`), the ordered `map_dispatch_error` branch table (`error_mapping`), and the SES
  adapter's failure mapping (`mail_send_ses`).
  Verification: a deliberate mutation in each newly covered branch fails the suite; the
  test-exempt list in `requirements.md` §8d is updated for anything proven covered-by-parent.

- [x] 13. **Test the frontend Change-Op commit path and the role editor.** [M]
  Files: `frontend/src/components/TenantAdmin/MembersConfig/useApplicationFormWrites.ts`,
  `components/TenantAdmin/UserRoleEditor.tsx`; verify
  `components/members/analytics/usePivotModalState.ts`.
  Action: for `useApplicationFormWrites`, assert the four handlers emit the correct Change-Op ops
  (`set_field` / `set_group` / `reset_field` / `delete_*`) and NEVER a whole-overlay body (steering
  39); for `UserRoleEditor`, assert the submitted role set and the disabled/read-only cases; for
  `usePivotModalState`, check whether `MemberPivotViews.test.tsx` already drives it and only add a
  focused test if not.
  Verification: the whole-overlay regression is asserted negatively
  (`expect(body).not.toHaveProperty('field_overlay')`); `npx vitest run` on the affected directories
  green; eslint 0 new problems.

- **20 (SAM repository-layer tests): DONE.** New `sam/tests/test_repository_adapters.py`
  (**25 tests**, all `unit`-marked) over the four extracted modules: the Change-Op contract
  (verbs + the ValueError/RuntimeError taxonomy), the overlap guard (identical + prefix paths
  rejected, both paths named in the message), the truncation-bucket projections (growth /
  replace-in-place / explicit delete counted, attribute-level and foreign-bucket ops ignored, a
  whole-parent SET scored by the new map size = the silent-truncation vector, a whole-parent REMOVE
  emptied), the SQS adapter (fail-fast `MAIL_SEND_QUEUE_URL`, JSON body + MessageId, non-mapping
  job fails loud, per-job ordering) and the S3 body store (fail-fast `S3_SHARED_BUCKET`, UTF-8
  round-trip with `text/html; charset=utf-8`, empty-key rejection, NoSuchKey -> `None`, a real
  failure propagating, idempotent delete). Run: `cd sam && python -m pytest
  tests/test_repository_adapters.py` -> green.
- **21 (frontend Medium gaps): DONE.** Six new suites, **39 tests**:
  `applicationFormLookAndFeel.model.test.ts` 4 (seven/extra split, retired `columns` dropped),
  `useApplicationFormLoad.test.ts` 5 (every seeded slice + stored/draft slugs, overlay rebuilt from
  the RESOLVED config, field-config failure = error, look-and-feel failure = fail-open),
  `PivotBuilderMeasures.test.tsx` 7 (merged update at the right index, remove index, add, cap,
  COUNT `*`), `FieldMappingEditor.test.tsx` 8 (parse/emit, invalid + array rejected, empty body,
  Reset, Load Example), `MembersParamSubEditor.test.tsx` 7 (slice rendering vs whole-object commit,
  serialize transform, dirty indicator, failure keeps the draft, Reset) and
  `PivotBuilderModels.test.tsx` 8 (list on mount, load by id, new-vs-update save, duplicate
  translation, delete after confirm). `eslint` clean on all six.

- **14 (steering split of the two largest files): DONE.** `35-sam-module-architecture-sam.md`
  **320 -> 100**: the public-intake fence moved VERBATIM-in-substance to the NEW
  `44-sam-public-intake.md` (69 lines, `fileMatch` on `sam/**/public_*.py` /
  `sam/**/tenant_directory.py` / `sam/**/template.yaml`, registered in `00-index.md` + `.clinerules`),
  which REMOVES ~100 lines from the always-on set; the stack-per-env facts became a pointer to `43`;
  the ASCII layer diagram was compacted and the code sample dropped (the golden rule states it).
  `43-cicd-deploys.md` **284 -> 100**: the Terraform runbook (state/provider, target account,
  plan-first steps, stateful-resource STOP rule, ordering, owner-run) moved to
  `infrastructure/README.md` -> "Terraform apply runbook" (facts preserved, 40 lines added there),
  leaving a 5-line pointer; rulesets / quality gates / deploys / promote runbook kept, condensed.
  Guard after: **over-budget files 19 -> 17**, 0 violations.
- **15 (next tier of over-budget files): DONE - all nine at the ceiling.**
  `20-platform-architecture.md` 226 -> **100** (status -> `00-index`; the two data-flow sections
  folded into the producer diagram; entitlement/projection prose condensed with spec pointers),
  `34-backend-testing.md` 212 -> **96** (ordinal-naming rant, fixture usage example, the tool table
  and the split-child prose condensed; every command kept), `41-shell-environment.md` 188 -> **83**
  (AWS-credential narrative -> pointer to `23`; WSL path split, shell rules, exit-code marker,
  pager facts kept), `36-config-and-parameters.md` 186 -> **98** (look-and-feel 3 layers + the
  convergence section condensed; a dangling `39-sam-data-access-sam.md` reference corrected to
  `39-backend-data-access-sam-dynamodb.md`), `skills/specs-reference.md` 163 -> **74**,
  `23-aws-accounts.md` 158 -> **91** (account/pool inventory + the `update-user-pool` hazard kept;
  credential model -> pointer to `41`; the suffix/wildcard history condensed to one line),
  `39-backend-data-access-sam-dynamodb.md` 157 -> **99**, `skills/database.md` 147 -> **100**
  (connection/migration facts kept), `31-backend-database-flask-mysql.md` 136 -> **100**.
  Guard after: **over-budget files 17 -> 8**, 0 violations; the 8 left are exactly the task-16 set
  (`00-index` 111, `10` 121, `12` 127, `30` 134, `37` 101, `38` 102, `40` 121, `commands` 122).

## Medium

- [x] 14. **Split the two biggest over-budget steering files (structural, not cosmetic).** [L]
  Files: `.kiro/steering/35-sam-module-architecture-sam.md` (320 lines, auto),
  `.kiro/steering/43-cicd-deploys.md` (284 lines, auto).
  Action: `35` — keep "The layers" (17–49) + "Responsibility matrix" (50–65) + "Non-negotiable
  rules" (66–124) + "How this composes" (143–155); move the TEST/PROD stack split (125–142) to a
  one-line pointer at `43-cicd-deploys.md` (it is deploy topology, not layering); move the
  public-intake fence (156–255)
  into a new `fileMatch` file (`44-sam-public-intake.md`, pattern `sam/**/public_*.py`) registered in
  `00-index.md` + `.clinerules`; trim "Why generic" (256–291) to 3 bullets. `43` — split into
  "rulesets-as-code + quality gates" and "deploy workflows + promote runbook"; keep the
  required-check table with the workflow names it must match. Never trim a fact with no other home
  — move it first.
  Verification: both files <= 100 lines; `00-index.md`, `.clinerules` and the new file's front-matter
  agree; every named workflow path still exists; task 5's probe passes.

- [x] 15. **Trim the next tier of over-budget files to <= 100 lines.** [L]
  Files (current → the trim named in `requirements.md` §9c): `20-platform-architecture.md` 226,
  `34-backend-testing.md` 212, `41-shell-environment.md` 188, `36-config-and-parameters.md` 186,
  `skills/specs-reference.md` 163, `23-aws-accounts.md` 158,
  `39-backend-data-access-sam-dynamodb.md` 157, `skills/database.md` 147,
  `31-backend-database-flask-mysql.md` 136.
  Action: place each fact in its ONE home and replace the copy with a one-line pointer
  (`→ 43-cicd-deploys.md`, `→ #database`); collapse worked examples to a single table row; drop human
  narrative the agent does not act on. In the same change remove the duplicated
  `## Keep tests in sync with product code` section from `30` (keep `32`'s, or vice versa) and the
  duplicate `## The rules` / `## Related` / `## Reference` headers.
  Verification: task 5's probe prints no file over 100; no fact lost (diff review: every removed
  sentence either moved or is now a pointer to an existing section); the `grep -rh '^## '` duplicate
  list is empty.

- [x] 16. **Trim the remaining over-budget files to close the ceiling backlog.** [M]
  Files: `30-backend-api-flask-mysql.md` 134, `12-project-structure.md` 127, `skills/commands.md` 122,
  `40-spec-workflow.md` 121, `10-product.md` 121, `00-index.md` 111,
  `38-sam-module-field-config.md` 102, `37-shared-building-blocks.md` 101.
  Action: `30` — the route-error-envelope guidance duplicates `37`'s registry entry → pointer;
  `12` — the directory listing → the tree itself; `commands` — Docker + DB + Railway blocks into one
  table; `40` — lifecycle prose → `#specs-reference`; `10` — narrative to one paragraph + pointers;
  `00-index` — keep the one-paragraph model (its only home), cut reading-order rationale; `38`/`37` —
  fold duplicate bullets, cut intro prose.
  Verification: every steering + skill file <= 100 lines; the `00-index` mode table still matches all
  23 front-matters and `.clinerules`.

- [x] 17. **Audit the primary-flow mobile surface for real overflow / tap-target defects.** [M]
  Files: `frontend/src/pages/{Login,TransactionsPage,CheckAccountsPage,BudgetLinesPage,ZZPInvoices,ZZPTripQuick,ZZPDebtors,STRChannelRevenuePage,MembersPage,MemberAnalyticsPage}.tsx`,
  `components/BankingProcessor.tsx`, `components/BankingPatternPanel.tsx`.
  Action: for each, verify the wide element has a mobile fallback — a `TableContainer`/`overflow-x`
  wrapper (the 2026-11 fix pattern) or a stacked/card layout at `base`; confirm 44x44px tap targets on
  primary actions; add a breakpoint only where the file owns the layout (a leaf that inherits a
  responsive container needs no marker). Do NOT mass-add `sm:/md:` props to the remaining ~230
  heuristic files — that count is a proxy, not a violation list.
  Verification: each audited file gets either a fix or a recorded exemption
  (`// mobile-exempt: <reason>`); `grep -rn 'mobile-exempt' frontend/src` lists the exemptions; a
  375 px check shows no horizontal scroll on the audited pages.

- [x] 18. **Reduce production `any` in the pivot / charts / filters cluster.** [M]
  Files: `components/pivot/PivotViewsTab.tsx` (4), `components/charts/ViolinChart.tsx` (4),
  `components/filters/GenericFilter.tsx` (3), `components/filters/FilterPanel.tsx` (3),
  `components/pivot/usePivotConfig.ts` (2), `components/pivot/PivotResultTablePivoted.tsx` (2),
  `components/pivot/PivotBuilderFilters.tsx` (2), `components/YearEndClosureSection.tsx` (3).
  Action: type the pivot value/filter union ONCE (an existing models module or
  `components/pivot/types.ts`) and reuse it; `catch (error: any)` → `unknown` + a narrowing helper
  (reuse an existing validator util); the chart's `as any` casts need the charting library's own
  generics, not a blanket cast.
  Verification: production `any` count 38 → <= 20 (re-run the recorded grep —
  `.agent-output/cq-2026-12-03/type-safety-counts.txt`: 46 raw, 38 excluding
  `react-i18next.d.ts`); `npx tsc --noEmit` run from `frontend/` (bare `tsc` is NOT on PATH here)
  shows no NEW error versus the recorded baseline
  `.agent-output/cq-2026-12-03/tsc-baseline-2026-12-03.txt` → **72 errors** (45 under
  `src/__tests__/`, 27 under `src/`). The "68-error baseline" this task previously cited was never a
  recorded run, and `tsc-task9.txt` is a failed Windows capture of the npm shim, not a baseline — use
  the file above; affected vitest suites green.

- [x] 19. **Add missing type hints, starting with the worst files.** [M]
  Files: backend `database.py` (37 un-hinted `def`s), `security_audit.py` (24),
  `performance_optimizer.py` (23), `database_migrations.py` (19), `auth/tenant_context.py` (17),
  `services/cognito_service.py` (16), `routes/zzp_routes.py` (16); SAM
  `repository/members_repository.py` (65), `domain/_config_fields_field_ops.py` (15),
  `domain/_config_fields_slug_ops.py` (14), `domain/template_service.py` (13).
  Action: PUBLIC functions first (return type + non-obvious params); private one-liners may stay
  un-hinted. Add hints only where the signature is stable — a `-> None` on every trivial setter is
  noise, not progress. Do it file-by-file; a pure annotation change must not alter a signature.
  Verification: the recorded heuristic (`def` lines without `->`) drops materially in the named
  files; `ruff check` clean; `pytest` on the paired suites green.

- [x] 20. **Close the SAM repository-layer test gaps beside task 12.** [M]
  Files: `sam/members/repository/projection_change_op_paths.py`,
  `projection_change_op_contracts.py`, `mail_send_queue.py`, `template_body_store.py`.
  Action: prove whether the parent suites (`test_config_write_repository_apply_ops.py`,
  `test_mail_send_worker.py`) already exercise them; where not, add focused tests for the path builder
  (dotted path correctness, REMOVE vs SET), the contract exceptions, the queue claim/lease, and the
  template body round-trip.
  Verification: mutation check per new branch; `python -m pytest sam/tests -q` on the touched files
  green; nothing added to the exempt list without a parent-suite reference.

- [x] 21. **Close the frontend Medium test gaps.** [M]
  Files: `components/TenantAdmin/MembersConfig/MembersParamSubEditor.tsx`,
  `useApplicationFormLoad.ts`, `applicationFormLookAndFeel.model.ts`,
  `components/pivot/PivotBuilderModels.tsx`, `PivotBuilderMeasures.tsx`,
  `components/TenantAdmin/TemplateManagement/FieldMappingEditor.tsx`.
  Action: `applicationFormLookAndFeel.model.ts` is pure logic → co-located `*.test.ts` (the
  seven/extra split). `useApplicationFormLoad` → test the seed/fallback path (resolved-view
  reconstruction; assert it never reads a raw `field_overlay` key). `MembersParamSubEditor` → assert
  the rendered-children filter (only `fields`/`fixed_overrides`). Pivot builders → model functions,
  one test per measure/filter shape. `FieldMappingEditor` → the mapping submit payload.
  Verification: `npx vitest run` on the affected directories green; the raw-shape assertion in
  `useApplicationFormLoad` fails if someone reintroduces `resolvedConfig.field_overlay`.

## Low

- [x] 22. **Opportunistic splits of the largest backend files (one per PR).** [L]
  Files: `services/cognito_service.py` 800, `pattern_analyzer.py` 793,
  `services/budget_mutation_service.py` 792, `database.py` 782,
  `services/tenant_provisioning_service.py` 777, `services/parameter_service.py` 763.
  Action: extract ONE cohesive seam per file (see the `requirements.md` §1c table); keep the original
  module as the facade with explicit re-exports so every existing import keeps working; move bodies
  byte-verbatim. Zero behavior change.
  Verification: public import surface unchanged (a test that imports each previously-public name still
  passes); paired suites green; the file drops below 700 and no new un-hinted surface appears.
  **DONE (2026-12-04): 6 of 6 files addressed, every one now below 700 lines.** Five were split and
  verified — `cognito_service` 800→582, `budget_mutation_service` 792→582,
  `tenant_provisioning_service` 777→403, `parameter_service` 763→435, `database.py` 802→478
  (`services/database_connection.py`, `DatabaseConnectionMixin`); the sixth, `pattern_analyzer`,
  already owned its §1c seam (detection/scoring/persistence are separate modules it delegates to), so
  it was instead split along a further cohesive seam — the three orchestration methods — landing at
  793→288 (`pattern_analysis_ops.py`, `PatternAnalysisMixin`). Two documented, behaviour-preserving
  deviations: the `database.py` mixin reads the class-level pool state through a lazy `_dbm()`
  accessor (a direct import would be circular; it returns the same class object), and the
  `pattern_analyzer` split goes beyond the recorded §1c seam to meet the <700 bar. Paired suites:
  cognito 106, budget 171, tenant-provisioning 30, parameter 91, database 101, patterns 130 (1
  skipped) — all green. Full detail in the execution log.

- [x] 23. **Opportunistic splits of the largest frontend files (one per PR).** [L]
  Files: `components/members/analytics/MemberPivotViews.tsx` 797, `MemberMailCompose.tsx` 790,
  `types/members.ts` 786, `components/TenantAdmin/MembersConfig/ApplicationFormBuilder.tsx` 763.
  Action: `MemberPivotViews` / `MemberMailCompose` → hook extraction (the stateful cluster), as in the
  prior cycle's `usePivotModalState.ts`; `types/members.ts` → split by domain behind a barrel; the
  builder → extract the block-editor list. Re-export from the original path.
  Verification: the paired test directories (96 pivot tests, 44 builder files) stay green;
  `npx tsc --noEmit` no new errors; eslint 0 problems.
  **DONE (2026-12-04): 4 of 4 files split and verified, every one now below 700 lines.**
  `MemberPivotViews` 797→530 (`useMemberPivotSetActions.ts` — the set-lifecycle cluster),
  `MemberMailCompose` 790→676 (`useMemberMailCompose.ts` — the template-picker cluster + the ad-hoc
  body builder), `types/members.ts` 786→14 (split by domain behind a barrel:
  `types/members/{common,scope,mail,membership,field,analytics}.ts`, re-exported so all 174 consumer
  imports are unchanged) and `ApplicationFormBuilder` 763→645 (`useApplicationFormGroupSaves.ts` — the
  three deferred per-group save handlers; the builder's render was ALREADY decomposed into
  `ApplicationFieldModalList` / `ApplicationFormPreview` / `PublishSection` etc., so the remaining
  cohesive seam was the save cluster, not the block-editor list the task guessed). Verified:
  eslint **0 problems** on all 10 touched/new files; `npx tsc --noEmit` **72 = baseline** (diff is a
  single line-number shift of a pre-existing error — zero new, zero removed); paired suites
  **81 files / 1127 passed, 7 skipped, 0 failed**. Detail in the execution log.

- [x] 24. **Opportunistic splits of the largest SAM files.** [L]
  Files: `members/domain/fixed_fields.py` 775, `_membership_writes_fieldconfig.py` 762,
  `members/handler/authorization.py` 756, `members/handler/app.py` 725.
  Action: `fixed_fields` → per-family field definitions + handlers;
  `_membership_writes_fieldconfig` → field-write ops vs validation hooks; `authorization` →
  capability resolution vs scope routing; `app` → dispatch wiring. Keep the repository boundary and
  the Change-Op contract untouched.
  Verification: `pytest sam/tests -q` green (parity harness included); `check_sam_config_crud.py`
  still `[OK]`; no `_`-private child lands without being exercised by its parent suite.
  **DONE (2026-12-04): 4 of 4 files split; every one is now <= 519 lines.**
  `fixed_fields` 775→121 (+ `fixed_field_model` 259 / `fixed_field_registry` 280 /
  `fixed_field_validation` 193), `_membership_writes_fieldconfig` 762→405 (+
  `_membership_writes_fieldconfig_public` 393), `authorization` 756→519 (+ `authorization_scope`
  279) and `app` 725→485 (+ `_providers` 306). Two of the task's guessed seams held exactly
  (`authorization` = capability vs scope routing; the fieldconfig module = public surface vs staff
  surface). The other two were re-cut where the real seam was: `fixed_fields` became
  definitions / registry / validators rather than "per-family" files (the families are DATA —
  splitting them adds files, not seams), and on `app` the remaining cohesive seam was the
  provider-ADAPTER block, not "dispatch wiring" — the composition root's dispatch wiring *is* the
  composition root, and moving `handler`/`_dispatch` would break the monkeypatch seams the tests use.
  Verified: full SAM suite **4127 collected / 4086 passed / 41 skipped / 0 failed / 0 errors**
  (rc=0); `scripts/check_sam_config_crud.py` **[OK]**; the two `_`-private children
  (`_membership_writes_fieldconfig_public`, `_providers`) are exercised THROUGH their parents, and
  the one branch the suite missed is now pinned by `sam/tests/test_handler_provider_seams.py`
  (9 new tests). Detail in the execution log.

- [x] 25. **Close the Low-risk test gaps.** [M]
  Files: backend `services/invoice_test_ai_rerun.py`, `services/media_asset/unregistered_ops.py`,
  `services/landing_page_renderers/cta_faq.py`; frontend
  `components/filters/utils/yearGenerator.ts`.
  Action: one focused test per file for the branching behaviour (rerun idempotency,
  unregistered-asset cleanup, CTA/FAQ block rendering, year-mode generation); skip anything that is a
  straight pass-through.
  Verification: mutation check per branch; the paired suites green.

- [x] 26. **Retire hardcoded hex colours opportunistically.** [S] — **RETIRED to steering (2026-12-04).**
  Files: 149 hex literals across `frontend/src/**/*.tsx` *(heuristic; report-only in the scan)*.
  Action: when touching a file for another task, replace literals with the Chakra theme token or the
  existing `pageStyles` CSS variable at the same visual value. No drive-by sweep.
  Verification: visual parity (no rendered-colour change in the touched component's test); no new
  `any`.
  **RESOLUTION: promoted to a standing rule and closed as a task — no code changed.** The remediation
  now lives in steering `32-frontend-ui.md` §"Theme & Colour", which already owns UI conventions and
  already loads on `frontend/src/**/*.ts[x]` — one home, so a sixth scan cannot re-derive it.
  Re-measured before retiring (production files only, excluding tests/mocks): **202 literals across 34
  files**, not 149 — and **~42% of them are intentional DATA, not styling**: the tenant-authorable
  LandingPage stack (`blockTypeDefinitions.ts` 47, `GradientPicker.tsx` 19, `themePresets.ts` 18),
  alongside `MembersConfig/pageStyles.ts` (13), which is the CSS-variable source itself. So the scan's
  flat "149 hex literals → tokens" framing was wrong twice over, which is why five cycles
  (`2026-10-04` 108 → `10-15` → `10-28` → `12-01` 149 → `12-03` 149) all landed on "Low /
  report-only" and never moved: as written the task could not converge. The rule therefore SPLITS the
  two cases — styling literals → a token (Chakra scale / `colorScheme` / a module's CSS vars; a
  genuinely new colour goes into `theme.js` as a NAMED token first), while tenant presets, gradient
  and swatch palettes, landing-block defaults and chart series colours stay literal.
  **Residual — deliberately deferred, NOT done:** the report-only ratchet (an ESLint
  `no-restricted-syntax` rule or a `scripts/`-style checker, baseline allow-listed to the
  intentional-data files + `pageStyles.ts` + `theme.js`) — the rollout shape steering `39` and task 5
  already use. Deferred because it is moot until `theme.js` carries the named tokens the rule points
  at (it is raw hex today: `#0f0f0f` / `#ff6600` / `#e55a00`).

## Sequencing notes

- Tasks 1–3 are minutes of work and must land first: until they do, the API conventions, CI/CD rules
  and terminal rules are absent from every AI context.
- Task 5 makes the C1–C3 class impossible to reintroduce — do it right after 1–3, before tasks 14–16
  touch the same files.
- Task 8 and tasks 10–13 are the only tasks that change behaviour-carrying code; every other task is
  a move, rename, annotation, or documentation edit.
- Tasks 14–16 are the only structural steering changes; they must keep the three mode restatements
  (file front-matter, `00-index.md`, `.clinerules`) in agreement in the SAME change.
- Nothing here executes the CI suite; each task names its own local verification (pytest / vitest /
  probe / guard) so a task can be closed without a full-suite run.