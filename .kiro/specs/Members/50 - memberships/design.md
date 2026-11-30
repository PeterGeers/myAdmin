# Design — Membership-type vocabulary + fee catalog (config rows in `governance_projection`)

- Status: **Draft** (design phase — review before tasks).
- Area: Members — `.kiro/specs/Members/50 - memberships/`
- Companion: `.kiro/specs/Members/01 - members-config-projection-and-cleanup/s5-members-first-migration/generic-membership-design.md` (Lidmaatschap Beheer)
- Governing steering: `35-sam-module-architecture-sam.md`, `39-backend-data-access-sam-dynamodb.md`, `42-local-dynamodb-testing.md`; platform ADRs 0003–0006

## Overview

This design resolves the question: **where do the membership-type definitions (vocabulary + fees + rules) live?**

Decision: **in the tenant's config rows** — the SAM-authored `config#*` family in the **`governance_projection`** table (where the `membership_type` vocabulary already lives; **not** `sam-members`) — split into two tenant-scoped records:

1. `config#fields` — the **vocabulary** (`value`, `label`, `allowed`, `order`) as inline `options` on the `membership_type` field (already the live 03b model).
2. `config#membership_fees` — the **money** (`registration_fee`, `periods[]`, `currency`) keyed by type code.

This separation is deliberate: fee edits and label edits then never contend on the same item, and fee editing can be permissioned separately from field-config editing.

## Why the Same Table Is a Good Fit

- Small, rarely-changing, reference-like data.
- Read together with the vocabulary on the hot path (signup form, fee preview).
- **`config#fields` + `config#membership_fees` share one tenant partition in `governance_projection`** — one partition read returns the vocabulary + fees together. Members are the separate `member#` rows in `sam-members`, but the fee is DERIVED per member from this catalog (R12), so no cross-table join happens at read time.
- PK = `tenant_id` isolates tenants structurally; per-tenant export / GDPR deletion is a partition sweep.
- ~10 types is trivial for DynamoDB; a separate table adds cost/IAM/backup/SAM resources with no benefit.

## Storage Granularity — One Record vs One Record per Type

**Decision: one record for the whole type catalog** (two records total: vocabulary + fees). Do **not** keep one `membershiptype#<code>` item per type.

| Factor | One catalog record (per concern) | One item per type |
|---|---|---|
| Hot read path | 1 `GetItem` (+1 for fees, or one `BatchGetItem`) returns every type | `Query` N items + client-side merge |
| Item size | ~7–10 types × ~300 B ≈ 2–3 KB (≪ 400 KB) | N small items |
| Whole-catalog update | 1 atomic `UpdateItem` | N writes, partial-failure risk |
| Concurrency | vocab and fees have **separate** `version` attrs — label edit ≠ fee edit | per-type isolation (not needed) |
| Single-type DB query | not possible (filter client-side) | possible — but you always want the whole set |
| Fits existing code | ✅ vocabulary already in `config#fields` options | ❌ reintroduces the retired 03b catalog |

Multi-record is only justified at hundreds of types, independent concurrent writers per type, or per-type PITR/retention — none apply.

## Current Storage Shape (Grounded in Verified Live Code)

From `sam/members/repository/table_design.py` + `_table_schema.py` (the module table) and
`backend/src/services/projection_schema.py` + `sam/members/repository/_config_reader_base.py`
(the config rows). **Two tables**, both PK `tenant_id` / SK `sk` (separator `#`):

- **`governance_projection`** (prod) / `test_governance_projection` (test/dev) — the tenant
  config/grant table; the SAM-authored `config#*` rows live HERE:
  - `config#fields` — field config incl. `membership_type` inline `options` (the vocabulary)
  - `config#membership_fees` — **new**: the fee catalog (this design)
- **`sam-members`** (prod) / `test_sam-members` (test/dev) — the module's OWN data table (steering 35
  rule 6 `test_` prefix; resolved from `MEMBERS_TABLE`, pinned in `sam/members/samconfig.toml`):
  - `member#<id>`, `member#<id>#delegates`, `member#<id>#payment#<pid>`
