/**
 * The application-form builder's four WRITE handlers: public-address save, the two look-and-feel
 * edit lifts, and publish.
 *
 * Extracted VERBATIM from `ApplicationFormBuilder.tsx` (code-quality-fixes-2026-12-01 task 10): a
 * pure structural move, no behaviour change. The builder keeps every piece of state (and therefore
 * every setter identity); this hook only sequences the calls, so the four contiguous handlers move
 * as ONE unit instead of being scattered across four hooks.
 */

import type { Dispatch, SetStateAction } from 'react';
import type { useToast } from '@chakra-ui/react';
import type { LookAndFeelSettingsValues } from '../../../services/members/membersConfigApi';
import {
  publishApplicationForm,
  setApplicationFormPrefix,
  setApplicationFormSlug,
} from '../../../services/members/membersConfigApi';
import type { ExtraAttribute, ExtraLookAndFeelValues } from './LookAndFeelEditor';
import type { SupportedAttribute } from './pageStyles';

/** The builder-owned state/handlers this hook needs (setters are React setters, hence stable). */
export interface ApplicationFormWritesDeps {
  setAddressError: Dispatch<SetStateAction<string | null>>;
  setSettingSlug: Dispatch<SetStateAction<boolean>>;
  setSettingPrefix: Dispatch<SetStateAction<boolean>>;
  setLookAndFeel: Dispatch<SetStateAction<LookAndFeelSettingsValues>>;
  setExtraLookAndFeel: Dispatch<SetStateAction<ExtraLookAndFeelValues>>;
  setPublishing: Dispatch<SetStateAction<boolean>>;
  setSavedSincePublish: Dispatch<SetStateAction<boolean>>;
  prefixDirty: boolean;
  slugDirty: boolean;
  prefixDraft: string;
  slugDraft: string;
  toast: ReturnType<typeof useToast>;
  /** The builder's local two-argument translator (nl fallback, en fallback). */
  t: (nl: string, en: string) => string;
  load: () => Promise<void>;
}

/** The write handlers the builder wires into the shell panel, the editors and the publish bar. */
export interface ApplicationFormWrites {
  handleSaveAddress: () => Promise<void>;
  handleLookAndFeelChange: (attribute: SupportedAttribute, value: string | null) => void;
  handleExtraLookAndFeelChange: (attribute: ExtraAttribute, value: string | null) => void;
  handlePublish: () => Promise<void>;
}

