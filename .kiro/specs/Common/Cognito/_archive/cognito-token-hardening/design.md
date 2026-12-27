# Design — Cognito Token Hardening (choice-based auth + session)

**Status**: **Complete** (shipped to production 2026-12-27; archived) · **Implements**: `requirements.md` R1–R10 · **Area**: `Common/Cognito/`
· **Phase 0 decided (§0) — recorded in ADR 0012** (`docs/decisions/0012-pool-a-choice-based-auth-passkey-preferred.md`)
· **Source**: `.kiro/specs/myBacklog/_archive/session-hardening.md` (A2/A4, §B.1, §B.4) + the 2026-12-27 scope-drift review.

## 0. Decisions (Phase 0)

> The 2026-12-27 review replaced the original "MFA vs passkey tree" (P1–P4) with **one posture**; all factor
> knobs are resolved and recorded in **ADR 0012**
> (`docs/decisions/0012-pool-a-choice-based-auth-passkey-preferred.md`). D0.6 is an out-of-scope marker.

| ID | Decision | Recommendation (chosen) | Open? |
| --- | --- | --- | --- |
| **D0.1** | **Factor posture** | **C1 — choice-based `USER_AUTH`**: passkey **primary**, **email + code** fallback/bootstrap, **password retired** (task 2.7), accounts pre-provisioned (creation/scoping **out of scope**), `mfa_configuration` stays **OFF**. | accepted 2026-12-27 (ADR 0012; amended) |
| **D0.2** | **Refresh lifetime** | **RESOLVED — 1 day** (12 h too aggressive for a workday; 7 d too loose). | resolved 2026-12-27 |
| **D0.3** | **Transition at cutover** | **RESOLVED — natural expiry** (new tokens only; no forced global sign-out). | resolved 2026-12-27 |
| **D0.4** | **Pool A tier** | **RESOLVED — keep Essentials** now; Plus later only for threat protection (never required for the factors). | resolved 2026-12-27 |
| **D0.5** | **Password retirement** | **RESOLVED — password retired (2026-12-27), no adoption gate.** Sign-in = **passkey (primary)** + **email + code** (the fallback/bootstrap for a device with no passkey) → on code acceptance, **immediately offer passkey creation**. Email+code *is* the fallback; **Phase 5 shipped and task 2.7 removed the password UI** (`Login.tsx` is passkey + email-code only). | resolved / shipped 2026-12-27 |
| **D0.6** | **Self-service scope** | **OUT OF SCOPE** — account creation & access scoping are owned by the tenant onboarding/provisioning flow (`Common/onboarding/…`; per-tenant apps in `tenant_modules`, managed by `sysadmin_tenants.py:497/573`). This spec only assumes the account exists. | moved out 2026-12-27 |
| **D0.7** | **Email+code mechanism** | **RESOLVED** — **native Cognito `EMAIL_OTP`** for **bootstrap**; the **custom SES flow is kept for admin-initiated resets** only. | resolved 2026-12-27 |

**Rejected:** `mfa_configuration = ON/OPTIONAL` (breaks `USER_AUTH`/passkeys — R1.3); TOTP-per-method (needs
custom triggers with limited control over WebAuthn — PassKey spec option 3); an email-code *second step* after
password (that is email **MFA**, which hits the same pool-MFA wall).

## 1. Context and constraints (verified 2026-12-27)

- **The credential.** Amplify 6.16 stores the refresh token in default `localStorage` (`frontend/src/index.tsx:11`).
  `infrastructure/cognito.tf:212-214`: refresh **30 d**, access/id **60 min**; `:184` public client (no secret);
  `:122` `mfa_configuration = "OFF"`; no `device_configuration` block.
- **Idle logout does not bind it** — the shipped spec says the idle control "does **not** revoke an
  already-exfiltrated refresh token … and adds no second factor" (`_archive/app-session-idle/requirements.md:16-19`).
- **Two first factors are already live.** `frontend/src/pages/Login.tsx:406-454` renders an email/password form
  **and** a "Sign in with passkey" button; `authService.ts:66-88` (`signInWithPasskey`, `USER_AUTH`+`WEB_AUTHN`)
  and `:101-110` (`signInWithPassword`, `USER_SRP_AUTH`). Passkey enrolment already exists:
  `registerPasskey()`/`associateWebAuthnCredential()` (`authService.ts:509-513`) + a `PasskeySettings` component.
- **MFA was disabled *for* passkeys** (`cognito.tf:120-121`, PassKey Decision 1.1). Cognito has no per-method
  MFA; `OPTIONAL`/`ON` blocks `USER_AUTH` (`PassKey/passkey-implementation.md:30-45`).
