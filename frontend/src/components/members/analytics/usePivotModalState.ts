/**
 * The pivot view's MODAL-OPEN state (mail compose, delivery, deliver-now, schedule, labels,
 * library, mail-status).
 *
 * Extracted VERBATIM from `MemberPivotViews.tsx` (code-quality-fixes-2026-12-01 task 10): a pure
 * structural move, no behaviour change. Every value here is plain `useState` / `useRef` with no
 * external input, so the cluster can move as a unit while the component keeps its handlers, its
 * derived values and its render tree unchanged. The rationale comments moved with the state.
 */

import { useRef, useState } from 'react';
import type { MemberDelivery, MemberSchedule } from '../../../types/members';

/** The modal-open state the pivot view owns (each pair is a React state tuple). */
export interface PivotModalState {
  isMailOpen: boolean;
  setIsMailOpen: React.Dispatch<React.SetStateAction<boolean>>;
  isDeliveryOpen: boolean;
  setIsDeliveryOpen: React.Dispatch<React.SetStateAction<boolean>>;
  deliverySet: { id: string; name: string; delivery?: MemberDelivery } | null;
  setDeliverySet: React.Dispatch<
    React.SetStateAction<{ id: string; name: string; delivery?: MemberDelivery } | null>
  >;
  isDeliveringNow: boolean;
  setIsDeliveringNow: React.Dispatch<React.SetStateAction<boolean>>;
  isDeliverNowConfirmOpen: boolean;
  setIsDeliverNowConfirmOpen: React.Dispatch<React.SetStateAction<boolean>>;
  deliverNowCancelRef: React.RefObject<HTMLButtonElement | null>;
  isScheduleOpen: boolean;
  setIsScheduleOpen: React.Dispatch<React.SetStateAction<boolean>>;
  scheduleSet: {
    id: string;
    name: string;
    hasDelivery: boolean;
    schedule?: MemberSchedule;
  } | null;
  setScheduleSet: React.Dispatch<
    React.SetStateAction<{
      id: string;
      name: string;
      hasDelivery: boolean;
      schedule?: MemberSchedule;
    } | null>
  >;
  isLabelsOpen: boolean;
  setIsLabelsOpen: React.Dispatch<React.SetStateAction<boolean>>;
  isLibraryOpen: boolean;
  setIsLibraryOpen: React.Dispatch<React.SetStateAction<boolean>>;
  isMailStatusOpen: boolean;
  setIsMailStatusOpen: React.Dispatch<React.SetStateAction<boolean>>;
}

/** Own the pivot view's modal-open state. */
export function usePivotModalState(): PivotModalState {
// --- Mail compose state (task 9.2). ----------------------------------------
// The SES mail compose modal is opened from the Mail button in the
// capability-gated `pivot-result-actions` slot (beside the CSV button). It
// mails the CURRENT result rows.
const [isMailOpen, setIsMailOpen] = useState(false);

// --- Delivery editor state (task 3.4 / R3). --------------------------------
// The "Delivery" lifecycle action (beside Update, on a selected SAVED set)
// opens MemberDeliveryEditor to edit the set's optional stored `delivery` block
// (mode / template / attachment / to_fixed recipients / shared label_options).
// The editor is seeded from the set's EXISTING delivery, which is only known
// once the full set is fetched (the list summary carries no delivery) — so
// opening Delivery loads the full set first, then opens the modal with its
// resolved delivery (undefined for a set with none yet).
const [isDeliveryOpen, setIsDeliveryOpen] = useState(false);
const [deliverySet, setDeliverySet] = useState<{
  id: string;
  name: string;
  delivery?: MemberDelivery;
} | null>(null);

// --- "Deliver now" state (mail-spec task 2.4 / R3.1/R3.2). -----------------
// The "Deliver now" lifecycle action (beside Delivery) RUNS a saved set's
// STORED `to_fixed` delivery immediately — the interactive trigger for the
// existing SAM deliver route (`POST /members/analytics-sets/{id}/deliver`),
// the gap R3.2 closes (the route existed but had no frontend caller). The run
// enqueues (a worker sends); the UI surfaces the accepted/queued receipt
// (R3.5) and any refusal (empty recipients / not-certified) as a clear error
// (R3.4). `isDeliveringNow` disables the action while the enqueue is in flight
// so a double-click never fires two runs.
const [isDeliveringNow, setIsDeliveringNow] = useState(false);
// Deliver now opens a confirm dialog FIRST (so an irreversible send is never
// fired blind — the redesign Q3 safety follow-up).
const [isDeliverNowConfirmOpen, setIsDeliverNowConfirmOpen] = useState(false);
const deliverNowCancelRef = useRef<HTMLButtonElement>(null);

// --- Schedule editor state (task 5.4 / R5). --------------------------------
// The "Schedule" lifecycle action (beside Delivery, on a selected SAVED set)
// opens MemberScheduleEditor to attach/manage the set's recurring run. A
// schedule can ONLY be attached to a set that HAS a delivery block (R5), so the
// action is gated on the set's delivery; it is also gated on the R5 ACCESS rule
// (members:admin OR members:write + all-regions) reflected client-side as
// `capabilities.isAdmin` (see `canSchedule` below). The set's existing delivery
// AND its current schedule are only known once the full set is fetched (the
// list summary carries neither) — so opening Schedule loads the full set +
// lists the set's schedules first, then opens the modal seeded with them.
const [isScheduleOpen, setIsScheduleOpen] = useState(false);
const [scheduleSet, setScheduleSet] = useState<{
  id: string;
  name: string;
  hasDelivery: boolean;
  schedule?: MemberSchedule;
} | null>(null);

// --- Address-label generate state (labels sub-spec task 3.2 / R-L2). -------
// The "Generate address labels" action in the `pivot-result-actions` slot
// (beside CSV / Mail) opens a modal hosting the TEMPLATE-DRIVEN
// `MemberLabelsPanel`, which lets the user pick a stored `kind:"label"`
// template + an Avery format + the shared per-run options and builds the PDF
// via `generateLabelTemplatePdf` (compose through `composeLabelLines`, NO
// `analytics.*` — R6). It operates on the CURRENT result rows (`exportRows` —
// the table's post-filter visible rows, R2/R3). The availability GATE
// (`canGenerateLabels` = members:export + ≥1 label template) decides whether
// the modal is reachable (below).
const [isLabelsOpen, setIsLabelsOpen] = useState(false);

// The "All sets" library modal (opened from the button beside the set
// dropdown). The main pane stays clean — the full library (browse / filter /
// add-to-preferred / reorder) lives in this modal, not inline.
const [isLibraryOpen, setIsLibraryOpen] = useState(false);

// --- Mail status/history state (mail-spec task 3.3 / R9). ------------------
// The "Mail status" entry point opens the send-status/history screen
// (MemberMailStatus) in a modal: a role-scoped list of send-runs + per-run
// FAILURE drill-down (R9.2), with honest "sent = SES accepted, not delivered"
// labelling (R9.4). The read routes it calls (`GET /members/mail-runs[/{id}]`)
// are gated `members:export` + role-scoped server-side (a user sees own runs,
// a Tenant_Admin all), so the entry point rides the same `members:export` gate
// the result-actions slot uses — it is NOT tied to a produced result (a user
// checks past sends independently of running a pivot).
const [isMailStatusOpen, setIsMailStatusOpen] = useState(false);

  return {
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
  };
}
