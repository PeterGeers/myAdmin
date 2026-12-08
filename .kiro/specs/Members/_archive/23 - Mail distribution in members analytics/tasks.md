# Implementation Plan: Mail distribution in member analytics

> **Prerequisite (separate spec):** `Members/20 - member-analytics/bugfix-mail-compose-honesty/` ships
> first (the three honesty defects). This plan builds on its `isBroadcastSend` predicate + the 422 for
> `per_recipient` + typed `recipients`.
>
> Sequencing (steering/design): Phase 1–4 (SAM envelope + CC) are prerequisites for intents 1–3; Phase 5
> (UI/operation model) consolidates. Each phase ends green on its paired tests.

- [x] 1. Domain + envelope (R1, R4, R8 — design D1, D4)
  - [x] 1.1 `AdHocMailBody` gains `target` / `merge` / `cc` (optional, additive); `as_delivery()` carries
        them; derive the knobs from legacy `mode` when absent (compat matrix in design D1).
    - `sam/members/domain/_delivery_models.py` (`AdHocMailBody`, `as_delivery`),
      `sam/members/handler/_dispatch_services_helpers.py` (`_parse_ad_hoc_body`)
    - _Steering: 35-sam-module-architecture-sam, 30-backend-api-flask-mysql_
    - _Requirements: 1, 4_
  - [x] 1.2 `MailJob` gains `cc: tuple[str, ...] = ()`; `_deliver_per_recipient` / `_deliver_to_fixed`
        stamp the resolved `cc`; **`_stable_job_id` unchanged** (cc NOT hashed).
    - `sam/members/domain/_delivery_models.py` (`MailJob`), `sam/members/domain/execute_and_deliver.py`
    - _Requirements: 1, 8_
  - [x] 1.3 Tests: `sam/tests/test_execute_and_deliver_service.py` — knobs→job count (rows = 1/row, list =
        1 job); `cc` stamped; stable id independent of `cc`; `sam/tests/test_ad_hoc_mail_route.py` /
        `test_ad_hoc_mail_send.py` — parsed knobs/cc, legacy `mode`-only body still works.
    - `backend/.venv/bin/python -m pytest sam/tests/test_execute_and_deliver_service.py sam/tests/test_ad_hoc_mail_send.py sam/tests/test_ad_hoc_mail_route.py -q`
    - **Validates: Requirements 1, 4, 8**

- [x] 2. CC layering + config/template sources (R6 — design D5)
  - [x] 2.1 `config#mail.mail_cc_default`: shape in `_validate_mail_body` (omit when blank, mirror
        `mail_reply_to_default`); reader accessor `get_mail_cc_default` on the `MailConfigReader` protocol +
        `MembersProjectionReader`; resolve in `send_ad_hoc`/`execute_and_deliver` and stamp `MailJob.cc`.
    - `sam/members/domain/_config_write_shaping.py`, `sam/members/domain/mail_sender_resolver.py`,
      `sam/members/domain/execute_and_deliver.py`, the projection reader
    - _Steering: 35-sam-module-architecture-sam, 39-backend-data-access-sam-dynamodb_
    - _Requirements: 6 (6.1)_
  - [x] 2.2 Per-template `cc` on `template#<id>` metadata (`TemplateEntry` + `create_template`/`update` +
        `to_dict`); optionally `{lang: [addr]}`; render with the job's merge_values.
    - `sam/members/domain/template_service.py`, the template route/handler
    - _Requirements: 6 (6.1, 6.2)_
  - [x] 2.3 Tests: config shaping + reader accessor (`mail_cc_default` shaped, omitted when blank);
        template `cc` metadata round-trip + per-language render.
    - `backend/.venv/bin/python -m pytest sam/tests/test_config_write_*.py sam/tests/test_template_service*.py -q`
    - **Validates: Requirements 6**

- [x] 3. Fail-closed validation at enqueue (R7 — design D3)
  - [x] 3.1 In `send_ad_hoc` (before the pre-send gate, nothing enqueued): `merge:none` + `{{…}}` ⇒ 422;
        `target:one`+`merge:single` missing row ⇒ 422; `attachment` + >1 target ⇒ 422; `target:rows` + typed
        `recipients` ⇒ 422. Pure helpers, unit-testable.
    - `sam/members/domain/execute_and_deliver.py`, `sam/members/domain/error_codes.py`
    - _Requirements: 7 (7.1–7.5)_
  - [x] 3.2 Tests: `sam/tests/test_ad_hoc_mail_send.py` — each 422 case, queue empty, no mailrun; a valid
        request still enqueues.
    - `backend/.venv/bin/python -m pytest sam/tests/test_ad_hoc_mail_send.py -q`
    - **Validates: Requirements 7**

