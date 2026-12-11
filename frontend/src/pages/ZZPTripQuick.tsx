// mobile-exempt: mobile-first quick-entry form (maxW=500px, minH 44px tap targets) — no wide element.
import React, { useState, useEffect, useRef, useCallback } from 'react';
import {
  Box,
  Flex,
  Button,
  Text,
  Select,
  VStack,
  HStack,
  FormControl,
  FormLabel,
  FormErrorMessage,
  Input,
  useToast,
  Spinner,
} from '@chakra-ui/react';
import { useTranslation } from 'react-i18next';
import { createTrip, getTrips } from '../services/tripService';
import { getVehicles } from '../services/vehicleService';
import { getRoutePresets } from '../services/routePresetService';
import { useIdleSessionDraft } from '../hooks/useIdleSessionDraft';
import { useDeviceMode } from '../hooks/useDeviceMode';
import { useQuickTripGeolocation } from '../hooks/useQuickTripGeolocation';
import type { Vehicle, Trip, RoutePreset } from '../types/zzpTrips';
import { RoutePresetCards } from '../components/zzp/RoutePresetCards';
import DeviceTripGate from '../components/zzp/DeviceTripGate';
import { samePresetIds, sameVehicles, toVehicle } from './ZZPTripQuick.context';
import {
  hasDraftContent,
  isTripQuickDraft,
  type TripQuickDraft,
} from './ZZPTripQuick.draft';

// Re-exported so existing imports (`__tests__/ZZPTripQuick.draft.test.tsx`) keep resolving.
export { hasDraftContent, isTripQuickDraft, type TripQuickDraft } from './ZZPTripQuick.draft';


/**
 * Mobile-optimized quick trip entry page.
 * Standalone layout — no sidebar, minimal chrome.
 * Designed for fast one-handed trip registration.
 */
