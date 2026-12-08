# Design Document — Config-builder end-of-band cleanup (Members 04)

**Status:** Draft — **GATED**. Design is written; execution is blocked by Requirement 1 until
spec-02 Task 8 (`test → main`) is promoted and each record is PROD read-back-verified.

## 1. Overview

This spec removes residue left by the spec-02 SAM-owned `config#*` write-path cutover. It is a
**deletion/consolidation** change with one relocation (a shared version helper) and one rewire
(the SAM tests that author through the Flask builders). There is **no new runtime behaviour** and
**no UI change**: the builders are server-only and already unwired from `ProjectionSync`.

The work is packaged as **four sequenced phases** matching spec-02's per-record cutover:
`config#fields` → `config#scope` → `config#mail` → then the shared-helper relocation + facade-chain
deletion + guard retirement. Each earlier phase is a self-contained merge that leaves the tree
green; no phase half-removes a record.

## 2. Point-in-time verification (why this spec exists)

Verified on 2026-12-08 against the working tree. The near-dead state the backlog item described is
**still present**:

| Builder | Emitted by `ProjectionSync.sync_administration`? | Still CALLED by |
| --- | --- | --- |
| `build_config_fields_row` | **No** (spec-02 1.15) | `scripts/migrate_config_fields_to_sam.py`; ~40 `test_build_config_fields_row_*` in `test_projection_sync.py`; `config#fields` cases in `test_projection_content_gate.py`; `test_members_label_fold_roundtrip.py`; `sam/tests/test_config_roundtrip_props.py` |
| `build_config_scope_row` | **No** (spec-02 3.7) | `scripts/migrate_config_scope_to_sam.py`; ~18 `test_build_config_scope_row_*` in `test_projection_sync.py`; `test_projection_scope_builder_rows.py`; `sam/tests/test_config_roundtrip_props.py`; `sam/tests/test_scope_e2e.py` |
| `build_config_mail_row` | **No** (spec-02 5.8) | `scripts/migrate_config_mail_to_sam.py`; ~20 `test_build_config_mail_row_*` in `test_projection_sync.py`; `sam/tests/test_members_projection_reader.py`; `sam/tests/test_config_write_service.py`; seeded-shape fixtures in `test_published_form_submit_round2/3_bug_condition.py` |

`ProjectionSync.sync_administration` emits **zero** `config#*` rows; only `tenant` / `module#` /
`role#` / `scopegrant#` are written. The guard `backend/scripts/check_projection_config_authorship.py`
(AST) additionally fails the build if `build_config_*_row` is CALLED from `backend/src`, so the
builders cannot be re-wired by accident.

**Gate status (from `Members/_archive/02.../tasks.md`):** Task 8 is `[ ]` with `8.3` (`test→main`
promotion) `[ ]`; Task 1.19 (fields builder deletion) is `[ ]` GATED on the irreversible
`--delete-mysql`; `3.4` notes the PROD scope run happens at Task 8; `5.5/5.8` defer the mail delete
to Step 8. So the per-record PROD verification the spec demands is **not yet complete for `scope`
and `mail`**, and the fields deletion is `[ ]` behind the user-gated irreversible delete. Hence this
cleanup remains **gated**, exactly as the backlog item recorded.

## 3. Why delete rather than keep

The builders are a latent split-brain hazard and a maintenance test burden:

- Every builder is a second (Flask) author of a `config#*` row the SAM plane now authoritatively
  writes. Kept-and-unwired, it is one careless `import`/`call` away from re-creating two writers for
  one key — which is why the guard had to be invented. Removing the builders removes the hazard's
  cause rather than guarding its symptom.
- Their ~80 builder unit tests exercise functions that will never run in production again; they are
  maintenance drag with zero live coverage value once the migration is spent.
- The migration scripts are single-use and spent after each record's PROD cutover; keeping them
  keeps a destructive (`--delete-mysql`) tool alive past its purpose.
- The legacy `choices` fallback is the **last** Flask-plane residue of the retired vocabulary model;
  03a already stopped reading/writing `choices` on the SAM plane. Leaving it contradicts the
  single-vocabulary rule.

## 4. Current dependency web (what deletion must respect)

`grep` of live imports (excluding `.aws-sam/build/**`) shows the facade chain is imported by:

- `projection_sync.py` — imports the three `build_config_*_row` (to RE-EXPORT; not to call). Removing
  the import/re-export is part of each phase.
- `_projection_scopegrant.py` (**LIVE, KEPT**) — imports **`_scope_config_version`** from
  `services._projection_config_builders`. **This is the one real cross-dependency the backlog item
  did not call out**: deleting the facade chain wholesale would break the kept `scopegrant#` path.
- `_projection_fields_builder.py` / `_projection_scope_builder.py` / `_projection_mail_builder.py` and
  `_projection_config_common.py` — the chain importing itself.

Comment-only references (no live import) that need wording cleanup, not code removal:
`_projection_diff.py` (`_MEMBERS_PARAM_NAMESPACE`), `projection_validator.py` (the builders' produced
shape), `_members_config_fields.py`, `_members_config_labels.py`,
`sam/members/domain/config_write_version.py`.

