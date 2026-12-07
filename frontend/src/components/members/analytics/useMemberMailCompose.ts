/**
 * The mail-compose TEMPLATE cluster (picker state, option loading, seeding, the management
 * surface) and the ad-hoc send-body builder.
 *
 * Extracted from `MemberMailCompose.tsx` (code-quality-fixes-2026-12-03 task 23): the
 * template / body cluster moved as a unit with its rationale comments. The modal keeps the
 * compose state, the recipient + attachment inputs, the send/confirm flow and the render tree;
 * every setter is passed in, so identity stays stable and the bodies are unchanged.
 */

import { useEffect, useMemo, useState } from 'react';
import type { Dispatch, SetStateAction } from 'react';
import { useToast } from '@chakra-ui/react';
import { useTypedTranslation } from '../../../hooks/useTypedTranslation';
import type { MemberRow } from '../../../types/members';
import type { AdHocMailBody } from '../../../services/membersApiService';
import {
  listMemberTemplates,
  getMemberTemplate,
} from '../../../services/memberTemplateService';
import type { LazyOption } from '../../common/lazySelect.types';
import { resolveEmailField } from './analyticsConfig';
import { T, resolveTemplateSeed, sanitizeMailHtml } from './memberMailHelpers';

/** The modal-owned values the extracted cluster reads (setters stay stable). */
export interface UseMemberMailComposeArgs {
  isOpen: boolean;
  language: string;
  listTemplates: typeof listMemberTemplates;
  getTemplate: typeof getMemberTemplate;
  subject: string;
  setSubject: Dispatch<SetStateAction<string>>;
  body: string;
  setBody: Dispatch<SetStateAction<string>>;
  recipients: MemberRow[];
  attachCsv: boolean;
  setAttachCsv: Dispatch<SetStateAction<boolean>>;
  attachPdf: boolean;
  setAttachPdf: Dispatch<SetStateAction<boolean>>;
  canAttachCsv: boolean;
  canAttachPdf: boolean;
  externalEmails: string[];
  /** The compose CC addresses (R6): copied on every message; de-duped vs To on-plane. */
  ccEmails: string[];
  /** The explicit destination choice (5.1): `rows` = one mail per member; `list` = one mail to the typed set. */
  target: 'rows' | 'list';
  emailField: ReturnType<typeof resolveEmailField>;
  setExternalRaw: Dispatch<SetStateAction<string>>;
  setConfirming: Dispatch<SetStateAction<boolean>>;
  setSending: Dispatch<SetStateAction<boolean>>;
  setKey?: string;
}

/** The template + body state and handlers the mail-compose modal consumes. */
export interface MemberMailComposeState {
  selectedTemplateId: string;
  seeding: boolean;
  managerOpen: boolean;
  setManagerOpen: Dispatch<SetStateAction<boolean>>;
  templatesVersion: number;
  loadTemplateOptions: () => Promise<LazyOption[]>;
  handlePickTemplate: (templateId: string) => Promise<void>;
  handleTemplatesChanged: () => void;
  buildAdHocBody: () => AdHocMailBody;
}