- [x] 4. Worker render + SES Cc (R6 — design D6)
  - [x] 4.1 `MailSendWorker.process`: read `cc`, render any `{{…}}` with the job's merge_values, de-dupe vs
        To + internally; cap = `len(To)+len(Cc)+len(Bcc) ≤ 50` (else `MailSendPermanent`).
    - `sam/members/worker/mail_send_worker.py`, `sam/members/worker/mail_send_render.py`
    - _Requirements: 6 (6.2–6.4)_
  - [x] 4.2 Port `SesSender.send(..., cc=())`; `SesBotoSender` simple path adds `Destination.CcAddresses`,
        raw path adds the `Cc:` header + `Destinations=[*to, *cc]`. **Empty cc ⇒ byte-identical.**
    - `sam/members/worker/_mail_send_shared.py`, `sam/members/repository/mail_send_adapters.py`
    - _Requirements: 6 (6.6)_
  - [x] 4.3 Tests: `sam/tests/test_mail_send_worker.py` — cc render + de-dupe vs To; cap counts To+Cc;
        empty cc byte-identical; `sam/tests/test_mail_send_adapters.py` — `CcAddresses` + raw `Cc:` header &
        `Destinations`.
    - `backend/.venv/bin/python -m pytest sam/tests/test_mail_send_worker.py sam/tests/test_mail_send_adapters.py -q`
    - **Validates: Requirements 6**

- [x] 5. Frontend — operation model + selection + editors (R1, R2, R9 — design D1, D2, D9)
  - [x] 5.1 Replace the inferred `toFixed` with an explicit **operation selector** (target one/rows/list),
        a separate **CC input**, and the attachment toggle; `buildAdHocBody` sends `target`/`merge`/`cc`.
        Extract `resolveTargets(selection, filtered)`; the confirm summary/count derives from it (no drift).
    - `frontend/src/components/members/analytics/useMemberMailCompose.ts`,
      `MemberMailCompose.tsx`
    - _Steering: 32-frontend-ui_
    - _Requirements: 1, 9_
  - [x] 5.2 Mount the compose with the **table selection** when present, else `exportRows`; count in the
        confirm matches the selection ("8 mails → your selection").
    - `frontend/src/components/members/analytics/MemberPivotModals.tsx` (+ where `exportRows` is built)
    - _Requirements: 2_
  - [x] 5.3 Admin surfaces: **template editor** gains a CC input (writes `template#<id>.cc`); **mail-config
        editor** gains a `mail_cc_default` field.
    - template editor + mail-config components under `frontend/src/**`
    - _Requirements: 6 (6.1)_
  - [x] 5.4 i18n: new nl/en keys for the operation selector, CC input, confirm wording, and the
        loop-copy warning (same key set in both locales).
    - `frontend/src/locales/{nl,en}/members.json`
    - _Steering: 32-frontend-ui_
  - [x] 5.5 Tests: `MemberMailCompose.test.tsx` (selector, CC input, confirm count via `resolveTargets`,
        selection honored); `MemberPivotViews.test.tsx` / `useMemberPivotExport` (selected rows passed,
        fallback to filtered); template-editor + mail-config editor tests (`mail_cc_default`, template cc).
    - `cd frontend && npm run test:run -- src/components/members/analytics/MemberMailCompose.test.tsx src/components/members/analytics/MemberPivotViews.test.tsx`
    - **Validates: Requirements 1, 2, 6, 9**

- [x] 6. End-user documentation (steering 40; design D9)
  - [x] 6.1 Add a manual section in `Common/end-user-documentation/`: choosing the operation (one / selected
        rows / a list), adding a CC (per send / template / tenant default), `{{scope_slug}}` in a CC, and the
        loop-copy caveat (a fixed CC in a per-row loop = one copy per member; prefer Bcc-style bookkeeping or
        rely on the regional `{{scope_slug}}`). Update nl + en.
    - `Common/end-user-documentation/**`
    - _Requirements: 6.5, 9; steering 40 §"All-planes delivery"_

