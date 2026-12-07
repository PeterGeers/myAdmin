/** Resolved field-config shapes (fields, groups, enum options, number format). */

import type { LocalizedLabel } from './common';
import type { ScopeDimension } from './scope';

/**
 * Where a resolved field came from (mirrors the module's `FieldOrigin`, design
 * C-FIELDS): the platform fixed base, a tenant overlay (parameter-driven), or a
 * derivation (calculated, read-only, never stored — R4.4). The frontend renders
 * all three uniformly; `calculated` fields are surfaced as READ-ONLY values.
 */
export type FieldOrigin = 'fixed' | 'variable' | 'calculated';

/**
 * The single-list PROVENANCE marker (Members config redesign Phase 3 step 8, R1.2),
 * mirroring the module's `FieldProvenance`. Phase 3 collapses the former two-section
 * fixed/overlay authoring split into ONE unified field list; each resolved field carries
 * this DERIVED badge indicating its origin for display:
 *
 *  - `base`            — a platform base field (fixed or calculated) with NO tenant override;
 *  - `tenant_added`    — a tenant-authored overlay field (added by the tenant);
 *  - `base_overridden` — a platform base field the tenant re-presents via a `fixed_overrides`
 *                        entry (relabel / regroup / tighten) — it stays a base field, immovable.
 *
 * Orthogonal to {@link FieldOrigin} (the STORAGE/source layer): provenance refines origin with
 * whether a base field carries a tenant presentation override. Additive to the served field
 * shape — the resolved field SET and `(group.order, field.order, key)` ordering are unchanged
 * (Property 1, R1.6). Absent on an older module build → the UI treats the field as `base`.
 */
export type FieldProvenance = 'base' | 'tenant_added' | 'base_overridden';

/**
 * One field descriptor from the resolved field config
 * (`GET /members/field-config`). Drives which columns the Members table shows,
 * how they are labeled, and how their value is rendered (parameter-driven overlay
 * fields + calculated read-only fields are first-class column candidates
 * alongside the fixed base — R5.1, R5.2).
 */
