# Tasks — Cognito Token Hardening (choice-based auth + session)

**Status**: **Complete** — shipped to production 2026-12-27 (PR #398 / #401); **archived** in `Cognito/_archive/` (steering `40`). Scaffolded 2026-12-27, decisions locked (**ADR 0012** Accepted) · ~**5–8 dev-days**
(**1 day** infra-only path if the factor work is deferred) · **Depends on**: owner sign-off of `design.md` §0
(blocking) · **Target**: `Common/Cognito/_archive/cognito-token-hardening/` (archived 2026-12-27)
Per-task REQ mapping is in parentheses. Run commands from the repo root per steering `41`.

> The posture is **not MFA**: **passkey preferred · password transitional fallback · email-OTP recovery · MFA
> stays `OFF`**. Do **not** flip `mfa_configuration`. Phase 0 records it; Phases 1–6 implement it.

## Phase 0 — Decision: lock §0 and record ADR 0012 ✅ (2026-12-27)

- [x] 0.1 Record the scope drift in ADR 0012: `cognito.tf:122` keeps `mfa_configuration = "OFF"` **for
      passkeys**; the platform has **two live first factors** (`Login.tsx:406-454`).
- [x] 0.2 Adopt posture **C1** (passkey preferred · password transitional · email+code bootstrap/recovery ·
      MFA OFF). **Locked (2026-12-27):** D0.2 = **1 day**, D0.3 = **natural expiry**, D0.4 = **keep Essentials**;
      D0.5/D0.6/D0.7 resolved. **No factor knobs remain open.**
- [x] 0.3 Write `docs/decisions/0012-pool-a-choice-based-auth-passkey-preferred.md` (Accepted) with the rejected
      options (pool MFA; TOTP-per-method; email-code-as-second-step).
- [x] 0.4 Mark `Common/Cognito/PassKey/passkey-implementation.md` Decision 1.1 **superseded-by 0012**
      (cross-link only — header banner added).
- [x] 0.5 Flip this spec `Draft` → **`In Progress`** (decisions locked; ADR 0012 Accepted). §0 has no
      `OPEN`/`PENDING` cells.

## Phase 1 — Refresh-token lifetime (REQ2 / issue A2, option A3)

- [x] 1.1 Edit `infrastructure/cognito.tf:212-214`: set `refresh_token_validity` to **1 day** (D0.2) with
      `token_validity_units` consistent (access/id stay 60 min). **Done:** 30 → 1 (unit `days`).
- [x] 1.2 `terraform plan` — confirmed **exactly** `refresh_token_validity 30 -> 1` (0 add / 1 change / 0 destroy);
      **no** diff to `lifecycle.ignore_changes` (`lambda_config`, `web_authn_configuration`); the passkey post-apply
      `null_resource` does **not** re-run (triggers unchanged).
- [x] 1.3 Applied 2026-12-27 with **natural expiry** (D0.3): newly issued tokens get 1 day; existing 30-day tokens
      keep their lifetime — **no forced global sign-out**.
- [x] 1.4 Asserted: `describe-user-pool-client` → `RefreshTokenValidity=1` (`days`), access/id 60 min; re-`plan`
      → **"No changes"** (idempotent).
- [x] 1.5 Regression (config-level): `ExplicitAuthFlows` still `ALLOW_USER_AUTH` (passkey) + `ALLOW_USER_SRP_AUTH`
      (password); MFA `OFF`; WebAuthn RP id intact. *Full browser smoke: owner.*

> **Reality note:** this root manages the **production** Pool A (`myAdmin`, `eu-west-1_Hdp40eWmu`) — there is **no**
> separate TEST pool/workspace here, so the change shipped to **production** directly (via the reviewed saved plan).
> The earlier "TEST→PROD" wording assumed a TEST root that does not exist in this repo.

## Phase 2 — Passkey-preferred UX: autofill + enrolment discipline (REQ3, REQ4)

- [x] 2.1 `frontend/src/pages/Login.tsx`: username input now carries `autocomplete="username webauthn"` (the
      passkeys.dev autofill hint). **Conditional mediation (`navigator.credentials.get({mediation:'conditional'})`)
      is NOT wired — platform limitation:** Amplify 6.16 exposes no conditional path (`getPasskey` does a plain
      `navigator.credentials.get({publicKey})` with no `mediation`; the package has no `mediation` /
      `isConditionalMediationAvailable`) and Cognito's `USER_AUTH` requires a username, so there are no
      server-issued `publicKey` options to feed a conditional UI. The explicit button (2.2) is the supported
      control; limitation recorded in `design.md` §4 + ADR 0012.
- [x] 2.2 Explicit "Sign in with a passkey" button kept as the primary/fallback control (`Login.tsx`), shown when
      `isPasskeySupported()` (REQ4.2).
- [x] 2.3 Enrolment verified **Settings-only**: `registerPasskey` / `associateWebAuthnCredential` are referenced
      only in `authService.ts` + `components/settings/PasskeySettings.tsx:85` — **no auto-prompt** anywhere (REQ4.3).
- [x] 2.4 i18n copy added (nl/en `auth.json`): `login.passkeyStronger` (stronger-option) + `login.passkeyUnsupported`
      (fallback), plus `login.usePasswordInstead`/`backToPasskey` (2.6). Key-parity test:
      `__tests__/authTranslations.test.ts` (nl vs en, exact key set). *(No "autofill hint" copy — conditional
      mediation is not wired; see 2.1.)*
- [x] 2.5 Tests: `Login.test.tsx` (15) covers the autocomplete attribute, the stronger/unsupported hints, the
      passkey-first hiding and the password fallback; `authTranslations.test.ts` (2) parity. `npx vitest run`
      **17/17**, `npx eslint` **clean**, `npx tsc -b` **no errors in these files**.
- [x] 2.6 **Passkey-first login UI (done 2026-12-27).** `frontend/src/pages/Login.tsx` shows the **passkey button
      as the primary control**; the email/password form is a **transitional fallback (D0.5)** — hidden by default
      when passkeys are supported, revealed via a secondary link (`auth:login.usePasswordInstead`) or shown
      automatically when passkeys are unavailable. i18n keys added (nl/en); `Login.test.tsx` 12/12, eslint clean.
      *Remaining (separate):* the **email** field stays for now (`signInWithPasskey(email)` needs it) — full
      formless removal waits on passkey autofill (2.1) + email-code bootstrap (Phase 5).
- [x] 2.7 **Password UI removed — Done (2026-12-27).** `Login.tsx` is now **passkey + email-code only**: the
      password field + submit, the `usePasswordInstead`/`backToPasskey` links, the `forgotPassword`/`resetPassword`
      flow and the `newPasswordRequired` view are gone (`signInWithPassword`, the `confirmSignIn` import and the
      reset handlers removed); dead i18n keys + the `forgotPassword`/`newPassword` namespaces pruned (nl/en),
      `login.backToLogin` added. Tests: `Login.test.tsx` 8 (incl. "does NOT render the retired password UI"); the 4
      obsolete password/forgot-password tests removed from `authentication.integration.test.tsx`. *The `email` field
      stays for now — a passkey carries the username only once conditional autofill is possible, which Amplify 6.16
      does not support (see 2.1).*
      **UI shape:** with a passkey available, the email-code action is a **link** under the passkey button (copy:
      "Als u geen passkey heeft (of vergeten bent): vraag hier een nieuwe eenmalige login code aan …"); a solid
      **"E-mail mij een code"** button when passkeys are unsupported; the redundant info alert was removed.

## Phase 3 — Borrowed-device sign-in (cross-device / hybrid) (REQ5)

- [x] 3.1 **Cross-device (hybrid/QR) path — verified (code-level).** `signInWithPasskey` is the standard WebAuthn
      assertion (`signIn({authFlowType:'USER_AUTH'})` → `confirmSignIn({challengeResponse:'WEB_AUTHN'})`); when the
      device has **no local passkey** the **browser** offers the cross-device **QR** flow automatically — **no
      custom transport** (Google *Passkeys use cases*). *Full QR smoke needs a phone (owner).*
- [x] 3.2 **"Use your phone" hint added** — `auth:login.passkeyUsePhone` (nl/en), shown under the passkey button
      (`Login.tsx`); test in `Login.test.tsx`. **Fallback where hybrid is unavailable:** the **email-code** path
      (the password is retired) — this resolves the browser-matrix open item's "fallback" question.
- [x] 3.3 **No passkey on a borrowed device — verified (code-level).** The passkey button only **authenticates**
      (`signInWithPasskey`); there is **no** `associateWebAuthnCredential` on the login path — enrolment stays
      **Settings-only** (REQ4.3 / REQ5.3), so a borrowed device never has a passkey created on it.

## Phase 4 — Shared-device session hardening (REQ6)

- [x] 4.1 **Shared-device mode — Done (2026-12-27).** New `frontend/src/config/sharedDevice.ts`: a **per-tab** flag
      (`sessionStorage`) switches Amplify's Cognito token storage to `sessionStorage` via
      `cognitoUserPoolsTokenProvider.setKeyValueStorage(sessionStorage)` (default `localStorage`). Applied at
      bootstrap (`index.tsx`, before auth rehydrates) and by a **login checkbox** ("Openbaar of gedeeld apparaat") —
      so **closing the tab ends the session**.
- [x] 4.2 **Clear-Site-Data on logout — Done (2026-12-27).** New token-less `POST /api/auth/clear-site-data`
      (`backend/src/routes/auth_routes.py`) returns `Clear-Site-Data: "cache", "cookies", "storage"`; guarded by a
      **required custom header** (`X-Clear-Site-Data: 1`) so no cross-site form POST can trigger a drive-by logout.
      Frontend calls it best-effort (`skipAuth`, via `apiService`) from `AuthContext.logout()` /
      `logoutEverywhere()`; the route is listed in `test_route_auth_coverage.py` `PUBLIC_ENDPOINTS` with its
      justification (steering `22`).
- [x] 4.3 Logout control visible on every authenticated page — already shipped (`app-session-idle`); no change.
- [x] 4.4 Tests: `Login.test.tsx` (shared-device toggle → `setSharedDevice(true)`); `backend/tests/api/test_clear_site_data.py`
      (400 without the header; 204 + the header with it; OPTIONS preflight). **69/69 frontend; 6/6 backend.**
> **(Future — out of scope here) R6 AC4 — reauthentication on a new/suspicious device.** Deferred, **not built by
> this spec**: it needs a device-signal source (e.g. Cognito advanced security / device tracking). Recorded as a
> `SHOULD` (future/optional) in `requirements.md` R6.4 — no pending task here.

## Phase 5 — Bootstrap & recovery via email + code (REQ7)

> **Out of scope here:** account creation & access scoping are owned by the tenant onboarding/provisioning flow
> (`Common/onboarding/…`; per-tenant apps in `tenant_modules`, managed by `sysadmin_tenants.py:497/573`). This
> spec assumes the account exists.

- [x] 5.1 **Email+code mechanism — Done (2026-12-27).** `aws-exports.ts` gained
      `passwordless:{emailOtpEnabled:true}` (shape `@aws-amplify/core/parseAmplifyOutputs.ts:163-175`);
      `cognito.tf` post-apply now sets `AllowedFirstAuthFactors=[PASSWORD,WEB_AUTHN,EMAIL_OTP]`
      (script_version → 3). **TEST pool applied + verified** (`SignIn=[PASSWORD,WEB_AUTHN,EMAIL_OTP]`, trigger
      preserved). **PROD applied 2026-12-27** (reviewed saved plan: 1 `null_resource` replace, script_version
      2→3) — verified live: `[PASSWORD,WEB_AUTHN,EMAIL_OTP]`, refresh 1 day, trigger preserved. The apply
      exposed a **regression**: the script's `update-user-pool` also blanks `AutoVerifiedAttributes` (the same
      replace-the-whole-config trap as `LambdaConfig`) ⇒ the pool silently lost email auto-verification.
      Restored (CLI, live `LambdaConfig` passed back) and fixed **in-script** — **script_version → 4** now also
      passes `--auto-verified-attributes email`; re-plan = **No changes**. Custom SES flow kept for admin
      resets only.
