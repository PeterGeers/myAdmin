# Requirements Document

## Years-member rejoin support — prior tenure via `previous_years`

- Status: **In Progress** — Phase 7 verified; PR #310 green; production gate 7.4 pending; Phases 8–9
  remain.
- Area: Members — `.kiro/specs/Members/51 - years-member-rejoin/`.
- Origin: [`yrs-member-earlier-members.md`](yrs-member-earlier-members.md) (moved here from
  `myBacklog/`) — the backlog note and its chosen variant (A: admin-entered previous years, no
  accumulation machinery).
- Precedent / companion: `.kiro/specs/Members/_archive/50 - memberships/` — the last Members
  calculated-field feature (registry extension → read-path enrichment → resolved-config surface →
  paired tests). This spec follows the same shape.
- Governing steering: `35-sam-module-architecture-sam.md` (module layering; the module owns its own
  item shapes), `38-sam-module-field-config.md` (the Fixed / Calculated / Parameter field model),
  `39-backend-data-access-sam-dynamodb.md` (single-table item shapes), `32-frontend-ui.md`
  (config-driven admin forms), `34-backend-testing.md` / `33-frontend-testing.md` (paired tests),
  `40-spec-workflow.md` (this document set + all-planes rule), `43-cicd-deploys.md` (quality gates
  and branch→env deploys).
- Grounding code (verified in the current tree):
  - `sam/members/domain/calculated_fields.py` — `_coerce_nonneg_int`, `_reference_date`,
    `_derive_years_member`, the `years_member` entry in `CALCULATED_FIELDS`.
  - `sam/members/domain/fixed_field_registry.py` — `MEMBERSHIP_FIELDS` (`status`, `joined_date`,
    timestamps).
  - `sam/members/domain/fixed_field_validation.py` — `_validate_value`, `validate_fixed_fields`.
  - `sam/members/domain/_membership_reads.py` — `_enrich_calculated`, `list_members`,
    `list_members_page`, `get_member`.
  - `sam/members/domain/_membership_writes_crud.py` — `update_member` (partial deep-merge) and
    the `_sanitize_write_payload` seam.
  - `sam/members/domain/_membership_writes_application.py` +
    `_membership_writes_validation.py` — the public-application strip list
    (`APPLICATION_SERVER_SET_MEMBERSHIP_KEYS`).
  - `sam/members/handler/routes_table_member.py` — `PUT /members/{member_id}` (`update_member`).
  - Frontend: `frontend/src/components/members/fieldForm.ts` (config-driven modals),
    `frontend/src/components/members/fieldValue.ts`, `frontend/src/locales/{en,nl}/admin.json`,
    `frontend/src/__tests__/membersConfig-translations.test.ts`.
- **Starting point (important):** the derivation half of this backlog is ALREADY in `HEAD` —
  `_derive_years_member` reads `membership.previous_years` and `_reference_date` freezes a closed
  period via `leaving_date` (introduced by commit `f6e97abf2`). That code is currently
  **un-declared, un-validated, un-surfaced and untested** for `previous_years`. This spec formalizes
  the feature end to end; implementation COMPLETES and hardens the existing derivation rather than
  rebuilding it.

## Introduction

`membership.years_member` is a Members **calculated field**: derived on read, never stored. Today its
core is `reference.year - joined_date.year`. When a member leaves (`status = left`, or `lapsed`) and
rejoins with a new `joined_date`, the earlier tenure is lost — a 2026 rejoin derives `0` where the
truthful answer is "years served before + 0 so far".

Prior tenure cannot be re-derived once `joined_date` is overwritten, so at least one value MUST be
persisted. The **chosen** solution (backlog Variant A) stores **one admin-entered non-negative
integer** — `membership.previous_years` — on the existing member item:

```
years_member = previous_years + (reference.year - joined_date.year)
```

That is the minimum-necessary record under AVG/GDPR: one integer, no per-period epochs, no event
log, no history table, and no leave-time accumulation machinery. The member administration supplies
the prior-years figure at rejoin as their own judgement; the platform only adds the current tenure.

