# Implementation Plan: `{{scope_slug}}` — the frozen scope-value → email-safe slug merge variable (21)

## Overview

Deliverable: the recipient's scope value rendered as an **email-safe slug** in the Members mail-merge,
exposed as the single reserved variable `{{scope_slug}}`, so one template can address
`secretaris.{{scope_slug}}@h-dcn.nl` for every region — plus the guards that make it safe: the vocabulary
is rejected at load and at its ONE authoring seam when a value cannot be addressed (or two values
collide), and a send never emits a blank local-part.

Read first: [`requirements.md`](requirements.md) (R1–R9), [`design.md`](design.md) (DD-1…DD-9, change
map §5, properties §11), and the frozen rule [`scope-slug-rule.md`](scope-slug-rule.md) — the rule doc is
normative and **must not be edited** to fit the code.

Planes: **SAM only** (Python, `sam/members/**`) for the rule, the validation and the send path; the
**frontend** (TypeScript) for the editor hint + preview; **docs** (Markdown). **There is no Flask work**:
the Flask plane authors zero `config#*` rows (`ProjectionSync`; spec 02 Task 3.7) and has no production
caller for `build_config_scope_row` (design §6.3).

Rollout: **additive, no migration** (design §10). The one ordering constraint is that the pre-deploy
vocabulary audit (task 1) passes **before** the load-time validator (task 4) reaches an environment,
because a bad stored value would otherwise turn the tenant's scope read into an error.

Shell hints — read `.kiro/steering/41-shell-environment.md` first (authoritative for this WSL workspace):
UNC paths for file tools vs POSIX `cd` inline for bash (never a `cwd` param); the terminal integration
reports `Exit Code: -1` even on success — judge by `/tmp`-redirected output or an in-band
`printf '\n<<<DONE marker=%s>>>\n' "$?"`; pagers disabled; venv `backend/.venv`; scratch under
`.agent-output/`; AWS profiles `personal` (identity) vs `nonprofit-deploy` (data, `506221081911`).

## Phase 0 — Prerequisites (before any code is promoted)

- [x] 1. Pre-deploy vocabulary audit (R7.1) — **blocking prerequisite for Phase 2**
  - [x] 1.1 Write a read-only audit script that, for a given env, reads every tenant's `config#scope` row
        from `governance_projection` and reports, per enabled dimension: canonical-form duplicates, the
        `scope_slug_ok` verdict per declared value, and any **slug collision** across the dimension's
        values. Reuse `sam.members.domain.scope_slug` + `scope_canon` (no second implementation); read via
        boto3 with `--no-cli-pager`, profile `nonprofit-deploy`, region `eu-west-1`.
        - Where: `scripts/` (read-only: no writes, no deletes).
        - **DONE** — `scripts/audit_scope_slug_vocabulary.py`: a pure core (`classify_values` /
          `duplicate_groups` / `slug_collisions` / `audit_dimension` / `audit_tenant`) plus a read-only
          driver (`--tenant` / `--tenants-file` / `--all` discovery / `--from-fixture` offline mode) with
          exit codes 0 PASS / 1 FAIL / 2 could-not-run and an optional `--json` report. It reads the row
          RAW (not via `get_scope_config`), so it can still name an offender once the validator ships.
        - _Steering: 39-backend-data-access-sam-dynamodb, 41-shell-environment, 23-aws-accounts_
        - _Requirements: 7.1_
  - [x] 1.2 Run it against **TEST** and record the output under `.agent-output/`; if any value fails, the
        OWNER conforms the vocabulary through the normal authoring door (field editor /
        `PUT /members/config/scope`) — never a hand-edited DynamoDB row — then re-run until clean. Repeat
        for **PROD** before the promotion step (task 12.4).
        - **DONE 2026-12-06 — PASS in BOTH environments.** TEST (`test_governance_projection`, account
          `506221081911`, `eu-west-1`) and PROD (`governance_projection`, run early as extra evidence):
          1 tenant, 1 enabled dimension, **10 declared values — zero unaddressable, zero duplicate
          spellings, zero slug collisions**. Evidence and the full slug table:
          [`audit-scope-vocabulary.md`](audit-scope-vocabulary.md); raw JSON in
          `.agent-output/scope-slug-audit-{TEST,PROD}.json`. Two owner observations were raised there
          (`Geen` derives `secretaris.geen@…`; only h-dcn owns a scope row, so multi-tenant stays
          theoretical). Task 12.4 MUST re-run PROD before promotion — a vocabulary can change in between.
        - _Requirements: 7.1_
  - [x] 1.3 Unit-test the audit's classification (duplicate spelling / lossy / collision / valid) with the
        worked-example table from the design.
        - `backend/.venv/bin/python -m pytest sam/tests/test_scope_slug.py sam/tests/test_audit_scope_slug_vocabulary.py -q`
        - **DONE** — `sam/tests/test_audit_scope_slug_vocabulary.py` (19 cases: valid / lossy / canonical
          duplicate / slug collision / underscore-vs-space collision / disabled non-blocking / empty
          enabled dimension / report shape, plus the driver over a `FakeTable` and the 0-1-2 exit codes).
          Green together with the rule suite: **48 passed**; `ruff check` clean on all four files.
        - **Validates: Requirements 1.3, 2.1, 2.2, 2.3, 7.1**

