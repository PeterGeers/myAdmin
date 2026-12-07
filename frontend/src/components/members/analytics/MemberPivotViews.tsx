/**
 * MemberPivotViews — the Pivot Views sub-panel of the Member Analytics surface
 * (C4, tasks 7.3 + 7.5).
 *
 * Task 7.5 adds the full save lifecycle for MEMBER sets, all through the Members
 * module's OWN `/members/analytics-sets` DynamoDB CRUD (`membersApiService`,
 * tenant-scoped by the Lambda), NOT the Flask `/api/pivot/models` MySQL store —
 * a SAM module owns its data on its own plane (F-012):
 *   - **New set** — compose + save a brand-new set via the field picker (R4.4);
 *   - **Save as** — save the selected preset/set as a NEW variant, its
 *     definition filters carried into the new set (R4.4);
 *   - **Update** — edit the selected saved set in place via `updateAnalyticsSet`
 *     (its own definition filters round-trip, R4.4);
 *   - **Delete** — explicit, confirmed delete via `deleteAnalyticsSet`.
 * After any save/update/delete the saved-set dropdown is refreshed so the
 * change appears immediately. Every one of these is an EXPLICIT user action
 * (R4.4b); the page's live row/scope filter is never baked into a saved set
 * (R4.4a) — the picker is never handed `processedData`.
 *
 * The Pivot Views area lets a user run a member pivot/list *set* against the
 * page's OWN scope-authorized, filtered dataset (`processedData`, Option A /
 * R1.5 / R5.1) and render the result through the framework's existing
 * `PivotResultTable` (REUSE — no bespoke result table, R4.7). A "set" is a
 * **saved member set** (R4.6 / R5.2) — a tenant-saved analytics set from the
 * Members API `listAnalyticsSets()`. The Members Lambda returns ONLY this
 * tenant's member sets, so no client-side data-source filter is needed (another
 * module's sets can never leak into the member surface). There are no predefined
 * presets: every view is one the user built generically (group/filter on field
 * names directly) and saved.
 *
 * Selecting a set does NOT run anything — running is an EXPLICIT action (R1.6):
 * the user picks a set, then clicks Execute, and only then is
 * `executeMemberPivot(processedData, config, fieldConfig)` (task 7.1, the client
 * adapter) called and its `PivotResult` rendered. Nothing is pivoted/listed on
 * open, and nothing auto-runs on selection (R1.6 — no auto-run).
 *
 * Resolving the chosen set's `PivotConfig`: a saved set carries only summary
 * metadata in the list, so its full definition is fetched on Execute via
 * `getAnalyticsSet(id)` (which converts the module's snake_case definition into a
 * camelCase `PivotConfig`). The saved set's own definition filters travel with it
 * (R4.4); the page's live filter is NOT baked in (R4.4a) — the adapter runs over
 * `processedData` as-is.
 *
 * Exports mount into the capability-gated, test-visible `pivot-result-actions`
 * slot (gated by `capabilities.canExport` = members:export). Within the slot the
 * Mail action carries an ADDITIONAL tenant gate (pivot-output-actions R0/R1 task
 * 1.3): the compose/send path is OFFERED only when the tenant is mail-enabled —
 * the R0 `config#mail` flag surfaced on the field config as `mail_enabled`;
 * otherwise the action is HIDDEN with the shared degradation reason (mirroring how
 * the labels action degrades when the tenant has no label template). Task 8.1 wires CSV
 * export of the produced `PivotResult` here, REUSING `csvExport.ts` (no bespoke
 * CSV): a result column's `name` is the util's key + header, so the SAME mapping
 * exports an AGGREGATE result (group + aggregate columns) and a filtered-LIST
 * result (one row per member, R4.11). PDF labels / SES mail follow in tasks
 * 8.2 / 9.x into the same slot.
 *
 * No hardcoded English: every label resolves from the `members` namespace
 * (`analytics.pivotViews.*`, `analytics.states.*`, task 0.3), bilingual via the
 * active language. Keyboard-accessible: the dropdown is a native `<select>` and
 * Execute is a native button, each with an associated bilingual label.
 *
 * @module components/members/analytics/MemberPivotViews
 * @see .kiro/specs/Members/member-analytics (design C4; requirements R4.1, R4.6, R4.7, R5.2, R1.6)
 */

