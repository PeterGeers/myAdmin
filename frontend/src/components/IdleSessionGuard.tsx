/**
 * Idle session guard — the boot gate plus the warning dialog.
 *
 * Mounted inside `AppContent`, wrapping the page body, so the boot check completes **before** any
 * authenticated page paints (R1.3, R1.6, R8.4) and the dialog can reuse the app's own `logout`
 * (design §4, D4).
 *
 * @module components/IdleSessionGuard
 */

import { Box, Spinner } from '@chakra-ui/react';
import { useMemo, useRef, useState, type ReactNode } from 'react';
import { useAuth } from '../context/AuthContext';
import { IdleSessionDraftContext, type IdleSessionDraftApi } from '../hooks/useIdleSessionDraft';
import { useIdleSession } from '../hooks/useIdleSession';
import IdleWarningBanner from './IdleWarningBanner';
import SignOutDialog from './SignOutDialog';

export interface IdleSessionGuardProps {
  /** Current page id, for per-page policy resolution (R4.1). */
  currentPage: string | null;
  children: ReactNode;
}

export default function IdleSessionGuard({ currentPage, children }: IdleSessionGuardProps) {
  const { user, isAuthenticated, logout, logoutEverywhere } = useAuth();
  // Scope choice for the banner's explicit "sign out now". The automatic expiry below never sets
  // this: at the deadline there is no one to answer a dialog (R3.4).
  const [scopeOpen, setScopeOpen] = useState(false);

  const session = useIdleSession({
    pageId: currentPage,
    sub: user?.sub ?? '',
    isAuthenticated,
    // `logout()` is fail-closed by contract: it drops local state even when Amplify rejects (R5.5).
    onExpire: () => logout(),
  });

  // Pages read the draft through a stable context value: the ref keeps it referentially constant
  // while always calling the latest hook instance (avoids re-rendering consumers every tick).
  const sessionRef = useRef(session);
  sessionRef.current = session;
  const draftApi = useMemo<IdleSessionDraftApi>(
    () => ({
      saveDraft: (form: unknown) => sessionRef.current.saveDraft(form),
      loadDraft: () => sessionRef.current.loadDraft(),
      clearDraft: () => sessionRef.current.clearDraft(),
    }),
    [],
  );

  // `AppContent` renders <Login/> when unauthenticated; the guard must not add markup there.
  if (!isAuthenticated) return null;

  // Boot check unresolved, or the session just ended but `logout()` is still in flight: show a
  // neutral splash rather than a blank screen or a flash of protected content (R1.3, R5.5).
  if (session.phase === 'checking' || session.phase === 'ended') {
    return (
      <Box
        minH="60vh"
        display="flex"
        alignItems="center"
        justifyContent="center"
        data-testid="idle-session-splash"
        role="status"
        aria-label="Checking session"
      >
        <Spinner size="xl" color="orange.400" thickness="4px" />
      </Box>
    );
  }

  // The banner's "sign out now" is an explicit human action, so it opens the same scope dialog as
  // the user menu (this device / everywhere / cancel) instead of dropping the user silently.
  // Cancelling re-arms the idle timer; the automatic expiry below still signs out with no dialog,
  // because at the deadline there is nobody to answer one (R3.4, R5.2).
  return (
    <IdleSessionDraftContext.Provider value={draftApi}>
      {children}
      <IdleWarningBanner
        open={session.phase === 'warning'}
        reason={session.reason ?? 'idle'}
        deadlineAt={session.deadlineAt}
        onStay={session.staySignedIn}
        onSignOutNow={() => setScopeOpen(true)}
      />
      <SignOutDialog
        isOpen={scopeOpen}
        onClose={() => {
          setScopeOpen(false);
          session.staySignedIn();
        }}
        onSignOutHere={() => {
          setScopeOpen(false);
          logout();
        }}
        onLogoutEverywhere={async () => {
          setScopeOpen(false);
          await logoutEverywhere();
        }}
        testId="idle-sign-out-dialog"
      />
    </IdleSessionDraftContext.Provider>
  );
}