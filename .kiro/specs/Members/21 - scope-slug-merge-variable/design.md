# Design Document

## `{{scope_slug}}` — scope value → email-safe slug (Members mail-merge)

- Status: **Draft** (design reviewed after requirements sign-off; not implemented yet).
- Requirements: [`requirements.md`](requirements.md) (R1–R9). Normative rule:
  [`scope-slug-rule.md`](scope-slug-rule.md) (frozen; graduated from `myBacklog/myScope-Slug.md`).
- Area: Members. Planes touched: **SAM module plane** (`sam/members/**`), **React frontend**
  (`frontend/src/**`), **stored config data** (`config#scope` vocabulary), **admin UI + i18n +
  end-user docs**. **The Flask/MySQL plane is NOT touched** — it authors no `config#*` rows, so the
  scope vocabulary has exactly one producer.
- Reuse (do not rebuild): `scope_canon`, `ScopeConfig` / `ScopeDimension`, `render_with_merge`
  / `MERGE_PLACEHOLDER_PATTERN` / `merge_placeholders`, `TemplateService.render_for_recipient`,
  `ExecuteAndDeliverService._deliver_per_recipient`, `renderMergePreview`.

## 1. Context and constraints

`config#scope` is the SAM-owned tenant config row, authored through exactly ONE door:
`PUT /members/config/scope` → `sam/members/domain/_config_write_shaping._validate_scope_body`. There is
no second producer — `ProjectionSync` authors zero `config#*` rows (spec 02 Task 3.7), the Flask
`build_config_scope_row` builder is kept-but-unemitted (a guard test *forbids* the sync from calling it),
and the Flask parameter route rejects module-owned `members.*` keys. So the slug rule lives once, in the
SAM plane, with its checks at load and at that single authoring seam (R2.4, R9.1).

