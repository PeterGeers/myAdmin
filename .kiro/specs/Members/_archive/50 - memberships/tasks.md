# Implementation Plan: Membership records — vocabulary + fee catalog (50 - memberships)

## Overview

Deliverable: a **derived Members calculated field** (`membership_fee`) that shows each member's fee
from their membership type's entry in the new tenant config record **`config#membership_fees`**.
Read-only, never stored, computed on read — **no billing / no payment record** (R12; design
"Derived Fee — Read Path, Caching & Algorithm").

The vocabulary already lives inline on `config#fields` (`membership_type` options, 03b) — **reused,
not rebuilt** (R1). The new work is: the fee-catalog record (R2), its write/validation (R9/R10), the
fee-calculation rules (R4/R5), the calculated field itself (R12), and the load-once + cache read path
(R12.11).

Languages: **Python** (SAM Members plane `sam/members/`), **TypeScript** (frontend). The design
specifies the seams — no language/structure selection required.

Rollout: **additive** — no destructive migration. The `config#membership_fees` record is created on
first write; the calculated field is additive to the resolved field config. The only already-shipped
change this session is the **table-naming alignment** (Task 8, DONE).

Shell hints — READ `.kiro/steering/41-shell-environment.md` first (authoritative for this WSL
workspace): the UNC-vs-POSIX path split; inline POSIX `cd` (never the `cwd` param); the terminal
reports `Exit Code: -1` even on success — judge by the in-band `<<<DONE marker=$?>>>` marker; pagers
disabled; Python venv `backend/.venv`; scratch under repo-root `.agent-output/`; AWS caveats
(`personal` vs `nonprofit-deploy`). Tech stack + file-size guidance: `.kiro/steering/11-tech-stack.md`.

## Tasks

- [x] 1. Fee-catalog record — config-row token + read (R2, R8) — **DONE**
  - [x] 1.1 Add the `config#membership_fees` config-id token (shared schema)
    - `backend/src/services/projection_schema.py`: `CONFIG_ID_MEMBERSHIP_FEES = "membership_fees"` (the single source the reader + the Flask builder agree on); re-exported as `_CONFIG_ID_MEMBERSHIP_FEES` in `sam/members/repository/_config_reader_base.py`
    - The fee catalog is a SIBLING `config#` row to `config#fields` in **`governance_projection`** (NOT `sam-members` — see the design correction); the `#`-join lives in `build_sort_key`
    - _Steering: 35-sam-module-architecture-sam, 39-backend-data-access-sam-dynamodb, 38-sam-module-field-config, 11-tech-stack_
    - _Requirements: 2.1, 2.2, 8.9_
  - [x] 1.2 Add the read accessor (resolved view + per-invocation cache)
    - `sam/members/repository/_membership_fees_reader.py` (new `_MembershipFeesReadMixin`): `get_membership_fees(tenant_id) -> dict` returns the resolved `{currency, rounding, fees{}, version}` via `_find_config_row` (reuses the per-invocation partition cache; empty-is-valid; NO physical keys cross the boundary, steering 39); composed into `MembersProjectionReader` (`projection_config_reader.py`)
    - Money stays `Decimal` (boto3 resource client); NO `{"N":…}` wire format (R2.5)
    - _Steering: 39-backend-data-access-sam-dynamodb, 35-sam-module-architecture-sam, 11-tech-stack_
    - _Requirements: 2.1, 2.3, 2.4, 2.5, 12.11_
  - [x] 1.3 Tests (change-with-tests)
    - `sam/tests/test_membership_fees_reader.py`: present → resolved view; missing → `{}`; malformed `fees` → `{}`; no physical keys; `Decimal` preserved; one Query per partition; other-tenant isolation. Existing `test_members_projection_reader.py` still green.
    - **Validates: Requirements 2.1, 2.4, 2.5**
    - `backend/.venv/bin/python -m pytest sam/tests/test_membership_fees_reader.py -q` → green

