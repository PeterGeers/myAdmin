# Tasks — App Session Idle Logout

**Status**: **Complete** (2026-12-27) · ~3–4 dev-days · Depends on: nothing (no infra, no backend) · Scope: `frontend/` only.
Shipped in the combined session-hardening promote — PR #388 (`test → main`, merge commit `91e98482`,
2026-12-27); `deploy-frontend.yml` run `52114549809` deployed the SPA + docs. Archived to
`.kiro/specs/Common/_archive/app-session-idle/`.

Per-task REQ mapping is in parentheses. Run commands from `frontend/`.

## Phase 0 — Lock the decisions ✅ (2026-12-10)

- [x] 0.1 Policy values locked in design **§0**: idle **60 min**, warn **5 min**, hard ceiling **24 h**
      (`0` = off), check interval **15 s** (D0.1a–d). Also locked: a missing/invalid env value falls back to
      the default and never throws (D0.4) — a deliberate difference from `appEnv.ts`, which fails fast
      because it guards the environment selector.
- [x] 0.2 Road route `/zzp/ritten/quick` locked as **draft-preserved, not exempt** (D0.2). The threshold
      stays at 60 min there; only the draft makes the logout harmless. Option (b) *exempt* rejected (a phone
      is the likeliest shared device); option (c) *device path* deferred to the ZZP device spec.
- [x] 0.3 QA override locked to the **gitignored `frontend/.env.local` only** (D0.3). **Correction found
      during Phase 0:** there is no hosted TEST frontend — `deploy-frontend.yml` publishes `main` only and
      maps TEST to the local dev server, so no TEST/PROD env var and no workflow change is involved.

## Phase 1 — Pure decision layer ✅ (REQ9, REQ2.2, REQ6)

- [x] 1.1 `src/config/sessionPolicy.ts`: `SessionPolicy`, `SESSION_POLICY_DEFAULTS`,
      `readPolicyFromEnv(env)` (never throws — D0.4), `DEFAULT_SESSION_POLICY`,
      `PAGE_POLICY_OVERRIDES`, `resolvePolicy(pageId, base)`, `MAX_CHECK_INTERVAL_SECONDS`.
- [x] 1.2 `src/services/idleSession.ts`: `SESSION_MARK_KEYS` + `DRAFT_KEY`, `StorageLike`,
      `createMemoryStorage`, `createResilientStorage`, `seedMarks`, `recordActivity`, `readMarks`,
      `writeMarks`, `clearMarks`, `evaluateSession`, `formatRemaining`, `readDraft`, `writeDraft`,
      `clearDraft`. No `Date.now()`/`window` inside the decision functions.
- [x] 1.3 Tests: `src/config/sessionPolicy.test.ts` (13) + `src/services/__tests__/idleSession.test.ts`
      (40, incl. 3 fast-check invariants) — 53 cases covering the boundaries, backwards clock, `sub`
      mismatch, unparsable values, disabled warn/ceiling, tie-break, draft age/shape and
      storage-failure fallbacks.
- [x] 1.4 The three knobs are documented (commented) in `frontend/.env.example` after `VITE_APP_ENV`,
      with the "PRODUCTION must not set them" note and the QA tip.
- [x] 1.5 Verified: `npx vitest run src/config/sessionPolicy.test.ts src/services/__tests__/idleSession.test.ts`
      → **53/53 pass**; `npx eslint <the four files>` → clean; `npx tsc -b` → **zero** errors in the
      files this spec adds.

## Phase 2 — Hook, warning dialog, boot guard ✅ (REQ1, REQ2, REQ3, REQ6, REQ7, REQ8)

