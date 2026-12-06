# Requirements Document

## bugfix: the mail compose must not misdescribe what it sends

- Status: **Draft** (small bugfix; three defects, one change-set).
- Parent spec: `.kiro/specs/Members/20 - member-analytics/pivot-output-actions/` (the mail plane).
- Origin: `Members/21 - scope-slug-merge-variable/OPEN_ISSUES.md` §6.
- Governing steering: `32-frontend-ui.md` (i18n/copy honesty), `30-backend-api-flask-mysql.md`
  (caller-safe errors), `34-backend-testing.md` / `33-frontend-testing.md` (change-with-tests),
  `43-cicd-deploys.md` (gates + deploy path).

## The three defects

### R1 — the confirm dialog must describe the send that will actually happen

`MemberMailCompose.tsx:267` computes `recipientCount = recipientEmails.length + externalEmails.length`,
implying the member rows are mailed **in addition to** the typed address(es). In fact a non-empty
“Externe ontvangers” flips the send to `to_fixed` (`useMemberMailCompose.ts:205`) and the member rows are
**not** mailed at all (they only feed an optional attachment).

- **1.1** The summary/count shown before sending MUST be derived from the **same** predicate that chooses
  the mode — one function, used twice — so copy and behaviour cannot drift.
- **1.2** With typed recipients present the summary MUST state the broadcast unambiguously, e.g.
  “1 mail to 3 addresses (broadcast)” / “1 bericht naar 3 adressen (broadcast)”, and MUST NOT present a
  member-plus-external total.
- **1.3** Without typed recipients it MUST state the per-member fan-out count.

### R2 — no false claims about BCC

`MemberMailCompose.tsx:40` states “BCC is the default (the backend BCCs every recipient)”. The Members
plane performs no BCC (`MailJob` carries To/From/Reply-To only; the SES port takes `recipients`).

- **2.1** The comment (and any user-facing copy that repeats it) is corrected to describe the real
  behaviour. No behaviour change.

### R3 — an ignored field must not be silently ignored

`AdHocMailBody.recipients` is documented “ignored for `per_recipient`” (`_delivery_models.py:229-230`) and
the fan-out uses only the row address (`execute_and_deliver.py:422`). The frontend avoids this today by
switching mode, so the exposure is API callers.

- **3.1** `send_ad_hoc` (and the `POST /members/mail/send` route) MUST reject a non-empty `recipients`
  list with `mode: per_recipient` as a caller-safe 422 (`AdHocMailInvalid`), rather than discarding it.
- **3.2** The docstring states the rejection (so the contract is explicit, not an accident).

## Out of scope

- The compose **operation model** (single target / selection honouring / real CC) —
  `myBacklog/mail-compose-capability-model.md` and `myBacklog/template-cc.md`.
- The `{{scope_slug}}` work (`Members/21`).

## Acceptance

- `MemberMailCompose.test.tsx`: summary for 0 / N typed recipients, asserting it never shows a
  member-plus-external sum.
- `sam/tests/test_ad_hoc_mail_send.py`: `per_recipient` + non-empty `recipients` → 422, nothing enqueued.
- No source line still claims the backend BCCs every recipient.
