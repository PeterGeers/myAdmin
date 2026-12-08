# Mail compose — the four operations are one function that guesses

**Raised:** 2026-12-05 by the owner, after using the pivot-view mail compose.
**Type:** backlog candidate (product model + gap analysis). Not started.
**Part of:** `Members/23 - Mail distribution in members analytics` — the parent model (R1–R5, R7, R9); consolidated into [`requirements.md`](requirements.md). Moved into this folder 2026-12-07 (steering 40).
**Touches:** `Members/20 - member-analytics/pivot-output-actions/` (the mail plane), and the pending
`Members/21` (slug guard) and `Members/22` (template CC).

## 1. The owner's four intents (as stated)

1. Send **one parameterized** email to **one** user — the address chosen from the list of member emails
   (or typed) — **with a CC option**.
2. Send **one generic** email to a **list** of users — **with a CC option**.
3. Use **“Externe ontvangers”** with member fields in the template → **the fields were not filled**.
4. Send a **CSV** to an email address.

And the diagnosis: *“1, 2 and 3 are combined in one function that does not clearly distinct what
happens.”* — correct, see §2.

## 2. What the code does today (verified)

One compose (`MemberMailCompose`) → one hook (`useMemberMailCompose.buildAdHocBody`) → one backend
entry (`ExecuteAndDeliverService.send_ad_hoc`), with the mode **derived from incidental field
presence**:

```ts
// useMemberMailCompose.ts:205
const toFixed = externalEmails.length > 0 || attachment !== null;
```

| Intent | What actually happens | Verdict |
| --- | --- | --- |
| **2.1** one parameterized mail, 1:1 per **selected** row | the fan-out engine is right, but the compose is mounted with `recipients={exportRows}` — the **whole result set**, not the table’s row selection (`MemberPivotModals.tsx:331`). Select one row and you still mail all of them; there is **no CC** at all | **wrong recipient set** (selection ignored) + **no CC**. The single-target case needs no new mode — a selection of one row IS the single target, once the selection is honoured |
| 2. one generic mail to a list | `to_fixed` mails the **typed list only** (`recipients: externalEmails`); member addresses are never added. **Owner's decision (2.1):** intent 2 is a **1:1 mail looped over every selected row** — N separate mails, not one message with N in `To` | **missing capability**; the fan-out engine exists but the generic (no-merge) per-row variant is unreachable from the UI |
| 3. externals + member fields in the template | typing one external address flips the send to `to_fixed`, which renders with `merge_values = {}` → **every placeholder is empty**. That is exactly the symptom reported | **silent misbehaviour**, not a template bug |
| 4. CSV to an address | `to_fixed` + `attachment: "csv"` → one mail with the export attached | **works** |

Root cause, in three parts:

1. **`mode` is inferred, not chosen.** “External recipients present” and “the compose’s attachment toggle is on” share one switch — and that toggle duplicates the dedicated “Send CSV by email” dialog (`isCsvMailOpen` / `onSendCsvMail`, `MemberPivotModals.tsx:153-161,463-468`), which already mails the result as a CSV through the same `to_fixed` path. Two surfaces, one intent.
   different user intents sharing one switch.
2. **`to_fixed` has two orthogonal meanings** — “broadcast a covering mail” and “export with an
   attachment” — and in the extraction case a merge is meaningless, yet the mode carries no notion of
   that.
3. **Recipient source and merge context are conflated.** Who receives vs whose values are merged are
   independent questions; the current model answers both with one flag.

Additional evidence: `AdHocMailBody.recipients` is documented “ignored for `per_recipient`”
(`_delivery_models.py:229-230`), and `_deliver_per_recipient` builds `recipients=(address,)` per row
(`execute_and_deliver.py:422`) — so intent 3 could never have merged, whatever the UI implied.

## 3. Proposed model — one operation, three independent knobs

Stop deriving `mode`; make the operation **explicit** and describe it with three orthogonal answers:

