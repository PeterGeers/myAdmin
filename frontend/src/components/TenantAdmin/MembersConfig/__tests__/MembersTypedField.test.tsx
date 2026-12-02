/**
 * MembersTypedField — the typed-editor renderer (s5c C-EDITOR).
 *
 * These pin the VALUE COERCION contract per definition type, because that is what the parameter
 * write ultimately stores: boolean -> boolean, number -> number|null (never the raw string),
 * string -> string, string[] -> string[], and the three composites rebuilding a new object/array/
 * map (never mutating the incoming value). The sub-controls (role switches, field-key pickers,
 * plain lists, enum-option editor) get their own assertions so authoring stays usable when the
 * reference-help lists are empty.
 */
import { describe, expect, it, vi } from 'vitest';
import React from 'react';
import { fireEvent, render, screen } from '../../../../test-utils';
import { MembersTypedField, type MembersEditorContext } from '../MembersTypedField';
import type { MembersConfigValue, MembersParamDefinition } from '../../../../types/membersConfig';

const ctx: MembersEditorContext = {
  functionalGroupKeys: ['personal', 'membership'],
  resolvableFieldKeys: ['first_name', 'email'],
  availableRoles: ['Member', 'Admin'],
  lang: 'en',
};

const param = (over: Partial<MembersParamDefinition>): MembersParamDefinition => ({
  key: 'k',
  type: 'string',
  label_en: 'Label',
  label_nl: 'Label',
  ...over,
});

const renderField = (
  def: MembersParamDefinition,
  value: MembersConfigValue = null,
  extra: Partial<React.ComponentProps<typeof MembersTypedField>> = {},
) => {
  const onChange = vi.fn();
  const utils = render(
    <MembersTypedField def={def} value={value} onChange={onChange} ctx={ctx} {...extra} />,
  );
  return { onChange, ...utils };
};

describe('scalar coercions', () => {
  it('boolean: toggles to a real boolean', () => {
    const { onChange } = renderField(param({ type: 'boolean' }), true);
    const box = screen.getByRole('checkbox');
    expect(box).toBeChecked();
    fireEvent.click(box);
    expect(onChange).toHaveBeenCalledWith(false);
  });

  it('number: coerces the typed text to a number, and empty to null', () => {
    const { onChange } = renderField(param({ type: 'number' }), 5);
    const input = screen.getByLabelText('Label');
    expect(input).toHaveValue(5);

    fireEvent.change(input, { target: { value: '42' } });
    expect(onChange).toHaveBeenLastCalledWith(42);

    fireEvent.change(input, { target: { value: '' } });
    expect(onChange).toHaveBeenLastCalledWith(null);
  });

  it('number: renders null as an empty input (not the text "null")', () => {
    renderField(param({ type: 'number' }), null);
    expect(screen.getByLabelText('Label')).toHaveValue(null);
  });

  it('string: a plain text input passes the string through', () => {
    const { onChange } = renderField(param({ type: 'string' }), 'x');
    const input = screen.getByLabelText('Label');
    expect(input).toHaveValue('x');
    fireEvent.change(input, { target: { value: 'y' } });
    expect(onChange).toHaveBeenCalledWith('y');
  });

  it('string with options: renders a fixed dropdown of the bare values', () => {
    const { onChange } = renderField(param({ type: 'string', options: ['asc', 'desc'] }), '');
    const select = screen.getByLabelText('Label');
    const values = screen.getAllByRole('option').map((o) => (o as HTMLOptionElement).value);
    expect(values).toEqual(['', 'asc', 'desc']);
    fireEvent.change(select, { target: { value: 'desc' } });
    expect(onChange).toHaveBeenCalledWith('desc');
  });
});

describe('string pickers (authoring-time reference help)', () => {
  it('functional_group offers only the catalog groups', () => {
    renderField(param({ key: 'functional_group' }), 'personal');
    const values = screen.getAllByRole('option').map((o) => (o as HTMLOptionElement).value);
    expect(values).toEqual(['', 'personal', 'membership']);
  });

  it('default_sort.field offers resolvable keys and keeps an unresolved authored one selectable', () => {
    renderField(param({ key: 'field' }), 'ghost_key');
    const texts = screen.getAllByRole('option').map((o) => o.textContent);
    expect(texts).toContain('first_name');
    expect(texts).toContain('ghost_key (unresolved)');
  });
});

