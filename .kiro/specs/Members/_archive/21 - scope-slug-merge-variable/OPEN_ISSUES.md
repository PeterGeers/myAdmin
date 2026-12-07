# OPEN_ISSUES — spec 21 (`{{scope_slug}}`)

**Status:** Draft. Three decisions pending (see §7). Written as a file because long chat answers are
unreadable in this UI (the transcript auto-scrolls). Open this in the editor, not the chat.

## 0. Digest — the state of the spec in ten lines

1. The spec (requirements / design / tasks / frozen rule) is written and internally verified.
2. **Correction 1 (owner):** there is **no Flask involvement** — the Flask plane authors zero
   `config#*` rows. Applied: SAM-only, 12 tasks / 43 items, no transcription, no drift test.
3. **Correction 2 (owner):** the template editor can only use fields that exist in the pivot set, and
   the field selector lists all resolved member fields **including calculated ones**. This invalidates
   the free-token exposure design → §1.
4. **Measured, not assumed:** the rule's slug function was executed against the shipped `scope_canon`;
   it is **not injective** (`Nord & Zuid` / `Nord Zuid` → `nord-zuid`), which is why the collision check
   belongs at config load (DD-9), not in the function.
5. **Measured:** the design's own Python block, extracted from `design.md`, compiles and passes all
   acceptance cases (9/9) plus a 5,000-input randomized run (0 failures).
6. **Finding:** “Externe ontvangers” is a **mode switch to a fixed-recipient broadcast**, not a CC →§3.
7. **Finding:** there is **no CC and no BCC anywhere on the Members mail plane** →§4.
8. **Finding:** two small honesty defects in the compose UI →§6.
9. **Proposed:** a separate spec for a real CC (`Members/22 - template-cc`) →§5.
10. **Unchanged regardless of route:** the rule (R1), config validation (R2), the fail-closed send
    guard (R4), the pre-deploy audit (R7), the docs (R8).

## 1. Decision A — exposure mechanism — **ANSWERED: calculated field** (owner, 2026-12-05)

> **Applied to the spec:** R3, R5, R6 rewritten; DD-3/DD-4/DD-7 revised; design §3, §5, §7, §9,
> §12, §13 updated; Phases 3 and 4 reworked (12 top tasks, 9 of them now smaller). The folder keeps
> its name (`…-merge-variable`): the merge variable is still the contract; the field is the mechanism.

**Question:** keep the free merge variable `{{scope_slug}}`, or ship `scope_slug` as a **calculated
field** (the owner’s proposal)?

What the code says (all verified):

- The template’s usable vocabulary **is** the set’s columns, drawn from the resolver’s field list:
  `MemberFieldPicker` lists `pickableFields(fieldConfig)` (`MemberFieldPicker.tsx:173-221`), and the
  resolver extends that list with `CALCULATED_FIELDS` marked `read_only` / `origin: CALCULATED`
  (`field_resolver.py:157-160`, `_field_models.py:62,196`).
- The compose receives those result rows + `fieldConfig` and builds its preview from
  `flattenRowMergeValues(recipients[0])` (`MemberMailCompose.tsx:141-209`).
- Therefore a bare `{{scope_slug}}` is **not pickable, not guaranteed in the row**, and in the
  saved-set path absent anyway: `ExecuteAndDeliverService` re-fetches with the **repository**
  (`_members_repository_read.list_members`, raw items), where no calculated field exists.

**Recommended route: calculated field, named `scope_slug`** (not `region_rendered`: the picker is shared
by every tenant and `region` is h-DCN data; the field key is also exactly the frozen merge variable,
because `{{scope_slug}}` ↔ leaf key from `personal.scope_slug` via `_flatten_merge_values`).

Bought / lost / kept:

