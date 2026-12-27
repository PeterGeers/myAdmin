# ADR 0012 — Pool A authentication is choice-based: passkey preferred, password transitional, email + code bootstrap/recovery, MFA off

- Status: Accepted
- Date: 2026-12-27
- Relates to: steering `21-identity.md` (two pools by audience; Pool A claim contract),
  `22-authentication.md` (verified-JWT-only — **unaffected**; ADR 0004 still governs every route). Originates
  from backlog issue **A2** (the persisted refresh token is a bearer secret) and **A4** (the "MFA/passkeys"
  item) in `.kiro/specs/myBacklog/_archive/session-hardening.md`; implemented by spec
  `.kiro/specs/Common/Cognito/_archive/cognito-token-hardening/` (D0.1–D0.7). **Supersedes-in-part** the MFA decision
  (Decision 1.1) of `.kiro/specs/Common/Cognito/PassKey/passkey-implementation.md` — MFA stays `OFF`, but the
  posture is now stated on the record and extended.

## Context

The SPA keeps a Cognito **refresh token** in `localStorage` (`frontend/src/index.tsx:11`) valid for **30 days**
with **no second factor** (`infrastructure/cognito.tf:212-214` — refresh 30 d / access-id 60 min; `:184` public
client, no secret; `:122` `mfa_configuration = "OFF"`). Anyone who can read that token mints fresh tokens.

The repo already runs **two first factors** on Pool A: **passkey** (`frontend/src/pages/Login.tsx:406-454`;
`authService.ts:66-88`) and **password** (`authService.ts:101-110`). `mfa_configuration = "OFF"` was a
**deliberate** choice to keep passkeys working (PassKey Decision 1.1): Cognito cannot apply MFA per auth method,
and `OPTIONAL`/`ON` blocks the `USER_AUTH`/`WEB_AUTHN` flow.

The 2026-12-27 review reframed the issue as **scope drift**: "MFA" was never the requirement. MFA strengthens a
*lone password*; a **passkey is already multi-factor** (device possession + biometric). The actual requirement
is **"do not ship a lone single-factor login"** — satisfied by the passkey, not by the password. The pool also
moved Plus → **Essentials** (`.kiro/specs/BUGS solved/20260403 Cognito essential versus pro/issue.md`), which
still supports passkeys and email OTP; **Plus adds risk-based threat protection only**.

## Decision

**Pool A uses Cognito choice-based sign-in; no pool MFA.**

1. **Choice-based `USER_AUTH`** (`cognito.tf`; Amplify 6.16): **passkey preferred**, **password a transitional
   fallback**. Both are offered; no per-device branching.
2. **MFA stays `OFF`** (`cognito.tf:122`). The **passkey is the second factor**. No TOTP.
3. **Email + code = bootstrap & recovery**, via **native Cognito `EMAIL_OTP`** (`SignInPolicy.AllowedFirstAuthFactors`
   at `cognito.tf:315`, CLI post-apply; Amplify `passwordless` block; `preferredChallenge:'EMAIL_OTP'` →
   `CONFIRM_SIGN_IN_WITH_EMAIL_CODE`). On acceptance, the app **immediately offers passkey creation**
   (`registerPasskey()`). The **custom SES code flow** is retained for **admin-initiated resets** only.
   (Email/SMS OTP is a **restricted** authenticator — NIST SP 800-63B — hence bootstrap/recovery, not routine login.)
4. **Borrowed device:** sign in with the user's **passkey on their phone** via the browser's **cross-device
   (hybrid/QR)** flow (Google *Passkeys use cases* — phishing-resistant, no credential left behind). **Never
   enrol a passkey on a device the user does not own**; enrolment stays opt-in in Settings.
5. **Shared-device session hardening:** an opt-in **shared-device mode** (`sessionStorage`/no persistence; dies
   on tab close) and **`Clear-Site-Data: "cache","cookies","storage"`** on logout (OWASP *Session Management*).
6. **Refresh token lifetime = 1 day** (`cognito.tf:212-214`), transition by **natural expiry** (newly issued
   tokens only; no forced global sign-out).
7. **Tier: keep Essentials.** Move to **Plus** later only if risk-based threat protection is wanted (never
   required for any factor above).
8. **Account creation & access scoping are OUT OF SCOPE here** — owned by the tenant onboarding/provisioning
   flow (`Common/onboarding/…`; per-tenant apps in `tenant_modules`, managed by `sysadmin_tenants.py:497/573`).
   This decision assumes accounts exist.

