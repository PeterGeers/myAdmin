# Requirements Document

## `{{scope_slug}}` — the frozen scope-value → email-safe slug merge variable

- Status: **Draft** (requirements / design / tasks written together; review before implementation).
- Area: Members — `.kiro/specs/Members/21 - scope-slug-merge-variable/`.
- Origin: `.kiro/specs/myBacklog/myScope-Slug.md` — **graduated** into this spec. The frozen rule text
  now lives verbatim in [`scope-slug-rule.md`](scope-slug-rule.md) (moved out of `myBacklog/`, content
  unchanged; that file, not this one, is the normative contract).
- Consumers / companions (reuse, do not rebuild):
  - `.kiro/specs/Members/20 - member-analytics/pivot-output-actions/` — the SAM template store
    (`template#<id>`) + the `per_recipient` mail-merge whose `merge_values` this spec extends.
  - `.kiro/specs/Members/02 - members-config-sam-owned-write-path/` — the SAM-owned `config#scope`
    write path (`PUT /members/config/scope`) this spec adds validation to.
  - `s5d-member-scope-assignment` (`.kiro/specs/Members/01 …/s5-members-first-migration/`) — the
    scope-dimension model (`ScopeDimension`, `ScopeConfig`, `scope_canon`) this spec builds on.
- Governing steering: `35-sam-module-architecture-sam.md` (layering, seams),
  `36-config-and-parameters.md` (validate at the seam; one source, agreement test),
  `38-sam-module-field-config.md` (scope axis = field attribute),
  `39-backend-data-access-sam-dynamodb.md` (resolved-view read, Change-Op write),
  `40-spec-workflow.md` (all-planes delivery), `43-cicd-deploys.md`, `32-frontend-ui.md` (i18n),
  `33-frontend-testing.md` / `34-backend-testing.md` (change-with-tests).
- Grounding code (cited in the design): `sam/members/domain/scope_canon.py`,
  `sam/members/domain/scope_dimensions.py`,
  `sam/members/repository/_scope_reader.py`, `sam/members/domain/_config_write_shaping.py`,
  `sam/members/domain/template.py` (`MERGE_PLACEHOLDER_PATTERN`, `render_with_merge`,
  `merge_placeholders`), `sam/members/domain/template_service.py` (`render_for_recipient`),
  `sam/members/domain/execute_and_deliver.py` (`_deliver_per_recipient`, `_flatten_merge_values`),
  `sam/members/handler/_dispatch_services.py` (`get_execute_and_deliver_service`),
  `sam/members/worker/mail_send_render.py`,
  `frontend/src/components/members/analytics/memberMailHelpers.ts`,
  `frontend/src/components/members/analytics/MemberTemplateManager.tsx`,
  `frontend/src/locales/{nl,en}/members.json`.

## Introduction

A tenant that partitions its members by a **scope dimension** (h-DCN: `region`) often publishes *one
mailbox per scope value* — `secretaris.noord-holland@h-dcn.nl`. Today a member mail template can only
merge raw member **field values** (`{{region}}` → `Noord Holland`), which is not a valid email
local-part. So the tenant either hard-codes one address per template (one template per region, drift
included) or links to an address that cannot exist.

This spec defines and ships **one** derived field — `scope_slug` — exposed as the **only** merge
variable `{{scope_slug}}`, that renders the
recipient's scope value as an **email-safe slug** (`Noord Holland` → `noord-holland`) so a single
template serves every scope: `secretaris.{{scope_slug}}@h-dcn.nl`.

Three properties make this a contract rather than a convenience, and they drive every requirement
below:

1. **It is frozen.** The slug is part of a *public* address (mailboxes that exist outside this app).
   Changing the derivation later silently breaks delivered mail. The rule therefore lives as a
   normative, versioned document (`scope-slug-rule.md`) and is guarded by tests, not comments.
2. **It must be total and lossless.** Every declared scope value MUST produce one valid non-empty
   slug — otherwise the tenant cannot address a region at all. A value that would *lose* characters (a
   letter that is neither ASCII-able nor punctuation) is a configuration fault and is rejected when the
   vocabulary is authored or loaded, never silently mangled at send time.
3. **It must never produce a blank address.** A template that references `{{scope_slug}}` on a send
   that cannot resolve it (a covering `to_fixed` mail, or a recipient with no scope value) must **fail
   closed** — dead-letter with a recorded failure — rather than send `secretaris.@h-dcn.nl`.

The app learns **no** mailbox facts: no `scope_email`, no `full_email`, no MX/address verification.
Prefix (`secretaris.`) and domain (`@h-dcn.nl`) stay static in each tenant's template; the app supplies
the middle segment only.