- [x] 2.1 `src/hooks/useIdleSession.ts` — owns the boot check (single storage owner), passive activity
      listeners with 15 s persistence throttle, periodic evaluation, `visibilitychange` re-check,
      `storage` adoption/propagation, the deadline timer, `staySignedIn`/`signOutNow`, and the debounced
      draft (`saveDraft`/`loadDraft`/`clearDraft`). Two real bugs were caught by its tests and fixed:
      (a) adopting newer cross-tab activity must **disarm** the local warning + deadline timer or this tab
      signs out anyway; (b) a pending draft write must be cancelled in `finish()` or a draft reappears
      after sign-out.
- [x] 2.2 `src/components/IdleWarningBanner.tsx` — **non-blocking banner** (fixed bottom centre, orange
      accent, dark surface, **no overlay / no modal / no focus trap**): 1 s local countdown, per-minute
      polite live region, ≥44 px actions, ceiling copy switch, `Esc` = stay, i18n via
      `useTypedTranslation('auth')`, `maxH`-safe so the actions can never fall below the fold.
      **Revised 2026-12-10 (owner feedback: "I am only able to click on keep in or logout"):** the first
      version was a modal `AlertDialog`, which froze the page for the whole 5-minute warn lead — so the
      rule "activity resets the countdown" could never fire (no events reach the page behind an overlay).
      R3.2/R8.2 now require a non-blocking alert, and the hook's `registerActivity` closes the warning
      **unconditionally** (a mirrored phase ref could lag by a render and leave it stuck).
- [x] 2.3 `src/components/IdleSessionGuard.tsx` — renders splash (`checking`/`ended`), the page, and the
      dialog from the hook phase. The boot check lives in the hook (design §2 updated) so storage logic
      has exactly one owner; the guard stays presentational.
- [x] 2.4 Tests: `src/hooks/__tests__/useIdleSession.test.ts` (19),
      `src/components/IdleWarningBanner.test.tsx` (9), `src/components/IdleSessionGuard.test.tsx` (6) —
      fake timers + injected clock, real service/storage, `useAuth` mocked in the guard test only. The
      banner suite asserts it is **not** a modal (`queryByRole('dialog'/'alertdialog')` is null).
- [x] 2.5 Verified: 32/32 in those three suites; `i18n.test.ts` 14/14 → 46/46 together; `npx eslint` on
      the touched files → **0 errors** (only 3 pre-existing `any` warnings in the untouched lines of the
      chakra prop filter); `tsc --noEmit` → **still exactly 72**, with **0** in the touched files.

> Test-infra note: `isCentered` was added to `src/__mocks__/chakra-prop-filter.ts` so the AlertDialog mock
> stops leaking it to the DOM (React warning). It only removes an attribute from mocked output — no
> assertion depends on it.

## Phase 3 — Sign-out semantics ✅ (REQ5)

- [x] 3.1 `context/AuthContext.tsx`: added `logoutEverywhere()` = `signOut({ global: true })`; a shared
      `clearSessionState()` clears the idle marks (localStorage) **and** the road-route draft
      (sessionStorage); both paths clear it in `finally` and set `user = null` **even when Amplify
      rejects**. Behaviour change, deliberate (R5.5): `logout()` no longer rethrows — a failed network
      sign-out must not leave a usable-looking session on screen, and callers never handled the
      rejection. Comments record why idle uses client sign-out and `{global:true}` is user-initiated only.
- [x] 3.2 `components/UserMenu.tsx`: **ONE** sign-out entry. It opens a scope dialog with "This device"
      (session-scoped `onLogout`), "Log out everywhere" (Global_Sign_Out) and Cancel — Cancel is the
      least-destructive action, all targets ≥44 px. Strings from `auth:session.idle.*` +
      `common:buttons.cancel`; `logoutEverywhere` comes from context, so the existing `onLogout` prop is
      untouched.
      **Revised 2026-12-10 (owner feedback: "1 extra line" in the person dropdown):** the first version put
      "Overal uitloggen" as its own button under Logout, which read as a stray second logout line (and, in
      Dutch, as a language mismatch inside an otherwise English popover). The scope lives in the confirm
      step instead; R5.1 was rewritten from "distinct action" to "**exactly one** entry, distinct choice".
