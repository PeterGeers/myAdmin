# Implementation Plan — Config-builder end-of-band cleanup (Members 04)

## Overview

Deletion/consolidation tasks that remove the near-dead Flask `config#*` projection builders and
their residue left by spec-02. **Status: Complete** — teardown (#327), residue + options-only
validation fix (#328), the zero-residue sweep (5.1), and PROD MySQL cleanup (7 legacy `members`
params deleted; backup in `.agent-output/prod_backup.json`) are done; promoted `test → main`
(`f865f5d6`) and Full Test Suite green.
Effort: **S** ≤ 30 min / **M** ≤ 2 h / **L** > 2 h.
See `requirements.md` (Reqs 1–9) and `design.md` (§4 dependency web, §5 sequencing, §8 guard).

Task mapping: Phase 1 ↔ Req 2, Phase 2 ↔ Req 3, Phase 3 ↔ Req 4, Phase 4 ↔ Req 5.3/6/7, Phase 5 ↔
Req 8, Phase 6 ↔ Req 9. Every destructive task names its requirement clauses for traceability.

## Phase 0 — Gate verification (BLOCKING; no code changes)

- [x] 0.1 Confirm spec-02 **Task 8.3** (`test → main` production promotion) is complete — read
  `Members/_archive/02.../tasks.md`; if `8.3` is still `[ ]`, STOP the whole spec.
  - **Validates: Requirement 1.1**
- [x] 0.2 Confirm, per record, that the SAM write path is **read-back-verified in PROD**: `fields`
  (spec-02 `1.12`), `scope` (`3.4` PROD run), `mail` (`5.5` PROD verify). A record not yet
  PROD-verified may NOT have its builder deleted this cycle — leave that phase unchecked.
  - **Validates: Requirement 1.2, 1.4**
- [x] 0.3 Obtain explicit user go-ahead for each record's irreversible operational delete
  (`--delete-mysql --i-have-prod-verified`) before running it — the rollback net is spent there.
  - **Validates: Requirement 1.3**
- [x] 0.4 Read `design.md` §6 (choices split) and §7 (helper relocation) and decide **D-3** (guard
  delete vs retarget) and **D-4** (roundtrip rewiring boundary) before touching code.
  - **Validates: Requirement 1.5, 7.3**

## Phase 1 — `config#fields` builder removal + fields `choices` carry

- [x] 1.1 (operational, after 0.3) Run
  `python backend/scripts/migrate_config_fields_to_sam.py --write --prod --delete-mysql --i-have-prod-verified`
  → writes/verifies `config#fields` in PROD and deletes the migrated `members.field_overlay` +
  retired `members.default_page_size` MySQL rows.
  - **Validates: Requirements 1.3, 2.2, 8.3**
- [x] 1.2 Remove the fields import block + `__all__` entries for `build_config_fields_row` and its
  fields-only helpers from `backend/src/services/_projection_config_builders.py` and the
  import/re-export from `backend/src/services/projection_sync.py`; then DELETE the now-unimported
  `backend/src/services/_projection_fields_builder.py`.
  - **Validates: Requirement 2.1, 6.2 (fields piece)**
- [x] 1.3 Remove the fields-local `choices` carriage: `"choices"` in `_OVERLAY_FIELD_DEFAULTS` /
  `_FIXED_OVERRIDE_FIELDS` and the choices-derive in `_map_fixed_override` (deleted with the module
  in 1.2 — record the confirmation). Leave the SHARED `_enum_values_from_field` fallback for Phase 4.
  - **Validates: Requirement 5.1**
- [x] 1.4 Remove the `or _collect(spec.get("choices"))` read fallback in
  `backend/src/services/_members_config_fields.py` (`_field_enum_values`) — vocabulary becomes
  `options`-only; keep the `application_choices ⊆ options` subset validation and reword the
  "no choices" strings to "options".
  - **Validates: Requirements 5.2, 5.4**
- [x] 1.5 DELETE `backend/scripts/migrate_config_fields_to_sam.py` and
  `backend/tests/unit/test_migrate_config_fields_to_sam.py`.
  - **Validates: Requirement 2.2**
- [x] 1.6 DELETE the builder-only tests: the `test_build_config_fields_row_*` block in
  `backend/tests/unit/test_projection_sync.py`, the `config#fields` cases in
  `test_projection_content_gate.py`, and the `config#fields` legs of
  `test_members_label_fold_roundtrip.py`. Keep the `scopegrant#` / split-ownership-survival tests.
  Rewire the `config#fields` legs of `sam/tests/test_config_roundtrip_props.py` to author via
  `MembersConfigWriteRepository.put_config` (per D-4; if shared with scope legs, defer to Phase 2).
  - **Validates: Requirement 2.3, 3.3**
- [x] 1.7 `grep -rn 'build_config_fields_row\|field_overlay\|default_page_size' backend/` (excluding
  `.aws-sam/build`, `__pycache__`) → zero live refs; then run
  `cd backend && source .venv/bin/activate && pytest tests/unit/test_projection_sync.py tests/unit/test_projection_content_gate.py tests/unit/test_members_label_fold_roundtrip.py -q` green.
  - **Validates: Requirements 2.5, 8.2**

## Phase 2 — `config#scope` builder removal + SAM-test rewire

- [x] 2.1 (operational, after 0.3) Confirm `config#scope` is PROD-verified, then DELETE the orphaned
  `members.scope_dimensions` parameter row (full teardown — the Option-B mirror is retired; nothing
  reads it). `members.field_overlay` stays until the fields delete (1.1).
  - **Validates: Requirements 1.2, 3.4, 8.3**
- [x] 2.2 Remove the scope import block + `__all__` entries for `build_config_scope_row` and its
  scope-only helpers from the facade and `projection_sync.py`; DELETE the now-unimported
  `backend/src/services/_projection_scope_builder.py`.
  - **Validates: Requirement 3.1**
- [x] 2.3 DELETE `backend/scripts/migrate_config_scope_to_sam.py` and
  `backend/tests/unit/test_migrate_config_scope_to_sam.py`.
  - **Validates: Requirement 3.2**
- [x] 2.4 DELETE the `test_build_config_scope_row_*` block in `test_projection_sync.py` and the
  direct `backend/tests/unit/test_projection_scope_builder_rows.py`.
  - **Validates: Requirement 3.3**
- [x] 2.5 REWIRE `sam/tests/test_scope_e2e.py` and the scope legs of
  `sam/tests/test_config_roundtrip_props.py` to author the `config#scope` row through
  `MembersConfigWriteRepository.put_config`, asserting the same reader-equivalence the builder gave.
  - **Validates: Requirement 3.3**
- [x] 2.6 Confirm `members.scope_dimensions` is DELETED (the Option-B mirror is retired; nothing reads it).
  - **Validates: Requirement 3.4**
- [x] 2.7 Run the affected backend + SAM scope suites green (scopegrant/scope-e2e/roundtrip).
  - **Validates: Requirement 8.2**

## Phase 3 — `config#mail` builder removal + params retirement + SAM-test rewire

- [x] 3.1 (operational, after 0.3) Run
  `python backend/scripts/migrate_config_mail_to_sam.py --write --prod --delete-mysql --i-have-prod-verified`
  → PROD-verify then RETIRE the migrated `members.mail_enabled` / `mail_domain` /
  `mail_local_part` / `mail_certified` / `application_consent_notice` params.
  (`mail_reply_to_default` is SAM-only net-new — nothing to retire.)
  - **Validates: Requirements 1.3, 4.3, 8.3**
- [x] 3.2 Remove the mail import block + `__all__` entries for `build_config_mail_row` and its
  mail-only helpers from the facade and `projection_sync.py`; DELETE the now-unimported
  `backend/src/services/_projection_mail_builder.py`.
  - **Validates: Requirement 4.1**
- [x] 3.3 DELETE `backend/scripts/migrate_config_mail_to_sam.py` and
  `backend/tests/unit/test_migrate_config_mail_to_sam.py`.
  - **Validates: Requirement 4.2**
- [x] 3.4 DELETE the `test_build_config_mail_row_*` block in
  `backend/tests/unit/test_projection_sync.py`.
  - **Validates: Requirement 4.4**
- [x] 3.5 REWIRE the `config#mail` fixtures in `sam/tests/test_members_projection_reader.py` and
  `sam/tests/test_config_write_service.py` off `build_config_mail_row` to the SAM write shape; update
  the stale "shape `build_config_mail_row` produces" comments in
  `test_published_form_submit_round2/3_bug_condition.py` and the SAM domain docstrings
  (`_config_write_shaping.py`, `_config_write_validation.py`, `_mail_config_reader.py`).
  - **Validates: Requirement 4.4**
- [x] 3.6 Run the affected backend + SAM reader/write-service suites green.
  - **Validates: Requirement 8.2**

## Phase 4 — helper relocation, facade-chain deletion, guard retirement

- [x] 4.1 **Relocate before delete:** move `_SCOPE_VERSION_FIELDS` + `_scope_config_version` from
  `backend/src/services/_projection_config_common.py` to `backend/src/services/projection_builder.py`
  (module-level), and re-point `backend/src/services/_projection_scopegrant.py` to import it from
  `services.projection_builder`. Run the `scopegrant#` suites — the KEPT path must stay green.
  - **Validates: Requirement 6.1**
- [x] 4.2 Remove the SHARED `or _collect_values(spec.get("choices"))` fallback from
  `_enum_values_from_field` in `_projection_config_common.py` (both consumers gone by now); keep
  `options`-only extraction.
  - **Validates: Requirements 5.3, 5.4**
- [x] 4.3 DELETE the now-empty facade shell `backend/src/services/_projection_config_builders.py` and
  `_projection_config_common.py`; reword `projection_sync.py`'s docstring split-ownership authorship
  note to the end-state (builders gone, not "kept for tests/migrations").
  - **Validates: Requirement 6.2**
- [x] 4.4 Update stale docstring/comment references to deleted symbols in still-live modules:
  `_projection_diff.py`, `projection_validator.py`, `_members_config_fields.py`,
  `_members_config_labels.py`, `sam/members/domain/config_write_version.py`.
  - **Validates: Requirement 6.3**
- [x] 4.5 Decide **D-3** and act: (default) DELETE `backend/scripts/check_projection_config_authorship.py`
  + `backend/tests/unit/test_check_projection_config_authorship.py` — OR re-target the guard to forbid
  any new `config#*` writer under `backend/src` (record the chosen option in the commit).
  - **Validates: Requirements 7.1, 7.3**
- [x] 4.6 (CI/CD) De-wire the guard from `.github/workflows/pr-gate.yml`,
  `backend-code-quality.yml`, `full-test-suite.yml` (and any pre-commit hook that invokes it) in the
  same change; confirm the YAML parses.
  - **Validates: Requirements 7.2, 9.3**
- [x] 4.7 Run the full affected suites on BOTH planes + `ruff check` / `ruff format --check` clean.
  - **Validates: Requirements 6.2, 8.2**

## Phase 5 — Verify-no-residue (all planes)

- [x] 5.1 `grep -rn` across `backend/src backend/scripts sam/ backend/tests sam/tests` for
  `build_config_{fields,scope,mail}_row`, `field_overlay` (as an authoring source), `default_page_size`
  (builder param), and the legacy bare-`choices` vocabulary key (enum *source* only — NOT
  `application_choices`, a distinct field attribute) → **zero live refs** (exclude `.aws-sam/build/**`
  and `__pycache__/*.pyc`).
  - **Validates: Requirement 8.1**
- [x] 5.2 Confirm `members.scope_dimensions` is DELETED and the retired
  `members.field_overlay` / `members.default_page_size` / `members.mail_*` rows are gone from MySQL.
  - **Validates: Requirement 8.3**
- [x] 5.3 Confirm `.aws-sam/build/**` vendored copies were REGENERATED (SAM build), never hand-edited.
  - **Validates: Requirement 8.4**
- [x] 5.4 Whole affected suites green on both planes (backend: `test_projection_sync.py`,
  `test_projection_content_gate.py`, `test_members_label_fold_roundtrip.py`; SAM: roundtrip / e2e /
  reader / write-service).
  - **Validates: Requirement 8.2**

## Phase 6 — CI/CD and production promotion

- [x] 6.1 Confirm per-PR gates green on every phase PR: CodeQL + GitGuardian; the guard step (until
  Phase 4 de-wires it); Backend CI; nightly Full Test Suite.
  - **Validates: Requirement 9.1**
- [x] 6.2 Confirm the changed paths (`backend/src/**`, `backend/scripts/**`, `sam/**`,
  `.github/workflows/**`) trigger the expected `deploy-*` workflow(s) on the `test` branch → TEST, via
  the codified `samconfig.toml` / OIDC pipeline. No hand-typed deploy.
  - **Validates: Requirement 9.2**
- [x] 6.3 Promote `test → main` via a reviewed merge commit **only after** each record is PROD-verified
  (spec-02 Task 8.3); never push straight to `main`.
  - **Validates: Requirements 1.5, 9.4**
- [x] 6.4 Confirm the Phase-4 guard de-wiring is the only workflow/`samconfig`/IAM-OIDC change and it is
  captured as its own reviewed change.
  - **Validates: Requirement 9.3**

## Notes

- Tasks marked `(operational, after 0.3)` mutate PROD/MySQL and are irreversible at their
  `--delete-mysql` step — they require the explicit user go-ahead recorded in 0.3.
- Each phase is a self-contained, tree-green merge; do not start a phase whose record is not
  PROD-verified (Phase 0.2).
- `*`-free: all tasks here are load-bearing (deletion + rewire + guard). No optional tasks.
- Change-with-tests: every deletion task removes/re-homes the exact tests that exercised the deleted
  symbol in the SAME change (steering `34`, `39`), except the SAM tests that are REWIRED rather than
  deleted (they keep covering the live reader path).
- Traceability: every task lists the requirement clauses it validates.
- **PROD cleanup executed** (after the `test → main` deploy at `f865f5d6`): deleted `members` params
  ids 693/694 (`scope_dimensions`, `field_overlay`) and 703–707 (`mail_enabled` ×2 — h-dcn +
  `GoodwinSolutions`, `mail_certified`, `mail_domain`, `view_contexts`) via `railway-db.sh`. The rows
  were backed up to `.agent-output/prod_backup.json` first. The `members` parameter namespace is now
  empty — the config lives in the DDB `config#fields/scope/mail` projection rows.