## Glossary

- **Scope dimension** — the tenant-configurable within-tenant partition (`ScopeDimension` in
  `sam/members/domain/scope_dimensions.py`; `region` for h-DCN). Its declaration lives in the SAM-owned
  `config#scope` row (`{key, field, label, enabled, values[], required_for[]}`).
- **Scope value** — one declared value of an enabled dimension (`Noord Holland`, `Groningen/Drenthe`).
  The member record carries a *scalar* on the dimension's bound field (`dimension.field`).
- **Canonical form (`scope_canon`)** — the one normalization used for scope *equality*
  (NFKD → strip combining marks → casefold → fold `space`/`-`/`/` runs to one space → trim). Already
  shipped in `sam/members/domain/scope_canon.py` (the Flask plane carries a copy used only for *grant*
  validation — not part of this feature); this spec introduces **no** second normalization.
- **`scope_slug`** — the derived, email-safe string for a scope value; matches
  `^[a-z0-9]+(-[a-z0-9]+)*$`. ("slug" here is an *email local-part*; unrelated to the public form slug
  `config#fields.slug` / `_slugs/{slug}` and to the tenant landing-page slug
  (`tenant_directory.MAX_SLUG_LENGTH`).)
- **Merge variable / merge key** — a `{{key}}` placeholder in a template subject or body
  (`MERGE_PLACEHOLDER_PATTERN`, `[A-Za-z0-9_.]+`). `scope_slug` is a **reserved** merge key.
- **Merge values** — the per-recipient `{field_key: value}` map built at enqueue
  (`_flatten_merge_values`) and carried on the `MailJob` envelope to the worker.
- **`per_recipient` send** — one mail per member, rendered from a stored template with that member's
  merge values. **`to_fixed` send** — one mail to a fixed list with an optional covering template; it
  carries **no** per-recipient values.
- **Config load** — rebuilding a tenant's `ScopeConfig` from the stored `config#scope` row
  (`_ScopeReadMixin.get_scope_config` → `ScopeConfig.__post_init__`).
- **Authoring seam** — the ONE place a tenant scope vocabulary can enter the system: the SAM-owned
  `PUT /members/config/scope` (`_validate_scope_body` → `_validate_scope_dimensions`). There is **no
  second producer**: the Flask plane authors zero `config#*` rows (`ProjectionSync`, spec 02 Task
  3.7), its `build_config_scope_row` builder is kept-but-unemitted, and the Flask parameter route
  *rejects* module-owned `members.*` keys.
- **Slug collision** — two declared values of ONE dimension that derive the SAME slug. This is a
  config-level property, not a function-level one: the derivation folds runs of punctuation away, so
  `Nord & Zuid` and `Nord Zuid` both yield `nord-zuid`. Hence the collision check lives in config
  validation (R2.3b), not in the rule.

## Requirements

### R1 — The derivation is one pure, frozen rule

*As a tenant admin, I want the recipient's scope value rendered as a valid email local-part, so that a
single template addresses every region's mailbox.*

- **1.1** The derivation takes a raw scope value and returns `scope_slug`, applying exactly the ordered
  steps in [`scope-slug-rule.md`](scope-slug-rule.md) §Contract.
- **1.2** It is built **on top of the existing `scope_canon`** (one canonicalization for the whole
  scope domain). It introduces no second normalization; the slug is a pure function of the canonical
  form, so the access-control vocabulary and the address vocabulary can never disagree on *letters*.
- **1.3** The five worked examples in the rule doc are acceptance cases, byte for byte:
  `Noord Holland`→`noord-holland`, `Groningen/Drenthe`→`groningen-drenthe`, `  Zuid-Holland  `→
  `zuid-holland`, `Café`→`cafe`, `jan/katrel piet`→`jan-katrel-piet`.
- **1.4** The function is pure and deterministic: no I/O, no globals mutated, no tenant literal, no
  `if tenant == …`; `slug(x) == slug(x)` always, and it is idempotent on its own output
  (`slug("noord-holland") == "noord-holland"`).
- **1.5** A produced slug is non-empty and matches `^[a-z0-9]+(-[a-z0-9]+)*$`, and is ≤ **53**
  characters (so `secretaris.` + slug ≤ 64, the RFC local-part limit).
- **1.6** The rule is **frozen**: it is documented as a breaking change to a public address contract,
  so a future modification is a new spec + a migration of live mailboxes — never a quiet edit.

### R2 — An unaddressable or ambiguous scope vocabulary is rejected at authoring/load