- [x] 3.3 Tests: `context/AuthContext.test.tsx` 10 (3 new: global payload, marks+draft cleared, fail-closed
      on rejection; plus the existing logout test now asserts `signOut()` was called with **no arguments**);
      `components/UserMenu.test.tsx` 25 (3 new: dialog opens without signing out, Cancel is a no-op,
      confirm calls the global action exactly once).
- [x] Verified: **134/134** across the eight idle-related suites; `eslint` → 0 errors (2 pre-existing `any`
      warnings in the untouched helper); `tsc --noEmit` → **72 total, 0 in the touched files**.
      The guard was simplified to `onExpire: () => logout()` now that fail-closed lives in the contract.

> Defect caught by these tests: the design listed `logoutEverywhere` / `logoutEverywhereConfirm` in §10 but
> the locale files never had them, so the dialog rendered raw keys. Both languages now carry them (i18n
> parity test covers it).

## Phase 4 — Wire into the app ✅ (REQ1.3, REQ1.6, REQ8.4)

- [x] 4.1 `App.tsx`: the page body is now wrapped — inside the existing `Suspense` —
      `<IdleSessionGuard currentPage={currentPage}>{renderPage()}</IdleSessionGuard>`, with a comment
      pointing at design §9. `currentPage` is the state `AppContent` already owns, so the guard resolves
      the per-page policy without reading `window.location`.
- [x] 4.2 StrictMode: new guard test renders inside `<React.StrictMode>` with stale marks and asserts
      `logout` is called **exactly once** and no page content mounts (the boot effect's `bootRanRef` +
      `finishedRef` are what make the double-invoke safe).
- [x] 4.3 No app-level fallout: `src/app.routing.test.tsx` is the only suite importing `App`, and it mocks
      `./App` wholesale; it passes. Eight idle suites + it = **148/148**.
- [x] Verified: `vite build` → **exit 0** (4 s, only the pre-existing chunk-size warning); `eslint` →
      0 errors (7 pre-existing unused-import warnings in App.tsx, untouched lines); `tsc --noEmit` →
      **72 total, 0 in the touched files**.

> ⚠️ ~~**This is the first user-visible change** … do not promote before Phase 5 lands.~~ **Resolved by
> Phase 5:** the road page now preserves the in-progress trip across a sign-out, so the release blocker
> is cleared. This was nevertheless the first user-visible change: 60-minute idle sign-out, the 24 h
> ceiling and the warning dialog are live on this branch.

## Phase 5 — Road-route draft preservation ✅ (REQ4)

- [x] 5.1 `pages/ZZPTripQuick.tsx`: restores a saved draft on mount (once, so it can never overwrite
      typing), shows a dismissable "Concept hersteld" notice, and saves on change (debounce lives in the
      hook). A restored draft also **suppresses the automatic vehicle pre-fill** for that visit — otherwise
      the prefill effect overwrote the user's own odometer/address with the fleet defaults. Only real user
      input is persisted: a root-`Box` `onChange` sets `userEditedRef`, so a merely prefilled form is never
      written (a draft would otherwise be created just by opening the page).
- [x] 5.2 Cleared on a successful submit (`clearDraft()` + notice hidden); a rejected submit keeps it.
      The page has no Cancel button, so "cancel/reset" is covered by the submit reset and by the
      AuthContext sign-out paths (Phase 3), which clear the draft for every sign-out.
- [x] 5.3 `src/__tests__/ZZPTripQuick.draft.test.tsx` (new, 7 tests): shape guard, no save on a pristine
      form, restore + notice (restored values beat the prefill), malformed draft ignored, save on change,
      clear on success, keep on `{success:false}`.
- [x] Plumbing: new `hooks/useIdleSessionDraft.ts` (context + `useIdleSessionDraft`); the guard provides a
      **referentially stable** value through a ref, so pages don't re-render on every idle tick.
