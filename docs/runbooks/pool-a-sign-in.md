# Runbook — Pool A sign-in (passwordless: passkey + email code)

**Owner:** platform · **Spec:** `.kiro/specs/Common/Cognito/_archive/cognito-token-hardening/` · **Decision:** ADR 0012

Pool A (`myAdmin`, pool id `eu-west-1_Hdp40eWmu`, app client `myAdmin-client`) is **passwordless**.
Sign-in offers exactly two factors:

| Factor | What it is | When it shows |
| --- | --- | --- |
| **Passkey** (primary) | WebAuthn — phishing-resistant; possession + biometric, i.e. multi-factor by itself | when the browser supports passkeys |
| **Email + code** (fallback) | A one-time code Cognito emails; then the user is **offered a passkey** | always; the only control on browsers without passkeys |

**There is no password.** The password factor was retired on 2026-12-27; "forgot password" is gone.

## What the user sees

- **E-mail** field → **"Aanmelden met Passkey"** (primary) → below it, the hint *"Als u geen passkey heeft (of
  vergeten bent): vraag hier een nieuwe eenmalige login code aan (u ontvangt deze in uw e-mailbox)."* — the link
  sends the code.
- After a code sign-in the user lands on **"Een passkey toevoegen aan dit apparaat?"** (Create / Not now).
- A **"Openbaar of gedeeld apparaat"** checkbox switches the tab to `sessionStorage` tokens (closing the tab
  logs out).

## For support / recovery

- **"No passkey registered" / user lost their device:** the user signs in with **"E-mail mij een code"** on a new
  device, then creates a passkey there. No admin action needed.
- **Code never arrives:** check the email is correct and the pool's `EMAIL_OTP` factor is enabled
  (`aws cognito-idp get-user-pool-mfa-config --user-pool-id <pool>` → `WebAuthnConfiguration` present; and
  `SignInPolicy.AllowedFirstAuthFactors` contains `EMAIL_OTP`). TEST uses Cognito's **default** email sender
  (limited quota; may land in spam).
- **Admin-provisioned new user:** the account is created for them (no self-signup). They sign in with an emailed
  code and create a passkey. *(The old "temporary password" invitation is being retired — see
  `Common/onboarding/onboarding-initial-admin-user/` follow-up.)*

## Configuration (where each piece lives)

| Concern | Where |
| --- | --- |
| First factors | `SignInPolicy.AllowedFirstAuthFactors = [PASSWORD, WEB_AUTHN, EMAIL_OTP]` — `infrastructure/cognito.tf` post-apply (script_version 3) |
| WebAuthn RP ID | `set-user-pool-mfa-config --web-authn-configuration RelyingPartyId=…` — prod `petergeers.github.io`, TEST `localhost` |
| Refresh lifetime | `refresh_token_validity = 1` (day) — `infrastructure/cognito.tf` |
| App config | `frontend/src/aws-exports.ts` → `Auth.Cognito.passwordless.emailOtpEnabled = true` |
| Shared-device storage | `frontend/src/config/sharedDevice.ts` (`sessionStorage` for token store) |
| Logout purge | `POST /api/auth/clear-site-data` → `Clear-Site-Data` header |

## If something breaks

- **Passkey registration fails** → the pool's WebAuthn **RP ID** does not match the app host. TEST must be
  `localhost`; prod `petergeers.github.io`. Fix: `set-user-pool-mfa-config … --web-authn-configuration 'RelyingPartyId=<host>,UserVerification=preferred'`.
- **Email code fails** → confirm `EMAIL_OTP` is in `AllowedFirstAuthFactors` **and** the `passwordless` block is
  in `aws-exports.ts`.
- **Locked out (no code, no passkey)** → there is no password fallback by design; verify email deliverability, then
  re-send the code. Do **not** re-enable the password factor without an ADR.