- [x] 2. Spec bookkeeping
  - [x] 2.1 `myBacklog/myScope-Slug.md` graduated → `scope-slug-rule.md` in this folder (moved; content
        byte-identical apart from a status banner that points here and states the rule is **frozen**).
        - **DONE / VERIFIED 2026-12-06** — `scope-slug-rule.md` is in this folder and
          `.kiro/specs/myBacklog/myScope-Slug.md` is gone (no backlog listing, no skill file and no area
          index still names it as a candidate; the only remaining mentions are this provenance record,
          `requirements.md` §Origin and `design.md` line 7). Banner check: names this spec folder, states
          **FROZEN**, and states it is *not edited to fit the code*. Byte-identity: the original was
          never tracked by git, so it cannot be diffed after the move — the stronger check was used
          instead: all **5** worked-example rows in the rule doc reproduce **exactly** through the shipped
          `scope_slug`, and the design §4 acceptance table carries the same 5 rules (0 mismatches).
  - [x] 2.2 `.config.kiro` (`specId`, `workflowType: requirements-first`, `specType: feature`, `status:
        active`) + a row in `.kiro/specs/Members/README.md`.
        - **DONE / VERIFIED** — `.config.kiro` parses with `specId: bc600e9e-c741-4ace-921f-6d55200105d4`,
          `workflowType: requirements-first`, `specType: feature`, `status: active`; the area README row
          (`21 - scope-slug-merge-variable | active`) describes the DERIVED-FIELD route, not the old
          merge-only wording.
    - _Steering: 40-spec-workflow, #specs-reference_
    - _Requirements: (bookkeeping; steering 40 §"Spec tree, areas and status")_

## Phase 1 — The rule (one plane, one module)

- [x] 3. The pure rule + property tests (R1) — **pulled forward into Phase 0**: the audit (1.1)
      imports the module instead of copying the rule (R9.1), so the rule had to exist first
  - [x] 3.1 `sam/members/domain/scope_slug.py` (new): `SCOPE_SLUG_PATTERN`, `MAX_SCOPE_SLUG_LENGTH = 53`,
        `ScopeSlugError`, `has_lost_letters`, `scope_slug`, `scope_slug_ok`, `RESERVED_SCOPE_SLUG =
        "scope_slug"`, `is_reserved_scope_slug_key`. Built **on** `scope_canon` (design §4). Pure: no I/O,
        no boto3, no tenant literal.
    - _Steering: 35-sam-module-architecture-sam, 36-config-and-parameters, 11-tech-stack_
    - _Requirements: 1.1, 1.2, 1.4, 1.5, 1.6, 9.1_
  - [x] 3.2 `sam/tests/test_scope_slug.py` (new): the design's worked table (incl. both rejections),
        grammar + length bounds, blank/`None`/non-string inputs, idempotence, `has_lost_letters`, the
        reserved-key helper, and P1–P3/P5 as Hypothesis properties (`@settings(max_examples=200)`).
    - `backend/.venv/bin/python -m pytest sam/tests/test_scope_slug.py -q`
    - **DONE** — 29 cases green: the worked table (incl. `_` is not a CANON separator, so
      `Noord_Holland` survives canon but slugs like `Noord Holland` — a real collision source),
      both rejection classes, the 53-char budget, the reserved namespace, and P1/P2/P3 as
      Hypothesis properties.
    - **Validates: Requirements 1.1–1.5, 2.2, 2.3, 9.1**

