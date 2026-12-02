/**
 * The application-form builder's ONE loader (fields + form shell + public-address drafts +
 * look-and-feel values).
 *
 * Extracted VERBATIM from `ApplicationFormBuilder.tsx` (code-quality-fixes-2026-12-01 task 10):
 * a pure structural move, no behaviour change. The builder still owns the state; this hook only
 * owns the fetch/seed sequence, so the component body stops carrying ~70 lines of load ordering
 * and every setter keeps its identity (the setters are passed in, never recreated).
 */

import type { Dispatch, SetStateAction } from 'react';
import type { FieldConfig } from '../../../types/members';
import type { MembersConfigValue } from '../../../types/membersConfig';
import type { LookAndFeelSettingsValues } from '../../../services/members/membersConfigApi';
import { getLookAndFeelSettings } from '../../../services/members/membersConfigApi';
import { getMembersFieldConfig } from '../../../services/membersConfigService';
import type { ExtraLookAndFeelValues } from './LookAndFeelEditor';
import type { ShellFormValues } from './applicationShellForm';
import { mailConfigToShellValues } from './applicationShellForm';
import { flatViewToOverlay } from './flatViewToOverlay';
import { splitLookAndFeel } from './applicationFormLookAndFeel.model';

/** The builder-owned state this loader seeds (every setter is a React setter, hence stable). */
export interface ApplicationFormLoadDeps {
  setLoading: Dispatch<SetStateAction<boolean>>;
  setError: Dispatch<SetStateAction<string | null>>;
  setSavedSincePublish: Dispatch<SetStateAction<boolean>>;
  setFieldConfig: Dispatch<SetStateAction<FieldConfig | null>>;
  setOverlay: Dispatch<SetStateAction<MembersConfigValue>>;
  setBaseline: Dispatch<SetStateAction<string>>;
  setShell: Dispatch<SetStateAction<ShellFormValues>>;
  setShellBaseline: Dispatch<SetStateAction<ShellFormValues>>;
  setStoredSlug: Dispatch<SetStateAction<string>>;
  setStoredPrefix: Dispatch<SetStateAction<string>>;
  setSlugDraft: Dispatch<SetStateAction<string>>;
  setPrefixDraft: Dispatch<SetStateAction<string>>;
  setAddressError: Dispatch<SetStateAction<string | null>>;
  setLookAndFeel: Dispatch<SetStateAction<LookAndFeelSettingsValues>>;
  setExtraLookAndFeel: Dispatch<SetStateAction<ExtraLookAndFeelValues>>;
  setLookAndFeelBaseline: Dispatch<SetStateAction<string>>;
}

/** Build the `load()` the builder calls on mount (and after a slug/prefix authoring write). */
export function useApplicationFormLoad(deps: ApplicationFormLoadDeps): () => Promise<void> {
  const {
    setLoading,
    setError,
    setSavedSincePublish,
    setFieldConfig,
    setOverlay,
    setBaseline,
    setShell,
    setShellBaseline,
    setStoredSlug,
    setStoredPrefix,
    setSlugDraft,
    setPrefixDraft,
    setAddressError,
    setLookAndFeel,
    setExtraLookAndFeel,
    setLookAndFeelBaseline,
  } = deps;

  const load = async (): Promise<void> => {
  setLoading(true);
  setError(null);
  // A fresh load reflects the authoritative stored state; any "unpublished changes" accounting
  // restarts from the loaded publish stamp.
  setSavedSincePublish(false);
  try {
    // Load the resolved field config FIRST — the SAM read resolves the stored `config#fields`
    // overlay INTO each `fields[]` entry (`application_required`, `format`, `functional_group`,
    // `origin`, …) and no longer surfaces the raw `field_overlay` key (steering 39). GET and PUT
    // are the SAME SAM row, so a save is loss-free. A failed fetch resolves to null (panels
    // show "unavailable") and NEVER blocks authoring. The retired Flask `members.field_overlay`
    // param is no longer read here — SAM `config#fields` is the single source of truth.
    const cfg = await getMembersFieldConfig();
    setFieldConfig(cfg);
    // Seed the ONE working overlay from the RESOLVED field config. Task 5.3 (steering 39)
    // stopped the backend surfacing the raw `field_overlay` key, so we reconstruct the
    // authoring-wire overlay (`fields` / `fixed_overrides` / `functional_groups`) from the
    // resolved `fields[]` / `functional_groups` the response DOES carry, via
    // `flatViewToOverlay(cfg)` — mirroring `MembersConfigEditor`. Baseline == the same seed, so
    // a clean load is NOT dirty and the diff-based save emits an op only for an identity the
    // user actually edits.
    const overlayValue = flatViewToOverlay(cfg);
    setOverlay(overlayValue);
    setBaseline(JSON.stringify(overlayValue));
    // The public slug is sourced from the SAM `config#fields.slug` served on the field-config
    // response (`cfg.slug`), NOT from the Flask landing plane (bugfix-slug-lifecycle R2.1/R2.2 —
    // the retired cross-plane `getSlug()` read is gone). A SAM screen reflects SAM state: when
    // `cfg.slug` is absent/null the panel shows "no public address yet", and `shell.slug` +
    // `computeReadiness` are driven by the SAM slug only — never a landing-plane slug. The slug
    // is now AUTHORED from this screen via `handleSetSlug` (the SAM slug-author endpoint), so
    // after a successful set a fresh load reflects the persisted SAM slug. Pass no fallback so
    // the ONLY source is `cfg.slug` (deriveFormSlug returns null when absent).
    const shellValues = mailConfigToShellValues(cfg, null);
    setShell(shellValues);
    setShellBaseline(shellValues);
    // Seed the Public-address group's deferred drafts from the authoritative SAM state so a
    // fresh load is NOT dirty and editing starts from the persisted value. The stored copies are
    // what the drafts are diffed against for `slugDirty`/`prefixDirty`.
    const loadedSlug = (cfg?.slug ?? '').trim();
    const loadedPrefix = (cfg?.public_prefix ?? '').trim();
    setStoredSlug(loadedSlug);
    setStoredPrefix(loadedPrefix);
    setSlugDraft(loadedSlug);
    setPrefixDraft(loadedPrefix);
    setAddressError(null);
    // Seed the working look-and-feel VALUES from the SAM-owned `look_and_feel` slice (spec 15
    // task 12.2). Best-effort and NON-BLOCKING: a failed read resolves to the empty map (→
    // Layer-2 defaults) and NEVER blocks authoring (same posture as the field-config load). The
    // read is values-only; it never carries CSS.
    try {
      const lf = await getLookAndFeelSettings();
      // Split the resolved slice: the three NEW attributes (`logo`/`header_title`/`columns`)
      // ride a SEPARATE working map (the preview path renders only the seven today — routing
      // these three through its `renderPageStyles` map would reject). The seven preview-rendered
      // attributes seed `lookAndFeel`; the three new ones seed `extraLookAndFeel`.
      const { seven, extra } = splitLookAndFeel(lf.settings ?? {});
      setLookAndFeel(seven);
      setExtraLookAndFeel(extra);
      setLookAndFeelBaseline(JSON.stringify({ seven, extra }));
    } catch {
      setLookAndFeel({});
      setExtraLookAndFeel({});
      setLookAndFeelBaseline(JSON.stringify({ seven: {}, extra: {} }));
    }
  } catch (e) {
    setError(e instanceof Error ? e.message : String(e));
  } finally {
    setLoading(false);
  }
  };

  return load;
}