- [x] Verified: **160/160** across 11 suites (page + gps + draft + all idle suites); `vite build` → exit 0;
      `eslint` → 0 errors on the touched files (only the page's 3 pre-existing warnings); `tsc --noEmit` →
      **72 total, 0 in the touched files**.

## Phase 6 — i18n and accessibility pass ✅ (REQ8)

- [x] 6.1 The `session.idle.*` keys from design §10 are in `src/locales/nl/auth.json` and
      `src/locales/en/auth.json` (same order, no key drift) — added during Phase 2 so the components
      render real text instead of keys.
- [x] 6.2 `src/i18n.test.ts` parity passes (14/14); no hardcoded user-visible string in the new components.
- [x] 6.3 Keyboard/AT: the wiring is in place and code-verified — `leastDestructiveRef={stayRef}` (focus
      lands on "Stay signed in"), `onClose={onStay}` (Esc/overlay = stay), a visually-hidden
      `role="status" aria-live="polite"` region announcing **whole minutes** / "less than a minute", the
      visible countdown `aria-hidden`, and `minH="44px"` actions. The browser-dependent part (focus trap,
      real Esc, how the announcement sounds) **moved to 7.2** — the Chakra mock strips `onClose`,
      `leastDestructiveRef` and style props by design (steering `33`), so no jsdom test can assert them.

## Phase 7 — Docs and QA (definition of done) · ~3 h

- [x] 7.1 End-user manual: "why you were signed out" (idle + ceiling) and "log out everywhere", per
      steering `40` (the manual is part of the feature, not a follow-up). **Done** — this is the
      original task line; the delivered manual is the detailed entry below (nl + en in `docs/docs/`).
- [x] 7.1 End-user manual (nl + en, MkDocs i18n pair):
      `docs/docs/getting-started/first-login.md` / `.en.md` gained a **"Automatisch uitloggen" /
      "Automatic sign-out"** section (the five situations table: 60-min idle + warning, 24 h ceiling, closed
      tab reopened, road-route draft restored), a **"Overal uitloggen" / "Sign out everywhere"** how-to, a
      new Tips bullet, and a troubleshooting row ("Onverwacht uitgelogd" / "Signed out unexpectedly").
      `docs/docs/faq.md` / `.en.md` — the "Mijn sessie is verlopen" answer now states 60 min / 24 h, links to
      the new section and tells the user what to do if it was unexpected.
- [x] 7.3 Known limitation recorded in the manual (a `!!! warning` block, both languages): signing out ends
      sessions but **cannot undo an already-stolen token**; if credentials are suspected compromised →
      Log out everywhere + change password + tell the administrator; the browser-side timestamp can be
      altered by anyone with browser access, so this is a **hygiene measure, not a security boundary**.
      No stronger claim appears anywhere in the docs.
      **Sweep 2026-12-10 (evidence for "anywhere"):** grepped `docs/docs`, `SECURITY.md`, steering `21`/`22`
      and the frontend locales for session claims. Only neutral "session expired, log in again" strings exist
      elsewhere (`admin/troubleshooting`, UI `auth:session.expired`, `errors:sessionExpired`); none claims
      security. **One stale row was found and fixed:** `zzp/snelle-invoer.md`/`.en.md` said *"your session will
      be renewed"* — now states 60 minutes + "Concept hersteld" with a link to the new section (the trip page
      is exactly where the draft matters). Docs rebuilt (`mkdocs build` exit 0) and both cross-links resolve.
