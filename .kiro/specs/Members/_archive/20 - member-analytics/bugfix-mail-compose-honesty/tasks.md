# Implementation Plan: bugfix — mail compose honesty

- [ ] 1. Frontend copy + predicate (R1, R2)
  - [ ] 1.1 Extract `isBroadcastSend(externalCount, hasAttachment)`; use it in `buildAdHocBody` **and** the new
        pure summary builder; delete the `recipientEmails.length + externalEmails.length` sum.
    - `useMemberMailCompose.ts` (mode predicate + summary), `MemberMailCompose.tsx` (render the summary),
      `locales/{nl,en}/members.json` (two new keys, same key set)
    - _Steering: 32-frontend-ui, #specs-reference_
    - _Requirements: 1.1, 1.2, 1.3_
  - [ ] 1.2 Delete the false “BCC is the default (the backend BCCs every recipient)” claim at
        `MemberMailCompose.tsx:40`; grep `docs/` for the same sentence.
    - _Requirements: 2.1_
  - [ ] 1.3 Tests: `MemberMailCompose.test.tsx` — summary for 0 / N typed; asserts no member+external sum;
        asserts the body builder never emits `recipients` with `mode: per_recipient`.
    - `cd frontend && npm test -- --run src/components/members/analytics/MemberMailCompose.test.tsx`
    - **Validates: Requirements 1.1, 1.2, 1.3, 2.1**

- [ ] 2. SAM rejection of the ignored field (R3)
  - [ ] 2.1 `send_ad_hoc`: `per_recipient` + non-empty `recipients` → `AdHocMailInvalid` (422), before the
        pre-send gate; update the `AdHocMailBody.recipients` docstring.
    - _Steering: 35-sam-module-architecture-sam, 30-backend-api-flask-mysql_
    - _Requirements: 3.1, 3.2_
  - [ ] 2.2 Tests: `sam/tests/test_ad_hoc_mail_send.py` (422, queue empty, valid `to_fixed` unaffected);
        `sam/tests/test_ad_hoc_mail_route.py` (route maps to a caller-safe 4xx).
    - `backend/.venv/bin/python -m pytest sam/tests/test_ad_hoc_mail_send.py sam/tests/test_ad_hoc_mail_route.py -q`
    - **Validates: Requirements 3.1, 3.2**

- [ ] 3. CI/CD (steering 43)
  - [ ] 3.1 SAM `ruff` (BLOCKING) + CodeQL + GitGuardian green on the PR; no workflow/`samconfig.toml`/OIDC
        change expected — state that in the PR.
  - [ ] 3.2 PR into `test` (fires `deploy-sam-members.yml` for the SAM change); FE verified by vitest + a
        local run (`deploy-frontend.yml` only on `main`). Promote `test → main` with ONE PR + merge commit,
        **OWNER-RUN**.
    - _Steering: 43-cicd-deploys_
    - _Requirements: (CI/CD surface of steering 40 §Writing Tasks)_
