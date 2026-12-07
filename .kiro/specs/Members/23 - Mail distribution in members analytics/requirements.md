# Requirements — Mail distribution in member analytics

- **Status:** In Progress (implementation complete Phases 1–6; Phase 7 CI/CD verified — deploy/promote owner-run)
- **Spec:** `Members/23 - Mail distribution in members analytics` — numbered build order after `20`.
- **Parent plane:** `.kiro/specs/Members/20 - member-analytics/pivot-output-actions/` — owns the queue, worker, SES port and audit this builds on.
- **Consolidates (now in this folder):** [`mail-compose-capability-model.md`](mail-compose-capability-model.md) (the operation model) and [`template-cc.md`](template-cc.md) (CC; was earmarked `Members/22`).
- **Precursor already split out:** `Members/20 - member-analytics/bugfix-mail-compose-honesty/` (the three honesty defects — ship it first).
- **Depends on (shipped):** `Members/_archive/21 - scope-slug-merge-variable/` — the `{{scope_slug}}` derived field + the unresolved-placeholder refusal this generalises.

Rules we follow (do not restate them here — read the steering):

- `35-sam-module-architecture-sam.md` — layering; data stays on the Members plane.
- `23-aws-accounts.md` — accounts, tenancy, table names.
- `22-authentication.md` — auth / tenant context.
- `32-frontend-ui.md` — UI, modals, i18n.
- `30-backend-api-flask-mysql.md`, `34-backend-testing.md` / `33-frontend-testing.md`, `43-cicd-deploys.md`.

## Why the two backlog notes are one requirements doc

`myBacklog/mail-compose-capability-model.md` is the **model**. The compose collapses to one function whose `mode` is *inferred* from incidental field presence — `const toFixed = externalEmails.length > 0 || attachment !== null;` (`useMemberMailCompose.ts:205`) — so the owner's four intents collide. The fix is to stop inferring `mode` and describe the operation **explicitly** with three orthogonal knobs: `target`, `merge`, `extras`.

`myBacklog/template-cc.md` is the **CC slice** of that model: a CC address that can be static per tenant, per template, or per send, with `{{scope_slug}}`-style merge — i.e. the `extras.cc` knob. It names the model as a prerequisite and touches the same files (`MailJob` in `_delivery_models.py:149-190`; the SES port in `_mail_send_shared.py:152-158`; the compose hook).

They are the same feature at two zoom levels, so they ship as **one spec**. The operation model is the parent; CC is one configuration of it. The three honesty defects are already carved out into `bugfix-mail-compose-honesty` and are out of scope here.

---

## The four intents this spec must make distinguishable

| Intent | `target` | `merge` | `extras` | Exists today? |
| --- | --- | --- | --- | --- |
| personalized mail, 1:1 per **selected** row | `rows` = the row selection (fall back to the filtered set when nothing is selected) | `per_target` | `cc` optional | partly — engine exists; **selection not wired**; no cc |
| generic mail, 1:1 looped over each selected row | `rows` | `none` | `cc` optional | **no** — no generic per-row path; no cc |
| parameterized mail to an external/typed address | `one` (typed) | `single` (one named row) | — | **no** — merges `{}` |
| CSV / PDF-label export to an address | `list` (typed; length ≤ 1 with an attachment) | `none` | `attachment` | **works** |

Core statement: **who receives** and **whose values are merged** are independent questions; today's single flag answers both at once.

## Requirements

### R1 — One explicit operation, described by three knobs

Stop deriving `mode`; make the operation explicit in the request body, the `MailJob` envelope, and the UI:

