/**
 * Mobile touch-target rule (requirement 6 / steering 32) — pinned as a THEME contract.
 *
 * The rule lives in the app theme's global styles because it must hold for EVERY interactive
 * control, not only the primary-flow files a reviewer happens to open. Chakra's `size="xs"`
 * is ~24px, which fails the 44x44 touch-target bar on a phone.
 */
import theme from './theme';

const INTERACTIVE_SELECTOR =
  'button, [role="button"], a[role="button"], [type="checkbox"], [type="radio"]';
const FIELD_SELECTOR =
  'input:not([type="checkbox"]):not([type="radio"]), select, textarea';

describe('theme mobile touch targets', () => {
  it('grows interactive controls to at least 44x44px below the md breakpoint', () => {
    const rule = (theme as any).styles.global['@media (max-width: 48em)'];

    expect(rule).toBeDefined();
    expect(rule[INTERACTIVE_SELECTOR]).toEqual({
      minHeight: '44px',
      minWidth: '44px',
    });
  });

  it('gives text fields the height minimum without a meaningless width minimum', () => {
    const rule = (theme as any).styles.global['@media (max-width: 48em)'];

    expect(rule[FIELD_SELECTOR]).toEqual({ minHeight: '44px' });
  });

  it('does not apply the touch sizing unconditionally (desktop stays compact)', () => {
    const global = (theme as any).styles.global;

    expect(global[INTERACTIVE_SELECTOR]).toBeUndefined();
    expect(global.button).toBeUndefined();
    expect(global.select?.minHeight).toBeUndefined();
  });
});