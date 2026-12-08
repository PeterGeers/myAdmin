# Template CC — a CC that comes from the template (not typed per send)

**Status:** part of `Members/23 - Mail distribution in members analytics` (moved here 2026-12-07) — the source for R6 (CC); consolidated into [`requirements.md`](requirements.md). No longer a standalone `Members/22`.
**Origin:** conversation while scoping `Members/21`; full context in
`Members/21 - scope-slug-merge-variable/OPEN_ISSUES.md` §4–§5.
**Touches:** `Members/20 - member-analytics/pivot-output-actions/` (the mail plane), `config#mail`,
`template#<id>`, the SES port.

## Goal

Let a tenant put a CC address on the mail itself — layered so it can be static per tenant, per template, or
per send — and let it merge, e.g. `secretaris.{{scope_slug}}@h-dcn.nl` so every member's regional secretary
receives a copy of that member's mail.

## What exists today (verified)

- **No CC and no BCC on the Members plane.** `MailJob` carries To / `from_address` / `reply_to` only
  (`_delivery_models.py:149-190`); the SES port takes `recipients` only (`_mail_send_shared.py:152-158`).
- “Externe ontvangers” is **not** a CC: a non-empty value flips the send to `to_fixed`
  (`useMemberMailCompose.ts:205`), mailing the typed list only, with `merge_values = {}`.
- The only genuine Bcc in the codebase is the **invoice** flow (Flask): `invoice_email_service._get_bcc`
  → `ses_email_service.py:241` (`msg["Bcc"]`, `Destinations = [to] + bcc`, `send_raw_email`).

## Proposed layering (precedence: compose → template → tenant default)

| Layer | Where | Shape |
| --- | --- | --- |
| Per-template | `template#<id>` metadata | `cc: [address]` (optionally per language), rendered with that job's `merge_values` |
| Per-tenant default | `config#mail` | `mail_cc_default`, mirroring `mail_reply_to_default` in `_validate_mail_body` + the reader accessor |
| Per-send | compose | an explicit CC input (the “Externe ontvangers” field is a broadcast-To, not a CC) |

## Non-negotiable rules

1. **A CC may never be sourced from a member row.** Merge inside a CC is limited to reserved/derived keys
   (`{{scope_slug}}`); `{{personal.email}}` as a CC would copy one member's mail to another (PII leak).
2. **The 50-recipient cap counts To + Cc + Bcc** (`MAX_RECIPIENTS_PER_MESSAGE`).
3. **A CC that cannot resolve refuses the job** — the same fail-closed rule spec 21 adds for `{{scope_slug}}`.
4. **Do not fold CC into the job id** — it hashes `(tenant, set, run, mode, recipient)`; a redelivery must
   still de-dupe.
5. **De-dupe CC against To** (and internally) before sending.
6. **In a 1:1 loop a fixed CC means N copies** to that address (see the mail-compose model note); decide
   the policy (accept + warn / single-target-only / tenant-configurable) before building.

## Prerequisites

- `Members/21` (so `{{scope_slug}}` exists as a derived field and the unresolved-placeholder refusal exists).
- The compose operation model (`myBacklog/mail-compose-capability-model.md`) — CC is one of its knobs.

## Delivery shape (if promoted)

Template CRUD + validation (address shape, count cap) · template editor input · worker render of the CC per
job · `MailJob.cc` + envelope field · SES `CcAddresses` (or `Cc:` header + `Destinations` on the raw path) ·
cap + de-dupe + guard tests · manual section.