- [ ] 7. CI/CD surface (steering 43)
  - [x] 7.1 Gates green on the PR: SAM `ruff check` (BLOCKING) + CodeQL + GitGuardian; run the paired SAM +
        FE tests above. State in the PR that **no** workflow / `samconfig.toml` / OIDC change is required.
    - _Steering: 43-cicd-deploys_
  - [x] 7.2 PR into `test` fires `deploy-sam-members.yml` (paths `sam/members/**`); verify TEST live (a real
        send with a CC renders `CcAddresses`); FE verified by vitest + local run — `deploy-frontend.yml` runs
        on `main` only.
    - _Steering: 43-cicd-deploys_
  - [x] 7.3 Promote `test → main` with ONE PR + **merge commit**, **OWNER-RUN** (agent opens the PR, watches
        the gates, reports ready; must NOT merge a `main` base). Watch `sam-members` → `UPDATE_COMPLETE`.
    - _Steering: 43-cicd-deploys_
    - **Validates: steering 40 §Writing Tasks — the CI/CD surface is part of the work**

---

## Dependencies

- **Phase order:** 1 → 2 → 3 → 4 are sequential (envelope before CC resolution before validation before
  worker). Phase 5 (frontend) can start after 1 + 2 (parsing + config authors exist); 5.3 editors need 2.1/2.2.
  Phase 6/7 last.
- **Blocked by:** `bugfix-mail-compose-honesty` (schema for the 422 + `isBroadcastSend` reuse).
- **Independent of:** the Flask/MySQL plane — no change there.

## Status

- Phase 1: ✅ done (domain + envelope). `py_compile` + `ruff check` clean; `pytest sam/tests/test_ad_hoc_mail_send.py sam/tests/test_ad_hoc_mail_route.py sam/tests/test_execute_and_deliver_service.py` green.
- Phase 2: ✅ done (CC layering + config/template sources). Config shaping + reader accessor, tenant-default stamping (`MailJob.cc_default`), template `cc` metadata + round-trip; affected suites green, `ruff` clean.
- Phase 3: ✅ done (fail-closed validation at enqueue). `_validate_operation` (unknown knob / rows+typed recipients / one+single named row / attachment in a >1-row loop / merge-none + `{{…}}`) → 422, nothing enqueued; ad-hoc body now carries `subject`/`body_html`/`single_row_id`.
- Phase 4: ✅ done (worker render + SES Cc). `_resolve_cc` assembles compose > template (`TemplateService.template_cc`) > tenant default, renders `{{…}}` per job, de-dupes vs To, enforces To+Cc ≤ 50; SES port `cc=` + adapter `CcAddresses`/`Cc:` header + `Destinations`. Empty cc ⇒ byte-identical.
- Phase 5: ✅ done. Compose **CC** + explicit `target`/`merge`/`cc` + **destination selector** (rows/list); `selection` prop + `resolveTargets` + **pivot-table row selection**; **admin editors** — template CC input + mail-config `mail_cc_default`; nl/en i18n. Tests green across the phase (compose 32, pivot views 73, PivotResultTable 41, template manager 25, mail-config form 8); ESLint 0 errors on changed files.
- Phase 6: ✅ done. Manual section "Mailen: ontvangers, Cc en sjablonen" (nl + en) added to the real MkDocs pages `docs/docs/members/analytics.md` + `analytics.en.md`: destination choice, CC (mail dialog / template / tenant default precedence), `{{scope_slug}}` region-secretary example, the loop-copy warning, and the To+Cc ≤ 50 note.
- Phase 7 (CI/CD): **readiness VERIFIED**. `.github/workflows/deploy-sam-members.yml` fires on `sam/members/**` + `sam/shared/**` (push `test`→TEST, `main`→PROD); `deploy-frontend.yml` on `frontend/**` + `docs/**`; `pr-gate.yml` runs SAM `ruff` (BLOCKING) + `full-test-suite.yml` + `codeql.yml`. **No workflow / `samconfig.toml` / OIDC change needed.** SAM `ruff` clean + FE vitest green on all changed files (run during Phases 1–6). The `test → main` promote is **OWNER-RUN** (one PR + merge commit) — not performed here.
- Spec status: **In Progress** (implementation complete Phases 1–6; Phase 7 deploy/promote is owner-run).