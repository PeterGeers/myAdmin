/**
 * Tests for the application-form builder's four write handlers (code-quality 2026-12-03 task 13).
 *
 * The hook was extracted from `ApplicationFormBuilder.tsx` and had no test naming it. The
 * behaviour worth pinning is the write SEQUENCE and the failure contract:
 *  - prefix is written BEFORE slug (the slug must sit under the prefix);
 *  - a clean field is not written at all; a blank draft is sent as `null` (clear);
 *  - a failed save surfaces the caller-safe message INLINE and leaves the draft dirty (no reload);
 *  - publish is its OWN action (never implied by a save) and always clears `publishing`.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import {
  publishApplicationForm,
  setApplicationFormPrefix,
  setApplicationFormSlug,
} from '../../../services/members/membersConfigApi';
import {
  type ApplicationFormWritesDeps,
  useApplicationFormWrites,
} from './useApplicationFormWrites';

vi.mock('../../../services/members/membersConfigApi', () => ({
  publishApplicationForm: vi.fn(),
  setApplicationFormPrefix: vi.fn(),
  setApplicationFormSlug: vi.fn(),
}));


const mockPrefix = vi.mocked(setApplicationFormPrefix);
const mockSlug = vi.mocked(setApplicationFormSlug);
const mockPublish = vi.mocked(publishApplicationForm);

interface Harness {
  writes: ReturnType<typeof useApplicationFormWrites>;
  deps: ApplicationFormWritesDeps;
  setters: Record<string, ReturnType<typeof vi.fn>>;
}

function useWritesHarness(overrides: Partial<ApplicationFormWritesDeps> = {}): Harness {
  const setters: Record<string, ReturnType<typeof vi.fn>> = {
    setAddressError: vi.fn(),
    setSettingSlug: vi.fn(),
    setSettingPrefix: vi.fn(),
    setLookAndFeel: vi.fn(),
    setExtraLookAndFeel: vi.fn(),
    setPublishing: vi.fn(),
    setSavedSincePublish: vi.fn(),
  };
  const deps = {
    ...setters,
    prefixDirty: false,
    slugDirty: false,
    prefixDraft: '',
    slugDraft: '',
    toast: vi.fn(),
    t: (nl: string) => nl,
    load: vi.fn().mockResolvedValue(undefined),
    ...overrides,
  } as unknown as ApplicationFormWritesDeps;
  return { writes: useApplicationFormWrites(deps), deps, setters };
}

beforeEach(() => {
  vi.clearAllMocks();
  mockPublish.mockResolvedValue({ success: true } as never);
});

describe('handleSaveAddress', () => {
  it('writes the prefix BEFORE the slug and reloads on success', async () => {
    const h = useWritesHarness({ prefixDirty: true, slugDirty: true, prefixDraft: 'app', slugDraft: 'my-form' });

    await h.writes.handleSaveAddress();

    expect(mockPrefix).toHaveBeenCalledWith('app');
    expect(mockSlug).toHaveBeenCalledWith('my-form');
    expect(mockPrefix.mock.invocationCallOrder[0]).toBeLessThan(mockSlug.mock.invocationCallOrder[0]);
    expect(h.deps.load).toHaveBeenCalledTimes(1);
    expect(h.setters.setAddressError).toHaveBeenCalledWith(null);
    expect(h.setters.setSettingSlug).toHaveBeenNthCalledWith(1, true);
    expect(h.setters.setSettingSlug).toHaveBeenLastCalledWith(false);
  });

  it('skips a clean field entirely', async () => {
    const h = useWritesHarness({ prefixDirty: false, slugDirty: true, slugDraft: 'only-slug' });
    await h.writes.handleSaveAddress();
    expect(mockPrefix).not.toHaveBeenCalled();
    expect(mockSlug).toHaveBeenCalledWith('only-slug');
  });

  it('sends a blank draft as null (clear), not an empty string', async () => {
    const h = useWritesHarness({ prefixDirty: true, slugDirty: true, prefixDraft: '   ', slugDraft: '' });
    await h.writes.handleSaveAddress();
    expect(mockPrefix).toHaveBeenCalledWith(null);
    expect(mockSlug).toHaveBeenCalledWith(null);
  });

  it('surfaces the caller-safe message inline and does NOT reload', async () => {
    const h = useWritesHarness({ slugDirty: true, slugDraft: 'taken' });
    mockSlug.mockRejectedValueOnce(new Error('slug already owned'));

    await h.writes.handleSaveAddress();

    expect(h.setters.setAddressError).toHaveBeenCalledWith('slug already owned');
    expect(h.deps.load).not.toHaveBeenCalled();
    // The busy flags are reset even on failure (the admin can retry).
    expect(h.setters.setSettingSlug).toHaveBeenLastCalledWith(false);
    expect(h.setters.setSettingPrefix).toHaveBeenLastCalledWith(false);
  });
});

describe('look-and-feel lifts', () => {
  const applyUpdate = (setter: ReturnType<typeof vi.fn>, prev: Record<string, unknown>) =>
    (setter.mock.calls[0][0] as (p: Record<string, unknown>) => Record<string, unknown>)(prev);

  it('lifts a supported attribute into the ONE working map without mutating prev', () => {
    const h = useWritesHarness();
    const prev = { colorPrimary: 'red' };
    h.writes.handleLookAndFeelChange('colorPrimary', 'blue');
    const next = applyUpdate(h.setters.setLookAndFeel, prev);
    expect(next).toEqual({ colorPrimary: 'blue' });
    expect(prev).toEqual({ colorPrimary: 'red' });
  });

  it('stores null on clear so the preview falls back to the Layer-2 default', () => {
    const h = useWritesHarness();
    h.writes.handleLookAndFeelChange('colorPrimary', null);
    expect(applyUpdate(h.setters.setLookAndFeel, { colorPrimary: 'red' })).toEqual({
      colorPrimary: null,
    });
  });

  it('lifts an extra attribute (logo/header_title/columns) into extraLookAndFeel', () => {
    const h = useWritesHarness();
    h.writes.handleExtraLookAndFeelChange('logo', '/logo.png');
    expect(applyUpdate(h.setters.setExtraLookAndFeel, { header_title: 'x' })).toEqual({
      header_title: 'x',
      logo: '/logo.png',
    });
  });
});

describe('handlePublish', () => {
  it('publishes, clears the unpublished flag and reloads', async () => {
    const h = useWritesHarness();
    await h.writes.handlePublish();

    expect(mockPublish).toHaveBeenCalledTimes(1);
    expect(h.setters.setSavedSincePublish).toHaveBeenCalledWith(false);
    expect(h.deps.load).toHaveBeenCalledTimes(1);
    expect(h.setters.setPublishing).toHaveBeenNthCalledWith(1, true);
    expect(h.setters.setPublishing).toHaveBeenLastCalledWith(false);
  });

  it('maps a non-success result to an error toast and does not reload', async () => {
    const h = useWritesHarness();
    mockPublish.mockResolvedValueOnce({ success: false } as never);
    await h.writes.handlePublish();

    expect(h.deps.load).not.toHaveBeenCalled();
    const toastArg = (h.deps.toast as ReturnType<typeof vi.fn>).mock.calls[0][0];
    expect(toastArg.status).toBe('error');
    expect(h.setters.setPublishing).toHaveBeenLastCalledWith(false);
  });

  it('reports the thrown caller-safe message and always clears publishing', async () => {
    const h = useWritesHarness();
    mockPublish.mockRejectedValueOnce(new Error('publish 404'));
    await h.writes.handlePublish();

    const toastArg = (h.deps.toast as ReturnType<typeof vi.fn>).mock.calls[0][0];
    expect(toastArg.description).toBe('publish 404');
    expect(h.setters.setPublishing).toHaveBeenLastCalledWith(false);
  });
});
