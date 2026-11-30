# Requirements Document

## Membership-type vocabulary + fee catalog (config rows in `governance_projection`; derived fee calculated field)

- Status: **Draft** (requirements phase — derived from the approved `design.md` in this folder;
  review before implementation).
- Area: Members — `.kiro/specs/Members/50 - memberships/`.
- Origin: captured from the design of record `design.md` in this folder. This document answers the
  **WHAT** that the design answers the **HOW** for: where the membership-type definitions
  (vocabulary + fees + rules) live, and the behaviour they must provide.
- Companion: `.kiro/specs/Members/01 - members-config-projection-and-cleanup/s5-members-first-migration/generic-membership-design.md`
  (Lidmaatschap Beheer — the generic membership administration).
- Governing steering: `35-sam-module-architecture-sam.md` (layering; module owns its own table),
  `38-sam-module-field-config.md` (the tenant-configurable field model),
  `39-backend-data-access-sam-dynamodb.md` (resolved-view read + Change-Op write + version
  concurrency); platform ADRs 0003–0006 (and ADR 0009 for the Change-Op write contract).
- Grounding code (cited in the design): `sam/members/repository/table_design.py`,
  `sam/members/repository/_table_schema.py`, `sam/members/domain/_membership_writes_validation.py`,
  `sam/members/repository/_members_repository_read.py` / `_members_repository_create.py`,
  `sam/members/migration/membership_type_catalog_to_field_options.py`,
  `sam/members/docs/data-model.md`.

## Introduction

The Members module must own, per tenant, the **membership-type definitions** it already references:
the **vocabulary** (which types exist, their labels, their order, whether each is still assignable)
and the **money** (registration fee and per-period fees, split rules, currency, rounding).

Today the vocabulary already lives inline on the tenant's `membership_type` field
(`config#fields` → `overrides["membership.membership_type"].options`), the live post-03b model; the
separate `membershiptype#<code>` catalog is **RETIRED**. What is missing is a first-class,
tenant-scoped home for the **fees/rules** and the reference-integrity contract that joins the
definition to the member record.

This feature resolves the open question — **where do the membership-type definitions live?** — with a
decision already taken in the design: **in the tenant's SAM-authored `config#*` rows** (the
`governance_projection` table — where the vocabulary already lives; **not** `sam-members`), split
into two tenant-scoped records:

1. **`config#fields`** — the **vocabulary** (`value`, `label`, `allowed`, `order`) as inline `options`
   on the `membership_type` field (already the live 03b model).
2. **`config#membership_fees`** — the **money** (`registration_fee`, `periods[]`, `currency`) keyed by
   type code. **New** — the record this feature introduces.

The separation is deliberate: fee edits and label edits never contend on the same item, and fee
editing can be permissioned independently of field-config editing.

The **headline deliverable** of this scope is a new **Members calculated field** that shows each
member's fee derived from their membership type's entry in the fee catalog (**R12**) — a derived,
read-only, never-stored value computed on read, exactly like the module's existing calculated fields
(`age`, `years_member`, …). **Payment management and payment storage are explicitly OUT OF SCOPE**:
this feature neither creates nor reads any payment record (see Out of Scope).

This document specifies the behaviour of that storage decision end to end: the two records, the
soft-foreign-key integrity between them and the member record, the fee-calculation rules
(proration, `HALF_UP` rounding, registration fee), the period/season model, contact/delivery
handling, and the read/write/concurrency patterns. It defines **WHAT** must hold; the exact method
signatures, repository paths, and migration sequencing remain design concerns captured in `design.md`.

## Glossary

- **Membership-type definition** — the tenant's per-type configuration: the **vocabulary** entry
  (`config#fields` inline `options`) plus the **fee** entry (`config#membership_fees` `fees[type_code]`).
- **Type code** — the language-neutral, **immutable** `value` of a vocabulary option (e.g.
  `gewoon_lid`, `erelid`). It is the join key across vocabulary, fee catalog, and member record.
- **Vocabulary record** — `config#fields`; carries the `membership_type` field's inline `options`
  (`{value, label{nl,en}, allowed, order}`), the live 03b model.
- **Fee catalog record** — `config#membership_fees`; a single tenant-scoped item holding all money
  (`currency`, `rounding`, `fees{type_code → {registration_fee, periods[]}}`), keyed by the same type
  codes.
- **Allowed / retired flag** — the per-option `allowed` boolean. `allowed:true` = assignable;
  `allowed:false` = **retired** (grandfathered: existing members keep it, it cannot be newly assigned).
- **Counts-as-member (deferred)** — a per-type boolean for whether a type counts toward the members
  account (to exclude e.g. `sponsor` / `contact` from counts) is **out of scope** for this change; the
  catalog does not carry it (R2.6).
- **Period** — one effective-dated fee entry in `periods[]`: `period` (identifier), `fee_per_period`,
  `start_date`, `end_date`, `split_type` (`monthly` | `none`). *(No tax/VAT field — out of scope; see
  Out of Scope.)*
- **`split_type`** — how a mid-period join is charged: `monthly` = prorate by active months;
  `none` = full period fee regardless of join date.
- **Registration fee** — `registration_fee`; a one-off amount added to a new member's start rate.
- **Months_active** — months from the join month through the period end, **counting the join month as
  a full month** (`months_active = months_in_period - (join_month_index - 1)`).