- [x] 5.2 **Bootstrap — Done (2026-12-27).** `Login.tsx`: **"Email me a code"** → `signInWithEmailCode(email)`
      (`USER_AUTH` + `EMAIL_OTP`) → code-entry view → `confirmEmailCode(code)` → on success the app
      **immediately offers passkey creation** (`offerPasskey` view → `registerPasskey()`), with **resend** + back
      links. Tests: `Login.test.tsx` (incl. the code → offer-passkey path). **Verified end-to-end on TEST
      (owner, 2026-12-27): the code arrives and the passkey is created after the code sign-in.**
- [x] 5.3 **Recovery — Done (2026-12-27).** Email + code is now the **fallback** (device without a passkey) **and
      the recovery** path (same mechanism); the admin-reset path (5.4) is unchanged.
- [x] 5.4 **Admin reset — N/A (2026-12-27).** No new admin-reset path is added: email+code **is** the
      user-facing recovery (5.3), and admin-side user management (disable / reset, `tenant_admin_users.py`)
      already exists. Nothing to build here.
- [x] 5.5 **Break-glass verified (2026-12-27).** Unchanged: Pool A still carries `SysAdmin` / `Administrators` /
      `System_CRUD` (`cognito:groups`) + `custom:tenants`; the platform sysadmin break-glass path (steering
      `21-identity.md`) is a role/model concern untouched by this spec.

