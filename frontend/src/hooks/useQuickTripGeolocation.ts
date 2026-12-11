/**
 * GPS → address for the quick-entry form (extracted from ZZPTripQuick).
 *
 * Fills the **To** field only, by design: the driver's departure point comes from the previous
 * trip, never from where they happen to be standing when they type (requirements R5.5). The
 * Nominatim call itself lives in `services/geocodingService` — no raw fetch in a page.
 */

import { useCallback, useRef, useState } from 'react';
import { formatAddressLine, reverseGeocode } from '../services/geocodingService';

export interface QuickTripGeolocationLabels {
  getLocation: string;
  gettingLocation: string;
  locationError: string;
  locationPermissionDenied: string;
  noAddressFound: string;
}

interface UseQuickTripGeolocationOptions {
  /** Where the resolved address goes — the To field, never the From field. */
  onAddress: (address: string) => void;
  /** Chakra's toast; injected so this hook stays testable without a provider. */
  toast: (options: {
    title: string;
    description?: string;
    status?: 'info' | 'warning' | 'success' | 'error';
    duration?: number;
  }) => unknown;
  labels: QuickTripGeolocationLabels;
}

export function useQuickTripGeolocation({
  onAddress,
  toast,
  labels,
}: UseQuickTripGeolocationOptions): { fetchLocation: () => Promise<void>; fetchingLocation: boolean } {
  const [fetchingLocation, setFetchingLocation] = useState(false);
  const lastCallRef = useRef<number | null>(null);

  const fetchLocation = useCallback(async () => {
    const now = Date.now();
    if (lastCallRef.current && now - lastCallRef.current < 1500) {
      // Debounce: respect Nominatim's 1 request/second limit
      return;
    }
    lastCallRef.current = now;

    if (!navigator.geolocation) {
      toast({ title: labels.locationPermissionDenied, description: labels.getLocation, status: 'error' });
      return;
    }

    setFetchingLocation(true);
    navigator.geolocation.getCurrentPosition(
      async (position) => {
        const { latitude, longitude } = position.coords;
        try {
          const address = await reverseGeocode(latitude, longitude);
          if (address) {
            onAddress(formatAddressLine(address));
          } else {
            toast({ title: labels.locationError, description: labels.noAddressFound, status: 'error' });
          }
        } catch {
          toast({ title: labels.noAddressFound, description: labels.getLocation, status: 'error' });
        } finally {
          setFetchingLocation(false);
        }
      },
      (error) => {
        if (error.code === 1) {
          toast({ title: labels.locationPermissionDenied, description: labels.getLocation, status: 'error' });
        } else {
          toast({ title: labels.locationError, description: labels.getLocation, status: 'error' });
        }
        setFetchingLocation(false);
      },
      { enableHighAccuracy: true, timeout: 10000 },
    );
  }, [onAddress, toast, labels]);

  return { fetchLocation, fetchingLocation };
}
