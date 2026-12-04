/**
 * The application-form builder's deferred GROUP SAVE handlers (fields / form settings /
 * look & feel).
 *
 * Extracted from `ApplicationFormBuilder.tsx` (code-quality-fixes-2026-12-03 task 23): the
 * three per-group save paths moved as a unit, bodies unchanged. The builder still owns the
 * state — every setter is passed in, so identity stays stable — and keeps `handleUploadLogo`
 * (it needs `handleExtraLookAndFeelChange` from `useApplicationFormWrites`).
 */

import type { Dispatch, SetStateAction } from 'react';
import { useToast } from '@chakra-ui/react';
import {
  saveMembersMailConfig,
  saveFieldConfigChangeOps,
} from '../../../services/membersConfigService';
import {
  setLookAndFeelSetting,
  type LookAndFeelSettingsValues,
} from '../../../services/members/membersConfigApi';
import type { MembersConfigValue } from '../../../types/membersConfig';
import type { FieldConfig } from '../../../types/members';
import { deriveFieldConfigChangeOps } from './fieldConfigChangeOps';
import type { SupportedAttribute } from './pageStyles';
import type { ExtraAttribute, ExtraLookAndFeelValues } from './LookAndFeelEditor';
import {
  type ShellFormValues,
  resolveConsentVersion,
  toShellMailBody,
} from './applicationShellForm';

/** The builder-owned state the group saves read / write (setters stay stable). */
export interface ApplicationFormGroupSaveDeps {
  t: (nl: string, en: string) => string;
  lookAndFeel: LookAndFeelSettingsValues;
  extraLookAndFeel: ExtraLookAndFeelValues;
  setLookAndFeelBaseline: Dispatch<SetStateAction<string>>;
  setSettingLookAndFeel: Dispatch<SetStateAction<boolean>>;
  overlay: MembersConfigValue;
  baseline: string;
  setSaving: Dispatch<SetStateAction<boolean>>;
  shell: ShellFormValues;
  shellBaseline: ShellFormValues;
  fieldConfig: FieldConfig | null;
  setSavingMail: Dispatch<SetStateAction<boolean>>;
  setSavedSincePublish: Dispatch<SetStateAction<boolean>>;
  load: () => Promise<void>;
}

/** The three deferred per-group save handlers the builder's save bars call. */
export interface ApplicationFormGroupSaves {
  persistLookAndFeel: () => Promise<void>;
  handleSaveFields: () => Promise<void>;
  handleSaveMail: () => Promise<void>;
}