export interface FieldConfigField {
  /** Field key — matches a property on {@link Member}. */
  key: string;
  /**
   * STORAGE bucket (`personal` / `membership` / `overlay`), fixed by origin. Distinct from
   * {@link functional_group} (the parameter-driven display group). Carried through from the
   * resolved config so the modal can shape the nested write payload by storage group.
   */
  group?: string;
  /** Field label (localized object or plain string). */
  label?: string | LocalizedLabel;
  /** Value type hint (e.g. "string", "number", "date", "enum", "reference"). Drives cell/input formatting. */
  type?: string;
  /** Whether the field is required input (server-authoritative; the modal mirrors it for UX). */
  required?: boolean;
  /** Presentation/sort order. */
  order?: number;
  /**
   * Where the field came from (`fixed` ⊕ `variable` overlay ⊕ `calculated`).
   * A `calculated` field is derived + READ-ONLY (never stored, R4.4); the table
   * renders its value like any other field but never offers it for edit.
   */
  origin?: FieldOrigin;
  /**
   * The single-list PROVENANCE badge (Members config redesign Phase 3 step 8, R1.2):
   * `base` / `tenant_added` / `base_overridden`, DERIVED at resolve time by the module and
   * surfaced on the served field. The typed editor renders this as a per-field badge in the
   * unified field list that replaced the two-section fixed/overlay split. Additive — the
   * resolved field SET + `(group.order, field.order, key)` order are unchanged (Property 1).
   * Absent on an older module build → treated as `base`.
   */
  provenance?: FieldProvenance;
  /**
   * Field-level visibility gate (the authoritative candidate-column gate, R5.1).
   * When explicitly `false` the field is NOT a column candidate (the Members
   * table renders only visible fields). Omitted/`true` = visible.
   */
  visible?: boolean;
  /**
   * The PARAMETER-DRIVEN display group (R4.9) the modals SECTION by (design C-SURFACE),
   * orthogonal to the storage {@link group}. References a {@link FunctionalGroup.key} in
   * `FieldConfig.functional_groups`; a field whose group is absent from the catalog falls
   * back to a default section at render (Property 7).
   */
  functional_group?: string;
  /**
   * READ-ONLY marker: `true` for calculated (derived) fields, which are never editable (R4.4).
   * The edit/add modals render these as disabled/omit them from the write payload.
   */
  read_only?: boolean;
  /**
   * Per-field conditional-visibility condition (R4.12). A map `{ controllingKey: scalar | [values] }`
   * (implicit AND): the field is shown only when every entry holds for the current form values.
   * A hidden field is not rendered, not required, and not sent — mirrored authoritatively by the
   * server ({@link https} same rule). Absent/empty = always shown.
   */
  show_when?: Record<string, unknown> | null;
  /**
   * The `member_number` tenant format constraint (R4.8) — present only on that field. Drives
   * IMMEDIATE frontend format feedback for the manual-entry string; the server is authoritative.
   */
  member_number_format?: MemberNumberFormat | null;
  /**
   * Enum/reference options as served by the field config. Either a bare value list
   * (`string[]`) or rich `{ value, label{nl,en}, roles? }` entries (R4.11/R4.12). The
   * `roles` on an option is the value-level gate: the modal filters a dropdown to the
   * caller's permitted options as a CONVENIENCE (the domain rejects a disallowed value
   * authoritatively).
   */
  options?: Array<string | EnumOptionConfig> | null;
  /**
   * The SCOPE-AXIS attribute (R3.5/R3.6, single-vocabulary). When the field is a scope axis the
   * resolved config serves `scope = { enabled, required_for? }`. The scope VALUES are NOT carried
   * here — they ARE the field's enum values ({@link options}), the ONE vocabulary (R3.2/R3.3). The
   * field modal reads this to seed the scope section (an `enabled` toggle + a `required_for` roles
   * control); it does NOT render a separate scope-values list. Absent/null → the field is not a
   * scope axis. A legacy stored `scope.values` is honoured by the server as a migration fallback
   * only — never served back here.
   */
  scope?: { enabled?: boolean; required_for?: string[] } | null;
  /**
   * The four per-field PUBLIC-APPLICATION attributes the Application Form Builder authors onto
   * `config#fields` (spec 11, design §3.1/§4) and the SAM staff field-config read serves back so
   * the builder can re-seed its toggles/controls after a save (`_serialize_field`). Absent on an
   * older module build; the builder treats the resolved value as a fallback behind the working
   * overlay. The SAM write path stays the authoritative enforcer (R8).
   */
  /** On the public application form? (the on-the-form toggle, R2/R3). */
  application_visible?: boolean;
  /** Required ON the form (may TIGHTEN an optional field, never RELAX a platform-required one, R3.1). */
  application_required?: boolean;
  /** Enum SUBSET of the field's own choices (R3.2); `null`/absent = the full set. */
  application_choices?: string[] | null;
  /** A platform-known validator token (R3.3); `null`/absent = no format check. */
  format?: { checker: string; params?: Record<string, unknown> } | null;
  /**
   * Whether the field belongs to the compact (always-visible) view. When
   * omitted, the page treats the field as full-view-only (overlay column).
   */
  compact?: boolean;
}

/**
 * A rich enum option from the resolved field config (`{ value, label{nl,en}, roles? }`,
 * R4.11/R4.12). `roles` is the value-level role gate: when present, only a caller holding one
 * of these roles may select the option. An option with no `roles` is open to anyone who may
 * edit the field. Frontend filtering is CONVENIENCE only — the domain is the authoritative gate.
 */
export interface EnumOptionConfig {
  value: string;
  label?: LocalizedLabel;
  roles?: string[] | null;
}

/**
 * The `member_number` tenant format constraint (R4.8). Carries the effective `regex` (the
 * compiled prefix+width or a raw regex), the `prefix`/`width` primitives, and a human-readable
 * `example` for the format hint. Convenience feedback only — the server validates authoritatively.
 */
export interface MemberNumberFormat {
  prefix?: string;
  width?: number;
  regex?: string | null;
  example?: string | null;
}