## Glossary

- **Tenure / years member** — `membership.years_member`, the read-only calculated field expressing
  whole years of membership.
- **Current tenure** — `reference.year - joined_date.year` for the membership period currently on
  the record (whole-year difference, not an exact-anniversary count — the existing semantics).
- **Prior tenure** — the years served in one or more earlier, now-closed membership periods.
- **`previous_years`** — `membership.previous_years`; the single non-negative integer holding the
  member's **total prior tenure**. The administrator sets or changes it at any time through the member
  CRUD. It is stored as canonical decimal text (the field model has no integer type), never derived
  and never incremented by the system.
- **Rejoin** — an update that moves a member from a platform-recognised **closed** status
  (`left` / `lapsed`, case-insensitive, trimmed) to `active` **and** changes `joined_date` to the
  new period's start. (Statuses are a tenant-open enum; `left` / `lapsed` are the two codes the
  platform's derivation treats as closed.)
- **Closed status** — `left` / `lapsed`. Used by `_reference_date` to freeze a closed period at
  `leaving_date` when that value exists.
- **`leaving_date`** — an optional tenant/overlay membership field. When present, a closed period's
  tenure is frozen at it. This feature neither introduces nor requires it.
- **Fixed field** — platform-owned, identically named for every tenant, stored first-class in the
  `personal` / `membership` bucket (`FixedField`). `previous_years` becomes a Fixed field.
- **Calculated field** — derived on read, never stored (`CALCULATED_FIELDS`). `years_member` remains
  Calculated.
- **Admin-entered, not system-accumulated** — the platform never adds tenure when a member leaves or
  lapses; only the administrator's `previous_years` value carries prior tenure across a rejoin.
- **Resolved config** — `GET /members/field-config`: the fixed registry ⊕ tenant overlay ⊕ calculated
  fields. Adding a Fixed field automatically surfaces it here.
- **Member item** — the bare `member#<member_id>` DynamoDB item in the module table
  (`sam-members` / `test_sam-members`); it carries the `personal` and `membership` buckets. No new
  item type, table, or index is introduced.

## Guiding principles (settled — the requirements enforce them)

1. **One necessary integer.** Prior tenure is one admin-entered non-negative integer on the existing
   member item. No history table, event log, per-period child items, or accumulation job.
2. **Admin judgement, not system accumulation.** The administrator supplies the total prior tenure at
   rejoin. The system never infers, increments, or reconstructs it.
3. **Derived on read.** `years_member` stays a pure Calculated field; it is never stored and never
   creates a second source of truth.
4. **Minimum necessity (AVG/GDPR).** One integer, co-located with the member record it belongs to, is
   erased when the member record is erased. No extra retention clock or separate store is added.
5. **Backward compatible.** An absent `previous_years` reads as `0`; members who never rejoined keep
   exactly today's `years_member`. No data migration or backfill is required.
6. **Generic + multi-tenant.** No tenant-specific code; the field is platform-fixed, tenant-scoped by
   the enclosing member item.
7. **All planes or it is not done.** Registry + derivation + write path + public boundary + read
   path + admin UI + i18n + docs + paired tests land in the SAME change.

## Requirements

### R1 — Prior tenure survives a rejoin

**User story:** As a membership administrator, I want to enter a member's earlier years of membership
when they rejoin, so that their total tenure is correct without reconstructing history.

#### Acceptance criteria

1. `membership.previous_years` SHALL hold the member's total prior tenure in whole years, entered by
   the administrator (default `0` when absent).
2. The derived `membership.years_member` SHALL equal `previous_years` + current tenure.
3. Prior tenure SHALL need no retained prior `joined_date`, `member_id`, or per-period record: the
   single `previous_years` value plus the current `joined_date` SHALL be sufficient, stored on the
   existing member item (no history table, event log, or per-period child items).

**Validates:** the backlog's core requirement ("Years-Member Update (Rejoin Support)").

