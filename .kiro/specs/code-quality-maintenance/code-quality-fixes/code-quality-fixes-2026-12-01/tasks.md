# Implementation Plan: Code Quality Fixes 2026-12-01

## Overview

Prioritized improvement tasks from the 2026-12-01 local code-quality review (see
`requirements.md`). Effort: **S** <= 30 min / **M** <= 2 h / **L** > 2 h.

**Status (2026-12-02):** **13 of 24** top-level tasks done — the original **1, 2, 3, 6, 7, 8, 10,
11, 19, 21** (the 10 `tasks.meta.json` records — "meta 10, parity exact") **plus NEW tasks 22, 23
& 24** — and **7 of 8 sub-tasks** done (20.1–20.7); **20.8 is PARTIAL** (record:
`task-20.8-findings.md`). Open top-level: **4, 5, 9, 12, 13, 14, 15, 16, 17, 18, 20** (24 total).
Tasks **22–24** were added from `task-20.8-findings.md` (the `tests/api` sweep): **22** = kill the
cross-file test pollution (DONE — `pytest tests/api -q` is 1248 passed / 32 skipped / 0 failed in
one process); **23** = clear the remaining never-run `tests/api` files (DONE); **24** = flip the
surface into the required gate (DONE — new `pr-gate.yml` job `Backend Gate`, applied to both
rulesets; `tests/integration` still report-only pending its own sweep).
“Done” means implemented AND verified in the working tree;
**none of it is committed yet**. Every other task in this file is still the plan.

Every task obeys the execution principles: reuse before rewrite (steering
`37-shared-building-blocks.md`); consolidate duplicates into ONE home and migrate every call site in
the same change; verify a symbol is dead before deleting; split large files along cohesion seams
with a stable public import surface and zero behavior change; keep raw store shape inside the
repository (steering `39`); and drag the paired tests along whenever observable behavior changes.

## Task Dependency Graph

```json
{
  "waves": [
    { "wave": 1, "tasks": ["4", "5", "9", "12", "13", "14", "15", "16", "17", "18", "20", "22", "23"] },
    { "wave": 2, "tasks": ["24"] }
  ],
  "dependencies": { "24": ["22", "23"] }
}
```

Ordering notes: every former prerequisite is now DONE (task **8** before **9**, task **2**
before **10**, task **6** before **11**), so the remaining tasks are all independent and
form a single wave. Inside **20**, the sub-tasks 20.4/20.5 (api drift) and 20.6/20.7
(reporting + integration) are independent; **20.8** (the gate) is last because it makes the
others a hard requirement. **22** (test isolation) and **23** (the remaining `tests/api`
files) are the follow-on backlog from the 20.8 sweep; **24** (flip to required) depends on
BOTH 22 and 23 (a required check must be green).

## Tasks

## High

- [x] 1. **Introduce a shared route-error decorator and migrate the top-3 offenders.** [L]
  DONE 2026-12-01 (working tree, uncommitted). `backend/src/routes/error_responses.py` exports `handle_route_errors` (the
  decorator form of `error_response`) and `legacy_handle_route_errors` (a preset for the legacy
  two-key zzp body: operation name + `/`-joined context fields). The decorator sits DIRECTLY
  ABOVE each view — innermost, BELOW `@cognito_required` / `@tenant_required` — so auth failures
  still return 401/403 and only body exceptions reach the net; it logs the stack + `error_id`
  server-side and returns the envelope the code it replaced returned.
  Migrated 50 handlers: `routes/banking_routes.py` 16 (their `print` + `traceback.print_exc`
  debug blocks replaced by the shared structured log; `error_response` import dropped),
  `routes/zzp_routes.py` 17 and `routes/zzp_trip_routes.py` 17 (dead `logging`/`logger`
  removed). Specific handlers (`ClosedPeriodError`, `ValueError`, `RuntimeError`) are preserved
  untouched — only the generic net moved.
  Verified:
  - **AST equivalence, `checked=50 structural-mismatches=0`**: each migrated body is exactly the
    pre-try statements + the old try body, down to string literals (the two multi-line SQL
    literals in `get_payment_check_status` had their internal indentation restored).
  - **API suites vs the untouched baseline**: banking 36 passed / 3 failed, zzp 139 passed / 34
    failed — IDENTICAL failure sets before and after (all pre-existing; see task 20).
  - `pytest tests/unit/test_error_responses.py` 26 passed (10 new: 8 decorator + 2 preset); 119
    unit tests that touch the changed modules pass.
  - `ruff check` + `ruff format --check` clean; `dead_code_scan.py` 0; `fallback_lint.py` 0;
    `check_projection_config_authorship.py` OK.
  - Full `tests/unit` (7,865 tests) was run too but is pathologically slow on this WSL box
    (multi-minute stalls in a few regions, e.g. around 33% and 72%); it was still executing when
    this record was written — raw progress in `.agent-output/task1/unit.txt`. The nightly
    `full-test-suite.yml` remains the authoritative full-suite gate.
  Residue: `grep -c 'except Exception as'` -> banking 0, zzp_trip 0, zzp_routes **3** — all
  three are `logger.warning(...) + x = None` init guards, not error responses. The plan's
  "<= 1" assumed every block was an envelope site; 3 is the correct floor.
  Net lines: banking -78, zzp_routes +45, zzp_trip +53 — the win is semantic (ONE envelope, ONE
  log path) rather than LOC; the verbose per-handler `log_context` lambdas were collapsed into
  the one-line preset.

- [x] 2. **Collapse the public application form onto ONE field model.** [M]
  DONE 2026-12-01 (working tree, uncommitted). New `frontend/src/shared/fieldModel.ts` is the single home of the field model:
  `evaluateShowWhen` (the server-parity `show_when` predicate) and `buildInitialValues` (the flat
  string state keyed by `field.key`), generic over any `{ key }`-shaped field (`FieldKeyed`).
  Placement note: `src/shared/` is the repo's existing cross-plane home (`src/shared/api/` with
  co-located tests), so the pure model lives there rather than at the plan's suggested
  `components/members/fieldModel/shared.ts`. Either would work — the public renderer/page already
  import `components/members/labelResolver` directly (relative `../../members/...`) — but a
  framework-free model does not belong inside one plane's component tree.
  - `components/members/fieldForm.ts`: the local predicate + its private `lookupValue` are gone;
    the module re-exports the shared one, so every existing `from './fieldForm'` import is
    unchanged (and `resolveLabel` / the `en-first` contract are untouched).
  - `components/members/fieldFormModel.ts`: keeps its `(fields, member)` signature but delegates the
    flat seeding to the shared builder, adding only what is members-specific — the always-present
    `region` key and the member reader (`member[group][key]` -> `member[key]` -> blank).
  - `components/public/application/applicationForm.model.ts`: BOTH local copies deleted
    (`evaluateShowWhen` :53, `buildInitialValues` :164) and replaced by ONE re-export, so the page,
    renderer and tests keep importing from the model; its header no longer claims to "deliberately
    mirror" the members helpers. Public-specific behaviour (applicant locale, group-and-order,
    `en-first` label lookup via the shared `labelResolver`) stays in that module and is unchanged.
  - NEW `frontend/src/shared/fieldModel.test.ts` (14 tests): predicate semantics (absent / scalar /
    array / implicit-AND / dotted-tail / string coercion), the blank + seeded builder, and a
    PARITY block asserting both module paths resolve to the SAME function objects and agree across
    7 conditions x 8 value maps — a re-introduced local copy fails by IDENTITY, not by drift.
  Verified: `npx vitest run` on the five field-form suites -> **80 passed** (incl. the 17 existing
  `applicationForm.model` tests); the wider `src/shared src/components/{public,members}` run ->
  **50 files / 670 tests passed** (EXIT=0, `.agent-output/task2_vitest_wide.txt`); `npx eslint` on
  the five touched files -> 0 errors / 0 warnings; `npx tsc --noEmit` -> 68 errors REPO-WIDE,
  NONE in a touched file and none mentioning `buildInitialValues` / `evaluateShowWhen` /
  `fieldModel` (the frontend typecheck is report-only in `frontend-ci.yml` because of that
  pre-existing backlog — this change adds none).