- [x] 2. Fee-catalog write path + validation (R2.7, R9, R10.6) — **DONE**
  - [x] 2.1 Whole-object write `PUT /members/config/membership_fees` (TenantAdmin-gated; versioned)
    - Added `membership_fees` to BOTH allowlists: `sam/members/handler/_dispatch_services_shared._WRITABLE_CONFIG_IDS` (so `PUT /members/config/{configId}` accepts it) and `sam/members/repository/projection_config_write_repository._WRITABLE_CONFIG_IDS`
    - The write is the existing whole-object `put_config` (a versioned `put_item`, mirroring `config#scope`/`config#mail`), writing the `config#membership_fees` row in **`governance_projection`**; the route's `members:admin` gate (Tenant Admin) already applies
    - **DEFERRED (cross-cutting):** strict optimistic-concurrency CAS / **409-on-stale** (R9.2/R9.3) is NOT wired for `config#*` whole-object writes today (scope/mail are also last-writer-wins); the write is versioned (a new stamp) but not conditional. Tracked as a follow-up over the whole `config#*` surface — not fees-specific
    - _Steering: 39-backend-data-access-sam-dynamodb, 38-sam-module-field-config, 30-backend-api-flask-mysql (caller-safe errors), 35-sam-module-architecture-sam, 11-tech-stack_
    - _Requirements: 2.1, 9.1, 10.6, 13.3_
  - [x] 2.2 Write validation — periods non-overlapping + gap-free; money as `Decimal`
    - `sam/members/domain/_config_write_shaping._validate_membership_fees_body` (+ helpers): shapes + validates `{currency (default EUR), rounding (default HALF_UP), fees{type_code: {registration_fee, periods[]}}}`; money → `Decimal` (2dp, HALF_UP); `periods[]` non-overlapping + gap-free (R2.7); a `counts_as_member` flag is DROPPED (R2.6). Wired into the per-id dispatch (`_config_write_validation._validate_body`)
    - _Steering: 38-sam-module-field-config, 39-backend-data-access-sam-dynamodb, 30-backend-api-flask-mysql, 11-tech-stack_
    - _Requirements: 2.2, 2.3, 2.6, 2.7, 4.6_
  - [x] 2.3 Tests (change-with-tests)
    - `sam/tests/test_membership_fees_write.py`: happy-path shaping + defaults; `counts_as_member` dropped; overlap/gap → `ConfigWriteValidationError` (nothing written); negative/non-numeric money rejected; contiguous-across-years accepted; both allowlists include `membership_fees`; write→read round-trip. (No 409 test — CAS deferred, see 2.1.)
    - **Validates: Requirements 2.3, 2.6, 2.7, 10.6**
    - `backend/.venv/bin/python -m pytest sam/tests/test_membership_fees_write.py -q` → green

- [x] 3. Fee-calculation helpers — proration + tenure rule (R4, R5) — **DONE**
  - [x] 3.1 `sam/members/domain/membership_fees.py` (new): `resolve_price_period` + `start_rate` + `compute_member_fee`
    - `resolve_price_period(fee_entry, reference_date)` → the CURRENT period's `fee_per_period` (the existing-member value, R5.3/R4.4); `compute_member_fee(fee_entry, joined_date, reference_date)` implements the tenure rule: **new member joining in the current period** → `start_rate` (prorated + registration); **existing member** (joined before current) → current period price, no proration, no registration
    - `start_rate(...)` (new member): `HALF_UP(fee_per_period × months_active / months_in_period) + registration_fee` (R4.2); `split_type = "none"` → full `fee_per_period + registration_fee` (R4.3)
    - Money: `Decimal` throughout; multiply BEFORE divide; `quantize(Decimal("0.01"), ROUND_HALF_UP)` (R4.5); honors the catalog `rounding` token (HALF_UP/HALF_DOWN/HALF_EVEN)
    - Pure + storage-agnostic + tenant-agnostic (steering 35)
    - _Steering: 35-sam-module-architecture-sam, 38-sam-module-field-config, 11-tech-stack_
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 5.3, 5.5_
  - [x] 3.2 Tests — worked examples + tenure/fee resolution (change-with-tests)
    - `sam/tests/test_membership_fees_calc.py` (17): the R4.7 matrix (63.93 / 29.33 / 57.44 / 19.70 / none-split 0.00); the HALF_UP-vs-HALF_EVEN case (29.33 vs 29.32); `split_type "none"`; new-vs-existing tenure; the season shape (`250 × 9/11 = 204.55`); month math
    - **Validates: Requirements 4.2, 4.3, 4.4, 4.5, 4.7**
    - `backend/.venv/bin/python -m pytest sam/tests/test_membership_fees_calc.py -q` → 17 passed