- **Soft foreign key** — a reference joined by **string equality on the type code**
  (`vocabulary.option.value == fees[type_code] == member.membership.membership_type`), not by any
  DynamoDB-enforced constraint; the **domain layer** is the authority (R3).
- **SAM plane** — the SAM-backed module plane (`sam/**`: handler → domain service → repository →
  DynamoDB) under `sam/members/`, per steering 35. The module owns its own **data** table
  (`sam-members` / `test_sam-members`) for members/analytics/etc., while its SAM-authored tenant
  **config** rows (`config#*`, incl. the fee catalog) live in `governance_projection`; it never
  persists module data through the Flask/MySQL plane (steering 35 rule 5a).

## Guiding principles (settled — requirements enforce them)

- **Same table as the vocabulary, two records.** Both the vocabulary and the fee catalog live in the
  tenant's SAM-authored `config#*` rows (`governance_projection`), tenant-scoped by `tenant_id`,
  split into two records (`config#fields`, `config#membership_fees`) so the two concerns never
  contend. (Design "Why the Same Table Is a Good Fit" — same table as the vocabulary; members are the
  separate `sam-members` rows, and the fee is derived from this catalog, R12.)
- **One catalog record per concern — not one item per type.** The whole vocabulary is one record; the
  whole fee catalog is one record. Multi-record-per-type is the **retired** 03b catalog and is not
  reintroduced. (Design "Storage Granularity".)
- **The type code is the contract.** Vocabulary, fees, and member records are joined by a
  **string-equal type code**; the domain layer validates it (create / changed-value updates only),
  never a read.
- **Money is `Decimal`, `HALF_UP`, multiply-before-divide.** All monetary math uses `Decimal` (never
  `float`) and rounds `HALF_UP`, recorded on the catalog so all services agree.
- **Effective-dated, append-only rates.** `periods[]` **is** the rate history; there is no separate
  `rate_history`. The catalog is append-only, so a past period stays resolvable and historical
  correctness needs no other store.
- **The fee is a derived calculated field — no billing.** The member's fee is computed on read from the
  catalog and surfaced as a Members **calculated field** (R12); it is never stored on the member record,
  and this feature has **no** payment-management / payment-storage dependency (see Out of Scope).
- **Generic + multi-tenant.** No `if tenant == …`; types, labels, fees, and rounding are tenant data
  in the module's own `config#*` records, authored on the SAM plane (steering 38 rule 4).
- **Soft-delete, never hard-delete.** Retirement is `allowed:false`; historical members stay
  resolvable. DynamoDB enforces nothing — the domain layer does.
- **Change-Op writes + version-conditional.** A write addresses one record via a version-conditional
  `UpdateItem` (steering 39); stale writes fail cleanly (409), never last-writer-wins.

## Requirements

### R1 — The membership-type vocabulary is the `config#fields` inline `options` (no separate catalog)

**User story:** As a tenant administrator, I want the list of membership types to be an ordinary field
vocabulary I edit like any other enum, so that I manage types in one place and no separate catalog
apparatus exists.

#### Acceptance criteria

1. The membership-type vocabulary SHALL be stored as the `membership_type` field's inline `options` on
   the tenant's `config#fields` record (dotted key `membership.membership_type`), each option
   `{value, label{nl,en}, allowed, order}` — the same canonical shape every enum field uses
   (steering 38 rule 6).
2. The vocabulary SHALL be **one record for the whole type catalog** (`config#fields`); there SHALL be
   **no** `membershiptype#<code>` items per type (the 03b catalog is RETIRED and SHALL NOT be
   reintroduced).
3. The option `value` (the **type code**) SHALL be **immutable**; only `label`, `order`, and `allowed`
   SHALL be editable.
4. WHEN an option's `allowed` is set to `false` THEN, per the Grandfather rule (steering 38 /
   data-model), the type SHALL be dropped from the picker for new/changed records **while** existing
   members that already hold the value SHALL stay valid, readable, and displayed.
5. The vocabulary SHALL expose bilingual labels (`nl`/`en`), resolved at runtime from the stored
   config (`stored label[active locale] → en → nl → key`), never from a build-time resource bundle.
6. **Public-form visibility SHALL NOT be `allowed`.** Whether a type is offered on the public
   application form SHALL be governed by the field's existing `application_*` attributes
   (`application_visible` / `application_required` / `application_choices`), so a type may be
   `allowed: true` (staff can assign it) yet absent from the public form.

### R2 — Money lives in a single tenant-scoped fee catalog record (`config#membership_fees`)

**User story:** As a tenant administrator, I want all fees for all membership types in one place with
its own edit history, so that editing a fee never collides with editing a label.

#### Acceptance criteria

1. All fee/rule money SHALL be stored in **one tenant-scoped record**, keyed
   `(tenant_id, sk = "config#membership_fees")`, `entity_type = "membership_fees"`, with its **own**
   `version`.
2. The record SHALL carry `currency` (per-catalog) and `rounding` (`"HALF_UP"`), plus a `fees` map
   keyed by the same type codes as the vocabulary (R1).
3. Each `fees[type_code]` SHALL carry `registration_fee` and a `periods[]` array; each period SHALL
   carry `period` (identifier, e.g. `"2026"`, `"2026-2027"`, `"season"`), `fee_per_period`,
   `start_date`, `end_date`, and `split_type` (`monthly` | `none`). *(No tax/VAT field — out of scope;
   see Out of Scope.)*