import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Box, VStack } from '@chakra-ui/react';
import { useTypedTranslation } from '../../../hooks/useTypedTranslation';
import type { PivotConfig, PivotResult } from '../../../types/pivot';
import type { MemberAnalyticsSetSummary } from '../../../types/members';
import { useTenant } from '../../../context/TenantContext';
import {
  listMemberTemplates as realListMemberTemplates,
  type MemberTemplateDto,
} from '../../../services/memberTemplateService';
import type { MemberAnalyticsAreaProps } from './areas/types';
import { executeMemberPivot } from './memberPivotAdapter';
import { applyDefinitionFilters } from './analyticsConfig';
import MemberPivotResultActions from './MemberPivotResultActions';
import MemberPivotToolbar from './MemberPivotToolbar';
import MemberPivotModals from './MemberPivotModals';
import { useMemberPivotExport } from './useMemberPivotExport';
import { useMemberPivotSetActions } from './useMemberPivotSetActions';
import { usePivotModalState } from './usePivotModalState';
import { useMemberSetLibrary } from './useMemberSetLibrary';
import { type SelectableSet, resolveConfig } from './memberPivotViewsHelpers';

/**
 * The optional injectable template loader (labels sub-spec R-L2, task 3.1). The
 * labels action gate needs to know whether the tenant has ≥1 `kind:"label"`
 * template; it loads them via `listMemberTemplates`. The prop defaults to the
 * real service and exists only so a test can inject a fake (no network).
 */
interface MemberPivotViewsProps extends MemberAnalyticsAreaProps {
  /** Injectable template-list loader; defaults to the real `listMemberTemplates`. */
  listTemplates?: typeof realListMemberTemplates;
}

