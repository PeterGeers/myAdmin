/**
 * MembersParamSubEditor - unit tests (code-quality 2026-12-03 task 21).
 *
 * The sub-editor may RENDER a slice but it always COMMITS the whole param in ONE request
 * (save-once). That split is the contract under test: which children render, when the dirty
 * indicator appears, and exactly what the single save sends (including the serialize transform).
 */

import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '../../../test-utils';
import { saveMembersParameter } from '../../../services/membersConfigService';
import { MembersParamSubEditor } from './MembersParamSubEditor';

vi.mock('../../../services/membersConfigService', () => ({
  saveMembersParameter: vi.fn(),
}));
vi.mock('../../../hooks/useUnsavedChangesGuard', () => ({
  useUnsavedChangesGuard: () => ({ confirmDiscard: () => true }),
}));
vi.mock('./MembersTypedField', () => ({
  MembersTypedField: ({
    def,
    value,
    onChange,
  }: {
    def: { key: string };
    value: unknown;
    onChange: (next: unknown) => void;
  }) => (
    <button type="button" data-testid={`field-${def.key}`} onClick={() => onChange({ ...(value as object), edited: def.key })}>
      {def.key}
    </button>
  ),
}));

const mockSave = vi.mocked(saveMembersParameter);

const DEF = {
  key: 'members',
  type: 'object',
  label: { en: 'Members', nl: 'Leden' },
  object_fields: [
    { key: 'functional_groups', type: 'object', label: { en: 'Groups', nl: 'Groepen' } },
    { key: 'fields', type: 'object', label: { en: 'Fields', nl: 'Velden' } },
  ],
};

const CTX = {
  functionalGroupKeys: [],
  resolvableFieldKeys: [],
  availableRoles: [],
  lang: 'en' as const,
};

function renderEditor(props: Record<string, unknown> = {}) {
  const onSaved = vi.fn();
  const onValueChange = vi.fn();
  render(
    <MembersParamSubEditor
      paramKey={'field_overlay' as never}
      def={DEF as never}
      existing={null}
      ctx={CTX as never}
      onSaved={onSaved}
      onValueChange={onValueChange}
      {...props}
    />,
  );
  return { onSaved, onValueChange };
}

describe('MembersParamSubEditor', () => {
  it('renders only the requested slice children while holding the whole object', () => {
    renderEditor({ sliceKeys: ['fields'] });
    expect(screen.getByTestId('field-fields')).toBeInTheDocument();
    expect(screen.queryByTestId('field-functional_groups')).toBeNull();
  });

  it('accepts a single sliceKey', () => {
    renderEditor({ sliceKey: 'functional_groups' });
    expect(screen.getByTestId('field-functional_groups')).toBeInTheDocument();
    expect(screen.queryByTestId('field-fields')).toBeNull();
  });

  it('renders the whole param when no slice is requested', () => {
    renderEditor();
    expect(screen.getByTestId('field-members')).toBeInTheDocument();
  });

  it('marks the draft dirty and lifts the merged working value', () => {
    const { onValueChange } = renderEditor({ sliceKeys: ['fields'] });
    expect(screen.queryByTestId('unsaved-indicator')).toBeNull();

    fireEvent.click(screen.getByTestId('field-fields'));

    expect(screen.getByTestId('unsaved-indicator')).toBeInTheDocument();
    expect(onValueChange).toHaveBeenCalledWith({ fields: { edited: 'fields' } });
  });

  it('commits the WHOLE object once, through the serialize transform', async () => {
    mockSave.mockResolvedValueOnce({ success: true } as never);
    const { onSaved } = renderEditor({
      sliceKeys: ['fields'],
      serializeValue: (v: Record<string, unknown>) => ({ ...v, serialized: true }),
    });

    fireEvent.click(screen.getByTestId('field-fields'));
    fireEvent.click(screen.getByText('Save'));
    await Promise.resolve();

    expect(mockSave).toHaveBeenCalledTimes(1);
    const [paramKey, committed, existing] = mockSave.mock.calls[0];
    expect(paramKey).toBe('field_overlay');
    expect(existing).toBeNull();
    expect(committed).toMatchObject({ fields: { edited: 'fields' }, serialized: true });
    expect(onSaved).toHaveBeenCalledTimes(1);
    // Saving clears the dirty indicator (after the awaited save settles).
    await waitFor(() => expect(screen.queryByTestId('unsaved-indicator')).toBeNull());
  });

  it('does not call onSaved when the save reports a failure', async () => {
    mockSave.mockResolvedValueOnce({ success: false, error: 'rejected' } as never);
    const { onSaved } = renderEditor({ sliceKeys: ['fields'] });

    fireEvent.click(screen.getByTestId('field-fields'));
    fireEvent.click(screen.getByText('Save'));
    await Promise.resolve();

    expect(onSaved).not.toHaveBeenCalled();
    // The draft stays dirty so the admin can fix and retry.
    expect(screen.getByTestId('unsaved-indicator')).toBeInTheDocument();
  });

  it('Reset restores the loaded value and lifts it back up', () => {
    const { onValueChange } = renderEditor({ sliceKeys: ['fields'] });
    fireEvent.click(screen.getByTestId('field-fields'));
    fireEvent.click(screen.getByText('Reset'));

    expect(onValueChange).toHaveBeenLastCalledWith({});
    expect(screen.queryByTestId('unsaved-indicator')).toBeNull();
  });
});
