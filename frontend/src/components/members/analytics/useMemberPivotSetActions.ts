/**
 * The pivot view's set-LIFECYCLE cluster: the field-picker compose state, the delete
 * confirmation state, and every explicit action on the currently-SELECTED saved set
 * (New set / Save-as / Update / Delete, plus delivery, schedule and deliver-now).
 *
 * Extracted from `MemberPivotViews.tsx` (code-quality-fixes-2026-12-03 task 23): the stateful
 * cluster, moved as a unit with its rationale comments. The bodies are unchanged; only `t` /
 * `toast` (previously read from the component's own hooks) are read here. The component keeps
 * the selection/execution logic, the derived values and the render tree.
 */

import { useCallback, useRef, useState } from 'react';
import { useToast } from '@chakra-ui/react';
import { useTypedTranslation } from '../../../hooks/useTypedTranslation';
import type { PivotConfig, PivotResult } from '../../../types/pivot';
import type {
  MemberAnalyticsSetSummary,
  MemberDelivery,
  MemberScheduleCadence,
} from '../../../types/members';
import {
  getAnalyticsSet,
  deleteAnalyticsSet,
  putAnalyticsSetDelivery,
  deleteAnalyticsSetDelivery,
  listSchedulesForSet,
  createSchedule,
  updateSchedule,
  deleteSchedule,
  sendAdHocMail,
  type AdHocMailBody,
} from '../../../services/membersApiService';
import { applyApiError } from '../../../shared/api/applyApiError';
import { recordAnalyticsOutput } from '../../../services/memberAnalyticsAuditService';
import {
  type ExistingPivotModel,
  type PivotSeed,
} from './MemberFieldPicker';
import { type SelectableSet, MODEL_PREFIX } from './memberPivotViewsHelpers';
import type { PivotModalState } from './usePivotModalState';

/** The set-lifecycle state + handlers the pivot view consumes. */
export interface MemberPivotSetActions {
  isPickerOpen: boolean;
  setIsPickerOpen: React.Dispatch<React.SetStateAction<boolean>>;
  pickerModel: ExistingPivotModel | undefined;
  pickerSeed: PivotSeed | undefined;
  pendingDelete: MemberAnalyticsSetSummary | null;
  setPendingDelete: React.Dispatch<React.SetStateAction<MemberAnalyticsSetSummary | null>>;
  isDeleting: boolean;
  cancelDeleteRef: React.RefObject<HTMLButtonElement | null>;
  handleNewSet: () => void;
  handleSaveAs: () => Promise<void>;
  handleUpdate: () => Promise<void>;
  handleDelivery: () => Promise<void>;
  handleDeliverySave: (delivery: MemberDelivery) => Promise<void>;
  handleDeliveryClear: () => Promise<void>;
  handleSchedule: () => Promise<void>;
  handleScheduleCreate: (cadence: MemberScheduleCadence, enabled: boolean) => Promise<void>;
  handleScheduleUpdate: (cadence: MemberScheduleCadence, enabled: boolean) => Promise<void>;
  handleScheduleDelete: () => Promise<void>;
  handlePickerSaved: (config: PivotConfig, name: string, modelId?: string) => Promise<void>;
  handleConfirmDelete: () => Promise<void>;
  handleDeliverNow: () => Promise<void>;
}

/** The component-owned values the extracted cluster reads (setters stay stable). */
export interface UseMemberPivotSetActionsArgs {
  selectedSet: SelectableSet | undefined;
  selectedModelSummary: MemberAnalyticsSetSummary | undefined;
  selectedValue: string;
  setSelectedValue: React.Dispatch<React.SetStateAction<string>>;
  setResult: React.Dispatch<React.SetStateAction<PivotResult | null>>;
  setResultConfig: React.Dispatch<React.SetStateAction<PivotConfig | null>>;
  refreshSavedModels: () => Promise<MemberAnalyticsSetSummary[]>;
  deliverySet: PivotModalState['deliverySet'];
  setDeliverySet: PivotModalState['setDeliverySet'];
  setIsDeliveryOpen: PivotModalState['setIsDeliveryOpen'];
  scheduleSet: PivotModalState['scheduleSet'];
  setScheduleSet: PivotModalState['setScheduleSet'];
  setIsScheduleOpen: PivotModalState['setIsScheduleOpen'];
  setIsDeliveringNow: PivotModalState['setIsDeliveringNow'];
  result: PivotResult | null;
  exportRows: Record<string, unknown>[];
  isDeliveringNow: boolean;
}