export function useApplicationFormGroupSaves(
  deps: ApplicationFormGroupSaveDeps,
): ApplicationFormGroupSaves {
  const {
    t,
    lookAndFeel,
    extraLookAndFeel,
    setLookAndFeelBaseline,
    setSettingLookAndFeel,
    overlay,
    baseline,
    setSaving,
    shell,
    shellBaseline,
    fieldConfig,
    setSavingMail,
    setSavedSincePublish,
    load,
  } = deps;
  const toast = useToast();

  /**
   * Persist ALL current look-and-feel values in the builder's single bottom Save button (same model as fields: edits are in-memory, one Save persists). The
   * per-field blur persist stays as a convenience, but this is the clear, deliberate action an
   * admin can see and trigger. It walks the WORKING maps (the seven + the three extras) and issues
   * one values-only Change-Op per attribute via the same `setLookAndFeelSetting` path, then
   * surfaces one success / error toast. No response write-back (the optimistic working map is the
   * source of truth), so it is free of the overlapping-response race.
   */
  const persistLookAndFeel = async () => {
    setSettingLookAndFeel(true);
    try {
      const sevenEntries = Object.entries(lookAndFeel) as [SupportedAttribute, string | null][];
      const extraEntries = Object.entries(extraLookAndFeel) as [ExtraAttribute, string | null][];
      for (const [attribute, value] of sevenEntries) {
        await setLookAndFeelSetting(attribute, value);
      }
      for (const [attribute, value] of extraEntries) {
        await setLookAndFeelSetting(attribute, value);
      }
      // Clear the dirty flag: the working maps are now the saved baseline.
      setLookAndFeelBaseline(
        JSON.stringify({ seven: lookAndFeel, extra: extraLookAndFeel }),
      );
      toast({ title: t('Opgeslagen', 'Saved'), status: 'success', duration: 3000 });
      // Save ≠ publish (spec 12 R5.1a): a look-and-feel save commits the draft slice but the live
      // form is unchanged until a deliberate Publish — mark the draft as having unpublished changes.
      setSavedSincePublish(true);
    } catch (e) {
      // Caller-safe: the backend returns a generic envelope (422 names the rejected setting, 403
      // cross-tenant, 409 stale) — surface it as a toast without leaking internals.
      toast({
        title: 'Error',
        description: e instanceof Error ? e.message : String(e),
        status: 'error',
        duration: 6000,
      });
    } finally {
      setSettingLookAndFeel(false);
    }
  };

  /**
   * The single `field_overlay` commit (design §3.1): one Save → one `PUT /members/config/fields`.
   * The per-field panels mutate the one `overlay` via `overlayModel` helpers; this is the only
   * network write for the field attributes.
   */
  const handleSaveFields = async () => {
    setSaving(true);
    try {
      // The Fields-group Save commits ONLY the field_overlay diff. Look & feel is its OWN group now
      // (grouped per-group-save redesign, Task 7) with its own Save → `persistLookAndFeel`; it is no
      // longer batched into this handler.
      // Phase 5 (spec 03): the per-field application attributes commit by IDENTITY via the
      // Change-Op path, not the whole overlay. Derive the ops from the loaded baseline → the edited
      // working overlay — a form-builder edit is a `set_field_application` by the BARE field key
      // (the four form attrs), with the server owning storage placement (steering 39). This replaces
      // the retired whole-overlay `saveMembersParameter('field_overlay')`.
      const baselineOverlay = JSON.parse(baseline) as MembersConfigValue;
      const ops = deriveFieldConfigChangeOps(baselineOverlay, overlay);
      const res = await saveFieldConfigChangeOps(ops);
      if (res.success) {
        toast({ title: t('Opgeslagen', 'Saved'), status: 'success', duration: 3000 });
        // Save ≠ publish (spec 12 R5.1a): a successful save commits the draft but the live form is
        // unchanged until a deliberate Publish — mark the draft as having unpublished changes.
        await load();
        setSavedSincePublish(true);
      } else if (res.conflict) {
        // Version-conditional write lost the race → prompt a reload, then reload the latest state.
        toast({
          title: t('Opnieuw laden vereist', 'Reload required'),
          description: t(
            'De configuratie is door iemand anders gewijzigd. De laatste versie wordt opnieuw geladen.',
            'The configuration was changed by someone else. Reloading the latest version.',
          ),
          status: 'warning',
          duration: 9000,
          isClosable: true,
        });
        await load();
      } else {
        toast({ title: 'Error', description: res.error, status: 'error', duration: 6000 });
      }
    } catch (e) {
      toast({
        title: 'Error',
        description: e instanceof Error ? e.message : String(e),
        status: 'error',
        duration: 6000,
      });
    } finally {
      setSaving(false);
    }
  };

  /**
   * The single form-shell mail commit (design §3.1 / R5.5): one Save → one
   * `PUT /members/config/mail` (the Mail editor's existing path). The body is SEEDED from the
   * loaded `mail_config` so every Mail-sub-tab scalar is carried through verbatim; the panel
   * overlays only the consent notice + embed origins. The consent version is BUMPED only when the
   * notice TEXT changed from the last-saved baseline (R5.3) — an already-recorded applicant version
   * is never retroactively changed. Task 3.4 formally wires this into the builder's save flow.
   */
  const handleSaveMail = async () => {
    setSavingMail(true);
    try {
      const version = resolveConsentVersion(shell, shellBaseline);
      const body = toShellMailBody(shell, fieldConfig?.mail_config, version);
      const res = await saveMembersMailConfig(body);
      if (res.success) {
        toast({ title: t('Opgeslagen', 'Saved'), status: 'success', duration: 3000 });
        // Save ≠ publish (spec 12 R5.1a): mark the draft as having unpublished changes.
        await load();
        setSavedSincePublish(true);
      } else {
        toast({ title: 'Error', description: res.error, status: 'error', duration: 6000 });
      }
    } catch (e) {
      toast({
        title: 'Error',
        description: e instanceof Error ? e.message : String(e),
        status: 'error',
        duration: 6000,
      });
    } finally {
      setSavingMail(false);
    }
  };

  return { persistLookAndFeel, handleSaveFields, handleSaveMail };
}