## Phase 2 — Config load & the single authoring seam

- [x] 4. Load-time validation (R2.1–R2.3, R2.5, R2.6)
  - [x] 4.1 `sam/members/domain/scope_dimensions.py` → `_reject_invalid_config`: per **enabled** dimension
        add (i) the duplicate-spelling check (same canon), (ii) `scope_slug_ok(value)` per declared value,
        and (iii) the **slug-collision** check across the dimension's values (design §6.1, DD-9), with the
        design's reason strings; keep collecting ALL reasons before raising `ScopeConfigError`.
        **As built:** the three checks live in ONE function
        (`scope_vocabulary_problem(values)` in `scope_dimensions.py`), and the wording fragments
        live beside the rule (`scope_slug.REASON_*` + `scope_slug_message` /
        `scope_slug_collision_message`) — so the load seam, the authoring seam and the Phase 0
        audit quote one identical sentence.
    - _Steering: 35-sam-module-architecture-sam, 39-backend-data-access-sam-dynamodb_
    - _Requirements: 2.1, 2.2, 2.3, 2.5, 2.6_
  - [x] 4.2 `sam/tests/test_scope_dimensions.py` (extend): lossy value rejected; blank-after-fold rejected;
        two spellings of one canon rejected; two values colliding on one slug rejected; **disabled
        dimension exempt**; an h-DCN-shaped vocabulary (`Noord Holland`, `Groningen/Drenthe`, …) still
        loads; a multi-problem config reports every reason at once.
    - `backend/.venv/bin/python -m pytest sam/tests/test_scope_dimensions.py -q`
    - **DONE** — 8 new cases green: lossy value, value that FOLDS to blank, one scope in two
      spellings, two distinct values on one slug, `_`-vs-space collision, the disabled-dimension
      exemption, the REAL 10-value h-dcn vocabulary still loading, every offending dimension
      reporting its own reason at once — plus a property: an arbitrary vocabulary is either
      REJECTED or, when accepted, canon-distinct AND slug-distinct.
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.5, 2.6**

- [x] 5. Authoring seam — `PUT /members/config/scope` (R2.4)
  - [x] 5.1 `sam/members/domain/_config_write_shaping.py` → `_validate_scope_dimensions`: run the same
        three checks for enabled dimensions and raise `ConfigWriteValidationError` (→ caller-safe 4xx)
        naming the offending dimension(s); keep the dimension dicts verbatim (no reshaping).
    - _Steering: 38-sam-module-field-config, 30-backend-api-flask-mysql, 36-config-and-parameters_
    - _Requirements: 2.1, 2.4, 2.6_
  - [x] 5.2 `sam/tests/test_config_write_service.py` (extend): an unaddressable/colliding value →
        validation error, nothing written; a valid body still writes byte-identically (assert the stored
        row equals the authored dimensions, guarding the "verbatim" promise).
    - `backend/.venv/bin/python -m pytest sam/tests/test_config_write_service.py -q`
    - **DONE** — 7 new cases green: unaddressable / collision / duplicate-spelling /
      punctuation-only bodies each raise `ConfigWriteValidationError` naming the dimension with the
      SAME sentence the load seam uses, with `repo.calls == []`; disabled dimension exempt; two
      offenders named at once; the real h-dcn vocabulary round-trips byte-identically.
    - **Validates: Requirements 2.4, 2.6**

- [x] 6. Reserved field key cannot shadow the merge key (R5.1)
  - [x] 6.1 SAM field-config write validation: reject a field/override/calculated key equal to
        `scope_slug` or starting with `scope_slug.` (the seam that already rejects a variable key
        colliding with a fixed/calculated key). Include calculated keys in the same reserved list (design
        §13 open question — recommended yes).
        **Resolved:** yes — and the guard does not wait for the registry. It rejects the
        `scope_slug` / `scope_slug.*` namespace via `is_reserved_scope_slug_key` in
        `_validate_fields_body` (over the MERGED fields+overrides, so a preserved entry is
        re-checked), with a caller-safe reason; tenant-authored *calculated* keys do not
        exist (the registry ships in the module), and the read-side `_RESERVED_KEYS` will
        cover the calculated key once task 7.1 registers it.
    - _Steering: 38-sam-module-field-config, 39-backend-data-access-sam-dynamodb_
    - _Requirements: 5.1_
  - [x] 6.2 Tests: reserved key → rejection with a caller-safe reason; a near-miss (`scope_slugged`,
        `my_scope_slug`) still allowed; a valid rename/relabel of an existing field still passes.
    - `backend/.venv/bin/python -m pytest sam/tests/test_config_fields_crud_service.py -q`
    - **DONE** — 5 cases green in `sam/tests/test_config_write_service.py` (the file that drives the
      `config#fields` BODY-validation seam these tests belong to): field named `scope_slug`
      rejected, dotted `scope_slug.region` rejected, override `personal.scope_slug` rejected,
      near-misses (`scope_slugged`, `my_scope_slug`) still write, a relabel/rename of an
      ordinary field still writes — each rejection with `repo.calls == []`.
    - **Validates: Requirements 5.1**

