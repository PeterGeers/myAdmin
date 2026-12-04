/**
 * Tests for the application-form builder's ONE loader (code-quality 2026-12-03 task 21).
 *
 * The hook owns the fetch/seed SEQUENCE; the component owns the state. What matters here is what
 * each setter receives (stored slug/prefix + their drafts, the reconstructed overlay + its
 * baseline, the look-and-feel split) and the two failure postures: a failed field-config read is an
 * ERROR, a failed look-and-feel read is FAIL-OPEN (Layer-2 defaults, authoring never blocked).
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { getLookAndFeelSettings } from '../../../services/members/membersConfigApi';
import { getMembersFieldConfig } from '../../../services/membersConfigService';
import { mailConfigToShellValues } from './applicationShellForm';
import { flatViewToOverlay } from './flatViewToOverlay';
import { useApplicationFormLoad, type ApplicationFormLoadDeps } from './useApplicationFormLoad';

vi.mock('../../../services/members/membersConfigApi', () => ({
  getLookAndFeelSettings: vi.fn(),
}));
vi.mock('../../../services/membersConfigService', () => ({
  getMembersFieldConfig: vi.fn(),
}));
vi.mock('./flatViewToOverlay', () => ({ flatViewToOverlay: vi.fn() }));
vi.mock('./applicationShellForm', () => ({ mailConfigToShellValues: vi.fn() }));

const mockFields = vi.mocked(getMembersFieldConfig);
const mockLf = vi.mocked(getLookAndFeelSettings);
const mockOverlay = vi.mocked(flatViewToOverlay);
const mockShell = vi.mocked(mailConfigToShellValues);

function makeSetters() {
  return {
    setLoading: vi.fn(),
    setError: vi.fn(),
    setSavedSincePublish: vi.fn(),
    setFieldConfig: vi.fn(),
    setOverlay: vi.fn(),
    setBaseline: vi.fn(),
    setShell: vi.fn(),
    setShellBaseline: vi.fn(),
    setStoredSlug: vi.fn(),
    setStoredPrefix: vi.fn(),
    setSlugDraft: vi.fn(),
    setPrefixDraft: vi.fn(),
    setAddressError: vi.fn(),
    setLookAndFeel: vi.fn(),
    setExtraLookAndFeel: vi.fn(),
    setLookAndFeelBaseline: vi.fn(),
  };
}

function useLoadHarness() {
  const setters = makeSetters();
  const load = useApplicationFormLoad(setters as unknown as ApplicationFormLoadDeps);
  return { setters, load };
}

const CFG = { slug: ' my-slug ', public_prefix: ' app ', fields: [] };
const OVERLAY = { fields: { a: {} }, fixed_overrides: {}, functional_groups: {} };
const SHELL = { slug: 'my-slug', displayName: 'Members' };

beforeEach(() => {
  vi.clearAllMocks();
  mockFields.mockResolvedValue(CFG as never);
  mockLf.mockResolvedValue({ settings: { colorPrimary: '#111', logo: '/logo.png' } } as never);
  mockOverlay.mockReturnValue(OVERLAY as never);
  mockShell.mockReturnValue(SHELL as never);
});

describe('useApplicationFormLoad', () => {
  it('seeds every builder slice from the SAM-resolved config', async () => {
    const { setters, load } = useLoadHarness();
    await load();

    expect(setters.setLoading).toHaveBeenNthCalledWith(1, true);
    expect(setters.setLoading).toHaveBeenLastCalledWith(false);
    expect(setters.setSavedSincePublish).toHaveBeenCalledWith(false);
    expect(setters.setFieldConfig).toHaveBeenCalledWith(CFG);
    expect(setters.setOverlay).toHaveBeenCalledWith(OVERLAY);
    expect(setters.setBaseline).toHaveBeenCalledWith(JSON.stringify(OVERLAY));
    expect(setters.setShell).toHaveBeenCalledWith(SHELL);
    expect(setters.setShellBaseline).toHaveBeenCalledWith(SHELL);
    // Stored values drive the dirty diff; the drafts start clean (trimmed).
    expect(setters.setStoredSlug).toHaveBeenCalledWith('my-slug');
    expect(setters.setStoredPrefix).toHaveBeenCalledWith('app');
    expect(setters.setSlugDraft).toHaveBeenCalledWith('my-slug');
    expect(setters.setPrefixDraft).toHaveBeenCalledWith('app');
    expect(setters.setAddressError).toHaveBeenCalledWith(null);
    // The look-and-feel slice is split: preview attributes vs the extra working map.
    expect(setters.setLookAndFeel).toHaveBeenCalledWith({ colorPrimary: '#111' });
    expect(setters.setExtraLookAndFeel).toHaveBeenCalledWith({ logo: '/logo.png' });
    expect(setters.setError).toHaveBeenCalledWith(null);
  });

  it('reconstructs the overlay from the RESOLVED config (never a raw field_overlay key)', async () => {
    const { load } = useLoadHarness();
    await load();
    expect(mockOverlay).toHaveBeenCalledWith(CFG);
    expect(CFG).not.toHaveProperty('field_overlay');
  });

  it('treats a failed field-config read as an error and still clears loading', async () => {
    const { setters, load } = useLoadHarness();
    mockFields.mockRejectedValueOnce(new Error('field config unavailable'));

    await load();

    expect(setters.setError).toHaveBeenCalledWith('field config unavailable');
    expect(setters.setFieldConfig).not.toHaveBeenCalled();
    expect(setters.setLoading).toHaveBeenLastCalledWith(false);
  });

  it('is FAIL-OPEN on a failed look-and-feel read (Layer-2 defaults, no error)', async () => {
    const { setters, load } = useLoadHarness();
    mockLf.mockRejectedValueOnce(new Error('lf down'));

    await load();

    expect(setters.setFieldConfig).toHaveBeenCalledWith(CFG);
    expect(setters.setError).toHaveBeenCalledWith(null);
    expect(setters.setLookAndFeel).toHaveBeenCalledWith({});
    expect(setters.setExtraLookAndFeel).toHaveBeenCalledWith({});
    expect(setters.setLookAndFeelBaseline).toHaveBeenCalledWith(
      JSON.stringify({ seven: {}, extra: {} }),
    );
    expect(setters.setLoading).toHaveBeenLastCalledWith(false);
  });

  it('handles an absent slug/prefix as clean empty drafts', async () => {
    mockFields.mockResolvedValueOnce({ fields: [] } as never);
    const { setters, load } = useLoadHarness();

    await load();

    expect(setters.setStoredSlug).toHaveBeenCalledWith('');
    expect(setters.setStoredPrefix).toHaveBeenCalledWith('');
  });
});
