/**
 * Reverse-geocoding service - coordinates -> a Dutch postal address.
 *
 * Backed by Nominatim (OpenStreetMap). Like `publicLandingService`, this is a
 * THIRD-PARTY, cross-origin request that deliberately does NOT go through
 * `apiService`: `apiService` prepends the Flask `API_BASE_URL` and attaches JWT /
 * tenant headers, both of which are wrong here (and would hand our auth header to a
 * third party). Keeping the one `fetch(` in the service layer preserves the
 * frontend's "no raw fetch outside src/services/" guard (eslint.config.mjs).
 *
 * Nominatim usage policy (https://operations.osmfoundation.org/policies/nominatim/):
 * a descriptive `User-Agent` is REQUIRED, callers must stay at or below 1 request per
 * second (the trip page debounces at 1.5s), and results must not be bulk-collected.
 *
 * Extracted VERBATIM from `pages/ZZPTripQuick.tsx` (code-quality-fixes-2026-12-01 task
 * 7). The field indices below are the Nominatim `display_name` layout for a Dutch
 * address, not arbitrary constants.
 */

/** Nominatim reverse endpoint (JSON, Dutch labels). */
const NOMINATIM_REVERSE_URL = 'https://nominatim.openstreetmap.org/reverse';

/** Descriptive User-Agent required by the Nominatim usage policy. */
const NOMINATIM_USER_AGENT = 'myAdmin/1.0';

/** The parts of a Dutch address the trip form's single "Naar" field needs. */
export interface ReverseGeocodedAddress {
  street: string;
  housenumber: string;
  postalcode: string;
  city: string;
}

/** The only part of the Nominatim JSON body this module reads. */
interface NominatimReverseResponse {
  display_name?: string | null;
}

/**
 * Reverse-geocode a coordinate to its Dutch address parts.
 *
 * @param latitude  WGS84 latitude from `navigator.geolocation`.
 * @param longitude WGS84 longitude from `navigator.geolocation`.
 * @returns the parsed address parts, or `null` when Nominatim returns no
 *   `display_name` (nothing found there); the caller shows its "no address" hint.
 * @throws whatever `fetch` / `res.json()` throws (offline, blocked, non-JSON);
 *   the caller owns the user-facing copy for that case.
 */
export async function reverseGeocode(
  latitude: number,
  longitude: number,
): Promise<ReverseGeocodedAddress | null> {
  const url = `${NOMINATIM_REVERSE_URL}?format=json&lat=${latitude}&lon=${longitude}&accept-language=nl`;
  const res = await fetch(url, { headers: { 'User-Agent': NOMINATIM_USER_AGENT } });
  const data = (await res.json()) as NominatimReverseResponse;
  if (!data?.display_name) return null;
  // A Dutch `display_name` reads
  //   "5, Beemstraat, Noord, Hoofddorp, ..., 2131 ZA, Nederland"
  //    ^0  ^1             ^3            ^7
  const parts = data.display_name.split(/,\s*/);
  return {
    street: parts[1] || '',
    housenumber: parts[0] || '',
    postalcode: parts[7] || '',
    city: parts[3] || '',
  };
}

/** Compose the single line the "Naar" field shows ("Street 5, 2131 ZA City"). */
export function formatAddressLine(address: ReverseGeocodedAddress): string {
  return `${address.street} ${address.housenumber}, ${address.postalcode} ${address.city}`.trim();
}
