# Design — Mail distribution in member analytics

- Requirements: [`requirements.md`](requirements.md). Tasks: [`tasks.md`](tasks.md).
- Planes touched: **SAM** (`sam/members/**` — domain, worker, repository/SES adapter), **frontend**
  (`frontend/src/**`), **data** (the `config#mail` item + `template#<id>` metadata), and the **admin UI**
  (mail-config editor + template editor). **No Flask/MySQL change** — this is the SAM mail plane
  (`pivot-output-actions`).
- Ancestors (moved into this folder): [`mail-compose-capability-model.md`](mail-compose-capability-model.md),
  [`template-cc.md`](template-cc.md).
- Rules: `35-sam-module-architecture-sam.md`, `23-aws-accounts.md`, `22-authentication.md`,
  `32-frontend-ui.md`, `30-backend-api-flask-mysql.md`, `34/33` testing, `43-cicd-deploys.md`.

## 1. Architecture & data flow

```
React compose (MemberMailCompose / useMemberMailCompose)
  │  explicit operation:  target (one|rows|list) · merge (per_target|single|none) · extras(cc, attachment)
  ▼
POST /members/mail/send          routes_table_analytics.py:249 → _parse_ad_hoc_body (shape-only)
  ▼
ExecuteAndDeliverService.send_ad_hoc   ← ONE shared path with the saved-set deliver
  │  prep: load config#mail.cc default + template#<id>.cc + compose cc  →  fail-closed validate (R7)
  ▼  fan-out: `rows` ⇒ ONE job per target · `list` ⇒ ONE job
MailJob{ …, cc: [addr…] }  →  MailQueue (SQS)
  ▼
MailSendWorker.process: dedupe(marker) → render(body + cc) → SES.send(To, Cc) → audit → run tally
  ▼
SesBotoSender: send_email{CcAddresses}  /  send_raw_email{ Cc: header + Destinations = To+Cc }
```

Everything below the compose already exists (`pivot-output-actions`): the queue, worker, SES port,
fan-out helpers, audit, run tally + DLQ, pre-send cert gate. This spec adds the **explicit
operation**, the **selection wiring**, the **CC envelope + SES Cc field**, and the **fail-closed
validation** — not new plumbing.

## D1 — Explicit operation instead of an inferred `mode` (R1)

Today the mode is guessed on the client: `useMemberMailCompose.ts:205`
`const toFixed = externalEmails.length > 0 || attachment !== null;`. Replace with an explicit triple
carried on the wire, the envelope and the UI: **target** (`one` | `rows` | `list`), **merge**
(`per_target` | `single` | `none`), **extras** (`cc: [...]`, `attachment`).

### Wire — `AdHocMailBody`
`_delivery_models.py:210-262` + `_parse_ad_hoc_body` (`_dispatch_services_helpers.py:189-229`).
- Add `target`, `merge`, `cc` fields (all optional). The route stays **shape-only**; the service
  validates (R7).
- Keep `mode` for backward-compat and **derive** the knobs when they are absent (matrix below), so an
  old SPA bundle that has not reloaded still works (`_dispatch_services_helpers.py:249`).
- `as_delivery()` (`:250`) keeps projecting into the mapping the fan-out helpers read — now also
  carrying `cc` and the knob intent.

### Compatibility matrix (old `mode` → knobs)

| old `mode` | target | merge | note |
| --- | --- | --- | --- |
| `per_recipient` | `rows` | `per_target` | typed `recipients` still rejected (`bugfix` R3) |
| `to_fixed` + attachment | `list`(len 1) | `none` | loop of length 1 (R5) |
| `to_fixed`, no attachment | `list` | `none` | broadcast covering mail — **deprecated** by owner 2.1 (default = 1:1 loop) |

## D2 — Row selection (R2)