- **Tier.** Steering `21-identity.md:22-23` says Pool A = Plus with threat protection; the pool was moved to
  **Essentials** (`BUGS solved/20260403 Cognito essential versus pro/issue.md:12-23`). Essentials supports
  passkeys, **email MFA** and **passwordless OTP**; Plus adds **risk-based** protection only.
- **The planes.** Terraform (`infrastructure/`), frontend (`Login.tsx`, `AuthContext.tsx`, `authService.ts`,
  `locales/{nl,en}`), backend admin only if a recovery action needs it, docs/steering, CI/CD.
- **Accounts are pre-provisioned (out of scope).** Account creation + access scoping belong to the tenant
  onboarding/provisioning flow (`Common/onboarding/create_new_tenant`, `onboarding-initial-admin-user`;
  `tenant_provisioning_service.py`; per-tenant apps in `tenant_modules`, managed by `sysadmin_tenants.py:497/573`).
  This spec needs the account to **exist** — nothing more (R7.1).

## 2. Why choice-based auth (not MFA) — the industry-standard model

The problem is common, and the industry **collapses the decision tree** by offering factors as a *choice*, not
branching per device. Sources: AWS *Manage authentication methods* (choice-based `USER_AUTH`), Google *Passkeys
use cases*, passkeys.dev *Bootstrapping*, NIST SP 800-63B, OWASP *Session Management*.

| # | Principle | Source |
| --- | --- | --- |
| 2.1 | Offer **first factors as a choice** — `PASSWORD`, `EMAIL_OTP`, `SMS_OTP`, `WEB_AUTHN` — the app asks which are available and shows them; no device-detection. | AWS |
| 2.2 | **Passkey preferred**; it is *already* multi-factor (possession + biometric), so it satisfies "2FA" without MFA. | Google/passkeys.dev |
| 2.3 | **Don't force a second step** for password users while passkeys exist — pool MFA would break `USER_AUTH`. Keep MFA **OFF**. | Cognito constraint (PassKey §) |
| 2.4 | Mixed populations (password **and** passkey users) → use **passkey autofill** (`autocomplete="username webauthn"` + `get({mediation:'conditional'})`) in one form rather than two buttons. | Google/passkeys.dev |
| 2.5 | **Borrowed device** → sign in with the **passkey on your phone** via the browser's **cross-device (QR)** flow; **never** enrol a passkey on a device you don't own. | Google |
| 2.6 | **Email/SMS OTP is *restricted*** (NIST) → use for **bootstrap + recovery**, not routine login. | NIST 800-63B |
| 2.7 | **Leave no trace** on a shared device: `sessionStorage`/no-persistence + `Clear-Site-Data` on logout + visible logout + (optional) reauth on a new device. | OWASP |
| 2.8 | Need **more** for a sensitive action? **Step-up** (`TARGET_ACR_VALUES` + `ACCESS_TOKEN`), not a login-time tree. | AWS (Essentials/Plus) |

**The resulting posture (D0.1):**
> *Sign-in is **passkey (primary)** + **email + code** (the fallback/bootstrap for a device without a passkey);
> on code acceptance the user is **offered a passkey**. The **password is retired** (task 2.7). **No MFA**
> (`mfa_configuration` stays `OFF`); **Plus** is a later, optional upgrade for **threat protection**.*

This is what a small, privileged workforce/admin app should do; it needs **no per-device branching**.

## 3. Architecture by plane

| Plane | Artefact | Change |
| --- | --- | --- |
| **Infrastructure** | `infrastructure/cognito.tf` | `refresh_token_validity` (:212-214) → D0.2. Add `EMAIL_OTP` to `SignInPolicy.AllowedFirstAuthFactors` (:315, CLI post-apply) **only** for recovery (R7). Keep `mfa_configuration = "OFF"`. `advanced_security_mode`/Plus only if D0.4 changes. Plan-first, TEST→PROD. |
| **Frontend** | `frontend/src/pages/Login.tsx`, `AuthContext.tsx`, `authService.ts`, `locales/{nl,en}/auth.json` | passkey **autofill** (conditional mediation) + "use your phone" hint (R4/R5); email-OTP recovery view (R7); shared-device mode + storage choice (R6). No change to the passkey helpers. |
| **Backend (admin)** | `backend/src/` admin/tenant-admin routes | only if R7's admin-reset path needs an action. No change to the JWT-verification hot path (steering `22`). |
| **Docs / governance** | `docs/decisions/0012-*.md`, `PassKey/passkey-implementation.md`, steering `21`/`22`, `myBacklog/_archive/session-hardening.md` | always (R9). |
| **CI/CD** | Terraform through the OIDC pipeline; promote `test`→`main` | always (R10). |

## 4. Contracts