- **target** — `one` (a single address: picked from the member list *or* typed) · `rows` (one mail **per** result row) · `list` (one mail to a **set** of addresses: the members' email column and/or typed ones).
- **merge** — `per_target` (each target's own row) · `single` (one named row's values) · `none` (generic body; placeholders are an error).
- **extras** — `cc: [addresses]` · `attachment: csv | pdf_labels | none`.

Old `mode` callers keep working via a documented compatibility matrix, or the field is carried alongside and mapped.

### R2 — Mail exactly the members the admin selected (personalized)

**Use case:** the admin has a pivot result (e.g. 8 members) and checks a **subset** of the rows; the mail must go to **only the checked members, one personalized mail each** — not to the whole filtered result.

> As a member-admin, I want to select specific rows in a pivot result and send each selected member their own personalized email, so that a targeted mailing (e.g. this region's 8 members) reaches only the people I picked.

Today the compose is mounted with `recipients={exportRows}` (`MemberPivotModals.tsx:331`) — the **whole** filtered result, not the table's checkbox selection (`MembersPage.tsx:191`) — so selecting one row still mails everyone.

- **Selection wins:** when the table has a checkbox selection, mail exactly those rows; when nothing is selected, fall back to the current filtered set (today's behaviour).
- One personalized mail per selected row (the per-row fan-out already does this) — this is `target = rows` + `merge = per_target`.
- Frontend wiring fix: pass the selected rows into the compose and name the count in the confirm dialog ("8 mails → your selection" vs "200 mails → the filtered set").

### R3 — Generic per-row loop (`merge: none`) is reachable

- A generic (no-merge) mail must be sendable as one 1:1 job per selected row — the same fan-out engine, with `merge: none`.
- If the generic body contains `{{…}}`, refuse at enqueue (see R7, unresolved-placeholder rule); never ship a blank-field mail.

### R4 — Parameterized mail to a typed/external address

- `target: one` (typed) + `merge: single` must fill the template from **one named row** (the row the compose was opened from — deterministic and visible in the confirm dialog; else 422 if that row is not in the posted rows).
- Today a typed external address flips the send to `to_fixed` and renders with `merge_values = {}` — every placeholder empty. That silent misbehaviour must end (this is exactly the reported "fields were not filled" symptom).

### R5 — Keep the CSV / PDF-label export as it works today

- `to_fixed` + `attachment: csv` (one mail, attachment) stays `target: list` (one address) + `merge: none` + `attachment`, i.e. a loop of length 1.
- The dedicated "Send CSV by email" dialog (`isCsvMailOpen` / `onSendCsvMail`, `MemberPivotModals.tsx:153-161,463-468`) remains the single CSV path; the duplicate attachment toggle inside the compose is retired once R5 is confirmed.

### R6 — CC: layered, merged, capped, de-duped

A tenant can put a CC address on the mail itself, layered so it can be static per tenant, per template, or per send, and merge reserved/derived keys (e.g. `secretaris.{{scope_slug}}@h-dcn.nl`).

- **6.1 Layering (precedence compose → template → tenant default):**

  | Layer | Where | Shape |
  | --- | --- | --- |
  | Per-template | `template#<id>` metadata | `cc: [address]` (optionally per language), rendered with that job's `merge_values` |
  | Per-tenant default | `config#mail` | `mail_cc_default`, mirroring `mail_reply_to_default` in `_validate_mail_body` + the reader accessor |
  | Per-send | compose | an explicit CC input (the "Externe ontvangers" field is a broadcast-To, **not** a CC) |

- **6.2 Merge scope:** a CC may merge only reserved/derived keys (`{{scope_slug}}` and equivalents), never `{{personal.email}}` or any member-row field (see privacy, R7).
- **6.3 De-dupe:** CC is de-duped against To and internally before sending.
- **6.4 Cap:** the 50-recipient cap (`MAX_RECIPIENTS_PER_MESSAGE`) counts **To + Cc + Bcc**.
- **6.5 Loop cost:** in a 1:1 loop a fixed CC means N copies to that address (200 rows → 200 mails to `office@`). Policy: **accept and warn** in the UI when targets > 1 (recommended); optionally single-target-only or tenant-configurable.
- **6.6 Delivery:** `MailJob` gains a `cc` + envelope field; the SES port uses `CcAddresses` (or a `Cc:` header + `Destinations` on the raw path). No CC/BCC exists on the Members plane today (the only genuine Bcc is the Flask invoice flow, `ses_email_service.py:241`).

### R7 — Fail-closed validation and privacy

Every invalid operation refuses at **enqueue** (a clear 422), never ships a degraded mail:

- **7.1 Unresolved placeholder:** `merge: none` + a body that references `{{…}}` ⇒ refuse. This generalises spec 21's rule for `{{scope_slug}}`: *an unresolved placeholder must never ship.*
- **7.2 Named row must exist:** `target: one` + `merge: single` ⇒ the named row must exist in the posted rows (else 422).
- **7.3 Attachment needs one target:** an attachment requested with more than one target is refused rather than building/shipping N copies of the same export.
- **7.4 No ignored fields:** `mode: per_recipient` (or its `target: rows` equivalent) + a non-empty typed `recipients` list ⇒ 422, not silently discarded (matches `bugfix-mail-compose-honesty` R3).
- **7.5 CC never from a member row:** a CC address may never be sourced from a member row; merge inside a CC is limited to reserved/derived keys. A CC that cannot resolve refuses the job (the same fail-closed rule as 7.1).

### R8 — Idempotency unchanged

- A per-row job keeps hashing `(tenant, set, run, mode, recipient)`. Do **not** fold `cc` into the job id — a redelivery must still de-dupe; a typed address contributes only the recipient part.
- Counts and the run tally keep counting jobs.

### R9 — UI: one explicit operation selector and a truthful confirm

- One explicit operation selector ("To: one / all rows / a list") + a **separate** CC input + the attachment toggle, replacing the implicit "externals ⇒ broadcast" switch.
- The confirm dialog must state the operation in words (e.g. "1 mail to 1 address, merged with Jan Jansen's values, cc office") and must derive its count from the **same** predicate that picks the operation — so copy and behaviour cannot drift (matches `bugfix-mail-compose-honesty` R1).

### R10 — Preserve the existing mail plane

Keep, do not rebuild: intent 4 as it works today; the per-row fan-out; the pre-send certification gate; the run tally + DLQ path; the external-address parsing/validation/dedupe helpers; the queued worker drain and SES limits handling.

## Non-negotiable rules (from the CC note)

1. A CC may never be sourced from a member row (PII leak guard) — see R7.5 and R6.2.
2. The 50-recipient cap counts **To + Cc + Bcc** — see R6.4.
3. A CC that cannot resolve refuses the job — the fail-closed rule — see R7.1/R7.5.
4. Do not fold CC into the job id — see R8.
5. De-dupe CC against To (and internally) before sending — see R6.3.
6. A fixed CC in a 1:1 loop means N copies to that address — decide the policy before building; recommended accept + warn (see R6.5).

---

## Out of scope

- A **To-list broadcast** (one message with many in `To`): per the owner's 2.1 decision, intent 2 is a **1:1 loop** — every selected row and every typed address is its own job. A visible many-`To` message stays only as an explicit opt-in if a real need appears.
- The three honesty defects — already handled by `Members/20 - member-analytics/bugfix-mail-compose-honesty/`.
- Sending via an external provider (Mailchimp etc.); the shared template library (only when a second module needs it — steering 35 rule of three); other delivery channels (S3 drop, webhook).

## Open questions for the owner

1. **Intent 3's merge source** when the target is a typed address: the row the compose was opened from (recommended — deterministic, visible in the confirm dialog) or the first row of the current result?
2. **Fixed-CC-in-a-loop policy:** accept + warn (recommended), single-target-only, or tenant-configurable (R6.5).
3. **Sequencing:** this model is a superset of `Members/21` (shipped) and the CC slice. `21` is done; the CC knob can land with — or before — the full UI consolidation. Recommended: ship `bugfix-mail-compose-honesty` → CC envelope/worker (R6) → the UI/UX operation model (R1–R5, R9), because the first two are prerequisites for intents 1–3 to behave.

## Reuses what already works

The mail plane exists (`pivot-output-actions`): the queued job + worker, the SES port, the per-row fan-out, CSV/PDF-label attachments, the external-address parsing/validation/dedupe helpers, output auditing, run tally + DLQ, and the pre-send certification gate. This spec is mostly a **model + envelope + CC** change on top, not new plumbing.

## Acceptance criteria

- A per-row generic (`merge: none`) send with a `{{…}}` body ⇒ 422, nothing enqueued.
- Selecting one row mails exactly one address (not the whole filtered set); selecting none falls back to the filtered set.
- A typed-target `merge: single` send fills placeholders from the named row (no more empty fields).
- A template/tenant/per-send CC renders `{{scope_slug}}`, is de-duped against To, and counts toward the 50 cap; a member-row field used as a CC ⇒ refused.
- `per_recipient` + non-empty typed `recipients` ⇒ 422 (cross-checked with the honesty bugfix).
- The confirm dialog's count derives from the operation predicate (0 / N typed; never a member-plus-external sum).
- Every source line / comment that claimed the backend BCCs everyone is gone.
- Paired tests per plane (frontend compose/confirm; backend `send_ad_hoc` + worker SES), plus a manual section per `Common/end-user-documentation/`.

## Cross-references & graduation

- **Consolidates (source notes in this folder):** [`mail-compose-capability-model.md`](mail-compose-capability-model.md), [`template-cc.md`](template-cc.md) — `git mv`'d here 2026-12-07 (steering 40).
- **Depends on:** `Members/_archive/21 - scope-slug-merge-variable/` (shipped `{{scope_slug}}` + unresolved-placeholder refusal).
- **Precursor / sibling:** `Members/20 - member-analytics/bugfix-mail-compose-honesty/`.
- **Builds on:** `Members/20 - member-analytics/pivot-output-actions/` (queue, worker, SES, audit).
- The two source notes were **`git mv`'d into this folder** on 2026-12-07 (steering 40) — they now sit alongside `requirements.md`; the `myBacklog/` paths are retired.

---

> Note: the folder is the owner's chosen name "Mail distribution in members analytics"; the operation model note suggested "mail-compose-operation-model". Same spec — this doc wraps both.