/** Own the pivot view's set-lifecycle state + actions. */
export function useMemberPivotSetActions(
  args: UseMemberPivotSetActionsArgs,
): MemberPivotSetActions {
  const { t } = useTypedTranslation('members');
  const toast = useToast();
  const {
    selectedSet,
    selectedModelSummary,
    selectedValue,
    setSelectedValue,
    setResult,
    setResultConfig,
    refreshSavedModels,
    deliverySet,
    setDeliverySet,
    setIsDeliveryOpen,
    scheduleSet,
    setScheduleSet,
    setIsScheduleOpen,
    setIsDeliveringNow,
    result,
    exportRows,
    isDeliveringNow,
  } = args;

  // --- Save lifecycle state (task 7.5). --------------------------------------
  // The field picker's open state + its edit target. `pickerModel` undefined =>
  // the picker composes a NEW set (New set / Save-as); a value => it EDITS that
  // saved model in place (Update). `pickerSeed` seeds a New/Save-as compose from
  // the currently-selected set's config (R4.6). All opening is an explicit user
  // click (R4.4b).
  const [isPickerOpen, setIsPickerOpen] = useState(false);
  const [pickerModel, setPickerModel] = useState<ExistingPivotModel | undefined>(undefined);
  const [pickerSeed, setPickerSeed] = useState<PivotSeed | undefined>(undefined);

  // Delete confirmation (explicit, never implicit — R4.4b). Holds the summary of
  // the set pending deletion, or null when no confirmation is open.
  const [pendingDelete, setPendingDelete] = useState<MemberAnalyticsSetSummary | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);
  const cancelDeleteRef = useRef<HTMLButtonElement>(null);

  // --- Lifecycle actions (all explicit — R4.4b). -----------------------------

  // New set: open the picker blank (no seed, no edit target) to compose a brand
  // new member set and save it (R4.4).
  const handleNewSet = useCallback(() => {
    setPickerModel(undefined);
    setPickerSeed(undefined);
    setIsPickerOpen(true);
  }, []);

  // Save-as: open the picker as a NEW compose seeded from the selected set's
  // config, so the user saves a variant without touching the original (R4.4 —
  // the seed's definition filters travel into the new set). For a preset, seed
  // from the preset directly; for a saved model, load its definition and wrap it
  // as a one-off seed preset.
  const handleSaveAs = useCallback(async () => {
    if (!selectedSet || typeof selectedSet.modelId !== 'string') {
      return;
    }
    const saved = await getAnalyticsSet(selectedSet.modelId);
    setPickerModel(undefined);
    setPickerSeed({ config: saved.definition, name: saved.name });
    setIsPickerOpen(true);
  }, [selectedSet]);

  // Update: open the picker EDITING the selected saved set in place. Its own
  // definition (incl. filters) is loaded from the Members API and round-trips
  // through the picker, so the saved set's filters are preserved (R4.4).
  // Tenant-scoped id only (R5.2).
  const handleUpdate = useCallback(async () => {
    if (!selectedModelSummary) {
      return;
    }
    const saved = await getAnalyticsSet(selectedModelSummary.id);
    setPickerSeed(undefined);
    setPickerModel({
      id: saved.id,
      name: saved.name,
      config: saved.definition,
    });
    setIsPickerOpen(true);
  }, [selectedModelSummary]);

  // Delivery: open the stored-delivery editor on the selected SAVED set (task
  // 3.4 / R3). The list summary carries no delivery, so fetch the full set first
  // and hand the editor the set's EXISTING delivery (undefined for a set that has
  // none yet). Tenant-scoped id only (R5.2). A fetch failure degrades to opening
  // the editor with no existing delivery (the user can still create one) rather
  // than crashing.
  const handleDelivery = useCallback(async () => {
    if (!selectedModelSummary) {
      return;
    }
    try {
      const saved = await getAnalyticsSet(selectedModelSummary.id);
      setDeliverySet({ id: saved.id, name: saved.name, delivery: saved.delivery });
    } catch {
      setDeliverySet({ id: selectedModelSummary.id, name: selectedModelSummary.name });
    }
    setIsDeliveryOpen(true);
  }, [selectedModelSummary, setDeliverySet, setIsDeliveryOpen]);

  // Persist the edited delivery for the open set (PUT the dedicated route, task
  // 3.3). The editor awaits this; a reject keeps the modal open with an error.
  const handleDeliverySave = useCallback(
    async (delivery: MemberDelivery) => {
      if (!deliverySet) {
        return;
      }
      await putAnalyticsSetDelivery(deliverySet.id, delivery);
      toast({ title: t('analytics.delivery.saved'), status: 'success' });
    },
    [deliverySet, toast, t],
  );

  // Clear the stored delivery for the open set (DELETE the dedicated route).
  const handleDeliveryClear = useCallback(async () => {
    if (!deliverySet) {
      return;
    }
    await deleteAnalyticsSetDelivery(deliverySet.id);
    toast({ title: t('analytics.delivery.cleared'), status: 'success' });
  }, [deliverySet, toast, t]);


  // Schedule: open the schedule editor on the selected SAVED set (task 5.4 / R5).
  // A schedule can only be attached to a set that HAS a delivery block (R5), so
  // the full set is fetched to confirm its delivery AND its existing schedule is
  // listed (the summary carries neither); the editor is seeded with both. The
  // action is only enabled (below) for a set the list feed reports as having a
  // delivery AND for a caller who may schedule — but we re-resolve the delivery
  // from the authoritative full set here. A fetch failure degrades to opening the
  // editor with the summary's `hasDelivery` and no existing schedule (the user can
  // still create one if the set has a delivery) rather than crashing.
  const handleSchedule = useCallback(async () => {
    if (!selectedModelSummary) {
      return;
    }
    try {
      const [saved, schedules] = await Promise.all([
        getAnalyticsSet(selectedModelSummary.id),
        listSchedulesForSet(selectedModelSummary.id),
      ]);
      setScheduleSet({
        id: saved.id,
        name: saved.name,
        hasDelivery: saved.delivery !== undefined,
        schedule: schedules[0],
      });
    } catch {
      setScheduleSet({
        id: selectedModelSummary.id,
        name: selectedModelSummary.name,
        hasDelivery: selectedModelSummary.hasDelivery === true,
      });
    }
    setIsScheduleOpen(true);
  }, [selectedModelSummary, setIsScheduleOpen, setScheduleSet]);

  // Create a schedule for the open set (POST /members/schedules, task 5.2). The
  // editor awaits this; a reject keeps the modal open with an error.
  const handleScheduleCreate = useCallback(
    async (cadence: MemberScheduleCadence, enabled: boolean) => {
      if (!scheduleSet) {
        return;
      }
      await createSchedule(scheduleSet.id, cadence, enabled);
      toast({ title: t('analytics.schedule.saved'), status: 'success' });
    },
    [scheduleSet, toast, t],
  );

  // Update the open set's existing schedule (PUT /members/schedules/{id}).
  const handleScheduleUpdate = useCallback(
    async (cadence: MemberScheduleCadence, enabled: boolean) => {
      if (!scheduleSet?.schedule) {
        return;
      }
      await updateSchedule(scheduleSet.schedule.scheduleId, cadence, enabled);
      toast({ title: t('analytics.schedule.saved'), status: 'success' });
    },
    [scheduleSet, toast, t],
  );

  // Delete the open set's schedule (DELETE /members/schedules/{id}).
  const handleScheduleDelete = useCallback(async () => {
    if (!scheduleSet?.schedule) {
      return;
    }
    await deleteSchedule(scheduleSet.schedule.scheduleId);
    toast({ title: t('analytics.schedule.deleted'), status: 'success' });
  }, [scheduleSet, toast, t]);

  // After a save/update, refresh the dropdown so the change appears immediately,
  // and (re)select the saved set so the user can run it. A save returns the new
  // set id; an update reuses the existing id (both are the backend `set_id`
  // string).
  const handlePickerSaved = useCallback(
    async (_config: PivotConfig, _name: string, modelId?: string) => {
      await refreshSavedModels();
      if (typeof modelId === 'string') {
        setSelectedValue(`${MODEL_PREFIX}${modelId}`);
      }
    },
    [refreshSavedModels, setSelectedValue],
  );

  // Delete: explicit, confirmed (R4.4b). The confirm dialog is opened by the
  // Delete button; this performs the delete, refreshes the list, and clears the
  // selection/result if the deleted set was selected.
  const handleConfirmDelete = useCallback(async () => {
    if (!pendingDelete) {
      return;
    }
    setIsDeleting(true);
    try {
      await deleteAnalyticsSet(pendingDelete.id);
      toast({ title: t('analytics.pivotViews.lifecycle.deleted'), status: 'success' });
      const wasSelected = selectedValue === `${MODEL_PREFIX}${pendingDelete.id}`;
      await refreshSavedModels();
      if (wasSelected) {
        setSelectedValue('');
        setResult(null);
        setResultConfig(null);
      }
      setPendingDelete(null);
    } catch {
      toast({ title: t('analytics.pivotViews.lifecycle.deleteError'), status: 'error' });
    } finally {
      setIsDeleting(false);
    }
  }, [
    pendingDelete,
    selectedValue,
    refreshSavedModels,
    setSelectedValue,
    setResult,
    setResultConfig,
    toast,
    t,
  ]);

  // Deliver now: send the CURRENT pivot result (on-screen rows) to the set's
  // stored fixed recipients as a CSV — the one-button equivalent of Export CSV
  // -> Email, via the ad-hoc path. (The old saved-set /deliver route recomputed
  // rows server-side and leaked the whole raw member table; it is no longer used
  // here.)
  const handleDeliverNow = useCallback(async () => {
    if (!selectedModelSummary || isDeliveringNow) {
      return;
    }
    // Deliver now sends the CURRENT pivot RESULT (the on-screen rows) — it is the
    // one-button equivalent of Export CSV -> Email, reusing the SAME proven
    // ad-hoc `to_fixed` + `attachment:'csv'` path (`sendAdHocMail`) that carries
    // the frontend's `exportRows`. It does NOT call the saved-set `/deliver`
    // server path, which recomputes rows server-side and (with the interim
    // pass-through runner) would ship the whole raw member table — a data leak.
    // Here the ROWS come from the screen (filtered + projected to the result
    // columns) and only the fixed RECIPIENTS come from the set's stored delivery.
    if (!result) {
      // Nothing on screen to deliver — Deliver now operates on a produced result.
      toast({ title: t('analytics.delivery.deliverNowNeedsResult'), status: 'warning' });
      return;
    }
    setIsDeliveringNow(true);
    try {
      // Read the set's stored fixed recipients (the summary carries only
      // `hasDelivery`, not the recipient list). A fetch failure surfaces below.
      const saved = await getAnalyticsSet(selectedModelSummary.id);
      const delivery = saved.delivery;
      if (!delivery || delivery.mode !== 'to_fixed') {
        toast({ title: t('analytics.delivery.deliverNowNeedsFixed'), status: 'warning' });
        return;
      }
      const recipients = (delivery.recipients ?? []).filter(
        (r): r is string => typeof r === 'string' && r.trim().length > 0,
      );
      if (recipients.length === 0) {
        toast({ title: t('analytics.delivery.deliverNowNeedsFixed'), status: 'warning' });
        return;
      }
      // Send the ON-SCREEN result rows to the stored fixed addresses as a CSV —
      // identical shape to handleSendCsvMail, just with the recipients sourced
      // from the saved delivery instead of a typed-in dialog.
      const body: AdHocMailBody = {
        mode: 'to_fixed',
        result_rows: exportRows as Array<Record<string, unknown>>,
        recipients,
        template_id: null,
        attachment: 'csv',
        ...(selectedSet?.optionValue ? { set_id: selectedSet.optionValue } : {}),
      };
      const res = await sendAdHocMail(body);
      toast({
        title: t('analytics.delivery.deliverNowQueued', { count: res.enqueued }),
        status: 'success',
      });
      void recordAnalyticsOutput({
        outputKind: 'csv_export',
        setKey: selectedSet?.optionValue,
        recordCount: exportRows.length,
        filterSummary: { columns: result.columns.length, delivery: 'deliver_now' },
      });
    } catch (err) {
      // Typed refusal (not-certified) or network error -> clear bilingual toast.
      applyApiError(err, { toast, t });
    } finally {
      setIsDeliveringNow(false);
    }
  }, [
    selectedModelSummary,
    isDeliveringNow,
    result,
    exportRows,
    selectedSet,
    toast,
    t,
    setIsDeliveringNow,
  ]);

  return {
    isPickerOpen,
    setIsPickerOpen,
    pickerModel,
    pickerSeed,
    pendingDelete,
    setPendingDelete,
    isDeleting,
    cancelDeleteRef,
    handleNewSet,
    handleSaveAs,
    handleUpdate,
    handleDelivery,
    handleDeliverySave,
    handleDeliveryClear,
    handleSchedule,
    handleScheduleCreate,
    handleScheduleUpdate,
    handleScheduleDelete,
    handlePickerSaved,
    handleConfirmDelete,
    handleDeliverNow,
  };
}