### R2 — Derivation contract (`years_member`)

**User story:** As the platform, I want one deterministic, pure derivation for tenure, so that every
read surface shows the same number and a missing input never raises.

#### Acceptance criteria

1. `_derive_years_member(record, *, today=None)` SHALL return
   `previous_years + (reference.year - joined_date.year)` when `joined_date` is a valid ISO date and
   the current term is non-negative.
2. `previous_years` SHALL be coerced with the existing `_coerce_nonneg_int` semantics: absent, null,
   blank, non-integer text, and negative stored values SHALL be treated as `0` **on read** (read
   robustness), never raise.
3. WHEN `joined_date` is missing, blank, malformed, or in the future relative to the reference date,
   THEN the derivation SHALL return `None` (the field is omitted), never a negative number and never
   a raise.
4. The reference date SHALL be `leaving_date` for a closed membership (`left` / `lapsed`, trimmed and
   case-insensitive) when `leaving_date` is a valid ISO date; otherwise it SHALL be `today` (or the
   supplied `today`). This preserves the existing closed-period freeze.
5. Current-tenure semantics SHALL remain the whole-year difference (`ref.year - joined.year`), NOT an
   exact anniversary computation. This feature SHALL NOT change that rule.
6. The calculated registry entry for `years_member` SHALL declare its dependency set as
   `membership.joined_date` **and** `membership.previous_years` (so dependency/impact analysis is
   truthful). Its key, group (`membership`), type (`string`), label (`{nl: "Jaren lid", en: "Years
   member"}`), order (`45`), and read-only Calculated nature SHALL remain unchanged.
7. `compute_calculated_fields()` and `_enrich_calculated()` SHALL produce the enriched value without
   any additional database read; `previous_years` travels on the member item that is already loaded.

**Validates:** backlog "Solution Architecture → Variant A" and "Implementation sketch" 1–3.

### R3 — Data minimisation (AVG/GDPR): one integer, no history

**User story:** As the data controller, I want prior tenure stored as the minimum necessary value, so
that rejoined members are handled correctly without retaining more personal data than needed.

#### Acceptance criteria

1. The feature SHALL store **one** non-negative integer per member (`previous_years`) on the existing
   `member#<member_id>` item. It SHALL NOT create a history table, event log, per-period child items,
   snapshots, or a second accumulated-years attribute.
2. No write machinery SHALL accumulate tenure on a leave/lapse transition: there SHALL be no
   status-change side effect that computes or increments `previous_years`, and no lifecycle engine.
3. `previous_years` SHALL be co-located with the member record it belongs to and SHALL have the same
   lifecycle: deleting/erasing the member record deletes it; there is no independent retention clock
   or purpose.
4. The field SHALL contain no identifying data beyond the integer (it is the administrator's tenure
   judgement, not a link to an archived person record).
5. The existing legal basis and retention rules for member records SHALL be unchanged by this
   feature.
6. The design SHALL explicitly reject the history/archive variants (backlog B, C, D) for this scope,
   recording that choosing them would require per-period retention, a retention clock, and additional
   erasure handling.

**Validates:** backlog "Constraint (AVG/GDPR)" and "AVG Compliance Checklist".

### R4 — Fixed-field declaration, type, and validation

**User story:** As a platform maintainer, I want `previous_years` declared in the authoritative field
registry with a clear type and validation, so that it is storable, editable, validated and visible
like every other platform field.

#### Acceptance criteria

1. `previous_years` SHALL be a `FixedField` in `MEMBERSHIP_FIELDS` with: `key="previous_years"`,
   `group=FieldGroup.MEMBERSHIP`, `type=FieldType.STRING` (canonical decimal text; the model has no
   integer type), `required=False`, `label={"nl": "Eerdere lidmaatschapsjaren", "en": "Previous
   membership years"}`, and `order=41` (immediately after `joined_date` at 40).
