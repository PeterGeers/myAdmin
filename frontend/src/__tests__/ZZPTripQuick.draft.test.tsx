/**
 * ZZPTripQuick — road-route draft preservation (`Common/app-session-idle` R4).
 *
 * Covers: restore on mount + notice, malformed draft ignored, save on change (not for a pristine
 * form), clear on a successful submit, keep on a backend rejection. The idle hook is mocked — the
 * policy/debounce/storage live there and are covered by `useIdleSession.test.ts`.
 */

import { vi, describe, it, expect, beforeEach } from 'vitest';
import ZZPTripQuick, { isTripQuickDraft, type TripQuickDraft } from '../pages/ZZPTripQuick';
import { createTrip, getTrips } from '../services/tripService';
import { getVehicles } from '../services/vehicleService';
import { getRoutePresets } from '../services/routePresetService';
import type { Vehicle, Trip } from '../types/zzpTrips';
import { render, screen, fireEvent, waitFor, act } from '@/test-utils';

// --- Service mocks (vitest hoists vi.mock/vi.hoisted above the imports) ------
vi.mock('../services/tripService', () => ({
  createTrip: vi.fn(),
  getTrips: vi.fn(),
}));
vi.mock('../services/vehicleService', () => ({
  getVehicles: vi.fn(),
}));
vi.mock('../services/routePresetService', () => ({
  getRoutePresets: vi.fn(),
}));

// The guard supplies this in the real app; here it is a controllable double.
const mockDraftApi = vi.hoisted(() => ({
  saveDraft: vi.fn(),
  loadDraft: vi.fn<() => unknown>(() => null),
  clearDraft: vi.fn(),
}));
vi.mock('../hooks/useIdleSessionDraft', () => ({ useIdleSessionDraft: () => mockDraftApi }));

const mockCreateTrip = vi.mocked(createTrip);
const mockGetTrips = vi.mocked(getTrips);
const mockGetVehicles = vi.mocked(getVehicles);
const mockGetRoutePresets = vi.mocked(getRoutePresets);

const vehicle: Vehicle = {
  id: 1,
  license_plate: 'AB-12-CD',
  make: 'Volkswagen',
  model: 'Transporter',
  year_built: 2020,
  vin: null,
  vehicle_type: 'business',
  odometer_unit: 'km',
  owner_lease_company: null,
  start_odometer: 10000,
  start_date: '2024-01-01',
  is_active: true,
};

const savedTrip: Trip = {
  id: 7,
  vehicle_id: 1,
  trip_date: '2024-06-01',
  start_time: null,
  end_time: null,
  start_address: 'Dorpsstraat 1',
  end_address: 'Kerkweg 2',
  start_odometer: 10000,
  end_odometer: 10025,
  distance_km: 25,
  trip_category: 'Zakelijk',
  trip_purpose: 'Klantbezoek',
  route_description: null,
  client_name: 'ACME',
  project_name: null,
  notes: null,
  is_gap_fill: false,
  is_cancelled: false,
  version: 1,
};

const validDraft: TripQuickDraft = {
  selectedVehicleId: 1,
  selectedPresetId: null,
  startOdometer: '10000',
  endOdometer: '10025',
  startAddress: 'Dorpsstraat 1',
  endAddress: 'Kerkweg 2',
  tripCategory: 'Zakelijk',
  tripPurpose: 'Klantbezoek',
  clientName: 'ACME',
};

async function renderPage(): Promise<void> {
  await act(async () => {
    render(<ZZPTripQuick />);
  });
  await waitFor(() => {
    expect(screen.getByLabelText('Eind km-stand')).toBeInTheDocument();
  });
}

beforeEach(() => {
  vi.clearAllMocks();
  mockDraftApi.loadDraft.mockReturnValue(null);
  mockGetVehicles.mockResolvedValue({ success: true, data: [vehicle] });
  mockGetRoutePresets.mockResolvedValue({ success: true, data: [] });
  mockGetTrips.mockResolvedValue({ success: true, data: [] });
  mockCreateTrip.mockResolvedValue({ success: true, data: savedTrip });
});

describe('draft shape guard', () => {
  it('accepts a complete draft and rejects a partial/typed-wrong one', () => {
    expect(isTripQuickDraft(validDraft)).toBe(true);
    expect(isTripQuickDraft({ ...validDraft, startOdometer: 10000 })).toBe(false);
    expect(isTripQuickDraft({ startOdometer: '10000' })).toBe(false);
    expect(isTripQuickDraft(null)).toBe(false);
  });
});

describe('ZZPTripQuick draft', () => {
  it('does not persist a pristine form on open', async () => {
    await renderPage();
    expect(mockDraftApi.saveDraft).not.toHaveBeenCalled();
  });

  it('restores a saved draft and shows the notice', async () => {
    mockDraftApi.loadDraft.mockReturnValue(validDraft);

    await renderPage();

    expect(screen.getByTestId('trip-draft-restored')).toBeInTheDocument();
    expect(screen.getByLabelText('Klant')).toHaveValue('ACME');
    // The restored values must win over the automatic vehicle pre-fill.
    expect(screen.getByLabelText('Eind km-stand')).toHaveValue('10025');
  });

  it('ignores a malformed draft instead of half-applying it', async () => {
    mockDraftApi.loadDraft.mockReturnValue({ startOdometer: 10000 });

    await renderPage();

    expect(screen.queryByTestId('trip-draft-restored')).toBeNull();
    expect(screen.getByLabelText('Klant')).toHaveValue('');
  });

  it('saves on change once the form has content', async () => {
    await renderPage();

    fireEvent.change(screen.getByLabelText('Klant'), { target: { value: 'ACME' } });

    expect(mockDraftApi.saveDraft).toHaveBeenCalledWith(
      expect.objectContaining({ clientName: 'ACME' }),
    );
  });

  it('clears the draft after a successful submit', async () => {
    mockDraftApi.loadDraft.mockReturnValue(validDraft);
    await renderPage();

    fireEvent.click(screen.getByRole('button', { name: /REGISTREER RIT/i }));

    await waitFor(() => {
      expect(mockCreateTrip).toHaveBeenCalled();
    });
    expect(mockDraftApi.clearDraft).toHaveBeenCalledTimes(1);
    expect(screen.queryByTestId('trip-draft-restored')).toBeNull();
  });

  it('keeps the draft when the backend rejects the trip', async () => {
    mockDraftApi.loadDraft.mockReturnValue(validDraft);
    mockCreateTrip.mockResolvedValue({ success: false, data: savedTrip, error: 'Terugrit niet toegestaan' });
    await renderPage();

    fireEvent.click(screen.getByRole('button', { name: /REGISTREER RIT/i }));

    await waitFor(() => {
      expect(mockCreateTrip).toHaveBeenCalled();
    });
    expect(mockDraftApi.clearDraft).not.toHaveBeenCalled();
    expect(screen.getByTestId('trip-draft-restored')).toBeInTheDocument();
  });
});