/** Build the four write handlers (state stays in the component). */
export function useApplicationFormWrites(deps: ApplicationFormWritesDeps): ApplicationFormWrites {
  const {
    setAddressError,
    setSettingSlug,
    setSettingPrefix,
    setLookAndFeel,
    setExtraLookAndFeel,
    setPublishing,
    setSavedSincePublish,
    prefixDirty,
    slugDirty,
    prefixDraft,
    slugDraft,
    toast,
    t,
    load,
  } = deps;

const handleSaveAddress = async () => {
  setAddressError(null);
  setSettingSlug(true);
  setSettingPrefix(true);
  try {
    // Prefix FIRST (the slug must sit under it). Only when the prefix draft changed.
    if (prefixDirty) {
      const nextPrefix = prefixDraft.trim();
      await setApplicationFormPrefix(nextPrefix ? nextPrefix : null);
    }
    // Slug SECOND. Only when the slug draft changed.
    if (slugDirty) {
      const nextSlug = slugDraft.trim();
      await setApplicationFormSlug(nextSlug ? nextSlug : null);
    }
    toast({
      title: t('Publiek adres opgeslagen', 'Public address saved'),
      status: 'success',
      duration: 3000,
    });
    // Re-load so the SAM-sourced display + readiness reflect the persisted config#fields values,
    // and the stored baselines re-seed clean (clearing the group's dirty state).
    await load();
  } catch (e) {
    // Caller-safe: surface the structured ApiError message (validation 400/422, foreign-owner
    // 409) INLINE on this group — the backend already returns a caller-safe envelope. The draft
    // is left intact (still dirty) so the admin can fix the value and press Save again.
    setAddressError(e instanceof Error ? e.message : String(e));
  } finally {
    setSettingSlug(false);
    setSettingPrefix(false);
  }
};

/**
 * Author / change / clear the tenant's SAM-owned public slug PREFIX (slug-prefix SAM-owned):
 * the `members:admin` control that calls `setApplicationFormPrefix` (POST
 * /members/application-form/prefix). The prefix is the SEC-4 stem every form slug must sit under;
 * it lives only on the SAM plane (`config#fields.public_prefix`). On success a fresh load reflects
 * the persisted prefix (so the slug control's validation and the displayed value stay in step). A
 * validation failure surfaces as a caller-safe error toast.
 */
/**
 * Lift a look-and-feel edit into builder state (spec 15 task 12.2). Pure + synchronous — it
 * updates the ONE working `lookAndFeel` map so BOTH the editor and the preview reflect the edit
 * on the very next render (Req 7.2), with NO server round-trip. An explicit `null` clears the
 * attribute (the preview then falls back to the Layer-2 default for it, Req 7.3). Values-only.
 */
const handleLookAndFeelChange = (attribute: SupportedAttribute, value: string | null) => {
  setLookAndFeel((prev) => {
    const next = { ...prev };
    if (value === null) {
      // Clear → revert to the Layer-2 default (store null so the preview resolves the default).
      next[attribute] = null;
    } else {
      next[attribute] = value;
    }
    return next;
  });
};

/**
 * Lift a NEW-attribute look-and-feel edit (`logo`/`header_title`/`columns`) into the
 * `extraLookAndFeel` working map (bugfix `bugfix-published-form-styling`, Task 11/12). Pure +
 * synchronous. As of Task 12 these three ARE reflected in the preview: the merged
 * `previewLookAndFeel` feeds all ten to `renderPageStyles`, so an unsaved edit to logo/title/
 * columns previews live on the very next render (Req 2.6/7.2), no server round-trip. An explicit
 * `null` clears the attribute (preview reverts to the Layer-2 default). Values-only.
 */
const handleExtraLookAndFeelChange = (attribute: ExtraAttribute, value: string | null) => {
  setExtraLookAndFeel((prev) => ({ ...prev, [attribute]: value }));
};

/**
 * Deliberately publish the application form (spec 12 R5 / OQ1 = option 1): the ONE explicit
 * go-live action. It calls `POST /members/application-form/publish` — NEVER triggered by a Save
 * (save ≠ publish). The SAM route re-renders the live artifact from the tenant's CURRENT stored
 * `config#fields`/`config#mail`, so publishing an unsaved draft would publish stale state; the
 * builder therefore saves nothing here — it publishes what is SAVED, and the unpublished-changes
 * hint tells the admin to Save first if they have pending edits.
 *
 * NOTE (spec 12 Phase 2/3): the live S3 write is DORMANT until the hosting migration + IAM land
 * and the SAM route (task 2.1) ships; until then the call may 404 — surfaced as a normal error
 * toast, not a crash. The button + readiness + save≠publish UX are account-agnostic and land now.
 */
const handlePublish = async () => {
  setPublishing(true);
  try {
    const res = await publishApplicationForm();
    if (res.success) {
      toast({ title: t('Gepubliceerd', 'Published'), status: 'success', duration: 3000 });
      // A successful publish makes the live form match the saved config → no unpublished changes.
      setSavedSincePublish(false);
      await load();
    } else {
      toast({
        title: 'Error',
        description: t('Publiceren is mislukt', 'Publish failed'),
        status: 'error',
        duration: 6000,
      });
    }
  } catch (e) {
    toast({
      title: 'Error',
      description: e instanceof Error ? e.message : String(e),
      status: 'error',
      duration: 6000,
    });
  } finally {
    setPublishing(false);
  }
};

  return {
    handleSaveAddress,
    handleLookAndFeelChange,
    handleExtraLookAndFeelChange,
    handlePublish,
  };
}