- [x] 3. **Test the untested money + auth surface (new debt from spec 50 / passkeys).** [M]
  DONE 2026-12-01 (working tree, uncommitted). Four NEW co-located suites, 47 tests, all green:
  - `MembersConfig/__tests__/MembersTypedField.test.tsx` (20): the VALUE-COERCION contract per
    definition type — boolean -> boolean; number -> `number | null` (never the raw string, and
    `null` renders empty); string -> string; `string[]` replace/append/remove by index; the three
    composites rebuild a NEW object/array/map (never mutating); map key rename + collision-free
    add + remove; `depends_on` hiding; and the sub-controls (role switches AND the empty-roles
    free-text fallback, field-key pickers incl. the "(unresolved)" escape hatch, enum editor).
  - `MembersConfig/__tests__/MembershipFeeViewModal.test.tsx` (5): configured vs missing state,
    money/range via the shared `formatMoney`/`periodRange`, "no periods" as a REAL state, Edit as
    the only hand-off, nothing rendered while closed.
  - `MembersConfig/__tests__/MembershipFeeEditModal.test.tsx` (12): seeding (incl. a
    zero-period entry keeping its empty list), contiguous "Add period", remove, the mirrored SAM
    rules BLOCKING the save (non-money, >2 decimals, non-ISO date, gap/overlap), the exact
    WHOLE-CATALOG submit payload (this type replaced, the other type untouched, money as strings,
    periods normalized, a split change propagated), and the success/error callbacks.
  - `settings/PasskeySettings.test.tsx` (10): unsupported gate (no API call), loading ->
    empty/populated, a failed list degrading without crashing, register success (reload), the
    USER-CANCELLED prompt getting its own copy, generic failure, confirm-dialog delete (+ dismiss
    deletes nothing), delete failure.
  Harness facts these tests had to encode (relevant to every future component test): vitest
  aliases `@chakra-ui/react` to `src/__mocks__/chakra-ui-react.tsx`, whose `useToast` returns a
  THROWAWAY `vi.fn()` — toasts never reach the DOM, so toast copy is asserted through a per-file
  `useToast` spy; `useDisclosure` in that mock IS a real state hook, so dialogs can be driven.
  FINDING (fixed the same day as task 21): the fee editor rendered `<FormErrorMessage>` only for
  `registration_fee` and the array-level contiguity message, so a bad period CELL blocked Save
  with NO inline copy. The two cases below now assert the per-cell copy instead of just
  "save blocked".
  Verified: `npx vitest run` on the four files -> **4 files / 47 tests passed**; `npx eslint` on
  them -> 0 errors / 0 warnings (import order auto-fixed).

- [ ] 4. **SAM: test the two untested high-risk handler modules.** [M]
  Files: `sam/members/handler/routes_table.py` (941 lines — analytics-set / table / look-and-feel
  routes) and `sam/members/handler/public_submission.py` (unauthenticated public intake).
  Requirements §8d. `routes_table.py` is the largest untested handler in the repo; `public_submission`
  is the only unauthenticated write surface. Extend `sam/tests/test_analytics_set_routes.py` and
  `sam/tests/test_public_app_edge.py` — do NOT create a parallel suite. Assert route dispatch,
  the auth/capability guard, and that no raw stored shape crosses the response (steering 39).
  Verify: `cd sam && python -m pytest tests/test_analytics_set_routes.py tests/test_public_app_edge.py -q`.

- [ ] 5. **Backend: cover the 8 route modules with no path-level test.** [M]
  Files: `routes/tenant_admin_details.py`, `routes/landing_page_routes/{sysadmin,domain,draft,version,
  branding,slug}_endpoints.py`, `routes/environment_routes.py`. Requirements §8a — these are the
  only route modules neither named nor path-covered (`route_coverage.txt`). Prefer extending
  `backend/tests/api/test_tenant_admin*` and the landing-page route tests. Cover happy path + the
  auth/tenant guard + the `error_response` envelope; for `environment_routes.py` assert it stays
  public and leak-free. Verify: `cd backend && pytest tests/api -q`.