- [x] 4. Derived fee calculated field (R12.1–R12.5) — **DONE (registry + derivation)**
  - [x] 4.1 Registry entry `membership_fee` in `calculated_fields.py`
    - Added `CalculatedField(key="membership_fee", group=MEMBERSHIP, type=STRING, label {nl "Lidmaatschapsbijdrage" / en "Membership fee"}, inputs=("membership.membership_type", "membership.joined_date"), functional_group="membership", order=50)` — derived, read-only, **never stored** (R12.1/R12.2)
  - [x] 4.2 Catalog-aware derivation (context-aware `evaluate`)
    - Extended `CalculatedField` with an optional `context_compute` + `evaluate(record, context=None)`; `compute_calculated_fields(record, context=None)` threads it. The fee field's `_derive_membership_fee(record, context)` reads `context["fee_catalog"]`, resolves type → entry → `compute_member_fee` (Task 3), and formats a **currency string** (e.g. `€ 77.90`); missing catalog / type / fee entry / covering period → `None`, never a raise (R12.3/R12.5/R12.10)
    - `_enrich_calculated` now accepts an optional `context` (prep). **The load-and-pass wiring is Task 5** — so until then the field resolves to `None` on reads
  - [x] 4.3 `attribute_catalog.py` — the inventory is a derived view over `CALCULATED_FIELDS`, so the new field joins it automatically and the **drift guard stays green** (no hand-edit)
  - [x] 4.4 Tests
    - `sam/tests/test_membership_fee_calcfield.py` (registry + derivation: new vs existing member, currency formatting, no-catalog/unknown-type/missing-type → `None`, compute-all with/without context). Updated `test_calculated_fields.py` (key set + `context_compute` computable), `test_field_classification_traceability.py` (new row), `test_attribute_catalog.py` (`context_compute` on the non-attribute allow-list), and `test_field_resolver.py` (locked baselines). **Green.**
    - **Validates: Requirements 12.1, 12.2, 12.3, 12.5, 12.6, 12.9**
    - `backend/.venv/bin/python -m pytest sam/tests/test_membership_fee_calcfield.py sam/tests/test_calculated_fields.py sam/tests/test_attribute_catalog.py sam/tests/test_field_classification_traceability.py sam/tests/test_field_resolver.py -q` → green

- [x] 5. Read path + caching (R12.11; design "Derived Fee — Read Path, Caching & Algorithm") — **DONE**
  - [x] 5.1 Load the catalog once per read call; thread it into the enrichment
    - `MembershipService` gains an injectable `membership_fees_provider` (default `None`); `_membership_reads._fee_context(tenant_id)` builds `{"fee_catalog": ...}` ONCE per `list_members` / `list_members_page` / `get_member` / self-member read and passes it to `_enrich_calculated(member, context)` — so a batch of N members triggers **ONE** catalog read, no per-member DB read (R12.11)
    - Production wiring (`sam/members/handler/app.py`): `_ProjectionMembershipFeesProvider` — a stable indirection over a **fresh** `MembersProjectionReader` per call (mirrors `_ProjectionOverlayProvider` / `_ProjectionFormSlugProvider`), so the catalog always reflects the current projection (version-aware by fresh read); honours the overlay test-override seam. The reader reuses one partition Query across the whole member loop.
    - Fail-safe: no provider (tests) → field omitted; missing catalog → `{}` → `None` (empty-is-valid); a deny-by-default scope short-circuits before any catalog read
  - [x] 5.2 Tests
    - `sam/tests/test_membership_fees_readpath.py` (4): list enriches the fee with **one** catalog read for N members; `get_member` enriches; no-provider → field omitted; deny-scope → zero catalog reads. Plus member-reads / routes / service-constructing suites green.
    - **Validates: Requirements 12.11**
    - `backend/.venv/bin/python -m pytest sam/tests/test_membership_fees_readpath.py -q` → green