The compose is mounted with `recipients={exportRows}` (`MemberPivotModals.tsx:331`). Change the mount
to pass the **table selection** when non-empty, else `exportRows`. Extract a pure
`resolveTargets(selection, filtered)` next to `useMemberMailCompose`; the confirm count MUST be derived
from the **same** function that picks the targets, so copy and behaviour cannot drift (the pattern
`bugfix-mail-compose-honesty` R1 established). Frontend-only; the per-row fan-out already does the right
thing once the right rows arrive.

## D3 — Fail-closed validation at enqueue (R7)

`send_ad_hoc` (`execute_and_deliver.py:270-380`) already shape-validates and runs the pre-send cert gate
**before** any job. Add, before the gate (all raise `AdHocMailInvalid` → 422, nothing enqueued, no
mailrun):

- **unresolved placeholder** — `merge: none` + a body that still resolves `{{…}}` ⇒ refuse. Generalises
  spec 21 (`mail_send_render.py:82-86` already raises `MailSendPermanent` on `ScopeSlugUnresolved`; this
  moves a clear 422 to enqueue for the generic case).
- **named row must exist** — `target: one` + `merge: single` ⇒ the named row must be in `result_rows`.
- **attachment needs one target** — `attachment` + `len(targets) > 1` ⇒ 422 (never build N copies, R7.3).
- **ignored field** — `target: rows` + non-empty typed `recipients` ⇒ 422 (already `bugfix` R3).

Validation helpers are pure (operate on the `AdHocMailBody` + rows) so the SAM tests exercise them
without SQS/SES.

## D4 — Envelope + idempotency (R1, R8)

- `MailJob` (`_delivery_models.py:149+`) gains `cc: tuple[str, ...] = ()` (the compose CC) and
  `cc_default: tuple[str, ...] = ()` (the tenant default, D5) — additive, blank defaults so **old
  in-flight jobs load empty** (same additive pattern as `tenant_name`/`pivot_name`).
- `_stable_job_id` (`execute_and_deliver.py:636+`) keeps hashing
  `(tenant, set, run, mode, recipient)`. **Do NOT fold `cc` in** — a redelivery must still dedupe, and
  changing the CC must not mint a second job. A typed/list target contributes only the `recipient` part.
- `_deliver_per_recipient` (`:384+`) and `_deliver_to_fixed` (`:470+`) stamp the compose `cc` **and** the
  tenant-default `cc_default` onto each job at enqueue, so the worker stays dumb.

## D5 — CC layering & resolution (R6)

Three layers, precedence **compose → template → tenant default**:

| layer | source | shape |
| --- | --- | --- |
| compose | `AdHocMailBody.cc` / `delivery["cc"]` | `[addr]` |
| template | `template#<id>` metadata `cc` (`template_service.py:274-300` to_dict; add to `create_template` `:354+` and the entry value object) | `[addr]` or `{lang: [addr]}` |
| tenant | `config#mail.mail_cc_default` | `[addr]` |

**Tenant default mirrors `mail_reply_to_default` exactly:**
- shape in `_validate_mail_body` (`_config_write_shaping.py:293-336`) — add `mail_cc_default`, **omit when
  blank** (same as reply_to `:333-335`).
- reader accessor `get_mail_cc_default(tenant_id)` on the `MailConfigReader` protocol +
  `MembersProjectionReader` (mirror `get_mail_reply_to_default` `mail_sender_resolver.py:118`).
- resolved in `send_ad_hoc` / `execute_and_deliver` alongside From + Reply-To
  (`execute_and_deliver.py:208+`): the compose CC is stamped on `MailJob.cc`, and the tenant default is
  stamped on `MailJob.cc_default` so the worker can assemble precedence **compose > template > default**.

**Resolution & merge (R6.2/R7.5):** a CC entry MAY contain `{{…}}`, resolved with that **job's**
`merge_values` using the same merge utility the body uses — but **only reserved/derived keys**
(`{{scope_slug}}`); a member-row field in a CC is refused (PII). Unresolvable CC ⇒ that job refuses
(R7). De-dupe CC against To and internally (`_dedupe_addresses`, `mail_send_render.py`), and fold into
the recipient cap (R6.4). Envelope `cc` is resolved **per job** (per-row loops get per-row CC).

