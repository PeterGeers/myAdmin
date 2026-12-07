/**
 * memberMailHelpers — the PURE, framework-free helpers behind {@link MemberMailCompose}.
 *
 * These are the recipient-parsing, template-seed, and merge-preview transforms the mail compose
 * modal uses. They carry NO React / Chakra / network dependency (only the `MemberTemplateDto`
 * SHAPE), so they live apart from the modal component along a clean cohesion seam and are unit-
 * testable in isolation. `MemberMailCompose.tsx` re-exports every name here VERBATIM, so the
 * public import surface (`./MemberMailCompose` and the `analytics` barrel) is unchanged —
 * `MemberDeliveryEditor` (which imports `isValidEmail` / `parseExternalRecipients`) and the
 * barrel's `resolveTemplateSeed` / `TemplateSeed` re-exports keep resolving.
 *
 * @module components/members/analytics/memberMailHelpers
 */

import DOMPurify from 'dompurify';
import type { MemberTemplateDto } from '../../../services/memberTemplateService';

/**
 * Email validation lives in `utils/validationHelpers` (the ONE format-validation home);
 * re-exported here so the mail flow's consumers (`MemberMailCompose`, `MemberDeliveryEditor`,
 * the analytics barrel) keep importing it from this module. The shared predicate trims exactly
 * as this module's copy did, so recipient parsing behaviour is unchanged (R1).
 */
export { isValidEmail } from '../../../utils/validationHelpers';

/** `members`-namespace i18n key prefix for the mail-compose surface. */
export const T = 'analytics.mail';

/**
 * Split a free-text external-recipients field into individual tokens on comma,
 * semicolon, newline, or any whitespace, dropping blanks. Order is preserved and
 * duplicates are NOT removed here (the caller de-dupes case-insensitively).
 */
export function parseExternalRecipients(raw: string): string[] {
  return raw
    .split(/[\s,;]+/)
    .map((tok) => tok.trim())
    .filter((tok) => tok.length > 0);
}

/** The subject + body a picked template seeds into the (still-editable) compose fields. */
export interface TemplateSeed {
  subject: string;
  body: string;
}

/**
 * Resolve the subject + body a stored template should SEED for the active language (R2).
 *
 * Prefers the active `language`'s variant; falls back to any other language that carries usable
 * text so a template authored in only one language still seeds something. The body is taken from
 * the resolved `body_html` (returned by GET-by-id); when the body text is not available the
 * subject still seeds and the body is left blank for the user to fill. Returns `null` when the
 * template has no usable language at all (nothing to seed) so the caller leaves the fields as-is.
 */
export function resolveTemplateSeed(
  template: MemberTemplateDto,
  language: string,
): TemplateSeed | null {
  const languages = template.languages ?? {};
  const order = [language, 'nl', 'en', ...Object.keys(languages)];
  const seen = new Set<string>();
  for (const lang of order) {
    if (seen.has(lang)) {
      continue;
    }
    seen.add(lang);
    const variant = languages[lang];
    if (!variant) {
      continue;
    }
    const subject = (variant.subject ?? '').trim();
    const body = (variant.body_html ?? '').trim();
    if (subject || body) {
      return { subject: variant.subject ?? '', body: variant.body_html ?? '' };
    }
  }
  return null;
}

/**
 * Flatten a result row into a `{ key: string }` merge map, mirroring the SAM worker's
 * `_flatten_merge_values`: top-level scalar keys plus one level of nested-mapping leaves (both
 * the dotted `group.key` AND the bare leaf `key`), so a template placeholder resolves the same
 * way whether it references `last_name` or `personal.last_name`.
 */
export function flattenRowMergeValues(
  row: Record<string, unknown> | undefined | null,
): Record<string, string> {
  const out: Record<string, string> = {};
  if (!row) {
    return out;
  }
  for (const [key, value] of Object.entries(row)) {
    if (value !== null && typeof value === 'object' && !Array.isArray(value)) {
      for (const [subKey, subValue] of Object.entries(value as Record<string, unknown>)) {
        if (subValue === null || (typeof subValue === 'object' && !Array.isArray(subValue))) {
          continue;
        }
        out[`${key}.${subKey}`] = String(subValue);
        if (!(subKey in out)) {
          out[subKey] = String(subValue);
        }
      }
    } else if (value !== null && value !== undefined) {
      out[key] = String(value);
    }
  }
  return out;
}

/**
 * Substitute `{{ key }}` placeholders in `text` from `values` (missing/blank -> empty string),
 * mirroring the backend `render_with_merge` grammar (`{{ field_key }}`, optional inner spaces).
 * Pure; used ONLY for the compose preview (the authoritative merge happens on-plane at send).
 */
export function renderMergePreview(
  text: string,
  values: Record<string, string>,
): string {
  return (text ?? '').replace(/\{\{\s*([A-Za-z0-9_.]+)\s*\}\}/g, (_m, key: string) => {
    const v = values[key];
    return v === undefined || v === null ? '' : v;
  });
}

/**
 * Sanitize a composed/merged mail HTML string before it is rendered via
 * `dangerouslySetInnerHTML` OR shipped on a send (CodeQL `js/xss-through-dom`).
 *
 * The compose body is tenant-authored, so it may legitimately carry basic
 * formatting markup — but it is still untrusted input that must never be able to
 * execute script in the app preview NOR be delivered to recipients. DOMPurify (a
 * DOM-only XSS sanitizer) strips `<script>`, event-handler attributes
 * (`onerror=`, `onclick=`, …), `javascript:` URLs, and other active content while
 * preserving the harmless presentational HTML the preview is meant to show.
 *
 * `null`/`undefined` collapse to an empty string so a caller can sanitize
 * unconditionally. This is the SINGLE sanitization seam the compose uses for both
 * the preview panes and the send path — sanitizing in one place keeps the two in
 * lockstep (a payload that is stripped from the preview is stripped from the send).
 */
/**
 * Resolve which rows to mail (R2): the explicit TABLE SELECTION when non-empty, else the current
 * filtered result rows. A pure helper so the confirm count and the sent rows derive from ONE rule.
 */
export function resolveTargets<T>(
  selection: readonly T[] | undefined,
  filtered: readonly T[],
): T[] {
  return selection && selection.length > 0 ? [...selection] : [...filtered];
}

export function sanitizeMailHtml(html: string | null | undefined): string {
  return DOMPurify.sanitize(html ?? '');
}