2. A present, non-blank value SHALL be validated as a **non-negative integer**: after trimming
   surrounding whitespace it SHALL consist only of ASCII digits (`^[0-9]+$`). `0` SHALL be valid;
   leading zeros SHALL be tolerated on read (coerced by `_coerce_nonneg_int`).
3. A non-string value SHALL be rejected with the existing `VALIDATION_MUST_BE_A_STRING` code; a
   negative, decimal, signed, or non-numeric value SHALL be rejected with a new
   `VALIDATION_MUST_BE_NON_NEGATIVE_INTEGER` (`errors.validation.mustBeNonNegativeInteger`) code. The
   error SHALL be keyed `membership.previous_years` in the existing `FieldValidationError` /
   `MemberValidationError` map (HTTP 422 per the API error standard).
4. A blank string or `null` SHALL mean "not set" for this optional field and SHALL be valid; the
   derivation then uses `0`.
5. Because `validate_fixed_fields` iterates `FIXED_FIELDS`, the new field SHALL be validated on both
   create and update paths automatically once declared; no handler change is required for type
   validation.
6. The classification-table traceability contract SHALL be updated: `previous_years` becomes a new
   **Fixed** row in the encoded table in
   `sam/tests/test_field_classification_traceability.py`; the Fixed-rows ⇄ `FixedField` mapping must
   stay total in both directions.
7. The calculated key ⇄ fixed key collision guard SHALL remain green (fail-fast at import).

**Validates:** steering `38-sam-module-field-config.md` (Fixed field model) and backlog "Files
involved" / "Implementation sketch" steps 1–3.

### R5 — Write path: the administrator enters one integer

**User story:** As a membership administrator, I want to add or change the prior-years value on a
member record and save it, so that tenure is a single ordinary field edit.

#### Acceptance criteria

1. `membership.previous_years` SHALL be an ordinary optional field on the member record, settable and
   changeable through the member CRUD (`create_member` / `update_member`), and SHALL persist on the
   member item through the existing write path; no schema change and no extra write step.
2. A present value SHALL be validated by the fixed-field rules (R4); an invalid value SHALL fail the
   update atomically (HTTP 422).
3. An absent or blank value SHALL mean `0` (no prior tenure), consistent with R2.2.
4. The administrator SHALL be able to set or change it at any time through `update_member` — not only
   on create/import, and independent of `status` or `joined_date`. Import writers MAY also set it.
5. The public application and self-service paths SHALL be unable to set it: `previous_years` is added
   to `APPLICATION_SERVER_SET_MEMBERSHIP_KEYS` (stripped), and `update_member` keeps
   `self_service=False`.

**Validates:** backlog "Variant A" simplification and steering `30-backend-api-flask-mysql.md` /
`35-sam-module-architecture-sam.md` (domain owns enforcement).

### R6 — Read path, enrichment, and resolved config

**User story:** As a consumer of the Members API, I want every member read to show the complete
tenure — prior periods plus current — without extra calls or client math.

#### Acceptance criteria

1. `list_members`, `list_members_page`, `get_member` and the self-service member read SHALL enrich
   the returned member via `_enrich_calculated`, merging `membership.years_member` computed from the
   member's own `previous_years` + current tenure.
2. A member with `previous_years` absent SHALL produce the same `years_member` as today for a
   never-rejoined member (default `0`), byte-for-byte in resolved shape.
3. WHEN the derivation yields `None` (no valid `joined_date`, or a future join), the calculated key
   SHALL be omitted from the enriched record (existing behavior), never emitted as `null`.
4. `GET /members/field-config` SHALL surface BOTH:
   - `membership.previous_years` as a **fixed**, editable, optional `string` field with group
     `membership`, order `41`, and the R4 labels; and
   - `membership.years_member` as the read-only **calculated** `string` field (unchanged), whose
     declared inputs include `membership.previous_years` (R2.6).
5. The resolved config SHALL not require any frontend-specific registration: the field resolver
   builds it from `FIXED_FIELDS`; the only work is keeping the locked resolved-config baselines and
   the i18n key set in step (R7/R10).