## D6 — Worker render + SES Cc (R6.6)

`MailSendWorker.process` (`mail_send_worker.py:182-276`) already: reads `recipients`, enforces the cap
(`:206`), dedupes via the marker (`:218`), renders (`_render`), sends (`_send_via_ses`
`mail_send_ses.py:28-46`), audits, advances the run tally.

- Assemble the final CC list — the first non-empty of the compose `envelope.cc`, the per-template
  `template.cc`, then `envelope.cc_default` (design D5 precedence); render any `{{…}}` with the job's
  `merge_values`; de-dupe vs To: `cc = _dedupe_addresses([a for a in cc if a not in recipients])`.
- **Cap (R6.4):** `len(recipients) + len(cc) + len(bcc) > MAX_RECIPIENTS_PER_MESSAGE (50)` ⇒
  `MailSendPermanent` (never silently drop a CC).
- Pass `cc` to `SesSender.send(...)` — extend the port (`_mail_send_shared.py:152-161`) with
  `cc: Sequence[str] = ()`.
- `SesBotoSender` (`mail_send_adapters.py`): simple path
  `Destination = {"ToAddresses": [...], "CcAddresses": cc}` (`:195`); raw path `msg["Cc"] = ", ".join(cc)`
  (after `:229`) and `Destinations = [*recipients, *cc]` (`:261`). **Empty cc ⇒ byte-identical output**
  (backward-compat for in-flight jobs).

## D7 — Per-message vs per-run; the 8-vs-60 story (R1, R6.5)

The 50-cap is **per message** (`mail_send_worker.py:206`), **not** per run. `target: rows` = one
job/message per selected row ⇒ each message is `To=1 (+Cc)`, far under 50. So **8 rows = 8 messages**,
**60 rows = 60 messages**, 600 = 600 — drained at SES rate with retry/DLQ (`pivot-output-actions` R4).
The cap only bites a *single* message with many recipients (a `list` broadcast or a many-address
attachment), which is refused/chunked at enqueue (R7.3 / R5).

**Worked example** — 8 members, template merge, `cc = secretaris.{{scope_slug}}@h-dcn.nl`:
- 8 jobs; job *i*: `To=member_i`, `Cc=secretaris.<scope_slug_i>`, body merged from row *i*
  (`scope_slug` enriched once per run by `_enrich_rows`, `execute_and_deliver.py:595-611`). So each
  member's **own** regional secretary gets that member's copy.
- 60 rows → same shape, 60 jobs, 2 recipients/message. A **fixed** `office@` CC instead = 60 copies to
  office (R6.5 accept + warn in the UI).
- Attachment + >1 target ⇒ refused (R7.3): a CSV/PDF export stays **one** job
  (`_deliver_to_fixed` `execute_and_deliver.py:470-556`, stable id literal `"fixed"`).

## D8 — Privacy & audit (R7.5)