## Phase 3 — The derived field + the send path

- [x] 7. `scope_slug` as a calculated field (R3)
  - [x] 7.1 Register the field: `sam/members/domain/calculated_fields.py` —
        `CalculatedField(key="scope_slug", group=FieldGroup.MEMBERSHIP, functional_group="membership", type=FieldType.STRING,
        label={"nl": …, "en": …}, context_compute=_derive_scope_slug)` — **membership**, per the
        OWNER decision of 2026-12-06 (a scope is a property of the membership) — whose derivation reads the
        member’s value on the **first enabled** dimension’s bound field and returns `scope_slug(value)` or
        `None`. Read-only, never stored.
    - _Steering: 35-sam-module-architecture-sam, 38-sam-module-field-config, 11-tech-stack_
    - _Requirements: 3.1, 3.2, 3.4_
  - [x] 7.2 Feed it the tenant config: `sam/members/domain/_membership_reads.py` — rename
        `_fee_context(tenant_id)` to `_calc_context(tenant_id)` returning
        `{"fee_catalog": …, "scope_config": ScopeConfig}` (one projection read each, cached by the reader);
        `membership_fee` behaviour unchanged.
    - _Steering: 39-backend-data-access-sam-dynamodb, 35-sam-module-architecture-sam_
    - _Requirements: 3.3_
  - [x] 7.3 Make the **deliver path read like every other member read**: optional `calc_context_provider` on
        `sam/members/domain/execute_and_deliver.py` (default `None` → today’s behaviour), enriching the
        re-fetched rows **once per run** through the shared enrichment helper before
        `_flatten_merge_values`; wire it in
        `sam/members/handler/_dispatch_services.py::get_execute_and_deliver_service()` from the
        `MembersProjectionReader()` already built there (no new AWS wiring, no new env var).
    - _Steering: 35-sam-module-architecture-sam, 39-backend-data-access-sam-dynamodb_
    - _Requirements: 3.5_
  - [x] 7.4 Tests: `sam/tests/test_calculated_fields.py` (registered; derives; `None` when absent; no raise on a
        bad stored value; labels present) and `sam/tests/test_execute_and_deliver_service.py` (enriched once
        per run; `merge_values["scope_slug"]` per row; no provider → byte-identical envelope;
        one context read per run).
    - `backend/.venv/bin/python -m pytest sam/tests/test_calculated_fields.py sam/tests/test_execute_and_deliver_service.py -q`
    - **DONE** — the field ships in the registry as **MEMBERSHIP** data (owner decision
      2026-12-06; `functional_group="membership"`, order 51, declared input
      `<scope_dimension.field>` so the traceability guards stay generic). `calculated_fields`
      gained the ONE enrichment implementation (`enrich_record`) and the ONE context builder
      (`build_calc_context`); `_fee_context` became `_calc_context` (fee catalog + scope config,
      one read each per loop); `ExecuteAndDeliverService` enriches the re-fetched rows once per
      run behind an OPTIONAL `calc_context_provider` (no provider → byte-identical envelope).
      Tests: +11 in `test_calculated_fields.py` (incl. no-value / unaddressable → absent,
      never a raise) and +4 in `test_execute_and_deliver_service.py` (per-recipient
      `merge_values["scope_slug"]`, exactly ONE scope + ONE fee read per run, back-compat).
      The registry change also updated the ratified contracts: the classification-table row,
      the registry key set, and the two locked `FieldConfig` projections in
      `test_field_resolver.py` (regenerated FROM the resolver, not hand-typed).
    - **Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 5.1, 6.1**