/** Own the mail-compose template cluster + the ad-hoc body builder. */
export function useMemberMailCompose(args: UseMemberMailComposeArgs): MemberMailComposeState {
  const { t } = useTypedTranslation('members');
  const toast = useToast();
  const {
    isOpen,
    language,
    listTemplates,
    getTemplate,
    subject,
    setSubject,
    body,
    setBody,
    recipients,
    attachCsv,
    setAttachCsv,
    attachPdf,
    setAttachPdf,
    canAttachCsv,
    canAttachPdf,
    externalEmails,
    ccEmails,
    target,
    emailField,
    setExternalRaw,
    setConfirming,
    setSending,
    setKey,
  } = args;

  // Any change to the composed mail cancels a pending confirmation, so the user always confirms
  // the exact mail they are about to send. (The modal keeps its own copy for the render inputs;
  // this is the one the template picker calls.)
  const resetConfirm = () => setConfirming(false);

  // The stored-template picker (R2): the currently picked template id, whether a seed fetch is
  // in flight, and whether the management surface is open. A pick seeds subject/body but never
  // locks them — the picker is additive to the R1 external-recipients + attachment flow.
  const [selectedTemplateId, setSelectedTemplateId] = useState<string>('');
  const [seeding, setSeeding] = useState(false);
  const [managerOpen, setManagerOpen] = useState(false);
  // Bumped to force the LazySelect to re-resolve its (async) option list after the manager
  // creates/edits/deletes a template, so the picker reflects the latest library.
  const [templatesVersion, setTemplatesVersion] = useState(0);

  // Seed the subject/body from the bilingual template each time the modal opens,
  // and reset the attach toggles + confirm step. Keyed on open only so re-renders
  // never clobber the user's edits mid-compose.
  useEffect(() => {
    if (!isOpen) {
      return;
    }
    setSubject(t(`${T}.subjectTemplate`));
    setBody(t(`${T}.bodyTemplate`));
    setAttachCsv(false);
    setAttachPdf(false);
    setExternalRaw('');
    setConfirming(false);
    setSending(false);
    setSelectedTemplateId('');
    setSeeding(false);
    setManagerOpen(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen]);

  // The (async) option source for the template picker: list the tenant's templates and map each
  // to a LazyOption keyed by template_id, labelled by name. A non-ok list (or a thrown error)
  // yields an empty picker rather than a crash — the user can still compose/send without one.
  const loadTemplateOptions = useMemo(
    () => async (): Promise<LazyOption[]> => {
      const result = await listTemplates();
      if (!result.ok) {
        return [];
      }
      // Mail compose only offers MAIL templates. Label templates (kind:"label") live in
      // the SAME `template#` store but belong to the "Generate address labels" modal — a
      // label template carries `lines`, no subject/body, so picking it here would do nothing.
      return result.data
        .filter((tpl) => tpl.kind !== 'label')
        .map((tpl) => ({ value: tpl.template_id, label: tpl.name }));
    },
    [listTemplates],
  );

  // Picking a template fetches it by id, resolves the seed for the active language, and SEEDS
  // the (still-editable) subject + body (R2). A failed fetch surfaces a toast and leaves the
  // composed text untouched. Any pick clears a pending confirmation.
  const handlePickTemplate = async (templateId: string) => {
    setSelectedTemplateId(templateId);
    resetConfirm();
    if (!templateId) {
      return;
    }
    setSeeding(true);
    try {
      const result = await getTemplate(templateId);
      if (!result.ok) {
        toast({ title: t(`${T}.templates.loadError`), status: 'error' });
        return;
      }
      const seed = resolveTemplateSeed(result.data, language);
      if (seed) {
        setSubject(seed.subject);
        setBody(seed.body);
      }
    } catch {
      toast({ title: t(`${T}.templates.loadError`), status: 'error' });
    } finally {
      setSeeding(false);
    }
  };

  // After the manager mutates the library, re-resolve the picker options and (if the selected
  // template was deleted) the caller can re-pick. We just bump the dep key.
  const handleTemplatesChanged = () => setTemplatesVersion((v) => v + 1);

  /**
   * Resolve the ad-hoc attachment KIND the compose carries (R3): the Avery-labels
   * toggle maps to the SAM `pdf_labels` kind, the CSV toggle to `csv`. `null` when
   * neither is toggled (or its builder/mapping is unavailable). The SAM worker
   * builds the actual attachment bytes from the result rows on-plane — the
   * frontend ships only the kind, never a base64 payload (steering 35).
   */
  const resolveAttachmentKind = (): AdHocMailBody['attachment'] => {
    if (attachPdf && canAttachPdf) {
      return 'pdf_labels';
    }
    if (attachCsv && canAttachCsv) {
      return 'csv';
    }
    return null;
  };

  /**
   * Build the ad-hoc compose body for `POST /members/mail/send` (mail-spec task 2.3).
   *
   * Mode selection: a send carrying typed FIXED recipients and/or an attachment is a
   * `to_fixed` send (one message to the fixed list, the worker builds the attachment
   * from the rows); otherwise it is a `per_recipient` fan-out mailing each result row
   * individually. `tenant_id` + Reply-To are NEVER sent — the route derives them from
   * the verified JWT (verify-before-trust, R4.3).
   */
  const buildAdHocBody = (): AdHocMailBody => {
    const attachment = resolveAttachmentKind();
    const toFixed = target === 'list' || externalEmails.length > 0 || attachment !== null;
    const rows = (recipients ?? []) as Array<Record<string, unknown>>;
    // SANITIZE THE BODY BEFORE SEND — not just before preview (CodeQL
    // `js/xss-through-dom`). The composed body is untrusted (tenant-authored)
    // input; it must never leave the browser carrying active content that could
    // be delivered to a recipient. We run it through the SAME DOMPurify seam the
    // preview uses, so a `<script>` / `onerror=` payload is stripped from the send
    // path identically to the preview. The subject ships as plain text.
    const safeBodyHtml = sanitizeMailHtml(body);
    if (toFixed) {
      return {
        mode: 'to_fixed',
        result_rows: rows,
        recipients: externalEmails,
        target: 'list',
        merge: 'none',
        cc: ccEmails,
        template_id: selectedTemplateId || null,
        attachment,
        subject,
        body_html: safeBodyHtml,
        ...(setKey ? { set_id: setKey } : {}),
      };
    }
    return {
      mode: 'per_recipient',
      result_rows: rows,
      target: 'rows',
      merge: 'per_target',
      cc: ccEmails,
      template_id: selectedTemplateId || null,
      // Carry the resolved email column as the per-recipient address path override
      // only when it resolved; otherwise the route falls back to its default.
      recipient_field: emailField ?? null,
      subject,
      body_html: safeBodyHtml,
      ...(setKey ? { set_id: setKey } : {}),
    };
  };

  return {
    selectedTemplateId,
    seeding,
    managerOpen,
    setManagerOpen,
    templatesVersion,
    loadTemplateOptions,
    handlePickTemplate,
    handleTemplatesChanged,
    buildAdHocBody,
  };
}
