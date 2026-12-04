/**
 * FieldMappingEditor - unit tests (code-quality 2026-12-03 task 21).
 *
 * The editor is the only writer of `field_mappings`: every keystroke parses and emits (or refuses)
 * a value, so the contract is "valid object → onChange(parsed); invalid/array → error + NO emit".
 */

import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '../../../test-utils';
import { FieldMappingEditor } from './FieldMappingEditor';

function renderEditor(
  value: Record<string, unknown> = {},
  props: Record<string, unknown> = {},
) {
  const onChange = vi.fn();
  render(<FieldMappingEditor value={value} onChange={onChange} {...props} />);
  return { onChange };
}

const textarea = () => screen.getByRole('textbox') as HTMLTextAreaElement;

describe('FieldMappingEditor', () => {
  it('seeds the textarea from the value', () => {
    renderEditor({ company_name: 'Acme' });
    expect(JSON.parse(textarea().value)).toEqual({ company_name: 'Acme' });
  });

  it('emits the parsed object for valid JSON', () => {
    const { onChange } = renderEditor();
    fireEvent.change(textarea(), { target: { value: '{"a": 1, "b": "x"}' } });
    expect(onChange).toHaveBeenCalledWith({ a: 1, b: 'x' });
  });

  it('reports invalid JSON and does NOT emit', () => {
    const { onChange } = renderEditor();
    fireEvent.change(textarea(), { target: { value: '{oops' } });
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByText(/Invalid JSON:/)).toBeInTheDocument();
  });

  it('rejects a non-object payload (array) with an explicit message', () => {
    const { onChange } = renderEditor();
    fireEvent.change(textarea(), { target: { value: '[1,2]' } });
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByText(/must be a JSON object/)).toBeInTheDocument();
  });

  it('treats an empty body as the empty mapping', () => {
    const { onChange } = renderEditor({ a: 1 });
    fireEvent.change(textarea(), { target: { value: '   ' } });
    expect(onChange).toHaveBeenCalledWith({});
  });

  it('Reset clears the textarea and emits an empty mapping', () => {
    const { onChange } = renderEditor({ a: 1 });
    fireEvent.click(screen.getByText('Reset'));
    expect(onChange).toHaveBeenCalledWith({});
    expect(textarea().value).toBe('{}');
  });

  it('Load Example emits the template-type example when one exists', () => {
    const { onChange } = renderEditor({}, { templateType: 'str_invoice_nl' });
    fireEvent.click(screen.getByText('Load Example'));
    expect(onChange).toHaveBeenCalledWith(
      expect.objectContaining({ company_name: 'Mijn Bedrijf BV' }),
    );
  });

  it('does not show the example button without a template type', () => {
    renderEditor();
    expect(screen.queryByText('Load Example')).toBeNull();
  });
});
