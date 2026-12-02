import { describe, it, expect, vi, afterEach } from 'vitest';
import { formatAddressLine, reverseGeocode } from './geocodingService';

/** A real Nominatim `display_name` for a Dutch street address. */
const DUTCH_DISPLAY_NAME =
  '5, Beemstraat, Noord, Hoofddorp, Haarlemmermeer, Noord-Holland, Nederland, 2131 ZA, Nederland';

const originalFetch = globalThis.fetch;

/** Replace `fetch` with a one-shot stub returning `body` as JSON. */
function stubFetch(body: unknown): ReturnType<typeof vi.fn> {
  const fn = vi.fn().mockResolvedValue({ json: async () => body });
  (globalThis as unknown as { fetch: unknown }).fetch = fn;
  return fn;
}

afterEach(() => {
  (globalThis as unknown as { fetch: unknown }).fetch = originalFetch;
  vi.clearAllMocks();
});

describe('reverseGeocode', () => {
  it('calls the Nominatim reverse endpoint with the coordinate, nl labels and the policy User-Agent', async () => {
    const fetchMock = stubFetch({ display_name: DUTCH_DISPLAY_NAME });

    await reverseGeocode(52.3676, 4.9041);

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledWith(
      'https://nominatim.openstreetmap.org/reverse?format=json&lat=52.3676&lon=4.9041&accept-language=nl',
      { headers: { 'User-Agent': 'myAdmin/1.0' } },
    );
  });

  it('parses the Dutch address parts out of display_name', async () => {
    stubFetch({ display_name: DUTCH_DISPLAY_NAME });

    await expect(reverseGeocode(52.3676, 4.9041)).resolves.toEqual({
      street: 'Beemstraat',
      housenumber: '5',
      postalcode: '2131 ZA',
      city: 'Hoofddorp',
    });
  });

  it('tolerates the spacing Nominatim uses between the comma-separated parts', async () => {
    stubFetch({ display_name: '12,Damrak,Centrum,Amsterdam,,Noord-Holland,Nederland,1012 LG,Nederland' });

    await expect(reverseGeocode(52.37, 4.89)).resolves.toEqual({
      street: 'Damrak',
      housenumber: '12',
      postalcode: '1012 LG',
      city: 'Amsterdam',
    });
  });

  it('returns null when Nominatim finds nothing (no display_name)', async () => {
    stubFetch({});
    await expect(reverseGeocode(0, 0)).resolves.toBeNull();
  });

  it('returns null for an empty display_name', async () => {
    stubFetch({ display_name: '' });
    await expect(reverseGeocode(0, 0)).resolves.toBeNull();
  });

  it('propagates a transport failure so the caller can show its own copy', async () => {
    (globalThis as unknown as { fetch: unknown }).fetch = vi
      .fn()
      .mockRejectedValue(new Error('offline'));

    await expect(reverseGeocode(0, 0)).rejects.toThrow('offline');
  });
});

describe('formatAddressLine', () => {
  it('composes the single line the "Naar" field shows', () => {
    expect(
      formatAddressLine({
        street: 'Beemstraat',
        housenumber: '5',
        postalcode: '2131 ZA',
        city: 'Hoofddorp',
      }),
    ).toBe('Beemstraat 5, 2131 ZA Hoofddorp');
  });

  it('keeps the moved composition verbatim when a part is missing (no behaviour change)', () => {
    // The component used to interpolate the same template; an absent postal code therefore
    // leaves the double space it always did. Pinned so a "tidy-up" is a visible decision.
    expect(
      formatAddressLine({ street: 'Damrak', housenumber: '1', postalcode: '', city: 'Amsterdam' }),
    ).toBe('Damrak 1,  Amsterdam');
  });
});