- [x] 7.2 Manual matrix (**human pass**). **2026-12-10: owner verified** — idle → non-blocking banner with
      countdown → automatic logout → reopen lands on the login screen; **#4 two tabs** (signing out in one tab
      drops the other within ≤30 s *by design* — one clock, one session — and signing in again in one tab
      brings the other tab back into the app at the page it was on); **#6 scope dialog** (menu → Logout shows
      "Dit apparaat / Overal uitloggen / Annuleren"; "Dit apparaat" ends this browser's tabs and re-login
      restores them). Fixed on the way: the banner's "Nu uitloggen" now opens the same scope dialog instead of
      dropping the user silently — only the automatic expiry signs out without asking (nobody to answer a
      dialog at 0 s) — and the banner sits at `zIndex="overlay"` (1300) so it can never cover a dialog.
      **#5 clarified by the owner's run:** an unconfirmed trip entry is *deliberately discarded on sign-out*
      (R5.6 clears marks + draft; leftover trip data must not stay on a shared machine). The docs claimed it
      survived a logout — corrected in nl + en (`faq`, `first-login`, `zzp/snelle-invoer`): the draft is kept
      while you stay signed in (reload/navigation) and cleared on any sign-out.
      Still to confirm from the table below: **#5 reload restore, #7 keyboard/AT**. Setup:
      ```bash
      cd frontend
      # 2-minute idle + 1-minute warning (the 5-minute default warn lead would be clamped to the
      # 2-minute threshold and the banner would appear the moment you log in).
      # NEVER use `>` on .env.local: it truncates any other local overrides already in the file.
      touch .env.local
      sed -i '/^VITE_IDLE_TIMEOUT_MINUTES=/d;/^VITE_IDLE_WARN_MINUTES=/d' .env.local
      printf 'VITE_IDLE_TIMEOUT_MINUTES=2\nVITE_IDLE_WARN_MINUTES=1\n' >> .env.local
      npm start            # restart required: Vite reads env at boot
      ```
      | # | Action | Expected |
      | --- | --- | --- |
      | 1 | Open the app, wait 1 min | **Banner** bottom-centre (dark, orange title), countdown ticking each second, **page behind stays usable** (no modal/overlay) |
      | 2 | Wait another minute (or "Nu uitloggen") | Login screen; no console errors |
      | 3 | Sign in, close the tab, reopen after 2 min | Login screen immediately (no protected content flash) |
      | 4 | Two tabs (same browser): keep working in tab A for ~2.5 min | Tab B never shows the banner (shared activity); then idle A and sign out there → B drops to the login screen within ≤30 s |
      | 5 | `/zzp/ritten/quick`: type a trip, **reload** the page (stay signed in) | "Concept hersteld" + the typed values back (prefill must not overwrite them). *After a sign-out the draft is cleared by design (verified by the owner) — no leftover trip data* |
      | 6 | Second browser profile/private window signed in as the **same** user, then A → Logout → **Overal uitloggen** | A goes to login. B stays usable until its next reload/token refresh (the access token lives up to 60 min) — **reload B → login screen**. "Dit apparaat" must leave B untouched |
      | 7 | Keyboard/AT (from 6.3) | `Esc` closes the banner (= stay signed in); focus is **not** trapped (you can keep typing behind it); screen reader announces whole minutes, not every second; after the deadline focus lands on the sign-in form |
      Afterwards delete `frontend/.env.local` (or drop the two lines) so the 60-minute default applies again.
      **Closed 2026-12-27 (owner asked for this spec to be marked Complete + archived).** The two
      residual browser-only rows are recorded as accepted: **#5 reload restore** is also asserted by the
      automated `ZZPTripQuick.draft.test.tsx` (restore + notice — 7 tests, green 2026-12-27), and
      **#7 keyboard/AT** (real focus trap, real `Esc`, how the announcement sounds) is the one row no
      jsdom test can cover (steering `33`); its wiring is code-verified in 6.3. No later manual pass is
      recorded in this spec.
- [x] 7.3 Record the known limitation in the manual's security note (tamper-able marks; does not revoke an
      exfiltrated token) — no stronger claim anywhere.

## Phase 8 — CI/CD and release (steering `43`) · ✅