*As a platform operator, I want a vocabulary that cannot produce valid, distinct addresses rejected
when it is authored or loaded, so a save or a projection cannot silently break a tenant's mailboxes.*

- **2.1** Every declared value of every **enabled** dimension MUST derive a valid, non-empty
  `scope_slug` (R1.5). If any value fails, the config is rejected at load (`ScopeConfigError` carrying a
  per-dimension reason) and at the authoring seam (a caller-safe 4xx); nothing is written.
- **2.2** A value whose canonical form still carries a **letter** that is neither `a-z` nor foldable
  (`Ø`, `Ж`, `ø`…) is rejected — letters are not in the rule's "punctuation/symbol" replace set, so
  substituting or dropping them would corrupt a public address. Digits and punctuation/symbols ARE
  substituted per the rule, never rejected.
- **2.3** **Uniqueness, two checks at config load, per dimension:**
  - **(a) duplicate spelling** — two declared values with the SAME canonical form (`Noord Holland` and
    `Noord-Holland`) are rejected: one scope value must not be written twice.
  - **(b) slug collision** — two declared values with DIFFERENT canonical forms that derive the SAME
    slug (e.g. `Nord & Zuid` and `Nord Zuid` → `nord-zuid`) are rejected: one mailbox must not serve
    two scope values. NOTE: the derivation is deliberately **not injective** (runs of substituted
    characters collapse), which is exactly why this check is a config-load rule and not a function
    property.
- **2.4** The same checks hold at the **only** authoring seam, before anything is stored: the SAM
  `PUT /members/config/scope` body is rejected with a caller-safe 4xx (`ConfigWriteValidationError`)
  when a value is unaddressable or collides, per `36-config-and-parameters.md` rule 4 (validate at the
  seam). There is no second door to guard (see the Glossary: the Flask plane authors no `config#*`
  rows).
- **2.5** A **disabled** dimension is exempt (it is a documented no-op); a tenant with **no** enabled
  dimension is entirely unaffected — `{{scope_slug}}` simply has no value for it (see R4).
- **2.6** All violations surface **at once** in one caller-safe error
  (`{errors: {<dimension|field>: <reason>}}`), mirroring `ScopeConfigError.reasons` /
  `MembersConfigError` — not one per round-trip.

### R3 — `{{scope_slug}}` reaches the mail-merge as a derived FIELD, per recipient

*As a tenant admin, I want to pick `scope_slug` in the field selector and then write
`secretaris.{{scope_slug}}@h-dcn.nl` once in a template, so each member is mailed the address of their own
region.*

- **3.1** `scope_slug` is a **calculated field** (derived, read-only, never stored) registered in the
  module’s calculated-field registry, so the resolved field config — and therefore the pivot/list field
  selector — lists it. Adding it to a set makes it a column of the result rows; its key is the merge
  variable: `{{scope_slug}}`.
- **3.2** Its value is the slug of the member’s value on the **first enabled** scope dimension’s bound
  field. Per-dimension keys (`scope_slug.<dimension>`) are **out of scope**: one static registry entry
  yields one key (documented limitation; h-DCN has a single `region` dimension).
- **3.3** It is computed on **read** by the existing calculated-field enrichment through the
  context-aware hook, with a context carrying the tenant’s `ScopeConfig` — the same pattern
  `membership_fee` uses for its fee catalog. ONE tenant-config read per member loop, not per member.
- **3.4** A member with no value on the dimension (or a tenant with no enabled dimension) yields **no
  field** (the enrichment omits `None`); the merge then renders `default`, which R4.1 turns into a refusal
  — never a blank address part.
- **3.5** The send path adds **no** stamping of its own: a `per_recipient` job merges the row’s own field
  values. A `to_fixed` covering mail merges nothing, so the field is absent there by construction.

### R4 — A send never emits a blank or unresolvable address

*As a platform operator, I want a mail that references `{{scope_slug}}` but cannot resolve it to fail
closed, so the app can never deliver `secretaris.@h-dcn.nl`.*

- **4.1** If a template's subject or body references a `scope_slug` / `scope_slug.<key>` placeholder and
  the send cannot supply a **non-blank** value for it, the job is refused **permanently**: the worker
  raises the permanent outcome, the send-run tally records a per-recipient failure with the reason, and
  the message dead-letters. It is never sent with a blank middle segment.
- **4.2** **Preview / read paths stay lenient:** a template preview or compose preview that renders
  without recipient values MUST NOT error — it shows the placeholder (see R6.2).

### R5 — The derived key cannot be shadowed or duplicated