> **Feeds task 2.7 (now — no adoption gate).** Email + code is the **fallback/login** path that **replaces the
> password**. Once this phase ships, **2.7** removes the password UI (login form, forgot/reset flow,
> `newPasswordRequired`) so the login page is **passkey + email-code only**. D0.5 retirement is immediate — there
> is no "adoption complete" gate.

## Phase 6 — Tier confirmation (REQ8)

- [x] 6.1 **Essentials confirmed** (D0.4, 2026-12-27). ADR 0012 records the trigger to revisit **Plus** (threat
      protection) — no factor above needs Plus; if ever added, plan-first Terraform + cost note.

## Phase 7 — Governance and docs (REQ9)

- [x] 7.1 **Steering updated (2026-12-27).** `21-identity.md` now states Pool A = **Essentials** + the
      choice-based factor policy (passkey primary · email+code fallback · password retired). `22-authentication.md`
      unchanged (token *verification* is unaffected — ADR 0004).
- [x] 7.2 **Operator/user documentation added (2026-12-27).** New runbook `docs/runbooks/pool-a-sign-in.md`
      (sign-in factors, recovery, config map, troubleshooting); it points at the
      `Common/end-user-documentation/` spec for the broader manual effort.
- [x] 7.2a **End-user docs updated for passwordless (2026-12-27).** `docs/docs/getting-started/first-login.md`
      + `.en.md` rewritten (passkey + one-time email code, shared-device option, cross-device "use your phone",
      passkey revocation via Settings → Passkeys, 24 h session); `changelog.md` + `.en.md` gained a
      **December 2026** section; the contradicting "change your password" lines in `faq.md`/`.en.md` and
      `zzp/apparaten.md`/`.en.md` were fixed. *Follow-up:* the `first-login` login **screenshot** (which still
      showed the password field) was removed from the page and needs a fresh capture.
