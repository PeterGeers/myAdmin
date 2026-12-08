# Design — Years-member rejoin support (`previous_years` + current tenure)

- Status: **In Progress** (Phase 7 verified; PR #310 green; production gate 7.4 pending; Phases 8–9 remain).
- Area: Members — `.kiro/specs/Members/51 - years-member-rejoin/`.
- Companion requirements: [`requirements.md`](requirements.md) (R1–R12).
- Origin: [`yrs-member-earlier-members.md`](yrs-member-earlier-members.md) (moved from
  `myBacklog/`; Variant A).
- Precedent: `.kiro/specs/Members/_archive/50 - memberships/` (calculated-field registry + read-path +
  resolved-config + paired tests).
- Governing steering: `35-sam-module-architecture-sam.md`, `38-sam-module-field-config.md`,
  `39-backend-data-access-sam-dynamodb.md`, `30-backend-api-flask-mysql.md`, `32-frontend-ui.md`,
  `34-backend-testing.md`, `33-frontend-testing.md`, `40-spec-workflow.md`, `43-cicd-deploys.md`.

## Overview

`years_member` becomes the sum of **one admin-entered prior-tenure integer** and the **current
period's whole-year tenure**:

```
years_member = previous_years + (reference.year - joined_date.year)
```

`previous_years` is a new platform **Fixed** field on the `membership` bucket of the bare
`member#<member_id>` item. `years_member` stays a **Calculated** field, derived on read. There is no
history table, no per-period retention, no leave-time accumulation, and no new table/index/route.

## Decision

**Adopt backlog Variant A** (admin-entered previous years, simplified). It is the only variant that
retains no per-period history while still preserving tenure across a rejoin:

| Variant | What is stored | Why rejected / chosen |
| --- | --- | --- |
| **A — admin-entered integer** | One non-negative integer on the member item | **CHOSEN.** Minimal AVG footprint; no accumulation machinery; admin's judgement is authoritative. |
| B — full history/event log | Per-period epochs | Rejected: per-period retention; highest AVG risk (R3.6, R12.1). |
| C — UUID archive | Period metadata on a pseudonymous record | Rejected: still personal data; needs a retention clock and separate erasure path (R12.2). |
| D — multiple `membership#` child items | Per-period items | Rejected for tenure reconstruction: read path would Query the prefix; no history requirement (R12.3). |

No extra machinery is added: prior tenure is an ordinary admin-entered field. If the administrator
does not enter a value, it reads as `0`; the platform does not detect a rejoin, infer, or accumulate
tenure.

## Current state and the remaining work (verified against `HEAD`)

The derivation was introduced by commit `f6e97abf2` and already implements
`previous_years + current` with a closed-period freeze:

```python
# sam/members/domain/calculated_fields.py (current HEAD)
def _derive_years_member(record, *, today=None):
    m = _membership(record)
    joined = _parse_iso_date(m.get("joined_date"))
    if joined is None:
        return None
    prev = _coerce_nonneg_int(m.get("previous_years"), default=0)
    ref = _reference_date(m, today)
    current = ref.year - joined.year
    return prev + current if current >= 0 else None
```

Everything around it is missing. This design completes it; it does **not** rewrite the derivation.

| Gap | Current state | Change |
| --- | --- | --- |
| Fixed-field declaration | `previous_years` is not in `MEMBERSHIP_FIELDS`; the write layer can persist it but no config/validation exists | Add the `FixedField` (R4) |
| Value validation | `_validate_value` has no integer rule | Add non-negative-integer validation + error code (R4) |
| Dependency declaration | `years_member.inputs == ("membership.joined_date",)` | Add `membership.previous_years` (R2.6) |
| Public boundary | `previous_years` is not in the strip list | Add it to `APPLICATION_SERVER_SET_MEMBERSHIP_KEYS` (R5.5) |
| Resolved config surface | works automatically once declared, but locked baselines/i18n are stale | Update baselines + i18n key set (R6/R7/R10) |
| Tests | no tests mention `previous_years` | Paired tests per plane (R10) |
| Docs | no doc mentions the field | `data-model.md` + `config-guide.md` (R11) |

## Data model

### Item shape (unchanged table, one new attribute)

```
PK  tenant_id
SK  member#<member_id>            (bare member item — the only item touched)

{
  "tenant_id": "<tenant>", "member_id": "<uuid>", "entity_type": "member",
  "personal":  { ... },
  "membership": {
     "member_number": ..., "status": "active", "membership_type": ...,
     "joined_date": "2026-01-01",
     "previous_years": "6"        <-- NEW, optional, canonical decimal text
     "created_at": ..., "updated_at": ...
  }
}
```

- No new item type, table, index, or stream filter. `previous_years` rides the existing item.
- The child `member#<id>#membership#<mid>` items remain untouched by this feature.
- `name_dob_index` stays sparse (no new key attributes).

### Fixed-field definition (new)

| Attribute | Value |
| --- | --- |
| key | `previous_years` |
| dotted key | `membership.previous_years` |
| group / storage bucket | `membership` |
| type | `string` (canonical decimal text — the model has no integer type) |
| required | `False` |
| label | `{ "nl": "Eerdere lidmaatschapsjaren", "en": "Previous membership years" }` |
| order | `41` (after `joined_date` 40, before `years_member` 45) |
| functional group | default `membership` |
| application attributes | all default (`application_visible=False`, …) |
| show_when | none |

### Calculated-field registry (amended)

| Attribute | Value |
| --- | --- |
| key | `years_member` (unchanged) |
| group | `membership` (unchanged) |
| type | `string` (unchanged) |
| label | `{ "nl": "Jaren lid", "en": "Years member" }` (unchanged) |
| order | `45` (unchanged) |
| inputs | `("membership.joined_date", "membership.previous_years")` (**amended**) |
| compute | `_derive_years_member` (unchanged) |

### Validation rules (`_validate_value`, extended)

| Input | Result |
| --- | --- |
| absent / key missing | valid (optional) |
| `None` | valid (clear/unset) |
| `""` / `"   "` | valid (unset) |
| `"0"` | valid |
| `"7"`, `" 12 "` | valid (trim then digits) |
| leading zeros, e.g. `"007"` | valid; coerced to `7` on read |
| non-string (int `7`, bool, list, dict) | `VALIDATION_MUST_BE_A_STRING` |
| `"-1"`, `"+3"`, `"1.5"`, `"1 2"`, `"abc"` | `VALIDATION_MUST_BE_NON_NEGATIVE_INTEGER` |

The check belongs in `sam/members/domain/fixed_field_validation.py::_validate_value`, guarded by the
field's key/format so generic STRING fields are unaffected. A `FieldFormat` checker token is a viable
alternative, but the hardcoded `member_number_format` precedent shows a single field rule does not
need the full format registry; the design keeps the check local and explicit.

The new error constant:

```python
# sam/members/domain/error_codes.py
VALIDATION_MUST_BE_NON_NEGATIVE_INTEGER = "errors.validation.mustBeNonNegativeInteger"
```

with locale leaves in `frontend/src/locales/{en,nl}/errors.json`.

## Derivation algorithm

```
input: member record, today?

membership = record.membership (or {})
joined = parse_iso_date(membership.joined_date)
if joined is None: return None

previous = coerce_nonneg_int(membership.previous_years)   # absent/invalid → 0
reference = leaving_date when status ∈ {left, lapsed} and leaving_date parses
            else (today ?? date.today())

current = reference.year - joined.year
return None if current < 0 else previous + current
```

**Reference-date choice.** For a closed membership with a tenant `leaving_date`, the closed period is
frozen; otherwise "today" advances the figure. Because the administrator supplies the total at
rejoin, the precision of the closed-period display is a convenience, not the source of truth.

**Whole-year semantics.** The feature preserves the existing `ref.year - joined.year` rule (e.g. a
2020-12 join shows `5` on 2025-06-15). Exact-anniversary math is out of scope (R12.7).

### Worked examples (must hold)

| Scenario | `joined_date` | `previous_years` | Status / `leaving_date` | Reference | Result |
| --- | --- | --- | --- | --- | --- |
| Never rejoined | 2015-03-01 | absent | active | 2026-06-15 | `11` |
| Rejoined once | 2024-02-01 | `"6"` (2012-04 → 2018-09) | active | 2026-06-15 | `6 + 2 = 8` |
| Second rejoin | 2026-01-01 | `"8"` (all prior periods) | active | 2026-06-15 | `8 + 0 = 8` |
| Closed period, frozen | 2015-05-01 | `0` | left, `leaving_date=2021-06-30` | 2021-06-30 | `6` |
| Closed period, no `leaving_date` | 2015-05-01 | `0` | left | 2026-06-15 | `11` (until rejoin corrects) |
| Future join | 2030-01-01 | `"6"` | active | 2026-06-15 | `None` |
| Legacy malformed prior | 2020-01-01 | `"-3"` | active | 2026-06-15 | `0 + 6 = 6` |

## Write path

### API contract — member CRUD (`POST /members` / `PUT /members/{member_id}`)

A rejoin is expressed as ordinary field edits (a new `joined_date`, `status`, and `previous_years`);
the body shape is unchanged and no combination is special-cased. The existing partial-update body
carries the nested `membership` object:

```json
{
  "membership": {
    "status": "active",
    "joined_date": "2026-01-01",
    "previous_years": "6"
  }
}
```

- The patch is merged over the existing record by `_deep_merge`; the repository `save_member` writes
  the existing bare member item. No schema/serializer change.
- The administrator can set or change the field at any time through the member CRUD (`create_member`
  and `update_member`), independent of status or `joined_date`; import writers may include it.
- The field is ordinary membership data: the platform does not detect a rejoin, does not require the
  key on any transition, and does not compute prior tenure. An absent value means `0`.

### Persistence

`create_member` / `update_member` already have everything needed: `_sanitize_write_payload` keeps the
key, `_deep_merge` applies it over the existing record, `_validate_member_record` validates it through
the fixed registry (R4; `partial=False` on create, `partial=True` on update), and `save_member` writes
the member item.
No domain write branch or lifecycle hook is added. The administrator can set or change the field on any
member edit — no `status`/`joined_date` combination is required.

Order inside `update_member` (unchanged):

1. Load existing member (tenant-scoped) → 404 if absent.
2. Authorize the write against the existing record (scope / 403).
3. `patch = _sanitize_write_payload(body)`, `merged = _deep_merge(existing, patch)`.
4. Authorize on the merged record (scope cannot move out).
5. `_validate_member_record(..., partial=True)` → fixed-field validation (including the R4 integer
   rule), overlay enum checks, membership-type reference, tenant hook.
6. `save_member`.

### Public application boundary

`_membership_writes_validation.APPLICATION_SERVER_SET_MEMBERSHIP_KEYS` currently holds
`{"status", "member_number", "created_at", "updated_at"}` and is the single source used to strip
staff-owned keys on the public path. Add `"previous_years"`:

```python
APPLICATION_SERVER_SET_MEMBERSHIP_KEYS = frozenset(
    {"status", "member_number", "previous_years", "created_at", "updated_at"}
)
```

The public edge then strips a crafted `previous_years` exactly like the other staff-owned keys — no
error, no oracle, preserving the existing applicant experience (R5.5).

### Error handling

| Condition | Response |
| --- | --- |
| Present but non-string | `422`, `errors.validation.mustBeAString` |
| Present but negative/decimal/signed/non-numeric | `422`, `errors.validation.mustBeNonNegativeInteger` |
| Update without the key | accepted; stored value unchanged |
| Create/import with invalid value | `422` with the same codes (fail atomically) |
| Public application body containing it | silently stripped, application lands normally |
| Self-service/scoped caller attempting an admin update | existing `404`/`403` path; unchanged |
| Missing/malformed `joined_date` on read | field omitted (`None`), never a 5xx |

All member validation errors keep flowing through the existing `MemberValidationError` →
API error standard (per-entry codes, RFC 9457) — no new error envelope.

## Read path

The existing enrichment loop does the whole job once the field is declared:

```
repo returns bare member items (already carrying membership.previous_years)
  → _enrich_calculated(record, context)
       for calc in CALCULATED_FIELDS:
           value = calc.evaluate(record, context)     # years_member = prev + current
           merge value under calc.group ("membership")
  → list_members / list_members_page / get_member return the enriched record
```

- **No extra reads.** `previous_years` travels on the member item already fetched; the N-member loop
  performs the same repository operations as before.
- **No stored calculated value.** `years_member` is never written; a member's derived tenure changes
  automatically when `joined_date` or `previous_years` changes.
- **Omission contract.** `None` → key omitted (existing); never `null`.
- **Scope first.** Scope/self-service authorization still runs before enrichment (unchanged).

### Resolved config — `GET /members/field-config`

`FieldResolver.resolve(tenant_id)` builds from `FIXED_FIELDS` + overlay + `CALCULATED_FIELDS`, so the
new fixed field appears automatically. Expected projection (membership section, in order):

| Order | Dotted key | Origin | Type | Required | Read-only | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| 40 | `membership.joined_date` | fixed | date | yes | no | unchanged |
| **41** | **`membership.previous_years`** | **fixed** | **string** | **no** | **no** | **new** |
| 45 | `membership.years_member` | calculated | string | no | yes | unchanged |

The locked baselines in `sam/tests/test_field_resolver.py` (`_EMPTY_OVERLAY_PROJECTION` and the seed
variant) must gain the new tuple; this is the only test-side "registration" required.

## Frontend

The admin modals are config-driven (`fieldForm.ts`: `editableFields`,
`groupFieldsBySection`, `isEditableField`). Once `previous_years` is in the resolved config:

- **Edit modal** — rendered in the `membership` section between `joined_date` and the calculated
  fields, as an ordinary optional string input. No modal-specific code.
- **View modal** — displayed when present (ordinary fixed field).
- **Calculated display** — `years_member` remains read-only; `valueFor` stringifies the number
  (existing behavior, covered by `fieldValue.test.ts`).
- **Public/application form** — not rendered (not `application_visible`); stripped server-side.
- **Labels** — resolved from the field registry, with seeded resource keys for the config
  vocabulary:
  - `frontend/src/locales/en/admin.json` → `membersConfig.field.previous_years`:
    `"Previous membership years"`
  - `frontend/src/locales/nl/admin.json` → `membersConfig.field.previous_years`:
    `"Eerdere lidmaatschapsjaren"`
  - add `previous_years` to `EXPECTED_FIELD_KEYS` in
    `frontend/src/__tests__/membersConfig-translations.test.ts`.
- **Validation messages** — `frontend/src/locales/{en,nl}/errors.json` gain
  `validation.mustBeNonNegativeInteger` (e.g. "Must be a whole number of 0 or more." /
  "Moet een heel getal van 0 of hoger zijn.").

Client validation is convenience only; the fixed-field validation is authoritative (R4).

## Correctness properties (test targets)

| # | Property | Test plane |
| --- | --- | --- |
| P1 | A rejoin with explicit prior years derives `prior + current` | backend unit + write |
| P2 | Setting `previous_years` on a member update persists it as ordinary membership data | backend write |
| P3 | Never-rejoined members derive exactly as before (absent = 0) | backend unit + regression |
| P4 | Closed membership freezes at `leaving_date` when present; otherwise uses the reference date | backend unit |
| P5 | Invalid/negative/malformed prior values never reach storage; stored legacy junk reads as 0 | backend validation + unit |
| P6 | Public application cannot persist the field | backend application |
| P7 | The resolved config surfaces the fixed + calculated fields with the expected shape | backend resolver + frontend translations |
| P8 | Reads add no extra repository operations and enrichment remains scope-gated | backend read path |
| P9 | The field is tenant-scoped only by its member item; no capability/route change | backend routes + auth |

## Testing strategy

| Plane | Where | What |
| --- | --- | --- |
| Derivation unit | `sam/tests/test_calculated_fields.py` | prior+current, zero prior, closed freeze, malformed prior → 0, future join → `None`, missing group |
| Registry | same + `test_field_classification_traceability.py` | new Fixed row; `years_member.inputs` amended; collision guard |
| Fixed validation | `sam/tests/test_fixed_fields.py` | accepted/rejected value table (R4), create vs partial |
| Write path | `sam/tests/test_years_member_rejoin.py` (new) | set value persists + derives, absent → 0, invalid → 422, create accepted, atomicity |
| Public boundary | application tests | crafted `previous_years` stripped |
| Read path | member-reads suite | enriched `years_member`, no extra reads, scope-gated |
| Resolved config | `sam/tests/test_field_resolver.py` | locked baselines gain the tuple; calculated entry stable |
| Frontend | `membersConfig-translations.test.ts`, `fieldValue.test.ts`, `fieldForm*.test.ts`, new errors.json test | labels + key set, calculated stringification, editable/order |
| Regression | full `sam/tests` + `frontend` suite | nightly Full Test Suite equivalent |

Commands (from the repo root, per steering `41-shell-environment.md` and the existing tasks):

```bash
backend/.venv/bin/python -m pytest sam/tests/test_calculated_fields.py sam/tests/test_fixed_fields.py \
  sam/tests/test_years_member_rejoin.py sam/tests/test_field_resolver.py \
  sam/tests/test_field_classification_traceability.py -q
cd frontend && npx vitest --run src/__tests__/membersConfig-translations.test.ts \
  src/components/members/fieldValue.test.ts src/components/members/fieldForm.test.ts
```

## All-planes delivery checklist

| Plane | Change | Task |
| --- | --- | --- |
| SAM domain — registry | new FixedField + validation + error code | 1.x |
| SAM domain — derivation | inputs dependency; unit tests | 2.x |
| SAM domain — writes | persist the admin-entered field + public strip list | 3.x |
| SAM domain — reads | enrichment/regression; resolved-config baselines | 4.x |
| React frontend | config-driven field render; labels; error locale; tests | 5.x |
| DATA / DynamoDB | **no migration**; optional attribute on existing items | 8.1 (verification) |
| Docs | `data-model.md`, `config-guide.md`, end-user manual check | 6.x |
| CI/CD | quality gates + deploy-path verification + promotion | 7.x |
| Spec bookkeeping | status flip, Members README, archive | 9.x |

## Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Administrator omits prior years on a rejoin | The derivation uses `0`; the administrator can correct the field on the next edit. This is the simple admin-entered model (R5). |
| Tenant's `leaving_date` absent | Closed-period display keeps advancing until rejoin; at rejoin the admin's total corrects it. No data integrity issue. |
| Stored legacy junk in `previous_years` | Read-coercion to 0; next write validates. No migration. |
| Year-difference vs anniversary expectations | Existing rule preserved; documented in the data model and config guide. |
| New fixed field changes resolved-config baselines / i18n | Explicit tasks + the existing translation/traceability guards force the update in the same change. |

## Cross-references

- Origin/backlog: [`yrs-member-earlier-members.md`](yrs-member-earlier-members.md) (source; variant
  chosen; co-located in this spec folder).
- Precedent: `.kiro/specs/Members/_archive/50 - memberships/` (calculated field + read path + i18n pattern).
- Field model: `.kiro/steering/38-sam-module-field-config.md` (Fixed vs Calculated; classification
  table).
- Data access: `.kiro/steering/39-backend-data-access-sam-dynamodb.md` (bare member item; no new
  item types).
- Module layering: `.kiro/steering/35-sam-module-architecture-sam.md` (domain owns validation/writes;
  handler edge).
- API/errors: `.kiro/steering/30-backend-api-flask-mysql.md`, `errors.json` conventions.
- UI/i18n: `.kiro/steering/32-frontend-ui.md` (config-driven forms, `admin:membersConfig.field.<key>`).
- Tests: `.kiro/steering/34-backend-testing.md`, `33-frontend-testing.md`.
- Delivery: `.kiro/steering/43-cicd-deploys.md`, `40-spec-workflow.md`.
- Code: `sam/members/domain/{fixed_field_registry,fixed_field_validation,calculated_fields,
  _membership_writes_crud,_membership_writes_application,_membership_writes_validation,
  _membership_reads}.py`; `sam/members/handler/routes_table_member.py`;
  `frontend/src/components/members/{fieldForm,fieldValue}.ts`; `frontend/src/locales/{en,nl}/
  {admin,errors}.json`.