- **`membershiptype#<code>` is RETIRED (03b)** — it does not exist as a storage family anymore.

> **Correction (grounded in the code):** the `config#*` rows (vocabulary + fees) live in
> `governance_projection`, NOT `sam-members` — see `_config_reader_base.py` /
> `projection_config_write_repository.py`. The fee catalog follows the vocabulary there (Option A).

## Infrastructure & Code Changes Required (table-naming alignment — spec R8.10)

Closing the `sam-members-test` (suffix) → `test_sam-members` (prefix) inconsistency needs **no
infrastructure change and no data migration** — the deploy is already correct. Only stale text is
corrected.

**Already correct — no change (verified):**
- `sam/members/samconfig.toml` — `[test.deploy.parameters]` already sets
  `MembersTableName=test_sam-members` and `GovernanceProjectionTableName=test_governance_projection`.
- `sam/members/template.yaml` — `MEMBERS_TABLE: !Ref MembersTableName`; IAM is scoped to the
  **exact** `${MembersTableName}` ARN (+ `/index/*`) → the name form is **not** IAM-sensitive.
- **CONFIRMED live (2026-11-30, account `506221081911` / `eu-west-1`):** `aws dynamodb list-tables`
  shows `test_sam-members` + `test_governance_projection` exist and there is **no** `sam-members-test`.
  (The `Xxxx-Test` tables in that account — `Members-Test`, `Memberships-Test`, `Payments-Test`,
  `Orders-Test`, … — belong to the legacy h-dcn app and are managed outside the stack / `Retain`.)