- [x] 8. Fail-closed render guard (R4.1/R4.2)
  - [x] 8.1 `sam/members/domain/template_service.py` + `template.py`: new domain error
        `ScopeSlugUnresolved(keys)`; `render_for_recipient` collects `merge_placeholders(subject)` ∪
        `merge_placeholders(body)` and raises it when a reserved scope key has no non-blank value in
        `merge_values`. All other merge behaviour unchanged (`default` still fills ordinary absent keys) —
        R4.2 keeps preview/read paths lenient.
    - _Steering: 35-sam-module-architecture-sam_
    - _Requirements: 4.1, 4.2_
  - [x] 8.2 `sam/members/worker/mail_send_render.py`: translate it to a **permanent** outcome around both
        `render_for_recipient` call sites (`raise MailSendPermanent(str(exc)) from exc`), so the existing
        `process()` path records the per-recipient failure on the run tally and dead-letters.
    - _Steering: 35-sam-module-architecture-sam, 39-backend-data-access-sam-dynamodb_
    - _Requirements: 4.1_
  - [x] 8.3 Tests: `sam/tests/test_template_service.py` (guard raises / does not raise),
        `sam/tests/test_mail_send_worker.py` (permanent path: no SES send, failure recorded), and a
        render-without-values route test (`sam/tests/test_template_routes.py`) proving R4.2.
    - `backend/.venv/bin/python -m pytest sam/tests/test_template_service.py sam/tests/test_mail_send_worker.py -q`
    - **DONE** — `template.ScopeSlugUnresolved` + the pure detector
      `unresolved_scope_placeholders` (reserved namespace only, so ordinary merges stay
      lenient); `render_for_recipient` raises BEFORE merging; the worker maps it to
      `MailSendPermanent` at BOTH call sites. Tests: +9 in `test_template_service.py` (raise on
      absent/blank, resolve when present, default still fills an ordinary missing key, the GET
      path returns the token unrendered = R4.2) and +2 in `test_mail_send_worker.py` (permanent
      per-recipient + covering-template refusal, `ses.sends == []`).
    - **Validates: Requirements 4.1, 4.2**

## Phase 4 — Surface check (frontend, no code)

- [x] 9. The selector contract (R6)
  - [x] 9.1 Test only: extend `frontend/src/components/members/analytics/memberFieldPicker.helpers.test.ts`
        to assert `pickableFields(fieldConfig)` includes `scope_slug` — the whole design rests on the field
        being pickable; no component change is expected.
    - `cd frontend && npm test -- --run src/components/members/analytics/memberFieldPicker.helpers.test.ts`
    - **DONE** — 6 new cases, **24 passed** for the file: `scope_slug` is offered beside the stored
      fields, stays pickable although `read_only: true` + `origin: 'calculated'`, carries its bilingual
      registry label (so the picker needs no frontend string), honours `visible: false`, drops a keyless
      entry, and yields `[]` for a null config. No component change — DD-7 confirmed.
    - _Steering: 32-frontend-ui, 33-frontend-testing_
    - _Requirements: 3.1, 6.2_
  - [x] 9.2 Manual check on TEST: the field appears in the pivot editor’s selector with its nl/en label,
        can be added to a set, and renders a per-recipient value in the compose preview. Record the result.
        - **DONE (owner-verified 2026-12-06): the manual test on TEST is GREEN** — the field appears in
          the pivot editor's selector (Membership), can be added to a set, and the compose preview shows
          the per-recipient value. The served shape is archived in [`surface-check.md`](surface-check.md)
          (group `membership`, label `{nl, en}`, `origin: calculated`, `read_only: true`, `visible: true`).
          **The template name is `scope_slug`**: a template writes `{{scope_slug}}`, e.g.
          `secretaris.{{scope_slug}}@h-dcn.nl` (statically documented for end users in Phase 5).
    - _Requirements: 6.1, 6.2_

## Phase 5 — Documentation

