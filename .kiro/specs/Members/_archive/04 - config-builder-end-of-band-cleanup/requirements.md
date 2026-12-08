# Requirements Document — Config-builder end-of-band cleanup (Members 04)

**Status:** Draft — **GATED** (see Requirement 1). Do **not** start execution until the
spec-02 per-record gate is open. This spec is the graduated, proper home of the backlog
candidate `myBacklog/spec02-config-builder-end-of-band-cleanup.md`.

## Introduction

Spec-02 (`Members/_archive/02 - members-config-sam-owned-write-path`) moved the three
tenant-level `config#*` projection rows — `config#fields`, `config#scope`, `config#mail` —
onto the **SAM-owned write path** (`MembersConfigWriteRepository` via
`PUT /members/config/{scope,fields,mail}`). As a deliberate, sequenced end-state,
`ProjectionSync.sync_administration` now emits **zero** `config#*` rows: the SAM plane is the
sole author and `ProjectionSync` writes only `tenant` / `module#…` / `role#…` / `scopegrant#…`.

The three Flask authors of those rows — `build_config_fields_row`, `build_config_scope_row`,
`build_config_mail_row` — are therefore **unwired from emission**. They are **near-dead, not
dead**: they are still CALLED by (a) the one-off, still-to-run-PROD migration scripts, (b) the
builder unit tests, and (c) the SAM round-trip / e2e tests that author the row shape through
them. This spec defines the **end-of-band cleanup** that finally removes that residue — the
builders, their spent migrations, their builder-only tests, the now-moot authorship guard, and
the last legacy `choices` vocabulary fallback that rides out with the `config#fields` builder.

This is a **cleanup of an already-shipped design**, not new behaviour. Its single non-negotiable
constraint is the spec-02 **per-record safety gate**: the SAM write path must be live and
read-back-verified in PROD for a record *before* that record's Flask builder is deleted, so a
`config#*` row never has zero writers, and the reversible rollback net (the retained MySQL params
+ re-runnable migration) is only spent on explicit user go-ahead.

This spec consumes the SAM-plane model defined by steering `35-sam-module-architecture-sam.md`
and `39-backend-data-access-sam-dynamodb.md`; it redefines none of it. It honors the CI/CD
contract in steering `43-cicd-deploys.md`. It references — and does not restate — the spec-02
tasks it consolidates (`1.19`, the `3.7` scope-builder remainder, `5.8`'s deferred mail-builder
half).

## Glossary

- **Near-dead builder**: a `build_config_*_row` function no longer emitted by `ProjectionSync`
  but still CALLED by migration scripts / tests. Not dead; not safe to delete under the gate.
- **Per-record gate**: the spec-02 rule that a record's Flask builder is removed only after that
  record's SAM write path is live **and** read-back-verified in PROD (`1.12`/`3.4`/`5.5` →
  `1.19`/scope-builder/`5.8`).
- **Rollback net**: the retained `members.*` MySQL params + the re-runnable, self-verifying
  migration scripts, available until the irreversible `--delete-mysql` step is run.
- **SAM write path**: `API Gateway PUT /members/config/{scope,fields,mail}` → Members Lambda edge
  → `ConfigWriteService` → `MembersConfigWriteRepository.put_config` → DynamoDB
  `governance_projection`.
- **Reader**: `sam/members/repository/projection_config_reader.py` / `MembersProjectionReader`
  (`get_overlay` / `get_scope_config` / `get_mail_*`).
- **Facade chain**: `backend/src/services/_projection_config_builders.py` and its four helper
  modules (`_projection_config_common`, `_projection_fields_builder`, `_projection_scope_builder`,
  `_projection_mail_builder`).
- **Authorship guard**: `backend/scripts/check_projection_config_authorship.py` — the AST guard
  that fails the build if `build_config_*_row` is CALLED from `backend/src`.

## Requirements

### Requirement 1 — Gate and per-record sequencing (safety-first; never a zero-writer row)

**User story:** As a maintainer, I want the near-dead builders removed only after each record is
PROD-verified, so that no `config#*` row is ever left without an authoritative writer and the
rollback net is only spent deliberately.

**Acceptance criteria**

- 1.1 The cleanup is **BLOCKED** until spec-02 **Task 8** (`test → main` production promotion,
  task `8.3`) is complete. Removing a builder before the record's SAM write path is PROD-live is
  prohibited.