## 5. Per-record sequencing (the safety state machine)

The invariant: a `config#*` row has exactly one authoritative writer at all times. The cutover is
already complete for **emission** (SAM authors, `ProjectionSync` does not). The remaining steps only
ever **remove a now-unwired Flask builder** — they never remove a writer, so the invariant is
preserved by construction, *provided* the removal happens only after the SAM path is PROD-verified.

```
record      PROD read-back verify (spec-02)   then   this spec removes
---------   -------------------------------    ->    --------------------------------------
fields      1.12 + Task 8 promote             ->    Phase 1 (build fields residue + choices carry)
scope       3.4 PROD run + Task 8 promote     ->    Phase 2 (scope builder + rewire SAM tests)
mail        5.5 PROD verify + Task 8 promote  ->    Phase 3 (mail builder + retire params + rewire)
(all)       phases 1-3 green                  ->    Phase 4 (relocate helper, delete chain, retire guard)
```

Phase 0 of `tasks.md` is a **gate verification** task, not code: confirm Task 8 `[ ]`→`[x]` and that
each record's PROD read-back verify has been recorded. If any record is not yet PROD-verified, **stop**;
do not delete that record's builder.

## 6. The `choices` retirement and its timing dependency

Three `choices` removals are config-builder-local and ride Phase 1 (fields):

1. `_OVERLAY_FIELD_DEFAULTS["choices"]`, `_FIXED_OVERRIDE_FIELDS`' `"choices"` entry, and the
   choices-derive branch in `_map_fixed_override` — `_projection_fields_builder.py`.
2. The `or … spec.get("choices")` fallback in `_members_config_fields._field_enum_values`.

One removal is **shared** and must be sequenced last:

3. `_projection_config_common._enum_values_from_field`'s `or _collect_values(spec.get("choices"))`
   fallback. This helper is consumed by **both** `_map_fixed_override` (fields) **and**
   `_scope_dimension_from_field` (scope). Removing the fallback breaks the scope builder's
   `choices` path unless that builder is already deleted. Therefore: **Phase 1** removes the
   fields-local carries and `_members_config_fields` fallback; **Phase 4** removes the shared
   `_enum_values_from_field` fallback once the scope builder no longer imports it. This ordering is
   the reason `choices` is split across two phases rather than one.

Guard against over-reach: the `application_choices ⊆ field choices` subset validation in
`_members_config_fields` stays; only its vocabulary source changes from `options`∨`choices` to
`options`-only. "field declares no choices" style messages are reworded cheaply, not deleted.

## 7. Shared-helper relocation (must precede chain deletion)

`_projection_scopegrant` (kept) calls `_scope_config_version(tenant)` as a fallback and imports it
from the facade. The relocation:

- Move `_SCOPE_VERSION_FIELDS` + `_scope_config_version` from `_projection_config_common.py` into
  `backend/src/services/projection_builder.py` (which already holds `_normalize_version`, the
  helper it calls). Export it as a module-level function there.
- Re-point `_projection_scopegrant.py`: `from services.projection_builder import ProjectionItem,
  _normalize_version, _scope_config_version`.
- `_config_row_version` (used only by the three builders) and `_enum_values_from_field` (used only
  by the fields/scope builders) are **not** relocated — they delete with the chain.
- Do the move in Phase 4 **before** deleting `_projection_config_common.py` / the facade, and run
  `test_projection_sync.py` (still green through Phase 3 because the builder tests are removed
  per-phase) plus a `scopegrant`-touching suite to confirm the kept path imports cleanly.

After Phases 1–3, all five facade-chain modules have zero remaining live importers and are deleted
whole. `projection_sync.py`'s docstring authorship note is reworded to the end-state.

## 8. Authorship-guard retirement — decision

**Recommended:** delete the guard + its test and de-wire its three workflow steps **in Phase 4**, once
all three builders are gone. Rationale: the guard's `CONFIG_ROW_BUILDERS` frozenset names exactly the
three symbols this spec deletes; once they cannot be imported, there is nothing for it to catch, and a
gate that scans for nonexistent names is dead weight that still costs a CI job and a maintenance
surface. The architectural invariant (SAM is the sole `config#*` author) survives because the Flask
side has no such builder to call, and the split-ownership survival property tests remain.

**Sanctioned alternative (only if review judges re-introduction a live risk):** re-target the guard to
forbid *any* new `config#*` writer construction under `backend/src` (not just the three named calls).
This is a decision point in `tasks.md` Phase 4 — pick one explicitly, do not leave the guard scanning
stale names.

The guard's invocation lives at `.github/workflows/pr-gate.yml:64`,
`backend-code-quality.yml:61`, `full-test-suite.yml:82` (no pre-commit hook path was found; re-verify
at execution). De-wiring is a CI/CD change (Requirement 9.3) and ships in the same PR as the deletion.

## 9. Testing strategy (change-with-tests, both planes)

Per steering `34-backend-testing.md` (backend) / `39` (SAM) the tests move **with** each phase; no
phase deletes a function while leaving a test that imports it.