describe('string[] coercions', () => {
  it('plain list: replaces / appends / removes by index', () => {
    const { onChange } = renderField(param({ key: 'values', type: 'string[]' }), ['a', 'b']);
    fireEvent.change(screen.getByLabelText('Label value 2'), { target: { value: 'c' } });
    expect(onChange).toHaveBeenLastCalledWith(['a', 'c']);

    fireEvent.click(screen.getByLabelText('Add Label value'));
    expect(onChange).toHaveBeenLastCalledWith(['a', 'b', '']);

    fireEvent.click(screen.getByLabelText('Remove Label value 1'));
    expect(onChange).toHaveBeenLastCalledWith(['b']);
  });

  it('columns is a field-key picker, not free text', () => {
    const { onChange } = renderField(param({ key: 'columns', type: 'string[]' }), ['email']);
    const select = screen.getByLabelText('Label 1');
    fireEvent.change(select, { target: { value: 'first_name' } });
    expect(onChange).toHaveBeenLastCalledWith(['first_name']);
  });

  it('permission_roles toggles the known roles on and off', () => {
    const { onChange } = renderField(
      param({ key: 'permission_roles', type: 'string[]' }),
      ['Member'],
    );
    const admin = screen.getByLabelText('Label: Admin');
    fireEvent.click(admin);
    expect(onChange).toHaveBeenLastCalledWith(['Member', 'Admin']);

    const member = screen.getByLabelText('Label: Member');
    fireEvent.click(member);
    expect(onChange).toHaveBeenLastCalledWith([]);
  });

  it('permission_roles falls back to a free-text list when no roles are known', () => {
    const onChange = vi.fn();
    render(
      <MembersTypedField
        def={param({ key: 'permission_roles', type: 'string[]' })}
        value={['Custom']}
        onChange={onChange}
        ctx={{ ...ctx, availableRoles: [] }}
      />,
    );
    expect(screen.getByLabelText('Label value 1')).toHaveValue('Custom');
    fireEvent.click(screen.getByLabelText('Add Label value'));
    expect(onChange).toHaveBeenCalledWith(['Custom', '']);
  });

  it('choices hands the rich enum options to the enum editor', () => {
    renderField(param({ key: 'choices', type: 'string[]' }), [
      { value: 'a', label: { nl: 'A', en: 'A' } },
    ]);
    expect(screen.getByTestId('enum-option-0')).toBeInTheDocument();
  });
});

describe('composites rebuild a new value (never mutate)', () => {
  const child = param({ key: 'a', type: 'string', label_en: 'A' });

  it('object: a child change merges into a NEW object', () => {
    const { onChange } = renderField(
      param({ type: 'object', object_fields: [child] }),
      { a: 'old' },
    );
    fireEvent.change(screen.getByLabelText('A'), { target: { value: 'new' } });
    expect(onChange).toHaveBeenCalledWith({ a: 'new' });
  });

  it('object: a non-object value is treated as empty', () => {
    renderField(param({ type: 'object', object_fields: [child] }), 'not-an-object');
    expect(screen.getByLabelText('A')).toHaveValue('');
  });

  it('list<object>: add / remove / row-edit produce a new array', () => {
    const def = param({ key: 'items', type: 'list<object>', object_fields: [child] });
    const { onChange } = renderField(def, [{ a: '1' }]);
    expect(screen.getByTestId('items-row-0')).toBeInTheDocument();

    fireEvent.click(screen.getByLabelText('Add Label'));
    expect(onChange).toHaveBeenLastCalledWith([{ a: '1' }, {}]);

    fireEvent.click(screen.getByLabelText('Remove Label row 1'));
    expect(onChange).toHaveBeenLastCalledWith([]);

    fireEvent.change(screen.getByLabelText('A'), { target: { value: '2' } });
    expect(onChange).toHaveBeenLastCalledWith([{ a: '2' }]);
  });

  it('map<field_def>: entries are keyed, renamed, added (unique keys) and removed', () => {
    const def = param({
      key: 'overrides',
      type: 'map<field_def>',
      field_def: [param({ key: 'b', type: 'string', label_en: 'B' })],
    });
    const { onChange } = renderField(def, { first: { b: 'x' } });
    expect(screen.getByTestId('overrides-entry-first')).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Label key'), { target: { value: 'second' } });
    fireEvent.blur(screen.getByLabelText('Label key'));
    expect(onChange).toHaveBeenLastCalledWith({ second: { b: 'x' } });

    fireEvent.click(screen.getByLabelText('Remove first'));
    expect(onChange).toHaveBeenLastCalledWith({});

    fireEvent.click(screen.getByLabelText('Add Label'));
    expect(onChange).toHaveBeenLastCalledWith({ first: { b: 'x' }, new_field: {} });
  });

  it('map<field_def>: a colliding add picks the next free key', () => {
    const def = param({
      key: 'overrides',
      type: 'map<field_def>',
      field_def: [param({ key: 'b', type: 'string', label_en: 'B' })],
    });
    const { onChange } = renderField(def, { new_field: {} });
    fireEvent.click(screen.getByLabelText('Add Label'));
    expect(onChange).toHaveBeenLastCalledWith({ new_field: {}, new_field_1: {} });
  });

  it('map<field_def> with object_fields renders a fixed object (no add/remove)', () => {
    renderField(
      param({ key: 'bundle', type: 'map<field_def>', object_fields: [child] }),
      { a: 'x' },
    );
    expect(screen.getByLabelText('A')).toHaveValue('x');
    expect(screen.queryByLabelText('Add Label')).not.toBeInTheDocument();
  });
});

describe('visibility + labels', () => {
  it('depends_on hides the field while the sibling is falsy', () => {
    const { container } = renderField(
      param({ type: 'boolean', depends_on: 'flag' }),
      false,
      { siblings: { flag: false } },
    );
    expect(container).toBeEmptyDOMElement();
  });

  it('renders the active-language label and description, and honours hideLabel', () => {
    renderField(
      param({ label_en: 'English', label_nl: 'Nederlands', description_en: 'Desc' }),
      '',
    );
    expect(screen.getByText('English')).toBeInTheDocument();
    expect(screen.getByText('Desc')).toBeInTheDocument();

    const onChange = vi.fn();
    render(
      <MembersTypedField
        def={param({ label_en: 'Hidden' })}
        value=""
        onChange={onChange}
        ctx={ctx}
        hideLabel
      />,
    );
    expect(screen.queryByText('Hidden')).not.toBeInTheDocument();
  });
});