/**
 * One functional (display) group in the tenant's catalog (R4.9). The modals SECTION the
 * resolved field set by these: each section is one entry, ordered by `order`. A field whose
 * `functional_group` is absent from this catalog falls back to a default section.
 */
export interface FunctionalGroup {
  key: string;
  label?: LocalizedLabel;
  order?: number;
}

/**
 * The resolved field configuration returned by `GET /members/field-config`:
 * the fixed base ⊕ tenant overlay, plus the scope dimensions the tenant
 * configured (used for the region/subgroup badge + filters).
 */
export interface FieldConfig {
  /** Ordered field descriptors (fixed ⊕ overlay). */
  fields: FieldConfigField[];
  /**
   * The tenant's functional (display) group catalog (R4.9), ordered by `order`. The modals
   * section the resolved field set by these. Empty/absent = the modals section by the fields'
   * own `functional_group` values (base defaults), with a default section for the rest.
   */
  functional_groups?: FunctionalGroup[];
  /** Configured scope dimensions (e.g. region with its allowed values). */
  dimensions?: ScopeDimension[];
  /**
   * The tenant's mail-enabled gate flag (pivot-output-actions R0/R1, design §6.3). `true`
   * when the tenant is cleared to send mail (the per-tenant "mail-enabled / SES-certified"
   * onboarding gate the tenant-admin module owns, projected one-directionally and read by
   * the Members edge). The pivot result's Mail output action is OFFERED only when this is
   * `true`; otherwise the action is hidden with a degradation reason. FAIL-CLOSED: a
   * missing/absent value means NOT enabled (treated as `false`). Presentation-only — the
   * send path re-checks the gate server-side regardless.
   */
  mail_enabled?: boolean;
  /**
   * The AUTHORITATIVE `config#mail` body for the typed Mail authoring form (spec 02 task 7.1
   * fix). Surfaced on `GET /members/field-config` from the SAM-owned `config#mail` row so the
   * Mail function (`MembersMailConfigEditor`) loads its initial values from the SAME source it
   * writes (`PUT /members/config/mail`) — NOT the legacy MySQL `members.*` params, which are
   * SAM-owned/retired now (a saved `mail_reply_to_default`, SAM-only net-new, reads back blank
   * from MySQL). Reader-shaped: `mail_enabled` / `mail_local_part` / `mail_certified` always
   * present; `mail_domain` / `mail_reply_to_default` / `consent_notice` only when authored.
   * Absent on an older module build (the form then falls back to its fail-closed defaults).
   */
  mail_config?: {
    mail_enabled: boolean;
    mail_domain?: string;
    mail_local_part: string;
    mail_certified: boolean;
    mail_reply_to_default?: string;
    mail_cc_default?: string;
    consent_notice?: { version: string; text: Record<string, string> };
    /**
     * OPTIONAL scope-matched copy toggle (spec 10 D9a / spec 11 R5.4). Authored on the Mail
     * sub-tab (one `config#mail` home, 0.3); the Application Form Builder only references it.
     * Surfaced here so a `config#mail` write from the builder PRESERVES it verbatim.
     */
    application_scope_copy?: boolean;
    /**
     * OPTIONAL allowed embedding origin(s) (spec 11 R5.2 / S3). ONE tenant-authored list on
     * `config#mail` feeding BOTH the CloudFront form's CSP `frame-ancestors` AND the SAM public
     * API CORS. Authored by the Application Form Builder's form-shell panel (task 3.2).
     */
    application_embed_origins?: string[];
  };
  /**
   * The DELIVERED/LOADED status of this tenant's projected `config#*` rows (Members config
   * redesign Phase 0 step 3). A map `{config_id: version | null}` where `config_id` is one of
   * `scope` / `fields` / `views` / `mail`. The `version` is the monotonic value the
   * one-directional MySQL→DynamoDB projection advances on every edit: a config id with a
   * non-null version has been DELIVERED and is what the module LOADS; a `null` version means
   * that config has NEVER been projected for the tenant ("not yet delivered"). Presentation-
   * only — the authoring UI compares each version to the source param's own revision to render
   * a delivered / stale / not-yet-delivered indicator; the module enforces nothing off it.
   * Absent on an older module build (treated as "status unavailable").
   */
  config_status?: Record<string, string | number | null>;
  /**
   * The application form's OWN public slug (spec 12 R4 / Phase 1), stored on the SAM `config#fields`
   * row and served back here so the Application Form Builder can DISPLAY the resolved public URL
   * (`{slug}.jabaki.nl`, R4.4) and gate Publish (R5.4). This is the FORM slug — distinct from, and
   * independent of, the tenant's landing-page slug (Flask `tenant_slugs`); the slug STRING may
   * differ from the tenant NAME (R4). Authored via the SAM `members:admin` config-write path (NOT
   * the Landing Page editor). Absent/`null`/blank on an older module build or a form that has not
   * yet authored one → the builder states the form has no public address yet (R3.3 / R4.4).
   */
  slug?: string | null;
  /**
   * The tenant's SAM-owned public slug PREFIX (`config#fields.public_prefix`) — the short stem
   * (e.g. `h-dcn`) under which every authored form `slug` must sit (SEC-4 prefix ownership). Served
   * on `GET /members/field-config` so the Application Form Builder can DISPLAY it and the admin can
   * set/change/clear it via `setApplicationFormPrefix` (POST /members/application-form/prefix). The
   * prefix lives ONLY on the SAM plane (the former Flask `tenants.public_prefix` column was
   * dropped). Absent/`null`/blank → the tenant has no prefix configured yet (a new form `slug`
   * cannot be authored until one is set).
   */
  public_prefix?: string | null;
  /**
   * The last successful publish timestamp (ISO-8601) on `config#fields` (spec 12 R5 / Phase 1).
   * Absent/`null` = the form has never been published. Surfaced so the builder can show the
   * save/publish distinction (a draft may have unpublished changes since this stamp).
   */
  published_at?: string | null;
  /**
   * The monotonically-incrementing published version on `config#fields` (spec 12 R5 / Phase 1).
   * Absent/`null` = never published.
   */
  published_version?: number | null;
  /**
   * The platform's known FORMAT-VALIDATOR tokens (spec 11, R3.3; SAM task 1.3). Served as a
   * top-level key on `GET /members/field-config` — the sorted set of `field_formats.known_tokens()`
   * (e.g. `["EMAIL", "IBAN"]`). The Application Form Builder's per-field `format` dropdown
   * (`ApplicationFieldAttributes`) is fed STRICTLY by this list so the authored `format.checker`
   * can only be a platform-known token and the dropdown never drifts from the registry (never a
   * free-typed value). The SAM config-write path is the authoritative gate regardless (R8.1b);
   * this is the convenience source for the UI. Absent on an older module build → the format
   * control degrades to "no known formats" and offers only the "none" choice.
   */
  field_format_tokens?: string[];
  /**
   * The RAW stored `config#fields` overlay (`{ fields, overrides, functional_groups }`) — the
   * authoring ROUND-TRIP SEED (spec 11 bugfix). The Application Form Builder + the Field-
   * configuration editor hold ONE working `field_overlay` object seeded from THIS key, mutate it
   * in memory, and on Save DIFF it into an identity-keyed Change-Op list (`deriveFieldConfigChangeOps`
   * → `saveFieldConfigChangeOps` → `PUT /members/config/fields` `{ops}` body — spec 03 task 5.1/5.2).
   * The retired whole-object write that PUT the overlay back WHOLE (the catalog-truncation root
   * cause) no longer exists; only this READ seed remains. Seeding from the exact SAM row the ops
   * target makes the diff loss-free (GET and the server-owned writes are symmetric on one table),
   * instead of the retired Flask `members.field_overlay` param whose copy diverged (it lacked the
   * per-field application attributes, so a save wiped prior selections). Absent on an older module
   * build → the editor falls back to an empty overlay.
   */
  field_overlay?: Record<string, unknown>;
}