- **Phase 1 (fields):** remove the `test_build_config_fields_row_*` block from `test_projection_sync.py`,
  the `config#fields` cases in `test_projection_content_gate.py`, and the `config#fields` legs of
  `test_members_label_fold_roundtrip.py`. Delete `test_migrate_config_fields_to_sam.py`. Keep the
  `scopegrant#`/content-gate/split-ownership-survival tests (already re-homed off the builder during
  spec-02 5.9). The SAM `test_config_roundtrip_props.py` config#fields legs author via the builder today
  → rewire those legs to `MembersConfigWriteRepository.put_config` (scope of Phase 2 if they share
  fixtures, else Phase 1).
- **Phase 2 (scope):** delete the `test_build_config_scope_row_*` block + `test_projection_scope_builder_rows.py`;
  delete `test_migrate_config_scope_to_sam.py`; rewire `sam/tests/test_scope_e2e.py` and the scope legs of
  `test_config_roundtrip_props.py` to author through `MembersConfigWriteRepository.put_config`, asserting
  the same reader-equivalence the builder produced.
- **Phase 3 (mail):** delete the `test_build_config_mail_row_*` block; delete
  `test_migrate_config_mail_to_sam.py`; rewire `sam/tests/test_members_projection_reader.py` /
  `test_config_write_service.py` fixtures off `build_config_mail_row` to the SAM write shape; update the
  seeded-shape comments in the round2/3 bug-condition tests.
- **Phase 4:** after relocation, `test_projection_sync.py` must still import `_scope_config_version`
  indirectly through the kept scopegrant path exactly as before (assert the `scopegrant#` suites are green).
  Delete `test_check_projection_config_authorship.py` with the guard (or retarget it).
- **Green commands** (steering `41`): `cd backend && source .venv/bin/activate && pytest
  tests/unit/test_projection_sync.py tests/unit/test_projection_content_gate.py -q`; the SAM suites via
  their harness under `sam/tests/`.

## 10. Risks and rollback

| Risk | Mitigation |
| --- | --- |
| Deleting a builder while a migration/rollback still needs it | Requirement 1 gate + Phase 0 verification; the deletion is *after* the spent migration and the PROD verify. |
| Breaking the kept `scopegrant#` path via the shared `_scope_config_version` import | Requirement 6.1 relocation + re-point, done before chain deletion; scopegrant suites green. |
| Over-deleting live `choices` validation in `_members_config_fields` | Requirement 5.4 — change the vocabulary source, keep the subset check; review each ref. |
| `.aws-sam/build/` vendored copies hand-edited | Requirement 8.4 — regenerate, never hand-edit. |
| Guard deletion removes a real safety net | Design §8 — explicit decision; default delete, sanctioned retarget. |

**Rollback:** each phase is a self-contained commit; revert the merge to restore the builder + the
re-export (the SAM author is untouched, so restoring a Flask builder never creates a zero-writer row —
it only re-adds an unused/unwired builder). No data rollback is involved in the *code* deletion; the
data rollback net (`members.*` params) is spent separately at the `--delete-mysql` step (Req 1.3).

## 11. CI/CD (steering `43-cicd-deploys.md`)

- Branch→env: `test`→TEST, `main`→PRODUCTION. This change touches `backend/src/**`,
  `backend/scripts/**`, `sam/**`, and `.github/workflows/**`; the deploy workflows those paths trigger
  (`deploy-*`) run via the codified `samconfig.toml` / OIDC pipeline. No hand-typed deploy.
- Per-PR gates: CodeQL + GitGuardian; Backend CI + the guard (until Phase 4 de-wires it); nightly Full
  Test Suite. The Phase 4 workflow edit is its own reviewed change.
- Production release: `test → main` via a reviewed merge commit (spec-02 Task 8.3), never a direct
  push to `main`.

## 12. Decisions & open items

- **D-1 (decided):** four sequenced phases, not one big deletion — honors the per-record gate.
- **D-2 (decided):** relocate `_scope_config_version` rather than keep the facade for scopegrant.
- **D-3 (open, resolve at Phase 4):** delete vs re-target the authorship guard (design §8 recommendation:
  delete).
- **D-4 (open, resolve at Phase 1):** exact boundary of the `test_config_roundtrip_props.py` rewiring —
  whether it is one Phase-1 change or split fields/scope legs across Phases 1–2 (whichever keeps a merged
  phase green).
- **D-5 (informational):** `.aws-sam/build/` copies are build output; ignored by every grep in Req 8.1.

## 13. Cross-references

- Requirements: `requirements.md` (this folder). Tasks: `tasks.md` (this folder).
- Prior spec: `Members/_archive/02 - members-config-sam-owned-write-path`.
- Backlog origin: `myBacklog/spec02-config-builder-end-of-band-cleanup.md`.
- Steering: `35`, `38`, `39`, `40`, `41`, `43`.
- Code: facade chain `backend/src/services/_projection_config_{builders,common}.py`,
  `_projection_{fields,scope,mail}_builder.py`; kept `_projection_scopegrant.py`;
  scripts `backend/scripts/migrate_config_{fields,scope,mail}_to_sam.py`,
  `backend/scripts/check_projection_config_authorship.py`.