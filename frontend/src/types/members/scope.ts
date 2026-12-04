/** Scope dimensions + grants (members field-config / tenant-admin scope authoring). */

import type { LocalizedLabel } from './common';

/** A configured scope dimension (mirrors the projected `config#scope` shape). */
export interface ScopeDimension {
  /** Dimension key (e.g. "region"). */
  key: string;
  /** Dimension label (localized or plain). */
  label?: string | LocalizedLabel;
  /** Whether the dimension is enabled. */
  enabled?: boolean;
  /** Allowed values (e.g. ["Noord", "Zuid", "Oost", "West"]). */
  values?: string[];
}

/**
 * A member-user's SCOPE grant for one module (s5d task 6.1).
 *
 * The Tenant-Admin authoring surface maps each enabled scope dimension key
 * (`region`, `age_group`, …) to the granted list of CANONICAL values, or to the
 * all-access sentinel `["*"]`. An absent dimension / empty list = no grant for
 * that dimension (deny-by-default). This is the exact `scopes` JSON shape the
 * backend stores in `user_tenant_scope` and returns from / accepts on the
 * scope-authoring endpoints (design → Data Models `scopes` JSON; R4.1, R4.3).
 *
 * _Requirements: R4.1, R5.1_
 */
export type ScopeGrant = Record<string, string[]>;

/**
 * One enabled scope dimension as offered to the scope-editor picker
 * (`GET /api/tenant-admin/scope-dimensions/<module>`, D4/R5.1). Distinct from the
 * projected {@link ScopeDimension} (field-config) shape: this is the AUTHORING
 * option — the canonical `values` the multi-select offers, plus the member
 * `field` the dimension binds to when present (design → dimension model, R6.3).
 *
 * _Requirements: R4.1, R5.1_
 */
export interface ScopeDimensionOption {
  /** Dimension key (e.g. "region"). The `ScopeGrant` key this option authors. */
  key: string;
  /** Human label for the picker (localized object or plain string). */
  label?: string | LocalizedLabel;
  /** Canonical values the multi-select offers (never `Regio_` role names). */
  values: string[];
  /** The member field the dimension binds to, when the config carries one (R6.3). */
  field?: string;
}
