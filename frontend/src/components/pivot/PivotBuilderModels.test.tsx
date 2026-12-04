/**
 * PivotBuilderModels - unit tests (code-quality 2026-12-03 task 21).
 *
 * The model panel is the only place a saved pivot definition is loaded, replaced or deleted, so a
 * wrong call here silently overwrites the wrong model. The contract: list on mount, load by id,
 * SAVE creates vs UPDATE-in-place, duplicate errors are translated, delete targets the loaded id.
 */

import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor, within } from '../../test-utils';
import {
  deletePivotModel,
  listPivotModels,
  loadPivotModel,
  savePivotModel,
  updatePivotModel,
} from '../../services/pivotService';
import { PivotBuilderModels } from './PivotBuilderModels';

vi.mock('../../services/pivotService', () => ({
  listPivotModels: vi.fn(),
  loadPivotModel: vi.fn(),
  savePivotModel: vi.fn(),
  updatePivotModel: vi.fn(),
  deletePivotModel: vi.fn(),
}));

const mockList = vi.mocked(listPivotModels);
const mockLoad = vi.mocked(loadPivotModel);
const mockSave = vi.mocked(savePivotModel);
const mockUpdate = vi.mocked(updatePivotModel);
const mockDelete = vi.mocked(deletePivotModel);

const t = (key: string) => key;
const CONFIG = { dataSource: 'vw_mutaties', groupColumns: [], aggregateMeasures: [], filters: {} };
const MODELS = [
  { id: 1, name: 'Mine', dataSource: 'vw_mutaties', createdBy: 'a@b.c', createdAt: '2026-01-01' },
];

function renderModels(props: Record<string, unknown> = {}) {
  const onLoadModel = vi.fn();
  render(
    <PivotBuilderModels
      config={CONFIG as never}
      isValid
      onLoadModel={onLoadModel}
      t={t}
      {...props}
    />,
  );
  return { onLoadModel };
}

beforeEach(() => {
  vi.clearAllMocks();
  mockList.mockResolvedValue(MODELS as never);
  mockLoad.mockResolvedValue({ ...MODELS[0], definition: CONFIG } as never);
  mockSave.mockResolvedValue({} as never);
  mockUpdate.mockResolvedValue({} as never);
  mockDelete.mockResolvedValue(undefined as never);
});

describe('PivotBuilderModels', () => {
  it('lists saved models on mount', async () => {
    renderModels();
    expect(await screen.findByRole('option', { name: 'Mine' })).toBeInTheDocument();
    expect(mockList).toHaveBeenCalledTimes(1);
  });

  it('shows the empty hint when there are no saved models', async () => {
    mockList.mockResolvedValueOnce([] as never);
    renderModels();
    expect(await screen.findByText('pivot.models.noModels')).toBeInTheDocument();
  });

  it('loads the selected model and lifts its definition', async () => {
    const { onLoadModel } = renderModels();
    await screen.findByRole('option', { name: 'Mine' });
    fireEvent.change(screen.getByRole('combobox'), { target: { value: '1' } });

    await waitFor(() => expect(mockLoad).toHaveBeenCalledWith(1));
    expect(onLoadModel).toHaveBeenCalledWith(CONFIG);
  });

  it('surfaces a load failure as an error alert', async () => {
    mockLoad.mockRejectedValueOnce(new Error('boom'));
    renderModels();
    await screen.findByRole('option', { name: 'Mine' });
    fireEvent.change(screen.getByRole('combobox'), { target: { value: '1' } });
    expect(await screen.findByText('boom')).toBeInTheDocument();
    expect(screen.queryByText('pivot.errors.loadFailed')).toBeNull();
  });

  it('disables Save for an invalid config', () => {
    renderModels({ isValid: false });
    expect(screen.getByText('pivot.actions.save').closest('button')).toBeDisabled();
  });

  it('creates a NEW model through the save modal', async () => {
    renderModels();
    fireEvent.click(screen.getByText('pivot.actions.save'));

    const dialog = await screen.findByRole('dialog');
    fireEvent.change(within(dialog).getByPlaceholderText('pivot.models.enterName'), {
      target: { value: 'Fresh' },
    });
    fireEvent.click(within(dialog).getAllByText('pivot.actions.save').at(-1)!);

    await waitFor(() => expect(mockSave).toHaveBeenCalledWith('Fresh', CONFIG));
    expect(mockUpdate).not.toHaveBeenCalled();
    // The list is refreshed after a successful save.
    await waitFor(() => expect(mockList).toHaveBeenCalledTimes(2));
  });

  it('translates a duplicate-name rejection', async () => {
    mockSave.mockRejectedValueOnce(new Error('A model with this name already exists'));
    renderModels();
    fireEvent.click(screen.getByText('pivot.actions.save'));

    const dialog = await screen.findByRole('dialog');
    fireEvent.change(within(dialog).getByPlaceholderText('pivot.models.enterName'), {
      target: { value: 'Mine' },
    });
    fireEvent.click(within(dialog).getAllByText('pivot.actions.save').at(-1)!);

    // The error is shown both globally and inside the open modal — any occurrence is fine.
    expect((await screen.findAllByText('pivot.models.duplicateName')).length).toBeGreaterThan(0);
  });

  it('deletes the loaded model after confirmation', async () => {
    renderModels();
    await screen.findByRole('option', { name: 'Mine' });
    fireEvent.change(screen.getByRole('combobox'), { target: { value: '1' } });
    await waitFor(() => expect(mockLoad).toHaveBeenCalled());

    fireEvent.click(screen.getByRole('button', { name: 'pivot.actions.delete' }));
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getAllByText('pivot.actions.delete').at(-1)!);

    await waitFor(() => expect(mockDelete).toHaveBeenCalledWith(1));
  });
});