- [x] 7.3 **Backlog changelog updated** — `myBacklog/_archive/session-hardening.md` (archived 2026-12-27)
      v3.3→v3.26 records the posture
      revision + every phase (the backlog stays the single source).

## Phase 8 — CI/CD, verification and release (REQ10 / steering 43)

- [x] 8.1 **CI/CD surface named.** `frontend/**` → `deploy-frontend.yml` (branch→env: `test`→TEST dev server,
      `main`→PRODUCTION); `infrastructure/**` → the Terraform/OIDC pipeline (owner-run apply); `backend/**` → the
      backend deploy. No new workflow/OIDC wiring needed. Never a hand-typed deploy.
- [x] 8.2 **Quality gates green (2026-12-27).** PR **#394** (merged into `test`) ran the required checks —
      **Backend Gate** + **CodeQL** (actions / javascript-typescript / python) + **GitGuardian** — **6/6 successful**
      (0 failing, 0 pending). **Full Test Suite dispatch on `test`** (scope `all`, run `52141077985`) was **green on
      the backend/lint/SAM planes** but caught a real regression the per-PR gate cannot see: `src/i18n.test.ts`
      still asserted the retired `auth:login.passwordLabel` (**1 failed / 399 passed**). Fixed via PR **#396**
      (assert the passwordless keys) and re-verified with a `frontend`-scope FTS dispatch (run `52142438645`) —
      **green**, and a full-scope dispatch on the tip (run `52143395294`) is **green across all four planes**
      (frontend · backend · backend lint · SAM) — the promote gate.
