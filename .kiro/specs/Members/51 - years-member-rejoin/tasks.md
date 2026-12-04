# Tasks — Years-member rejoin support (`previous_years` + current tenure)

- Status: **In Progress** (Phase 7 verified; PR #310 green; production gate 7.4 pending; Phases 8–9 remain).
- Area: Members — `.kiro/specs/Members/51 - years-member-rejoin/`.
- Requirements: [`requirements.md`](requirements.md) (R1–R12).
- Design: [`design.md`](design.md).
- Origin/context: [`yrs-member-earlier-members.md`](yrs-member-earlier-members.md) (moved from
  `myBacklog/`).
- Governing steering: `40-spec-workflow.md` (all-planes), `38-sam-module-field-config.md`,
  `39-backend-data-access-sam-dynamodb.md`, `32-frontend-ui.md`, `34-backend-testing.md`,
  `33-frontend-testing.md`, `43-cicd-deploys.md`.

## Dependency graph

```
Phase 1 (field-model foundation)
   ├─> Phase 2 (derivation)
   │      ├─> Phase 3 (write path: admin-entered value) ─┐
   │      │        └─> Phase 8 (no-migration/data)  │
   │      └─> Phase 4 (read path + resolved config) ┘
   │                 └─> Phase 5 (frontend)
   ├─> Phase 6 (docs, after 3+4)
   └─> Phase 7 (CI/CD, after all code)
                 └─> Phase 9 (completion/bookkeeping, after release)
```

**Rule:** every phase ends with its named test command green. A phase that changes the resolved
field set, i18n vocabulary, or locked baselines MUST update those guards in the SAME phase, or the
suite fails between tasks.

---

## Phase 1 — Field-model foundation (registry, validation, declaration fallout)

- [x] 1.1 Declare `previous_years` as a Fixed field
  - Add to `sam/members/domain/fixed_field_registry.py` → `MEMBERSHIP_FIELDS`, immediately after
    `joined_date`: key `previous_years`, group `MEMBERSHIP`, type `STRING`, `required=False`,
    `label={"nl": "Eerdere lidmaatschapsjaren", "en": "Previous membership years"}`, `order=41`.
    Include the docstring note that this is admin-entered prior tenure (one integer, no history).
  - _Steering: 38-sam-module-field-config, 35-sam-module-architecture-sam_
  - _Requirements: 4.1, 4.5, 4.7_
  - `backend/.venv/bin/python -m pytest sam/tests/test_fixed_fields.py sam/tests/test_field_classification_traceability.py -q` (expected red until 1.3)

- [x] 1.2 Add the non-negative-integer validation + error code
  - `sam/members/domain/error_codes.py`: add
    `VALIDATION_MUST_BE_NON_NEGATIVE_INTEGER = "errors.validation.mustBeNonNegativeInteger"` and
    export it.
  - `sam/members/domain/fixed_field_validation.py` → `_validate_value`: for the
    `previous_years` field, after the STRING/non-blank handling, require `^[0-9]+$` on the trimmed
    value; return `VALIDATION_MUST_BE_NON_NEGATIVE_INTEGER` on failure. Do not alter generic STRING
    validation. Blank/null stays valid (optional).
  - `frontend/src/locales/en/errors.json` + `nl/errors.json`: add the
    `validation.mustBeNonNegativeInteger` leaf (EN "Must be a whole number of 0 or more."; NL "Moet
    een heel getal van 0 of hoger zijn.").
  - _Steering: 38-sam-module-field-config, 30-backend-api-flask-mysql_
  - _Requirements: 4.2, 4.3, 4.4, 7.5_
  - `backend/.venv/bin/python -m pytest sam/tests/test_fixed_fields.py -q`

- [x] 1.3 Update the classification traceability contract
  - `sam/tests/test_field_classification_traceability.py`: add `("previous_years", "membership",
    "fixed")` next to `joined_date`; the total/one-to-one mapping (Fixed rows ⇄ FixedFields, both
    directions) must stay green.
  - `sam/tests/test_fixed_fields.py`: add the accepted/rejected value table from design
    (`"0"`, `"7"`, `" 12 "`, leading zeros accepted; `-1`, `"+3"`, `"1.5"`, `"abc"`, non-string
    rejected; blank/null unset), plus create vs `partial=True` behavior.
  - _Steering: 38-sam-module-field-config, 34-backend-testing_
  - _Requirements: 4.2, 4.3, 4.6, 10.2, 10.7_
  - `backend/.venv/bin/python -m pytest sam/tests/test_fixed_fields.py sam/tests/test_field_classification_traceability.py -q`

- [x] 1.4 Update the locked resolved-config baselines
  - `sam/tests/test_field_resolver.py`: add the `membership.previous_years` tuple (fixed, string,
    required False, calculated False, group membership, order 41, labels) to
    `_EMPTY_OVERLAY_PROJECTION` and the seed-overlay baseline; `years_member`'s tuple is unchanged.
  - Any other locked projection fixture that transcribes `FIXED_FIELDS` must gain the row.
  - _Steering: 38-sam-module-field-config, 40-spec-workflow_
  - _Requirements: 6.4, 6.5, 10.6_
  - `backend/.venv/bin/python -m pytest sam/tests/test_field_resolver.py -q`

- [x] 1.5 Seed the admin i18n vocabulary (keeps the translation guard green)
  - `frontend/src/locales/en/admin.json` → `membersConfig.field.previous_years`:
    `"Previous membership years"`.
  - `frontend/src/locales/nl/admin.json` → `membersConfig.field.previous_years`:
    `"Eerdere lidmaatschapsjaren"`.
  - `frontend/src/__tests__/membersConfig-translations.test.ts` → `EXPECTED_FIELD_KEYS`:
    add `'previous_years'` in the FIXED membership block.
  - _Steering: 32-frontend-ui, 33-frontend-testing_
  - _Requirements: 7.4, 10.8_
  - `cd frontend && npx vitest --run src/__tests__/membersConfig-translations.test.ts`

- [x] 1.6 Phase 1 verification — green
  - Backend Phase-1 suites (`test_fixed_fields`, `test_field_classification_traceability`,
    `test_field_resolver`, `test_field_error_codes`) → **166 passed**.
  - Wider resolved-config/surface suites (`test_members_resolved_field_surface`,
    `test_public_field_config`, `test_field_models_application_attrs`, `test_attribute_catalog`,
    `test_calculated_fields`) → **253 passed**.
  - Mapping/orphan/round-trip/fee/e-application suites → **31 passed**.
  - Frontend `membersConfig-translations` → **7 passed**.
  - _Requirements: 4, 6.4, 6.5, 10.2, 10.6, 10.7, 10.8_

---

## Phase 2 — Derivation and dependency declaration

- [x] 2.1 Declare the true dependency set for `years_member`
  - `sam/members/domain/calculated_fields.py`: change `CalculatedField(key="years_member", …,
    inputs=("membership.joined_date",), …)` to
    `inputs=("membership.joined_date", "membership.previous_years")`. Keep compute/key/order/type/
    label unchanged. Confirm `_derive_years_member` and `_reference_date` stay as-is (they are the
    verified starting point).
  - _Steering: 38-sam-module-field-config, 35-sam-module-architecture-sam_
  - _Requirements: 2.1, 2.5, 2.6_

- [x] 2.2 Pinned derivation unit tests
  - `sam/tests/test_calculated_fields.py`: add prior+current (`previous_years="4"`, joined 2020,
    ref 2025 → 9), zero prior (unchanged), closed freeze at `leaving_date`, malformed/negative prior
    → 0, future join → `None`, missing group → `None`; parameterize numeric string vs int storage.
  - Keep the existing `years_member` tests green (they pin the no-prior default).
  - _Steering: 34-backend-testing_
  - _Requirements: 2.2, 2.3, 2.4, 2.6, 2.7, 10.1_
  - `backend/.venv/bin/python -m pytest sam/tests/test_calculated_fields.py -q`

- [x] 2.3 Registry/inventory guards
  - Run the calculated-field tests plus `test_attribute_catalog.py` and
    `test_field_classification_traceability.py`; the calculated-field inventory is a derived view
    over `CALCULATED_FIELDS` and must stay green.
  - _Steering: 34-backend-testing_
  - _Requirements: 2.6, 10.7_
  - `backend/.venv/bin/python -m pytest sam/tests/test_calculated_fields.py sam/tests/test_attribute_catalog.py sam/tests/test_field_classification_traceability.py -q`

- [x] 2.4 Phase 2 verification — green
  - `pytest test_calculated_fields test_attribute_catalog test_field_classification_traceability
    test_membership_fee_calcfield` → **238 passed** (includes the new derivation + inputs tests).
  - `ruff check` on the test file clean; `calculated_fields.py` clean under `--ignore DTZ011`
    (the 3 `date.today()` DTZ warnings are pre-existing and untouched).
  - _Requirements: 2.1, 2.5, 2.6, 10.1, 10.7_

---

## Phase 3 — Write path: persist the admin-entered integer

- [x] 3.1 Verify the value persists through the existing update path
  - `sam/members/domain/_membership_writes_crud.py` → `update_member`: confirm
    `_sanitize_write_payload` keeps `membership.previous_years`, `_deep_merge` applies it, and
    `save_member` writes it. No transition detection or new write step. If any layer drops the
    key, fix it minimally (the generic field path should already carry it).
  - `create_member` / `update_member` and import writers: confirm the administrator can set and change
    it at any time through the member CRUD (both write paths accept it).
  - _Steering: 35-sam-module-architecture-sam, 30-backend-api-flask-mysql_
  - _Requirements: 5.1, 5.4_

- [x] 3.2 Close the public application boundary
  - `sam/members/domain/_membership_writes_validation.py` →
    `APPLICATION_SERVER_SET_MEMBERSHIP_KEYS`: add `"previous_years"`. Confirm the application path
    (`_membership_writes_application.py`) strips the set.
  - Self-service remains unable to set it (`update_member` route keeps `self_service=False`).
  - _Steering: 35-sam-module-architecture-sam, 30-backend-api-flask-mysql_
  - _Requirements: 5.5, 9.6_

- [x] 3.3 Paired write-path tests
  - New `sam/tests/test_years_member_rejoin.py` (existing service harness): setting
    `previous_years` on an update persists it and the read path derives prior + current; absent →
    `0`; invalid `-1`/`1.5` → `422` with nothing persisted; `create_member` (with/without the field)
    and `update_member` both accept and set it; a second update with a new value replaces it.
  - Extend `sam/tests/test_create_application.py` to prove a crafted `previous_years` is stripped while
    the application still lands.
  - _Steering: 34-backend-testing_
  - _Requirements: 5.2, 5.3, 5.4, 10.3, 10.4_
  - `backend/.venv/bin/python -m pytest sam/tests/test_years_member_rejoin.py sam/tests/test_create_application.py -q`

- [x] 3.4 Write-path regression
  - Run the member write/dispatch and route suites to prove no unrelated update path changed.
  - _Steering: 34-backend-testing_
  - _Requirements: 5.1, 9.3, 10.10_
  - `backend/.venv/bin/python -m pytest sam/tests/test_members_write_dispatch.py sam/tests/test_members_routes.py sam/tests/test_members_smoke_routes.py -q`

- [x] 3.5 Phase 3 verification — green
  - `pytest test_years_member_rejoin test_create_application test_members_write_dispatch
    test_members_routes test_members_smoke_routes test_effective_application_required` →
    **116 passed**.
  - `ruff check --ignore BLE001` on the changed files clean (the one pre-existing BLE001 in
    `_membership_writes_application.py` is untouched); format check clean.
  - _Requirements: 5.1, 5.2, 5.3, 5.5, 10.3, 10.4_

---

## Phase 4 — Read path and resolved config

- [x] 4.1 Read-path enrichment verification
  - Confirm `_membership_reads._enrich_calculated` needs no code change (it iterates
    `CALCULATED_FIELDS`); add a read test proving `list_members` / `get_member` include
    `membership.years_member = previous + current` for a rejoined member, omit it when `joined_date`
    is invalid, and introduce no extra repository reads (spy/count) for N members.
  - _Steering: 34-backend-testing, 39-backend-data-access-sam-dynamodb_
  - _Requirements: 2.7, 6.1, 6.2, 6.3, 6.6, 10.5_
  - `backend/.venv/bin/python -m pytest sam/tests/test_members_read_dispatch.py sam/tests/test_membership_fees_readpath.py -q`

- [x] 4.2 Resolved-config surface assertion
  - Extend `sam/tests/test_members_resolved_field_surface.py` (or the field-config suite) to assert
    `membership.previous_years` is fixed/editable/optional/order 41 and `membership.years_member` is
    calculated/read-only/order 45 with the amended inputs.
  - _Steering: 38-sam-module-field-config, 34-backend-testing_
  - _Requirements: 6.4, 6.5, 10.6_
  - `backend/.venv/bin/python -m pytest sam/tests/test_members_resolved_field_surface.py sam/tests/test_public_field_config.py -q`

- [x] 4.3 Phase 4 verification — green
  - `pytest test_years_member_rejoin test_members_resolved_field_surface test_public_field_config
    test_members_read_dispatch test_membership_fees_readpath` → **98 passed**.
  - `ruff check` / `ruff format --check` clean on the changed tests.
  - _Requirements: 2.7, 6.1–6.6, 10.5, 10.6_

---

## Phase 5 — Frontend (config-driven render, i18n, tests)

- [x] 5.1 Edit/view modal render
  - Confirm the generic form picks up the new fixed field (no per-field modal code). Add/extend a
    form-model test asserting `previous_years` is editable, in the `membership` section, ordered
    after `joined_date`, and excluded from the public/application form.
  - _Steering: 32-frontend-ui, 33-frontend-testing_
  - _Requirements: 7.1, 7.2, 7.3, 7.7, 10.8_
  - `cd frontend && npx vitest --run src/components/members/fieldForm.test.ts src/components/members/fieldForm.property.test.ts`

- [x] 5.2 Calculated display regression
  - Extend `frontend/src/components/members/fieldValue.test.ts`: a numeric `years_member` (including a
    rejoined member whose value already includes prior years) stringifies as text; no numeric
    coercion is lost.
  - _Steering: 32-frontend-ui, 33-frontend-testing_
  - _Requirements: 7.6, 10.8_
  - `cd frontend && npx vitest --run src/components/members/fieldValue.test.ts`

- [x] 5.3 i18n completeness (labels + error leaf)
  - Run the config-translations suite (labels/R7.4) and add a small errors-translations assertion (or
    extend the existing one) that `validation.mustBeNonNegativeInteger` exists in EN + NL with
    non-empty values and matching keys.
  - _Steering: 32-frontend-ui, 33-frontend-testing_
  - _Requirements: 7.4, 7.5, 10.8_
  - `cd frontend && npx vitest --run src/__tests__/membersConfig-translations.test.ts`

- [x] 5.4 Frontend suite
  - Run the touched suites together; no snapshots must contain the pre-change field set.
  - _Steering: 33-frontend-testing_
  - _Requirements: 7, 10.8, 10.10_
  - `cd frontend && npx vitest --run src/components/members src/__tests__/membersConfig-translations.test.ts`

- [x] 5.5 Phase 5 verification — green
  - `vitest --run` on `fieldForm`, `fieldValue`, `membersConfig-translations`, `apiErrorCodes`, and
    `applicationPreviewFilter` → **128 passed** (5 files).
  - `eslint` on the changed files → **0 errors** (one pre-existing `no-explicit-any` warning in
    `apiErrorCodes.test.ts:23`, untouched).
  - `_Requirements: 7.1–7.7, 10.8_`

---

## Phase 6 — Documentation (all-planes: operator + user)

- [x] 6.1 `sam/members/docs/data-model.md`
  - Add `membership.previous_years` to the membership bucket listing; document: admin-entered total
    prior tenure, one non-negative integer (stored as canonical decimal text), optional/default 0,
    replaced at each rejoin, no history; and the `years_member = previous_years + (ref.year -
    joined.year)` formula with the closed-period freeze note.
  - _Steering: 40-spec-workflow, 38-sam-module-field-config_
  - _Requirements: 11.1_

- [x] 6.2 `sam/members/docs/config-guide.md`
  - Add a plain-language "Rejoining a member" section: (1) set the new join date, (2) set the
    previous membership years, (3) set status active; explain why the previous years are required on
    rejoin and that the system does not accumulate them automatically.
  - _Steering: 40-spec-workflow, 32-frontend-ui_
  - _Requirements: 11.2_

- [x] 6.3 End-user documentation check
  - Checked `.kiro/specs/Common/end-user-documentation/` (README / TASKS / design): it is a separate
    manuals-migration project covering other modules; **no Members rejoin/tenure section exists**, so
    there is nothing to update. Recorded here; the module docs (`sam/members/docs/`) are the source.
  - _Steering: 40-spec-workflow_
  - _Requirements: 11.5_

- [x] 6.4 Phase 6 verification — docs complete
  - `data-model.md` documents the stored attribute, the no-history rule, the derivation formula, and
    the closed-period freeze.
  - `config-guide.md` documents the administrator rejoin workflow (new join date + previous years +
    active), default `0`, change-at-any-time, and no automatic accumulation.
  - End-user documentation check recorded (no Members section exists).
  - _Requirements: 11.1, 11.2, 11.5_

---

## Phase 7 — CI/CD and deployment (per steering 43)

- [x] 7.1 Per-PR quality gates
  - Confirm the change passes **CodeQL** and **GitGuardian** on the PR; no secrets committed
    (locale JSON and Python only).
  - Verified: `codeql.yml` runs on push/PR to `main` + `test`; the committed rulesets
    (`release-test.json` / `release-main.json`) require CodeQL ×3 + GitGuardian Security Checks.
    The diff contains no secrets or credentials.
  - **PR #310 checks green**: CodeQL Analyze (actions / javascript-typescript / python), the CodeQL
    aggregator, and GitGuardian Security Checks all passed.
  - _Steering: 43-cicd-deploys_
  - _Requirements: 11.3_

- [x] 7.2 Test-suite gates
  - Nightly Full Test Suite green; Backend CI (pytest) and Frontend CI (vitest) green when enabled for
    the branch. Local equivalents are the Phase 1–5 commands.
  - Verified locally: full **SAM** suite green (4 skipped); canonical SAM ruff
    (`--config backend/ruff.toml`) clean; full **frontend** suite 4726 passed / 12 skipped (385 files).
    The Flask backend is untouched (`backend/**` does not trigger Backend CI for this change).
  - **PR #310**: **Backend Gate passed** (static guards + SAM ruff + api/integration). Frontend CI is
    `main`-only, so the full frontend run above is the relevant local/nightly equivalent.
  - _Steering: 43-cicd-deploys, 34-backend-testing, 33-frontend-testing_
  - _Requirements: 11.3, 10.9, 10.10_

- [x] 7.3 Branch→environment deploy path (verification, not new plumbing)
  - Verified `deploy-sam-members.yml`: pushes to `test` / `main` on `sam/members/**` or `sam/shared/**`
    deploy `--config-env test` (`test_sam-members`) / `--config-env prod` (`sam-members`) via GitHub
    OIDC (`NonprofitDeployRole`), with all params from `sam/members/samconfig.toml`.
  - Verified `deploy-frontend.yml`: pushes to `main` only on `frontend/**` / `docs/**` build and deploy
    the Pages SPA (there is no TEST frontend deploy workflow).
  - **No** new workflow, `samconfig.toml` parameter, IAM statement, table, index, or route is required —
    the changed-file check shows no infra/workflow/config changes. A hand-typed deploy is never used.
  - _Steering: 43-cicd-deploys, 35-sam-module-architecture-sam_
  - _Requirements: 11.3, 11.4_

- [ ] 7.4 Production-release gate — **pending release**
  - Promote `test` → `main` only after TEST verification of a real rejoin edit; then verify the
    production deploy is green and `years_member` shows prior + current for the test member.
  - This gate requires TEST access + the `test`→`main` promotion; it cannot be executed in this
    workspace.
  - _Steering: 43-cicd-deploys_
  - _Requirements: 11.3_

- [x] 7.5 Phase 7 verification — CI/CD path verified (release gate pending)
  - PR: CodeQL (push/PR main+test) + GitGuardian + Backend Gate on `test` verified from the workflow
    files and committed rulesets.
  - Nightly `full-test-suite.yml` (01:37 UTC + dispatch) covers backend unit/API/integration, SAM
    tests + blocking SAM ruff, and the frontend suite. Local equivalents are green (SAM full suite,
    canonical SAM ruff, full frontend suite).
  - Deploy: `deploy-sam-members` (test→TEST, main→PROD, OIDC + samconfig) and `deploy-frontend`
    (main→Pages) verified; no new plumbing needed.
  - **PR #310 (head `e4c7746c`) is green**: CodeQL ×3 + aggregator, GitGuardian, and Backend Gate all
    passed.
  - Remaining: **7.4 production promotion** (requires TEST verification + `test`→`main`).
  - _Requirements: 11.3, 11.4_

---

## Phase 8 — No-migration verification and real-data round-trip

- [ ] 8.1 No-schema / no-migration confirmation
  - Prove the change introduces no table, index, serializer, or backfill: inspect `table_design.py` /
    `_table_schema.py` diffs (should be none) and confirm existing items without the attribute read
    as prior 0. No default write.
  - _Steering: 39-backend-data-access-sam-dynamodb, 43-cicd-deploys_
  - _Requirements: 8.1, 8.2, 8.4_

- [ ] 8.2 Real-data round-trip
  - Add `sam/tests/test_years_member_rejoin_realdata.py` (or extend the existing real-data round-trip
    suite): write a member with `previous_years` through the real write path/reader, read it back,
    confirm the value round-trips unchanged and `years_member` derives prior + current; a second
    read/write is idempotent.
  - _Steering: 39-backend-data-access-sam-dynamodb, 34-backend-testing_
  - _Requirements: 1.1, 6.1, 6.2, 8.6, 10.5_
  - `backend/.venv/bin/python -m pytest sam/tests/test_years_member_rejoin_realdata.py -q`

- [ ] 8.3 Item-size / index / stream sanity
  - Confirm the attribute is tiny, does not touch `name_dob_index` key attributes, and does not change
    `entity_type` stream filtering. No action expected; record the check.
  - _Steering: 39-backend-data-access-sam-dynamodb_
  - _Requirements: 8.3, 8.4, 9.1_

---

## Phase 9 — Completion and bookkeeping

- [ ] 9.1 Full verification
  - Full Members SAM suite + full frontend suite green.
  - `backend/.venv/bin/python -m pytest sam/tests -q`
  - `cd frontend && npx vitest --run`
  - _Steering: 40-spec-workflow, 34-backend-testing, 33-frontend-testing_
  - _Requirements: 10.9, 10.10_

- [ ] 9.2 Spec bookkeeping
  - Flip `.config.kiro` `"status"` from `"active"` to `"done"` and the document status to
    **Complete** (steering 40 / `#specs-reference`).
  - Update `.kiro/specs/Members/README.md`: the `51 - years-member-rejoin` row reflects done.
  - Update this spec's `README.md` status.
  - _Steering: 40-spec-workflow, specs-reference_
  - _Requirements: 11.6_

- [ ] 9.3 Archive (after the release ships)
  - `git mv ".kiro/specs/Members/51 - years-member-rejoin"
    ".kiro/specs/Members/_archive/51 - years-member-rejoin"` (history preserved), per steering 40
    §"Spec tree, areas and status".
  - _Steering: 40-spec-workflow_
  - _Requirements: 11.6_

---

## Notes and invariants

- **Do not rebuild the derivation.** `_derive_years_member`, `_coerce_nonneg_int`, and
  `_reference_date` already exist and implement the chosen algorithm (commit `f6e97abf2`). This spec
  completes the field model, write path, surfaces, docs and tests around them.
- **One value, no history.** Any proposal to add a history table, per-period child items, or
  leave-time accumulation is out of scope (R12).
- **Admin responsibility.** `previous_years` is a plain admin-entered value; absence means `0`. The
  platform does not detect rejoins, require the key on a transition, or accumulate tenure.
- **All planes in one change.** Adding the field without the resolved-config baselines, i18n key set
  and classification row turns existing guards red — those updates are part of the feature, not
  follow-ups.
- **Definition of done.** Every phase green, both suites green, docs updated, `test`→`main` shipped,
  and `.config.kiro`/area README reflect `done` before archiving.