- **Email + code — DECIDED (D0.7).** **Bootstrap uses native Cognito `EMAIL_OTP`**: add `EMAIL_OTP` to
  `SignInPolicy.AllowedFirstAuthFactors` (`cognito.tf:315`) + the Amplify `passwordless` block to `Auth.Cognito`
  in `frontend/src/aws-exports.ts` (shape: `@aws-amplify/core/parseAmplifyOutputs.ts:163-175` —
  `{ emailOtpEnabled, preferredChallenge }`; today only `loginWith.oauth` is set); flow
  `signIn({ authOptions:{ authFlowType:'USER_AUTH', preferredChallenge:'EMAIL_OTP' }})` →
  `CONFIRM_SIGN_IN_WITH_EMAIL_CODE` (`models.d.ts:166`) → `confirmSignIn({ challengeResponse: code })`.
  Guarding note: `handleUserAuthFlow.mjs:45-51` validates a challenge only when the `passwordless` config
  exists. The **custom SES code flow** (`signup_routes.py:1-9` `/verify`+`/resend`; verification codes +
  `email_log`) is kept for **admin-initiated resets only**. **On acceptance, immediately offer `registerPasskey()`** (D0.5).
- **Passkey onboarding UX (R4) — shipped, minus conditional mediation.** The username input carries
  `autocomplete="username webauthn"` (passkeys.dev) and the explicit **"Sign in with a passkey"** button is the
  primary control (`Login.tsx`; tasks 2.1/2.6). **Conditional-mediation autofill is NOT implemented — a platform
  limitation, not a gap we can code around here:** Amplify 6.16 has no conditional path
  (`getPasskey` calls `navigator.credentials.get({publicKey})` with no `mediation`; the package contains no
  `mediation` / `isConditionalMediationAvailable`) and Cognito's `USER_AUTH` requires a username, so there are
  no server-issued `publicKey` options for a conditional UI. Enrolment stays `associateWebAuthnCredential()`
  (`authService.ts:509-513`), **never auto-invoked** (Settings-only).
- **Shared-device session (R6):** a storage override (Amplify) → `sessionStorage`/in-memory when the user picks
  shared-device mode; a logout response carrying `Clear-Site-Data: "cache","cookies","storage"`.
- **Preservation:** the JWT-verification path (`backend/src/auth/cognito_utils.py`, `jwt_verifier.py`) is
  **untouched** — verified-JWT-only (ADR 0004 / steering `22`).

## 5. Testing strategy

- **Infrastructure:** `terraform plan` in TEST; assert attributes after apply
  (`describe-user-pool-client`, `get-user-pool-mfa-config`). Do not disturb the
  `null_resource.cognito_passkey_post_apply` + `lifecycle.ignore_changes` guards (`cognito.tf`).
- **Frontend:** vitest (steering `33`) — passkey autofill/conditional-mediation unit + mocked Amplify;
  email-OTP recovery flow; shared-device storage choice; i18n key parity.
- **Regression:** passkey sign-in still works after every change; the cross-device (no-local-credential) path is
  manual-verified on the target browser matrix (R5.2).
- **Backend:** pytest (steering `34`) only if R7's admin-reset path adds an action.

## 6. Risks

| # | Risk | Impact | Mitigation |
| --- | --- | --- | --- |
| R1 | Someone re-enables pool MFA and re-breaks passkeys | High | D0.1 locks `OFF`; R1.3; verified-JWT (§4) unaffected |
| R2 | Shorter refresh lifetime logs out active admins | Medium | D0.2 = 1 d; D0.3 natural transition |
| R3 | Terraform drifts the manually-owned pool bits | High | keep `lifecycle.ignore_changes`; plan-first; `23-aws-accounts.md:86-88` |
| R4 | Cross-device (QR) unavailable on some browser | Medium | UI fallback to password; document the browser matrix (open item 4) |
| R5 | Shared-device mode gives a false sense of safety | Medium | pair with `Clear-Site-Data` + visible logout (R6); never claim it wipes a foreign disk |
| R6 | Email + code used as a routine primary factor | Medium | R7.4 positions it as bootstrap+recovery (NIST restricted) |

## 7. Rollout and CI/CD (steering `43`)

- Terraform through the codified OIDC pipeline; **no** hand-typed console change.
- `test` → TEST first (verify passkey + cross-device + recovery), then **promote `test`→`main`** for PRODUCTION
  (backlog §B.4 single-promote strategy).
- Quality gates per PR (CodeQL + GitGuardian); nightly Full Test Suite as the promote gate.

## 8. Open questions (owner)

*All §0 decisions (D0.1–D0.7) are **resolved** (2026-12-27; **D0.6 is an out-of-scope marker**). What follows are
**verification items**, not decisions:*
1. **Browser matrix** — where cross-device hybrid (R5) is verified, and the fallback where unavailable (§6 R4).
2. ADR 0012 ownership and the PassKey Decision 1.1 supersession note (bookkeeping).