**Code / doc changes required (this spec's tasks):**
- `sam/members/repository/_table_schema.py` — fix the module docstring: `sam-members-test` →
  `test_sam-members`; "suffix" → "`test_` prefix"; add the `samconfig.toml` pointer. *Done in this
  change.*
- `sam/members/repository/table_design.py` — fix the module docstring/comments (the file this design
  cites): suffix form → `test_sam-members` prefix. *Done in this change.*
- `scripts/onboarding/members/_generic/provision-members-tables.py` — fix the naming docstring +
  the local-emulator example to the prefix form; correct the stale `table/sam-*` wildcard IAM note
  (IAM is exact-ARN). *Done in this change.*
- `sam/tests/test_provision_members_tables.py` + `sam/tests/test_hdcn_backfill.py` — update the TEST
  table-name fixtures/assertions to the prefix form (change-with-tests, paired with the provision
  script / `table_design` above). *Done in this change.*
- `.kiro/steering/35-sam-module-architecture-sam.md` — add the source-of-truth pointer
  (`samconfig.toml`) and record that the `-test` suffix form is retired. *Done in this change.*
- `.kiro/specs/Members/01 - members-config-projection-and-cleanup/s5-members-first-migration/s5d-member-scope-assignment/activation-dev-test.md`
  — update the two TEST-table references to `test_sam-members`. *Done in this change.*
- `sam/members/docs/data-model.md` — already uses `test_sam-members` (no change).
- this `design.md` — the table-name mention above. *Done in this change.*

**Explicitly NOT required:** renaming any DynamoDB table, re-seeding/migrating data, or changing
IAM — the resolved name is already `test_sam-members` and naming is exact-ARN scoped.

## 1. Vocabulary Record — `config#fields`

The vocabulary is the `membership_type` field's inline `options`. Money is **not** stored here.

```json
{
  "tenant_id": "h-dcn",
  "sk": "config#fields",
  "entity_type": "field_config",
  "version": 7,
  "overrides": {
    "membership.membership_type": {
      "options": [
        { "value": "gewoon_lid",        "label": { "nl": "Gewoon lid",    "en": "Regular member" }, "allowed": true,  "order": 10 },
        { "value": "gezins_lid",        "label": { "nl": "Gezinslid",     "en": "Family member" },  "allowed": true,  "order": 15 },
        { "value": "erelid",            "label": { "nl": "Erelid",        "en": "Honorary member" },"allowed": true,  "order": 20 },
        { "value": "donateur",          "label": { "nl": "Donateur",      "en": "Donor" },          "allowed": true,  "order": 30 },
        { "value": "gezins_donateur",   "label": { "nl": "Gezinsdonateur","en": "Family donor" },   "allowed": true,  "order": 35 },
        { "value": "sponsor",           "label": { "nl": "Sponsor",       "en": "Sponsor" },        "allowed": true,  "order": 40 },
        { "value": "contact",           "label": { "nl": "Contact",       "en": "Contact" },        "allowed": true,  "order": 45 },
        { "value": "overig",            "label": { "nl": "Overig",        "en": "Other" },          "allowed": true,  "order": 50 }
      ]
    }
  }
}
```

Rules:
- `value` is **immutable** (it is the join key). Only `label`, `order`, `allowed` are editable.
- `allowed: false` = **retired**: existing members keep it (grandfathered), it cannot be newly assigned.
- **Public-form visibility is NOT `allowed`.** It is the field's existing `application_choices` subset (`application_visible`/`application_required`) — so `erelid` can be `allowed: true` (board can still assign it) yet absent from the public signup form.

## 2. Fee Catalog Record — `config#membership_fees`

All money lives here, keyed by the same type code. One item, one read, its own `version`.

```json
{
  "tenant_id": "h-dcn",
  "sk": "config#membership_fees",
  "entity_type": "membership_fees",
  "version": 3,
  "currency": "EUR",
  "rounding": "HALF_UP",
  "fees": {
    "gewoon_lid": {
      "registration_fee": 12.00,
      "periods": [
        { "period": "2026", "fee_per_period": 77.90, "start_date": "2026-01-01", "end_date": "2026-12-31", "split_type": "monthly" }
      ]
    },
    "gezins_lid": {
      "registration_fee": 12.00,
      "periods": [
        { "period": "2026", "fee_per_period": 23.10, "start_date": "2026-01-01", "end_date": "2026-12-31", "split_type": "monthly" }
      ]
    },
    "erelid": {
      "registration_fee": 0.00,
      "periods": [
        { "period": "2026", "fee_per_period": 0.00, "start_date": "2026-01-01", "end_date": "2026-12-31", "split_type": "none" }
      ]
    },
    "sponsor": { "registration_fee": 0.00, "periods": [ { "period": "2026", "fee_per_period": 50.00, "start_date": "2026-01-01", "end_date": "2026-12-31", "split_type": "none" } ] },
    "contact": { "registration_fee": 0.00, "periods": [ { "period": "2026", "fee_per_period": 0.00, "start_date": "2026-01-01", "end_date": "2026-12-31", "split_type": "none" } ] }
  }
}
```

- **Single source of truth for the fee: `periods[].fee_per_period` ("`price_period`").** The per-period price is stored on the membership type's fee entry as its applicable `periods[].fee_per_period`, and is named **`price_period`** (a period may be a year **or** a season). There is **no** separate `price_year`.
- Money is written as plain numbers / `Decimal` (via boto3 **resource** API), **not** DynamoDB wire format (`{"N": ...}`), which would be stored as a literal map.
- A per-type `counts_as_member` flag (whether a type counts toward the members account) is **deferred / Out of Scope** — the catalog does not require it in this change.
- `currency` is per-catalog. A `vat_rate`/tax attribute is **NOT** part of this scope — VAT is an invoicing concern owned by the billing/FIN plane (see the spec's Out of Scope).
- Periods must not **overlap** and must not **gap** (validated on write).

## Reference Integrity — the Link to the Member's Enum String

The definition and the member record are joined by a **soft foreign key on the type code**:

```
vocabulary:    option.value  (== type_code)
fee catalog:   fees[type_code]
member:        membership.membership_type
```

They MUST be string-equal. DynamoDB enforces nothing — the **domain layer is the authority** (`sam/members/domain/_membership_writes_validation.py`, design C8 / R2.4):

| Situation | Result |
|---|---|
| value matches an option with `allowed: true` | accepted |
| value matches no option | `errors.membershiptype.unknownReference` (422) — read-stable, save-blocked until changed |
| value matches an option with `allowed: false` (retired) | `errors.membershiptype.retired` (422) for new/changed values; existing members keep it |
| the field carries no options at all | any present value is an unknown reference |

- `value` uniqueness per tenant is the join key guarantee.
- Retirement is `allowed: false` — never a delete, so historical members stay resolvable.
- The check runs only on **create / changed-value updates** — never on reads.
- Fee lookup by `type_code` must tolerate a missing fee entry (treat as 0 + warn), so a vocabulary addition never breaks billing.

## Fee Calculation Design

Let `P` = the period covering the join date; `months_in_period` = full months in `P`; `months_active` = months from the join month through the period end (**the join month counts as a full month**), so `months_active = months_in_period - (join_month_index - 1)`.

- `split_type = "monthly"` (new member):
  $$	ext{start\_rate} = \left(rac{	ext{fee\_per\_period} 	imes 	ext{months\_active}}{	ext{months\_in\_period}}ight)_{	ext{HALF\_UP}} + 	ext{registration\_fee}$$
- `split_type = "none"` (new member): full `fee_per_period + registration_fee`, regardless of join date.
- **Existing member (renewal):** the period's `fee_per_period`; **no proration and no
  `registration_fee`** (the registration fee is a new-member charge only).

Money rules (mandatory):
- Use `Decimal` throughout — never `float`.
- **Multiply before dividing** (`fee_per_period * months_active / months_in_period`), then `quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)`.
- `rounding: "HALF_UP"` is recorded on the fee catalog so all services agree (Python's default is `ROUND_HALF_EVEN`).

### Worked Examples (Fee Matrix)

| type | fee/period | split | registration | months_active | start_rate |
|---|---|---|---|---|---|
| Gewoon lid | 77.90 | monthly | 12.00 | 8 | 63.93 |
| Gezinslid | 23.10 | monthly | 12.00 | 9 | 29.33 |
| Donateur | 77.90 | monthly | 12.00 | 7 | 57.44 |
| Gezinsdonateur | 23.10 | monthly | 12.00 | 4 | 19.70 |
| Erelid | 0.00 | none | 0.00 | — | 0.00 |

Verification: 77.90×8/12 + 12 = 63.93; 23.10×9/12 + 12 = **29.325 → 29.33 (HALF_UP; HALF_EVEN would give 29.32)**; 77.90×7/12 + 12 = 57.44; 23.10×4/12 + 12 = 19.70.

## Read / Write Patterns

- **Hot read (signup form / fee preview):** `GetItem(config#fields)` + `GetItem(config#membership_fees)` — or one `BatchGetItem`. Both small, both cacheable per tenant.
- **Write vocabulary:** `UpdateItem(config#fields)` with a conditional `version` check (label/order/allowed only; `value` immutable).
- **Write fees:** whole-object `put_config(config#membership_fees)` (a versioned `put_item`, its **own** `version` stamp — independent of vocabulary edits). Mirrors `config#scope`/`config#mail`; strict CAS / 409-on-stale is a **deferred** cross-cutting enhancement (see the spec's R9 current-state note).
- **Read members:** `list_members(tenant_id)` queries the `member#` prefix, keeps bare `member#<id>` items (unchanged).

## Derived Fee — Read Path, Caching & Algorithm (chosen mechanism)

The member fee is a **derived calculated field** (spec R12) — read-only, never stored, no payment record.
Its derivation needs the tenant's **fee catalog**, which is **one small record per tenant**.

**Chosen mechanism — load once per invocation, cache, compute in memory.**

1. **One read, with the field config.** On any path that resolves field config / enriches members, load
   `config#membership_fees` **together with** `config#fields` — a single `BatchGetItem` (or two
   `GetItem`s) through the repository config reader, alongside the existing `config#scope` / `config#mail`
   accessors. The per-invocation tenant-partition cache already used by the config reader
   (`_config_reader_base` / `projection_config_reader` — one read per tenant per invocation) is reused, so
   no path reads the catalog twice.
2. **No per-member read.** Enrichment computes every member's fee **in memory** from the loaded catalog —
   zero extra DynamoDB calls per member.
3. **Cache correctness (version-aware).** The catalog carries its own `version`; a cached copy is valid
   only while that version matches. Cross-invocation (warm-Lambda) caching MAY reuse a copy but MUST be
   invalidated on `version` change — the module's per-invocation cache is the safe default today.
4. **Money standard.** The catalog is read via the **boto3 resource** client (numbers arrive as
   `Decimal`, never `float`); the derived field SHOULD render a **currency-formatted string**
   (`price_period` + `currency`) rather than a raw float, so display never drifts. API serialization uses
   `handler/_http._json_default` (Decimal → int if integral, else float).

**Fee algorithm (simple — spec R12.10 / R5.3).** If the member's join date is in the **actual/current
period** (a new member joining this period), use the **start-date-based** computation for that type's
period (spec R4 — prorated `+ registration_fee` for a mid-period join). **All other cases** — an
**existing member** (joined before the current period) — use the **current period's** **`price_period`**
(`fee_per_period`) with **no** proration and **no** registration fee.

## Fee Catalog Authoring UI (TenantAdmin — spec R14)

The fee catalog is authored on the **Members config** surface (the same place the vocabulary is
managed), because R13.3 gives the Tenant Administrator sole authority over both.

**Placement.** A "Membership fees" tab in `MembersAdminPanel` renders `MembershipFeesEditor`
(`frontend/src/components/TenantAdmin/MembersConfig/`). It talks to the module API only —
`getMembershipFees()` (GET `/members/config/membership_fees`, `members:admin`) and
`writeMembershipFees()` (the existing PUT, R2.7) — never DynamoDB directly (steering 39).

**Rows — vocabulary ⊕ catalog.** `buildFeeRows(fieldConfig, catalog, lang)` merges the
`membership_type` inline options (R1) with the catalog keys, so (a) an unconfigured type still
appears (badge "not configured") and (b) a catalog entry whose type left the vocabulary still appears,
so an orphan can be repaired. Each row resolves the **current** period against today
(`currentPeriodOf`) — the same `[start_date, end_date]` rule the derivation uses (R5.3) — so the table
shows exactly what `membership_fee` computes for an existing member (R12.10).

**Every column is filterable + sortable** (the shared table framework: `FilterableHeader` +
`useFilterableTable`, steering 32) — not just the type name. The row carries DERIVED fields so the
framework behaves correctly while the cells stay formatted: `registrationText` / `currentFeeText`
(currency-free decimals → a user can filter "12"), `registrationValue` / `currentFeeValue` (numbers,
because `useTableSort` only compares numbers as numbers), `currentRange` (range text) /
`currentStart` (ISO → chronological sort), and `statusKey` + `statusRank` (enum filter; semantic order
current → planned-only → not configured). Rows without a value sort last (framework nullish rule).

**Flow — mirror of the Members list (steering 32).** Row click → **read-only view modal**
(`MembershipFeeViewModal`) → explicit **Edit** → **edit modal** (`MembershipFeeEditModal`). Read-only
first keeps a permission-sensitive money record from being changed by a stray click; the edit modal is
Formik + Yup with ghost Cancel / orange Save and `closeOnOverlayClick={false}`. Chakra inputs are
bound with `Field as={Input|Select}` (the house pattern) — a raw `<Input name=…>` is NOT connected to
Formik and silently renders empty.

**Validation.** The client mirrors the SAM rules for UX only (`periodProblems` — inverted ranges,
overlaps, gaps) plus the money/date regexes; the **SAM validator is the authority** (R2.7), so a
client/server disagreement surfaces as the server's message, never a silent write.

**Period authoring — append, never overlap.** The design decision fixes the period shape as a
calendar-year season (`periods[]` = `period`, `fee_per_period`, `start_date`, `end_date`,
`split_type`). The editor therefore seeds a new period with `nextPeriodAfter(last)`: `start_date` =
previous `end_date` + 1 day, `end_date` = 31 Dec of that year, inheriting the previous
`fee_per_period` and `split_type`. A same-year default would OVERLAP the existing period and the
contiguous/gap-free rule (client **and** SAM) would reject the whole catalog — which is exactly the
"only one period" symptom to avoid. So raising a rate is "Add period → change the amount", and a
mid-season split is "Add period → shorten the previous `end_date`" (the new label reads `2026-07`).
This is why the add button is `type="button"` inside the Formik `<Form>` and the pushed value comes
from the live `values.periods`, not a constant. The control sits **beside the "Periods" heading**
(outline/orange `+ Add period`) with a one-line hint (contiguous rule + "the period covering today
drives the member fee") and a "no periods yet" empty row — a below-the-fold ghost button reads as
"there is no way to add a period". An entry that already exists with `periods: []` keeps that empty
list (no auto-seeded period); only a not-yet-configured type is seeded one calendar-year period.

**Dark surface + light-mode Chakra.** The modal hardcodes a dark surface (`bg="gray.800"`) while the app
runs in **light** color mode, and Chakra's `ghost` button variant resolves to `gray.800` in light mode —
so a ghost Cancel/Close renders black-on-black. The footers therefore carry only the primary action
(Save in the edit modal, Edit in the view modal); closing uses the standard modal ✕ / ESC / backdrop
policy. The remove-period control is a ghost `IconButton` with an explicit `color="whiteAlpha.800"`,
and the period inputs have explicit widths (`7rem` / `9.5rem`, `size="4xl"` modal) so an ISO date is
never truncated to its year.

**Write shape.** `withFeeEntry(catalog, typeCode, entry)` returns the **whole** catalog with one type
replaced, money normalized to decimal strings and periods sorted by `start_date`. That merge is the
single place the UI builds a write body, because the whole-object PUT would erase every other type if
only one entry were sent.

## Considerations / Watch Points

- Keep `entity_type` on every item (`field_config`, `membership_fees`, `member`, `payment`) for stream filters and debugging.
- `name_dob_index` stays sparse: never put GSI key attributes on config rows.
- Filter DynamoDB Streams on `entity_type`.
- Do not blur the two meanings:
  - *Membership definitions* → `config#fields` (vocab) + `config#membership_fees` (money).
  - *Member instances / history* → per-member collection (`member#<id>#membership#<mid>`).
- **Periods grow yearly.** Fine for decades at ~10 types; the catalog is read whole and periods are used **as-is** (no historical splitting — **out of scope**).
- Vocabulary edits must **merge** existing options, never blindly overwrite the `overrides` map (protects unrelated fields).

## When to Split into a Separate Table

Only if lifecycle/backup/PITR/encryption/retention differ significantly, or throughput diverges. At ~10 records none applies.

## Decisions

Resolved:
- **Season / period billing** → explicit `periods[]` with `fee_per_period`, `start_date`, `end_date`, `split_type` (`monthly` | `none`). Calendar-year is the default period shape.
- **Family / household** → expressed as a membership type (`gewoon_lid` / `gezins_lid`); no household entity.
- **Compute vs store the fee** → the fee is **computed on read** and surfaced as a Members **calculated field** (derived, read-only, never stored); **no payment record** is written or read (payment management / storage is out of scope).
- **One record vs per-type** → one vocabulary record + one fee record.

Confirmed with the tenant:
- Rounding rule: **HALF_UP**; partial-month rule: **join month counts as a full month**. *(Confirmed.)*
- `erelid`: an **ordinary membership type** — **no special code**; managed by the member administrator like any other type.
- Permissions: **Tenant Administrator only** for editing membership definitions (fee + vocabulary); no separate fee-vs-label split.
- Fee numbers are shown **per membership type**; a `counts_as_member` (account-membership) boolean is **deferred / Out of Scope**.
- Fee changes are **managed by the Tenant Administrator** (effective-dated periods); **no retroactive-application code**.

## Cross-References

- `generic-membership-design.md` — Lidmaatschap Beheer.
- `sam/members/docs/data-model.md` — live model (03b unified enum).
- `sam/members/repository/table_design.py` — key shape and item builders.
- `sam/members/domain/_membership_writes_validation.py` — reference validation.
- `sam/members/migration/membership_type_catalog_to_field_options.py` — 03b fold.
- `sam/members/repository/_members_repository_read.py` / `_members_repository_create.py` — read/write paths.

## Period / Season Billing (Generalized Fee Model)

The `periods[]` array **is** the effective-dated fee history — there is no separate `rate_history`. Each entry:

- `period` — identifier (`"2026"`, `"2026-2027"`, `"season"`).
- `fee_per_period` — the fee for that period.
- `start_date`, `end_date` — boundaries (non-overlapping, gap-free).
- `split_type` — `monthly` (prorate mid-period join) or `none` (full fee regardless).

Resolving the rate: **for a new member joining in the current period**, pick the entry whose `[start_date, end_date]` contains the **join date** (= the current period) and prorate (R4). **For an existing member (joined before the current period), the calculated fee is the CURRENT period's `price_period`** — never the join-date period, and never prorated. Adding next year's rate = append one entry; the catalog is append-only, so a past period stays resolvable and the derived fee remains correct for historical records — no separate rate history and no payment store.

Worked implication: a soccer club season `period = "2026-2027"`, `start_date = 2026-08-01`, `end_date = 2027-06-30`, `fee_per_period = 250.00`, `split_type = "monthly"` — an October join pays `250 × months_active / 11` HALF_UP + registration.

## Family / Household as a Type

Family pricing is a **membership type**, not a household entity:
- h-dcn: `gewoon_lid` (regular) and `gezins_lid` (family) — ordinary vocabulary options.
- Other tenants define their own codes (`gezin`, `familie`, `household`).
- No household/group entity; a member references one type code.

## Contacts & Delivery Preferences (tenant-neutral)

Member administration also tracks **contact roles** and a **delivery preference**. These are *not* membership types in the billing sense.

| Field | Meaning |
|---|---|
| `membership.membership_type` | Primary type code, e.g. `sponsor`, `contact` (options in `config#fields`). |
| `communication_delivery` (overlay) | Tenant-defined, e.g. `digital` / `paper` (h-dcn calls this "clubblad"). |
| fee catalog `counts_as_member` | **Deferred / Out of Scope** — a per-type account-membership flag (not built in this change). |

- `sponsor` / `contact` are ordinary vocabulary options (same inline enum model), but **not** household/contact *sub-records*.
- A member holds **one** `membership_type` and **one** `communication_delivery` value; these are **independent** — changing type does not change delivery, and vice versa.

### Worked Example (Sponsor)

```jsonc
{
  "tenant_id": "h-dcn",
  "member_id": "<UUID>",
  "membership": {
    "joined_date": "2010-01-01",
    "member_number": "M01002",
    "membership_type": "sponsor",
    "status": "active"
  },
  "overlay": { "communication_delivery": "digital" }
}
```

- Joining as `sponsor` (a) sets the type and (b) does **not** imply any delivery preference — the overlay is set independently.
- Switching `gewoon_lid` → `sponsor` changes only `membership_type`; `communication_delivery` is untouched.
