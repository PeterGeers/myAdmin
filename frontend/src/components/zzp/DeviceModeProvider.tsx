/**
 * Device mode provider (B4b) — the paired phone's plumbing, **not** a page and not a form.
 *
 * The paired phone renders the app's own Quick Trip page at the app's own URL; this provider is what
 * makes that page work without a session: it holds the credential, reads the context (the same data
 * the form renders), owns the offline queue and exposes the handshake `state` so the page can show
 * checking / unpaired / error before the form.
 *
 * It sits outside `AuthProvider` (the `/apply` pattern), so there is no session here by construction
 * — which is exactly what "device mode" means. In the app the provider is absent and the page runs
 * unchanged.
 *
 * Reference: .kiro/specs/ZZP/_archive/rittenregistratie-device-edge/design.md §4, requirements §12
 */

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  DeviceModeContext,
  type DeviceModeState,
  type DeviceModeValue,
} from '../../hooks/useDeviceMode';
import { useDeviceTripQueue } from '../../hooks/useDeviceTripQueue';
import { clearStoredToken, getStoredToken } from '../../services/deviceTokenService';
import {
  DeviceUnpairedError,
  createDeviceTrip,
  getDeviceContext,
  newClientUuid,
  type DeviceContext,
  type DeviceTripInput,
  type DeviceTripResult,
} from '../../services/deviceTripService';

const DeviceModeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [token, setToken] = useState<string | null>(null);
  const [context, setContext] = useState<DeviceContext | null>(null);
  const [state, setState] = useState<DeviceModeState>('checking');

  /** The credential is gone (revoked/expired): forget it and say so. */
  const handleUnpaired = useCallback(() => {
    clearStoredToken();
    setToken(null);
    setContext(null);
    setState('unpaired');
  }, []);

  /** Read the form data. A rejected credential drops the token; anything else is retryable. */
  const loadContext = useCallback(
    async (activeToken: string): Promise<DeviceContext | null> => {
      try {
        const fresh = await getDeviceContext(activeToken);
        setContext(fresh);
        setState('ready');
        return fresh;
      } catch (error) {
        if (error instanceof DeviceUnpairedError) {
          handleUnpaired();
          return null;
        }
        setState('error');
        return null;
      }
    },
    [handleUnpaired],
  );

  /** The handshake: is this phone paired, and can we read the form data? */
  const start = useCallback(() => {
    const stored = getStoredToken();
    if (!stored?.token) {
      setState('unpaired');
      return;
    }
    setToken(stored.token);
    void loadContext(stored.token);
  }, [loadContext]);

  useEffect(() => {
    start();
  }, [start]);

  const queue = useDeviceTripQueue(token, handleUnpaired);

  const save = useCallback(
    async (input: Omit<DeviceTripInput, 'client_uuid'>): Promise<DeviceTripResult | null> => {
      if (!token) {
        handleUnpaired();
        return null;
      }
      const client_uuid = newClientUuid();
      try {
        const result = await createDeviceTrip(token, { ...input, client_uuid });
        // The next entry starts where this one ended.
        void loadContext(token);
        return result;
      } catch (error) {
        if (error instanceof DeviceUnpairedError) {
          handleUnpaired();
          throw error;
        }
        // Network failure: keep the entry — with THIS uuid — and let the queue retry it.
        queue.add({ ...input, client_uuid });
        return null;
      }
    },
    [token, queue, handleUnpaired, loadContext],
  );

  const refreshContext = useCallback(async () => {
    if (token) await loadContext(token);
  }, [token, loadContext]);

  const retry = useCallback(() => {
    setState('checking');
    start();
  }, [start]);

  const value = useMemo<DeviceModeValue>(
    () => ({ state, token, context, queue, save, refreshContext, retry }),
    [state, token, context, queue, save, refreshContext, retry],
  );

  return <DeviceModeContext.Provider value={value}>{children}</DeviceModeContext.Provider>;
};

export default DeviceModeProvider;
