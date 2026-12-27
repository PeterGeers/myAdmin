/**
 * Draft shape and guards for the quick-entry form (extracted from ZZPTripQuick, which re-exports
 * them so existing imports keep resolving).
 *
 * The draft is only the user's own input: vehicles, presets and GPS state are re-fetched, so a
 * persisted draft can never carry stale fleet data (R4.3).
 *
 * Reference: .kiro/specs/Common/_archive/app-session-idle (draft preserved across a sign-out)
 */

/** Form fields persisted by the road-route draft (R4.3). */
export interface TripQuickDraft {
  selectedVehicleId: number | null;
  selectedPresetId: number | null;
  startOdometer: string;
  endOdometer: string;
  startAddress: string;
  endAddress: string;
  tripCategory: string;
  tripPurpose: string;
  clientName: string;
}

const DRAFT_STRING_FIELDS = [
  'startOdometer',
  'endOdometer',
  'startAddress',
  'endAddress',
  'tripCategory',
  'tripPurpose',
  'clientName',
] as const;

/** Shape guard: an unknown/older draft is ignored instead of half-applied. */
export function isTripQuickDraft(value: unknown): value is TripQuickDraft {
  if (typeof value !== 'object' || value === null) return false;
  const draft = value as Record<string, unknown>;
  if (!DRAFT_STRING_FIELDS.every((field) => typeof draft[field] === 'string')) return false;
  return ['selectedVehicleId', 'selectedPresetId'].every(
    (field) => draft[field] === null || typeof draft[field] === 'number',
  );
}

/** A pristine form is not worth persisting (saves would otherwise start on open). */
export function hasDraftContent(draft: TripQuickDraft): boolean {
  return Boolean(
    draft.startOdometer ||
      draft.endOdometer ||
      draft.startAddress ||
      draft.endAddress ||
      draft.clientName,
  );
}
