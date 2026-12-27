# Implementation Plan: Code Quality Fixes 2026-12-01

## Overview

Prioritized improvement tasks from the 2026-12-01 local code-quality review (see
`requirements.md`). Effort: **S** <= 30 min / **M** <= 2 h / **L** > 2 h.

**Status:** Complete (2026-12-03, fourth pass) — **24 of 24** top-level tasks done — the original
**1, 2, 3, 6, 7, 8, 10, 11, 19, 21**, the continuation passes' **4, 5, 9, 12, 13, 15, 16, 17, 18 &
20**, the follow-on **22, 23 & 24**, and **14** — plus **8 of 8** sub-tasks (20.1–20.8). No task in
this file is left open.

Task 14 closed on 2026-12-03 by splitting its last two >800 files: backend
`scalability_routes.py` **852 → 528** (new `scalability_action_routes.py` 362 = the two POST
actions; `scalability_blueprint.py` 18 = the ONE shared blueprint) and `routes/str_routes.py`
**841 → 622** (new `routes/str_pricing_routes.py` 258 = the five `/api/pricing/*` endpoints;
`routes/str_blueprint.py` 18). Bodies moved byte-verbatim; the Flask URL map is IDENTICAL
before/after (22 `/api/str*` + `/api/pricing/*` + `/api/scalability/*` rules — same paths, methods
and endpoint names, diffed against a pristine worktree), and **no non-test source file is over 800
lines in any plane** (backend/SAM/frontend).
**All 8 splits are on `test`:** PR #301 merged on 2026-12-03 (squash `a7afbd08`) together with the
two route-module splits, and the post-merge sweep on `origin/test` finds **0** non-test source
files >800 in backend/src, sam and frontend/src. The promotion to `main` follows as a separate,
owner-run `test → main` merge (steering 43).
`tests/integration` is **535 passed / 0 failed / 65 skipped** and `tests/api` is **1287 passed /
36 skipped / 0 failed** (both re-run 2026-12-03 after the split), so the integration step is
BLOCKING (no `continue-on-error`) in `pr-gate.yml` (`Backend Gate`) and `full-test-suite.yml`.
`Backend Gate` is a required check on `test` (`release-test.json`) and also runs the offline
ruleset-drift check on every PR since 2026-12-03. On `main` (`release-main.json`) the required set
is the four security checks ONLY — `Backend Gate` and `Require source branch test` were
deliberately dropped on 2026-12-02 (`3ffa8f6f`: a PR-dispatch-lagged context coupled every
promotion); both still RUN on a promotion PR and a red one is a stop signal, but neither gates
the merge.
`tasks.meta.json` holds **24** execution records: **every `[x]` task now has one**. The five that
were missing (20, 22, 23, 24 and the task-14 close) were backfilled on 2026-12-03 from the
commits/PRs they landed as, with `chatSessionId: null` and a `source` string naming the evidence —
their original session ids are not recoverable, and inventing one would be worse than saying so.
“Done” means implemented AND verified; this cycle's work is **COMMITTED, pushed and MERGED into
`test`** (PR #290 → `1a77fcb7`, PR #296 → `7031434d`, PR #298 → `246905f0`, PR #299 → `823f7738`,
PR #301 → the task-14 form-render/change-op splits), and **#297 promoted `test → main`**
(`ffe475fc`, 2026-12-03).

Every task obeys the execution principles: reuse before rewrite (steering
`37-shared-building-blocks.md`); consolidate duplicates into ONE home and migrate every call site in
the same change; verify a symbol is dead before deleting; split large files along cohesion seams
with a stable public import surface and zero behavior change; keep raw store shape inside the
repository (steering `39`); and drag the paired tests along whenever observable behavior changes.

## Tasks

## High

- [x] 1. **Introduce a shared route-error decorator and migrate the top-3 offenders.** [L]
  DONE 2026-12-01 (committed — PR #290). `backend/src/routes/error_responses.py` exports `handle_route_errors` (the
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
  DONE 2026-12-01 (committed — PR #290). New `frontend/src/shared/fieldModel.ts` is the single home of the field model:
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
  DONE 2026-12-01 (committed — PR #290). Four NEW co-located suites, 47 tests, all green:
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

- [x] 4. **SAM: test the two untested high-risk handler modules.** [M]
  DONE 2026-12-02. `routes_table.py` turned out to be **declarative** (941 lines of frozen
  `RouteSpec` tuples — zero behaviour), so "the largest untested handler" was a line-count
  artefact: `coverage` already measured it at 100% module coverage. What was genuinely absent was
  a per-route CONTRACT test. Added one as a new class in the existing suite —
  `tests/test_analytics_set_routes.py` → `TestRouteTableGateMatrix` (5 tests, each looping over
  all 52 routes, no new file):
  - every route 401s an unauthenticated caller (self-service routes included — self-service
    removes the CAPABILITY check, never the token);
  - every route 403s a caller holding a VALID capability the route does not declare (the only
    capability-less routes are the self-service-only ones, asserted as such) — the negative half
    of the gate, so a declared-but-unenforced gate fails here;
  - a caller holding EXACTLY the declared capability set reaches dispatch with that route's OWN
    spec (patched `_dispatch`; captured order == `route_names()`) — the positive half;
  - every literal path is declared BEFORE its `{param}` sibling and resolves to itself
    (`PUT /members/config/fields` vs `PUT /members/config/{configId}`, …), so declaration-order
    shadowing cannot regress;
  - `schedule_gate` is exactly the five schedule CRUD routes, each `members:admin|write` any-of,
    no single capability, not self-service.
  `public_submission.py` was at 91%; all 5 missed lines were tolerance branches. Added
  `TestSubmissionSourcing` (7) + `TestPublicShapingHelpers` (4) to
  `tests/test_public_app_edge.py`: session_key / locale / consent forwarded verbatim; camelCase
  `sessionId` + `lang` tolerated; absent / blank / non-string session key → a fresh server-minted
  uuid4 hex; blank / non-string locale → `None`; non-mapping consent → `None` (never trusted);
  non-string keys ignored by the raw-shape guard; two dotted engine error keys collapsed onto ONE
  bare public key (first wins); and a SUCCESSFUL submit response carries no raw-shape key and no
  dotted key anywhere in its JSON tree (steering 39, write path — the read path was already
  pinned).
  Verified: `cd sam && pytest tests/test_analytics_set_routes.py tests/test_public_app_edge.py -q`
  → **177 passed, exit=0** (was 161: +5 +7 +4); `coverage report` on the two modules →
  **routes_table 100%, public_submission 100%** (was 100% / 91%); `ruff check` clean on both files.
  Corrected premise: `public_submission` was the "unauthenticated public intake" edge helper
  module, not the whole public handler — `public_app.py` is the entrypoint and its edge suite was
  already extensive.

- [x] 5. **Backend: cover the 8 route modules with no path-level test.** [M]
  DONE 2026-12-02 — premise partly stale, now fully covered. TWO of the named modules had
  already gained API suites since the scan: `tests/api/test_tenant_admin_details.py` (7 tests:
  401/403 on GET + PUT, happy path, 404, three 400s) and `tests/api/test_environment_routes.py`
  (4: bootstrapped resolved config, app-env fallback, secret fields omitted — the leak-free
  public surface — and 503 when unresolved). The SIX landing-page endpoint modules genuinely
  had no path-level test: grepping each `*_endpoints` module name under `backend/tests` returned
  nothing (only service/renderer/vocabulary unit tests exist).
  NEW `backend/tests/api/test_landing_page_admin_routes.py`, 43 tests, covers all six:
  - `TestLandingPageAdminAuthGuard` — parametrized over ALL 20 routes in the six modules
    (sysadmin / domain / draft / slug / branding / version): a token-less request is 401/403, so
    no route in the split module family is accidentally ungated;
  - one happy path per module through the REAL handler + `@cognito_required`/`@tenant_required`
    stack, asserting the `{success, data}` envelope and the EXACT service call: domains keyed by
    the resolved tenant, draft via the tenant slug, slug set with the TRIMMED value +
    `user_email`, branding param get/set with tenant scope, version list + publish (incl. the
    `_record_audit_event(action="publish")` write), sysadmin verification job;
  - the shared `error_response` envelope on a service failure, per module: 500 + generic message
    + `error_id`, with the internal exception text asserted ABSENT from the body (steering 30 /
    the CodeQL stack-trace class);
  - the input guards (missing domain, missing/blank slug, non-list `sections`, empty branding
    body) and the 404 for an absent version.
  `environment_routes` staying public is asserted by its own suite; this file keeps the same
  no-secret/no-exception-text guarantee for the landing-page responses.
  Verified: `cd backend && pytest tests/api/test_landing_page_admin_routes.py
  tests/api/test_tenant_admin_details.py tests/api/test_environment_routes.py -q` →
  **54 passed, exit=0** (new file alone: 43); `ruff check` + `ruff format --check` clean.

- [x] 6. **Finish the last critical file: `sam/members/handler/app.py` (1036).** [M]
  DONE 2026-12-01 (committed — PR #290). Requirements §1a — `handler/app.py` is now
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
  DONE 2026-12-01 (committed — PR #290). Requirements §4d. The call turned out NOT to be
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
  DONE 2026-12-01 (committed — PR #290). Requirements §3a D3/D4 — both pairs now have ONE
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

- [x] 9. **Backend: test the 14 untested medium-risk services.** [L]
  DONE 2026-12-02 — all 14 modules covered by SIX new co-located suites (**129 tests**), each
  asserting branch decisions rather than smoke imports, and the money/cache facets called out by
  the task are the centre of each file:
  - `tests/unit/test_media_asset_lifecycle_mixin.py` (30) — lifecycle / reconcile / helpers /
    import_ops / store_register: the retention windows (landing-pages uses 7 days for
    web/document vs 30 for image/video; a missing tenant parameter falls back to the 30-day
    guard so a NULL interval can never freeze deletion), retention settings source reporting +
    validation (allowlist, positive-only, int coercion), dashboard totals/storage bytes/NULL
    DATEDIFF → 0, the reconciliation report math (consistent = registry − missing, ISO-8601
    timestamp) + phase composition + the 5-event SSE sequence, attach/detach flipping
    ACTIVE↔ORPHAN (incl. IntegrityError idempotency and the "reference not found" path), the
    zero-byte `.folder` marker filter + ClientError swallow, the 10-minute presigned-URL safety
    margin, and the non-blocking duplicate check.
  - `tests/unit/test_zzp_trip_calculation_service.py` (18) — the ZZP money code: tax_deduction =
    zakelijk_km × rate rounded to CENTS (€23,00 / €23,23 / tenant rate 0,19), miles→km BEFORE
    the money math, the pinned total-vs-parts rounding rule, business vehicles get no deduction,
    the 400/500 km bijtelling thresholds (+ tenant overrides), remaining_km never negative, and
    the MODULE_REGISTRY fallback for categories/purposes.
  - `tests/unit/test_mutaties_cache_modules.py` (27) — models/loader/queries: `TenantCacheEntry`
    has an INDEPENDENT `years_loaded` set (a shared default would leak years across tenants),
    years-to-load = open years + the last closed year (and the current-year fallbacks + the
    DB-error → empty-set path), refresh keeps the previous entry on failure and converts the
    date column, on-demand loading APPENDS a year without replacing the cached rows, legacy
    per-tenant distribution, and the Aangifte-IB aggregation: balance-sheet rows cumulate across
    years while P&L rows count for the TARGET year only, AFTER the user-tenant filter, with
    `start_year` narrowing the cumulation window.
  - `tests/unit/test_xlsx_render_helpers.py` (30) — only the `Amount` column gets the money
    number format (header detection, blank cell untouched, identifier column untouched), the
    bold/bordered header + autofilter, S3-key vs Drive-URL classification, the download log's
    failure/folder-search sections (+ absent when clean), S3 download writes/skips, Drive file-id
    extraction from all four URL shapes, folder-URL delegation, provider routing (s3_shared →
    None), and `export_files` counts only successful downloads while logging the failures.
  - `tests/unit/test_template_pdf_renderer.py` (14) — placeholder invoice money consistency
    (nett = gross − tourist tax − channel fee), placeholder labelling, and
    `generate_default_field_mappings`: currency/date/number inference from the placeholder NAME,
    the round transform only on currency, static company fields, `table_rows` as a calculation,
    nl/en locale, the STR conditionals, and the defensive fallback for unparseable content.
  - `tests/unit/test_scalability_workers.py` (14) — batch order + per-item failure isolation
    (None placeholder), the per-pool counters (io/cpu/batch) and avg-time, a failing task
    propagating without being counted, pool/queue stats shape, the CPU/memory/process alert
    thresholds + 100-alert cap, and the metrics summary math (avg/max/min + recent-only alerts).
  Deviation from "extend a sibling": the media-asset sibling (`test_media_asset_service.py`) is
  already **7,739 lines**, so adding to it would worsen the file-length debt this spec exists to
  reduce; the new file is a focused suite for the mixin MODULES (the sibling drives the facade).
  Verified: each file green individually (`30 / 18 / 27 / 54 / 13 …`), and — per steering rule 7
  added in task 17 — the moved media-asset code is also exercised by the parent suite
  (**19 references** there; `test_media_asset_service.py` + the new file → **368 passed**);
  `ruff check` + `ruff format --check` clean on all new files.

- [x] 10. **Split the three near-critical frontend files.** [L]
  DONE 2026-12-01 (committed — PR #290): all three files are split behind stable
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
  ACCEPTED RESIDUAL (closed 2026-12-03) - the two component orchestrators. BOTH are already
  decomposed INTO sub-components
  (`ApplicationFormPreview`, `PublishSection`, `ApplicationReadinessPanel`, `LookAndFeelEditor`;
  `MemberPivotToolbar` / `MemberPivotModals` / `MemberPivotResultActions` /
  `useMemberPivotExport` / `useMemberSetLibrary`), so what remains is the STATEFUL ORCHESTRATION:
  - `TenantAdmin/MembersConfig/ApplicationFormBuilder.tsx` (938 before this task, **763** now): one
    `React.FC` from :133 to :937 of the original
    (~24 `useState`s - overlay / baseline / modalFieldKey / lookAndFeel / slug / prefix / publish
    flags - plus the save / publish / slug handlers and 4 early-return branches). The safe split is
    HOOK extraction (`useApplicationFormDraft` for the overlay + baseline + field-modal cluster,
    `useApplicationPublish` for slug/prefix/publish + `savedSincePublish`), NOT JSX extraction: the
    markup is already componentised, and 8 paired suites (`ApplicationFormBuilder.test`,
    `*.overlaySeed.bug`, `*.overlaySeed.preservation`, `*.slugLifecycle.bug`, `*.staleEditor.bug`,
    `*.axe`, `applicationFormBuilderPhase3Matrix`) pin the current behaviour, so the move must keep
    every hook's identity + ordering identical.
  - `components/members/analytics/MemberPivotViews.tsx` (843 before this task, **797** now): the
    JSX tree was only :702-843 of the original, so
    :124-701 is hooks/handlers - again a hook extraction (pivot-run / selection / export clusters),
    guarded by `MemberPivotViews.test.tsx` and `MemberAnalyticsPage.test.tsx`.
  VERDICT (2026-12-03): both now measure **763** (`ApplicationFormBuilder.tsx`) and **797**
  (`MemberPivotViews.tsx`) — UNDER the >800 trigger task 14 uses — and both are already
  componentised, so this is an ACCEPTED RESIDUAL recorded for a future pass: each move needs a
  focused pass (verbatim hook relocation + full re-verification), not a tail-end-of-edit
  extraction. It does NOT hold this spec open; the task is closed.

- [x] 11. **Split the three backend 900+ files.** [L]
  DONE 2026-12-01 (committed — PR #290). Requirements 1b. All three are now WELL under the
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

- [x] 12. **Finish the tenant-admin `any` concentration (58 sites).** [M]
  DONE 2026-12-02 — the concentration was ALREADY down to 10 by the time this pass ran (task
  10/11's work plus earlier sweeps shrank it; the plan's 58 was the scan snapshot), so this
  finished the tail: **`components/TenantAdmin/**` production `any` is now 0** and repo-wide
  production `any` is **38** (from 48 measured at the start of this pass; the scan's 96 baseline),
  i.e. comfortably under the ≤ 45 target. Per-site fixes, all behavior-neutral:
  - `ParameterManagement.tsx` — `useState<any>` → `useState<unknown>` for the loaded default
    value (every read already narrows: `typeof === 'object'` / `String(x ?? '')`); the dynamic
    column cell `(p as any)[col]` → a typed string-keyed read cast to `React.ReactNode` (column
    keys come from the table config, so a per-column type does not exist — the cast is to the
    renderable type, not the escape hatch); both `AlertDialog leastDestructiveRef` refs →
    `React.RefObject<HTMLElement>` (Chakra's actual prop type; the React 19 `RefObject<T|null>`
    mismatch is real, but `any` was hiding it); one pre-existing unused `catch (e: unknown)` →
    optional catch binding.
  - `TaxRateManagement.tsx` — three `catch (e: any)` → untyped `catch` + the repo's
    `e instanceof Error ? e.message : String(e)` idiom; the `AlertDialog` ref cast as above.
  - `LandingPage/BlockConfigurator.tsx` — the `renderFieldsForType(..., t: any)` parameter is now
    `TranslateFn = ReturnType<typeof useTypedTranslation>['t']` (react-i18next's `TFunction`),
    derived from the hook rather than importing i18next directly.
  - `AccountModal.tsx` — `(saveData as any).parameters = …` → `saveData.parameters = …`:
    `AccountFormData` ALREADY declares `parameters?: string | null`, so the assertion was
    unnecessary and hid a real type; two unused `catch (error)` → optional catch binding.
  Verified: `grep -rn ': any\b\|as any\b\|<any>' src/components/TenantAdmin` (production, tests
  excluded) → **0**; the same grep across `src` (mocks/setup/`*.d.ts`/tests excluded) → **38**;
  `npx tsc --noEmit` → **68 errors, the documented pre-existing baseline, NONE in a touched
  file**; `npx eslint` on the four files → **clean**; `npx vitest run` on
  `ParameterManagement.test` + `ParameterManagement.property.test` + `TaxRateManagement.test` →
  **3 files / 51 tests passed**.

- [x] 13. **Mobile: fix the fixed-pixel sites and audit the primary flows.** [M] DONE
  2026-12-02 — the four genuine fixed-DIMENSION sites in the three primary flows are now
  responsive, the touch-target gap is closed GLOBALLY (see below), and the intentional
  fixed-size graphics are recorded so the count stops being ambiguous (**4 exemptions, was 0**).
  - `components/members/overview/MembersStatsStrip.tsx` — the stat card's `minW="140px"` became
    `flex="1 1 140px" minW={0}`: a 140px BASIS with no minimum, so the strip wraps/shrinks to a
    320px viewport instead of forcing horizontal overflow, and desktop keeps the same card shape.
  - `components/members/analytics/MemberOverviewStats.tsx` — same `minW="140px"` → the same
    basis flex (both files carried the identical card rule, fixed identically).
  - `pages/public/blocks/GalleryBlock.tsx` (carousel) — fixed `h="400px"` on the image →
    `h={{ base: '240px', sm: '320px', md: '400px' }}`.
  - `pages/public/blocks/TestimonialsBlock.tsx` (carousel) — `minW="300px" maxW="400px"` →
    `{base: '85%', md: …}` so a 360px phone shows the card within the viewport; the surrounding
    `Flex` already scrolls horizontally (`overflowX="auto"` + snap).
  - `// mobile-exempt:` markers added (file-level, one line + reason) to the four fixed-px sites
    that are NOT layout dimensions and render identically down to 320px: the 12px decorative
    bullet (`pages/public/blocks/AboutBlock.tsx`), the 10px webkit scrollbar rail
    (`components/common/LazySelect.tsx`), the 56px gallery thumbnails
    (`TenantAdmin/LandingPage/GalleryItemEditor.tsx`) and the 20px colour swatches / 110px preset
    cards (`TenantAdmin/LandingPage/ThemeSelector.tsx`).
  Audit findings on the three primary flows (member analytics, TenantAdmin members config, public
  application form):
  - **No table overflows:** every `<Table` in the three flows sits under `TableContainer` /
    `overflowX` (members 2/2, MembersConfig 10 tables / 15 container-or-overflow references,
    public blocks 3/3) — the prior cycle's fix still holds.
  - **No hover-ONLY affordance:** all 17 `_hover` sites in members + MembersConfig are visual
    feedback on Buttons/rows that carry an `onClick` (verified by reading each site) — a tap
    equivalent exists everywhere.
  - **Touch targets: closed GLOBALLY, not per-file.** The `size="xs"` controls (Chakra ≈24px) in
    these flows are now covered by a MOBILE-ONLY theme rule in `src/theme.js` global styles:
    `@media (max-width: 48em)` gives `button / [role=button] / a[role=button] /
    [type=checkbox] / [type=radio]` a **44×44px minimum** and `input / select / textarea` a
    44px minimum height (width is deliberately not forced on text fields). Desktop keeps the
    compact sizing because the rule is breakpoint-scoped. A per-file edit of 30 call sites was
    rejected: it would miss every control added later, and the theme is the one home for an
    app-wide interaction standard. Pinned by `src/theme.mobile.test.ts` (3 tests: the
    interactive rule, the field rule, and the "no unconditional sizing" guard).
  - **Note:** the public blocks (`AboutBlock` / `GalleryBlock` / `TestimonialsBlock`) have NO
    test file at all (`grep` for PublicLandingPage / public/blocks in `*.test.tsx` → 0), so their
    responsive changes are covered only by typecheck + lint + the rendered-page suite that
    consumes them; that gap is recorded here for the next cycle's missing-tests pass.
  Verified: `npx eslint` on the 8 touched files → **0 errors** (two pre-existing import-order
  warnings in `MemberOverviewStats` auto-fixed on the file already being edited);
  `npx vitest run src/theme.mobile.test.ts` → **3 passed**; the members/public suites
  (`MemberOverviewStats.test`, `memberAnalyticsPerf.test`, `src/pages/public`) →
  **3 files / 22 tests passed**; `npx tsc --noEmit` → the 68-error baseline. The manual
  narrow-viewport pass itself is an ACCEPTED OWNER STEP (no browser here; it does not hold the
  task or this spec open); the rule it would check is now pinned by the theme test.


## Low

- [x] 14. **Re-scope the opportunistic 500-1000 split task (was last cycle's task 15, never started).** [L] DONE —
  The re-scope rule is in the scan prompt (task 16 records **files > 800** and
  the mass in the >500 band, per plane), and **8 of the 8 >800 files are split** — all with
  zero behaviour change and their paired suites green (2 landed with PR #296, the other 2 with
  the task-14 follow-up PRs #298/#299, all squash-merged into `test`; 2 more in PR #301; the last 2
  in the 2026-12-03 closing pass below):
  - `backend/src/services/media_asset/lifecycle.py` **852 → 491**, via TWO new cohesive mixins on
    the SAME `MediaAssetService` (so every `self.db` / `self.ps` / `_delete_raw` seam and the
    composed public surface are unchanged): `unregistered_ops.py` (176: the
    `get_unregistered_objects` scan + `delete_unregistered_objects`, incl. the
    registered-key/tenant-prefix safety guards) and `duplicates.py` (222: `get_duplicate_groups`
    + `merge_duplicates`, incl. the reference re-home, the tolerated S3-delete failure and the
    forced ACTIVE flip). The moved bodies are byte-verbatim; the class docstring lists the new
    mixins. Verified: `test_media_asset_service.py` + `test_media_asset_lifecycle_mixin.py` →
    **368 passed** (the parent suite has 19 references to the moved methods, so steering rule 7
    holds), `ruff check` + `ruff format --check` clean.
  - `sam/members/handler/routes_table.py` **941 → 25**, split into three cohesion slices
    (`routes_table_admin.py` 291 / `routes_table_analytics.py` 565 /
    `routes_table_member.py` 124) that the facade concatenates **in ORIGINAL declaration order**
    (`_ADMIN + _ANALYTICS + _MEMBER`) — order is the routing contract (literal-before-placeholder),
    so this is a position-preserving split, not a regroup. `ROUTES` stays the single import
    surface and the import-time duplicate/gate check in `routes.py` still runs over the union.
    Verified: `sam && pytest tests/test_members_routes.py tests/test_analytics_set_routes.py -q`
    → **all green** (the 52-route count, the per-route gate matrix and the literal-ordering test
    are exactly the guards this split could break); `ruff check` clean on all four files.
  - `sam/members/domain/attribute_catalog.py` **817 → 661**, via one cohesive extraction:
  `attribute_catalog_labels.py` (192) now owns the whole i18n LABEL rule — the convention name
  (`LABEL_CONVENTION`), the missing-locale fallback tail (`LABEL_FALLBACK_ORDER`), the
  shipped-label resource-key scheme (`LabelKeyScheme` + `LABEL_KEY_SCHEME`) and the pure
  resolve-with-precedence merge (`_nonblank` + `resolve_label`). One concern, no I/O, no
  DynamoDB/boto3, no tenant branches — it loads beside the registries like the rest of the
  domain layer. `attribute_catalog.py` imports the public names straight back, so its
  `__all__` (what the serializer, authoring UI and drift tests import) is byte-identical, and
  `AttributeCatalog.label_key_scheme: LabelKeyScheme | None` keeps its type. Verified:
  `sam && pytest tests/test_attribute_catalog.py -q` → **100 passed**, the full SAM plane →
  green, `ruff check` + `ruff format --check` clean on both files.
  - `sam/members/domain/application_publish.py` **819 → 571**, via one cohesion slice:
  `application_publish_contracts.py` (299) now holds the pipeline's PORTS (the seven
  ``Protocol`` seams: slug reader, public-prefix reader, slug-marker claimer, artifact writer,
  publish-state writer, public field-config reader, look-and-feel reader) and its ERROR
  hierarchy (``PublishNotReadyReason`` / ``PublishNotReady`` / ``PublishSlugRejected`` /
  ``PublishSlugConflict`` / ``PublishPipelineNotWired``). Contract vs orchestration is the
  seam: nothing moved was reworded, and ``application_publish.py`` imports every name straight
  back, so its ``__all__`` — what ``handler/app.py``, ``handler/error_mapping.py``,
  ``_dispatch_services`` and the parity/test harnesses import — is unchanged.
  Verified: full SAM plane → **green** (`cd sam && pytest tests -q`), `ruff check` clean and
  `ruff format --check` unchanged on both files.
  - `sam/members/domain/application_form_render.py` **957 → 628**, by extracting the embedded submit
    script: `application_form_submit_script.py` (349) owns `SUBMIT_SCRIPT`, the 300-line vanilla-JS
    asset the published page runs. It was a STATIC string constant (no config-origin value is ever
    interpolated into it — that IS its XSS guarantee), so it is an asset, not renderer logic; the
    renderer imports it as `_SUBMIT_SCRIPT`, so its own surface and every call site are unchanged.
    Verified: the constant is **byte-identical** to the original, the renderer's suites are green
    (79 tests across `test_application_form_render`, `test_page_shell_parity` and the three
    `test_published_form_*` preservation suites) and `ruff check` + `ruff format` are clean.
  - `sam/members/repository/projection_config_write_repository.py` **828 → 693** — the split that
    needed care, because that module is an import HUB (~30 sites import its verbs/errors):
    `projection_change_op_contracts.py` (66) now owns the two op verbs (`SET` / `REMOVE`) and the
    three caller-safe errors (`ChangeOpError` / `StaleVersionError` / `TruncationTripwireError`),
    and `projection_change_op_paths.py` (133) owns the pure path helpers
    (`reject_overlapping_paths` / `bucket_entry_count` / `project_bucket` — the ones that RAISE
    `ChangeOpError`, which is exactly why the contract module sits one layer below them, not beside
    the repository). The repository imports all five public names straight back, so
    `from sam.members.repository.projection_config_write_repository import StaleVersionError, SET,
    REMOVE` keeps working at every one of those sites, and it aliases the helpers back to their
    original private names so no call site moved. Verified: the repository's guard suites are green
    (`test_projection_config_write_repository`, `test_config_write_repository_apply_ops`,
    `test_scope_equivalence_props`, `e2e/test_truncation_tripwire`,
    `e2e/test_change_op_mechanics_e2e`, `e2e/test_concurrency_stale_writer_e2e`,
    `test_config_fields_change_op_dispatch`, `test_scope_e2e`) and the FULL SAM plane is green;
    `ruff check` + `ruff format` clean on all three files.
  REMAINING >800 — **NONE**. This line used to name two backend route modules that each needed
  a focused pass; both were split on 2026-12-03 (see the closing record below):
  `scalability_routes.py` 852 → **528**, `routes/str_routes.py` 841 → **622**. Frontend: **0**
  (the last >800 file, `MemberPivotViews.tsx`, sits at 797 after task 10).
  Re-scope honoured: no task was opened for a file tasks 10/11 already cover.
  **What the 2 that remained needed (probed 2026-12-02; SUPERSEDED by the 2026-12-03
  closing record below, kept so the correction stays visible):**
  `scalability_routes.py` has **NO dedicated route test at all** (only pooling unit tests), so the
  split must be preceded by SysAdmin route tests for its 7 endpoints — that is the real work, and
  it also closes a coverage hole. `str_routes.py` holds 13 handlers on ONE blueprint; its pricing
  cluster (5 endpoints) is the clean seam, but it must **self-register on the existing `str_bp`**
  rather than become a second blueprint, because `tests/api` builds the app from `create_app` and
  never registers `str_bp` per-test (a second blueprint would silently lose routes there).
  DONE 2026-12-03 (closing pass) — the last two files are split and the task is CLOSED.
  - `backend/src/scalability_routes.py` **852 → 528**: the two POST actions (`/load-test`,
    `/optimize`) moved byte-verbatim to `scalability_action_routes.py` (362); the seven GET
    monitoring reads + `scalability_manager` / `set_scalability_manager` stay in the facade.
    `scalability_blueprint.py` (18) holds the ONE `scalability` blueprint both slices decorate,
    so `app.py`'s `from scalability_routes import scalability_bp` and its single
    `register_blueprint` call are unchanged.
  - `backend/src/routes/str_routes.py` **841 → 622**: the five `/api/pricing/*` handlers moved
    byte-verbatim to `routes/str_pricing_routes.py` (258); `routes/str_blueprint.py` (18) holds
    the ONE `str` blueprint, so the slice SELF-REGISTERS on the existing `str_bp` exactly as the
    probe above prescribed (no second blueprint, no per-test registration) and the re-export
    `from routes.str_routes import str_bp` in `app.py` still resolves.
  - Prerequisite CORRECTED: the probe note above is stale — `scalability_routes.py` has **9**
    endpoints (not 7) and `backend/tests/api/test_scalability_routes.py` (731 lines, **32 tests**)
    already covers all nine (401/403, manager-absent 503, metrics, error paths) and was green
    before the split (32 passed in 2.3s), so no new route tests were needed.
  - Verified: the Flask URL map is BYTE-IDENTICAL to HEAD (dumped from both trees and diffed —
    22 `/api/str*` + `/api/pricing/*` + `/api/scalability/*` rules: same paths, methods and
    endpoint names); `pytest tests/api` → **1287 passed / 36 skipped / 0 failed in 24s**; the two
    paired files alone → **89 passed** (`test_str_routes` 57 + `test_scalability_routes` 32). The
    only test edits were mock-seam re-points — 7 decorators in the scalability file
    (`scalability_action_routes.*`), 9 in the str file (`routes.str_pricing_routes.*`) — because a
    patch must name the module whose global the handler actually reads.
    `ruff check src/` + `ruff format --check src/` → **361 files clean**; `check_db_imports` /
    `check_raw_connection` → OK; `scripts/dead_code_scan.py` → **TOTAL: 0**; and no non-test file
    exceeds 800 lines in backend / SAM / frontend.

- [x] 15. **Verify and resolve the `chakraMock.tsx` orphan.** [S]
  DONE 2026-12-02 — genuinely unreferenced, DELETED. Verified first, as the task required:
  `grep -rn 'chakraMock'` over `frontend/`, `.github/` and `.kiro/` (all `*.ts/tsx/js/json/md`)
  returned nothing; `frontend/vite.config.ts` aliases `@chakra-ui/react` to
  `src/__mocks__/chakra-ui-react.tsx` (and `@chakra-ui/icons` to
  `src/__mocks__/chakra-ui-icons.tsx`) — NOT to this file — and every `vi.mock('@chakra-ui/react')`
  in the TemplateManagement suites goes through that alias, never a local import. So it could not
  be exercised by anything: it was a stale earlier attempt at the mock the shared `__mocks__`
  files now own. Deleted rather than commented out (steering: prefer deletion).

- [x] 16. **Make the scan prompt measure the mid-band (so next cycle tracks real reduction).** [S]
  DONE 2026-12-02 — `.kiro/specs/code-quality-maintenance/prompts/prompt-code-quality.md`
  dimension 1 now records, **per plane and in total**: files 500–1000, files > 1000 (critical),
  **files > 800 lines** (the mid-band trigger task 14 uses), and **total lines inside > 500-line
  files** (the mass, not just the count — so a cycle cannot look like progress by shaving the
  headline number while the mid-band grows). The `requirements.md` findings bullet carries the
  same four numbers split by plane. Next run's requirements.md will report both new metrics.

- [x] 17. **Add the split-child coverage rule to the testing steering.** [S]
  DONE 2026-12-02 — the rule is now stated in BOTH steering files and cites this spec:
  `.kiro/steering/34-backend-testing.md` → new subsection **"Split-child coverage
  (test-exempt-via-parent)"** (importing is not covering; a split drags its tests along when it
  creates a new reachable path; verify with coverage, not grep; a child below that bar is a
  finding, not an exemption), and `.kiro/steering/35-sam-module-architecture-sam.md` →
  non-negotiable **rule 7** (same rule, SAM-plane wording: a `_`-private child / mixin / extracted
  service must be exercised by the parent's suite). Both cite
  `code-quality-fixes-2026-12-01` task 17 and the 17 → 44 missing-test rise that motivated it.

- [x] 18. **Adopt a LIKE-pattern helper for the 8 SQL f-string fragments.** [S]
  DONE 2026-12-02 — `dialect_helpers.MySQLDialect` now owns **`like_prefix(value)`** and
  **`like_contains(value)`** (documented: the wildcard is added to the VALUE so it stays a BOUND
  parameter; deliberate non-escaping of `%`/`_` preserves today's behaviour — consolidation, not a
  semantic change). All 8 inline prefix builders migrated in the same change:
  `report_generators/financial_report_generator.py` 3, `xlsx_export.py` 3 and
  `transaction_logic.py` 2 (`get_last_transactions` params, both the administration and the bare
  branch). **Premise correction:** the plan named `services/year_end_journal_entries.py:337,379`,
  but that module has no LIKE clause at all; the remaining two of the "8" were in
  `transaction_logic.py`. `like_contains` was added in the same home for the 7 remaining
  `f"%{value}%"` sites; those call sites are NOT migrated here (they are routed through their own
  suites and were outside task 18's measured scope) — recorded as residue for the next cycle.
  Verified: `grep -rn 'f"{administration}%"' backend/src` → **0**;
  `grep -rn 'f"{transaction_number}%"' backend/src` → **0**;
  `pytest tests/unit/test_dialect_helpers.py tests/unit/test_transaction_logic.py -q` →
  **61 passed** (with 5 new helper tests incl. 2 hypothesis properties);
  `pytest tests/unit/test_financial_report_generator.py tests/unit/test_xlsx_export.py -q` →
  **26 passed**; the two aangifte-xlsx API suites → **10 passed**; `ruff check` + `ruff format
  --check` clean on all five touched files (the test file's pre-existing import-order/unused-import
  findings were auto-fixed by the same run).

- [x] 19. **Make the dead-code dimension reproducible (vulture pin + scan wrapper).** [S] — scan tooling, Low. LANDED 2026-12-01 with this spec (committed — PR #290).
  Done: `vulture==2.16` pinned in `backend/requirements-test.txt` (beside the ruff pin) and in the install lines of `backend-code-quality.yml` + `full-test-suite.yml`; `scripts/dead_code_scan.py` added (resolves `backend/.venv` -> root `.venv` -> PATH, source-only scope, drops `sam/tests` + `*/.aws-sam/*`, `--include-tests` for the noisy view, exit 0/1/2); `backend/tests/unit/test_dead_code_scan.py` (12 tests); prompt §2 calls the wrapper instead of a bare `vulture`.
  Verified 2026-12-01: `python3 scripts/dead_code_scan.py` -> `TOTAL: 0`, exit 0; `--include-tests` -> 341 hits (all test/build noise); `cd backend && pytest tests/unit/test_dead_code_scan.py -q` -> 12 passed; `ruff check` + `ruff format --check` clean on the two new files.

- [x] 20. **Bring the never-run test surfaces back to green and gate them.** [L]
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
  | 20.8 | Gate: put these surfaces into the nightly required checks | - | DONE (blocking; PR #298) |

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

- [x] 20.8 **Put these surfaces into the nightly gate (the whole point of the task).** [M] DONE
  2026-12-02 (third pass — the integration isolation pass this task was waiting for). The
  directory is now **535 passed / 0 failed / 65 skipped in ~33 s** in one process (was 483 passed /
  52 failed / 65 skipped) and **the gate is BLOCKING**: `continue-on-error` is deleted from both
  `pr-gate.yml` (`Backend integration tests`) and `full-test-suite.yml` (`Run API test suite` /
  `Run integration test suite`). No ruleset re-apply was needed — the job/step names did not change,
  and the nightly steps are deliberately NOT ruleset-required (a nightly-only check would park every
  PR at "Expected — Waiting"). `tests/api` was already green (1287 passed / 36 skipped).
  The two buckets closed as follows.
  **The 22 genuinely red — fixed at the right layer, not by relaxing the assertions:**
  - `test_migration_integration` 7 — **PRODUCTION bug**: `scripts/database/migrate_opening_balances.py`
    still called the REMOVED `DatabaseManager.get_connection()`, so every `migrate()` returned False
    (the tests' `assert success is True` was correct). Converted all 7 sites: 6 reads →
    `get_cursor_only(dictionary=True)`, 1 write → `transaction()`, with the interim-account lookup
    hoisted OUT of the write transaction so only one connection is ever in flight.
  - `test_zzp_cross_requirement_flows` 6 — **seam drift**: `_mock_db_in_routes` patched
    `routes.zzp_routes.DatabaseManager` while the validator now constructs it in
    `routes.zzp_debtor_routes`, so the fixture opened a REAL connection and every account was
    "not flagged". The helper now patches the owning module (one shared mock), and the 4
    `patch.object(service, '_update_status')` sites follow the delegation split →
    `service._delivery._update_status`.
  - `test_duplicate_system_comprehensive` 3 + `test_duplicate_integration_e2e` 2 —
    **PRODUCTION bug**: `InternalError("Unread result found")` surfaced as
    `component_initialization_failed`. `MySQLCursor.close()` calls `handle_unread_result()`, which
    RAISES when a statement was executed but its rows were never fetched — exactly the
    `SELECT 1` connectivity probe in `pdf_decision_helpers.initialize_duplicate_components`. Added
    `_drain_pending_results()` (`backend/src/database.py`) and drain BEFORE `cursor.close()` on both
    lifecycle paths (scalability + legacy), which also stops a dirty connection being returned to
    the pool (the same error then reappeared on the NEXT borrower).
  - `test_str_airbnb_multi_file_integration` 1 — **PRODUCTION gap**: the module's docstring promises
    "Dutch column name mapping", but no mapping existed, so legacy exports
    (`Naam van de gast`, `# nachten`, `Inkomsten`, `Gereserveerd`) parsed to a blank guest name and
    zero gross. Added `LEGACY_COLUMN_ALIASES` + `normalize_legacy_columns()`, applied right after the
    BOM/whitespace column strip (canonical names always win).
  - `test_str_multi_file_integration` 2 — the guest-name fix above, plus **fixture drift**: the test
    uploaded an `.xlsx` for `platform='direct'`, a format the route explicitly rejects
    ("Excel files (.xls/.xlsx) are no longer accepted") and `str_direct_parser` cannot read. Rewritten
    to the real Guesty contract: the 13 `REQUIRED_COLUMNS`, `STATUS='confirmed'`,
    `TOTAL PAYOUT > 0`, `NUMBER OF NIGHTS > 0`, `YYYY-MM-DD` dates.
  - `test_aangifte_ib_generator_integration` 1 — **outdated expectation**: RESULTAAT sums P&L rows
    only (`VW='Y'`), by design; the fixture carried no `VW`, so the total was 0 and the row was
    filtered → `StopIteration`. Fixture now sets `VW` and asserts the P&L-only total (-5000).
  **The ~30 order-dependent — NOT DB write pollution (the earlier suspicion):** it was a **cached
  JWT verifier**. Collecting the suite imports `src.app` somewhere, whose module-level
  `load_dotenv()` puts a REAL `COGNITO_POOL_KEYS` / `COGNITO_*` set in `os.environ` for the REST OF
  THE PROCESS; verification then switches ON, and every tenant suite that mints a `test-secret` or
  unsigned token 401s ("Token failed verification; no tenants granted: InvalidTokenError") — which
  is why each file passed ALONE (nothing had imported `src.app` yet) and failed in the directory run.
  Fixed with an autouse `_no_ambient_cognito_verification` fixture in
  `backend/tests/integration/conftest.py` that pins `_get_jwt_verifier` → None and
  `_jwt_verification_required` → False and drops `COGNITO_POOL_KEYS` — the same remedy `tests/api`
  already had (task 22). A test that genuinely wants verification patches it back (autouse runs
  first); the S3/S4 token-contract suites build a `JWTVerifier` explicitly and keep full coverage.
  Also fixed in this pass (it was the only red in the CI unit job): 2 stale tests in
  `backend/tests/unit/test_branch_ruleset_drift.py` still asserted `Require source branch test` was
  a REQUIRED check on `main`, but commit `3ffa8f6f` deliberately dropped it (with `Backend Gate`) to
  decouple promotions from PR-dispatch lag. The test, `43-cicd-deploys.md` (both tables) and
  `main-source-guard.yml`'s header now state ONE story: the guard still runs and fails loudly for a
  non-`test` head, but it is advisory, not a required check.
  Verify: `cd backend && DB_HOST=127.0.0.1 … pytest tests/integration -q` → **535 passed / 65
  skipped / 0 failed in 33 s, exit 0**; `pytest tests/api -q` → 1287 passed / 36 skipped;
  `ruff check src/` → All checks passed; `check_db_imports` + `check_raw_connection` → OK.
  **Landed as PR #298 → `test` (squash `246905f0`)**, and flipping the step to blocking exposed a
  second, real gap that report-only mode had hidden (fixed in the same PR): the gate runs on a
  runner with NO MySQL service, and 7 integration files opened a real connection without the
  documented guard → 10 failed + 8 errors instead of skipping. Added the bounded
  `database_available()` guard to `test_migration_integration`,
  `test_str_invoice_tenant_filtering`, `test_duplicate_system_comprehensive`,
  `test_duplicate_integration_e2e`, `test_template_management_integration`,
  `test_invoice_upload_tenant` and `test_tenant_filtering_performance` (that last one also
  swallowed the DB error and fabricated tenants, so it MUST skip without a DB). Result:
  **no DB → 445 passed / 64 skipped / 0 failed, exit 0**; with DB → unchanged 535/0. The same PR
  also rewired `tests/unit/test_opening_balance_migrator.py` to the migrator's current
  context-managed seams (`get_cursor_only` + `transaction`, MagicMock because a plain Mock's
  return_value cannot be a context manager) and made `test_s3_system_of_record_scope` ignore the
  GENERATED `.aws-sam/` build copies (it was red on a dev box, green in CI).
  History of the earlier passes (kept because the fixes are load-bearing):
  **2026-12-02 second pass** — made the directory RUNNABLE at all: `test_scalability_10x.py` (a real
  HTTP server plus a 10-MINUTE load scenario) became opt-in via `RUN_SCALABILITY_LOAD_TEST=1`; four
  standalone scripts stopped matching `test_*.py` (killing the exit-5 "no tests collected" noise);
  the live-Google-Drive suites became opt-in (`RUN_LIVE_GOOGLE_DRIVE_TEST=1`); a `finance`
  scratch-schema guard went on the migration round-trip; and patch/read-path drift was fixed in ~10
  suites. It also surfaced a PRODUCTION regression: the CSP/security-header hook sat on
  `tenant_admin_bp`, which has NO routes since the template split (a blueprint's `after_request`
  only runs for its own routes), so template previews/validation carried NO Content-Security-Policy
  at all — extracted `backend/src/routes/security_headers.py` (`CSP_POLICY` +
  `apply_security_headers`) and registered it on all three template blueprints.
  **2026-12-01 first pass** — wired `tests/api` + `tests/integration` into `full-test-suite.yml` in
  the first place (they had NEVER run in CI, which is how the drift accumulated unseen).

- [x] 21. **Surface per-period field errors in the membership-fee editor.** [S]
  DONE 2026-12-01 (committed — PR #290). `MembershipFeeEditModal.tsx` renders each period
  row's Yup validation error INLINE on the offending cell, via a small `PeriodCell` wrapper and
  a `periodCellError(...)` helper, instead of only blocking the save behind a form-level message.
  The two former “save is blocked” cases now assert the copy ON the offending cell, so the
  behaviour is pinned where the user actually sees it. Verified: 13 tests pass, `npx eslint`
  clean, `npx tsc --noEmit` at the 68-error baseline.


## Follow-on backlog from the task 20.8 `tests/api` sweep

Added 2026-12-02 from `task-20.8-findings.md`. These are the NEW work the whole-directory
sweep surfaced; 24 depends on 22 + 23.

- [x] 22. **Make `tests/api` self-isolating — kill the process-global JWT-verifier pollution.** [M] DONE 2026-12-02 (committed — PR #290).
  DONE 2026-12-02 (committed — PR #290): the two pollution sources the 20.8 sweep proved are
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

- [x] 23. **Bring the remaining never-run `tests/api` files back to green.** [L] DONE 2026-12-02 (committed — PR #290).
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

- [x] 24. **Flip `tests/api` + `tests/integration` into the REQUIRED gate.** [S] DONE 2026-12-02 (committed — PR #290 + APPLIED to GitHub).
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

- **2026-12-03 — fourth pass: task 14 CLOSED, so the spec is complete.** Split the last two >800
  files (details in task 14): `scalability_routes.py` 852 → 528 (+ `scalability_action_routes.py`
  362, `scalability_blueprint.py` 18) and `routes/str_routes.py` 841 → 622
  (+ `routes/str_pricing_routes.py` 258, `routes/str_blueprint.py` 18). The two shared-blueprint
  modules are the load-bearing trick: a Flask endpoint is named `<blueprint>.<view>`, so splitting
  a module that OWNS its blueprint into slices that each create a NEW blueprint would rename every
  endpoint (and `app.py` would need a second `register_blueprint`); moving the blueprint OBJECT
  into its own tiny module keeps the name — hence the URL map — identical. Proven, not asserted:
  the rule table was dumped from HEAD and from the split tree and diffed (22 rules, no delta).
  Also backfilled the four missing `tasks.meta.json` records (20, 22, 23, 24) plus this close, so
  checkbox/meta parity is finally TRUE rather than "declared as a known gap". `pytest tests/api`
  re-run after the split: 1287 passed / 36 skipped.

- **2026-12-02 — second continuation pass (tasks 9, 13 done; 14 and 20.8 PARTIAL).** The
  integration sweep was the headline: the directory **could not be run at all** (it hung on a
  live 10-minute load test), and it now completes in **~26 s with 483 passed**. It also surfaced a
  REAL production regression — the CSP/security-header hook had been left on the route-less
  `tenant_admin_bp`, so the tenant-admin template endpoints served **no CSP** after the route
  split; fixed by extracting `routes/security_headers.py` and registering the applier on the
  blueprints that actually handle those requests. That is exactly the class of defect task 20.8
  exists for: a suite CI never ran hides drift that no reviewer sees. The remaining 52 failures
  are documented as two buckets (30 order-dependent / 22 genuinely red, 7 files) with the flip
  condition for the required gate — flipping while red would block every PR, so the gate stays
  report-only by design, not by neglect.
- **2026-12-02 — first continuation pass (tasks 4, 5, 12, 15, 16, 17, 18 done; 13 PARTIAL).** Picked up
  from the first open item ("starting with 4") and worked the queue. The pattern worth recording:
  FOUR of the seven tasks had a stale PREMISE in the plan, and measuring first changed what the
  task was — 4's "largest untested handler" was a data-only route table already at 100% line
  coverage (the real gap was a per-route CONTRACT test), 5's "8 route modules with no test" was 2
  already-tested modules + 6 genuinely untested ones, 12's "58 `any` sites" was 10 (already
  collapsed), and 18's "year_end_journal_entries LIKE fragments" do not exist (the missing two
  were in `transaction_logic.py`). Each record states the corrected premise instead of quietly
  claiming the planned work. Also new: the shell in this environment kills long foreground
  commands when the next command starts, so every heavy run (pytest/tsc/vitest) was launched with
  `setsid … > /tmp/x 2>&1 &` and polled from a separate call — worth reusing in later passes.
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
- EXECUTION STATUS: **every** task in this file is now executed and verified (24 of 24 top-level + 8 of 8 sub-tasks; see `## Completion`). This bullet used to read "These tasks are the plan, NOT executed by this scan" — task 19 (scan tooling) was the one exception that had to land first, so §2's result would be reproducible.
- Raw scan outputs: `.agent-output/cq/` (git-ignored).
- `vulture` lives at `backend/.venv/bin/vulture` (pinned `vulture==2.16`); the bare `vulture` command in the old prompt failed under the root `.venv`. The prompt now calls `scripts/dead_code_scan.py`, which resolves the binary and scopes to source only (task 19).
- Heuristic counts must be re-verified before acting — `requirements.md` §3/§4/§8 record the
  refinement applied to each.


## Completion

**Status:** Complete (2026-12-03). All **24** top-level tasks and **8 of 8** sub-tasks are checked,
and `tasks.meta.json` carries a record for every checked task (**24** records, no gaps) — the
checkbox/meta parity that the 2026-12-02 pass could only declare as a KNOWN GAP is now verified
programmatically.

### Residual ledger — why no NEW task was added for each replaced marker

Replacing a stale sentence must not erase the work it pointed at, so each one is accounted for
here. "The marker is gone" and "the work is tracked" are two separate claims; both are true.

| Replaced marker | Owner | Disposition |
| --- | --- | --- |
| `NOT executed by this scan …` | this file (global claim) | **Superseded** — 24 of 24 tasks executed + verified; nothing left to own. |
| `still the plan` | this file (global claim) | **Superseded** — same. |
| `REMAINING >800 (2 …` | **task 14** | **Closed** — 8 of 8 files split (852 → 528, 841 → 622). Two residuals are NOT task-14 work: a hard `>800` ceiling was never in scope (task 16 only MEASURES, line 736), and the 2 splits that rode PR #301 are now on `test` (merged 2026-12-03). |
| `stays OPEN` | **task 10** (line 457) | **Accepted residual** — `ApplicationFormBuilder.tsx` 763 / `MemberPivotViews.tsx` 797, both under the `>800` trigger; the task states it does NOT hold this spec open. The hook-extraction plan stays in place for a future cycle. |
| `remains an owner step` | **task 13** (lines 600, 606) | **Accepted owner step** — manual narrow-viewport pass (no browser in CI), plus the public-blocks test gap (`AboutBlock` / `GalleryBlock` / `TestimonialsBlock`: **0 test files**) recorded for the next missing-tests pass. |

**The one item with no owning task:** a *hard* `>800` ceiling — a check that FAILS the build instead
of reporting. It is deliberately NOT added as a task here: an open task would make this file's
`Complete` status false. It was filed as a backlog candidate (`myBacklog/code-file-size-ceiling-guard.md`) and has since **shipped**:
`backend/scripts/check_file_length_ceiling.py`, wired into `pr-gate.yml` and `full-test-suite.yml`.

Machine-readable state: `.config.kiro` carries `"status": "done"` (the two must agree — a `done`
spec is `Complete`). The physical move to `code-quality-maintenance/_archive/` is the LAST
bookkeeping step and is deliberately NOT done yet: steering 40 defers archiving until the release
has shipped. The code landed on `test` via PR #301 (squash `a7afbd08`, 2026-12-03); the
`test → main` promotion is a separate, owner-run merge.

Lessons learned: the 2026-12-03 entry in `## Notes` records the shared-blueprint trick that made
the last splits safe, and why the URL-map diff — not a code review — is the proof they stayed safe.
The corrected scalability-test premise is in task 14; the only thing this spec still needs
is the owner-run `test → main` merge (steering 43).