The mail plane is: `ExecuteAndDeliverService` fans a run out into one `MailJob` per member, each carrying
`merge_values = _flatten_merge_values(row)` (the member's own fields); the SQS worker
(`MailRenderMixin._render_per_recipient`) hands those values to `TemplateService.render_for_recipient`,
which merges them into the subject and the S3-stored body with `render_with_merge`. Nothing on that path
knows the tenant's configuration — by design.

Hard constraints honoured below:

- **One plane, one rule** (steering 35; 36 rule 5): with no second consumer there is nothing to
  transcribe. If the Flask plane ever needs the slug it gets the `scope_canon` treatment in that spec
  (transcription + drift property test), never a silent cross-plane import.
- **Validate at the seam, not at the crash site** (36 rule 4): a bad vocabulary is refused at authoring
  and at config load — never discovered during a 500-recipient send.
- **The domain layer stays storage- and transport-agnostic** (35 rule 4): no boto3/SQS, no HTTP.
- **Every tenant difference is DATA, never a branch** (36 §Convergence): the rule names no tenant, no
  `region`, no domain.
- **All-planes delivery** (40): backend + data + admin UI + docs ship together; a backend-only change is
  not "done".

## 2. Decisions

| # | Decision | Rationale / consequence |
| --- | --- | --- |
| DD-1 | Derive the slug **on top of the shipped `scope_canon`**, not a second pipeline. | One canonicalization for the whole scope domain: access-equality and addressing cannot disagree on letters. `scope_canon` already folds `space`/`-`/`/`, strips diacritics (NFKD + `Mn`) and casefolds — the slug becomes "canon, with the remaining non-`[a-z0-9]` runs → `-`". |
| DD-2 | **Reject lossy values** at the seam; do not substitute or drop letters. | The rule substitutes *punctuation/symbols* only. A value whose canon still carries a non-ASCII **letter** (`Øst`, `Жук`) cannot be represented faithfully → config fault (R2.2). Prevents `Øst` → `st`, which would address the wrong mailbox forever (frozen contract). |
| DD-3 | Expose it as a **calculated field** named `scope_slug`, bound to the member’s value on the **first enabled** dimension. | The only mechanism that fits the editor’s contract: a template’s vocabulary IS the set’s columns, and the picker lists resolved fields **including calculated ones** (`MemberFieldPicker` → `pickableFields(fieldConfig)`; `field_resolver` extends with `CALCULATED_FIELDS`). One static registry entry = one key, so per-dimension keys are dropped (documented limitation; h-DCN has one dimension). |
| DD-4 | Compute on **read** through `context_compute`, with the tenant `ScopeConfig` in the context. | The precedent exists: `membership_fee` receives `{"fee_catalog": …}` built once per member loop (`_membership_reads._fee_context`). Extending that context with the scope config reuses the single-read pattern: one projection read per loop, no per-member DynamoDB call, and no new read path on the send hot path. |
| DD-5 | The **fail-closed guard lives at render** (`render_for_recipient`), where the body is in hand. | `to_fixed` sends pass `{}` and `per_recipient` rows may lack the field; only the render step sees the template body, so only it can decide "this send cannot resolve the address". Refusal must be a *permanent* outcome (dead-letter + recorded failure), never a blank segment (R4.1). |
| DD-6 | The slug is **derived, never stored** — no attribute on the member record, no new row, no migration. | It is a pure function of two things the system already has (the member's field value + the tenant vocabulary). Storing it would create a second source that goes stale on rename (steering 36: values, not derived copies). |
| DD-7 | The **frontend does nothing** for this feature. | The field arrives through the field config the compose already consumes, so the preview shows a real first-row value whenever the set includes the column. No hint string, no verbatim-token special case, no FE derivation — three tasks deleted from the earlier draft. |
| DD-8 | `scope_slug` (+ any `scope_slug.<dotted>` suffix) is a **reserved field/merge key** and cannot be authored as a member field. | Otherwise a tenant field would silently shadow a public-address component (R5.1). |
| DD-9 | **Uniqueness is enforced at the vocabulary, not by the function.** | Measured: the derivation is deliberately **non-injective** — `Nord & Zuid` and `Nord Zuid` both yield `nord-zuid` (punctuation runs fold away). So R2.3b is a config-load collision check, and no test may assert "distinct canon ⇒ distinct slug". |

## 3. Architecture and data flow

```
AUTHORING (ONE producer)
  Tenant Admin UI ──► PUT /members/config/scope ──► config#scope {dimensions:[…]}   (governance_projection)
        (SAM)          _validate_scope_body            ← slug ADDRESSABILITY + COLLISION checks

LOAD
  _ScopeReadMixin.get_scope_config(tenant) ──► ScopeConfig.__post_init__
                                                └─ _reject_invalid_config (+ slug checks)  ← FAIL FAST here

READ (members list / get / export, and the deliver path’s re-fetch)
  record ──► _enrich_calculated(record, context)
              context = {"fee_catalog": …, "scope_config": ScopeConfig}    (ONE read per loop)
              └─ scope_slug = scope_slug(row[dimension.field])          ← absent when no value

SELECT → TEMPLATE
  the pivot field selector lists resolved fields (incl. calculated) → the set carries a `scope_slug`
  column → the result rows contain it → the template writes {{scope_slug}}

SEND (per_recipient)
  ExecuteAndDeliverService re-fetches rows ──► enrich once per RUN (same helper)
      ──► _flatten_merge_values(row) → merge_values["scope_slug"] ──► MailJob
      ──► worker ──► TemplateService.render_for_recipient
                        ├─ merge_placeholders(subject/body)
                        └─ unresolved scope_slug → PERMANENT refusal (R4.1)
             └─► SES  (secretaris.noord-holland@h-dcn.nl)
```

Consequence of the single-plane shape:

- The rule is one module (`sam/members/domain/scope_slug.py`) with one unit test and one property suite —
  no transcription, no drift test (R9.1). The rejection wording is shared by the two SAM seams that raise
  it: `ScopeConfigError` (load, reasons map) and `ConfigWriteValidationError` (authoring seam), one reason
  string per offending dimension.

## 4. The derivation (normative pointer + implementation shape)

The rule itself is [`scope-slug-rule.md`](scope-slug-rule.md) §Contract and is **not restated** here.
Implementation shape (per plane, ~40 lines):

```python
#: What a slug may look like — the frozen grammar (rule doc §Contract step 6).
SCOPE_SLUG_PATTERN = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
#: Local-part budget: 64 total − len("secretaris.") = 53 (rule doc §Invariants).
MAX_SCOPE_SLUG_LENGTH = 53
#: Every run of characters a slug may not carry (whitespace, punctuation, symbols) → one "-".
_NON_ALNUM_RUN = re.compile(r"[^a-z0-9]+")


class ScopeSlugError(ValueError):
    """The value cannot be addressed at all (blank, lossy, or over the length budget)."""


def has_lost_letters(canonical: str) -> bool:
    """DD-2: a canon character that is a LETTER but not ``a-z`` would be silently lost."""
    return any(ch.isalpha() and not ("a" <= ch <= "z") for ch in canonical)


def scope_slug(value: object) -> str:
    """The frozen scope value → email-safe slug rule. Raises :class:`ScopeSlugError`."""
    canonical = scope_canon(value)                       # DD-1: the ONE canonicalization
    if not canonical:
        raise ScopeSlugError("a scope value must not be blank")
    if has_lost_letters(canonical):
        raise ScopeSlugError(
            f"scope value {value!r} carries a letter that cannot be represented in an "
            "ASCII email local-part (a-z only)"
        )
    slug = _NON_ALNUM_RUN.sub("-", canonical).strip("-")  # casefolded already, by canon
    if not SCOPE_SLUG_PATTERN.fullmatch(slug):
        raise ScopeSlugError(f"scope value {value!r} yields no valid slug ({slug!r})")
    if len(slug) > MAX_SCOPE_SLUG_LENGTH:
        raise ScopeSlugError(
            f"scope value {value!r} yields a {len(slug)}-character slug "
            f"(max {MAX_SCOPE_SLUG_LENGTH})"
        )
    return slug


def scope_slug_ok(value: object) -> bool:
    """Non-raising variant, for load-time ``reasons`` maps that must collect every problem."""
    try:
        scope_slug(value)
    except ScopeSlugError:
        return False
    return True


#: The reserved merge-key namespace (design §8) — ONE definition per plane.
RESERVED_SCOPE_SLUG = "scope_slug"


def is_reserved_scope_slug_key(key: str) -> bool:
    """True for ``scope_slug`` and ``scope_slug.<dimension>`` — the reserved namespace."""
    return key == RESERVED_SCOPE_SLUG or key.startswith(f"{RESERVED_SCOPE_SLUG}.")
```

Three implementation notes the tests pin:

- **(a) Letter detection.** `scope_canon` already casefolds, so "a letter that survived canon but is not
  `a-z`" is exactly a canon character `c` with `c.isalpha() and not ("a" <= c <= "z")` (e.g. `ø`, `ж`,
  `æ`). It is **not** `str.isascii()` on the whole canon — that would reject `&`, `.`, `,`, `_`, `\`,
  which the rule legitimately substitutes.
- **(b) Idempotence.** A slug contains only `a-z`, `0-9`, `-`; `scope_canon` maps its `-` → space and the
  derivation maps the space back, so `scope_slug(scope_slug(v)) == scope_slug(v)` for every accepted
  `v` (R1.4). Idempotence does **not** imply injectivity (see (c)).
- **(c) Deliberate non-injectivity.** Because every run of substituted characters collapses to one `-`,
  two distinct canon forms can share a slug: `Nord & Zuid` (canon `nord & zuid`) and `Nord Zuid`
  (canon `nord zuid`) both yield `nord-zuid`. That is inherent to the frozen rule and is why the
  uniqueness guarantee lives at the vocabulary (R2.3b / DD-9), never in the function.

Worked acceptance table — **validated against the shipped `scope_canon`** (see §12):

| Raw scope value | `scope_canon` | `scope_slug` |
| --- | --- | --- |
| `Noord Holland` | `noord holland` | `noord-holland` |
| `Groningen/Drenthe` | `groningen drenthe` | `groningen-drenthe` |
| `  Zuid-Holland  ` | `zuid holland` | `zuid-holland` |
| `Café` | `cafe` | `cafe` |
| `jan/katrel piet` | `jan katrel piet` | `jan-katrel-piet` |
| `Noord_Holland` | `noord_holland` | `noord-holland` (punctuation substituted) |
| `Noord-Holland` | `noord holland` | `noord-holland` (same scope value as row 1 → duplicate spelling, R2.3a) |
| `Øst` | `øst` | **rejected** (DD-2: a letter would be lost) |
| `///` | `` (empty) | **rejected** (blank after fold) |

## 5. Code change map

| Plane | File | Change |
| --- | --- | --- |
| SAM domain | `sam/members/domain/scope_slug.py` **(new)** | `SCOPE_SLUG_PATTERN`, `MAX_SCOPE_SLUG_LENGTH`, `ScopeSlugError`, `has_lost_letters`, `scope_slug`, `scope_slug_ok`, `RESERVED_SCOPE_SLUG`, `is_reserved_scope_slug_key`, **plus the one rejection wording of §6.4**: `REASON_BLANK` / `REASON_LOST_LETTER` / `REASON_NO_SLUG` / `REASON_TOO_LONG`, `scope_slug_problem`, `scope_slug_message`, `scope_slug_collision_message`. Built on `scope_canon`. Pure, no I/O. |
| Ops script | `scripts/audit_scope_slug_vocabulary.py` **(new)** | The Phase 0 audit (R7.1): reads every tenant’s `config#scope` **raw**, classifies each declared value (addressable / lossy / canonical duplicate / slug collision), and exits 0/1/2. It imports the rule, never copies it. |
| SAM domain | `sam/members/domain/scope_dimensions.py` | `_reject_invalid_config`: per **enabled** dimension, (i) duplicate-spelling check (same canon), (ii) `scope_slug_ok(value)` per declared value, (iii) **slug-collision** check across the dimension's values; reason per dimension, all problems collected (R2.6). |
| SAM domain | `sam/members/domain/_config_write_shaping.py` | `_validate_scope_dimensions` stops being a pure pass-through for **enabled** dimensions: same three checks, raising `ConfigWriteValidationError` (→ caller-safe 4xx) for the offending dimension(s). Dimension dicts stay verbatim (no reshaping). |
| SAM domain | field-config write validation (`_config_write_validation.py` / `_membership_writes_fieldconfig.py`) | Reject a field/override/calculated key equal to `scope_slug` or starting with `scope_slug.` (R5.1). |
| SAM domain | `sam/members/domain/template.py` | Own the guard beside the merge grammar: `ScopeSlugUnresolved(keys)` + the pure `unresolved_scope_placeholders(texts, values)` detector, plus re-exported `RESERVED_SCOPE_SLUG` + `is_reserved_scope_slug_key` so the service and tests share one definition. `MERGE_PLACEHOLDER_PATTERN` unchanged (dots already allowed). |
| SAM domain | `sam/members/domain/template_service.py` | `render_for_recipient`: after loading the body, collect `merge_placeholders(subject)` ∪ `merge_placeholders(body)`; for every reserved scope key with **no non-blank** value in `merge_values`, raise `ScopeSlugUnresolved(keys)` (R4.1). Merge semantics for all other keys unchanged. |
| SAM domain | `sam/members/domain/calculated_fields.py` | Also the ONE enrichment implementation `enrich_record(record, context)` (used by every read AND the deliver path, DD-4) and the ONE context builder `build_calc_context(provider, tenant_id)`. Register `CalculatedField(key="scope_slug", group=FieldGroup.MEMBERSHIP, functional_group="membership", type=FieldType.STRING, label={"nl": "Scope-slug", "en": "Scope slug"}, context_compute=_derive_scope_slug)`. Read-only, never stored; the registry is what makes it pickable and reserved. |
| SAM domain | `sam/members/domain/_membership_reads.py` | `_fee_context(tenant_id)` → `_calc_context(tenant_id)`, built through `build_calc_context` from BOTH injected providers → `{"fee_catalog": …, "scope_config": ScopeConfig}` (one read each, cached by the reader); fee behaviour unchanged. |
| SAM domain | `sam/members/domain/execute_and_deliver.py` | Optional `calc_context_provider` (default `None` → today’s behaviour); enrich the re-fetched rows **once per run** through the shared helper before `_flatten_merge_values`. No envelope change, no stamping. |
| SAM handler | `sam/members/handler/_dispatch_services.py` | Wire the provider: the `MembersProjectionReader()` already built there satisfies both `get_scope_config` and `get_membership_fees` (duck-typed; no new AWS wiring, no new env var). |
| SAM worker | `sam/members/worker/mail_send_render.py` | Translate the domain error into a **permanent** outcome around both `render_for_recipient` call sites (`raise MailSendPermanent(str(exc)) from exc`), so `process()` records the run failure and dead-letters (R4.1). |
| Frontend | *(none)* | Nothing to build (DD-7): the field and its bilingual label arrive through the field config. The only frontend work is the pickability test (task 9.1). |
| Docs | `docs/docs/members/delivery.md` + `delivery.en.md` (and the tenant-admin template page if it lists placeholders) | `{{scope_slug}}` section (R8.1). |

**Not changed (deliberately):** the `MailJob`/SQS envelope shape, `template#<id>` metadata, the
`config#scope` row shape, `resolve_scope_access`, `user_tenant_scope` grants, the Flask
`members.scope_dimensions` compat param, and the `to_fixed` path.

## 6. Config load & authoring seams — contracts

### 6.1 Load (`ScopeConfig`)

`_ScopeReadMixin.get_scope_config` rebuilds the row into `ScopeDimension`s and constructs `ScopeConfig`,
whose `__post_init__` runs `_reject_invalid_config`. That is the single fail-fast point (R2.1). New
checks, in order, per **enabled** dimension; `reasons[dim.key]` records the first failure:

1. (existing) non-blank values, unique exact strings;
2. (new) **no two declared values share a canonical form** (R2.3a) → "scope values must not repeat one
   value under two spellings (e.g. 'Noord Holland' / 'Noord-Holland')";
3. (new) **every value is addressable** (R2.1/R2.2) → "scope value 'Øst' cannot be used as an email
   address part: contains a letter that is not a-z";
4. (new) **no two declared values derive the same slug** (R2.3b) → "scope values 'Nord & Zuid' and
   'Nord Zuid' both become the address part 'nord-zuid' — one of them must change".

A **disabled** dimension stays exempt (R2.5). `ScopeConfigError` keeps its `reasons` map, so every problem
surfaces at once (R2.6).

Checks 2–4 live in **one function** — `scope_vocabulary_problem(values)` in `scope_dimensions.py` — which the
authoring seam (§6.2) calls with the same wording: one implementation, two doors, so the two can never
disagree about what a usable vocabulary is (R9.1). It takes an enabled dimension's values and returns the
first problem (the error type is keyed by dimension, so one reason per dimension is the contract; every
*dimension* still reports at once).

### 6.2 SAM authoring (`PUT /members/config/scope`)

`_validate_scope_body` → `_validate_scope_dimensions` raises `ConfigWriteValidationError` listing every
offending dimension; the existing route/edge mapping renders it as the caller-safe 400/422 (the shape
`config#fields` already uses). Nothing is written on rejection — `put_config` is only reached after
validation.

### 6.3 Why there is no second authoring seam

Recorded so it is not "helpfully" re-introduced: the Flask plane once derived `config#scope` from a
scope-axis field (`_projection_scope_builder._scope_dimensions_from_overlay` →
`build_config_scope_row`). Option B retired that: `ProjectionSync` now authors **zero** `config#*` rows
(spec 02 Task 3.7), the builder is kept only for its export surface and has **no production caller**
(`backend/tests/unit/test_check_projection_config_authorship.py` fails the build if the sync calls it),
and the Flask parameter route rejects module-owned `members.*` keys. Adding a validator there would
guard a door that no longer opens.

### 6.4 Error text (one wording, per-plane types)

One wording, quoted by all three seams and their tests, so an operator sees the same instruction
regardless of the door they came through:

> `scope value '<raw>' cannot be used as an email address part: <reason>` — `<reason>` in {*is blank*,
> *contains a letter that is not a-z*, *yields no valid slug (only punctuation or symbols)*,
> *yields a slug longer than 53 characters*};
> `scope values '<a>' and '<b>' both become the address part '<slug>'` for a collision.

The fragments are defined ONCE, beside the rule that produces them (`scope_slug.REASON_*` +
`scope_slug_problem` / `scope_slug_message` / `scope_slug_collision_message`), so the load seam, the
authoring seam and the Phase 0 audit quote the identical sentence; the audit's findings use the same
`scope_slug_message`, and its tests assert that sentence verbatim.

## 7. How the value reaches a send

```
READ (one implementation, every consumer)
  members list / get / export, and the deliver path’s re-fetch
      record ──► _enrich_calculated(record, context)
                    context = {"fee_catalog": …, "scope_config": ScopeConfig}    (built ONCE per loop)
                    └─ scope_slug ──► None when the member has no value   (omitted, never "")

SEND (per_recipient)
  ExecuteAndDeliverService re-fetches rows ──► enrich once per RUN (same helper)
      ──► _flatten_merge_values(row) → merge_values["scope_slug"]   (leaf of personal.scope_slug)
      ──► MailJob ──► TemplateService.render_for_recipient ──► merge
```

Three consequences, which replace the earlier enqueue-stamping design:

- **No new envelope field.** `merge_values` already carries the row’s flattened fields, and
  `_flatten_merge_values` exposes both `personal.scope_slug` and the bare `scope_slug` — so a template
  writes `{{scope_slug}}` either way.
- **The deliver path must read like every other member read.** It re-fetches through the **repository**
  (`_members_repository_read.list_members`, raw items), so the enrichment is applied there too — once per
  run, from the same helper, so the interactive and scheduled paths cannot diverge.
- **`to_fixed` carries no values.** A covering mail merges `{}`; the field is absent by construction and
  R4.1 governs.

## 8. The reserved namespace

- Constants live once per plane (`RESERVED_SCOPE_SLUG = "scope_slug"`) and are referenced by the merge
  derivation, the template guard, and the field-key rejection — so the three cannot drift.
- A key is reserved if it equals `scope_slug` or starts with `scope_slug.`. The placeholder grammar
  already accepts the dotted form (`[A-Za-z0-9_.]+`), so `{{scope_slug}}` and `{{scope_slug.region}}`
  both parse without touching `MERGE_PLACEHOLDER_PATTERN`.
- Field authoring rejects a member field with a reserved key (R5.1) at the seam that already rejects a
  variable field colliding with a fixed/calculated key — the SAM field-config write validation, the
  only authoring door for `config#fields`. One door, one rule.
- Merge precedence: derived keys are stamped **after** the flattened row values, so even a legacy member
  record carrying a `scope_slug` field cannot win (R3.4 + R5.1, belt and braces).

## 9. Frontend plane — nothing to build

(DD-7.) The field arrives through the resolved field config the compose already consumes
(`MemberFieldPicker` lists `pickableFields(fieldConfig)`, and the resolver extends that list with the
calculated registry), so:

- the admin picks `scope_slug` in the pivot field selector like any other field — no new control;
- once the set carries the column, the compose’s live preview shows a **real** first-row value
  (`flattenRowMergeValues` + `renderMergePreview`), so the earlier “keep the token verbatim” special case is
  deleted;
- the only frontend deliverable is a **test** pinning that `scope_slug` is pickable (the selector contract),
  plus the bilingual label travelling from the registry (R6.1) — no frontend strings.

## 10. Data, rollout and deploy ordering

- **No schema/data change.** Nothing is stored: no attribute, no row, no migration, no backfill (R7.2).
- **Deploy order matters because R2 is a LOAD-time rejection.** The audit (R7.1) must run against the
  environment **before** the enforcing code lands there:
  1. read the live `config#scope` row per tenant in `governance_projection` (profile `nonprofit-deploy`,
     account `506221081911`) — TEST first, then PROD;
  2. per enabled dimension: canon duplicates, `scope_slug_ok` per value, and the slug-collision check;
  3. if anything fails, the OWNER conforms the vocabulary through the normal authoring door (field
     editor / `PUT /members/config/scope`) — never a hand-edited DynamoDB row;
  4. only then promote the validating code.
- Member **field values** are not normalized or migrated. A member whose raw value is unaddressable
  simply has no slug, and R4.1 turns that into a recorded per-recipient failure rather than a bad
  address.
- The rename risk is bounded: the rule is frozen (R1.6), so a future change is a *new* spec plus a
  migration of the real mailboxes at h-DCN — flagged in the rule doc itself.

## 11. Correctness properties

Property-based tests (Hypothesis, the `test_scope_canon_drift_props.py` pattern) assert what must hold for
**every** input, not just the examples:

- **P1 — Totality or rejection.** For any value, `scope_slug(v)` either returns a slug matching
  `SCOPE_SLUG_PATTERN` with `1 <= len <= 53`, or raises `ScopeSlugError`. Never "returns something
  invalid".
- **P2 — Normalization, not inversion.** `scope_canon(scope_slug(v))` equals `scope_canon(v)` with every
  run of substituted characters collapsed to one separator and trimmed. Concretely: the slug preserves
  the canon's `[a-z0-9]` characters **in order, unchanged**, and drops only the characters the rule
  substitutes — no letter is ever added, removed or altered.
- **P3 — Idempotence.** For an accepted `v`, `scope_slug(scope_slug(v)) == scope_slug(v)`.
- **P4 — Non-injectivity is real, and handled at the vocabulary.** There EXIST distinct canon forms with
  the same slug (`Nord & Zuid` / `Nord Zuid`), so the property suite asserts *the config-load validator
  rejects such a vocabulary* (R2.3b) rather than asserting a false injectivity of the function.
- **P5 — No letter loss.** If `has_lost_letters(scope_canon(v))` then `scope_slug(v)` raises; otherwise
  every `a-z` letter of the canon appears in the slug, in order.
- **P6 — Single plane, no drift surface.** There is exactly one implementation, so no agreement property
  is needed; the guard is R9.1 — a second consumer must add a transcription + drift test in its own spec.
- **P7 — Determinism / no tenant.** Repeated calls in one process return identical results, and no module
  under test reads an env var, a table, or a tenant id (a source-level assertion, as the sibling property
  suites do).

## 12. Testing strategy

Change-with-tests (steering 34); every phase ships its tests in the same change. The worked-example
table and P1/P2/P3/P5 were already **executed against the shipped `scope_canon`** while writing this
design (5,000 randomized inputs: 0 grammar/idempotence failures, and collisions observed — hence DD-9),
so the table doubles as a living acceptance fixture.

| Plane | Test file | Covers |
| --- | --- | --- |
| SAM domain (unit) | `sam/tests/test_scope_slug.py` **(new)** | The worked table (accept + reject), grammar/length, blank/`None`/non-string inputs, idempotence, `has_lost_letters`, P1–P3/P5 as `@given` properties (~200 examples). |
| SAM audit script | `sam/tests/test_audit_scope_slug_vocabulary.py` **(new)** | the four classes over the worked table, the disabled-dimension exemption, the driver over a `FakeTable`, and the 0/1/2 exit codes. |
| SAM config load | `sam/tests/test_scope_dimensions.py` (extend) | Reject at load: lossy value, blank-after-fold value, duplicate spelling, slug collision; **disabled dimension exempt**; an h-DCN-shaped vocabulary still loads; reasons collect multiple problems (P4's validator half). |
| SAM config write | `sam/tests/test_config_write_service.py` (extend) | `PUT /members/config/scope` rejects an unaddressable/colliding value; a valid body still writes byte-identically (no reshaping regression). |
| SAM template (guard) | `sam/tests/test_template_service.py` (extend) | `render_for_recipient` raises `ScopeSlugUnresolved` when subject/body references an unresolved reserved key; renders when the value is present; ordinary missing merge fields keep rendering as `default`. |
| SAM calculated field | `sam/tests/test_calculated_fields.py` (extend) | `scope_slug` registered (key/group/type/labels); value from the first enabled dimension’s bound field; `None` when the member has no value or the tenant has no dimension; a bad stored value yields no field (never a raise). |
| SAM delivery (enrich) | `sam/tests/test_execute_and_deliver_service.py` (extend) | the re-fetched rows are enriched once per run; `merge_values["scope_slug"]` present per row; no provider → byte-identical envelopes (back-compat); exactly one context read per run. |
| SAM worker | `sam/tests/test_mail_send_worker.py` (extend) | The domain error becomes a **permanent** outcome: failure recorded on the run tally, no SES send. |
| Frontend (surface) | `frontend/src/components/members/analytics/memberFieldPicker.helpers.test.ts` (extend) | `pickableFields(fieldConfig)` includes `scope_slug` — the selector contract this design rests on. |

Commands (WSL, per `41-shell-environment.md`):

```bash
cd backend && source .venv/bin/activate && pytest ../sam/tests/test_scope_slug.py -q
cd frontend && npm test -- --run src/components/members/analytics/memberFieldPicker.helpers.test.ts
```

## 13. Risks, edge cases, open questions

| Risk / edge | Handling |
| --- | --- |
| A live value fails the new load-time rule → the tenant's scope read errors (outage). | R7.1 pre-deploy audit + conform-before-promote; a TEST dry-run against both envs is a required task. |
| A tenant renames a region (its mailbox changes). | Out of the app's control: the rule is frozen, the slug follows the vocabulary, and renaming a value changes the address by design — documented in the manual (R8.1). |
| Two spellings of one scope value (`Noord Holland` / `Noord-Holland`). | Rejected as a duplicate spelling (R2.3a). |
| Two different values collapsing to one address (`Nord & Zuid` / `Nord Zuid`). | Rejected as a slug collision (R2.3b, DD-9) — the function cannot detect this; the vocabulary can. |
| Non-Latin tenant vocabulary. | Rejected at authoring with the reason text (R2.2); documented as a limitation, not a silent mangling. |
| A `to_fixed` covering mail using `{{scope_slug}}`. | Fails closed (R4.1). Correct: a broadcast to a fixed list has no per-recipient scope. |
| A recipient without a scope value in a `per_recipient` send whose template needs the slug. | Same fail-closed path; the run tally names the failure so an admin fills the field and re-runs. |
| The template preview shows the placeholder, not a value. | Deliberate (DD-7); documented so it is not read as a defect. |
| `scope_slug` colliding with the existing *form slug* / *tenant slug*. | Named explicitly in the glossary and the rule doc; different modules, different stores, no shared helper. |
| Multi-dimension tenants (`team` **and** `season`). | Per-dimension keys are out of scope (R3.2): one calculated field = one key. Such a tenant needs a different mechanism in its own spec — not a change here. |
| The field is pickable by **every** tenant. | Accepted product surface (R6.2): it shows in the field selector; it appears in a table only when a view selects it. |
| Which bucket a derived address part belongs to. | **Decided (OWNER, 2026-12-06): membership.** A member’s scope is a property of their membership, so the field ships under `FieldGroup.MEMBERSHIP` beside `years_member` / `membership_fee`, with `functional_group="membership"` (a tenant may still regroup it by override, R4.9). The merge key stays `scope_slug` either way, because `_flatten_merge_values` exposes the bare leaf beside the dotted path. |

**Open question (owner):** should the reserved-key rejection (R5.1) also cover *calculated* field keys
(the module's derived fields, e.g. `age`, `years_member`)? Recommended answer: yes — one reserved list at
one seam. Captured as a task detail rather than a separate requirement.

## 14. Cross-references

- Rule (normative, frozen): [`scope-slug-rule.md`](scope-slug-rule.md).
- Requirements / tasks: [`requirements.md`](requirements.md), [`tasks.md`](tasks.md).
- Scope domain of record: `sam/members/domain/scope_dimensions.py`, `sam/members/domain/scope_canon.py`,
  `.kiro/specs/Members/01 …/s5-members-first-migration/`.
- Mail plane of record: `.kiro/specs/Members/20 - member-analytics/pivot-output-actions/` (`design.md`
  §2/§4, `tasks.md` 2.2/4.3), `sam/members/domain/template_service.py`.
- Config write of record: `.kiro/specs/Members/02 - members-config-sam-owned-write-path/`, steering `36`,
  ADR 0009 (Change-Op) — this spec adds validation only, no new write shape.
- Docs: `.kiro/specs/Common/end-user-documentation/` (manual section), `docs/docs/members/delivery*.md`.
- CI/CD: steering `43` (quality gates + branch→env deploys + promote) — see `tasks.md` Phase 6.
- Calculated-field precedent (registry + context hook): `.kiro/specs/Members/50 - memberships/` (`membership_fee`) and `sam/members/domain/calculated_fields.py`.