- [x] 6. **Finish the last critical file: `sam/members/handler/app.py` (1036).** [M]
  DONE 2026-12-01 (working tree, uncommitted). Requirements §1a — `handler/app.py` is now
  **725** lines, and the repo now has **no non-test file over 1000** (re-verified by a `wc -l`
  sweep excluding vendored trees: the only two files still over the line are
  `MemberPivotViews.test.tsx` 1866 and `membersApiService.test.ts` 1323 — test files, which this
  spec's counts exclude by construction). The plan's named seams were mostly
  ALREADY gone: the route table lives in `handler/routes_table.py` (941, re-exported through
  `handler/routes.py`, which also keeps the import-time duplicate/gate consistency check) and the
  stale-bundle policy in `handler/stale_bundle.py` (`stale_client_bundle_rejection` + the status/
  code constants). The real bulk was the **344-line ordered exception→response chain inside
  `handler()`** — every domain failure mapped to its envelope inline. It now lives in the NEW
  `handler/error_mapping.py` (432 lines, `map_dispatch_error(exc, *, spec, request_id)`), and
  `handler()` keeps only `try: result = _dispatch(...)` / `except Exception as exc: return
  map_dispatch_error(...)` before the 202/200 response shaping.
  - Order is the contract: the mapper's **32** `isinstance` branches run in the exact source
    order the `except` clauses had (specific → general, generic 500 LAST) and each carries its
    original rationale comment verbatim. The stale-bundle / stale-version branches now point at
    the owning module instead of re-deriving the policy inline.
  - Surface stability: `handler`, `_dispatch`, `_get_membership_service`, `_parse_request`,
    `_response` / `_error`, `_new_projection_reader`, `_SERVICE` and the `_*_OVERRIDE` seams stay
    in `app.py`. The provider indirections deliberately do NOT move: the tests rebind
    `app._new_projection_reader` / `app._SERVICE`, and those classes resolve the module global at
    call time, so moving them would silently break the seam. Every exception class the tests
    reach through this module (`app.RouteNotImplemented`, `app.CursorError`,
    `app.ConfigWriteValidationError`, …) stays as an explicit re-export under a new
    "Failure-taxonomy re-exports" comment block with a `# noqa: F401 (surface compat)` marker.
  Verified:
  - **AST branch equivalence, `checked=32 structural-mismatches=0`**: each migrated branch was
    compared to its `except` clause by unparsed AST — same exception class(es), same
    `_error(...)` arguments, same order; the generic 500 fallback is identical apart from
    `request_id` arriving as a parameter instead of `getattr(context, "aws_request_id", None)`
    (verified as the ONLY delta).
  - The three verify files (`test_public_app_edge`, `test_schedule_routes`,
    `test_members_routes`) -> **83 passed, exit=0**, identical to the pre-change baseline run
    (`.agent-output/task6/baseline.txt`); a wider 10-file edge run adding
    `test_members_auth_edge`, `test_members_read_dispatch`, `test_prefix_author_dispatch`,
    `test_template_routes`, `test_analytics_set_routes` and the two published-form-submit suites
    -> **exit=0**.
  - Full `sam/tests` (the CI command, `--continue-on-collection-errors --tb=short -q`) ->
    **4,078 collected, exit=0** (`.agent-output/task6/full.txt`).
  - `ruff check` on both files -> **All checks passed** (the 32 now-unused imports are annotated
    re-exports, and the one blind `except` carries a `BLE001` noqa naming its owner).
  Plan-name note: the entry point here is `handler(event, context)` (re-exported by
  `handler/__init__.py` and wired by `template.yaml`) — there is no `lambda_handler`; the
  requirement's "keep `lambda_handler` and route registration stable" is satisfied by keeping
  `handler` + `get_router()`/`ROUTES` untouched, which also holds the import-time route-map
  consistency check in place.
  Net: `app.py` 1036 -> 725 (-311), NEW `error_mapping.py` 432 — the handler is a thin adapter
  again and the taxonomy is reviewable on its own.

- [x] 7. **Route the one raw `fetch` in `ZZPTripQuick.tsx` through the shared api layer.** [S]
  DONE 2026-12-01 (working tree, uncommitted). Requirements §4d. The call turned out NOT to be
  a backend bypass: it is a THIRD-PARTY reverse-geocode to Nominatim/OpenStreetMap, so it cannot
  go through `apiService` (that helper prepends the Flask `API_BASE_URL` and attaches JWT/tenant
  headers — the wrong origin AND an auth-header leak to a third party). It moved into a NEW
  `services/geocodingService.ts`, following the precedent the ESLint raw-fetch guard itself
  documents (`pages/public/PublicLandingPage.tsx` -> `services/publicLandingService.ts`: "the
  `services/` layer legitimately owns the one real `fetch`").
  - `services/geocodingService.ts` (72 lines): `reverseGeocode(lat, lon)` -> the four address parts
    (or `null` when Nominatim has no `display_name`) and `formatAddressLine(address)`. The URL, the
    `User-Agent: myAdmin/1.0` policy header and the `display_name` index mapping moved VERBATIM;
    the Nominatim usage policy (<= 1 req/s, descriptive UA, no bulk collection) is now documented
    where the request actually lives.
  - `ZZPTripQuick.tsx`: the 18-line inline fetch/parse/compose block is now
    `const address = await reverseGeocode(...)` + `setEndAddress(formatAddressLine(address))`. The
    1.5s debounce, the toast copy, the `finally` reset and the geolocation error branches are
    untouched; no page behaviour changed.
  Verified:
  - `npx eslint` on the page + the two new files -> **exit=0, 0 errors**: the guard's raw-fetch
    ERROR on the page is gone (its 3 pre-existing warnings remain: 2 unused `err`, 1
    `exhaustive-deps`).
  - `npx vitest run src/__tests__/ZZPTripQuick.gps.test.tsx src/services/geocodingService.test.ts`
    -> **14 passed** (6 existing GPS cases + 8 new: exact URL/UA assertion, part parsing, comma-
    spacing tolerance, missing + empty `display_name` -> `null`, transport-failure propagation,
    and both `formatAddressLine` compositions incl. the preserved double space when a part is
    absent). The pre-existing case still asserts `global.fetch` was called with the nominatim URL
    and the `{'User-Agent': 'myAdmin/1.0'}` header, which pins the move as byte-compatible.
  - `npx tsc --noEmit` -> **68 errors, the same pre-existing repo-wide backlog as tasks 2/8, NONE
    in a touched file**. Full `npx vitest run` -> **374 files / 4,655 tests: 4,643 passed, 12
    skipped, 0 failed, exit=0** (266s) — exactly +1 file and +8 tests vs task 8's run, i.e. the
    new suite and nothing else. The `MembersMailPage` case that flaked under load during task 8
    passed here, corroborating that flake diagnosis.
  - The task's own grep, `grep -rn 'fetch(' frontend/src --include='*.tsx' | grep -v
    src/services`, now returns only `components/examples/TenantAwareComponent.example.tsx` (the
    documented exemption) and `components/Integration.test.tsx` (a test file) — both inside the
    guard's `ignores`. `pages/ZZPTripQuick.tsx` no longer appears.


## Medium

- [x] 8. **Consolidate the two duplicate formatter/validator helpers.** [S]
  DONE 2026-12-01 (working tree, uncommitted). Requirements §3a D3/D4 — both pairs now have ONE
  home, and the call sites did not move.
  - D3 `formatAmount`: `utils/financialReportUtils.ts` is the only implementation. Its `format`
    arg now DEFAULTS to `'2dec'`, which is exactly what the deleted one-arg copy produced
    (`Number(x) || 0` + nl-NL 2 decimals + `€`), so `hooks/useBankingState.ts` re-exports the
    shared function instead of re-implementing it — `useBankingProcessor.ts` and
    `useBankingState.test.ts` keep their `from './useBankingState'` imports verbatim. The hook
    tests already pinned the contract (`formatAmount(1234.5) === '€1.234,50'`,
    `formatAmount(NaN) === '€0,00'`) and pass unchanged.
  - D4 `isValidEmail`: `utils/validationHelpers.ts` is the only implementation. The shared
    predicate now TRIMS before matching: the deleted `memberMailHelpers.ts` copy trimmed and the
    mail flow is the riskier caller, so that tolerance moved INTO the one function (documented
    inline) rather than staying in a second regex. `memberMailHelpers.ts` re-exports it, so
    `MemberMailCompose`'s verbatim re-exports, the analytics barrel and `MemberDeliveryEditor`
    resolve unchanged; its 8 existing cases (incl. `'  a@b.com  '` -> true and
    `'a@localhost'` -> false) pass untouched, plus a trimming case pinned in
    `validationHelpers.test.ts`.
  - Same defect class, found while consolidating: a THIRD email regex lived inline in
    `pages/public/blocks/ContactBlock.tsx:78` (stricter — TLD of >= 2 letters). It now imports the
    shared predicate. Deliberate trade, recorded: the public contact form's client-side guard
    becomes the same shape-only check the rest of the app uses; the backend remains the authority
    on deliverability.
  Verified: `npx eslint` on the six touched files -> 0 errors / 0 warnings. `npx tsc --noEmit`
  -> **68 errors, exactly the pre-existing repo-wide backlog documented under task 2, NONE in a
  touched file** (the frontend typecheck stays report-only for that reason). Full
  `npx vitest run` -> **373 files / 4,647 tests: 4,634 passed, 12 skipped, 1 failed**
  (`.agent-output/task8/vitest.txt`, 313s). The one failure is
  `pages/__tests__/MembersMailPage.test.tsx:148` (a row assertion made while the page still renders
  `table.loading`) — that page imports no changed module, and the file run ALONE is **3/3 green**
  (`exit=0`), so it is a load-sensitive timing flake during the concurrent typecheck, not a
  regression; worth a flake-ledger entry. The mail flow that D4 actually risks,
  `memberMailHelpers.test.ts` (8 cases) and `useBankingState.test.ts` (3 `formatAmount` cases), are
  green untouched.
  Residue (outside D3/D4's measured scope, logged so the next cycle picks it up): 7
  page/component-local `formatAmount` copies remain and they are NOT drop-ins —
  `pages/BudgetDashboard.tsx:32` + `components/reports/BudgetDashboardTab.tsx:26` render nl-NL
  numbers with NO `€` (deliberate), `BnbYearMonthMatrix.tsx:49` + `BnbActualsReport.tsx:90`
  duplicate the format `switch` with different rounding (one sets `maximumFractionDigits: 2`, the
  other does not), and `CheckReferencePage.tsx:39` / `STRChannelRevenuePage.tsx:41` /
  `DuplicateWarningDialog.tsx:73` are equivalent to the shared default (the last one drops the
  `|| 0`, so a NaN would print `€NaN` today). Email validity: `MembersConfig/mailConfigForm.ts:44`
  exports `EMAIL_RE` (same regex, no trim) for a Yup rule, and `zzp/ContactModal.tsx:69` carries the
  stricter inline variant. Each needs a per-view display decision, so they belong in their own task.

- [ ] 9. **Backend: test the 14 untested medium-risk services.** [L]
  Requirements §8b. `services/media_asset/{lifecycle,reconcile,helpers,import_ops,store_register}.py`
  (asset lifecycle + reconciliation), `xlsx_report_generators.py` + `xlsx_styles.py` +
  `xlsx_download_helpers.py` (financial exports), `mutaties_cache_{loader,models,queries}.py`
  (cached financial mutations), `services/zzp_trip_calculation_service.py`,
  `services/template_pdf_renderer.py`, `scalability_workers.py`. Do this AFTER task 8 so the shared
  formatter is settled. Size by surface: assert money arithmetic and cache invalidation branches,
  not just smoke imports. Prefer extending an existing sibling test file per module family. Verify:
  `cd backend && pytest tests -q` for the new files.

- [x] 10. **Split the three near-critical frontend files.** [L]
  DONE 2026-12-01 (working tree, uncommitted): all three files are split behind stable
  surfaces (barrel / hooks), zero behaviour change.
  DONE - `services/members/membersResourceApi.ts` **994 -> 305**, split into per-resource-family
  modules behind the ONE barrel (`export * from ...`), so no caller or test import changed:
  `membersAnalyticsApi.ts` (378: saved analytics-sets, delivery from/to-backend mapping, the
  delivery route, deliver-now, the ad-hoc mail body + send), `membersMailRunsApi.ts` (175: the
  send-run status/history surface, R9), `membersSchedulesApi.ts` (178: schedules, R5) and
  `membersPreferredListApi.ts` (88: the per-user preferred list, R11.2). The barrel keeps member
  flattening + CRUD + export + cursor paging + membership create. Slices are byte-exact and keep
  their original section banners.
  Verified: `npx eslint` on the five files -> **0 problems** (an import pruner dropped the now-unused
  type imports; it mis-handled the two ALIASED value imports `fromStored as labelOptionsFromStored`
  / `toStored as labelOptionsToStored` - caught by `tsc` + the service suite and restored);
  `npx tsc --noEmit` -> **68 errors, the same pre-existing backlog, NONE in a touched file**;
  `npx vitest run src/services/members` -> **9 files / 118 tests passed**.
  Full `npx vitest run` -> **374 files / 4,655 tests: 4,643 passed, 12 skipped, 0 failed,
  exit=0** - identical to the pre-change run, so the barrel changed nothing observable.
  DONE (builder, partial extraction) - `ApplicationFormBuilder.tsx` **938 -> 854** via two
  extracted modules, both byte-verbatim moves: `useApplicationFormLoad.ts` (137) owns the ONE
  fetch/seed sequence (`load`) and takes the builder's setters as deps (so every setter keeps its
  identity and the component keeps the state), and `applicationFormLookAndFeel.model.ts` (47)
  owns `EXTRA_LOOKANDFEEL_ATTRIBUTES` + `splitLookAndFeel` (needed by BOTH the builder and the
  loader, so it cannot live in either without a component <-> hook cycle).
  Verified: `eslint` on the three files -> **0 problems**; the builder's whole test directory
  (`MembersConfig/__tests__`) -> **44 files / 520 tests passed, exit=0**.
  Two traps the verification caught, worth recording: (a) moving only the arrow BODY without its
  `const load = async () => {` wrapper left `await` in a sync function -> 7 files failed to even
  COLLECT (0 tests ran), which is what a partial file move looks like in vitest; (b) the
  `useEffect(() => load(), [tenant])` must stay tenant-gated - listing `load` (a fresh closure per
  render) would re-fetch on every render - so it carries a documented
  `eslint-disable-next-line react-hooks/exhaustive-deps` rather than a "fix".
  DONE (pivot, partial extraction) - `components/members/analytics/MemberPivotViews.tsx`
  **843 -> 797** via `usePivotModalState.ts` (161): the modal-OPEN state cluster only (mail /
  delivery / deliver-now / schedule / labels / library / mail-status - all plain `useState` +
  `useRef` with no external input), moved with its rationale comments. The handlers, derived
  values and render tree stayed.
  Verified: `eslint` -> **0 problems**; `tsc --noEmit` -> **68 errors, the baseline, ZERO in the
  pivot files**; paired suites (`MemberPivotViews.test.tsx` +
  `__tests__/MemberAnalyticsPage.test.tsx`) -> **2 files / 96 tests passed, exit=0**.
  Two traps caught here: (a) once setters come from a custom hook, the linter can no longer prove
  they are stable, so the three affected `useCallback` dep arrays must LIST them - adding a React
  setter to a dep array is a runtime no-op, so this is the correct fix, not a suppression;
  (b) `useRef<HTMLButtonElement>(null)` is `RefObject<T | null>` under the React 19 types, so the
  hook interface had to say so (a one-error tsc delta caught it immediately).
  DONE (builder, second extraction) - `ApplicationFormBuilder.tsx` **854 -> 763** via
  `useApplicationFormWrites.ts` (189): the four WRITE handlers (`handleSaveAddress`,
  `handleLookAndFeelChange`, `handleExtraLookAndFeelChange`, `handlePublish`) were CONTIGUOUS
  (former :461-573) so they moved as one unit with their docs - including a pre-existing ORPHANED
  doc comment (an un-attached block about the prefix control) that now sits inside the hook.
  Verified: `eslint` **0 problems**; builder suites **44 files / 520 tests passed, exit=0**;
  `tsc` back to **68 (baseline), 0 in any touched file** after one caught type slip (the
  component's local `t` is a `(nl, en) => string` helper, NOT an i18next `TFunction` - the deps
  interface said the latter and tsc flagged it as +1).
  RESIDUAL: builder 763 / pivot 797 - both still in the 500-1000 band rather than the ~650 ideal;
  the right next increment is the pivot's delivery/schedule/run handler cluster.
  Closing sweep: full `npx vitest run` -> **374 files / 4,655 tests: 4,643 passed, 12 skipped,
  0 failed, exit=0** - identical to the pre-change run - and `npx tsc --noEmit` ->
  **68, the baseline, 0 in any touched file**.
  OUTSTANDING - the two component orchestrators. BOTH are already decomposed INTO sub-components
  (`ApplicationFormPreview`, `PublishSection`, `ApplicationReadinessPanel`, `LookAndFeelEditor`;
  `MemberPivotToolbar` / `MemberPivotModals` / `MemberPivotResultActions` /
  `useMemberPivotExport` / `useMemberSetLibrary`), so what remains is the STATEFUL ORCHESTRATION:
  - `TenantAdmin/MembersConfig/ApplicationFormBuilder.tsx` 938: one `React.FC` from :133 to :937
    (~24 `useState`s - overlay / baseline / modalFieldKey / lookAndFeel / slug / prefix / publish
    flags - plus the save / publish / slug handlers and 4 early-return branches). The safe split is
    HOOK extraction (`useApplicationFormDraft` for the overlay + baseline + field-modal cluster,
    `useApplicationPublish` for slug/prefix/publish + `savedSincePublish`), NOT JSX extraction: the
    markup is already componentised, and 8 paired suites (`ApplicationFormBuilder.test`,
    `*.overlaySeed.bug`, `*.overlaySeed.preservation`, `*.slugLifecycle.bug`, `*.staleEditor.bug`,
    `*.axe`, `applicationFormBuilderPhase3Matrix`) pin the current behaviour, so the move must keep
    every hook's identity + ordering identical.
  - `components/members/analytics/MemberPivotViews.tsx` 843: the JSX tree is only :702-843, so
    :124-701 is hooks/handlers - again a hook extraction (pivot-run / selection / export clusters),
    guarded by `MemberPivotViews.test.tsx` and `MemberAnalyticsPage.test.tsx`.
  LEFT OPEN DELIBERATELY: each move needs a focused pass (verbatim hook relocation + full
  re-verification), not a tail-end-of-edit extraction. Both files stay in the 500-1000 band for
  this cycle and the task stays OPEN.

- [x] 11. **Split the three backend 900+ files.** [L]
  DONE 2026-12-01 (working tree, uncommitted). Requirements 1b. All three are now WELL under the
  line, each keeping its public surface byte-for-byte (facade re-exports / mixins), zero behaviour
  change:
  - `auth/cognito_utils.py` **908 -> 515**: the Lambda-style response builders ->
    `auth/cognito_responses.py` (107); the `ROLE_PERMISSIONS` table + `get_permissions_for_roles` +
    `validate_permissions` -> `auth/cognito_roles.py` (244); the UNVERIFIED base64 fallback
    (`_normalize_tenants_claim` + `_extract_with_base64`) -> `auth/cognito_base64.py` (127, where the
    H1 / risk-F1 trust boundary is now the module's whole subject).
    `_get_jwt_verifier`, `extract_user_credentials`, `_extract_with_verifier`, `get_verified_tenants`,
    `cognito_required` and `log_successful_access` STAY in the facade: the tests patch
    `cognito_utils.extract_user_credentials` / `.cognito_required` / `._get_jwt_verifier` ON THE
    MODULE, so those must stay module globals with their callers in the same module. Everything
    moved is re-exported (`# noqa: F401 (surface compat)`), so `auth/__init__`, the ~20 route
    modules, `entitlement_resolver` (`ROLE_PERMISSIONS`), `admin_pool_resolver`
    (`_get_jwt_verifier`) and `tenant_context` are untouched.
  - `services/projection_sync.py` **919 -> 615**: the write-decision predicates (`_supersedes`,
    `_CONTENT_EXCLUDED_ATTRS`, `_content_key`) -> `services/_projection_diff.py` (108); the
    `scopegrant#` delete-reconcile quartet -> `services/_projection_reconcile.py` (195) and the
    `config#views` residue sweep -> `services/_projection_views_cleanup.py` (96), both as MIXINS so
    `ProjectionSync` keeps ONE instance identity, its `self.table` / `self.reader` seams and the
    sole-writer guarantee. Names follow the module's existing `_projection_*` sub-module pattern;
    `__all__` and the docstring's documented surface are unchanged (its internal-layout section was
    extended).
  - `str_database.py` **926 -> 630**: the three booking INSERT paths (row mapping) ->
    `str_bookings_insert.py` (210) and the BnB future-summary aggregate + its DDL guard ->
    `str_bnb_aggregation.py` (153), again as mixins, so `STRDatabase` keeps `self.connection` /
    `DatabaseManager` and every `db.<method>` caller. MRO: STRDatabase -> STRBookingInsertMixin ->
    STRBnbAggregationMixin -> DatabaseManager.
  Verified:
  - Structure: every method still resolves on the class (16/16 on `STRDatabase`, 9/9 on
    `ProjectionSync` incl. the mixin-inherited ones, MRO printed and checked); `auth.cognito_utils`
    still exposes all 14 documented names.
  - **Dual-tree comparison** (current tree vs a pristine `git worktree` at HEAD, identical test
    selection): `test_projection_sync*` + `test_parameter_service*` + `test_database_abstraction`
    -> **219 passed / 219 passed, exit=0 in BOTH**; the cognito set -> **85 passed in both**; a wider
    api set -> 107 passed with the SAME 3 pre-existing `test_tenant_admin_storage` failures,
    re-confirmed on HEAD (they hit boto3/S3 behind a GoogleDriveService mock).
  - STR set: 110 vs 112 passed. The 2 deltas are `TestSTRUpload::test_upload_success` and
    `TestSTRImportPayout::test_import_payout_success`, which die at `routes/str_routes.py:97`
    `file.save(...)` with `PermissionError` because `backend/uploads/` is **root-owned**
    (`drwxr-xr-x root root`, dated Aug 19) on this box - the exception fires BEFORE any refactored
    code runs, and the pristine worktree (no such dir) passes them. Environment, not the refactor.
  - Guards: `ruff check` on all 10 touched/new files -> clean; `check_projection_config_authorship.py`
    -> OK (SAM is still the sole `config#*` author); `check_db_imports.py` -> OK;
    `scripts/fallback_lint.py` -> OK (1005 files); `scripts/dead_code_scan.py` -> **0** findings.
  Net: 2,753 lines across the three files -> facades of 515/615/630 plus 8 cohesive modules; the
  three 900+ backend files named in 1b are gone.

- [ ] 12. **Finish the tenant-admin `any` concentration (58 sites).** [M]
  Requirements §5. `components/TenantAdmin/**` holds 58 of the 96 production `any` sites. Collapse
  by concentration, reusing the existing `types/**` shapes (e.g. `types/members.ts` field/parameter
  shapes) instead of new local interfaces. No behavior change. Verify:
  `cd frontend && npx tsc --noEmit`; re-run the grep — target <= 45 production sites total.

- [ ] 13. **Mobile: fix the 13 fixed-pixel sites and audit the primary flows.** [M]
  Requirements §6. Start with the 13 `width/minWidth/min-width: NNNpx` hits (replace with
  `%`/`rem`/`clamp()` or a Chakra responsive prop). Then audit the 428 flagged TSX files for the
  PRIMARY flows only (member analytics, tenant-admin members config, public application form) and
  fix real gaps: horizontal overflow without a `TableContainer`/`overflowX` fallback, touch targets
  < 44px, hover-only affordances with no tap equivalent. Record anything intentionally desktop-only
  with `// mobile-exempt: <reason>` so the count stops being ambiguous (today: 0 exemptions).
  Verify: `cd frontend && npx vitest run`; manual narrow-viewport check on the three flows.


## Low

- [ ] 14. **Re-scope the opportunistic 500-1000 split task (was last cycle's task 15, never started).** [L]
  Requirements §1b + Lessons #1/#2. Trigger on **files > 800 lines** instead of 500, and refactor
  only when the file is already open for other work. Current >800 targets (as of 2026-12-01 after tasks 6, 10, 11):
  backend: `services/media_asset/lifecycle.py` 852, `scalability_routes.py` 852,
  `routes/str_routes.py` 841, `services/cognito_service.py` 800;
  SAM: `domain/application_form_render.py` 957, `handler/routes_table.py` 941;
  frontend: `MemberPivotViews.tsx` 797.
  (`str_database.py`, `projection_sync.py`, `auth/cognito_utils.py` done by task 11;
  `handler/app.py` done by task 6; `membersResourceApi.ts` and `ApplicationFormBuilder.tsx`
  brought below 800 by task 10.)
  Do NOT open a task for a file that only task 10/11 already covers. Verify: paired tests green after
  each split.

- [ ] 15. **Verify and resolve the `chakraMock.tsx` orphan.** [S]
  File: `frontend/src/components/TenantAdmin/TemplateManagement/chakraMock.tsx`. Requirements §2.
  FIRST confirm it is not wired through `vite.config.ts`/`vitest` aliases or `vi.mock(...)` (grep the
  config + all `*.test.tsx`, including `relative` paths). If it is a configured mock -> record it as
  exempt (one-line comment at the top saying where it is mapped). If genuinely unreferenced -> delete
  the file (prefer deletion over commenting-out). Verify: `cd frontend && npx vitest run`.

- [ ] 16. **Make the scan prompt measure the mid-band (so next cycle tracks real reduction).** [S]
  File: `.kiro/specs/code-quality-maintenance/prompts/prompt-code-quality.md`. Lessons #2: critical
  count fell 11 -> 1 while the 500-1000 band grew 122 -> 134 — the headline number moved, not
  shrank. Add two metrics to dimension 1 and to the summary table: **files > 800 lines** and
  **total lines inside > 500-line files**, with the same per-plane split. Verify: the next run's
  requirements.md reports both numbers.

- [ ] 17. **Add the split-child coverage rule to the testing steering.** [S]
  Files: `.kiro/steering/34-backend-testing.md`, `35-sam-module-architecture-sam.md`. Lessons #3:
  last cycle's splits added ~38 `_`-private SAM children and the raw missing-test count rose 17 -> 44.
  State the rule explicitly: a split child that is NOT exercised by its parent's tests is a gap
  (test-exempt-via-parent applies only when the parent's suite actually reaches the child's
  branches). Verify: both steering files name the rule and cite this spec.

- [ ] 18. **Adopt a LIKE-pattern helper for the 8 SQL f-string fragments.** [S]
  Requirements §4a. `report_generators/financial_report_generator.py:50,61,96`,
  `services/year_end_journal_entries.py:337,379` (+3) build `f"{administration}%"` inline before
  binding it. These are NOT injection risks (the value is still a bound parameter), but they are one
  helper away from a single `dialect_helpers.like_prefix(value)` used everywhere. Verify:
  `cd backend && pytest tests -q`; `grep -rn 'f"{administration}%"' backend/src` = 0.

- [x] 19. **Make the dead-code dimension reproducible (vulture pin + scan wrapper).** [S] — scan tooling, Low. LANDED 2026-12-01 with this spec (working tree, uncommitted).
  Done: `vulture==2.16` pinned in `backend/requirements-test.txt` (beside the ruff pin) and in the install lines of `backend-code-quality.yml` + `full-test-suite.yml`; `scripts/dead_code_scan.py` added (resolves `backend/.venv` -> root `.venv` -> PATH, source-only scope, drops `sam/tests` + `*/.aws-sam/*`, `--include-tests` for the noisy view, exit 0/1/2); `backend/tests/unit/test_dead_code_scan.py` (12 tests); prompt §2 calls the wrapper instead of a bare `vulture`.
  Verified 2026-12-01: `python3 scripts/dead_code_scan.py` -> `TOTAL: 0`, exit 0; `--include-tests` -> 341 hits (all test/build noise); `cd backend && pytest tests/unit/test_dead_code_scan.py -q` -> 12 passed; `ruff check` + `ruff format --check` clean on the two new files.

- [ ] 20. **Bring the never-run test surfaces back to green and gate them.** [L]
  Discovered while executing task 1 (2026-12-01): `backend/tests/api` had **37 failures on the
  untouched tree** and CI never noticed, because `full-test-suite.yml` runs `tests/unit/` only.
  The sweep has since grown: this task now covers **55 known-red tests** across two never-run
  surfaces, plus one regression this cycle introduced and fixed. Split into eight sub-tasks so
  progress is legible and each one has its own verify command.

  | Sub-task | Surface | Red | Status |
  | --- | --- | --- | --- |
  | 20.1 | `tests/api/conftest.py` app fixture (regression task 11 introduced) | 39 errors -> 0 | DONE |
  | 20.2 | `tests/api/test_banking_routes.py` | 3 -> 0 | DONE |
  | 20.3 | zzp blueprint registration (3 fixtures) | 34 -> 12 | DONE |
  | 20.4 | `tests/api/test_zzp_account_validation_routes.py` | 7 -> 0 | DONE |
  | 20.5 | `tests/api/test_zzp_debtor_routes.py` | 5 -> 0 | DONE |
  | 20.6 | `tests/api/test_reporting_routes.py` | 6 -> 0 | DONE |
  | 20.7 | `tests/integration/test_multitenant_isolation.py` | 12 -> 0 (3 stale) | DONE |
  | 20.8 | Gate: put these surfaces into the nightly required checks | - | PARTIAL (re-scoped; see 20.8 + `task-20.8-findings.md`) |

- [x] 20.1 **Fix the app-fixture regression task 11 introduced.** [S] DONE 2026-12-01.
  The `app` fixture patched `database.DatabaseManager` to a MagicMock INSTANCE before importing
  `src.app`; once `STRDatabase` became `class STRDatabase(mixins..., DatabaseManager)` the class body
  was evaluated against a non-type base and raised `TypeError: metaclass conflict` -> 39 setup
  errors (pristine HEAD: 0; `tests/unit` cannot see it because it imports `str_database` before any
  patch). Fixed by importing `str_database` before entering the patch, documented in place, so the
  class is built against the real base and cached while the patch still governs every
  `DatabaseManager()` call. Files: `tests/api/conftest.py`. Verify: the four task-20 files report
  `0 ERRORS`.

- [x] 20.2 **Realign `TestBankingFilterOptions` with the read accessor.** [S] DONE 2026-12-01.
  The tests mocked `get_cursor` (the 2-tuple WRITE accessor) while `banking_filter_options` reads
  through `get_cursor_only()` (steering 31 read-path convention). Helper now yields a bare cursor,
  assertions moved to `get_cursor_only`, and `get_cursor.assert_not_called()` was ADDED - stronger,
  not weaker. Files: `tests/api/test_banking_routes.py`. Verify: `pytest
  tests/api/test_banking_routes.py -q` -> **39 passed**.

- [x] 20.3 **Register every zzp blueprint in the three zzp fixtures.** [S] DONE 2026-12-01.
  The ZZP surface was split into FIVE blueprints after these tests were written (`zzp` / `zzp_time` /
  `zzp_debtor` / `zzp_trip` / `zzp_trip_io`, `src/app.py:195-199`); each fixture registered only
  `zzp_bp` and reloaded only that module, so 22 of 34 failures were plain 404s. Each fixture now
  imports + reloads all five and registers all five. Files: `tests/api/test_zzp_routes.py`,
  `test_zzp_debtor_routes.py`, `test_zzp_account_validation_routes.py`. Verify: the trio drops from
  34 failed to **12 failed / 53 passed** (the remaining 12 are 20.4 + 20.5).

- [x] 20.4 **`test_zzp_account_validation_routes.py`: move the seams to the module that owns the
  handlers.** [M] DONE 2026-12-01 - **21 passed**. What changed: The seven failures are four `get_invoice_ledgers` fallback cases
  (revenue-account param -> default 8001 -> account-not-found -> None-as-empty) and three
  `validate_booking_param` cases (debtor valid, saves-on-success, filters-by-tenant). Both handlers
  now live in `src/routes/zzp_debtor_routes.py` while the tests patch/seed seams on
  `routes.zzp_routes` - so the mocks never reach the code under test. Fix: patch the seam on the
  owning module (and seed the ParameterService stub the handler actually consults); keep every
  assertion. Files: `tests/api/test_zzp_account_validation_routes.py`. Verify: that file -> 0 failed.

- [x] 20.5 **`test_zzp_debtor_routes.py`: feed the ledger-driven handlers two queries.** [M]
  DONE 2026-12-01 - **12 passed**. `get_receivables` / `get_payables` / `get_aging` are now
  LEDGER-BALANCE-driven: they run a second `mutaties` query and build `balance_by_client` keyed by
  `ledger_balance`, while the tests supply a single `execute_query.return_value` of invoice rows ->
  `KeyError: ledger_balance` -> 500. Fix: `side_effect` data for BOTH queries and expectations moved
  to the ledger total. The other two are `send_reminder` 404/400 cases (check the seam + the
  service's refusal path). Files: `tests/api/test_zzp_debtor_routes.py`. Verify: that file -> 0
  failed.

- [x] 20.6 **Triage the newly-surfaced `test_reporting_routes.py` drift (6 failures).** [M]
  DONE 2026-12-01 - **21 passed**. Three causes, all test-side drift, no assertion weakened:
  (1) `balance-data` / `trends-data` / `reference-analysis` moved to `financial_reporting_bp`
  (`src/routes/financial_reporting_routes.py`) while the fixture registered only
  `reporting_bp` -> 404s; the fixture now registers BOTH on `/api/reporting`. (2) those three
  tests patched `reporting_routes.ReportingService`, but the handlers build a
  `FinancialReportingService` -> real service + real DB -> 500s; the patch target moved to the
  module that owns the handler. (3) the two `ReportingService` read tests mocked `get_cursor`
  while the service reads `get_cursor_only()` (steering 31) - fixed, plus
  `get_cursor.assert_not_called()`.
  Found by the 2026-12-01 name sweep, not by the original scan: my edits to this file are
  comment-only (5 insertions / 5 deletions, all comments or print strings - `git diff` proves it), so
  these six are pre-existing. Decide per test: realign the fixture/handler contract, or mark with a
  documented reason and a `triage_decision` in `tests/test-classification-registry.json` (steering 34
  requires triage before a known-failing test is registered). Files:
  `tests/api/test_reporting_routes.py`. Verify: that file -> 0 failed, or every remaining failure
  has a registry entry.

- [x] 20.7 **Decide the fate of the 12 DB-dependent multi-tenant integration failures.** [M]
  DONE 2026-12-01 - **20 passed against the real local MySQL, skipped cleanly without one.**
  Local Docker MySQL (9.7.2, container `myadmin-mysql-1`) IS running with real data
  (`finance.mutaties` 54k rows / 61 tables), and the suite was run against it. Recipe (the
  compose-internal `DB_HOST=mysql` does not resolve from the WSL host, so override it):
  `cd backend && DB_HOST=127.0.0.1 DB_PORT=3306 DB_NAME=finance DB_USER=root \
  DB_PASSWORD=$(grep -E '^MYSQL_ROOT_PASSWORD=' ../.env | cut -d= -f2-) \
  CREDENTIALS_ENCRYPTION_KEY=$(grep -E '^CREDENTIALS_ENCRYPTION_KEY=' ../.env | cut -d= -f2-) \
  PYTHONPATH=src ./.venv/bin/python -m pytest tests/integration/test_multitenant_isolation.py -q`
  Findings: 12 -> 17 passed + 3 REAL drift (not flakiness). The three all asserted the RETIRED
  `tenant_config` table; config moved to the shared `parameters` table
  (`auth.tenant_context._map_config_key_to_param`) and secrets to
  `tenant_credentials.encrypted_value` (`services/credential_service.py`). Rewritten against
  those real contracts: storage-exists on `parameters`, a round-trip + CROSS-TENANT
  invisibility assertion via the real `set/get_tenant_config` API, and a ciphertext round-trip
  (skipping only when `CREDENTIALS_ENCRYPTION_KEY` is unset - the repo idiom; steering 34
  forbids `load_dotenv()` in tests).
  **CI CONTRACT (no MySQL on GitHub Actions - raised by the user):** a module-level guard
  probes the DB and, when nothing answers, skips the whole file instead of failing. The probe
  is a 3s SOCKET check FIRST - a blackholed host would otherwise hang `DatabaseManager()`
  indefinitely, and a hang is worse than a failure in CI. Verified both ways: no DB ->
  `1 skipped in 3.30s` (exit 0); real DB -> `20 passed`.
  `tests/integration/test_multitenant_isolation.py` needs a real MySQL (the `#database` skill /
  steering 42 route): with no local DB they fail rather than skip, which makes them useless as a
  signal and dangerous as a gate. Fix: make the suite SKIP loudly when no DB is configured (a
  recorded prerequisite), or run it in the nightly job that already provides one. Files:
  `tests/integration/test_multitenant_isolation.py`, `conftest`/fixtures as needed. Verify: either
  green against a real DB, or a clean, explained skip set.

- [ ] 20.8 **Put these surfaces into the nightly gate (the whole point of the task).** [M] PARTIAL —
  DONE 2026-12-02 (working tree, uncommitted): swept `tests/api` file-by-file (92 files) — **no
  hang in `tests/api`** (the hang risk is `tests/integration`); landed ONE central fixture in
  `tests/api/conftest.py` (DB-backed role/module/function lookups + the `SecurityAudit` header
  middleware) that cleared the two biggest drift clusters, plus per-file fixes for ~11 suites
  (bnb, str-channel, mutaties-table, reporting-tenant, assets, admin-surfaces, products, contacts,
  the four aangifte-ib files, route-auth-coverage); extracted the bounded DB probe to
  `tests/db_availability.py` (+ `tests/integration/conftest.py` `db_available`) and repointed
  `test_multitenant_isolation.py` at it; and added `tests/api/` + `tests/integration/` steps to
  `full-test-suite.yml` (**report-only** for now). Full record + the still-red backlog:
  `task-20.8-findings.md`.
  REMAINING before flipping to REQUIRED: clear ~11 still-red `tests/api` files (cache/str/signup/
  duplicate/template/… — see the findings file) AND fix the **cross-file test pollution** (a cached
  JWT verifier makes one-process `pytest tests/api -q` red even when every file passes alone).
  RE-SCOPED 2026-12-01 after running the WHOLE directory, which changed the picture: Add `tests/api/` to `full-test-suite.yml` (and the integration suite to the
  job that has a database), then flip them into the REQUIRED checks in
  `.github/rulesets/release-test.json` / `release-main.json` and re-run
  `scripts/apply_branch_rulesets.sh` so the branch protection actually enforces it. A 34-failure
  suite CI never runs is the blind spot that let this drift accumulate - and it bit us again this
  cycle (20.1 was invisible until this suite was revived). Verify: the workflow runs the new
  surfaces, the rulesets list them, and `pytest tests/api -q` -> 0 failed.

- [x] 21. **Surface per-period field errors in the membership-fee editor.** [S]
  DONE 2026-12-01 (working tree, uncommitted). `MembershipFeeEditModal.tsx` renders each period
  row's Yup validation error INLINE on the offending cell, via a small `PeriodCell` wrapper and
  a `periodCellError(...)` helper, instead of only blocking the save behind a form-level message.
  The two former “save is blocked” cases now assert the copy ON the offending cell, so the
  behaviour is pinned where the user actually sees it. Verified: 13 tests pass, `npx eslint`
  clean, `npx tsc --noEmit` at the 68-error baseline.


## Follow-on backlog from the task 20.8 `tests/api` sweep

Added 2026-12-02 from `task-20.8-findings.md`. These are the NEW work the whole-directory
sweep surfaced; 24 depends on 22 + 23.

- [x] 22. **Make `tests/api` self-isolating — kill the process-global JWT-verifier pollution.** [M] DONE 2026-12-02 (working tree, uncommitted).
  DONE 2026-12-02 (working tree, uncommitted): the two pollution sources the 20.8 sweep proved are
  fixed. (1) **`.env` leak / verifier cache** — an autouse fixture in `tests/api/conftest.py` now
  patches `auth.cognito_utils._get_jwt_verifier` → `None` and `_jwt_verification_required` → `False`
  for the whole tree, so importing `src.app` (which calls `load_dotenv`) can no longer flip
  cryptographic verification ON mid-process and 401 later files' mock tokens; the tree follows the
  SAME path CI takes (base64 fallback). (2) **import-time decorator patching** —
  `test_reporting_routes.py` no longer patches `cognito_required`/`tenant_required` at import (which
  only worked if it imported the shared blueprints first); it now authenticates via an autouse
  fixture + a Bearer token, which is order-independent AND does not mutate the shared module for
  other suites (a `importlib.reload` was tried first and POLLUTED `test_mutaties_table_tenant` /
  `test_route_auth_coverage` — reverted). Also fixed while here: `test_admin_routes.py` duplicate
  test was missing its `mock_resolved_pool` fixture; `test_str_invoice_routes_tenant.py` built
  tokens with naive `datetime.utcnow()` so they were "expired" on a non-UTC box (**this also
  cleared sub-task 23.3**). Verified: the 9 pollution-sensitive files run TOGETHER →
  **144 passed, 0 failed** (previously red in combination).
  REMAINING — none. The LAST order-dependence (`test_auth_routes::test_confirm_reset_valid_code_sets_password`)
  is fixed: it asserted the `mock_env` legacy pool id but `admin_pool_resolver` preferred the
  REAL pool REGISTRY that `.env` put in the process env — the conftest autouse fixture now also
  `monkeypatch.delenv("COGNITO_POOL_KEYS")` per test, so resolution is deterministic. A secondary
  casualty surfaced and was fixed: the central `has_module → True` pin hides the module-DISABLED
  path, so `test_zzp_field_config_routes::test_contact_route_zzp_not_enabled_returns_403` now pins
  `has_module → False` explicitly. Files: `tests/api/conftest.py`,
  `tests/api/test_reporting_routes.py`, `tests/api/test_admin_routes.py`,
  `tests/api/test_str_invoice_routes_tenant.py`, `tests/api/test_zzp_field_config_routes.py`.
  Verify (**the whole point**): `cd backend && pytest tests/api -q` → **1248 passed, 32 skipped,
  0 failed (EXIT=0) in ~19s** in ONE process — down from ~17 min of red.
  RE-SCOPED 2026-12-01 after running the WHOLE directory, which changed the picture: Add `tests/api/` to `full-test-suite.yml` (and the integration suite to the
  job that has a database), then flip them into the REQUIRED checks in
  `.github/rulesets/release-test.json` / `release-main.json` and re-run
  `scripts/apply_branch_rulesets.sh` so the branch protection actually enforces it. A 34-failure
  suite CI never runs is the blind spot that let this drift accumulate - and it bit us again this
  cycle (20.1 was invisible until this suite was revived). Verify: the workflow runs the new
  surfaces, the rulesets list them, and `pytest tests/api -q` -> 0 failed.

- [x] 23. **Bring the remaining never-run `tests/api` files back to green.** [L] DONE 2026-12-02 (working tree, uncommitted).
  All 7 sub-tasks cleared — the whole cluster went **~200 red → 195 passed / 3 skipped / 0 failed**
  (single process), on top of task 22's central fixture. Per sub-task:
  - **23.1 `test_cache_routes.py`** — the routes read `cache.get_stats()` (a dict) + `get_cursor_only()`;
    the tests stubbed `.data`/`.last_loaded` and a `get_status()` the route never calls. Added the
    missing `get_stats` returns. **28 passed.**
  - **23.2 `test_str_routes.py`** — same `get_cursor`→what`get_cursor_only` drift, plus the upload tests
    hit the (root-owned) real `uploads/` dir → `PermissionError` 500. Added a `get_cursor_only`
    side_effect + an autouse tmp `UPLOAD_FOLDER` fixture. **57 passed.**
  - **23.3 `test_str_invoice_routes_tenant.py`** — CLEARED by task 22 (naive `datetime.utcnow()`
    made every token "expired" on a non-UTC box).
  - **23.4 `test_signup_routes.py`** — patched the retired `services.signup_service.mysql.connector`;
    rewired onto a `signup_cursor` fixture that drives the real `DatabaseManager().transaction()` /
    `get_cursor_only()`. **20 passed.**
  - **23.5 `test_duplicate_api.py` + `test_tenant_admin_template_api_integration.py` +
    `test_tenant_admin_template_preview.py` + `test_template_management_api.py`** — patch targets
    moved: `app.DuplicateChecker`→`routes.duplicate_detection_routes.DuplicateChecker`, the
    `tenant_admin_routes.*` tenant seams→`auth.tenant_context.*`, and the template blueprints are
    `tenant_admin_templates_bp`/`_ai_bp` (not `tenant_admin_bp`). **13 + 23 + 7 + 30 passed.**
  - **23.6 `test_str_error_handling.py` + `test_str_limit_param.py`** — 23.6a added an autouse
    auth+DB fixture (bare app was 401-ing); 23.6b made the live-data limit test deterministic
    (opt-in `RUN_LIVE_STR_LIMIT_TEST=1` AND a reachable DB — a bare probe is order-dependent
    because importing `src.app` loads `.env`). **4 passed + 1 skipped.**
  - **23.7 `test_api_alignment.py` + `test_tenant_admin_storage.py`** — 23.7a renamed the
    live-server script out of `test_*.py` (`→ api_alignment.py`, so pytest no longer collects 0 →
    exit 5); 23.7b pinned the storage tests to the Google-Drive branch of
    `resolve_storage_provider` (they predate the S3 branch). **13 passed.**

  Verify: `cd backend && pytest tests/api -q` → 0 failed for these files (the residual whole-directory
  order-dependence is tracked under 22).

- [x] 24. **Flip `tests/api` + `tests/integration` into the REQUIRED gate.** [S] DONE 2026-12-02 (working tree + APPLIED to GitHub).
  Depends on **22 + 23** (both done). **Design nuance steering 43 already flagged:** a required
  status check must REPORT on a PR, and `full-test-suite.yml` is NIGHTLY — so its "report-only"
  steps can never be required. The steering's own remedy is a lean, PR-triggered **`pr-gate.yml`**,
  so that is what landed:
  - **NEW `.github/workflows/pr-gate.yml`** — `on: pull_request [main, test]` + `workflow_dispatch`;
    job **`Backend Gate`** = the four stdlib guards (`check_db_imports`, `check_raw_connection`,
    `check_projection_config_authorship`, `check_sam_config_crud`) + `pytest tests/api`.
    **Deliberately NOT `paths:`-filtered** (steering 43 says "path-scoped", but a filtered
    workflow that doesn't run leaves the required check "Expected" → blocks the PR; documented
    in-file). **Deliberately LEAN (~40 s):** `pytest tests/unit` was DROPPED on 2026-12-02
    (owner call) — including it made the gate run **~10 min**, i.e. as slow as the nightly FTS it
    is meant to complement rather than replace. A required check must be cheap enough to earn its
    place: this one blocks fast on architectural violations + backend route-contract breakage;
    `tests/unit`/`sam`/frontend stay the FTS's job (nightly on `main` + `workflow_dispatch --ref
    test` before a promote). The job name is unchanged, so **no ruleset re-apply was needed**.
  - **`.github/rulesets/release-main.json` + `release-test.json`** — added `{"context": "Backend
    Gate"}` to `required_status_checks` (the drift unit test uses a SUPERSET assert, so this is
    non-breaking) and refreshed both `_note`s.
  - **APPLIED** via the owner-run `scripts/apply_branch_rulesets.sh` (`gh` authed as PeterGeers):
    3 rulesets PUT + verified. Live `gh api …/rulesets/{28312126,28312125}` now lists `Backend
    Gate`; `python3 scripts/check_branch_rulesets.py --strict` → in sync.
  - **`tests/integration` stays REPORT-ONLY** inside the same job (`continue-on-error`): it is
    still red without a database and has NOT been swept, so flipping it required would block every
    PR. Follow-up: sweep it (like 23 did for `tests/api`), then drop `continue-on-error`.
  - **First CI run paid for itself** (2026-12-02): `pytest tests/api` had only ever been run
    LOCALLY, so two environment-dependent files had gone unnoticed — CI reported
    *2 failed, 1242 passed, 32 skipped, 4 errors*. `test_payout_api.py` (4 setup ERRORs) asserts
    against a REAL MySQL on `localhost:3306` with no guard; `test_both_endpoints.py` (2 FAILED)
    drives a live Flask server on `:5000` and asserts nothing. Both now self-skip via the
    established convention (steering 42): the payout file needs
    `RUN_LIVE_STR_PAYOUT_TEST=1` **and** a reachable DB (it MUTATES `bnb`), the endpoint script
    probes `:5000` with a 2s cap. Root cause of the miss: a dev box has both MySQL and the dev
    server up, CI has neither.
  Verify: `scripts/apply_branch_rulesets.sh --dry-run` renders `Backend Gate`; the live rulesets
  list it; `python scripts/check_branch_rulesets.py --strict` passes (all confirmed).
  ⚠️ **Ordering note:** the `pr-gate.yml` file must be merged to `test`/`main` for the check to
  run on later PRs; until then a PR whose merge-base lacks it would wait forever on `Backend Gate`.


## Notes

- **2026-12-02 — tasks 22–24 added from the sub-task 20.8 `tests/api` sweep.** 20.8 was
  re-scoped mid-flight: the whole-directory run changed the picture, so the sweep is recorded in
  `task-20.8-findings.md`, the fixable drift clusters were landed (one central `tests/api`
  conftest fixture + ~11 per-file fixes + the bounded `db_availability` guard), and the residual
  became three NEW top-level tasks — **22** (kill the process-global JWT-verifier pollution so a
  one-process `pytest tests/api -q` is honest), **23** (the remaining never-run `tests/api`
  files), and **24** (flip both surfaces into the required gate; depends on 22 + 23). The gate
  was deliberately left REPORT-ONLY rather than flipped red. Top-level checkboxes for 1–21 are
  unchanged, so `tasks.meta.json` parity ("meta 10, parity exact") still holds.
- **2026-12-01 — task 21's prose note was destroyed and rebuilt.** While splitting task 20
  into sub-tasks, a splice ran from "task 20" to the `## Notes` heading and swallowed the block
  between them (task 21). Its title, status and meta record survived (the checkbox and the
  `tasks.meta.json` entry are intact); the prose was rebuilt from the change itself — the code,
  its 13 tests and the lint/tsc results. Nothing about the task's outcome changed; only the
  wording is newer than the rest. Lesson recorded: a spec splice must assert the top-level
  task count before and after, never replace "header → next heading".
- **2026-12-01 — rollout-ordinal test names swept.** Nine test files + one committed results
  doc were renamed to domain names (`test_zzp_phase1/3/4/5/12_routes.py` ->
  `test_zzp_field_config/invoice_delivery/debtor/time_tracking/account_validation_routes.py`,
  `test_multitenant_phase5.py` -> `test_multitenant_isolation.py`,
  `test_phase12_ledger_and_booking.py` -> `test_zzp_ledger_and_booking.py`,
  `test_phase13_branding.py` -> `test_branding_renderer.py`,
  `applicationFormBuilderPhase3Matrix.test.tsx` -> `applicationFormBuilderMatrix.test.tsx`,
  and `PHASE1_INTEGRATION_TEST_RESULTS.md` -> `docs/archive/`). Verified behaviour-neutral: the eight affected backend suites are **24 failed / 194 passed both before and after** (same
  tests; the only delta is the intended `TestMultiTenantPhase5` -> `TestMultiTenantIsolation`
  rename) and the renamed frontend suite is green. Two stale cross-references to the old file
  names were found and fixed in `test_invoice_routes.py` / `test_tax_routes.py`. The rule is now
  written down in steering `34-backend-testing.md` -> "Test Naming": name by behaviour or
  module, never by rollout ordinal.

- This review is static/local only — it did NOT run CI or the test suite. Executing and triaging the
  Full Test Suite is the separate `prompt-test-suite-results.md` job.
- These tasks are the plan, NOT executed by this scan — the single exception is task 19 (scan tooling), which had to land so §2's result is reproducible; it is marked `[x]`.
- Raw scan outputs: `.agent-output/cq/` (git-ignored).
- `vulture` lives at `backend/.venv/bin/vulture` (pinned `vulture==2.16`); the bare `vulture` command in the old prompt failed under the root `.venv`. The prompt now calls `scripts/dead_code_scan.py`, which resolves the binary and scopes to source only (task 19).
- Heuristic counts must be re-verified before acting — `requirements.md` §3/§4/§8 record the
  refinement applied to each.