- A CC is **never** resolved from a member row (mailing A's copy to B). Enforced where CC is built (D5):
  only author-typed / tenant-authored addresses + derived (`{{scope_slug}}`) keys.
- Audit stays **metadata-only** (`ses_mail`): `record_count = len(To) + len(Cc)` (matches the cap); no
  addresses, no bodies, no PII beyond counts (`_emit_audit`, `mail_send_worker.py`).

## D9 — All-planes delivery (steering 40/35)

| plane | change |
| --- | --- |
| SAM domain | `MailJob.cc`; `AdHocMailBody` knobs + cc; `send_ad_hoc`/`execute_and_deliver` CC resolve + stamp; fail-closed validation (D1, D3, D4, D5) |
| SAM worker / SES | render + de-dupe + cap cc; port + adapter `CcAddresses` (D6) |
| data | `config#mail.mail_cc_default` attribute; `template#<id>` metadata `cc` |
| admin UI | mail-config editor field for `mail_cc_default`; template editor CC input |
| compose UI | operation selector (target), separate CC input, confirm states the operation in words, selection wiring (D2, R9) |
| manual | one section in `Common/end-user-documentation/` (how a tenant sets CC, and the loop-copy caveat) |

## Correctness properties (invariants to test)

- **P1** `target: rows` ⇒ exactly one job per selected row; `target: list` ⇒ exactly one job — never a
  silent To-broadcast.
- **P2** `_stable_job_id` is independent of `cc` (a CC change never mints a second job).
- **P3** per message `len(To) + len(Cc) + len(Bcc) ≤ 50` (refuse otherwise).
- **P4** a CC address is never sourced from a member row.
- **P5** an unresolved placeholder (body **or** cc) never ships — 422 at enqueue / permanent at worker.
- **P6** an old body (no knobs, no cc) enqueues a **byte-identical** envelope and makes an
  unchanged SES call.

## Error handling

| condition | where | result |
| --- | --- | --- |
| `merge: none` + body `{{…}}` | enqueue | `AdHocMailInvalid` → 422, nothing enqueued |
| `target: one` + `merge: single`, row absent | enqueue | 422 |
| attachment + >1 target | enqueue | 422 |
| `target: rows` + typed `recipients` | enqueue | 422 (`bugfix` R3) |
| cc `{{scope_slug}}` unresolvable | worker | `MailSendPermanent` (DLQ) + run failure record |
| To + Cc + Bcc > 50 | worker | `MailSendPermanent` |
| tenant not certified | enqueue | `MailNotCertified` (nothing enqueued) |

## Testing strategy

| Plane | File | Cases |
| --- | --- | --- |
| SAM domain | `sam/tests/test_execute_and_deliver_service.py` | knobs→jobs (rows=1/row, list=1); `cc` stamped; stable id ignores cc; D3 422s |
| SAM route | `sam/tests/test_ad_hoc_mail_route.py` / `test_ad_hoc_mail_send.py` | parsed `cc`/knobs; 422 surface; old `mode`-only body still works |
| SAM worker | `sam/tests/test_mail_send_worker.py` | cc render + de-dupe vs To; cap counts To+Cc; empty cc byte-identical |
| SAM adapter | `sam/tests/test_mail_send_adapters.py` | `CcAddresses` (simple) + `Cc:` header & `Destinations` (raw) |
| SAM config | `sam/tests/...config_write...` | `mail_cc_default` shaped + omitted when blank; reader accessor |
| SAM templates | template service tests | `cc` metadata round-trips; per-language rendering |
| FE compose | `MemberMailCompose.test.tsx` | operation selector; CC input; confirm count from `resolveTargets`; selection honored |
| FE select | `useMemberPivotExport` / `MemberPivotViews.test.tsx` | selected rows passed to compose; fallback to filtered set |
| FE config/editor | mail-config + template-editor tests | `mail_cc_default` field; template CC input |

Commands: FE `cd frontend && npm run test:run -- <file>`; SAM `backend/.venv/bin/python -m pytest sam/tests/<file> -q`.

## CI/CD (steering 43)

- **SAM change** ⇒ PR into `test` fires `deploy-sam-members.yml` (paths `sam/members/**`). `ruff` is
  BLOCKING (`pr-gate.yml` + nightly `full-test-suite.yml`). No `samconfig.toml`/OIDC change expected —
  state that in the PR.
- **Frontend change** ⇒ FE verified by vitest locally; `deploy-frontend.yml` runs on `main` only.
- **No infra/IAM/workflow change** beyond the above.
- Promote `test → main` with ONE PR + **merge commit**, **OWNER-RUN** (agent opens + watches, never
  merges a `main` base).

## Decisions & sequencing

- Sequencing (owner 2.1 / open-q 3): ship `bugfix-mail-compose-honesty` → **CC envelope/worker (D4–D6)**
  → **operation model + UI (D1–D3, D9)**. The first two are prerequisites for intents 1–3 to behave.
- Open to confirm at build: **intent-3 merge source** = the row the compose was opened from (D3.2);
  **fixed-CC-in-loop** = accept + warn (R6.5).
- Deliberately **out of scope**: To-list broadcast, external provider, shared template library, digest.