- 1.2 For **each** record independently: `config#fields`, `config#scope`, `config#mail` must be
  read-back-verified in PROD (spec-02 `1.12` / `3.4` / `5.5`) before that record's builder is
  deleted. The three records are sequenced `fields → scope → mail`; a later record's builder is
  never deleted on an earlier record's gate.
- 1.3 The irreversible operational delete
  (`migrate_config_*_to_sam.py --write --prod --delete-mysql --i-have-prod-verified`) runs
  **only** on explicit user go-ahead, after that record's PROD read-back verify. It is the point
  at which the rollback net is spent.
- 1.4 A `config#*` row must always have exactly **one** authoritative writer. The deletion order
  guarantees the SAM writer is live before the Flask builder is removed; the reverse is never
  true.
- 1.5 Removal merges land on the `test` branch and deploy to TEST first; PROD is reached only via
  the reviewed `test → main` promotion gate (Requirement 9).

### Requirement 2 — `config#fields` builder removal (consolidates spec-02 Task 1.19)

**User story:** As a maintainer, I want the `config#fields` Flask builder and its spent migration
and tests deleted, so that no unwired `config#fields` authoring code remains.

**Acceptance criteria**

- 2.1 DELETE `build_config_fields_row` and the helpers only it used from
  `backend/src/services/_projection_fields_builder.py`, and its import/re-export from
  `_projection_config_builders.py` and `projection_sync.py`.
- 2.2 DELETE the one-off migration script `backend/scripts/migrate_config_fields_to_sam.py` and
  its unit test `backend/tests/unit/test_migrate_config_fields_to_sam.py` (single-use, spent).
- 2.3 DELETE the builder-only tests: the `test_build_config_fields_row_*` cases in
  `backend/tests/unit/test_projection_sync.py`, the `config#fields` cases in
  `test_projection_content_gate.py`, and the `config#fields` legs of
  `test_members_label_fold_roundtrip.py`. Keep any test that still covers a live path (e.g. the
  label-fold round-trip over the SAM-authored shape).
- 2.4 The legacy `choices` vocabulary residue rides out **with** this record's builder deletion,
  together with the shared-fallback removal defined in Requirement 5 (single change, not a
  piecemeal edit).
- 2.5 Verify no dangling import/ref to `build_config_fields_row`, `field_overlay` (as a projection
  source), or `default_page_size` (builder param) remains under `backend/`.

### Requirement 3 — `config#scope` builder removal

**User story:** As a maintainer, I want the `config#scope` Flask builder, its spent migration and
its builder-authored tests replaced by the SAM write path, so that `config#scope` has a single
author everywhere.

**Acceptance criteria**

- 3.1 DELETE `build_config_scope_row` and the scope-only helpers from
  `backend/src/services/_projection_scope_builder.py`, and its re-export from
  `_projection_config_builders.py` and `projection_sync.py`.
- 3.2 DELETE the migration script `backend/scripts/migrate_config_scope_to_sam.py` and its unit
  test `backend/tests/unit/test_migrate_config_scope_to_sam.py`.
- 3.3 REWIRE the SAM round-trip / e2e tests that currently author via `build_config_scope_row`
  (`sam/tests/test_config_roundtrip_props.py`, `sam/tests/test_scope_e2e.py`, and the direct
  `backend/tests/unit/test_projection_scope_builder_rows.py`) so they author the `config#scope`
  row through the SAM write path (`MembersConfigWriteRepository.put_config`) instead, asserting
  the SAME reader-equivalence they assert today.
- 3.4 `members.scope_dimensions` stays a PARAM — it is the frontend-written mirror the grant
  validators / picker API read. It must NOT be deleted here.

### Requirement 4 — `config#mail` builder removal (consolidates spec-02 Task 5.8's deferred half)

**User story:** As a maintainer, I want the `config#mail` Flask builder, its spent migration, the
retired `members.mail_*` params and its builder-authored fixtures removed, so that `config#mail`
is SAM-authored only.

**Acceptance criteria**

- 4.1 DELETE `build_config_mail_row` and the mail-only helpers from
  `backend/src/services/_projection_mail_builder.py`, and its re-export from
  `_projection_config_builders.py` and `projection_sync.py`.
- 4.2 DELETE the migration script `backend/scripts/migrate_config_mail_to_sam.py` and its unit
  test `backend/tests/unit/test_migrate_config_mail_to_sam.py`.
