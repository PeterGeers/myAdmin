/**
 * Look-and-feel split for the application-form builder.
 *
 * Extracted from `ApplicationFormBuilder.tsx` (code-quality-fixes-2026-12-01 task 10): a pure
 * structural move, no behaviour change. Both the builder and its loader hook need this split, so
 * it lives in one module instead of being duplicated or imported through the component (which
 * would create a component <-> hook import cycle).
 */

import type { LookAndFeelSettingsValues } from '../../../services/members/membersConfigApi';
import type { ExtraAttribute, ExtraLookAndFeelValues } from './LookAndFeelEditor';

/**
 * The two NEW look-and-feel attributes the bugfix `bugfix-published-form-styling` adds
 * (`logo`/`header_title`). They are authored through dedicated editor controls and ride a
 * separate working map. (The earlier `columns` attribute was removed - the form grid is now a
 * fully width-driven responsive auto-fit grid, so a column count has no effect.)
 */
export const EXTRA_LOOKANDFEEL_ATTRIBUTES: readonly ExtraAttribute[] = [
  'logo',
  'header_title',
];

/**
 * Split a resolved `look_and_feel` slice into the seven preview-rendered attributes and the three
 * new values-only attributes. The seven feed the preview's `renderPageStyles` (which rejects any
 * key outside the seven today); the three new ones feed the separate `extraLookAndFeel` working
 * map. Values-only in both halves - never CSS.
 */
export function splitLookAndFeel(settings: LookAndFeelSettingsValues): {
  seven: LookAndFeelSettingsValues;
  extra: ExtraLookAndFeelValues;
} {
  const seven: LookAndFeelSettingsValues = {};
  const extra: ExtraLookAndFeelValues = {};
  for (const [key, value] of Object.entries(settings)) {
    // Backward-compat: a stored slice may still carry a legacy `columns` key. It is no longer a
    // supported attribute (the grid is width-driven), so drop it - don't resurface or resend it.
    if (key === 'columns') continue;
    if ((EXTRA_LOOKANDFEEL_ATTRIBUTES as readonly string[]).includes(key)) {
      extra[key as ExtraAttribute] = value as string | null;
    } else {
      seven[key as keyof LookAndFeelSettingsValues] = value as string | null;
    }
  }
  return { seven, extra };
}