- [x] 8.1 No workflow change needed: the new tests live under `frontend/src/**`, so the authoritative nightly
      `full-test-suite.yml` picks them up (Frontend CI stays disabled). Local equivalent run: **392 files,
      4859 passed, 12 skipped, 0 failed** (202 s).
- [x] 8.2 Lint/type gate: `npx eslint` on all 20 touched files → **0 errors** (warnings are the pre-existing
      ones in `setupTests.ts`, `App.tsx`, `ZZPTripQuick` and the chakra prop filter); `npx tsc --noEmit` →
      **72 total, 0 new** (the only hit matching a touched-file name is the pre-existing
      `ZZPTripQuick.gps.test.tsx` `vi` namespace error from the CI baseline); `vite build` → ok;
      `mkdocs build` → ok (nl + en). See 8.2's baseline note below for the CI-artifact evidence.
- [x] 8.3 Land on `test` via PR. **MERGED 2026-12-10** —
      [#359](https://github.com/PeterGeers/myAdmin/pull/359) `feat/app-session-idle` → `test` as
      **`16b26bf8`** (37 files, +3973/−166). All six gates green before the merge: Backend Gate, CodeQL
      (actions / javascript-typescript / python), GitGuardian. Merging to `test` deploys nothing (the SPA
      deploys from `main`; no SAM paths were touched). Remaining: the four 7.2 browser checks, then ONE
      `test → main` promotion PR — that merge is the production deploy via `deploy-frontend.yml` (SPA **and**
      docs) and needs the owner's explicit per-PR approval. No hand-typed deploy.
- [x] 8.4 **Promote is deferred to the combined session-hardening release** (owner, 2026-12-10): one
      `test → main` PR ships this spec together with the rest of the programme — do not promote alone.
      After that PROD verification: mark this spec `Complete` + archive per steering `40`, and update
      `.kiro/specs/myBacklog/_archive/session-hardening.md` so A1/A5 read "shipped → this spec". **Done
      (2026-12-27)** — promoted in PR #388 (`test → main`, merge commit `91e98482`); the SPA + docs went
      live in `deploy-frontend.yml` run `52114549809`. The A1/A5 code was already on `main` through the
      earlier combined promote (#385 — `cbd5f92f` + `aaaf44f4`); production runs the in-code defaults
      (60 min idle / 5 min warn / 24 h ceiling) exactly as design §13 states. Spec marked `Complete`,
      archived to `.kiro/specs/Common/_archive/app-session-idle/` (`.config.kiro` `status: done`), and
      `session-hardening.md` §B.0/§B.1 now read "shipped → this spec".

## Definition of done

- [x] R1–R9 each covered by a test or the manual matrix; design §11 table fully green. **Verified
      2026-12-27** — the five idle/guard/banner suites: **92 passed** (`config/sessionPolicy.test.ts`,
      `services/__tests__/idleSession.test.ts`, `hooks/__tests__/useIdleSession.test.ts`,
      `components/IdleSessionGuard.test.tsx` 9, `components/IdleWarningBanner.test.tsx` 10); every layer
      of the design §11 table is exercised.
- [x] No regression in `AuthContext`, `UserMenu`, `ZZPTripQuick` or the login-gate tests. **Verified
      2026-12-27** — `AuthContext` 11 + `UserMenu` 26 + `ZZPTripQuick` 12 + `.gps` 6 + `.draft` 7 =
      **76 passed**, and `__tests__/Login.test.tsx` **10 passed**.
- [x] `nl`/`en` key parity; zero hardcoded strings. **Verified 2026-12-27** — `src/i18n.test.ts` **14
      passed** (parity); 6.2 records no hardcoded user-visible string in the new components.
- [x] Manual matrix (local, `.env.local` shortened threshold) signed off, then promoted to `main`.
      **Signed off by the owner 2026-12-10** (7.2; the two residual browser-only rows are recorded
      there), **promoted 2026-12-27** in PR #388 (merge commit `91e98482`).