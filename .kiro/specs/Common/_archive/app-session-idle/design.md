# Design — App Session Idle Logout

**Status**: **Complete** (shipped 2026-12-27 in PR #388) · **Implements**: `requirements.md` R1–R9 · **Area**: `Common/`
· **Phase 0 decisions locked 2026-12-10 (§0)**

## 0. Decisions locked (Phase 0)

| ID | Decision | Locked value | Why | Consequence / reversibility |
| --- | --- | --- | --- | --- |
| **D0.1a** | Idle threshold | **60 min** | matches the backlog's "60-minute idle" intent without interrupting a workday | shorter ⇒ more re-logins; one-line config change |
| **D0.1b** | Warn lead | **5 min** | enough time to finish a dialog or a typing burst | `0` disables the dialog entirely (R3.6) |
| **D0.1c** | Hard ceiling | **24 h** (`0` = off) | caps a permanently-open laptop without breaking a shift | **product change**: no session can outlive 24 h even under continuous use — users re-login daily |
| **D0.1d** | Check interval | **15 s** | satisfies R2.5 (≤30 s), costs nothing (pure client check) | raising it only delays detection |
| **D0.2** | Road route `/zzp/ritten/quick` | **draft-preserved, not exempt** | a phone is the most likely shared device, so it must not be exempted; the driver's cost becomes "re-enter your password", not "retype the trip" | needs Phase 5 (`ZZPTripQuick` draft); option (b) *exempt* rejected, option (c) *device path* deferred to the ZZP device spec |
| **D0.3** | QA override mechanism | **gitignored `frontend/.env.local` only** (`VITE_IDLE_TIMEOUT_MINUTES=2`) | **there is no hosted TEST frontend** — `deploy-frontend.yml` maps TEST to the local dev server and publishes only `main` | QA is local; the PROD build defines **no** idle variables and the workflow is untouched |
| **D0.4** | Missing/invalid env value | **fall back to the default, never throw** (part of 0.1) | a missing tuning knob must not brick the SPA | deliberately differs from `appEnv.ts`, which fails fast because it guards the *environment selector*; a typo silently yields 60 min — accepted for a tuning value and recorded so nobody "fixes" it by accident |

Signed off: owner, 2026-12-10. Changing any value above is a product decision, not a refactor.

## 1. Context and decisions

The backend is stateless (`backend/src/auth/cognito_utils.py:303`; no `flask.session`, no server-side
"last activity"), and Amplify keeps a 30-day refresh token in `localStorage`. Therefore the idle policy
can only live **in the client** — there is nothing to expire server-side. Verified semantics we rely on
(installed Amplify 6.16): default `signOut()` revokes **this session's** refresh token;
`signOut({global:true})` revokes **all** sessions.

| # | Decision | Rationale |
| --- | --- | --- |
| D1 | Client-only; no `/api` change | the backend cannot distinguish idle from active (§A4 of the backlog) and adding a refresh proxy is out of proportion |
| D2 | Marks in `localStorage`, namespaced `.v1` keys | co-located with Amplify's own tokens: clearing `localStorage` to defeat the marks also destroys the session |
| D3 | Elapsed time from **timestamps** | background tabs throttle timers and sleep/suspend corrupts counters |
| D4 | Guard mounted inside `AppContent`, wrapping `renderPage()` | the boot decision must complete **before** any page paints; `AppContent` is inside `AuthProvider` (has `logout`) and outside the page tree |
| D5 | Policy in one module (`config/sessionPolicy.ts`) | one number to change, env-overridable, testable |
| D6 | Decisions are **pure functions**; the hook owns effects | R9: deterministic tests with fake timers and injected storage |

## 2. Components

| File | Responsibility | Tests |
| --- | --- | --- |
| `frontend/src/config/sessionPolicy.ts` *(new)* | defaults + env overrides + per-page overrides; `resolvePolicy(pageId)` | `services/__tests__/sessionPolicy.test.ts` |
| `frontend/src/services/idleSession.ts` *(new)* | pure decisions: `evaluateSession`, `nextDeadline`, `formatRemaining`; mark read/write/clear over an injected storage; draft read/write/clear | `services/__tests__/idleSession.test.ts` |
| `frontend/src/hooks/useIdleSession.ts` *(new)* | **owns the boot check**, activity listeners, interval, `visibilitychange`, `storage` events, the deadline timer, draft save/restore, `staySignedIn`, `signOutNow` | `hooks/__tests__/useIdleSession.test.ts` |
| `frontend/src/components/IdleWarningBanner.tsx` *(new)* | **non-blocking** banner (fixed bottom, no overlay/modal), countdown, "stay signed in" / "sign out now" | `components/IdleWarningBanner.test.tsx` |
| `frontend/src/components/IdleSessionGuard.tsx` *(new)* | renders the boot splash / page / warning from the hook phase (the hook owns the boot check, so storage logic has one owner) | `components/IdleSessionGuard.test.tsx` |
| `frontend/src/context/AuthContext.tsx` *(modify)* | add `logoutEverywhere()`; document sign-out semantics; both paths clear marks + draft | `context/AuthContext.test.tsx` (extend) |
| `frontend/src/components/UserMenu.tsx` *(modify)* | add "log out everywhere" + confirm | `components/UserMenu.test.tsx` (extend) |
| `frontend/src/App.tsx` *(modify)* | mount `<IdleSessionGuard currentPage={currentPage}>` around `renderPage()` | `App`-level auth tests (extend) |
| `frontend/src/pages/ZZPTripQuick.tsx` *(modify)* | save/restore the draft (R4.3–R4.6) | `__tests__/ZZPTripQuick.test.tsx` (extend) |
| `frontend/src/locales/{nl,en}/auth.json` *(modify)* | `session.idle.*` keys | `i18n.test.ts` (key parity) |

No backend, SAM, Terraform or data changes.

## 3. Storage and policy schema

```ts
// config/sessionPolicy.ts
export interface SessionPolicy {
  idleMinutes: number;       // hard call: default 60
  warnMinutes: number;       // default 5 (0 = no dialog)
  hardCeilingHours: number;  // default 24 (0 = disabled)
  preserveDraft: boolean;    // default false; true on the road route
  checkIntervalSeconds: number; // default 15 (must be <= 30 per R2.5)
}

export const DEFAULT_SESSION_POLICY: SessionPolicy = {
  idleMinutes: Number(import.meta.env.VITE_IDLE_TIMEOUT_MINUTES) || 60,
  warnMinutes: Number(import.meta.env.VITE_IDLE_WARN_MINUTES ?? 5),
  hardCeilingHours: Number(import.meta.env.VITE_SESSION_CEILING_HOURS ?? 24),
  preserveDraft: false,
  checkIntervalSeconds: 15,
};

/** Page-id → override. Page ids are the ones App.tsx/appPages.tsx already use. */
export const PAGE_POLICY_OVERRIDES: Record<string, Partial<SessionPolicy>> = {
  'zzp-trip-quick': { preserveDraft: true },
};

export function resolvePolicy(pageId: string | null): SessionPolicy { /* merge default + override */ }
```

Storage keys (all `localStorage` unless noted): `myadmin.auth.lastActivityAt.v1`,
`myadmin.auth.sessionStartedAt.v1`, `myadmin.auth.sub.v1`, draft `myadmin.draft.zzpTripQuick.v1`
(`sessionStorage`). Values are numbers/strings, never JSON blobs, so a partial write cannot corrupt
unrelated fields. The three env knobs are documented in `frontend/.env.example` (commented, defaults
only — production runs on the defaults).

## 4. Boot flow (R1)

```
AppContent mounts (authenticated)
  └─ IdleSessionGuard
       ├─ phase = 'checking'  → render splash (Spinner), NO page content
       ├─ read marks (sub-matched) → evaluateSession(now, marks, policy)
       │     ├─ missing/mismatched/parse-error → seed marks(now) → phase = 'ready'
       │     ├─ stale (idle) or over ceiling       → await logout() → clear marks/draft → phase = 'ready'
       │     └─ fresh                              → phase = 'ready'
       └─ phase = 'ready' → <IdleSessionDraftContext.Provider>{children}<IdleWarningBanner/></>
```

`logout()` is `AuthContext`'s existing action (`signOut()` → `setUser(null)`), so `AppContent`'s
`if (!isAuthenticated) return <Login/>` renders the login page. Because `phase === 'checking'` gates
`children`, no authenticated page is mounted before the decision (R1.3/R1.6 → no flash).

## 5. Activity → warning → sign-out (state machine)

| State | Entered when | Effects | Leaves when |
| --- | --- | --- | --- |
| `ready` | boot check passed | listeners on, interval on | activity at warn boundary → `warning` |
| `warning` | `now ≥ lastActivity + (idle − warn)` | dialog open, countdown to the deadline | "stay signed in"/Esc → `ready` (activity recorded); zero → `ending` |
| `ending` | threshold or ceiling reached, or "sign out now" | `signOutOnce` ref guard → `logout()` → clear marks + draft | `unauthenticated` |
| `unauthenticated` | after `logout()` | listeners + interval removed (R2.6) | app remounts on next login |

`evaluateSession(now, marks, policy)` returns one of
`{kind:'ok'} | {kind:'warn', remainingMs, reason:'idle'|'ceiling'} | {kind:'expire', reason:'idle'|'ceiling'}`.
The hook only acts on the returned kind, so every decision is testable without React. The dialog uses
`reason` to pick its body copy (`body` for idle, `ceilingBody` when the ceiling is the binding limit —
whichever deadline is nearer wins).

## 6. Cross-tab consistency (R7)

- Activity writes `lastActivityAt`; other tabs adopt a **newer** value on the `storage` event (R7.2).
- Sign-out removes the marks; a tab receiving that removal calls `logout()` locally within one interval
  (R7.3). No `BroadcastChannel` — the storage event covers this state without a new API surface.
- Last write wins for activity: a tab where the user is actually working keeps all tabs alive, which
  matches the intent ("the user is here").

## 7. Draft preservation (R4)

- Key `myadmin.draft.zzpTripQuick.v1`; value `{savedAt, form}` — the form object the page already holds.
- Save: debounced 1 s on change, only while `preserveDraft` is true and the user is authenticated.
- Restore: on mount, hydrate if a draft exists and `savedAt` is within the ceiling; show a non-blocking
  "draft restored" notice; never overwrite input the user typed before hydration completed.
- Clear: successful submit, explicit cancel/reset, any sign-out (R4.5), and when `savedAt` exceeds the
  ceiling.

## 8. AuthContext changes (R5)

```ts
interface AuthContextValue {
  // unchanged: logout() uses signOut() → revokes THIS session's refresh token
  logout: () => Promise<void>;
  /** Revokes EVERY session of the user (signOut({global:true})). User-initiated only. */
  logoutEverywhere: () => Promise<void>;
}
```

Both implementations call Amplify, then `clearSessionMarks()` + `clearDraft()` in `finally`, then
`setUser(null)` **even when Amplify rejects** (R5.5 — fail closed, never a blank screen). A comment above
`logout()` records why the default (client) sign-out is correct for the idle path: a global sign-out
would also kill a phone that is mid-trip.

## 9. Mounting (App.tsx)

```tsx
// inside AppContent's return, around the page body
<IdleSessionGuard currentPage={currentPage}>
  {renderPage()}
</IdleSessionGuard>
```

`currentPage` is already local state in `AppContent`; passing it keeps policy resolution in one place
(R4.1) and avoids reading `window.location` — the app is not router-driven.

## 10. i18n and accessibility (R8)

| Key (`auth:session.idle.*`) | en | nl |
| --- | --- | --- |
| `title` | Stay signed in? | Ingelogd blijven? |
| `body` | You will be signed out in {{time}} because of inactivity. | U wordt over {{time}} uitgelogd wegens inactiviteit. |
| `stay` | Stay signed in | Ingelogd blijven |
| `signOutNow` | Sign out now | Nu uitloggen |
| `ceilingBody` | This session has reached its maximum age. Please sign in again. | Deze sessie heeft de maximale leeftijd bereikt. Meld u opnieuw aan. |
| `logoutTitle` | Log out | Uitloggen |
| `logoutBody` | Log out of this device only, or end every session on all your devices? | Alleen op dit apparaat uitloggen, of alle sessies op al uw apparaten beëindigen? |
| `logoutThisDevice` | This device | Dit apparaat |
| `logoutEverywhere` | Log out everywhere | Overal uitloggen |

One entry in the menu, two scopes in the dialog (R5.1–R5.5). The menu label itself stays the existing
hardcoded `Logout` because the rest of that popover is still pre-i18n English — a known, pre-existing
inconsistency, not something this spec introduced.

`useTypedTranslation('auth')`; a **non-blocking** fixed banner (`role="status"` region for the countdown only,
no overlay, no focus trap — the page must stay usable so activity can dismiss it); `Esc` = stay signed in;
`zIndex="overlay"` (1300) so it never covers an open dialog (`modal` 1400); the subtree is marked
`data-idle-warning` so the hook ignores presses on its own buttons; countdown in
an `aria-live="polite"` region; buttons ≥44 px; `Esc` = stay signed in.

## 11. Testing strategy

| Layer | Cases |
| --- | --- |
| Unit `services/__tests__/idleSession.test.ts` | stale/fresh/ceiling boundaries; clock backwards clamps; missing/mismatched `sub`; unparsable storage; warn boundary incl. `warnMinutes: 0`; `ceiling 0` = disabled; draft age/shape; storage-failure fallbacks; **fast-check invariants** (never expires before the threshold, never expires on a backwards clock, warn always resolves to an expiry) |
| Unit `config/sessionPolicy.test.ts` | locked defaults; env overrides; malformed/non-string values fall back; warn clamped to idle; check interval ≤30; per-page override |
| Hook `useIdleSession.test.ts` | fake timers: no sign-out before threshold; sign-out **exactly once** at threshold; activity resets; `visibilitychange` re-evaluates; `storage` adopts newer activity and propagates removal; listeners removed on unmount |
| Component `IdleSessionGuard.test.tsx` | `checking` renders no page; stale boot → `logout` called once and children never rendered; fresh boot renders children; parse error does not crash |
| Component `IdleWarningBanner.test.tsx` | **not a modal** (`queryByRole('dialog'/'alertdialog')` is null); countdown text; per-minute live region; stay resets; Esc resets; ceiling copy; never rendered when closed |
| Integration | `AuthContext.test.tsx`: `logoutEverywhere` calls `signOut({global:true})`, existing test still asserts plain `signOut()`; `UserMenu.test.tsx`: action + confirm; `ZZPTripQuick.test.tsx`: draft save/restore/clear |
| Preservation | an existing "no idle" session still reaches the app (guards against over-eager sign-out) |
| Manual (local, `.env.local`) | with `VITE_IDLE_TIMEOUT_MINUTES=2`: wait 1 min → dialog; wait 2 min → Login; close tab, reopen after 2 min → Login; two tabs; road route with a draft; "log out everywhere" then verify another device |

Follows steering `33` (Vitest, `@/test-utils`, fake timers, no `jest.*`) and the Change-With-Tests
contract in `32` for every modified component.

## 12. Risks and mitigations

| Risk | Mitigation |
| --- | --- |
| Marks are tamper-able (selective key deletion) | documented limitation; marks sit beside the Amplify tokens, so the blunt "clear storage" bypass also signs the user out; `sub` binding prevents cross-account reuse |
| Background throttling / device sleep | timestamps + immediate re-evaluation on visibility (R2.2/R2.4) |
| Clock skew (NTP, manual change) | backwards clock clamps to `now`; only forward jumps trigger an early sign-out (errs safe) |
| False sign-out mid-work | warn + activity + configurable threshold; draft preservation on the road route |
| Double sign-out (countdown + threshold) | single `signOutOnce` ref guard; tested explicitly |
| `signOut()` rejects (offline) | local state cleared anyway (fail closed); the token stays valid until expiry — explicitly **not** solved here (A3/A4 sibling spec) |
| Perf regression (write storms, render loops) | 15 s write throttle; pure decisions; state updates only when the outcome kind changes |
| Mobile PWA cold start | the boot check runs on every load; nothing depends on a timer having been alive |

## 13. Rollout and rollback

1. **No hosted TEST frontend exists** (§0 D0.3): QA runs locally with `VITE_APP_ENV=test` and
   `VITE_IDLE_TIMEOUT_MINUTES=2` in the gitignored `frontend/.env.local` (never committed, never in CI).
2. Run the manual matrix (§11) on desktop and phone against that local build.
3. Land the change on `test` (gates + nightly suite are the verification for this branch), then promote
   with ONE `test → main` PR; the merge is the production deploy via `deploy-frontend.yml`. PRODUCTION
   defines **no** idle variables — it runs the in-code defaults.
4. Verify on PRODUCTION with the real 60-minute threshold (or by temporarily shortening it in a throwaway
   local build, never in the deployed one).
5. Rollback = revert the commit and redeploy — no data or infra migration involved.

## 14. Definition of done

- Every acceptance criterion in R1–R9 maps to an automated test (§11 table) or the manual matrix.
- Existing auth/tenant tests updated, never weakened (steering `32`).
- End-user manual section: "why you were signed out" + "log out everywhere" (steering `40`).
- i18n parity (`nl`/`en`) green.
- Nightly Full Test Suite gains no new failures.
- No steering change needed: `21-identity.md` / `22-authentication.md` state nothing about idle or session
  lifetime today; if they ever do, it must point here.