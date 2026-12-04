/**
 * Unit tests for the PURE in-browser preview filter (spec 12 — Application Form Serving Redesign,
 * task 5.1; R3.1/R3.2, design §C2 / D4).
 *
 * `buildPreviewConfig` reproduces the server `get_public_field_config`'s applicant-facing SELECTION
 * entirely in the browser over the WORKING draft (resolved `FieldConfig` ⊕ the one `field_overlay`).
 * These pin its selection + projection rules; task 5.3 (a later wave) additionally parity-pins the
 * output to the real server filter via a shared fixture. Fixtures use the bare `key` + `group`
 * server shape (R2.3).
 */
import { describe, it, expect } from 'vitest';
import { buildPreviewConfig } from '../applicationPreviewFilter';
import type { FieldConfig, FieldConfigField } from '../../../../types/members';
import type { MembersConfigValue } from '../../../../types/membersConfig';

function field(key: string, group: string, extra: Partial<FieldConfigField> = {}): FieldConfigField {
  return {
    key,
    group,
    type: 'string',
    label: { nl: `NL ${key}`, en: `EN ${key}` },
    functional_group: group,
    origin: 'fixed',
    provenance: 'base',
    ...extra,
  };
}

function cfg(fields: FieldConfigField[]): FieldConfig {
  return { fields } as FieldConfig;
}

describe('buildPreviewConfig — selection (application_visible)', () => {
  it('keeps only fields that are ON the form (served)', () => {
    const config = cfg([
      field('email', 'personal', { application_visible: true }),
      field('note', 'personal', { application_visible: false }),
      field('other', 'personal'), // default OFF
    ]);
    const out = buildPreviewConfig(config, {});
    expect(out.fields.map((f) => f.key)).toEqual(['personal.email']);
  });

  it('an UNSAVED overlay toggle wins over the served value (origin-aware override key)', () => {
    const config = cfg([field('email', 'personal', { application_visible: false })]);
    const overlay: MembersConfigValue = {
      fixed_overrides: { 'personal.email': { application_visible: true } },
    };
    const out = buildPreviewConfig(config, overlay);
    expect(out.fields.map((f) => f.key)).toEqual(['personal.email']);
  });

  it('an overlay toggle OFF hides a served-ON field (unsaved edit wins both ways)', () => {
    const config = cfg([field('email', 'personal', { application_visible: true })]);
    const overlay: MembersConfigValue = {
      fixed_overrides: { 'personal.email': { application_visible: false } },
    };
    expect(buildPreviewConfig(config, overlay).fields).toHaveLength(0);
  });

  it('a tenant-added field is toggled via the bare `fields[key]` key', () => {
    const config = cfg([
      field('custom', 'overlay', { origin: 'variable', provenance: 'tenant_added' }),
    ]);
    const overlay: MembersConfigValue = { fields: { custom: { application_visible: true } } };
    expect(buildPreviewConfig(config, overlay).fields.map((f) => f.key)).toEqual(['overlay.custom']);
  });

  it('previous_years is staff-only and absent from the application form', () => {
    // Fixed admin field, default application_visible=false → never an applicant field.
    const config = cfg([field('previous_years', 'membership', { order: 41 })]);
    expect(buildPreviewConfig(config, {}).fields).toHaveLength(0);
  });
});

describe('buildPreviewConfig — projection (R5.3 shape)', () => {
  it('projects key (dotted), type, label, group, order, required', () => {
    const config = cfg([
      field('email', 'personal', {
        application_visible: true,
        application_required: true,
        type: 'string',
        order: 3,
      }),
    ]);
    const [f] = buildPreviewConfig(config, {}).fields;
    expect(f.key).toBe('personal.email');
    expect(f.type).toBe('string');
    expect(f.label).toEqual({ nl: 'NL email', en: 'EN email' });
    expect(f.functional_group).toBe('personal');
    expect(f.order).toBe(3);
    expect(f.required).toBe(true);
  });

  it('carries the APPLICATION-required flag, defaulting to false (not the staff required)', () => {
    const config = cfg([field('email', 'personal', { application_visible: true, required: true })]);
    // staff `required` is true but no application_required → application form is NOT required.
    expect(buildPreviewConfig(config, {}).fields[0].required).toBe(false);
  });

  it('applies the application_choices SUBSET to an enum field (overlay wins)', () => {
    const config = cfg([
      field('colour', 'overlay', {
        type: 'enum',
        application_visible: true,
        options: ['red', 'green', 'blue'],
        origin: 'variable',
        provenance: 'tenant_added',
      }),
    ]);
    const overlay: MembersConfigValue = {
      fields: { colour: { application_visible: true, application_choices: ['red', 'blue'] } },
    };
    const [f] = buildPreviewConfig(config, overlay).fields;
    expect((f.options ?? []).map((o) => (typeof o === 'string' ? o : o.value))).toEqual([
      'red',
      'blue',
    ]);
  });

  it('a null/absent subset exposes the full choice set (back-compatible)', () => {
    const config = cfg([
      field('colour', 'overlay', {
        type: 'enum',
        application_visible: true,
        options: ['red', 'green'],
        origin: 'variable',
        provenance: 'tenant_added',
      }),
    ]);
    const [f] = buildPreviewConfig(config, {}).fields;
    expect((f.options ?? []).map((o) => (typeof o === 'string' ? o : o.value))).toEqual([
      'red',
      'green',
    ]);
  });

  it('does NOT attach options to a plain string field (no choice-on-string)', () => {
    const config = cfg([field('name', 'personal', { application_visible: true })]);
    expect(buildPreviewConfig(config, {}).fields[0].options).toBeUndefined();
  });

  it('carries a declarative format token when present', () => {
    const config = cfg([
      field('iban', 'personal', {
        application_visible: true,
        format: { checker: 'IBAN' },
      }),
    ]);
    expect(buildPreviewConfig(config, {}).fields[0].format).toEqual({ checker: 'IBAN' });
  });

  it('carries show_when when present', () => {
    const config = cfg([
      field('spouse', 'personal', {
        application_visible: true,
        show_when: { married: true },
      }),
    ]);
    expect(buildPreviewConfig(config, {}).fields[0].show_when).toEqual({ married: true });
  });
});