| | Effect |
| --- | --- |
| **Bought** | pickable in the field selector → add to a set → real column in result rows → usable in the template with **zero new UI**; `context_compute` already exists for tenant config (precedent: `membership_fee` ← `fee_catalog`) |
| **Removed** | R6.1 editor hint (only a `label={nl,en}` remains), R6.2 keep-token-verbatim preview, and most of the reserved-key task (`_RESERVED_KEYS = fixed ∪ calculated` already blocks collisions) |
| **Kept** | R1 rule, R2 load+authoring validation, R4 fail-closed guard, R7 audit, R8 docs |
| **Lost** | multi-dimension per-key exposure (`scope_slug.<dimension>`): one static field = one dimension. Fine for h-DCN (single `region`); a multi-dimension tenant would need another mechanism |
| **New cost** | the field appears in **every tenant’s** selector (and optionally their table) — a product surface; ships under `FieldGroup.MEMBERSHIP` (owner decision 2026-12-06: a scope is a property of the membership) |
| **Crux (does not shrink)** | the saved-set/scheduled path still re-fetches **raw** repository rows, so the deliver path must enrich (same dependency-injection work as today’s task 7.1/7.2, different name). Interactive/ad-hoc sends already work, because the FE rows come from the enriched members API |

If approved, the edit is: R3 + R6 rewritten, DD-3 / DD-4 / DD-7 revised, design §7 + §9 replaced,
Phases 3–4 reworked; Phases 0–2 unchanged. Folder rename to `21 - scope-slug-calculated-field` optional.

## 2. Corrections already applied (for the record)

- **SAM-only.** Evidence: `projection_sync.py:80` “authors ZERO `config#*` rows”; `:354` “`config#scope` is
  NO LONGER emitted by ProjectionSync … the SAM write path is the AUTHORITATIVE author”;
  `build_config_scope_row` has **no production caller** and
  `backend/tests/unit/test_check_projection_config_authorship.py` fails the build if the sync calls it;
  `parameter_admin_routes.py` **rejects** module-owned `members.*` keys.
- **Collision check (DD-9).** The derivation folds punctuation runs away, so distinct values can share a
  slug. Uniqueness is therefore a *vocabulary* rule at config load (R2.3a duplicate spelling, R2.3b slug
  collision), never a property of the function.
- **Verification.** `design.md`’s own Python block compiles and passes 9/9 acceptance cases; a
  5,000-input run shows 0 grammar/idempotence failures; both planes’ `scope_canon` agree.

## 3. Finding — “Externe ontvangers” is a mode switch, not a CC

Label: `frontend/src/locales/nl/members.json:302` `“externalRecipients”: “Externe ontvangers”`.
Mechanic (`useMemberMailCompose.ts:203-237`):

```ts
const toFixed = externalEmails.length > 0 || attachment !== null;
if (toFixed) return { mode: 'to_fixed', result_rows: rows, recipients: externalEmails, … };
return { mode: 'per_recipient', result_rows: rows, … };   // externals NOT carried
```

Consequences:

1. Typing one address **replaces the audience** — one message to that fixed list; the member rows only
   feed an optional attachment (`_deliver_to_fixed`).
2. It is **ignored in `per_recipient`** by design (`_delivery_models.py:229-230`; the fan-out builds
   `recipients=(address,)`, `execute_and_deliver.py:422`).
3. Merge goes **blank** in that mode (`merge_values = {}`), so any `{{var}}` — including `{{scope_slug}}`
   — has no value. (Exactly what spec 21’s guard refuses rather than sending `secretaris.@h-dcn.nl`.)

## 4. Finding — no CC and no BCC on the Members plane

- `MailJob` (`_delivery_models.py:149-190`): To (`recipients`), `from_address`, `reply_to`, template,
  merge values, attachment, rows, names. No `cc`/`bcc`.
- SES port (`_mail_send_shared.py:152-158`): `send(*, from_address, reply_to, recipients, subject,
  body_html, attachments, tags)` — no Cc/Bcc destinations.
- The only genuine Bcc in the codebase is **invoices** (Flask): `invoice_email_service._get_bcc(tenant)`
  → `ses_email_service.py:241` `msg[“Bcc”] = …`, `Destinations = [to] + bcc`, `send_raw_email`.

So “CC from the template” is a **new capability**, not a tweak of the existing field.

