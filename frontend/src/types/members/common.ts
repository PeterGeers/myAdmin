/** Shared members primitives (code-quality-fixes-2026-12-03 task 23 split). */

/** A localized label ({ nl, en }) as emitted by the projection/field-config. */
export interface LocalizedLabel {
  nl?: string;
  en?: string;
  [locale: string]: string | undefined;
}