- 4.3 RETIRE the migrated `members.mail_enabled` / `mail_domain` / `mail_local_part` /
  `mail_certified` / `application_consent_notice` params (after the PROD read-back verify +
  `--delete-mysql`). `mail_reply_to_default` is SAM-only net-new — there is no MySQL param to
  retire.
- 4.4 REWIRE the SAM test fixtures that currently author the `config#mail` shape via
  `build_config_mail_row` (`sam/tests/test_members_projection_reader.py`,
  `sam/tests/test_config_write_service.py`) to the SAM write shape; update the stale
  "the shape `build_config_mail_row` produces" comments in the seeded fixtures
  (`test_published_form_submit_round2_bug_condition.py`,
  `test_published_form_submit_round3_bug_condition.py`) and the SAM domain docstrings.

### Requirement 5 — Retire the legacy `choices` vocabulary fallback (single-vocabulary)

**User story:** As a maintainer, I want the last legacy bare-`choices` read/write on the Flask
plane removed, so the ONE vocabulary model (rich `options`) is the only one left, matching 03a's
SAM-plane retirement.

**Acceptance criteria**

- 5.1 Remove the `"choices"` entry from `_OVERLAY_FIELD_DEFAULTS` and `_FIXED_OVERRIDE_FIELDS` and
  the choices-derive branch in `_map_fixed_override`
  (`backend/src/services/_projection_fields_builder.py`).
- 5.2 Remove the `or … spec.get("choices")` read fallback in
  `backend/src/services/_members_config_fields.py` (`_field_enum_values`) so its enum vocabulary
  is `options`-only.
- 5.3 Remove the `or _collect_values(spec.get("choices"))` fallback in
  `backend/src/services/_projection_config_common.py` (`_enum_values_from_field`). This helper is
  shared by BOTH the fields mapper and the **scope** builder, so this removal is sequenced after
  the scope builder no longer needs it (see Requirement 6 / design sequencing).
- 5.4 Verify each remaining `choices` reference is genuinely live validation (e.g. the
  `application_choices ⊆ field choices` subset check, now over `options`) and NOT a legacy read;
  do not delete live validation logic (guard against over-reach). Error strings that still say
  "choices" are updated to "options" where cheap.

### Requirement 6 — Shared-helper relocation and facade-chain deletion

**User story:** As a maintainer, I want the shared version helper the **kept** `scopegrant`
builder still needs relocated out of the doomed facade, so deleting the config-builder chain does
not break the live `scopegrant#` path.

**Acceptance criteria**

- 6.1 **Before** deleting the facade chain, RELOCATE `_SCOPE_VERSION_FIELDS` + `_scope_config_version`
  from `_projection_config_common.py` to a still-live home (`backend/src/services/projection_builder.py`,
  which already owns `_normalize_version`) and re-point `_projection_scopegrant.py`'s import. The
  scopegrant builder is NOT in scope for deletion.
- 6.2 After Req 2–5, DELETE the now-empty facade chain:
  `_projection_config_builders.py`, `_projection_config_common.py`,
  `_projection_fields_builder.py`, `_projection_scope_builder.py`,
  `_projection_mail_builder.py`. `_config_row_version` and `_enum_values_from_field` are deleted
  with them (no remaining consumer).