4. The per-period price — **`price_period`** (stored on the membership type's fee entry as the
   applicable `periods[].fee_per_period`) — SHALL be the single source of truth for a type's fee. The
   name is **`price_period`**, not `price_year` (a period may be a year **or** a season). There SHALL be
   **no** separate `price_year`.
5. Money SHALL be written as plain numbers / `Decimal` (via the boto3 **resource** API), **not** in
   DynamoDB wire format (`{"N": …}`), which would be persisted as a literal map.
6. A per-type boolean marking whether a membership type **counts toward the members account** (e.g. to
   exclude `sponsor` / `contact` from member counts) is **deferred to a future change** (Out of Scope);
   the catalog SHALL **NOT** require or depend on such a flag.
7. Periods within a type SHALL be validated on write to be **non-overlapping and gap-free**.
8. A fee lookup by type code SHALL tolerate a **missing** fee entry — treating it as `0` and warning —
   so that adding a vocabulary option (R1) never breaks billing.
9. The fee catalog SHALL be stored as the tenant config row **`config#membership_fees`** in the
   **`governance_projection`** table — the SAME table as `config#fields`/`config#scope`/`config#mail`
   (**not** `sam-members`) — authored by the SAM module's own config write path and read by its own
   config reader. It SHALL NOT be persisted through any Flask/MySQL endpoint (spec-02 SAM-authored
   config; steering 35 rule 5a).

### R3 — Reference integrity: the type code is a soft foreign key, validated in the domain layer

**User story:** As the platform, I want a member's membership type to always resolve to a definition,
so that no member record points at a type that does not exist and retired types never orphan history.

#### Acceptance criteria

1. The definition and the member record SHALL be joined by a **string-equal type code**:
   `vocabulary.option.value == fees[type_code] == member.membership.membership_type`.
2. DynamoDB SHALL enforce no constraint on this join; the **domain layer**
   (`sam/members/domain/_membership_writes_validation.py`) SHALL be the sole authority for the check.
3. WHEN a member's type code matches an option with `allowed: true` THEN the value SHALL be accepted.
4. WHEN a member's type code matches no option THEN the write SHALL be rejected with
   `errors.membershiptype.unknownReference` (HTTP 422); the record SHALL remain **read-stable** and
   save-blocked until the value is changed.
5. WHEN a member's type code matches an option with `allowed: false` (retired) THEN a **new or changed**
   value SHALL be rejected with `errors.membershiptype.retired` (HTTP 422); **existing** members
   already holding it SHALL keep it (grandfather).
6. WHEN the field carries **no options at all** THEN any present value SHALL be treated as an unknown
   reference (AC 4).
7. The reference check SHALL run **only on create / changed-value updates** — **never** on reads.
8. Type-code `value` uniqueness per tenant SHALL hold (the join key guarantee); retirement SHALL be
   expressed as `allowed: false` and **never** as a delete, so historical members stay resolvable.
9. A fee lookup by type code SHALL tolerate a missing fee entry (R2.8) so a vocabulary addition never
   breaks billing.

### R4 — Fee calculation: proration, `HALF_UP` rounding, and registration fee

**User story:** As a treasurer, I want mid-period joins charged a fair, predictable prorated fee that
is computed the same way everywhere, so that invoices reconcile and no one disputes a rounding cent.

#### Acceptance criteria

1. The calculation SHALL define `P` = the period covering the join date; `months_in_period` = full
   months in `P`; `months_active` = months from the join month through the period end, **counting the
   join month as a full month** (`months_active = months_in_period - (join_month_index - 1)`).
2. WHEN `split_type = "monthly"` (new member) THEN the start rate SHALL be
   `HALF_UP(fee_per_period × months_active / months_in_period) + registration_fee`.
3. WHEN `split_type = "none"` (new member) THEN the start rate SHALL be the full
   `fee_per_period + registration_fee`, regardless of join date.
4. WHEN the member is an **existing member (renewal)** THEN the rate SHALL be the **current period's**
   `fee_per_period` — with **no** proration **and no `registration_fee`** (the registration fee is a
   first-time / new-member charge only; it SHALL NOT be charged again on renewal; R5.3).
5. Money math SHALL use `Decimal` throughout — **never** `float`; the multiply SHALL occur
   **before** the divide (`fee_per_period * months_active / months_in_period`), then
   `quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)`.
