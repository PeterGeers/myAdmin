/**
 * Draft access for pages rendered inside the idle guard.
 *
 * The idle hook owns the *policy* (only the road route preserves drafts) and the debounce; a page
 * only declares its form. `null` means "no guard in the tree" (unit tests, isolated renders), so
 * callers must use optional chaining — the page then simply works without draft persistence.
 *
 * @module hooks/useIdleSessionDraft
 */

import { createContext, useContext } from 'react';

export interface IdleSessionDraftApi {
  /** Persist the form (debounced inside the idle hook). */
  saveDraft: (form: unknown) => void;
  /** Read the persisted form, or `null` when there is none / it is stale. */
  loadDraft: () => unknown;
  /** Drop the persisted form (successful submit, reset, sign-out). */
  clearDraft: () => void;
}

export const IdleSessionDraftContext = createContext<IdleSessionDraftApi | null>(null);

export function useIdleSessionDraft(): IdleSessionDraftApi | null {
  return useContext(IdleSessionDraftContext);
}