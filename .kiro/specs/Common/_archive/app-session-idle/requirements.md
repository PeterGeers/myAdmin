# Requirements Document — App Session Idle Logout

**Status**: **Complete** (shipped 2026-12-27 in PR #388) · **Area**: `Common/` · **Source**: `.kiro/specs/myBacklog/_archive/session-hardening.md`
(A1 boot/refresh persistence + A2 bearer token; solution **B.1**, steps 1–3 of B.4).
**Phase 0 locked 2026-12-10** → design §0 (60 min idle · 5 min warn · 24 h ceiling · 15 s check ·
road route draft-preserved, not exempt).

## Introduction

The SPA keeps a Cognito refresh token in `localStorage` (30-day validity, no storage override) and has
**no idle handling at all**: reopening myAdmin after days goes straight in, so the next person at the
keyboard is the logged-in user. This spec adds a **client-side session-idle component**: a boot
staleness check, an open-tab inactivity timer with a warning, an optional hard ceiling on silent
refresh, and an explicit "log out everywhere" action.

**Scope boundary.** This is a **hygiene control for a shared/unattended device**, *not* a security
boundary. It does **not** revoke an already-exfiltrated refresh token, does not shorten
`refresh_token_validity`, and adds no second factor — those are the sibling spec
`Common/cognito-token-hardening` (backlog A2/A3/A4). No UI copy, doc or commit message may claim
otherwise.

## Glossary

- **Session_Marks** — persisted client state: `{sub, lastActivityAt, sessionStartedAt}`.
- **Idle_Threshold** — minutes without activity before sign-out. Default **60**.
- **Warn_Lead** — minutes before the threshold at which the warning opens. Default **5**.
- **Hard_Ceiling** — maximum session age from `sessionStartedAt`, after which silent refresh is refused.
  Default **24 h**; `0` disables it.
- **Client_Sign_Out** — Amplify `signOut()`: revokes **this session's** refresh token server-side.
- **Global_Sign_Out** — Amplify `signOut({ global: true })`: revokes **every** session of the user.
- **Road_Route** — `/zzp/ritten/quick` (`frontend/src/appPages.tsx:98`), the mobile trip-capture page.
- **Draft** — the unsaved in-progress trip form kept in `sessionStorage` (per tab).
- **Activity** — pointer / keyboard / touch / scroll / wheel events on the document (throttled).

## Requirements

### Requirement 1 — Boot staleness check

**User Story:** As an admin opening myAdmin on a shared device days later, I want the app to require a
fresh sign-in, so the next person at the keyboard is not already logged in as me.

#### Acceptance Criteria

1. WHEN the app loads authenticated and `lastActivityAt` is older than the Idle_Threshold, THE
   Session_Guard SHALL complete a Client_Sign_Out **before** rendering any authenticated page.
2. WHEN the app loads authenticated and `sessionStartedAt` is older than the Hard_Ceiling (when
   enabled), THE Session_Guard SHALL complete a Client_Sign_Out before rendering.
3. WHILE the boot check is unresolved, THE Session_Guard SHALL render a neutral loading state and SHALL
   NOT render authenticated page content.
4. WHEN the boot check decides to sign out, THE Session_Guard SHALL clear the Session_Marks and any
   Draft before rendering the login page.
5. WHEN the app loads authenticated and no Session_Marks exist, THE Session_Guard SHALL seed marks from
   the current time and continue without signing out (absence of marks is not evidence of staleness).
6. IF stored marks carry a `sub` differing from the current user's `sub`, THEN THE Session_Guard SHALL
   discard them, seed fresh marks, and continue without signing out.
7. IF reading or parsing stored marks throws, THEN THE Session_Guard SHALL behave as if no marks exist
   and SHALL NOT crash the app.

### Requirement 2 — Open-tab inactivity sign-out

**User Story:** As a user who leaves a tab open, I want the session to end after an hour of no activity,
so an unattended screen does not stay usable.

#### Acceptance Criteria

1. WHILE an authenticated page is mounted, THE Idle_Monitor SHALL record Activity into
   `lastActivityAt`, throttling storage writes to at most one every 15 seconds.
2. THE Idle_Monitor SHALL evaluate elapsed time from **timestamps**, not an accumulated counter, so
   background-tab timer throttling can neither extend nor shorten the threshold.
3. WHEN `now − lastActivityAt` reaches the Idle_Threshold, THE Idle_Monitor SHALL complete a
   Client_Sign_Out and clear the Session_Marks.
4. THE Idle_Monitor SHALL re-evaluate immediately when `visibilitychange` reports `visible`, so a tab
   restored hours later signs out at once instead of after the next tick.
5. THE Idle_Monitor SHALL evaluate at least once every 30 seconds while visible, and SHALL own exactly
   one timer/listener set (no accumulation across re-renders; cleaned up on unmount).
6. WHEN the user signs out by any path, THE Idle_Monitor SHALL stop listening and clear its timers.

### Requirement 3 — Warn, then sign out

**User Story:** As a user, I want a warning with a "stay signed in" option, so I do not lose work to a
silent logout.

#### Acceptance Criteria

1. WHEN `now − lastActivityAt` reaches `Idle_Threshold − Warn_Lead`, THE Idle_Warning SHALL be shown.
2. THE Idle_Warning SHALL be **non-blocking** — no modal, overlay or focus trap: the page behind it stays
   interactive, so ordinary activity (typing, clicking) dismisses it and resets the countdown.
3. THE Idle_Warning SHALL show the remaining time (minutes and seconds), updating at least once per
   second.
4. WHEN the user chooses "stay signed in" — or presses Escape, or simply keeps working in the page — THE
   Idle_Monitor SHALL treat it as Activity and close the warning.
5. WHEN the countdown reaches zero without action, THE Idle_Warning SHALL close and THE Idle_Monitor
   SHALL sign out **exactly once** (no double sign-out with R2.3).
6. THE Idle_Warning SHALL NOT be shown while unauthenticated, and SHALL close on sign-out.
7. WHEN Warn_Lead is `0`, THE Idle_Warning SHALL be skipped entirely.

### Requirement 4 — Route-aware policy and road-route draft preservation

**User Story:** As a driver capturing a trip, I want re-authentication not to lose an in-progress trip,
so the idle control does not break the road workflow.

#### Acceptance Criteria

1. THE Session_Policy SHALL define the Idle_Threshold once (default 60 minutes) and SHALL allow
   per-page overrides keyed by the page ids already used by `App.tsx` / `appPages.tsx`.
2. WHILE the Road_Route page is active, THE Session_Policy SHALL apply the **draft-preserved** variant:
   same threshold, Draft persistence enabled.
3. THE Idle_Monitor SHALL persist the Draft to `sessionStorage` under a versioned key
   (`myadmin.draft.zzpTripQuick.v1`) on change (debounced, ≤1 write/second) and SHALL restore it when the
   page mounts with an authenticated session.
4. WHEN the trip is submitted successfully, or the user cancels/clears the form, THE Draft SHALL be
   removed.
5. WHEN any sign-out occurs, THE Draft SHALL be removed (it must not survive into another user's tab).
6. IF `sessionStorage` is unavailable, THE Draft feature SHALL degrade to in-memory only and SHALL NOT
   crash the page.

### Requirement 5 — Explicit "log out everywhere"

**User Story:** As a user who lost a device, I want to end all my sessions at once, so a stolen token
stops working everywhere.

#### Acceptance Criteria

1. THE User_Menu SHALL offer **exactly one** sign-out entry (no second, rarely-used logout line).
2. WHEN that entry is chosen, THE Sign_Out_Dialog SHALL offer a distinct **"this device"** choice and a
   distinct **"all devices"** choice, plus a cancel.
3. WHEN "this device" is chosen, THE app SHALL perform a Client_Sign_Out.
4. WHEN "all devices" is chosen, THE app SHALL perform a Global_Sign_Out.
5. Cancelling the dialog SHALL perform neither sign-out.
6. BOTH choices SHALL clear the Session_Marks and the Draft.
7. THE ordinary sign-out path SHALL keep using Client_Sign_Out; its meaning SHALL be documented in the
   design so a later change does not silently switch it to global.
8. IF a sign-out call rejects, THEN the app SHALL still clear local state and render the login page
   (fail closed) and SHALL NOT show a blank screen.

### Requirement 6 — Hard ceiling on silent refresh

**User Story:** As a security-conscious operator, I want a device session to end even under continuous
use, so a permanently-open laptop cannot refresh forever.

#### Acceptance Criteria

1. WHILE the Hard_Ceiling is enabled and `now − sessionStartedAt` exceeds it, THE Idle_Monitor SHALL
   complete a Client_Sign_Out so the next action requires a fresh login.
2. THE Idle_Warning SHALL open Warn_Lead minutes before the ceiling is reached.
3. WHEN the Hard_Ceiling is `0`, THE behaviour SHALL be fully disabled (no warning, no logout).
4. THE ceiling SHALL be evaluated at boot (R1.2) and in the same periodic evaluation as R2.5.

### Requirement 7 — Persistence and cross-tab consistency

**User Story:** As a user with several tabs open, I want consistent behaviour, so activity in one tab
keeps me signed in and a sign-out elsewhere is respected.

#### Acceptance Criteria

1. THE Session_Marks SHALL use namespaced keys (`myadmin.auth.lastActivityAt.v1`,
   `myadmin.auth.sessionStartedAt.v1`, `myadmin.auth.sub.v1`).
2. THE Idle_Monitor SHALL listen for `storage` events and adopt a newer `lastActivityAt` written by
   another tab.
3. WHEN another tab removes the Session_Marks (sign-out), THE current tab SHALL drop to the login page
   within one evaluation interval (≤30 s) without a reload.
4. THE Session_Marks SHALL be cleared on sign-out and SHALL NOT be written while unauthenticated.
5. IF `localStorage` is unavailable or full, THEN THE component SHALL fall back to in-memory marks, keep
   working, and SHALL NOT throw.
6. WHEN another tab becomes authenticated, THIS tab SHALL adopt that session (tokens are shared in
   `localStorage`) without a reload and without asking the user to enter credentials again.

### Requirement 8 — i18n, accessibility and no flash

#### Acceptance Criteria

1. ALL user-visible strings SHALL come from i18n keys under `auth:session.idle.*` in **both** `nl` and
   `en` (steering `32`: never hardcode user-visible strings).
2. THE Idle_Warning SHALL be a **non-blocking** alert: no `role="dialog"`/`role="alertdialog"`, no overlay,
   no focus trap. It SHALL expose an accessible name; the visible countdown updates every second, while only
   a polite live region announcing **whole minutes** is exposed to assistive technology.
3. On mobile (≤480 px) the dialog actions SHALL meet the 44 px touch-target rule (steering `32`).
4. No authenticated content SHALL be visible before the boot decision (R1.3/R1.6).

### Requirement 9 — Purity, determinism and testability

#### Acceptance Criteria

1. THE staleness / ceiling / warn decisions SHALL be **pure functions** over `(now, marks, policy)` in
   `frontend/src/services/idleSession.ts`, with no `Date.now()`, `window` or storage access inside them.
2. THE hook and guard SHALL receive clock and storage through injectable seams, so tests use fake timers
   and a fake storage without patching globals.
3. IF the system clock moves backwards (`now < lastActivityAt`), THE component SHALL clamp
   `lastActivityAt` to `now` and SHALL NOT sign out.

## Out of scope

- Cognito `refresh_token_validity`, MFA/passkeys, device tracking → `Common/cognito-token-hardening`.
- Server-side session state, server-side "last activity", `/api` changes, Flask/MySQL work.
- SAM, the public intake fence, the ZZP device credential (separate specs).
- Signed/encrypted marks or any anti-tamper mechanism (documented limitation — design §Risks).

## Success Metrics

- Reopening after > Idle_Threshold shows the login page with **no** protected content painted.
- Continuous use beyond the Hard_Ceiling ends the session at the ceiling, not later.
- Activity in one tab prevents sign-out in all tabs; sign-out in one tab reaches the others in ≤30 s.
- Zero new network calls on the idle path (client-only; no backend polling).
- Existing auth/tenant tests stay green; the nightly Full Test Suite gains no new failures.