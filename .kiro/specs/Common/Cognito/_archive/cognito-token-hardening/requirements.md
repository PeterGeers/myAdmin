# Requirements Document — Cognito Token Hardening (choice-based auth + session)

**Status**: **Complete** — shipped to production 2026-12-27 (PR #398 / #401); **archived**. Scaffolded 2026-12-27; decisions locked, **ADR 0012** Accepted — implemented
· **Area**: `Common/Cognito/` · **Kind**: generic (platform-wide, every surface)
**Source**: `.kiro/specs/myBacklog/_archive/session-hardening.md` (archived 2026-12-27) — issue **A2** (persisted credential is a bearer
secret) + the **A4** MFA/passkey item, solutions **A3** (refresh lifetime) + **A4**. The spec name is the one
the backlog names and two shipped specs reference (`app-session-idle/requirements.md:19,193`,
`rittenregistratie-device-edge/requirements.md:209`).
**Plane**: `infrastructure/` (Terraform, plan-first) + frontend (login / enrolment) + docs/steering.

> **The Phase-0 decision is "choice-based auth", NOT "MFA".** After the 2026-12-27 review the platform has
> **two first factors** — passkey and password — and Cognito cannot apply MFA per method, so pool MFA
> re-breaks passkeys. Because a passkey is itself multi-factor, the platform needs **no MFA** if passkeys are
> the *preferred* factor. Posture: **passkey preferred · password a transitional fallback · email-OTP for
> recovery · `mfa_configuration` stays OFF · Essentials now, Plus later for threat protection.**
> See `design.md` §0/§2. Do **not** flip `mfa_configuration`.

## Introduction

The SPA keeps a Cognito **refresh token** in `localStorage` (`frontend/src/index.tsx:11`) valid for **30
days** with **no second factor** (`infrastructure/cognito.tf:212-214` — refresh 30 d / access-id 60 min;
`:184` public client, no secret; `:122` `mfa_configuration = "OFF"`). Anyone who reads that token can mint
fresh tokens without the app; the shipped idle logout does **not** revoke an exfiltrated token
(`Common/_archive/app-session-idle/requirements.md:16-19`). This spec owns the bearer-token risk.

**Scope drift — why "MFA" is the wrong frame.** The platform grew **two first factors**: passkey
(`frontend/src/pages/Login.tsx:406-454`; `authService.ts:66-88`) and password (`authService.ts:101-110`),
and `mfa_configuration = "OFF"` was a **deliberate** choice to keep passkeys working (PassKey Decision 1.1).
MFA strengthens a *lone password*; a passkey is already possession + biometric. The real requirement is
**"do not ship a lone single-factor login"**, which the passkey satisfies and the password does not — so this
spec is a **factor policy**, not an MFA toggle, plus token hardening (A2).

## Scope boundary

- **In scope.** (a) Pool A (`eu-west-1_Hdp40eWmu`, client `myAdmin-client`) refresh-token lifetime; (b) the
  **choice-based factor policy** — passkey preferred, password transitional, **email+code bootstrap & recovery**
  for pre-provisioned accounts (account creation/scoping owned by onboarding — out of scope); (c) passkey
  **onboarding UX** (autofill / conditional mediation) and enrolment discipline; (d) **borrowed-device**
  sign-in (cross-device/hybrid) and **shared-device session hardening**; (e) the reconciling **ADR 0012** and
  governance updates.
- **Out of scope.** Client-side idle logout (shipped — `Common/_archive/app-session-idle/`); the ZZP
  device-token edge (shipped — ADR 0011 + `ZZP/_archive/rittenregistratie-device-*`); the Flask
  connection/memory posture (`Common/flask-mysql-resource-posture`); **Pool B**; and **TOTP MFA** (explicitly
  *not* adopted).
- **Not a substitute.** No UI copy, doc or commit message may claim the idle timer, the shorter lifetime, or
  any factor "fixes" the others — each is a distinct control (`app-session-idle/requirements.md:19`).

## Glossary

- **Pool A** — the admin/staff Cognito pool (`myAdmin`, `eu-west-1_Hdp40eWmu`) — steering `21-identity.md`.
- **Refresh token** — Amplify's long-lived credential in `localStorage`; today **30 days**.
- **Choice-based auth (`USER_AUTH`)** — the Cognito flow where the app asks which factors are available and
  offers them; first factors `PASSWORD`, `EMAIL_OTP`, `SMS_OTP`, `WEB_AUTHN` (AWS *Manage authentication
  methods*). `EMAIL_OTP`/`SMS_OTP`/`WEB_AUTHN` require an **Essentials or Plus** pool.
- **Passkey / WebAuthn** — phishing-resistant factor; **synced** (one credential across the user's devices) or
  **device-bound** (one device).
- **Cross-device / hybrid** — using the user's passkey on their **phone** to sign in on another device via
  **QR** (Google *Passkeys use cases*); FIDO-standardized, enabled by the browser automatically once passkey
  sign-in is offered.
- **Conditional mediation (passkey autofill)** — `navigator.credentials.get({mediation:'conditional'})` +
  `autocomplete="username webauthn"`, offering password **and** passkey in one form (passkeys.dev
  *Bootstrapping*).
- **Clear-Site-Data** — response header `Clear-Site-Data: "cache","cookies","storage"` that makes the browser
  purge client-side storage on logout (OWASP *Session Management*).
- **Shared-device mode** — a session that is **not** persisted (`sessionStorage`/in-memory); dies on tab close.
- **Bootstrap (email + code)** — the first sign-in of a **provisioned** user: an emailed code (resendable) is
  accepted, then a passkey is **immediately** offered for the device.
- **Threat protection** — Cognito **Plus**-tier risk-based features; the pool is **Essentials**
  (`.kiro/specs/BUGS solved/20260403 Cognito essential versus pro/issue.md:12-23`).

## Requirements

### Requirement 1 — Adopt the choice-based factor posture (Phase 0)

**User Story:** As the platform owner, I want the factor policy on the record, so implementation follows a
decision instead of re-deriving one.

#### Acceptance Criteria

1. THE spec SHALL record the scope drift: `cognito.tf:122` keeps `mfa_configuration = "OFF"` **for passkeys**,
   and the platform has **two live first factors** (`Login.tsx:406-454`).
2. THE spec SHALL adopt posture **C1 — choice-based: passkey preferred · password transitional fallback ·
   email+code bootstrap & recovery (accounts pre-provisioned; creation/scoping out of scope) · MFA `OFF`**,
   recorded in `docs/decisions/0012-*.md` (next free number after `0011-device-token-flask-public-edge.md`).
3. THE posture SHALL **not** enable pool MFA (that would re-break `USER_AUTH`/passkeys — Requirement 3.3).
4. THE spec SHALL state that the **passkey is the second factor** and SHALL NOT claim TOTP MFA is available.
5. THE decision SHALL be owner-signed-off before any Terraform change ships.

### Requirement 2 — Shorten the refresh-token lifetime (issue A2 / option A3)

**User Story:** As the platform owner, I want a stolen refresh token to stop working within a bounded time,
so exfiltration has a small blast radius.

#### Acceptance Criteria

1. THE spec SHALL set `refresh_token_validity` (`infrastructure/cognito.tf:212-214`) to **1 day** (decided,
   `design.md` §0 D0.2) with `token_validity_units` consistent.
2. THE change SHALL be delivered **plan-first** via Terraform through TEST→PROD (steering `43`), never a
   hand-typed console change.
3. THE transition SHALL be **natural expiry** (decided, `design.md` §0 D0.3): a shorter validity applies only to
   **newly issued** tokens, so existing 30-day tokens keep their lifetime until they rotate/expire — **no forced
   global sign-out** (backlog §B.1 caveat resolved).
4. THE value SHALL NOT interrupt a normal admin workday (the reason `app-session-idle` uses a 60-min **idle**
   threshold rather than a 60-min refresh lifetime — backlog §B.1).

### Requirement 3 — Passkey preferred; password transitional; no MFA

**User Story:** As the platform owner, I want the strong factor preferred and the weak one time-boxed, without
breaking passkeys.

#### Acceptance Criteria

1. THE app SHALL offer the passkey as the **preferred** sign-in (`signInWithPasskey`, `authService.ts:66-88`).
2. **Password retirement (D0.5, 2026-12-27) — retire now, no adoption gate.** Sign-in SHALL be **passkey
   (primary)** + **email + code** (the **fallback** for a device without a passkey); on code acceptance THE app
   SHALL **immediately offer passkey creation** (`registerPasskey()`, `authService.ts:509-513`). Email + code
   **replaces the password as the fallback**, so the password factor is **removed** (task 2.7) once Phase 5
   ships — the login form, the "forgot/reset password" flow and (later) the email field go with it.
   **UI (staged — task 2.6):** the passkey is now the **primary** control and the **password field is hidden by
   default** (`Login.tsx`; shown only when passkeys are unavailable or the user opts in). The **email field**
   remains (the current `signInWithPasskey(email)` requires it) and is removed only once passkey autofill (2.1)
   + email-code bootstrap (Phase 5) make a truly **formless "Sign in with a passkey"** control possible
   (Google *Passkeys use cases*).
3. THE pool SHALL keep `mfa_configuration = "OFF"`; pool MFA is **out of scope** (Requirement 1.3).
4. THE spec SHALL NOT present a lone password as equivalent to a passkey — UI copy SHALL state the passkey is
   the stronger option.

### Requirement 4 — Passkey onboarding UX (autofill + explicit enrolment, never auto-prompt)

**User Story:** As a user mid-migration, I want passkey and password offered together, so I needn't remember
which I use.

#### Acceptance Criteria

1. THE login form SHALL offer **conditional mediation (passkey autofill)**: the username field SHALL carry
   `autocomplete="username webauthn"` and the app SHALL call
   `navigator.credentials.get({ mediation: 'conditional' })` on load (`frontend/src/pages/Login.tsx`; per
   passkeys.dev *Bootstrapping*).
2. WHEN conditional mediation is unavailable, THE app SHALL fall back to the existing explicit **"Sign in with
   passkey"** button (`Login.tsx:449`).
3. Passkey **enrolment** SHALL be an explicit action (Settings — `PasskeySettings` / `registerPasskey()`,
   `authService.ts:509-513`) and SHALL NOT be auto-prompted, especially on shared devices.
4. THE app SHALL keep the password path and i18n copy in `nl`/`en` (`frontend/src/locales/{nl,en}/auth.json`).

### Requirement 5 — Borrowed-device sign-in (cross-device / hybrid)

**User Story:** As a user on a device I don't own, I want to sign in with my own phone's passkey, so I don't
type a password or leave a credential behind.

#### Acceptance Criteria

1. THE app SHALL support signing in on a device that has **no local passkey** by using the user's passkey on
   their **phone** via the browser's **cross-device (QR)** flow (Google *Passkeys use cases*).
2. THE flow SHALL be the standard WebAuthn path — **no custom transport**; the browser enables it once passkey
   sign-in is offered. THE app SHALL provide a UI hint ("Use your phone") and verify the no-local-credential
   path on target browsers.
3. THE app SHALL NOT create a passkey on a device the user does not own; enrolment remains opt-in
   (Requirement 4.3).

### Requirement 6 — Shared-device session hardening

**User Story:** As a user on a borrowed machine, I want the session to leave no trace when I'm done.

#### Acceptance Criteria

1. THE app SHALL offer a **shared-device mode** that does **not** persist tokens (`sessionStorage`/in-memory),
   so closing the tab ends the session (contrast the default `localStorage` — `frontend/src/index.tsx:11`).
2. ON logout, THE system SHALL send `Clear-Site-Data: "cache","cookies","storage"` (OWASP *Session
   Management*) so client-side storage is purged on the borrowed device.
3. THE logout control SHALL remain visible on every authenticated page (shipped `app-session-idle`).
4. (Future/optional) THE system SHOULD require reauthentication on a new/suspicious device (OWASP
   "reauthentication after risk events").

### Requirement 7 — Email + code: bootstrap, fallback & recovery (accounts pre-provisioned)

**User Story:** As a user whose account was created for me, I want an emailed code to get in the first time and
to recover a lost device, and I want a passkey offered as soon as I'm in.

#### Acceptance Criteria

1. **Accounts are pre-provisioned — creation & access scope are OUT OF SCOPE.** Creating a Pool A account and
   deciding its tenants/modules/roles belongs to the tenant onboarding/provisioning flow
   (`Common/onboarding/create_new_tenant`, `Common/onboarding/onboarding-initial-admin-user`;
   `tenant_provisioning_service.py`; per-tenant apps via `tenant_modules`, managed by `sysadmin_tenants.py:497/573`).
   This spec assumes the account already exists and does not define how it is created or scoped.
2. **Bootstrap.** THE system SHALL sign a provisioned user in with an **email + code** flow (the pattern already
   in `backend/src/routes/signup_routes.py` `/verify` + `/resend`): user receives a code → on acceptance THE app
   SHALL **immediately offer passkey creation** (Requirement 3.2).
3. **Mechanism (decided, `design.md` §4).** **Bootstrap SHALL use native Cognito `EMAIL_OTP`**
   (`SignInPolicy.AllowedFirstAuthFactors`, `cognito.tf:315`; Amplify `passwordless` block;
   `preferredChallenge:'EMAIL_OTP'` → `CONFIRM_SIGN_IN_WITH_EMAIL_CODE`, `models.d.ts:166`). The existing
   **custom SES code flow is retained for admin-initiated resets only**, not for bootstrap.
4. **Fallback & recovery.** Email + code SHALL be the **login fallback** for a device without a passkey (and the
   recovery path for a lost device), and/or an **admin reset**. Positioned as fallback/recovery — NIST SP 800-63B
   classes out-of-band authenticators (email/SMS) as **restricted**.
5. A **break-glass** path for the platform sysadmin SHALL be preserved (steering `21-identity.md`).

### Requirement 8 — Pool A tier and threat protection

**User Story:** As the owner, I want the pool's Cognito tier to be a deliberate, recorded choice.

#### Acceptance Criteria

1. THE spec SHALL reconcile steering `21-identity.md:22-23` ("Plus, threat protection worthwhile") with the
   actual **Essentials** tier and record the outcome (keep Essentials; or move to Plus for
   `advanced_security_mode`).
2. WHEN threat protection is enabled, THE change SHALL be plan-first Terraform and SHALL document its cost for
   the Pool A population size. **Plus is not a prerequisite for any factor above** (it buys risk-based
   security, not MFA).

### Requirement 9 — Governance: supersede PassKey Decision 1.1; update steering

**User Story:** As a maintainer, I want the rules to reflect the new truth, so no one re-derives a stale
decision.

#### Acceptance Criteria

1. THE spec SHALL mark `.kiro/specs/Common/Cognito/PassKey/passkey-implementation.md` Decision 1.1 as
   **superseded-by** ADR 0012 (cross-link only — do not rewrite history, per steering `40` governance DoD).
2. WHEN the posture changes Pool A's factor rules, THE spec SHALL update steering `21-identity.md` and/or
   `22-authentication.md` to match (definition of done, steering `40` line 58).
3. THE backlog `myBacklog/_archive/session-hardening.md` SHALL be updated (changelog) to record the posture revision,
   keeping the backlog the single source.

### Requirement 10 — CI/CD and release

**User Story:** As a maintainer, I want the identity change to ship through the codified pipeline.

#### Acceptance Criteria

1. THE `tasks.md` SHALL include the CI/CD surface per steering `43`: quality gates, the **branch→env deploy**
   path (`test`→TEST, `main`→PRODUCTION) and which workflows its paths trigger, any new/changed Terraform or
   workflow/OIDC wiring as its own task, and the **promote `test`→`main`** gate.
2. Identity changes SHALL reach production only through the single `test`→`main` promote (backlog §B.4).

## Out of scope (referenced, not implemented here)

- Client-side idle logout, boot staleness, `signOut` semantics — shipped, `Common/_archive/app-session-idle/`.
- The ZZP paired-device credential — shipped, ADR 0011 + `ZZP/_archive/rittenregistratie-device-*`.
- Flask connection/memory posture (issue A4 of the *memory* concern) — `Common/flask-mysql-resource-posture`.
- **Pool B** and end-user identity — deferred (steering `21-identity.md` §"Deferred").
- **TOTP MFA** — explicitly not adopted (a passkey is the factor; pool MFA would break `USER_AUTH`).
- **Account creation & access scoping** (which tenants/modules/roles a user gets) — owned by the tenant
  onboarding/provisioning flow (`Common/onboarding/`, `Common/Tenant/`; per-tenant apps in `tenant_modules`);
  this spec assumes accounts exist.

## Success metrics

- A stolen refresh token stops minting access after the Requirement-2 lifetime (target ≤ 1 day).
- The Requirement-1 posture is recorded in ADR 0012 and reflected in steering; no shipped capability broken.
- A user can sign in on a borrowed device with their phone's passkey and leave no trace on logout.
- A documented recovery path exists for a lost device.

## Open items (must be closed before Ready for Implementation)

*(All §0 decisions **D0.1–D0.7 are resolved** 2026-12-27; **D0.6 is an out-of-scope marker**. One
**verification** item remains, not a decision:)*
1. **Browser matrix** — which browsers/platforms cross-device hybrid (R5) is verified on, and the fallback.