- **5.1** A tenant field / override / calculated key MUST NOT collide with a reserved (fixed or
  calculated) key. The resolver already enforces this (`_RESERVED_KEYS = fixed ∪ calculated`), so
  registering `scope_slug` extends the guard automatically; the work is a regression test plus a
  caller-safe message on the authoring seam — never a silent shadow.

### R6 — The field is visible where fields are chosen

- **6.1** The registry entry carries bilingual labels (`nl` / `en`), so the field selector and any column
  header show a human name with no frontend string work.
- **6.2** Accept and document the product surface: being a resolved field, `scope_slug` is **pickable by
  every tenant** (it appears in a table only if a view selects it). No compose-specific hint, no preview
  special-case and no frontend derivation are part of this spec.

### R7 — Rollout is additive and cannot cause an outage

- **7.1** **Pre-deploy data audit:** because R2.1–R2.3 make a bad value a *load-time* rejection, the live
  vocabulary (TEST, then PROD) MUST be audited and, if needed, conformed **before** the validating code
  reaches that environment. A stored value that fails R2 would otherwise turn the tenant's scope read
  into an error for every scoped request, including mail sends.
- **7.2** Nothing is migrated and nothing new is stored: the slug is derived on read/send only. Member
  field values, grants, and the `config#scope` shape are unchanged (no new attribute, no new row).
- **7.3** No tenant name, region literal or mailbox string is added to any code path (steering 36
  §Convergence: data, not branches).

### R8 — End-user documentation

- **8.1** The Members manual documents `{{scope_slug}}` (what it renders, the one-per-region mailbox
  pattern, that prefix/domain are static, and that a value-less recipient is refused rather than sent)
  in the bilingual docs set per `.kiro/specs/Common/end-user-documentation/`.

### R9 — Single-plane rule and CI

- **9.1** The rule lives **once**, in the SAM module plane (`sam/members/domain/scope_slug.py`). No
  transcription ships, because there is no second consumer: the Flask plane neither authors nor reads
  the scope vocabulary (`ProjectionSync` emits zero `config#*` rows; the kept `build_config_scope_row`
  builder has no production caller — a guard test even forbids the sync from calling it). If a second
  consumer ever appears it gets the `scope_canon` treatment — a transcription **plus** a drift property
  test — in that spec.
- **9.2** Every phase lands with its paired tests in the same change (SAM pytest; vitest for the
  frontend surface).

## Success metrics

- The five worked examples plus the h-DCN cases pass in the SAM unit table and the property suite; a
  ~5,000-input randomized run (the design's validation pass, executed against the shipped
  `scope_canon`) shows 0 grammar / idempotence failures.
- `scope_slug` appears in the pivot field selector for a tenant with an enabled dimension, and a TEST
  `per_recipient` send using `secretaris.{{scope_slug}}@h-dcn.nl` delivers a per-region correct address for
  every recipient that carries a scope value.
- Zero blank-local-part sends: the failure path is exercised by a test and produces a recorded
  per-recipient failure + DLQ, not a delivery.
- The live h-DCN `config#scope` vocabulary loads unchanged (audit R7.1) — no member record and no grant
  is touched.

## Out of scope

- **Per-dimension exposure (`scope_slug.<dimension>`).** One static calculated field = one key; a
  multi-dimension tenant needs a different mechanism (documented in design §13).
- **The Flask/MySQL plane, entirely.** It neither authors nor derives `config#scope` (`ProjectionSync`
  authors zero `config#*` rows; `build_config_scope_row` is kept but has no production caller; the
  parameter route rejects module-owned `members.*` keys). No Flask transcription, validator or drift
  test is part of this spec.
- **Any mailbox knowledge in the app:** `scope_email`, `full_email`, prefix/domain storage, MX/SMTP
  verification or "does this mailbox exist" checks.
- **Non-Latin scripts:** the contract is ASCII local-parts; a tenant must express scope values in Latin
  script (R2.2 rejects the rest). Transliteration is a future spec.
- **A frontend-side derivation / a `GET /members/config/scope` read.** The FE has no scope-config read
  today, so the compose preview does not compute the slug (R6.2 keeps the token visible instead); the
  authoritative merge stays on-plane. Adding a read purely for preview is explicitly deferred.
- **Changing scope access control:** member scope values, `ScopeConfig`, `resolve_scope_access` and
  `user_tenant_scope` grants keep their exact behaviour; this spec only *adds validation* to the
  vocabulary and *adds a merge key*.
- **The kept-for-compat Flask `members.scope_dimensions` parameter** and the standalone dimensions
  editor (retired: `myBacklog/scope-dimension-authoring-trigger.md`) — untouched here.
- **Retro-fitting slugs onto existing sent runs / templates**, and any per-template address preview.