describe('buildPreviewConfig — membership_type reference field', () => {
  // Spec 03b: membership_type is a normal enum field that owns its `options` (the live
  // `membershiptype#` catalog is retired). The preview sources + subsets from the FIELD'S OWN
  // options, exactly like any other enum — no catalog is passed in.
  const fieldOptions = [
    { value: 'student', label: { nl: 'Student', en: 'Student' } },
    { value: 'regular', label: { nl: 'Gewoon', en: 'Regular' } },
    { value: 'honorary', label: { nl: 'Erelid', en: 'Honorary' } },
  ];

  it('sources options from the FIELD\u2019s own options, filtered to the declared subset', () => {
    const config = cfg([
      field('membership_type', 'membership', {
        type: 'reference',
        application_visible: true,
        application_choices: ['student', 'regular'],
        options: fieldOptions,
      } as Partial<FieldConfigField>),
    ]);
    const [f] = buildPreviewConfig(config, {}).fields;
    expect((f.options ?? []).map((o) => (typeof o === 'string' ? o : o.value))).toEqual([
      'student',
      'regular',
    ]);
  });

  it('offers the whole field vocabulary when no subset is declared', () => {
    const config = cfg([
      field('membership_type', 'membership', {
        type: 'reference',
        application_visible: true,
        options: fieldOptions,
      } as Partial<FieldConfigField>),
    ]);
    const [f] = buildPreviewConfig(config, {}).fields;
    expect((f.options ?? []).map((o) => (typeof o === 'string' ? o : o.value))).toEqual([
      'student',
      'regular',
      'honorary',
    ]);
  });

  it('omits a RETIRED (allowed:false) option from the applicant preview (03b grandfather)', () => {
    const config = cfg([
      field('membership_type', 'membership', {
        type: 'reference',
        application_visible: true,
        options: [
          { value: 'regular', label: { nl: 'Gewoon', en: 'Regular' } },
          { value: 'erelid', label: { nl: 'Erelid', en: 'Honorary' }, allowed: false },
        ],
      } as Partial<FieldConfigField>),
    ]);
    const [f] = buildPreviewConfig(config, {}).fields;
    expect((f.options ?? []).map((o) => (typeof o === 'string' ? o : o.value))).toEqual(['regular']);
  });
});

describe('buildPreviewConfig — envelope', () => {
  it('carries the applicant locales and a null notice', () => {
    const out = buildPreviewConfig(cfg([]), {});
    expect(out.locales).toEqual(['nl', 'en']);
    expect(out.notice).toBeNull();
    expect(out.fields).toEqual([]);
  });

  it('tolerates a null field config', () => {
    expect(buildPreviewConfig(null, {}).fields).toEqual([]);
  });
});


describe('buildPreviewConfig — functional_groups catalog pass-through (spec 13 R2)', () => {
  it('carries the authored functional_groups catalog so the renderer sections by authored order', () => {
    const config = {
      fields: [field('first_name', 'personal', { application_visible: true })],
      functional_groups: [
        { key: 'personal', label: { nl: 'Persoonlijk', en: 'Personal' }, order: 10 },
        { key: 'address', label: { nl: 'Adres', en: 'Address' }, order: 20 },
        { key: 'administrative', label: { nl: 'Administratief', en: 'Administrative' }, order: 60 },
      ],
    } as unknown as FieldConfig;

    const out = buildPreviewConfig(config, {});

    expect(out.functional_groups).toEqual([
      { key: 'personal', label: { nl: 'Persoonlijk', en: 'Personal' }, order: 10 },
      { key: 'address', label: { nl: 'Adres', en: 'Address' }, order: 20 },
      { key: 'administrative', label: { nl: 'Administratief', en: 'Administrative' }, order: 60 },
    ]);
  });

  it('omits the catalog (undefined) when the config has no functional_groups', () => {
    const config = cfg([field('first_name', 'personal', { application_visible: true })]);
    expect(buildPreviewConfig(config, {}).functional_groups).toBeUndefined();
  });

  it('defaults a missing group order to 0 rather than dropping the entry', () => {
    const config = {
      fields: [field('x', 'personal', { application_visible: true })],
      functional_groups: [{ key: 'personal', label: { en: 'Personal' } }],
    } as unknown as FieldConfig;
    expect(buildPreviewConfig(config, {}).functional_groups).toEqual([
      { key: 'personal', label: { en: 'Personal' }, order: 0 },
    ]);
  });
});