const ZZPTripQuick: React.FC = () => {
  const toast = useToast();
  const { t: tDevice } = useTranslation('zzp');

  // B4b: set only while this page renders outside AuthProvider (the paired phone). `null` means the
  // normal, logged-in page — device mode adds the credential, never a second form: the fields, their
  // order and the controls below are the same in both modes (parity approved 2026-12-11).
  const device = useDeviceMode();
  const isDeviceMode = device !== null;
  /** The app's own lists; on a paired phone the edge supplies the tenant's (same control either way). */
  const categoryOptions = device?.context?.trip_categories.length
    ? device.context.trip_categories
    : ['Zakelijk', 'Woon-werk', 'Privé'];
  const purposeOptions = device?.context?.trip_purposes.length
    ? device.context.trip_purposes
    : ['Klantbezoek', 'Vergadering', 'Materiaal ophalen', 'Overig'];

  // i18n keys under trips.* namespace (NL default)
  const trips = {
    getLocation: 'GPS',
    gettingLocation: 'GPS ophalen...',
    locationError: 'Kon locatie niet bepalen',
    locationPermissionDenied: 'Locatie toegang afgewezen',
    noAddressFound: 'Geen adres gevonden voor deze locatie',
    startAddressFromLastTrip: 'Vertrekadres automatisch ingevuld uit vorige rit',
    draftRestored: 'Concept hersteld',
  }
  const endOdometerRef = useRef<HTMLInputElement>(null);

  // Data state
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [presets, setPresets] = useState<RoutePreset[]>([]);
  const [selectedVehicleId, setSelectedVehicleId] = useState<number | null>(null);
  const [lastTrip, setLastTrip] = useState<Trip | null>(null);

  // Form state
  const [startOdometer, setStartOdometer] = useState<string>('');
  const [endOdometer, setEndOdometer] = useState<string>('');
  const [startAddress, setStartAddress] = useState<string>('');
  const [endAddress, setEndAddress] = useState<string>('');
  const [tripCategory, setTripCategory] = useState<string>('Zakelijk');
  const [tripPurpose, setTripPurpose] = useState<string>('');
  const [clientName, setClientName] = useState<string>('');
  const [selectedPresetId, setSelectedPresetId] = useState<number | null>(null);

  // Validation state
  const [klantError, setKlantError] = useState<string | null>(null);

  // UI state
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  // Idle-session draft (R4): the guard supplies it, the policy enables it on this page only.
  const draftApi = useIdleSessionDraft();
  const draftApiRef = useRef(draftApi);
  draftApiRef.current = draftApi;
  const draftHydratedRef = useRef(false);
  // A restored draft is the user's own typing: suppress the automatic vehicle pre-fill for the
  // rest of this visit so it cannot overwrite it (R4.3).
  const draftWasRestoredRef = useRef(false);
  // True only once the user has actually edited a field (see the root Box `onChange`).
  const userEditedRef = useRef(false);
  const [draftRestored, setDraftRestored] = useState(false);

  // Restore an in-progress trip saved before a sign-out. Runs once, on mount, so it can never
  // overwrite input the user typed afterwards (R4.3).
  useEffect(() => {
    if (draftHydratedRef.current) return;
    draftHydratedRef.current = true;
    // Device mode has no session and no draft: the offline queue replaces it (requirements §4).
    if (device) return;

    const saved = draftApiRef.current?.loadDraft();
    if (!isTripQuickDraft(saved)) return;

    draftWasRestoredRef.current = true;
    setSelectedVehicleId(saved.selectedVehicleId);
    setSelectedPresetId(saved.selectedPresetId);
    setStartOdometer(saved.startOdometer);
    setEndOdometer(saved.endOdometer);
    setStartAddress(saved.startAddress);
    setEndAddress(saved.endAddress);
    setTripCategory(saved.tripCategory || 'Zakelijk');
    setTripPurpose(saved.tripPurpose);
    setClientName(saved.clientName);
    setDraftRestored(true);
  }, [device]);

  // Persist on change (debounced inside the hook). Skipped while submitting so the post-submit
  // reset cannot immediately re-create a draft, and skipped for a pristine form.
  useEffect(() => {
    if (!draftHydratedRef.current || !userEditedRef.current || submitting) return;
    // Device mode persists to the offline queue, never to the session draft.
    if (device) return;
    const draft: TripQuickDraft = {
      selectedVehicleId,
      selectedPresetId,
      startOdometer,
      endOdometer,
      startAddress,
      endAddress,
      tripCategory,
      tripPurpose,
      clientName,
    };
    if (!hasDraftContent(draft)) return;
    draftApiRef.current?.saveDraft(draft);
  }, [
    selectedVehicleId,
    selectedPresetId,
    startOdometer,
    endOdometer,
    startAddress,
    endAddress,
    tripCategory,
    tripPurpose,
    clientName,
    submitting,
    device,
  ]);

  // Load initial data
  useEffect(() => {
    const loadData = async () => {
      if (device?.context) {
        // Device mode reads the *same* data this screen renders in the app: the token's vehicle as
        // the default, every active vehicle of the administration for the selector, and the tenant's
        // route presets for the one-tap cards. Identical values are kept (a fresh identity would only
        // re-render), so the effect stays idempotent.
        const { vehicle, vehicles: contextVehicles, route_presets: contextPresets } = device.context;
        setVehicles((current) => {
          const next = contextVehicles.map(toVehicle);
          return sameVehicles(current, next) ? current : next;
        });
        setPresets((current) =>
          samePresetIds(current, contextPresets) ? current : contextPresets,
        );
        setSelectedVehicleId((current) => (current === vehicle.id ? current : vehicle.id));
        setLoading((current) => (current ? false : current));
        return;
      }
      if (device) {
        // Handshake not ready yet (checking/unpaired/error): the gate is on screen, not the form —
        // so this page's own loading spinner must not swallow it.
        setLoading((current) => (current ? false : current));
        return;
      }
      try {
        const [vehicleResp, presetResp] = await Promise.all([
          getVehicles(true),
          getRoutePresets(),
        ]);

        const activeVehicles = vehicleResp.data || [];
        setVehicles(activeVehicles);
        setPresets(presetResp.data || []);

        // Auto-select first active vehicle (unless the user's draft already names one)
        if (activeVehicles.length > 0 && !draftWasRestoredRef.current) {
          setSelectedVehicleId(activeVehicles[0].id);
        }
      } catch (err) {
        toast({
          title: 'Fout bij laden',
          description: 'Kan gegevens niet ophalen.',
          status: 'error',
          duration: 4000,
        });
      } finally {
        setLoading(false);
      }
    };

    loadData();
  }, [toast, device]);

  // Fetch last trip when vehicle changes to pre-fill start odometer
  useEffect(() => {
    if (device) {
      // Device mode: the prefill comes from the scoped context on every open (R5.4). The gate holds
      // the screen until `ready`, so a missing context here is simply "not yet".
      const context = device.context;
      if (!context) return;
      setStartOdometer(String(context.last_end_odometer ?? context.vehicle.start_odometer));
      setStartAddress(context.last_end_address ?? '');
      setLastTrip(null);
      return;
    }
    if (!selectedVehicleId || draftWasRestoredRef.current) return;

    const fetchLastTrip = async () => {
      try {
        const resp = await getTrips({ vehicle_id: selectedVehicleId, limit: 1 });
        const trips = resp.data || [];
        if (trips.length > 0) {
          const last = trips[0];
          setLastTrip(last);
          // Wave 2: Auto-fill start address from previous trip end address (NOT GPS)
          if (last && last.end_address) {
            setStartAddress(last.end_address);
          }
          setStartOdometer(String(last.end_odometer));
        } else {
          // No previous trips — use vehicle start_odometer
          const vehicle = vehicles.find((v) => v.id === selectedVehicleId);
          if (vehicle) {
            setStartOdometer(String(vehicle.start_odometer));
          }
          setLastTrip(null);
        }
      } catch {
        // Silently fail — user can enter manually
      }
    };

    fetchLastTrip();
  }, [selectedVehicleId, vehicles, device]);

  const handlePresetSelect = useCallback((preset: RoutePreset, reversed: boolean) => {
    setSelectedPresetId(preset.id);
    const fromAddr = reversed ? preset.to_address : preset.from_address;
    const toAddr = reversed ? preset.from_address : preset.to_address;
    setStartAddress(fromAddr);
    setEndAddress(toAddr);
    if (preset.default_category) setTripCategory(preset.default_category);
    if (preset.default_purpose) setTripPurpose(preset.default_purpose);
    // Pre-fill predicted end odometer from typical distance
    if (preset.typical_distance_km && startOdometer) {
      const predicted = Number(startOdometer) + preset.typical_distance_km;
      setEndOdometer(String(predicted));
    }
  }, [startOdometer]);

  const handleSubmit = async () => {
    // Validation
    if (!selectedVehicleId) {
      toast({ title: 'Selecteer een voertuig', status: 'warning', duration: 3000 });
      return;
    }
    if (!startAddress || !endAddress) {
      toast({ title: 'Selecteer een route of vul adressen in', status: 'warning', duration: 3000 });
      return;
    }
    const startKm = Number(startOdometer);
    const endKm = Number(endOdometer);
    if (!endOdometer || isNaN(endKm) || endKm <= startKm) {
      toast({ title: 'Vul een geldige eind km-stand in', status: 'warning', duration: 3000 });
      return;
    }
    // Required-one validation for category and purpose (Req 10.3, 10.4)
    if (!tripCategory) {
      toast({ title: 'Selecteer een categorie', status: 'warning', duration: 3000 });
      return;
    }
    if (!tripPurpose) {
      toast({ title: 'Selecteer een ritdoel', status: 'warning', duration: 3000 });
      return;
    }
    // Klant length guard (Req 2.4) — retain the entered value, show an error
    const trimmedClientName = clientName.trim();
    if (trimmedClientName.length > 255) {
      setKlantError('Klant mag maximaal 255 tekens bevatten.');
      toast({
        title: 'Klant te lang',
        description: 'Klant mag maximaal 255 tekens bevatten.',
        status: 'warning',
        duration: 3000,
      });
      return;
    }
    setKlantError(null);

    if (device) {
      // Device mode: the same validation as above, but the write goes through the public edge —
      // and a network failure QUEUES the entry instead of losing it (R5.6).
      setSubmitting(true);
      try {
        const result = await device.save({
          trip_date: new Date().toISOString().split('T')[0],
          start_address: startAddress,
          end_address: endAddress,
          start_odometer: startKm,
          end_odometer: endKm,
          trip_category: tripCategory,
          trip_purpose: tripPurpose,
          // The app's own body, field for field (parity): the Klant note and the selected vehicle.
          // The edge validates the vehicle against the token's administration.
          client_name: trimmedClientName === '' ? null : trimmedClientName,
          vehicle_id: selectedVehicleId ?? undefined,
        });

        if (result === null) {
          toast({ title: tDevice('deviceTrips.queued'), status: 'info', duration: 6000 });
        } else {
          toast({
            title: result.duplicate ? tDevice('deviceTrips.sentQueued') : tDevice('deviceTrips.saved'),
            description: `${startAddress} → ${endAddress} (${endKm - startKm} km)`,
            status: 'success',
            duration: 4000,
          });
        }

        // Next entry starts where this one ended: the context was refreshed by the device layer.
        setStartOdometer(String(endKm));
        setEndOdometer('');
        setEndAddress('');
      } catch {
        // Unpaired (401): the shell has already switched to the re-pair screen.
      } finally {
        setSubmitting(false);
      }
      return;
    }

    setSubmitting(true);
    try {
      const tripData: Partial<Trip> = {
        vehicle_id: selectedVehicleId,
        trip_date: new Date().toISOString().split('T')[0],
        start_address: startAddress,
        end_address: endAddress,
        start_odometer: startKm,
        end_odometer: endKm,
        distance_km: endKm - startKm,
        trip_category: tripCategory,
        trip_purpose: tripPurpose,
        // Free-text Klant note; empty input → null (Req 2.3, 2.5)
        client_name: trimmedClientName === '' ? null : trimmedClientName,
      };

      const resp = await createTrip(tripData);

      // The HTTP layer resolves (does not throw) on a 4xx/5xx {success:false}
      // body, so a backend rejection surfaces here as a resolved response — NOT
      // as a thrown error. Inspect `success` before reporting a save: otherwise
      // a rejected (e.g. return) leg would falsely show success and the form
      // reset below would discard the user's entry (silent data loss).
      if (!resp.success) {
        toast({
          title: 'Rit niet opgeslagen',
          description:
            resp.error ||
            'De rit kon niet worden opgeslagen. Controleer de gegevens en probeer opnieuw.',
          status: 'error',
          duration: 5000,
        });
        // Keep the form intact (no reset, no odometer advance) so the trip can
        // be corrected and retried.
        return;
      }

      toast({
        title: 'Rit geregistreerd!',
        description: `${startAddress} → ${endAddress} (${endKm - startKm} km)`,
        status: 'success',
        duration: 4000,
      });

      // Reset form for next trip
      setStartOdometer(String(endKm));
      setEndOdometer('');

      // Wave 2: Attempt to auto-fill start address from last trip
      const fetchLastAndPrefill = async () => {
        if (!selectedVehicleId) return;
        try {
          const resp = await getTrips({ vehicle_id: selectedVehicleId, limit: 1 });
          const trips = resp.data || [];
          if (trips.length > 0) {
            const last = trips[0];
            if (last && last.end_address) {
              setStartAddress(last.end_address);
            }
          }
        } catch {
          // Silently fail — user can manually enter
        }
      };

      await fetchLastAndPrefill();

      // Clear remaining fields after saving
      setEndOdometer('');
      setEndAddress('');
      setClientName('');
      setKlantError(null);
      setSelectedPresetId(null);

      // The trip is in the ledger now — the draft has done its job (R4.4).
      draftApiRef.current?.clearDraft();
      userEditedRef.current = false;
      setDraftRestored(false);
    } catch (err) {
      toast({
        title: 'Fout bij registreren',
        description: 'Probeer opnieuw.',
        status: 'error',
        duration: 4000,
      });
    } finally {
      setSubmitting(false);
    }
  };
  // GPS fills the To field only (R5.5); the handler lives in its own hook so this page stays a
  // form. Same behaviour as before the extraction, including the 1 req/s debounce.
  const { fetchLocation: haalLocatieOp, fetchingLocation: fetchingLoc } = useQuickTripGeolocation({
    onAddress: setEndAddress,
    toast,
    labels: trips,
  });



  const goBack = () => {
    // Navigate back — in this SPA, we rely on window.history
    window.history.back();
  };

  if (loading) {
    return (
      <Box p={4} bg="gray.800" color="white" minH="100vh" display="flex" alignItems="center" justifyContent="center">
        <VStack spacing={4}>
          <Spinner size="lg" color="orange.400" />
          <Text color="gray.400">Laden...</Text>
        </VStack>
      </Box>
    );
  }

  // The paired phone's own states (checking / unpaired / error) belong to this page — there is no
  // second entry page. The form below renders only once the handshake is `ready`.
  if (device && device.state !== 'ready') {
    return <DeviceTripGate state={device.state} onRetry={device.retry} />;
  }

  // Any child input/select change is real user input; the programmatic pre-fill below does not fire
  // a change event, so a merely prefilled form is never persisted as a draft (R4.3).
  return (
    <Box
      p={4}
      bg="gray.800"
      color="white"
      minH="100vh"
      maxW="500px"
      mx="auto"
      onChange={() => {
        userEditedRef.current = true;
      }}
    >
      {/* Header - minimal */}
      <Flex align="center" mb={4}>
        <Button
          variant="ghost"
          color="gray.300"
          onClick={goBack}
          minH="44px"
          _hover={{ bg: 'gray.700' }}
        >
          ← Terug
        </Button>
        <Text fontSize="lg" fontWeight="bold" ml={2} color="orange.400">
          Rittenregistratie
        </Text>
      </Flex>

      {/* Vehicle — the same control in both modes; a paired phone gets its token's vehicle from the
          context as the default option, the rest of the administration's vehicles beside it. */}
      <Select
        mb={4}
        bg="gray.700"
        borderColor="gray.600"
        color="white"
        value={selectedVehicleId ?? ''}
        onChange={(e) => setSelectedVehicleId(Number(e.target.value))}
        minH="44px"
        aria-label="Selecteer voertuig"
      >
        {vehicles.map((v) => (
          <option key={v.id} value={v.id} style={{ background: '#2D3748' }}>
            {v.license_plate} {v.make ? `— ${v.make} ${v.model || ''}` : ''}
          </option>
        ))}
      </Select>

      {/* Draft restored after a re-authentication (R4.3) — non-blocking, dismissable */}
      {draftRestored && (
        <HStack
          bg="blue.900"
          borderRadius="md"
          px={3}
          py={2}
          mb={3}
          justify="space-between"
          data-testid="trip-draft-restored"
        >
          <Text fontSize="sm" color="blue.100">
            {trips.draftRestored}
          </Text>
          <Button
            size="sm"
            variant="ghost"
            colorScheme="blue"
            minH="44px"
            onClick={() => setDraftRestored(false)}
          >
            OK
          </Button>
        </HStack>
      )}

      {/* Route presets — the same one-tap cards as in the app; on a paired phone the presets come
          from the context (the edge returns the tenant's). */}
      <Text fontSize="sm" color="gray.400" mb={2}>
        Snelkeuze route
      </Text>
      <RoutePresetCards
        presets={presets}
        onSelect={handlePresetSelect}
        selectedId={selectedPresetId}
      />

      {/* Offline queue: how many entries are waiting plus a manual "send now" (R5.6). */}
      {isDeviceMode && device.queue.count > 0 && (
        <HStack
          bg="orange.900"
          borderRadius="md"
          px={3}
          py={2}
          mb={3}
          justify="space-between"
          data-testid="device-queue-chip"
        >
          <Text fontSize="sm" color="orange.100">
            {tDevice('deviceTrips.queuedCount', { count: device.queue.count })}
          </Text>
          <Button
            size="sm"
            variant="ghost"
            colorScheme="orange"
            minH="44px"
            onClick={() => void device.queue.sendNow()}
          >
            {tDevice('deviceTrips.sendNow')}
          </Button>
        </HStack>
      )}

      {/* Form fields */}
      <VStack spacing={3} mt={4} align="stretch">
        {/* Addresses (shown when preset selected or manual entry) */}
        <FormControl>
          <FormLabel fontSize="sm" color="gray.400">
            Route
          </FormLabel>
          <HStack>
            <Input
              value={startAddress}
              onChange={(e) => setStartAddress(e.target.value)}
              placeholder="Van"
              bg="gray.700"
              borderColor="gray.600"
              color="white"
              size="md"
              minH="44px"
            />
            <Input
              value={endAddress}
              onChange={(e) => setEndAddress(e.target.value)}
              placeholder="Naar"
              bg="gray.700"
              borderColor="gray.600"
              color="white"
              size="md"
              minH="44px"
            />
            <Button
              onClick={haalLocatieOp}
              isLoading={fetchingLoc}
              loadingText="GPS..."
              colorScheme="orange"
              variant="outline"
              size="sm"
              minH="44px"
              aria-label="GPS-locatie ophalen voor bestemming"
            >
              GPS
            </Button>
          </HStack>
        </FormControl>

        {/* Odometer */}
        <FormControl>
          <FormLabel fontSize="sm" color="gray.400">
            Km-stand
          </FormLabel>
          <HStack>
            <Input
              value={startOdometer}
              isReadOnly
              bg="gray.900"
              borderColor="gray.600"
              color="gray.300"
              size="lg"
              minH="60px"
              fontSize="2xl"
              aria-label="Start km-stand"
            />
            <Input
              ref={endOdometerRef}
              value={endOdometer}
              onChange={(e) => {
                const val = e.target.value.replace(/\D/g, '');
                if (Number(val) <= 999999) setEndOdometer(val);
              }}
              placeholder="Eind"
              bg="gray.700"
              borderColor="gray.600"
              color="white"
              inputMode="numeric"
              pattern="[0-9]*"
              maxLength={6}
              size="lg"
              minH="60px"
              fontSize="2xl"
              fontWeight="bold"
              aria-label="Eind km-stand"
            />
          </HStack>
          <Flex justify="space-between" align="center" mt={1}>
            {lastTrip && (
              <Text fontSize="xs" color="gray.500">
                Vorige: {lastTrip.end_odometer} km ({lastTrip.end_address})
              </Text>
            )}
            {endOdometer && startOdometer && Number(endOdometer) > Number(startOdometer) && (
              <Text fontSize="2xl" fontWeight="bold" color="orange.300">
                {Number(endOdometer) - Number(startOdometer)} km
              </Text>
            )}
          </Flex>
        </FormControl>

        {/* Category + Purpose */}
        <FormControl>
          <FormLabel fontSize="sm" color="gray.400">
            Categorie & Ritdoel
          </FormLabel>
          <HStack>
            <Select
              value={tripCategory}
              onChange={(e) => setTripCategory(e.target.value)}
              bg="gray.700"
              borderColor="gray.600"
              color="white"
              size="md"
              minH="44px"
              flex={1}
            >
              {categoryOptions.map((option) => (
                <option key={option} value={option} style={{ background: '#2D3748' }}>
                  {option}
                </option>
              ))}
            </Select>
            <Select
              value={tripPurpose}
              onChange={(e) => setTripPurpose(e.target.value)}
              bg="gray.700"
              borderColor="gray.600"
              color="white"
              size="md"
              minH="44px"
              flex={1}
              placeholder="Ritdoel"
            >
              {purposeOptions.map((option) => (
                <option key={option} value={option} style={{ background: '#2D3748' }}>
                  {option}
                </option>
              ))}
            </Select>
          </HStack>
        </FormControl>

        {/* Klant — the same field in both modes (the device sends it; the edge accepts it). */}
        <FormControl isInvalid={!!klantError}>
          <FormLabel fontSize="sm" color="gray.400">
            Klant
          </FormLabel>
          <Input
            value={clientName}
            onChange={(e) => {
              setClientName(e.target.value);
              if (klantError) setKlantError(null);
            }}
            placeholder="Klant (optioneel)"
            bg="gray.700"
            borderColor="gray.600"
            color="white"
            size="md"
            minH="44px"
            maxLength={1000}
            aria-label="Klant"
          />
          {klantError && <FormErrorMessage>{klantError}</FormErrorMessage>}
        </FormControl>
      </VStack>

      {/* Primary action */}
      <Button
        w="full"
        size="lg"
        colorScheme="orange"
        mt={6}
        onClick={handleSubmit}
        isLoading={submitting}
        loadingText="Registreren..."
        minH="56px"
        fontSize="lg"
        fontWeight="bold"
        isDisabled={!endOdometer || !startAddress || !endAddress}
      >
        REGISTREER RIT
      </Button>
    </Box>
  );
};

export default ZZPTripQuick;
