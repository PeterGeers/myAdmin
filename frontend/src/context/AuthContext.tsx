/**
 * Authentication Context for myAdmin
 * 
 * Provides authentication state management and utilities throughout the app.
 * Uses AWS Amplify for Cognito integration.
 */

import React, { createContext, useContext, useState, useEffect, useRef, useCallback, ReactNode } from 'react';
import { getCurrentUser, signOut } from 'aws-amplify/auth';
import { clearDraft, clearMarks, createResilientStorage, SESSION_MARK_KEYS } from '../services/idleSession';
import {
  getCurrentUserRoles,
  getCurrentUserEmail,
  getCurrentUserName,
  getCurrentUserTenants,
  isAuthenticated as checkAuthenticated,
  hasRole as checkHasRole,
  hasAnyRole as checkHasAnyRole,
  hasAllRoles as checkHasAllRoles,
  validateRoleCombinations,
  type RoleValidation,
  RoleDivergenceError
} from '../services/authService';
import { authenticatedPost } from '../services/apiService';

/**
 * Logout hygiene (spec `Common/cognito-token-hardening` task 4.2 / R6.2): ask the
 * backend to emit `Clear-Site-Data` so the browser purges caches and client-side
 * storage for this origin when a session ends (OWASP *Session Management*).
 * Best-effort — a failed purge must never block the sign-out. Routed through
 * `apiService` (not a raw `fetch`) per the frontend API-call convention.
 */
async function clearClientStorage(): Promise<void> {
  try {
    await authenticatedPost(
      '/api/auth/clear-site-data',
      {},
      { skipAuth: true, headers: { 'X-Clear-Site-Data': '1' } },
    );
  } catch {
    /* best-effort */
  }
}

/**
 * User information from Cognito
 */
export interface User {
  username: string;
  email: string | null;
  name: string | null;
  roles: string[];
  tenants: string[];
  sub: string;
}

/**
 * Authentication context value
 */
interface AuthContextValue {
  // User state
  user: User | null;
  loading: boolean;
  isAuthenticated: boolean;

  // Authentication actions
  logout: () => Promise<void>;
  /** Revokes every session of this user (Amplify `signOut({ global: true })`). User-initiated only. */
  logoutEverywhere: () => Promise<void>;
  refreshUserRoles: () => Promise<void>;
  refreshRolesForTenant: (tenant: string) => Promise<void>;

  // Role checking utilities
  hasRole: (role: string) => boolean;
  hasAnyRole: (roles: string[]) => boolean;
  hasAllRoles: (roles: string[]) => boolean;
  validateRoles: () => RoleValidation;
}

/**
 * Authentication context
 */
const AuthContext = createContext<AuthContextValue | undefined>(undefined);

/**
 * Clear the client-side session state owned by the idle feature: the marks (localStorage) and the
 * road-route draft (sessionStorage). Best-effort — the storage helpers never throw.
 *
 * Called from BOTH sign-out paths, so a draft can never survive into the next user's tab (R4.5,
 * R5.3, R7.4).
 */
function clearSessionState(): void {
  clearMarks(createResilientStorage());
  clearDraft(
    createResilientStorage(() =>
      typeof window === 'undefined' ? undefined : window.sessionStorage,
    ),
  );
}

/**
 * Props for AuthProvider
 */
interface AuthProviderProps {
  children: ReactNode;
}

/**
 * Authentication Provider Component
 * 
 * Wraps the application to provide authentication state and utilities.
 * Automatically checks authentication status on mount and provides
 * methods for login, logout, and role checking.
 */