- [x] 6. Surface the field (R12.6, R12.9, R7; frontend) — **DONE**
  - [x] 6.1 The field flows automatically as a resolved calculated column; shipped labels seeded
    - `GET /members/field-config` already surfaces every resolved field incl. calculated ones; `membership_fee` is a first-class READ-ONLY column candidate (type `string`; value is the backend's currency string `"€ 77.90"`). Column chooser / filter (string) / CSV export ride the existing shared framework — no field-specific code (steering 32)
    - Shipped-label i18n seeded: `frontend/src/locales/en/admin.json` + `nl/admin.json` gain `membersConfig.field.membership_fee` — `"Membership fee"` / `"Lidmaatschapsbijdrage"` (the `LABEL_KEY_SCHEME` `admin:membersConfig.field.<key>`)
    - _Steering: 32-frontend-ui, 38-sam-module-field-config, 11-tech-stack_
    - _Requirements: 12.6, 12.9, 7.2, 7.3, 7.4_
  - [x] 6.2 Tests
    - `frontend/src/__tests__/membersConfig-translations.test.ts`: `membership_fee` added to the transcribed `EXPECTED_FIELD_KEYS`; completeness + EN/NL-parity + no-undeclared-key guards pass. (Column render/filter/export are covered by the generic session-column framework, where calculated fields are first-class — `years_member` etc.)
    - **Validates: Requirements 12.6, 12.9**
    - `cd frontend && npx vitest --run src/__tests__/membersConfig-translations.test.ts` → 7 passed

- [x] 7. Vocabulary + reference integrity — verify existing (R1, R3; do NOT rebuild) — **DONE**
  - [x] 7.1 Confirmed R1/R3 hold on the post-03b code — regression coverage only (no rebuild)
    - Vocabulary = inline `membership_type` options on `config#fields` (R1); the reference check in `_membership_writes_validation._validate_membership_type_reference` reads the FIELD's options (unknown → `errors.membershiptype.unknownReference`; retired → `errors.membershiptype.retired`; create/changed-value only) (R3). Both LIVE from 03b — not rebuilt.
    - Config rows (`config#fields`, `config#membership_fees`) carry NO `name_dob_key` → the sparse `name_dob_index` is untouched (R8.7)
    - _Steering: 38-sam-module-field-config, 39-backend-data-access-sam-dynamodb, 11-tech-stack_
    - _Requirements: 1.1, 1.2, 1.4, 3.2, 3.3, 3.4, 3.5, 3.7, 8.7_
  - [x] 7.2 Tests
    - `sam/tests/test_membership_type_reference_regression.py` (8): allowed accepted via FIELD options with a repo that RAISES if the retired catalog is touched (proves R1/R3 field-options-only); unknown → `unknownReference`; retired → `retired`; field with no options → any value unknown; config rows (`fields` / `membership_fees`) written via the repo carry no `name_dob_key`; `normalize_name_dob_key` sparse/present. Existing `test_membership_type_reference_field_options.py` (13) still green.
    - **Validates: Requirements 1.1, 3.4, 3.5, 3.7, 8.7**
    - `backend/.venv/bin/python -m pytest sam/tests/test_membership_type_reference_regression.py sam/tests/test_membership_type_reference_field_options.py -q` → 21 passed

- [x] 8. Table-naming alignment (R8.10) — DONE this session
  - [x] 8.1 Correct `sam-members-test` (suffix) → `test_sam-members` (prefix) across code + docs
    - DONE. Fixed: `sam/members/repository/table_design.py`, `sam/members/repository/_table_schema.py`, `scripts/onboarding/members/_generic/provision-members-tables.py`, `sam/tests/test_provision_members_tables.py`, `sam/tests/test_hdcn_backfill.py`, the `s5d` activation doc, `.kiro/steering/35-sam-module-architecture-sam.md` (rule 6 now names `samconfig.toml` as the source of truth). **Confirmed live** (`aws dynamodb list-tables`, `506221081911` / `eu-west-1`): `test_sam-members` exists; no `sam-members-test`. No infra/data change.
    - `pytest sam/tests/test_provision_members_tables.py sam/tests/test_hdcn_backfill.py -q` → 204 passed
    - _Steering: 35-sam-module-architecture-sam, 23-aws-accounts, 43-cicd-deploys_
    - _Requirements: 8.10_

- [x] 9. Docs + real-data round-trip (R11.1, R11.3) — **DONE**
  - [x] 9.1 Update `data-model.md` + `config-guide.md` — **DONE**
    - `sam/members/docs/data-model.md`: added the `config#membership_fees` row to the `governance_projection` table + split-ownership note + a dedicated section (the money record, the soft-FK join on the type code, `periods[]`/`price_period`, `split_type`, currency/rounding, the derived `membership_fee` field, read-once/authored-via `PUT /members/config/membership_fees`, no billing/VAT/counts_as_member). `config-guide.md`: a plain-language "Membership fees" section (fee shown per type; TenantAdmin edits; no billing).
    - _Steering: 40-spec-workflow, 38-sam-module-field-config_
    - _Requirements: 11.1_
  - [x] 9.2 Real-data round-trip — **DONE**
    - `sam/tests/test_membership_fees_realdata_roundtrip.py` (3): the REAL h-dcn `config#fields` overlay fixture + a realistic fee catalog over the REAL reader/writer — fee catalog round-trips unchanged (Decimal money/periods); writing fees does NOT disturb the real fields row; one partition Query serves both (vocabulary + fees). Existing `test_field_config_realdata_roundtrip.py` (3) still green.
    - **Validates: Requirements 11.3**
    - `backend/.venv/bin/python -m pytest sam/tests/test_membership_fees_realdata_roundtrip.py sam/tests/test_field_config_realdata_roundtrip.py -q` → 6 passed

- [x] 10. CI/CD + promotion (R11.5; steering 43) — **DONE (audited; no new workflow/stack/IAM needed)**
  - [x] 10.1 Quality gates — **DONE (verified live)**
    - `gh workflow list --all`: **CodeQL Advanced** `active` (push+PR `main`/`test`, dispatch, weekly); **Full Test Suite** `active` (nightly `37 1 * * *`; its `sam-tests` job runs `python -m pytest` from `sam/` with NO path/marker filter, so all 61 fee tests are gated); **Main Source Guard** `active`; **Backend CI** / **Frontend CI** `disabled_manually` (documented in steering 43; re-enabling them is a separate, backlog-scoped task — not this spec). GitGuardian = local git hooks (ggshield + `scan-secrets-local.sh`) + App. Latest Full Test Suite run (main, schedule) `success`.
    - _Steering: 43-cicd-deploys_
    - _Requirements: 11.5_
  - [x] 10.2 Deploy path — **DONE**
    - `deploy-sam-members.yml` already triggers on push to `main`/`test` for `sam/members/**` + `sam/shared/**` (the whole fee feature lives under `sam/members/**`, so it deploys automatically) via OIDC `NonprofitDeployRole`, `concurrency: sam-members-deploy`, and `sam deploy --config-env test|prod` driven by `sam/members/samconfig.toml` (stacks `test_sam-members` / `sam-members`). The fee catalog sits in the EXISTING `governance_projection` table (managed outside the stack / `Retain`) — **no new stack, workflow, or IAM**. Recent Deploy SAM Members runs on `main` and `test` `success`.
    - _Steering: 43-cicd-deploys, 35-sam-module-architecture-sam_
    - _Requirements: 11.5_
  - [x] 10.3 Promote `test → main` — **READY (runbook in place)**
    - `main-source-guard.yml` requires a `test`-head source for any PR into `main`; the promote runbook (steering 43 §Promote `test` → `main`) requires gates green + the 9.2 round-trip green on TEST before the ONE `test → main` merge. The actual merge is the operational release (it fires `deploy-sam-members`), not a code change in this spec.
    - _Steering: 43-cicd-deploys_
    - _Requirements: 11.5_

- [x] 11. Fee-authoring UI — TenantAdmin table + view/edit modals (R14; steering 32/33) — **DONE**
  - [x] 11.1 Backend read seam for the editor — **DONE**
    - `MembershipService.get_membership_fees()` (delegates to the projection reader; `{}` when no provider) + route `get_membership_fees` (GET `/members/config/membership_fees`, `CAP_MEMBERS_ADMIN`) dispatched in `_dispatch_config` — the editor loads the SAME record the derived field consumes.
    - `sam/tests/test_membership_fees_route.py` (5): route contract (GET / admin / literal path), dispatch returns the reader-shaped catalog tenant-scoped, service with/without a provider.
    - _Requirements: 14.6_
  - [x] 11.2 Frontend surface — **DONE**
    - Types (`MembershipFeesCatalog` / `MembershipFeeEntry` / `MembershipFeePeriod`; `'membership_fees'` on `MembersWritableConfigId`), API (`getMembershipFees` / `writeMembershipFees`), pure model (`membershipFeesModel.ts`: `buildFeeRows`, `currentPeriodOf`, `periodProblems`, `withFeeEntry`, `formatMoney`), `MembershipFeesEditor` (one row per type, vocabulary ⊕ catalog), `MembershipFeeViewModal` (read-only → Edit), `MembershipFeeEditModal` (Formik + Yup, whole-object save), wired as a "Membership fees" tab in `MembersAdminPanel`; EN/NL `membersConfig.fees.*`.
    - Fixed during verification: the edit modal bound raw `<Input name=…>` (never connected to Formik — fields rendered empty and edits were dropped); now `Field as={Input|Select}` per the house pattern. `Center` is not exported by this Chakra build → the loader uses `Box textAlign="center"`.
    - **Multiple periods (R14.9):** "Add period" seeded the CURRENT calendar year, which overlapped the existing period and was rejected by the contiguous/gap-free rule — so the form was instantly invalid and the catalog looked locked to one period. `nextPeriodAfter()` now seeds the CONTIGUOUS next period (`start` = previous end + 1 day, `end` = 31 Dec of that year, fee + split inherited; mid-season splits label `2026-07`), and the add button is `type="button"` on the live `values.periods`.
    - **Discoverability (found on TEST):** the control was a ghost button *below* the scrolling periods table, so it read as "there is no add". It now sits beside the "Periods" heading as an outline/orange `+ Add period`, with a helper line (`periods_hint`: contiguous + "the period covering today drives the member fee") and a "Nog geen periodes." empty state when an entry has `periods: []`. Seeding was also tightened: an EXISTING entry with `periods: []` keeps it empty (no auto-period), only a not-yet-configured type gets one default period.
    - **Every column filterable + sortable (same TEST session):** only the type column was wired to the table framework (`FilterableHeader` + `useFilterableTable`). All five columns now are: money filters on the currency-free decimal text and sorts on a NUMERIC value (`useTableSort` only compares numbers as numbers), the period column filters on the range text and sorts chronologically on the ISO start, and the status column is an enum `Select` with a semantic rank (current → planned-only → not configured). The row model carries these derived fields (`registrationText/Value`, `currentFeeText/Value`, `currentRange`, `currentStart`, `statusKey/Rank`) so cells stay formatted. Default sort: type name asc.
    - **Status tri-state (same TEST session):** a configured type whose periods do not cover today showed a green "Configured" badge while the current-fee columns read empty. The badge now distinguishes **missing** (gray) / **current** (green) / **no period for today** (yellow, `status_no_current`), exposed as `data-state` on `membership-fees-status-<type>` for tests.
    - **Dark surface / light mode (same TEST session):** Chakra's `ghost` variant is `gray.800` in light mode, so the ghost Cancel/Close were black-on-black on the hardcoded `gray.800` modal (and the "×" remove icon was invisible). Footer now carries only the primary action (Save / Edit) — the standard ✕ / ESC close — the remove `IconButton` is explicitly white, and the dates are readable (`size="4xl"`, `w="9.5rem"` on both dates, `7rem` on period/fee, `10rem` on split, nowrap headers).
    - _Requirements: 14.1–14.5, 14.7, 14.9_
  - [x] 11.3 UI tests — **DONE**
    - `__tests__/membershipFeesModel.test.ts` (21): choices (incl. bare-string options), current period, rows (vocabulary + catalog-only), merge (sibling type preserved, EUR/HALF_UP seeding), period problems + `nextDay` rollover, money formatting, period seeding (`defaultPeriod` / `nextPeriodAfter`), and the table-framework row fields (currency-free text, numeric value, range/ISO start, status key/rank incl. the future-only case).
    - `__tests__/MembershipFeesEditor.test.tsx` (12): one row per type, row → read-only view, Edit → seeded edit modal, Save writes the WHOLE catalog preserving the sibling type, **Add period appends a contiguous next period and Save writes both**, Add-period affordance + hint + empty state, the status tri-state (`current` / `future` / `missing`), **every column's filter + sort** (money text filter, numeric current-fee sort, status enum filter, five sortable headers), and an empty catalog still listing every type. Dashboard suite updated for the new tab.
    - `npx vitest run …` → 40 passed (model 21, editor 12, translations 7); `pytest sam/tests -k membership_fee` → 60 passed.
    - _Requirements: 14.8_

## Task Dependency Graph

```json
{
  "waves": [
    { "wave": 1, "tasks": ["1"], "dependsOn": [] },
    { "wave": 2, "tasks": ["2", "3"], "dependsOn": ["1"] },
    { "wave": 3, "tasks": ["4"], "dependsOn": ["2", "3"] },
    { "wave": 4, "tasks": ["5", "6"], "dependsOn": ["4"] },
    { "wave": 5, "tasks": ["7"], "dependsOn": [] },
    { "wave": 6, "tasks": ["9"], "dependsOn": ["6"] },
    { "wave": 7, "tasks": ["10"], "dependsOn": ["9"] },
    { "wave": 8, "tasks": ["11"], "dependsOn": ["2", "6"] }
  ]
}
```

```
1 (fee-catalog record: schema + read)  ── the foundation
│
├─> 2 (write path + validation)   ── Change-Op + 409/422 + TenantAdmin gate
└─> 3 (fee-calc helpers)          ── R4/R5 rules (pure, storage-agnostic)
        │
4 (derived `membership_fee` calculated field)  ── needs 2 (catalog) + 3 (calc)
        │
├─> 5 (read path + caching)   ── load-once, no per-member read
└─> 6 (surface: column/filter/export)   ── frontend
        │
9 (docs + round-trip)  ── after the field is final (6)
        │
10 (CI/CD + promotion)  ── LAST (test → main gate)
```

```
2 (write path)  ──> 11 (fee-authoring UI: table + view/edit modals)  ── R14
```

Task 8 (naming alignment) is DONE (independent). Task 7 (verify existing R1/R3) is independent.
Task 11 (fee-authoring UI) builds on the write path (2) and the surfaced field (6) — DONE this session.

## Notes

- **Deliverable is the calculated field.** The headline output is `membership_fee` (R12) — derived, read-only, never stored. Do NOT add a stored fee field on the member record.
- **No billing / payment.** No payment record is created, read, or required (Out of Scope). The fee is derived on read from the catalog.
- **Catalog is one small record per tenant.** Load it ONCE with the field config and compute in memory; never a per-member read (R12.11). The cache is version-aware.
- **Money is `Decimal`** — multiply before divide, `quantize(0.01, ROUND_HALF_UP)`; serialized via `handler/_http._json_default`; the derived field should present a currency-formatted string.
- **Tenure rule (R5.3) is not a blanket "join-date lookup".** New member joining in the current period → prorated from the join date's period (+ registration); **existing member → the CURRENT period's `price_period`** (no proration, no registration).
- **Reuse, don't rebuild (R1/R3).** The vocabulary and the reference check are LIVE (03b) — verify + regression-test, do not re-implement.
- **Change-with-tests (steering 30/34/39).** Every behavioral task updates its paired test in the SAME change; the round-trip (9.2) runs against the REAL config row, never a hand-built fixture.
- **Account/identity (steering 23/41).** Deploy/migration work targets `nonprofit-deploy` (506221081911); sanity-check `aws sts get-caller-identity` before any live action.
- **No VAT/tax** in the catalog (R2.3 / Out of Scope) — VAT is an invoicing concern owned by the billing/FIN plane.
- **Deferred (Out of Scope):** per-type `counts_as_member` flag; historical-period splitting; payment/billing; retroactive fee application (TenantAdmin-managed).