- **target** — `one` (a single address: picked from the member list *or* typed) · `rows` (one mail **per**
  result row) · `list` (one mail to a **set** of addresses: the members' email column and/or typed ones)
- **merge** — `per_target` (each target's own row) · `single` (one named row's values, e.g. the row the
  compose was opened from) · `none` (generic body; placeholders are an error)
- **extras** — `cc: [addresses]` · `attachment: csv | pdf_labels | none`

The four intents are then configurations, not code paths:

| Intent | target | merge | extras | Exists today? |
| --- | --- | --- | --- | --- |
| **2.1** personalized mail, 1:1 per selected row | `rows` = the **row selection** (fall back to the filtered set when nothing is selected) | `per_target` | `cc` optional | **partly** — engine exists; selection not wired; no cc |
| 2.1. generic mail, 1:1 looped over all selected rows | `rows` + typed extras (one job each) | `none` | `cc` optional | **no** (no generic per-row path, no cc) |
| 3. parameterized mail to an external address | `one` (typed) | `single` (named row) | — | **no** (merges `{}`) |
| 4. CSV to an address | `list` (typed) | `none` | `attachment: csv` | **yes** |

What that costs, per plane:

- **Domain/envelope:** `MailJob` gains `target` + `merge` (or keeps `mode` with a documented matrix),
  `cc`, and — for `list`/`none` — the resolved recipient set must be built at **enqueue** from the rows +
  typed input, so the worker stays dumb. Idempotency must keep hashing
  `(tenant, set, run, mode, recipient)`; do **not** fold `cc` in.
- **Validation:** `merge: none` + a body that references placeholders ⇒ refuse at enqueue (this is the
  same rule spec 21 adds for `{{scope_slug}}`, generalised: *an unresolved placeholder must never ship*).
  `target: one` + `merge: single` ⇒ the named row must exist in the posted rows (else 422).
- **Worker/SES:** `CcAddresses` (or a `Cc:` header + `Destinations` on the raw path); the 50-per-message
  cap counts **To + Cc + Bcc**.
- **Privacy:** a CC may never be sourced from a member row (see spec 22) — typed or tenant-authored only.
- **UI:** one explicit operation selector (“To: one / all rows / a list”) + separate CC input + the
  attachment toggle, replacing the implicit “externals ⇒ broadcast” switch. The confirm dialog must
  state the operation in words (e.g. “1 mail to 1 address, merged with Jan Jansen’s values, cc office”).
- **Preserve:** intent 4 as it works today; the per-row fan-out (intent 2's engine); the pre-send
  certification gate; the run tally + DLQ path; the external-address parsing/validation/dedupe helpers.

## 4. Open questions for the owner

1. **Intent 3’s merge source:** which row’s values when the target is a typed address — the row the
   compose was opened from (recommended: deterministic and visible in the confirm dialog), or the first
   row of the current result?
2. **ANSWERED (owner, 2.1):** *“a 1 to 1 email but a loop sending the email as 1 to 1 to all selected
   rows.”* So there is **no To-list broadcast** in the model: every selected row (and every typed
   address) becomes its own 1:1 job. A visible `To`-with-many remains only as an explicit opt-in if a
   real need appears; it is not part of the default model.
3. **Sequencing:** this model is a superset of specs 21 (one resolved placeholder must not ship) and 22
   (CC). Recommended order: 21 (guard + slug) → 22 (CC) → this model as the UI/UX consolidation, because
   the first two are prerequisites for intents 1–3 to behave.

## 5. Why file it here

It is a product-model change across the whole compose surface (UI + route body + domain/envelope +
worker + audit), not a bug fix — and it would swallow the three small defects already recorded in
`Members/21 …/OPEN_ISSUES.md` §6 (the mislabeled broadcast field, the misleading recipient count, the
stale “backend BCCs every recipient” comment). Graduate it to `Members/23 - mail-compose-operation-model`
when the owner picks the sequencing.


### 3.1 Consequence of “always a 1:1 loop” (owner's 2.1)

The model simplifies to ONE engine — *select targets, then mail each target individually* — and the only
remaining question per job is **which values fill the template**: that target's row (`per_target`), one
named row (`single`), or none (`none`). Three consequences to settle up front:

1. **A fixed CC in a loop means N copies to the CC address.** Cc `office@…` on a 200-row send delivers
   200 mails to `office@`. Fine for intent 1 (one target, one copy); noisy for a loop. Options:
   (a) accept and warn in the UI when targets > 1; (b) allow CC only when there is exactly one target;
   (c) let the tenant choose. **Recommended: (a) with an explicit warning** — one copy per member mail is
   a legitimate bookkeeping need.
2. **Attachments do not pair with a loop.** A CSV/PDF attachment over 200 targets would build and ship
   200 copies of the same file. Intent 4 therefore stays **one job** (one address, attachment,
   `merge: none`) — a loop of length 1. An attachment requested with more than one target is refused at
   enqueue rather than multiplying the export.
3. **`merge: none` + a template containing `{{…}}` is a refusal, not a silent blank.** The rule spec 21
   introduces for `{{scope_slug}}`, generalised: an unresolved placeholder never ships. Clear 422 at
   enqueue beats 200 mails with empty fields — which is exactly the reported symptom of case 3.

Idempotency is unaffected: a per-row job already hashes `(tenant, set, run, mode, recipient)`, and typed
addresses contribute only the recipient part. Counts and the run tally already count jobs.


### 2.1 Verified — which rows the compose actually mails

The compose is mounted with `recipients={exportRows as MemberRow[]}` (`MemberPivotModals.tsx:331`), documented
as “the current filtered-list / pivot result rows (`PivotResult.data`)`u201d (`MemberMailCompose.tsx:30-36`).
The members table does have a checkbox row selection (`MembersPage.tsx:191`), but nothing on the mail path
reads it. Consequences:

- **2.1 as the owner states it is a wiring gap, not a missing engine**: one selected row should mean one
  personalized mail — the per-row fan-out already does exactly that.
- The fix is small and frontend-side: pass the selected rows when a selection exists, else the filtered set,
  and name it in the confirm dialog (“1 mail → Jan Jansen” vs “200 mails → the current selection”).
- Intent 4 is **already its own dialog** and does not belong in the compose; the duplicate attachment toggle
  inside the compose should be retired once 4 is confirmed as the single CSV path.