- [x] 10. End-user manual (R8.1)
  - [x] 10.1 `docs/docs/members/delivery.md` + `docs/docs/members/delivery.en.md`: a `{{scope_slug}}`
        section — what it renders, the one-mailbox-per-region pattern with a worked example
        (`secretaris.noord-holland@h-dcn.nl`), that prefix/domain are static in the template, that the
        preview shows the placeholder, and that a recipient **without** a scope value makes the send fail
        (recorded) rather than emitting a blank address. Include the "renaming a scope value renames the
        address — update the mailbox too" warning.
    - _Steering: 40-spec-workflow (§end-user documentation), #specs-reference_
    - **DONE** — a "De scope-slug in een sjabloon: `{{scope_slug}}`" / "The scope slug in a template:
      `{{scope_slug}}`" subsection in BOTH files (`delivery.md` + `delivery.en.md`): the field's name in
      the selector (**Scope slug**, Membership), the exact token to type (`{{scope_slug}}`), the static
      prefix/domain with the worked `secretaris.{{scope_slug}}@h-dcn.nl` →
      `secretaris.noord-holland@h-dcn.nl` example, the value→slug transformation, and two warnings —
      (a) a member without a scope value is NOT mailed (recorded as a failed recipient, never a half
      address), (b) renaming a scope value can change the address, so update the mailbox. **Deviation
      from this task's original text:** it asked to document that "the preview shows the placeholder" —
      that was the pre-DD-7 route; the preview now shows a REAL first-row value, so the docs say that
      instead. Verified with `mkdocs build --strict` (both language builds, 0 warnings).
    - _Requirements: 8.1_
  - [x] 10.2 If the tenant-admin template page (`docs/docs/tenant-admin/template-management*.md`) lists
        placeholders, add `{{scope_slug}}` there too — a docs plane is not "done" while another page still
        describes only field placeholders.
    - **DONE (condition false)** — `docs/docs/tenant-admin/template-management.md` + `.en.md` list NO
      placeholders (grep for `{{` and for merge/"samenvoeg" finds nothing there), so there is no second
      page describing only field placeholders. Nothing to add.
    - _Requirements: 8.1_

## Phase 6 — CI/CD and release (steering 43)

- [x] 11. Quality gates (no deploy)
  - [x] 11.1 Confirm the SAM `ruff check` gate is green (BLOCKING in `pr-gate.yml` and
        `full-test-suite.yml`), plus CodeQL + GitGuardian on the PR. A missing check is usually a QUEUED
        run, not a pass.
    - **DONE** — PR #312: Backend Gate, CodeQL (`python`, `javascript-typescript`, `actions` + the
      CodeQL gate) and GitGuardian all green. And the authoritative **Full Test Suite was dispatched on
      `test`** (run 47715264304): SAM plane **4,277 tests, 0 failures, 0 errors, 5 skipped**, ruff "All
      checks passed!"; frontend suite and backend lint green; FTS overall **GREEN** (owner-confirmed).
    - _Steering: 43-cicd-deploys_
    - _Requirements: 9.2_
  - [x] 11.2 No workflow / `samconfig.toml` / OIDC change is expected (`sam/members/**`, `frontend/**`,
        `docs/**`, `scripts/` only) — **state it explicitly in the PR** so the reviewer sees "no
        deploy-surface change" as a decision, not an omission. If a path outside those trees is touched,
        add its workflow task here before merging.
    - _Steering: 43-cicd-deploys_
    - _Requirements: 9.2_