6. Enrichment SHALL add **zero** additional database reads: `previous_years` is part of the item the
   repository already returns; the N-member list path SHALL issue the same number of reads as before.
7. The resolved field SHALL not be a scope dimension and SHALL not alter scope filtering.

**Validates:** backlog "Files involved → `_membership_reads.py` / frontend `fieldValue.ts`" and the
50-memberships read-path precedent.

### R7 — Admin UI and i18n (frontend plane)

**User story:** As a membership administrator, I want the previous-years value editable next to the
join date in the member modal, so that a rejoin is one understandable edit rather than an API call.

#### Acceptance criteria

1. The Members **edit** modal SHALL render `previous_years` as an editable field in the `membership`
   functional section, immediately after `joined_date` (resolved `order=41`). This SHALL follow the
   existing config-driven form (`editableFields` / `groupFieldsBySection`); no per-field hardcoding in
   the modal.
2. The Members **view** modal SHALL display it when present (as an ordinary fixed field).
3. The field SHALL render through the existing config-driven string input (no field-specific
   renderer). A numeric input hint (`inputMode="numeric"`) MAY be used as a convenience; validation
   SHALL remain server-authoritative (R4/R5); the client SHALL not be the authority.
4. Shipped labels SHALL be seeded in BOTH languages under the existing scheme
   (`admin:membersConfig.field.previous_years`):
   - `en`: `"Previous membership years"`
   - `nl`: `"Eerdere lidmaatschapsjaren"`
   and the hand-transcribed `EXPECTED_FIELD_KEYS` in
   `frontend/src/__tests__/membersConfig-translations.test.ts` SHALL include `previous_years`
   (completeness + EN/NL parity + no-undeclared-key guards stay green).
5. A new validation code leaf `errors.validation.mustBeNonNegativeInteger` SHALL be added to
   `frontend/src/locales/en/errors.json` and `frontend/src/locales/nl/errors.json` so the 422 code
   resolves to a localized message.
6. `years_member` SHALL remain a read-only calculated column (existing behavior:
   `valueFor` stringifies the numeric value); no change to the column chooser / filter / CSV
   framework is required. Adding a test that the calculated value still renders as text is in R10.
7. No public/application form SHALL render `previous_years` (it is not `application_visible`, and the
   public edge strips it — R5.5).

**Validates:** steering `32-frontend-ui.md` (config-driven modals, i18n label scheme) and backlog
"Files involved → frontend".

### R8 — Backward compatibility, item shape, and migration

**User story:** As an operator, I want this change to be a no-drama deploy — no data migration, no
changed table or index — so that existing members and tenants are untouched.

#### Acceptance criteria

1. Existing member items without `previous_years` SHALL read as prior tenure `0`; `years_member` for
   every member that never rejoined SHALL be unchanged.
2. The change SHALL require **no** DynamoDB schema change, table/index/IAM change, backfill,
   migration script, or default write to existing items.