const MemberPivotViews: React.FC<MemberPivotViewsProps> = ({
  processedData,
  fieldConfig,
  language,
  capabilities,
  listTemplates = realListMemberTemplates,
}) => {
  const { t } = useTypedTranslation('members');
  // The active tenant's name feeds the shared export filename rule
  // (`{Tenant}-{Pivot}.csv`), same source as the Members Overview page.
  const { currentTenant } = useTenant();

  // The saved-set + preferred-list LIBRARY bundle (saved member sets, the
  // per-user preferred ref list, and the dropdown / library derivations +
  // mutations) lives in a cohesive hook (code-quality split task 5) — same
  // inputs, zero behaviour change. `savedModels` + `refreshSavedModels` feed the
  // selection/lifecycle logic that stays here.
  const {
    savedModels,
    refreshSavedModels,
    sets,
    dropdownSets,
    libraryFilter,
    setLibraryFilter,
    filteredLibraryItems,
    isSavingPreferred,
    handleAddRef,
    handleRemovePreferred,
  } = useMemberSetLibrary(t);

  // The tenant's LABEL templates (`kind:"label"`), loaded once on mount (labels
  // sub-spec R-L2, task 3.1). Their mere EXISTENCE (≥1) gates the "Generate
  // address labels" action — see `hasLabelTemplate` / `canGenerateLabels` below.
  // FAIL-CLOSED: a non-ok result or a throw leaves this empty, so the action is
  // simply hidden with the bilingual degradation reason — never a crash.
  const [labelTemplates, setLabelTemplates] = useState<MemberTemplateDto[]>([]);

  // The currently SELECTED option value — selection alone runs nothing (R1.6).
  const [selectedValue, setSelectedValue] = useState<string>('');

  // The produced result (null until the user explicitly Executes). Also tracks
  // the config that produced it so the result table formats correctly.
  const [result, setResult] = useState<PivotResult | null>(null);
  const [resultConfig, setResultConfig] = useState<PivotConfig | null>(null);
  const [isExecuting, setIsExecuting] = useState(false);

  // The rows currently VISIBLE in the result table — i.e. after the user's
  // in-table column filters/sort (reported by PivotResultTable via
  // onVisibleRowsChange). Every export (CSV / PDF labels / mail) operates on
  // THESE rows, so a filtered-down table exports exactly the subset the user
  // sees (findings: "table filters do not limit the export"). Defaults to the
  // full result until the table reports its filtered set.
  const [visibleRows, setVisibleRows] = useState<Record<string, unknown>[]>([]);
  const [selectedRows, setSelectedRows] = useState<Record<string, unknown>[]>([]);


  // The modal-open state (mail / delivery / deliver-now / schedule / labels / library /
  // mail-status) lives in its own hook (code-quality-fixes-2026-12-01 task 10); this view
  // keeps the handlers, the derived values and the render tree.
  const {
    isMailOpen,
    setIsMailOpen,
    isDeliveryOpen,
    setIsDeliveryOpen,
    deliverySet,
    setDeliverySet,
    isDeliveringNow,
    setIsDeliveringNow,
    isDeliverNowConfirmOpen,
    setIsDeliverNowConfirmOpen,
    deliverNowCancelRef,
    isScheduleOpen,
    setIsScheduleOpen,
    scheduleSet,
    setScheduleSet,
    isLabelsOpen,
    setIsLabelsOpen,
    isLibraryOpen,
    setIsLibraryOpen,
    isMailStatusOpen,
    setIsMailStatusOpen,
  } = usePivotModalState();

  // Whether the caller may MUTATE the preferred list / create a shared set. The
  // backend gates the preferred-list PUT + set create on members:export OR
  // members:write (R11); mirror that here so a read-only caller sees the list but
  // no add/remove/reorder controls and no create-set actions.
  const canManageSets = capabilities.canExport || capabilities.canWrite === true;
  // Deleting a saved set from the shared library is gated by `isAdmin` — the
  // page computes the privileged delete role rule ((Regio_All AND Members_CRUD)
  // OR Tenant_Admin) and passes it as this flag. NOTE: plain members:write
  // (Members_CRUD) alone does NOT grant delete here (unlike add/edit), so this
  // deliberately does not OR in `canWrite`.
  const canDeleteSets = capabilities.isAdmin === true;
  // Whether the caller may SCHEDULE a set (R5): the backend gates schedule CRUD on
  // `members:admin` OR (`members:write` + the `["*"]` all-regions grant). The page
  // computes exactly that tenant-wide rule — ((Regio_All AND Members_CRUD) OR
  // Tenant_Admin) — and passes it as `capabilities.isAdmin` (the same flag that
  // gates set-delete). A region-NARROWED CRUD user therefore does NOT get the
  // Schedule action, matching R5 (an unattended run must never replay a partial
  // regional slice). The backend remains authoritative; this only avoids offering
  // a dead action.
  const canSchedule = capabilities.isAdmin === true;

  // Load the tenant's LABEL templates on mount (labels sub-spec R-L2, task 3.1).
  // Only `kind:"label"` templates matter here — a mail template never gates the
  // labels action. FAIL-CLOSED: a non-ok result OR a thrown network error leaves
  // the list empty (action hidden with the bilingual reason), never a crash. The
  // loader is injectable via the `listTemplates` prop so a test can supply a fake.
  const reloadLabelTemplates = useCallback(async () => {
    try {
      const res = await listTemplates();
      setLabelTemplates(res.ok ? res.data.filter((tpl) => tpl.kind === 'label') : []);
    } catch {
      setLabelTemplates([]);
    }
  }, [listTemplates]);

  useEffect(() => {
    let active = true;
    listTemplates()
      .then((res) => {
        if (!active) {
          return;
        }
        setLabelTemplates(
          res.ok ? res.data.filter((tpl) => tpl.kind === 'label') : [],
        );
      })
      .catch(() => {
        if (active) {
          setLabelTemplates([]);
        }
      });
    return () => {
      active = false;
    };
  }, [listTemplates]);

  const selectedSet = useMemo(
    () => sets.find((s) => s.optionValue === selectedValue),
    [sets, selectedValue],
  );

  // Run a set end-to-end given an EXPLICIT set object (never reading selection
  // from state). This is the single execute core both the Execute button and a
  // preferred/library Run call, so a Run can SELECT and RUN a set in the same
  // tick without waiting for a `selectedSet` state round-trip (findings: "the
  // preferred-list Run button does nothing" — it only set state, and
  // handleExecute then read a stale selection). Returns nothing; it resolves the
  // set's config, applies the set's own definition filters + any selector-driven
  // year filter, runs the client adapter over `processedData` (R4.4a — the
  // page's live filter is not re-baked), and renders the result.
  //
  // A preferred/library Run and the Execute button both run the set's own saved
  // config (incl. its saved generic definition filters, issue 3).
  const executeSet = useCallback(
    async (set: SelectableSet) => {
      setIsExecuting(true);
      try {
        const config = await resolveConfig(set);
        if (!config) {
          return;
        }

        // The client adapter aggregates/lists its input rows as-is and does not
        // itself apply `config.filters`, so every saved equality definition
        // filter (e.g. {clubblad:'Papier'}, issue 3) is applied HERE via
        // applyDefinitionFilters, narrowing the page's own filtered dataset
        // (R4.4a — the page's live filter is NOT re-baked; we run over
        // processedData as-is). A jubilee / new-member list is reached by the
        // user filtering the calculated years-member / joined_date field in the
        // generic set definition — no dedicated selector machinery.
        const rows = applyDefinitionFilters(
          processedData,
          config.filters,
          fieldConfig ?? undefined,
        );

        const pivotResult = executeMemberPivot(
          rows,
          config,
          fieldConfig ?? undefined,
        );
        setResult(pivotResult);
        setResultConfig(config);
      } finally {
        setIsExecuting(false);
      }
    },
    [processedData, fieldConfig],
  );

  // Execute is the ONLY thing the Execute button runs (R1.6 — explicit action).
  // It runs the currently-SELECTED set.
  const handleExecute = useCallback(() => {
    if (!selectedSet) {
      return;
    }
    void executeSet(selectedSet);
  }, [selectedSet, executeSet]);

  // The currently-selected saved set's summary (undefined for a preset or when
  // nothing is selected) — gates the Update / Delete actions, which apply only to
  // a tenant-saved member set.
  const selectedModelSummary = useMemo<MemberAnalyticsSetSummary | undefined>(() => {
    if (selectedSet?.source !== 'model' || typeof selectedSet.modelId !== 'string') {
      return undefined;
    }
    return savedModels.find((m) => m.id === selectedSet.modelId);
  }, [selectedSet, savedModels]);

  // The produced-result EXPORT bundle (column-header label map, export rows, CSV
  // download + "send CSV by email" dialog, the base64 CSV builder, and the
  // labels/mail content gates) lives in a cohesive hook (code-quality split task
  // 5) — same inputs, zero behaviour change. `visibleRows` (reported by the
  // result table) feeds `exportRows` so every export honors the in-table filters.
  const {
    columnLabels,
    exportRows,
    mailEnabled,
    canGenerateLabels,
    buildCsvBase64,
    handleExportCsv,
    isCsvMailOpen,
    setIsCsvMailOpen,
    csvMailTo,
    setCsvMailTo,
    csvMailSending,
    csvMailValid,
    csvMailCancelRef,
    handleOpenCsvMail,
    handleSendCsvMail,
  } = useMemberPivotExport({
    result,
    resultConfig,
    selectedSet,
    fieldConfig,
    language,
    capabilities,
    labelTemplates,
    currentTenant,
    visibleRows,
    t,
  });

  // The set-LIFECYCLE cluster (the picker/delete state + every action on the selected saved set)
  // lives in `useMemberPivotSetActions` (code-quality-fixes-2026-12-03 task 23); this view keeps
  // the selection/execution logic, the derived values and the render tree.
  const {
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
  } = useMemberPivotSetActions({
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
  });

  return (
    <Box data-testid="member-pivot-views">
      <VStack align="stretch" spacing={4}>
        <MemberPivotToolbar
          t={t}
          dropdownSets={dropdownSets}
          selectedValue={selectedValue}
          onSelectValue={setSelectedValue}
          onExecute={handleExecute}
          selectedSet={selectedSet}
          isExecuting={isExecuting}
          capabilities={capabilities}
          onOpenLibrary={() => setIsLibraryOpen(true)}
          onOpenMailStatus={() => setIsMailStatusOpen(true)}
          canManageSets={canManageSets}
          onNewSet={handleNewSet}
          onSaveAs={handleSaveAs}
          onUpdate={handleUpdate}
          onDelivery={handleDelivery}
          onSchedule={handleSchedule}
          selectedModelSummary={selectedModelSummary}
          isDeliveringNow={isDeliveringNow}
          onRequestDeliverNow={() => setIsDeliverNowConfirmOpen(true)}
          canSchedule={canSchedule}
          setsCount={sets.length}
        />

        {/* The produced result (REUSE PivotResultTable, R4.7) + the
            capability-gated export-actions slot. Rendered only AFTER an explicit
            Execute — null until then (R1.6). Extracted into a sibling
            presentational component (code-quality split task 4); all state +
            handlers stay here, so behaviour is unchanged. */}
        {result && resultConfig && (
          <MemberPivotResultActions
            result={result}
            resultConfig={resultConfig}
            isExecuting={isExecuting}
            onVisibleRowsChange={setVisibleRows}
            onSelectionChange={setSelectedRows}
            columnLabels={columnLabels}
            capabilities={capabilities}
            mailEnabled={mailEnabled}
            canGenerateLabels={canGenerateLabels}
            onExportCsv={handleExportCsv}
            onOpenCsvMail={handleOpenCsvMail}
            onOpenMail={() => setIsMailOpen(true)}
            onOpenLabels={() => setIsLabelsOpen(true)}
            t={t}
          />
        )}
      </VStack>

      {/* The Pivot Views modal / dialog cluster — library browser, mail-status,
          field picker, mail compose, delivery / schedule editors, address-labels,
          and the delete / csv-mail / deliver-now confirmations. Extracted into a
          sibling presentational component (code-quality split task 5); all state
          + handlers stay here, so every mount gate, testid, and i18n key is
          unchanged. */}
      <MemberPivotModals
        fieldConfig={fieldConfig}
        language={language}
        capabilities={capabilities}
        t={t}
        result={result}
        columnLabels={columnLabels}
        exportRows={exportRows}
        selection={selectedRows}
        mailEnabled={mailEnabled}
        canGenerateLabels={canGenerateLabels}
        labelTemplates={labelTemplates}
        buildCsvBase64={buildCsvBase64}
        onReloadLabelTemplates={reloadLabelTemplates}
        isLibraryOpen={isLibraryOpen}
        onLibraryClose={() => setIsLibraryOpen(false)}
        libraryFilter={libraryFilter}
        onLibraryFilterChange={setLibraryFilter}
        filteredLibraryItems={filteredLibraryItems}
        canManageSets={canManageSets}
        canDeleteSets={canDeleteSets}
        isSavingPreferred={isSavingPreferred}
        onAddRef={handleAddRef}
        onRemovePreferred={handleRemovePreferred}
        onRequestDelete={({ id, name }) =>
          setPendingDelete({ id, name, kind: 'count' })
        }
        isMailStatusOpen={isMailStatusOpen}
        onMailStatusClose={() => setIsMailStatusOpen(false)}
        isPickerOpen={isPickerOpen}
        onPickerClose={() => setIsPickerOpen(false)}
        pickerSeed={pickerSeed}
        pickerModel={pickerModel}
        onPickerSaved={handlePickerSaved}
        isMailOpen={isMailOpen}
        onMailClose={() => setIsMailOpen(false)}
        isLabelsOpen={isLabelsOpen}
        onLabelsClose={() => setIsLabelsOpen(false)}
        deliverySet={deliverySet}
        isDeliveryOpen={isDeliveryOpen}
        onDeliveryClose={() => setIsDeliveryOpen(false)}
        onDeliverySave={handleDeliverySave}
        onDeliveryClear={handleDeliveryClear}
        scheduleSet={scheduleSet}
        isScheduleOpen={isScheduleOpen}
        onScheduleClose={() => setIsScheduleOpen(false)}
        onScheduleCreate={handleScheduleCreate}
        onScheduleUpdate={handleScheduleUpdate}
        onScheduleDelete={handleScheduleDelete}
        pendingDelete={pendingDelete}
        isDeleting={isDeleting}
        cancelDeleteRef={cancelDeleteRef}
        onDeleteCancel={() => setPendingDelete(null)}
        onConfirmDelete={handleConfirmDelete}
        isCsvMailOpen={isCsvMailOpen}
        onCsvMailClose={() => {
          if (!csvMailSending) {
            setIsCsvMailOpen(false);
          }
        }}
        csvMailTo={csvMailTo}
        onCsvMailToChange={setCsvMailTo}
        csvMailValid={csvMailValid}
        csvMailSending={csvMailSending}
        csvMailCancelRef={csvMailCancelRef}
        onSendCsvMail={handleSendCsvMail}
        selectedModelSummary={selectedModelSummary}
        isDeliverNowConfirmOpen={isDeliverNowConfirmOpen}
        onDeliverNowConfirmClose={() => {
          if (!isDeliveringNow) {
            setIsDeliverNowConfirmOpen(false);
          }
        }}
        isDeliveringNow={isDeliveringNow}
        deliverNowCancelRef={deliverNowCancelRef}
        onDeliverNowConfirm={() => {
          setIsDeliverNowConfirmOpen(false);
          void handleDeliverNow();
        }}
      />

    </Box>
  );
};

export default MemberPivotViews;