## 5. Proposed follow-up: `Members/22 - template-cc`

Sources, layered (precedence: compose CC → template CC → tenant default, de-duped against To):

| Layer | Change |
| --- | --- |
| Per-template | `TemplateEntry.cc` (list, optionally per language) on `template#<id>` + CRUD + editor input |
| Render | merge the CC strings with the job’s `merge_values` → per recipient, e.g. `secretaris.{{scope_slug}}@h-dcn.nl` gives **that member’s** regional secretary |
| Envelope | `MailJob.cc` + SQS envelope field + `SesSender.send(cc=…)` → v1 `Destination.CcAddresses`, or a `Cc:` header + `Destinations` on the raw path (as invoices do for Bcc) |
| Cap | `MAX_RECIPIENTS_PER_MESSAGE = 50` must count **To + Cc + Bcc** |
| Tenant default (optional) | `config#mail.mail_cc_default`, mirroring `mail_reply_to_default` |
| Guard | a CC that cannot resolve refuses the job (same fail-closed rule as the slug) |

**Hard rules:** (i) a CC may be sourced **only** from tenant-authored config — a merge inside a CC is
limited to reserved/derived keys (`{{scope_slug}}`), never arbitrary member fields, or
`{{personal.email}}` would copy one member’s mail to another (PII leak); (ii) do not fold CC into the
job id — it hashes `(tenant,set,run,mode,recipient)` and a redelivery must still de-dupe;
(iii) CC bounces stay attributed to the run via `mail.tags`.

## 6. Small defects to file (independent of both features)

1. `MemberMailCompose.tsx:267` — the confirm count adds `externalEmails` to member emails, implying
   members are still mailed; with externals present the send is `to_fixed` and members are not mailed.
2. `MemberMailCompose.tsx:40` — comment claims “BCC is the default (the backend BCCs every recipient)”;
   the Members backend performs no BCC.
3. `AdHocMailBody.recipients` is silently **ignored** for `per_recipient`. The FE prevents it today by
   switching mode, so the risk is external/API callers: either document it or reject it explicitly.

## 7. Owner decisions (2026-12-05) — all three taken

1. **Route for 21:** `scope_slug` as a **calculated field** — **yes**; applied throughout (see §1 banner).
2. **Template CC:** **parked** in [`../myBacklog/template-cc.md`](../../../myBacklog/template-cc.md) with the
   layering, the privacy rule, the cap, and the prerequisites.
3. **The §6 defects:** filed as one small bugfix spec
   [`Members/20 …/bugfix-mail-compose-honesty/`](../../20%20-%20member-analytics/bugfix-mail-compose-honesty/)
   (misleading confirm count, the false BCC claim, the silently ignored `recipients` on `per_recipient`).

Still open (not blocking the spec): the compose operation model in
[`../myBacklog/mail-compose-capability-model.md`](../../../myBacklog/mail-compose-capability-model.md) — 2.1 row
selection wiring, CC-in-loop policy, and intent 3’s merge source.

## 8. Phase 0 audit result — two product observations (2026-12-06)

TEST and PROD both **PASS** (10 declared h-dcn regions, zero unaddressable, zero duplicates, zero
collisions). Record: [`audit-scope-vocabulary.md`](audit-scope-vocabulary.md). Two things the audit
surfaced that are PRODUCT questions, not gate failures:

1. **`Geen` becomes a mailbox.** `Geen` (none) is a declared region → `secretaris.geen@h-dcn.nl`. Should a
   member whose region is `Geen` receive regional mail at all, and does that mailbox exist? Options:
   declare the value as the real mailbox (`secretaris@`), or exclude `Geen` from regional mail in the
   compose (operation model: [`../myBacklog/mail-compose-capability-model.md`](../../../myBacklog/mail-compose-capability-model.md)).
2. **`Duitsland`** is a declared region outside NL — fine, but the regional-secretary convention must
   hold for it too (it derives `duitsland`).
3. **Only h-dcn owns a `config#scope` row** in either environment, so every multi-tenant claim in this
   spec is theoretical today; no other tenant pays anything.