## Amendment (2026-12-27) — retire the password now; email+code is the fallback

**Decision 1 is revised the same day.** The original Decision 1 kept the password as a *transitional fallback*
until passkey adoption completed. That adoption gate is **removed**: sign-in is **passkey (primary) + email +
code** (native `EMAIL_OTP`), and the **password is removed** (spec task 2.7) once the email-code flow
(Phase 5) ships — **no "adoption complete" gate**. Email + code **replaces the password as the fallback** (for a
device without a passkey) and remains the recovery path.

**Dependencies flagged (not decided here):** (a) **email-code deliverability becomes the lock-out risk** once
there is no password fallback — the sender (Cognito default / SES) and resend path must be reliable; (b) the
admin-created **temp-password / invitation** flow (`tenant_provisioning_admin_user.py`) becomes vestigial — the
**onboarding** spec must switch the new-user bootstrap to the email-code path.

## Rejected

- **`mfa_configuration = ON/OPTIONAL`** — blocks `USER_AUTH`/passkeys; regresses a shipped capability.
- **TOTP for password users only** (conditional) — needs custom Lambda triggers with limited control over the
  WebAuthn flow; brittle and touches the PreTokenGen/identity accounts.
- **Email code as a *second step* after password** — that is email **MFA**, which hits the same pool-MFA wall.
- **Passwordless email OTP as the *primary* factor** — drops the phishing-resistant passkey and leans on a
  NIST-*restricted* factor.

## Rationale

- The industry model is **factors-as-a-choice, not a decision tree** (AWS *Manage authentication methods*:
  `PASSWORD` / `EMAIL_OTP` / `SMS_OTP` / `WEB_AUTHN`). A passkey satisfies "2FA" by itself.
- For mixed populations, **passkey autofill** (conditional mediation; `autocomplete="username webauthn"` +
  `navigator.credentials.get({mediation:'conditional'})` — passkeys.dev) offers password **and** passkey in one
  form.
- **Plus ≠ MFA.** MFA / email-OTP / passkeys are on Essentials; Plus buys compromised-credential and malicious
  sign-in detection. So "more security later" is a **tier** decision, not a factor one.
- A **1-day refresh** bounds a stolen token without interrupting a workday (the reason the shipped idle logout
  uses a 60-min *idle* threshold, not a 60-min refresh — `Common/_archive/app-session-idle/`).

## Consequences

- **PassKey spec Decision 1.1 is superseded-in-part** (cross-linked, not rewritten). MFA remains `OFF`.
- **Steering `21-identity.md` is updated** (Pool A tier = Essentials; choice-based factor policy, this ADR).
  `22-authentication.md` needs **no change** — token *verification* is unaffected (ADR 0004 stands).
- The **spec** `.kiro/specs/Common/Cognito/_archive/cognito-token-hardening/` carries the implementation (Terraform,
  login/enrolment UX, email-OTP bootstrap, borrowed/shared-device) with its CI/CD and promote tasks.
- **Account creation/scoping is owned elsewhere** (onboarding/provisioning + `tenant_modules`); this ADR neither
  defines nor constrains it.
- **Verification remains** (not decisions): the **browser matrix** for cross-device hybrid (Chromium/Safari
  supported; password fallback elsewhere).
- ADR 0004 (verified-JWT-only) is **unchanged**; this ADR changes *how users obtain a token*, not how a token is
  verified.

## Related

- Specs: `.kiro/specs/Common/Cognito/_archive/cognito-token-hardening/` (this decision's implementation);
  `.kiro/specs/Common/Cognito/PassKey/` (superseded-in-part); `.kiro/specs/Common/_archive/app-session-idle/`
  (the idle control that is *not* a substitute); `.kiro/specs/myBacklog/_archive/session-hardening.md` (§B.1, A2/A4).
- Steering: `21-identity.md` (pools + Pool A claims), `22-authentication.md` (surfaces/exceptions),
  `40-spec-workflow.md` (governance DoD), `43-cicd-deploys.md` (deploy path).
- External: AWS *Manage authentication methods in AWS SDKs*; Google *Passkeys use cases*; passkeys.dev
  *Bootstrapping*; NIST SP 800-63B §3.2.9 (out-of-band authenticators, restricted); OWASP *Session Management*.