6. The rounding mode (`HALF_UP`) SHALL be recorded on the fee catalog (R2.2) so all services agree
   (Python's default `ROUND_HALF_EVEN` SHALL NOT be relied on).
7. **Verification set (worked examples — must hold):**

   | type | fee/period | split | registration | months_active | start_rate |
   |---|---|---|---|---|---|
   | Gewoon lid | 77.90 | monthly | 12.00 | 8 | 63.93 |
   | Gezinslid | 23.10 | monthly | 12.00 | 9 | 29.33 |
   | Donateur | 77.90 | monthly | 12.00 | 7 | 57.44 |
   | Gezinsdonateur | 23.10 | monthly | 12.00 | 4 | 19.70 |
   | Erelid | 0.00 | none | 0.00 | — | 0.00 |

   `77.90×8/12 + 12 = 63.93`; `23.10×9/12 + 12 = 29.325 → 29.33` (HALF_UP; HALF_EVEN would give
   29.32 — the case that proves the rounding rule); `77.90×7/12 + 12 = 57.44`;
   `23.10×4/12 + 12 = 19.70`.
8. The computed fee SHALL feed the **derived calculated field** (R12): it SHALL be **computed on read**
   from the catalog and SHALL **NOT** be stored on the member record and SHALL **NOT** create, read, or
   write any payment record. *Why:* the catalog is the single effective-dated definition (R5), so the
   member's fee is a derived view of it — no separate amount store is required and none is used
   (payment storage is out of scope).

### R5 — Period / season billing via effective-dated `periods[]` (no separate rate history)

**User story:** As a treasurer, I want to add next year's fee by appending one entry and never rewrite
history, so that past bills stay correct no matter how fees change.

#### Acceptance criteria

1. The `periods[]` array SHALL **be** the effective-dated fee history; there SHALL be **no** separate
   `rate_history` structure.
2. Each period SHALL carry `period` (identifier), `fee_per_period`, `start_date`, `end_date`, and
   `split_type` (`monthly` | `none`); boundaries SHALL be non-overlapping and gap-free (R2.7).
3. **Rate resolution differs by tenure** (this is the rule — not a blanket "period containing the
   join date"):
   - **New member joining in the current period:** the period SHALL be the entry whose
     `[start_date, end_date]` **contains the join date** (= the current period), and the rate SHALL be
     the start-date-based (prorated) computation (R4) `+ registration_fee`.
   - **Existing member (joined before the current period):** the calculated fee SHALL be the
     **current period's** `price_period` (`fee_per_period`) — **not** the period containing the join
     date — with **no** proration and **no** registration fee.
4. Adding a new period SHALL be an **append-only** write on the catalog; because past periods remain in
   the catalog (R5.1), the derived fee (R12) stays resolvable for historical records — this feature
   stores no separate rate history and no per-charge amount.
5. The **calendar-year** period shape SHALL be the default (`period = "2026"`, Jan 1 → Dec 31);
   a **season** shape SHALL be supported, e.g. `period = "2026-2027"`, `start_date = 2026-08-01`,
   `end_date = 2027-06-30`, `fee_per_period = 250.00`, `split_type = "monthly"` — an October join pays
   `250 × months_active / 11` HALF_UP `+ registration`.
6. Periods are used **as-is**: the fee catalog is a single record read whole, and this feature has **no**
   historical-period retention or splitting requirement. Splitting off older periods is **out of scope**
   (no historical intention — see Out of Scope).

### R6 — Family / household is a membership type, not a household entity

**User story:** As a tenant administrator, I want family pricing expressed as a type I configure, so
that the module has no separate household entity to maintain.

#### Acceptance criteria

1. Family/household pricing SHALL be expressed as a **membership type**, not a household/group entity.
2. There SHALL be **no** household/group entity; a member SHALL reference exactly **one** type code.
3. A tenant SHALL define its own family codes: h-dcn uses `gewoon_lid` (regular) and `gezins_lid`
   (family); other tenants define their own (e.g. `gezin`, `familie`, `household`).
4. Family types SHALL be ordinary vocabulary options (R1) with their own fee entries (R2) — no special
   model.

### R7 — Contacts and delivery preferences are independent of the type

**User story:** As a tenant administrator, I want contact roles and delivery preferences tracked
separately from membership type, so that changing one never silently changes the other.

#### Acceptance criteria

1. Member administration SHALL track a **primary membership type** (`membership.membership_type`, a
   vocabulary option per R1 — e.g. `sponsor`, `contact`) and a **delivery preference**
   (`communication_delivery`, a tenant-defined overlay value, e.g. `digital` / `paper`; h-dcn calls
   this "clubblad").
2. A member SHALL hold **one** `membership_type` and **one** `communication_delivery` value; these
   SHALL be **independent** — changing the type SHALL NOT change delivery, and vice versa.
3. `sponsor` / `contact` SHALL be ordinary vocabulary options (same inline-enum model) and SHALL NOT be
   modelled as household/contact sub-records.
4. A member's `membership_type` and `communication_delivery` SHALL be manageable **independently**; no
   type/fee flag SHALL alter the delivery preference (member-account counting is deferred — R2.6 / Out
   of Scope).
5. Joining as `sponsor` SHALL set the type and SHALL **not** imply any delivery preference (the overlay
   is set independently).

### R8 — Storage granularity, read/write patterns, and item hygiene

**User story:** As the platform, I want one small record per concern and predictable read/write
patterns, so the hot path is cheap and updates are atomic.

#### Acceptance criteria

1. The model SHALL use **one record for the whole vocabulary** (`config#fields`) and **one record for
   the whole fee catalog** (`config#membership_fees`) — **not** one item per type (R1.2, R2.1).
2. The **hot read** (signup form / fee preview) SHALL be `GetItem(config#fields)` +
   `GetItem(config#membership_fees)` — or one `BatchGetItem`; both SHALL be small and cacheable per
   tenant.
3. **Write vocabulary** SHALL be an `UpdateItem(config#fields)` with a conditional `version` check,
   permitting `label` / `order` / `allowed` edits only (`value` immutable per R1.3); the write SHALL
   **merge** existing options rather than blindly overwrite the `overrides` map (protecting unrelated
   fields), per the Change-Op contract (steering 39).
4. **Write fees** SHALL be an `UpdateItem(config#membership_fees)` with its **own** `version` check,
   independent of vocabulary edits (R9).
5. **Read members** SHALL query the `member#` prefix and keep bare `member#<id>` items — **unchanged**
   by this feature.
6. Every item SHALL carry `entity_type` (`field_config`, `membership_fees`, `member`, `payment`) for
   stream filters and debugging; DynamoDB Streams SHALL be filtered on `entity_type`. (The `payment`
   value is listed for completeness of the existing table only; this feature **does not** create or use
   payment items — see Out of Scope.)
7. The `name_dob_index` GSI SHALL stay **sparse**: config rows SHALL NOT carry its key attributes.
8. The two meanings SHALL NOT be blurred: *membership definitions* = `config#fields` (vocab) +
   `config#membership_fees` (money); *member instances / history* = the per-member collection
   (`member#<id>#membership#<mid>`).
9. The stored key shape SHALL match the table designs (PK attribute `tenant_id`, SK attribute `sk`,
   separator `#`), split across **two tables**:
   - **`governance_projection`** (tenant config): `config#fields`, `config#membership_fees`.
   - **`sam-members`** (module data): `member#<id>`, `member#<id>#delegates`,
     `member#<id>#payment#<pid>`.
   `membershiptype#<code>` SHALL NOT exist (RETIRED, R1.2). The `member#<id>#payment#<pid>` family is
   **existing** and **not** used by this feature (payment storage is out of scope — the fee is a
   derived calculated field, R12).
10. **Table/environment naming (environment parity, steering 35 rule 6) — RESOLVED: keep the `test_`
    PREFIX.** The module table SHALL be resolved from the per-module env var with **no default**,
    per-environment: PRODUCTION unprefixed (`sam-members`) and TEST **`test_`-prefixed**
    (`test_sam-members`) — which is **already what the codified deploy uses**
    (`sam/members/samconfig.toml` `[test.deploy.parameters] MembersTableName=test_sam-members`;
    `GovernanceProjectionTableName=test_governance_projection`). IAM is scoped by **exact ARN**
    (`!Sub "…:table/${MembersTableName}"` + `/${MembersTableName}/index/*`), so the name form is **not**
    IAM-sensitive. **Discrepancy to fix:** a few stale docstrings/examples write the TEST name as
    `sam-members-test` (suffix) — `sam/members/repository/_table_schema.py` and
    `scripts/onboarding/members/_generic/provision-members-tables.py` (whose `table/sam-*` wildcard IAM
    note is also stale) — and SHALL be corrected to `test_sam-members`. **Confirmed live**
    (`aws dynamodb list-tables`, account `506221081911` / `eu-west-1`): `test_sam-members` +
    `test_governance_projection` exist; there is **no** `sam-members-test`.

### R9 — Versioning and concurrency (separate versions, version-conditional writes)

**User story:** As a tenant administrator, I want editing a fee and editing a label to be independent
and never clobber each other, so concurrent edits fail cleanly instead of losing data.

#### Acceptance criteria

1. The vocabulary record and the fee catalog record SHALL each carry their **own** `version` attribute,
   so a label edit and a fee edit never contend on the same item.
2. Every write SHALL be **version-conditional**: the `UpdateItem` SHALL carry a `ConditionExpression`
   on the record's `version` (and bump it in the same expression).
3. WHEN a stale write is attempted (version mismatch) THEN it SHALL fail cleanly with **no partial
   change**, surfaced as a caller-safe **409** (reload-and-retry) — **never** last-writer-wins
   (steering 39).
4. A write SHALL address a **single record** via a **Change-Op** (single-path `update_item`), never a
   whole-record replace client-reachably (steering 39 / ADR 0009).
5. A whole-catalog update SHALL be **one atomic** `UpdateItem` (not N writes with partial-failure risk).

> **Current-state note (fee catalog write).** The `config#membership_fees` write is a versioned
> whole-object `put_config` (a new `version` stamp per write), mirroring `config#scope`/`config#mail`
> — it does **NOT** yet carry an optimistic-concurrency `ConditionExpression`, so a stale write is
> last-writer-wins. The strict R9.2/R9.3 CAS (**409** on stale) is a **cross-cutting** enhancement for
> the whole `config#*` whole-object write surface (scope/mail included), tracked as a follow-up; the
> vocabulary (`config#fields`) already uses the Change-Op + versioned path (R9.4). The fee catalog
> still gets its **own** `version` (R9.1), so a future CAS applies per-record with no schema change.

### R10 — Multi-tenant, generic, and least-privilege

**User story:** As the platform owner, I want the membership definitions to be tenant data with no
tenant-specific code, so the same module serves every club and per-tenant export/deletion is trivial.

#### Acceptance criteria

1. `tenant_id` SHALL be the partition key, isolating tenants **structurally**; no `.scan()` across
   tenants. The active tenant SHALL come from the verified token, never the request body (steering 39).
2. The vocabulary, fees, and rounding SHALL be **tenant data** — there SHALL be **no** `if tenant == …`
   conditionals and no hardcoded type/fee lists in the generic code.
3. Per-tenant export / GDPR deletion SHALL be a **partition sweep** keyed on `tenant_id`.
4. The config rows SHALL be authored on the **SAM plane** via the module's own typed write path
   (Change-Op for the field config), NOT projected from MySQL (steering 38 rule 4).
5. The implementation SHALL honor the two-plane architecture (steering 20/35): member business data
   stays in the **SAM Members module** (DynamoDB); Flask/MySQL SHALL NOT be a second write path for
   this data.
6. **Editing is TenantAdmin-only.** Editing the membership definitions (the fee catalog **and** the
   vocabulary / field config) SHALL be permitted **only** for the **Tenant Administrator** role. There
   is **no** separate fee-vs-label permission split and **no** other role is granted this access
   (R13.3).
7. The public (unauthenticated) read of vocabulary/fees SHALL expose only the public-safe type subset
   (the field's `application_choices`, R1.6) and SHALL degrade gracefully when a fee entry is missing
   (R2.8).

### R11 — Documentation, tests, and CI/CD definition-of-done

**User story:** As the platform owner, I want the written model and the delivery pipeline to match
reality, so this change ships complete rather than half-documented.

#### Acceptance criteria

1. `sam/members/docs/data-model.md` (and `config-guide.md`) SHALL be updated to document
   `config#membership_fees`, the soft-FK contract (R3), the fee-calculation rules (R4), and the derived
   fee **calculated field** (R12) — the authoritative stored shapes.
2. The fee-calculation helpers (proration, `HALF_UP` quantization, registration fee) and the reference
   validation (R3) SHALL have **unit tests** covering the worked examples in R4.7.
3. A **round-trip** test against a **real** config row SHALL prove read → write → read preserves the
   vocabulary options and the fee catalog (steering 39 "change-with-tests + real data").
4. The **all-planes rule** (steering 40) SHALL hold: any admin UI that edits membership types SHALL
   point at the field-options editor (no UI SHALL reference the retired `membershiptype#` catalog),
   and any fee-editing UI SHALL be paired here rather than deferred.
5. The **CI/CD** surface SHALL be explicit per steering 43 (named in `tasks.md`): the per-PR quality
   gates (CodeQL + GitGuardian), the nightly Full Test Suite, and the branch→env deploy path
   (`test`→TEST, `main`→PRODUCTION) triggered by the module's `deploy-sam-*` workflow via the codified
   `samconfig.toml` / OIDC pipeline — never a hand-typed deploy.
6. IF this feature changes any steering or ADR (e.g. the fee model, the `test_` naming) THEN that
   steering/ADR SHALL be updated within this spec (steering 40 governance definition-of-done).

### R12 — The member fee is exposed as a Members **calculated field** (no billing / payment)

**User story:** As a tenant administrator, I want each member's fee shown from their membership type's
configured fees, so that I can see what a member should pay without any payment or billing system.

#### Acceptance criteria

1. The member fee SHALL be implemented as a **calculated field** of the Members module — a new entry in
   the calculated-field registry (`sam/members/domain/calculated_fields.py`, `CALCULATED_FIELDS`) with a
   canonical `snake_case` key, a `FieldGroup.MEMBERSHIP` group, a bilingual `{nl,en}` label, declared
   `inputs`, and a pure `compute` — surfaced read-only as a `ResolvedField` with origin `CALCULATED`
   (design C-FIELDS), exactly like the existing calculated fields (`age`, `years_member`, …).
2. The field SHALL be **derived, read-only, and never stored**: `validate_fixed_fields` SHALL NOT check
   it, and the repository SHALL NOT persist it (the calculated-field contract in `calculated_fields.py`).
3. The derivation SHALL resolve the member's `membership.membership_type` → the tenant's
   `config#membership_fees` entry for that type (R2) → the **applicable period** for the reference date
   (R5.3) → that period's `fee_per_period`, and SHALL present the amount (formatted per the catalog
   `currency`).
4. The field SHALL be **tenant-agnostic** (no `if tenant == …`); the tenant data it reads is the fee
   catalog itself. The value SHALL follow the **R12.10 algorithm** (join in the actual period →
   start-date-based computation; all other cases → the period's `price_period`); the requirement fixes
   only that the value is derived from the type's configured fee.
5. WHEN the member has no `membership_type`, or the catalog has no entry for the type (R2.8), or no
   period covers the reference date, THEN the value SHALL be `None` (the field is simply not shown) —
   **never** a raise (calculated-field semantics).
6. The field SHALL be registered in the **attribute catalog** (`attribute_catalog.py`) so its **drift
   guard** (catalog inventory ⇄ registries) stays green, and SHALL be selectable as a column / filter /
   export like any other resolved field.
7. The derivation SHALL have a **unit test** (steering 33/34) covering the worked examples (R4.7) and the
   missing-type / missing-fee / no-covering-period cases.
8. **No billing / payment dependency.** The field SHALL be computed on read from the catalog; it SHALL
   NOT require, read, create, or write any payment record. Payment management and payment storage are
   **out of scope** (see Out of Scope).
9. **Numbers per membership type.** The value SHALL be the fee of the member's own `membership_type`, so
   the fee numbers are attributable to / summarisable **per membership type** (each type's price comes
   from its own catalog entry).
10. **Fee algorithm (simple).** WHEN the member's join date falls in the **actual (current) period**
    (a new member joining this period) THEN the fee SHALL be the **start-date-based** computation for
    that type's period (R4 — prorated `+ registration_fee` for a mid-period join). **All other cases** —
    an **existing member** (joined before the current period) — SHALL use the **current period's**
    **`price_period`** (`fee_per_period`), with **no** proration and **no** registration fee (R5.3).
11. **Derivation mechanism — load once + cache (chosen).** The fee catalog is **one small record per
    tenant**; it SHALL be loaded **once per invocation together with the field config** (one
    `BatchGetItem`, or the existing config reader's per-invocation tenant-partition read) and **cached**,
    so each member's fee is computed **in-memory** with **no per-member DB read**. Caching SHALL be
    **version-aware** (never serve a stale catalog). The exact seam is recorded in `design.md`
    ("Derived Fee — Read Path, Caching & Algorithm").

### R13 — Resolved decisions (confirmed with the tenant)

**User story:** As the platform owner, I want the tenant's decisions recorded, so implementation proceeds
on agreed rules.

#### Resolved decisions

1. **Rounding + partial month — CONFIRMED.** `HALF_UP` rounding and the join-month-counts-as-a-full-month
   rule are confirmed (R4).
2. **`erelid` — no special code.** `erelid` is an **ordinary membership type** (a normal vocabulary
   option) with **no** erelid-specific code path and no extra control. Whether it is offered publicly or
   assigned is the **member administrator's** responsibility, managed through the same field/option
   editing every type uses (R1).
3. **Permissions — Tenant Administrator only.** The **Tenant Administrator** is the **only** role with
   access to edit the membership definitions (fee catalog + vocabulary / field config). There is **no**
   separate fee-vs-label split and no other role (R10.6).
4. **Fee numbers per membership type; `counts_as_member` out of scope.** Calculations show the fee **per
   membership type** (R12.9). Marking whether a type counts toward the members account (a
   `counts_as_member`-style boolean) is a **nice-to-have deferred to Out of Scope** — not built now.
5. **Fee changes — TenantAdmin-managed, no code.** Fee/period changes are managed by the Tenant
   Administrator (append periods with effective dates); there is **no** retroactive-application logic in
   code.

### R14 — The fee catalog is authored by the TenantAdmin in a Members-style table + view/edit modals

**User story:** As a tenant administrator, I want to edit each membership type's fee in the same
table → view → edit flow as the Members list, so that authoring fees needs no new mental model and no
raw config editing.

#### Acceptance criteria

1. The Members config surface SHALL expose a **"Membership fees"** tab whose table has **one row per
   membership type** — the `membership_type` vocabulary options (R1) UNION the catalog keys, so a
   not-yet-configured type still appears ("not configured") and a catalog-only type is surfaced too.
2. A row SHALL show the type label, the **registration fee**, the **current period's** fee
   (`fee_per_period`, resolved from `periods[]` against today — R5.3), the period range, and a
   configured/missing state.
3. A row click SHALL open a **read-only view modal** (no inputs); the modal's explicit **Edit** hands
   off to the edit modal. Both follow the Members modal pattern (steering 32 §Modal Layout: ghost
   Cancel, orange Save, `closeOnOverlayClick={false}`).
4. The **edit modal** SHALL author one type's `registration_fee` plus its effective-dated `periods[]`
   (period, `fee_per_period`, start/end date, split type) with Formik + Yup, mirroring the SAM rules
   for UX (decimal money, `YYYY-MM-DD` dates, non-overlapping and gap-free periods). The **SAM
   validator remains the authority** — the client SHALL NOT weaken or replace it (R2.7).
5. Save SHALL write the **whole catalog** (`PUT /members/config/membership_fees`, R2.7) with only the
   edited type replaced — every other type's entry MUST be preserved (a partial body would erase
   them). Money SHALL be sent as decimal strings; currency/rounding default to `EUR` / `HALF_UP` when
   the catalog is absent (R2.3).
6. The catalog SHALL be loaded through the module read seam (GET
   `/members/config/membership_fees`, `members:admin` — R10.6), re-loaded after a successful save; a
   load failure SHALL render an inline error, never a blank table.
7. The surface SHALL be **tenant-agnostic** (no tenant-specific branches) and SHALL NOT offer
   billing/payment, VAT, `counts_as_member`, historical-period splitting, or retroactive rate
   application (Out of Scope).
8. The UI SHALL have **component tests** (steering 33) covering one row per type (configured +
   missing), row → read-only view, Edit → seeded edit modal, and Save producing the whole-object body
   with the sibling type preserved — plus **pure unit tests** for the model helpers (rows, current
   period, period problems, merge, money formatting).
9. **Multiple periods per type (append).** The edit modal SHALL author **several** effective-dated
   periods (R2.3 / R5), not one: adding a period SHALL seed it **contiguously after the last one**
   (`start_date` = previous `end_date` + 1 day, `end_date` = 31 Dec of that year, inheriting the
   previous `fee_per_period` and `split_type`) so the gap-free/overlap rule is satisfied without
   retyping dates. Seeding a same-year default (which would overlap and block Save) SHALL NOT ship.

## Assumptions and Decisions (resolved)

- **Money type at rest — a standard exists.** Yes: SAM-plane numbers are read/written through the
  **boto3 DynamoDB resource client**, which yields `Decimal` (never `float`); the item stores a DynamoDB
  Number and API serialization uses `sam/members/handler/_http.py` `_json_default` (integral `Decimal`
  → `int`, fractional → `float`). Money SHALL be handled as `Decimal` (R4.5); the derived fee field
  SHOULD render a **currency-formatted string** (e.g. `€ 77.90`) rather than a raw float.
- **Price name — `price_period`.** The per-period price is named **`price_period`** (stored as the
  applicable `periods[].fee_per_period` on the membership type's fee entry); `price_year` is not used (a
  period may be a year or a season) (R2.4).
- **Period history — as-is, no split.** No historical-period retention/splitting requirement; periods are
  used as-is (R5.6 / Out of Scope).
- **Permissions — TenantAdmin only.** Editing membership definitions is Tenant Administrator only
  (R10.6 / R13.3).
- **Derivation mechanism — load once + cache (chosen).** The fee catalog is a single small record loaded
  **once per invocation together with the field config** and **cached** (version-aware); the fee is
  computed in-memory during read enrichment (no per-member read). Recorded in `design.md` (R12.11).
- **Fee algorithm — simple (resolved).** Join in the **actual period** → start-date-based computation
  (R4); **all other cases** → the period's **`price_period`**, no proration, no registration (R12.10).

## Out of Scope

- Reviving the retired `membershiptype#<code>` catalog, its `/membership-types` CRUD routes, or its
  management screen (03b retired them; R1.2 forbids reintroduction).
- **Payment management / payment storage / billing.** This feature SHALL NOT create, read, or require
  any payment record, payment table, invoice, or billing run — the fee is a derived calculated field
  (R12), not a stored charge. (The earlier draft notion of snapshotting a billed amount on a payment
  record is dropped.)
- **Per-type `counts_as_member` (account-membership) flag.** A boolean marking whether a membership type
  counts toward the members account (e.g. to exclude `sponsor` / `contact` from member counts) is a
  **nice-to-have deferred** — not built in this change, and nothing here depends on it (R2.6).
- **Historical-period splitting.** Splitting older periods into a separate structure (retention/archival)
  is **out of scope**; periods are used as-is (R5.6).
- **Tax / VAT (`vat_rate` / BTW).** Tax handling is **not** part of this feature — the fee is a derived
  calculated field and carries **no** tax attribute. VAT/BTW is an invoicing concern owned by the
  billing/FIN plane (`backend/src/services/zzp_invoice_service.py`, `pdf_generator_service.py`, …); it
  SHALL NOT be modelled in the fee catalog here.
- A household/group entity (R6 explicitly models family as a type).
- The membership **lifecycle state machine** and status transitions (governed elsewhere; `status` is an
  open tenant-driven enum).
- Access-control scope **resolution** (who-sees-what) beyond the config authoring already covered by
  steering 38/39.
- Any runtime communication between the Flask plane and the SAM plane for this data (the no-sharing
  rule, steering 20/35).

## Cross-References

- `design.md` (this folder) — the design of record this document is derived from.
- `generic-membership-design.md` (companion, `01 - members-config-projection-and-cleanup/s5-members-first-migration/`)
  — Lidmaatschap Beheer.
- `sam/members/docs/data-model.md` — the live model (03b unified enum; to be extended with
  `config#membership_fees`).
- `sam/members/repository/table_design.py` — key shape and item builders.
- `sam/members/domain/_membership_writes_validation.py` — reference validation (R3).
- `sam/members/migration/membership_type_catalog_to_field_options.py` — the 03b fold.
- `sam/members/repository/_members_repository_read.py` / `_members_repository_create.py` — read/write
  paths.
- Steering `35` (SAM module architecture), `38` (field config), `39` (SAM data access), `40` (spec
  workflow), `43` (CI/CD deploys).

## Governance and Steering Impact

Per steering 40 (spec-workflow) governance definition-of-done, any steering or ADR this feature changes
MUST be updated to match as part of this spec's completion:

- **`sam/members/docs/data-model.md` / `config-guide.md`** — MUST gain the `config#membership_fees`
  record, the soft-FK contract, and the fee rules (R11.1).
- **`test_`-prefix correction (RESOLVED & DONE)** — the stale `sam-members-test` suffix form was
  corrected to `test_sam-members` across code + docs in line with steering 35 rule 6 (R8.10):
  `sam/members/repository/table_design.py`, `sam/members/repository/_table_schema.py`,
  `scripts/onboarding/members/_generic/provision-members-tables.py`,
  `sam/tests/test_provision_members_tables.py`, `sam/tests/test_hdcn_backfill.py`, the `s5d`
  activation doc, and steering 35 rule 6 (which now names `samconfig.toml` as the source of truth).
  The full list is in `design.md` → "Infrastructure & Code Changes Required". **No infra/data change
  was needed** (the codified deploy already used `test_sam-members`) — **confirmed live**: an
  `aws dynamodb list-tables` against `506221081911` / `eu-west-1` shows `test_sam-members` +
  `test_governance_projection` exist and no `sam-members-test`.
- **CI/CD (steering 43)** — the module's `deploy-sam-*` path and the quality gates MUST be named in
  `tasks.md` (R11.5).

## Worked Example — Fee Matrix (normative, from the design)

| type | fee/period | split | registration | months_active | start_rate |
|---|---|---|---|---|---|
| Gewoon lid | 77.90 | monthly | 12.00 | 8 | 63.93 |
| Gezinslid | 23.10 | monthly | 12.00 | 9 | 29.33 |
| Donateur | 77.90 | monthly | 12.00 | 7 | 57.44 |
| Gezinsdonateur | 23.10 | monthly | 12.00 | 4 | 19.70 |
| Erelid | 0.00 | none | 0.00 | — | 0.00 |

Years shown are illustrative; the period identifier and `[start_date, end_date]` come from the fee
catalog (R2.3/R5). Verification: `77.90×8/12 + 12 = 63.93`; `23.10×9/12 + 12 = 29.325 → 29.33`
(HALF_UP; HALF_EVEN would give `29.32`); `77.90×7/12 + 12 = 57.44`; `23.10×4/12 + 12 = 19.70`.