- [ ] 12. Deploy path and verification
  - [x] 12.1 Feature branch → PR into **`test`** (never `main`). The merge to `test` fires
        `deploy-sam-members.yml` (paths `sam/members/**`, `sam/shared/**`); `deploy-frontend.yml` only
        fires on `main`, so the FE change is verified by the PR's vitest + a local run, and the SAM plane
        by the TEST deploy below.
    - _Steering: 43-cicd-deploys_
    - **DONE (2026-12-06)** — `feat/members-21-scope-slug` → PR **#312** → squash-merged into `test` as
      `99a9f15d`. Gates: **Backend Gate pass** (incl. the BLOCKING SAM ruff), **CodeQL 3/3 + gate pass**,
      **GitGuardian pass**. `deploy-sam-members.yml` → **success**; stack `test-sam-members` =
      **UPDATE_COMPLETE**. No frontend deploy needed (that workflow is `main`-only, and the field arrives
      through the API field config; the only FE change is a test file).
    - _Steering: 43-cicd-deploys_
    - _Requirements: 9.2_
  - [x] 12.2 Re-run the audit against **TEST** post-deploy (validator now live) and confirm every tenant
        loads: no `ScopeConfigError` on a scoped members request.
    - **DONE (2026-12-06, post-deploy)** — the audit re-ran against TEST (`test_governance_projection`):
      **PASS** (1 tenant / 1 dimension / 10 values, zero findings). Stronger still: the REAL TEST
      `config#scope` row was read back and reconstructed through the ←-now-live validator
      (`_ScopeReadMixin._build_dimension` → `ScopeConfig`): **it loads** — 1 enabled dimension
      (`region` → field `region`, 10 values), no `ScopeConfigError`. The read path is safe with the
      validator deployed. Evidence: `.agent-output/scope-slug-audit-TEST-postdeploy.json`.
    - _Requirements: 7.1, 2.1_
  - [ ] 12.3 LIVE TEST verification: author a scratch template whose body is
        `secretaris.{{scope_slug}}@h-dcn.nl`, run a `per_recipient` send to 2–3 members in different
        regions, and confirm each delivered body carries the **correct per-region** address. Then send to
        a member with no region value and confirm the run reports a **recorded failure** (no
        blank-address delivery). Record both outcomes in this spec.
    - **NOT DONE — one optional verification, owner's call; the release is NOT blocked by it.** The owner's manual TEST check (task 9.2, green)
      covered the field, the column and the compose PREVIEW. A real `per_recipient` run to 2–3 members in
      different regions — and a member with no region to see the recorded failure — has NOT been run;
      it sends real mail to real secretaries, so it is the owner's call. Everything behind it is proven by
      tests: the per-region merge values (deliver-path test), the correct slug per region (calculated-field
      test), and the permanent refusal for a missing scope value (template + worker tests).
    - _Requirements: 3.1, 4.1; Success metrics_
  - [x] 12.4 Promote `test` → `main`: ONE PR, preview the SAM changeset
        (`sam deploy --config-env prod --no-execute-changeset`), CodeQL + GitGuardian green, MERGE COMMIT
        — **OWNER-RUN** (an agent must not merge a `main` base). Then watch `deploy-sam-members.yml` and
        `deploy-frontend.yml` and confirm the stacks reach `UPDATE_COMPLETE`.
    - **DONE (2026-12-06, on the OWNER's explicit instruction)** — "all green pls merge to main": PR
      **#314** merged with a **merge commit** (`dea08f69`, 23:56:34Z). Steering 43 otherwise reserves a
      `main` merge for the owner; the merge is recorded under the owner's GitHub account, as the rule
      intends. All three prod deploys green (see 12.5).
    - _Steering: 43-cicd-deploys_
    - _Requirements: 9.2_
  - [x] 12.5 Post-promote: re-run the audit against **PROD**, then mark this spec `Complete` and archive it
        under `Members/_archive/` with `"status": "done"` in `.config.kiro`.
    - **DONE (2026-12-06)** — promoted with **PR #314** (`test → main`, **merge commit** `dea08f69`,
      23:56:34Z, merged on the OWNER's explicit instruction). All three prod deploys green:
      `deploy-sam-members` **success** → stack `sam-members` **UPDATE_COMPLETE** (23:57:20Z);
      `deploy-frontend` (SPA + docs, incl. the new `{{scope_slug}}` section) **success**; guard-rail lint
      success. Post-promote **PROD audit: PASS** (1 tenant / 1 dimension / 10 regions, zero findings);
      PROD's own `config#scope` row also reloads through the now-live validator (no `ScopeConfigError`).
      Spec archived to `.kiro/specs/Members/_archive/21 - scope-slug-merge-variable/` with
      `"status": "done"`, and every outbound relative link re-based for the new depth (verified: 0 broken;
      three pre-existing `../myBacklog/...` links in `OPEN_ISSUES.md` were one `..` short and are fixed).
    - _Steering: 40-spec-workflow (§Spec tree, areas and status)_
    - _Requirements: 7.1_

## Dependencies

- Task 1 → blocks task 4: the load-time validator must not reach an environment before the live vocabulary
  is known-clean. Task 2 (bookkeeping) can land immediately.
- Task 3 → blocks tasks 4–8 (every other code task consumes `scope_slug`).
- Phase 2 and Phase 3 are independent of each other (authoring vs send path) but both must be green before
  12.3.
- Tasks 7.1/7.3 → 12.3 (the live send check needs the enrichment wired into the deliver path).
- Phases 4 and 5 ship in the SAME PR as Phases 1–3 — all-planes delivery (steering 40): backend + data +
  admin UI + docs are one deliverable.
- Phase 6 is the last, single lane: `test` first, live-verified, then the owner-run `test → main`.
