/**
 * Unit + PARITY tests for the ONE shared field-model core (`src/shared/fieldModel.ts`).
 *
 * Why the parity block exists: the authenticated Members form (`components/members/fieldForm*`)
 * and the PUBLIC application form (`components/public/application/applicationForm.model`) each
 * used to carry their own copy of `evaluateShowWhen` / `buildInitialValues` — the public copy even
 * said it "deliberately mirrors" the members one. These tests pin that both module paths now
 * resolve to the SAME function object and agree on the same fixtures, so a re-introduced local
 * copy fails the identity assertion instead of silently drifting.
 */

import { describe, expect, it } from 'vitest';
import type { FieldConfigField, Member } from '../types/members';
import type { PublicField } from '../components/public/application/applicationFieldConfig';
import { evaluateShowWhen as membersEvaluateShowWhen } from '../components/members/fieldForm';
import { buildInitialValues as membersBuildInitialValues } from '../components/members/fieldFormModel';
import {
  buildInitialValues as publicBuildInitialValues,
  evaluateShowWhen as publicEvaluateShowWhen,
} from '../components/public/application/applicationForm.model';
import { buildInitialValues, evaluateShowWhen } from './fieldModel';

describe('evaluateShowWhen (the shared predicate)', () => {
  it('shows a field with no condition', () => {
    expect(evaluateShowWhen(undefined, {})).toBe(true);
    expect(evaluateShowWhen(null, { a: 'x' })).toBe(true);
    expect(evaluateShowWhen({}, {})).toBe(true);
  });

  it('requires a scalar controlling value to match', () => {
    const when = { 'membership.membership_type': 'full' };
    expect(evaluateShowWhen(when, { 'membership.membership_type': 'full' })).toBe(true);
    expect(evaluateShowWhen(when, { 'membership.membership_type': 'basic' })).toBe(false);
    expect(evaluateShowWhen(when, {})).toBe(false);
  });

  it('tolerates the bare tail of a dotted controlling key', () => {
    expect(evaluateShowWhen({ 'membership.membership_type': 'full' }, { membership_type: 'full' })).toBe(
      true,
    );
  });

  it('accepts an array of allowed values (membership)', () => {
    const when = { status: ['active', 'pending'] };
    expect(evaluateShowWhen(when, { status: 'pending' })).toBe(true);
    expect(evaluateShowWhen(when, { status: 'cancelled' })).toBe(false);
  });

  it('treats multiple keys as an implicit AND', () => {
    const when = { a: '1', b: ['x', 'y'] };
    expect(evaluateShowWhen(when, { a: '1', b: 'y' })).toBe(true);
    expect(evaluateShowWhen(when, { a: '1', b: 'z' })).toBe(false);
    expect(evaluateShowWhen(when, { a: '2', b: 'y' })).toBe(false);
  });

  it('compares in string form, so a numeric value matches its submitted string', () => {
    expect(evaluateShowWhen({ age: 42 }, { age: '42' })).toBe(true);
    expect(evaluateShowWhen({ age: '42' }, { age: 42 })).toBe(true);
  });
});

describe('buildInitialValues (the shared flat-state seed)', () => {
  it('starts blank for every field, keyed by the field key', () => {
    const fields = [{ key: 'personal.email' }, { key: 'membership.membership_type' }];
    expect(buildInitialValues(fields)).toEqual({
      'personal.email': '',
      'membership.membership_type': '',
    });
  });

  it('renders the seeded value as a string and a missing seed as blank', () => {
    const fields = [{ key: 'age' }, { key: 'notes' }, { key: 'flag' }];
    const seeded = buildInitialValues(fields, (field) =>
      ({ age: 42, notes: null, flag: true })[field.key as 'age' | 'notes' | 'flag'],
    );
    expect(seeded).toEqual({ age: '42', notes: '', flag: 'true' });
  });

  it('returns an empty map for no fields', () => {
    expect(buildInitialValues([])).toEqual({});
  });
});

describe('single implementation (parity between the two forms)', () => {
  it('both module paths resolve to the SAME predicate and the SAME blank seed', () => {
    expect(membersEvaluateShowWhen).toBe(evaluateShowWhen);
    expect(publicEvaluateShowWhen).toBe(evaluateShowWhen);
    expect(publicBuildInitialValues).toBe(buildInitialValues);
  });

  it('both forms evaluate the same show_when fixtures identically', () => {
    const conditions: (Record<string, unknown> | null | undefined)[] = [
      undefined,
      null,
      {},
      { a: 'x' },
      { a: ['x', 'y'] },
      { 'membership.membership_type': 'full' },
      { a: 1, b: ['x'] },
    ];
    const values: Record<string, unknown>[] = [
      {},
      { a: 'x' },
      { a: 'y' },
      { a: 1 },
      { a: '1' },
      { membership_type: 'full' },
      { 'membership.membership_type': 'full' },
      { a: 'x', b: 'x' },
    ];

    for (const when of conditions) {
      for (const flat of values) {
        const shared = evaluateShowWhen(when, flat);
        expect(membersEvaluateShowWhen(when, flat)).toBe(shared);
        expect(publicEvaluateShowWhen(when, flat)).toBe(shared);
      }
    }
  });

  it('the public form is the shared blank seed, keyed by its DOTTED keys', () => {
    const fields = [
      { key: 'personal.email', type: 'string' },
      { key: 'membership.membership_type', type: 'enum' },
    ] as PublicField[];
    expect(publicBuildInitialValues(fields)).toEqual(buildInitialValues(fields));
    expect(publicBuildInitialValues(fields)).toEqual({
      'personal.email': '',
      'membership.membership_type': '',
    });
  });

  it('the members create form is the shared blank seed plus the always-present region key', () => {
    const fields: FieldConfigField[] = [{ key: 'first_name' }, { key: 'membership_type' }];
    expect(membersBuildInitialValues(fields, null)).toEqual({
      region: '',
      ...buildInitialValues(fields),
    });
  });

  it('the members edit form seeds from the member (region, storage bucket, flat fallback)', () => {
    const fields: FieldConfigField[] = [
      { key: 'region' },
      { key: 'first_name', group: 'personal' },
      { key: 'notes' },
    ];
    const member = {
      region: 'h-dcn',
      personal: { first_name: 'Ada' },
      notes: 42,
    } as unknown as Member;

    expect(membersBuildInitialValues(fields, member)).toEqual({
      region: 'h-dcn',
      first_name: 'Ada',
      notes: '42',
    });
  });
});