- 6.3 Update stale docstrings / comments that name a deleted symbol in still-live modules:
  `_projection_diff.py` (mirrors `_MEMBERS_PARAM_NAMESPACE`), `projection_validator.py` (describes
  the builders' produced shape), `_members_config_fields.py`, `_members_config_labels.py`, and
  `sam/members/domain/config_write_version.py`. Keep the `ProjectionSync` docstring's split-ownership
  authorship note, reworded to reflect the end-state (builders gone, not "kept for tests/migrations").

### Requirement 7 — Retire the now-moot authorship guard

**User story:** As a maintainer, I want the `config#*` authorship guard removed once its subject
(the builders) no longer exists, so no gate scans for symbols that cannot be called.

**Acceptance criteria**

- 7.1 DELETE `backend/scripts/check_projection_config_authorship.py` and
  `backend/tests/unit/test_check_projection_config_authorship.py` once all three builders are
  deleted (the guard's whole subject is gone). The architectural invariant (SAM is the sole
  `config#*` author) remains enforced by the builders' absence and the split-ownership property
  tests.
- 7.2 Remove the guard's invocation from the three CI workflows that run it
  (`.github/workflows/pr-gate.yml`, `backend-code-quality.yml`, `full-test-suite.yml`) — and from
  any pre-commit hook that invokes it — in the **same** change (a workflow edit is its own
  CI/CD task per Requirement 9).
- 7.3 If, on review, a residual re-introduction risk is judged to remain, the sanctioned
  alternative is to RE-TARGET the guard (e.g. forbid any new `config#*` writer on the Flask plane)
  rather than delete it — recorded as a design decision, not left implicit.

### Requirement 8 — Verify-no-residue across all planes

**User story:** As a maintainer, I want proof that no live reference to the removed code survives,
so the cleanup genuinely leaves "no residue" and both planes' suites stay green.

**Acceptance criteria**

- 8.1 `grep` across `backend/src`, `backend/scripts`, `sam/**`, and the tests for
  `build_config_{fields,scope,mail}_row`, `field_overlay` (as a projection-authoring source),
  `default_page_size` (builder param), and the legacy bare-`choices` vocabulary key (the retired
  enum *source* — NOT the distinct, legitimate `application_choices` field attribute) — yields
  **zero live references** (excluding `.aws-sam/build/**` vendored build artifacts and
  `__pycache__/*.pyc`, which are regenerated, not hand-edited).
- 8.2 The affected suites are green on both planes: `backend/tests/unit/test_projection_sync.py`,
  `test_projection_content_gate.py`, `test_members_label_fold_roundtrip.py`, and the SAM
  round-trip / e2e / reader / write-service suites.
- 8.3 Confirm `members.scope_dimensions` is retained (frontend mirror / grant validators) and the
  retired `members.field_overlay` / `members.default_page_size` / `members.mail_*` rows are gone
  from MySQL after their `--delete-mysql` step.
- 8.4 Confirm the `.aws-sam/build/` vendored copies are not hand-edited (they are regenerated by
  the SAM build); only source files change.

### Requirement 9 — CI/CD surface (per steering 43)

**User story:** As a maintainer, I want the CI/CD consequences of the cleanup explicit, so the
change ships through the codified pipeline and not by hand.

**Acceptance criteria**

- 9.1 Quality gates as per steering `43-cicd-deploys.md`: per-PR CodeQL + GitGuardian; the nightly
  Full Test Suite; Backend/Frontend CI when re-enabled.
- 9.2 Branch→env path: `test`→TEST, `main`→PRODUCTION. Name the deploy workflow(s) the changed
  paths trigger (`deploy-*`), deployed via the codified `samconfig.toml` / OIDC pipeline — never a
  hand-typed deploy.
- 9.3 Any workflow / `samconfig.toml` / IAM-OIDC change is its own task. The guard de-wiring
  (Req 7.2) is such a change.
- 9.4 The `test → main` promotion is the production-release gate (spec-02 Task `8.3`); the
  builder-removal merges ride it only after their record is PROD-verified.

## Out of scope

- The **kept** `tenant` / `module#…` / `role#…` / `scopegrant#…` builders and `ProjectionSync`
  itself — they stay.
- Cognito and invoice SES — untouched.
- Any frontend change: no admin UI reads the Flask builders (they are server-only). Confirmed as a
  no-op plane; do not invent a UI task, but do verify no UI copy names a builder.
- Superseded spec-02 tasks `3.9` / `3.10` (the orphan-block scope reconciliation that 03b deleted as
  dead) — marked superseded, NOT rebuilt.

## Cross-references

- Owning prior spec: `Members/_archive/02 - members-config-sam-owned-write-path` — tasks `1.19`,
  `3.4`/`3.7`, `5.5`/`5.8`, `8.3`; design "Per-record sequenced cutover"; Req `10.1/10.3/14.2`.
- Backlog origin: `myBacklog/spec02-config-builder-end-of-band-cleanup.md` (graduated into this spec).
- Steering: `35-sam-module-architecture-sam.md`, `38-sam-module-field-config.md`,
  `39-backend-data-access-sam-dynamodb.md`, `40-spec-workflow.md`, `43-cicd-deploys.md`.
- Guard: `backend/scripts/check_projection_config_authorship.py`.
- Facade chain: `backend/src/services/_projection_config_builders.py` (+ `_projection_config_common`,
  `_projection_fields_builder`, `_projection_scope_builder`, `_projection_mail_builder`).
- Migration scripts: `backend/scripts/migrate_config_{fields,scope,mail}_to_sam.py`.