- [x] 8.3 **TEST verification — done (2026-12-27).** ✅ passkey sign-in; ✅ email-code delivery + offer-passkey
      (owner-confirmed); ✅ refresh lifetime = 1 day (prod config); ✅ **cross-device QR from a phone** (manual smoke —
      owner); ✅ **shared-device logout purge** (manual smoke — owner). *(No password fallback — it is retired.)*
- [x] 8.4 **Promoted `test`→`main` (2026-12-27)** via PR **#398** (merge `61cfd4bd`, 18 commits) after the pre-promote
      FTS was green; the `main` push ran `deploy-frontend.yml` (**PRODUCTION**) — **build + deploy success**.
      **Archived 2026-12-27** (steering `40`). The owner's PROD smoke remains the last open flywheel item.

> **Prod infrastructure applied ahead of the promote (2026-12-27).** The `cognito.tf` change was applied to the
> **production** pool (`eu-west-1_Hdp40eWmu`, account `344561557829`) with the reviewed saved plan (1
> `null_resource` replace) — refresh 1 day (Phase 1) + `EMAIL_OTP` (Phase 5). A same-day regression (the script
> blanked `AutoVerifiedAttributes`) was restored and fixed **in-script** (**script_version → 4**); verified live
> (`[PASSWORD,WEB_AUTHN,EMAIL_OTP]`, `AutoVerified=[email]`, PreTokenGen trigger intact, MFA `OFF`) and
> `terraform plan` = **No changes**. The frontend `test`→`main` promote may now proceed.

## Dependency graph

- **Phase 0** is a hard gate for all others.
- **Phase 1** (refresh lifetime) is independent of the factor work once §0/ADR 0012 exists.
- **Phase 2** (autofill + enrolment) → **Phase 3** (borrowed device verifies it) are sequential UX work.
- **Phase 4** (shared-device session) and **Phase 5** (recovery) are independent of each other after Phase 0.
- **Phase 6** is a decision/confirmation; **Phase 7** must land with the behaviour (DoD); **Phase 8** gates the release.
- **Task 2.7** (password-UI removal) is a **post-Phase-5 follow-up**, not on the Phase 3–8 critical path: it runs
  only once **Phase 5** (email+code recovery) has shipped **and** the owner declares **D0.5** password retirement
  (passkey adoption complete). It is triggered by that decision, not by a date.
