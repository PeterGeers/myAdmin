/**
 * Tests for the look-and-feel split (code-quality 2026-12-03 task 21).
 *
 * The split decides which attributes feed the preview renderer (seven) and which ride the separate
 * `extraLookAndFeel` map — and it must DROP the retired `columns` key rather than resurface it.
 */

import { describe, expect, it } from 'vitest';
import type { LookAndFeelSettingsValues } from '../../../services/members/membersConfigApi';
import {
  EXTRA_LOOKANDFEEL_ATTRIBUTES,
  splitLookAndFeel,
} from './applicationFormLookAndFeel.model';

describe('splitLookAndFeel', () => {
  it('exposes exactly the two extra attributes', () => {
    expect([...EXTRA_LOOKANDFEEL_ATTRIBUTES]).toEqual(['logo', 'header_title']);
  });

  it('routes the new attributes to `extra` and the preview attributes to `seven`', () => {
    const { seven, extra } = splitLookAndFeel({
      colorPrimary: '#111111',
      colorAccent: null,
      logo: '/logo.png',
      header_title: 'Welcome',
    } as LookAndFeelSettingsValues);

    expect(extra).toEqual({ logo: '/logo.png', header_title: 'Welcome' });
    expect(seven).toEqual({ colorPrimary: '#111111', colorAccent: null });
  });

  it('drops the retired `columns` key (never resurfaced or resent)', () => {
    const { seven, extra } = splitLookAndFeel({
      columns: '3',
      colorPrimary: 'red',
    } as unknown as LookAndFeelSettingsValues);

    expect(seven).toEqual({ colorPrimary: 'red' });
    expect(extra).toEqual({});
    expect(seven).not.toHaveProperty('columns');
  });

  it('returns two empty maps for an empty slice', () => {
    expect(splitLookAndFeel({})).toEqual({ seven: {}, extra: {} });
  });
});