3. `previous_years` SHALL live in the existing `membership` bucket of the bare
   `member#<member_id>` item; no new item type (`membership#`, history#, etc.) SHALL be introduced.
4. The added attribute SHALL be a small integer string, well within the item-size limits; it SHALL NOT
   affect the `name_dob_index` sparse-index keys or stream `entity_type` filters.
5. Existing members that are currently `left` / `lapsed` SHALL remain readable; `previous_years` is
   optional on any edit.
6. Import/onboarding writers that do not know the field SHALL keep working (absent = 0). Any writer
   that wants to seed prior tenure MAY send it (R5.4); administrators can change it later through the
   member CRUD.

**Validates:** backlog "Constraint (AVG/GDPR)" + minimal-storage rationale; steering
`39-backend-data-access-sam-dynamodb.md` (single-table shapes).

### R9 — Multi-tenancy, authorization, and privacy boundaries

**User story:** As the platform, I want the field to inherit the member's tenant and permission
boundaries, so that tenure data cannot leak across tenants or to the wrong caller.

#### Acceptance criteria

1. `previous_years` SHALL be tenant-scoped solely by the enclosing member item's `tenant_id`
   partition; it SHALL carry no tenant key, `member_id`, or identity of its own.
2. No `if tenant == …` branch and no tenant-specific field key SHALL be introduced; the field is
   platform-fixed and generic (steering 35 / 38).
3. Reads SHALL continue to enforce the caller's per-dimension scope and self-service rules BEFORE
   enrichment; writing SHALL require the existing `CAP_MEMBERS_WRITE` capability and scope
   authorization (`update_member`). No capability changes.
4. `previous_years` SHALL NOT become a scope dimension, a filterable authorization input, or an
   analytics grouping key by virtue of this feature.
5. GDPR erasure of a member SHALL remove `previous_years` with the member item; no separate erasure
   path or tombstone is added.
6. Application (public) and self-service callers SHALL be unable to write it (R5.5); reading it
   via the admin/self-service member read is acceptable as ordinary membership data.

**Validates:** steering `35-sam-module-architecture-sam.md` (tenancy) and `22-authentication.md` /
`30-backend-api-flask-mysql.md` (capability edge).

### R10 — Tests (paired per plane)

**User story:** As a maintainer, I want a failing test for every behavior this feature adds, on both
planes, so that the field and derivation cannot regress silently.

#### Acceptance criteria

1. **Derivation unit tests** (`sam/tests/test_calculated_fields.py`) SHALL cover:
   prior + current (`previous_years="4"`, joined 2020, ref 2025 → `9`); `previous_years=0` (unchanged);
   closed membership frozen at `leaving_date`; malformed/negative `previous_years` → treated as `0`;
   future `joined_date` → `None`; missing group → `None`.
2. **Fixed-field validation tests** (`sam/tests/test_fixed_fields.py`) SHALL cover `"0"`, `"7"`,
   `" 12 "` accepted; `-1`, `"1.5"`, `"+3"`, `"abc"`, and non-string rejected with the R4 codes;
   blank/null accepted as unset; create vs partial semantics.
3. **Write-path tests** (e.g. a focused new `sam/tests/test_years_member_rejoin.py`) SHALL cover:
   setting `previous_years` on a member update persists it and the read path derives `previous +
   current`; an absent value reads as `0`; an invalid value → `422` and nothing persisted;
   `create_member` (with/without the field) and `update_member` both accept and set it; the
   administrator can change it at any time.
4. **Public-boundary test** SHALL prove a public application body containing `previous_years` does not
   persist it (strip list), alongside the existing stripped keys.
5. **Read-path tests** SHALL prove `list_members` / `get_member` return the enriched
   `membership.years_member` for a rejoined member and no extra repository reads are introduced.
6. **Resolved-config tests** SHALL update the locked baselines in `sam/tests/test_field_resolver.py`
   to include `membership.previous_years` (fixed, `string`, optional, order 41) and keep
   `years_member`'s entry unchanged.
7. **Traceability test** SHALL add the Fixed row (R4.6) and stay total both ways.
8. **Frontend tests** SHALL cover: `EXPECTED_FIELD_KEYS` includes `previous_years` and both locale
   files carry the label; `errors.validation.mustBeNonNegativeInteger` present in en+nl;
   `fieldValue.test.ts` still stringifies `years_member`; a form-model test showing the field is
   editable and ordered after `joined_date`.
9. Every phase SHALL name the exact pytest / vitest command and be green before moving on
   (steering `34-backend-testing.md`, `33-frontend-testing.md`).
10. The full Members SAM suite and the frontend suite SHALL be green at completion, including the
    nightly Full Test Suite expectation.

**Validates:** steering `34-backend-testing.md` / `33-frontend-testing.md`; backlog "Acceptance
criteria" tests.

### R11 — Documentation and CI/CD

**User story:** As an operator and future maintainer, I want the field documented and the delivery
path explicit, so that the change is releasable through the normal pipeline with no manual step.

#### Acceptance criteria

1. `sam/members/docs/data-model.md` SHALL document `membership.previous_years` (one admin-entered
   integer, rejoin semantics, no history) and the derived `years_member` formula.
2. `sam/members/docs/config-guide.md` SHALL gain a plain-language "Rejoining a member" section: set the
   new join date, set the previous years, set status active.
3. The `tasks.md` SHALL carry the CI/CD surface per steering `43-cicd-deploys.md`: per-PR quality
   gates (CodeQL + GitGuardian); nightly Full Test Suite; Backend/Frontend CI when re-enabled; the
   `test`→TEST and `main`→PRODUCTION deploy path; the deploy workflows these paths trigger
   (`deploy-sam-members`, `deploy-frontend`); codified `samconfig.toml` / OIDC — never a hand-typed
   deploy; and the `test`→`main` promotion as the production gate.
4. The spec SHALL state that this feature introduces **no** new workflow, `samconfig.toml` parameter,
   IAM statement, table, index, or route; the CI/CD task is therefore a verification of the existing
   path, not new plumbing. If implementation discovers a needed change, it SHALL become its own task.
5. End-user documentation SHALL be updated per
   `.kiro/specs/Common/end-user-documentation/` if the Members manual covers rejoin/tenure; the tasks
   SHALL include the check and the section.
6. Completion SHALL follow steering `40-spec-workflow.md`: flip `.config.kiro` `status` to `done`,
   update the Members area README, and archive with `git mv` only after the release ships.

**Validates:** steering `40-spec-workflow.md`, `43-cicd-deploys.md`, and the all-planes rule.

### R12 — Out of scope (explicit)

The following SHALL NOT be built by this spec:

1. A membership-history table, event log, snapshot store, or any per-period retention (backlog
   Variant B).
2. The UUID-archive model with purged contacts and retained period metadata (backlog Variant C).
3. Using multiple `member#<id>#membership#<mid>` child items to reconstruct tenure (backlog Variant
   D) — those items exist for other membership data and are not read by this derivation.
4. Automatic tenure accumulation on `left` / `lapsed`, a lifecycle/status-transition engine, or any
   leave-time write.
5. Introducing `leaving_date` as a platform Fixed field or requiring it; the existing optional
   overlay behavior is preserved only where the value already exists.
6. Billing, fees, payments, invoices, or `membership_fee` changes.
7. Exact-anniversary tenure math; the whole-year difference rule is unchanged.
8. Backfilling prior tenure for members already rejoined before this feature ships (the administrator
   can correct a record by editing `previous_years`).
9. A dedicated tenure report, analytics set, or column-chooser special case.

## Traceability — backlog → requirements

| Backlog item | Requirement |
| --- | --- |
| "Years-Member Update (Rejoin Support)" requirement | R1 |
| "Key insight" — prior tenure must be persisted | R1.3, R3.1 |
| "Constraint (AVG/GDPR)" | R3 |
| "Variant A — Admin-entered previous years (chosen)" | R1, R4, R5 |
| "Variant B/C/D (not chosen)" | R3.6, R12.1–R12.3 |
| "Files involved" — `calculated_fields.py` | R2 |
| "Files involved" — `_membership_reads.py` | R6 |
| "Files involved" — `fixed_fields.py` | R4 |
| "Files involved" — frontend `fieldValue.ts` / `valueFor()` | R7 |
| "Files involved" — `table_design.py` / lifecycle | R3.1, R8.2–R8.3 |
| "Implementation sketch" 1–3 | R2, R4, R5 |
| "Acceptance criteria" — rejoined = prior + current | R1.2, R10.1 |
| "Acceptance criteria" — no historic data | R3, R8 |
| "Acceptance criteria" — existing tests pass | R10.6, R10.8 |

## Open decisions

None. The backlog's choice (Variant A) is adopted. The only refinement recorded is the string encoding
of the integer (R4.1, because the fixed-field model has no integer type), a consequence of the chosen
variant, not a new variant. The field is a plain admin-entered value: no transition detection or
accumulation is part of this spec.