export function AuthProvider({ children }: AuthProviderProps) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  // Out-of-order guard for rapid tenant switches. A monotonically increasing
  // request id records which role re-resolution was started last; the latest
  // requested tenant is tracked alongside it. When a response resolves, its
  // result is applied only if it is still the most recent request — so a late
  // response for a superseded tenant never overwrites a newer one. This mirrors
  // the cancelled-flag + tenant-at-start idiom in useTenantModules; here the
  // guard is internal so out-of-order is safe even without effect cleanup.
  const roleRequestSeq = useRef(0);
  const latestRequestedTenant = useRef<string | null>(null);

  /**
   * Check current authentication state
   * Fetches user info and roles from Cognito
   */
  const checkAuthState = useCallback(async () => {
    try {
      setLoading(true);

      // Check if user is authenticated
      const authenticated = await checkAuthenticated();
      if (!authenticated) {
        setUser(null);
        return;
      }

      // Get current user info
      const currentUser = await getCurrentUser();
      const email = await getCurrentUserEmail();
      const name = await getCurrentUserName();
      const roles = await getCurrentUserRoles();
      const tenants = await getCurrentUserTenants();

      // Set user state
      setUser({
        username: currentUser.username,
        email: email,
        name: name,
        roles: roles,
        tenants: tenants,
        sub: currentUser.userId
      });
    } catch (error) {
      if (error instanceof RoleDivergenceError) {
        // Fail loud: roles could not be resolved from the authoritative API.
        // Do not silently default to JWT groups; surface the error and keep
        // the user in a fail-closed state (no roles => no access).
        console.error('Role resolution failed (fail-loud):', error);
        setUser(null);
      } else {
        console.error('Failed to check auth state:', error);
        setUser(null);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  /**
   * Check authentication state on mount
   */
  useEffect(() => {
    checkAuthState();
  }, [checkAuthState]);

  /**
   * Adopt a session created in ANOTHER tab.
   *
   * Cognito tokens live in `localStorage`, so another tab signing in already produced a usable
   * session here — but this tab's React state still says "signed out" and shows the login form.
   * Retyping credentials there then fails (the OAuth flow conflicts with the existing session), and
   * only a manual refresh helps. The idle hook seeds the `sub` mark on any tab that becomes
   * authenticated, so that storage write is our cross-tab "signed in" signal (R7).
   */
  useEffect(() => {
    if (typeof window === 'undefined') return;
    const onStorage = (event: StorageEvent): void => {
      if (event.key !== SESSION_MARK_KEYS.sub || !event.newValue) return;
      if (!user) void checkAuthState();
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, [user, checkAuthState]);

  /**
   * Sign out of THIS session only.
   *
   * Amplify's default `signOut()` runs `clientSignOut`, which revokes this session's refresh token
   * server-side — the right semantic for idling out. `{ global: true }` belongs to the explicit
   * "log out everywhere" action: it would also kill a phone mid-trip.
   *
   * Fail-closed (R5.5): marks/draft are cleared in `finally` and local state is dropped even when
   * Amplify rejects, so a network failure cannot leave a usable-looking session on screen.
   */
  const logout = useCallback(async () => {
    try {
      await signOut();
    } catch (error) {
      console.error('Failed to logout:', error);
    } finally {
      // Logout hygiene (task 4.2): purge client storage for this origin.
      await clearClientStorage();
      clearSessionState();
      setUser(null);
    }
  }, []);

  /**
   * Sign out of EVERY session of this user (GlobalSignOut) — the explicit "lost device" action.
   * Same fail-closed cleanup as `logout()` (R5.2, R5.3, R5.5).
   */
  const logoutEverywhere = useCallback(async () => {
    try {
      await signOut({ global: true });
    } catch (error) {
      console.error('Failed to log out everywhere:', error);
    } finally {
      // Logout hygiene (task 4.2): purge client storage for this origin.
      await clearClientStorage();
      clearSessionState();
      setUser(null);
    }
  }, []);

  /**
   * Refresh user roles from Cognito
   * Useful after role assignments change
   */
  const refreshUserRoles = async () => {
    await checkAuthState();
  };

  /**
   * Re-resolve ONLY user.roles for an explicitly supplied tenant.
   *
   * Called when the active tenant changes (in-app switch, no reload) so the
   * menu is gated on the newly selected tenant's effective (merged global +
   * per-tenant) roles. Updates user.roles in place — email/name/tenants/sub are
   * left untouched and there is no intermediate empty state, so a still-valid
   * entry never flickers away. getCurrentUserRoles(tenant) sets X-Tenant from
   * the argument, uses a fresh (no-store) body, and falls back to the JWT
   * cognito:groups on failure, so on error we degrade to global roles rather
   * than clearing the set.
   *
   * Out-of-order guard: the tenant and a sequence number are captured at call
   * start; after the await resolves the result is applied only if this is still
   * the latest request (its seq is the current max and its tenant is still the
   * latest requested), so a late response for a superseded tenant is discarded.
   */
  const refreshRolesForTenant = useCallback(async (tenant: string) => {
    const tenantAtStart = tenant;
    const seq = ++roleRequestSeq.current;
    latestRequestedTenant.current = tenantAtStart;

    try {
      const roles = await getCurrentUserRoles(tenantAtStart);

      // Ignore results for a tenant we've since switched away from.
      if (seq !== roleRequestSeq.current || latestRequestedTenant.current !== tenantAtStart) {
        return;
      }

      setUser(prev => (prev ? { ...prev, roles } : prev));
    } catch (error) {
      if (error instanceof RoleDivergenceError) {
        // Fail loud: do not silently use JWT groups as fallback. Log and
        // leave the previous roles untouched (fail-closed).
        console.error('Role refresh failed (fail-loud):', error);
        return;
      }
      console.error('Failed to refresh roles for tenant:', error);
      return;
    }
  }, []);

  /**
   * Check if user has a specific role
   */
  const hasRole = (role: string): boolean => {
    if (!user || !user.roles) {
      return false;
    }
    return checkHasRole(user.roles, role);
  };

  /**
   * Check if user has any of the specified roles
   */
  const hasAnyRole = (roles: string[]): boolean => {
    if (!user || !user.roles) {
      return false;
    }
    return checkHasAnyRole(user.roles, roles);
  };

  /**
   * Check if user has all of the specified roles
   */
  const hasAllRoles = (roles: string[]): boolean => {
    if (!user || !user.roles) {
      return false;
    }
    return checkHasAllRoles(user.roles, roles);
  };

  /**
   * Validate current user's role combinations
   */
  const validateRoles = (): RoleValidation => {
    if (!user || !user.roles) {
      return {
        isValid: false,
        hasPermissions: false,
        hasTenants: false,
        missingRoles: ['No roles assigned']
      };
    }
    return validateRoleCombinations(user.roles);
  };

  const value: AuthContextValue = {
    user,
    loading,
    isAuthenticated: !!user,
    logout,
    logoutEverywhere,
    refreshUserRoles,
    refreshRolesForTenant,
    hasRole,
    hasAnyRole,
    hasAllRoles,
    validateRoles
  };

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  );
}

/**
 * Hook to use authentication context
 * 
 * @throws Error if used outside of AuthProvider
 * @returns Authentication context value
 * 
 * @example
 * ```tsx
 * function MyComponent() {
 *   const { user, isAuthenticated, hasRole, logout } = useAuth();
 *   
 *   if (!isAuthenticated) {
 *     return <div>Please login</div>;
 *   }
 *   
 *   return (
 *     <div>
 *       <p>Welcome {user.email}</p>
 *       {hasRole('Administrators') && <AdminPanel />}
 *       <button onClick={logout}>Logout</button>
 *     </div>
 *   );
 * }
 * ```
 */
export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);

  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }

  return context;
}
