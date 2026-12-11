/**
 * Device mode (B4b — the paired-device edge).
 *
 * A React context, not a flag on the page: `/zzp/device` renders the **existing** Quick Trip
 * component inside a `DeviceModeProvider`, and the component asks `useDeviceMode()` what to do.
 * In the app the provider is absent, so `useDeviceMode()` returns `null` and the logged-in path is
 * byte-identical — device mode cannot leak into a normal session.
 *
 * Reference: .kiro/specs/ZZP/rittenregistratie-device-edge/design.md §4, requirements §12
 */

import { createContext, useContext } from 'react';
import type { DeviceContext, DeviceTripInput, DeviceTripResult } from '../services/deviceTripService';
import type { UseDeviceTripQueue } from './useDeviceTripQueue';

/** What the paired phone supplies to the shared form. */
export interface DeviceModeValue {
  /** The credential this phone holds. */
  token: string;
  /** Prefill data for the token's own vehicle (never another one). */
  context: DeviceContext;
  /** The offline queue: count + manual "send now". */
  queue: UseDeviceTripQueue;
  /**
   * Save one trip. Resolves with the result, or `null` when the entry was **queued** instead
   * (network failure) — the caller tells the driver "saved locally, will retry".
   */
  save: (input: Omit<DeviceTripInput, 'client_uuid'>) => Promise<DeviceTripResult | null>;
  /** Re-read the context (after a save, so the next entry starts at the new reading). */
  refreshContext: () => Promise<void>;
}

export const DeviceModeContext = createContext<DeviceModeValue | null>(null);

/** The device mode value, or `null` when this is the normal, logged-in app. */
export function useDeviceMode(): DeviceModeValue | null {
  return useContext(DeviceModeContext);
}
