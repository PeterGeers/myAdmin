/**
 * UserRoleEditor - unit tests (code-quality 2026-12-03 task 13).
 *
 * The role list is the only place role membership is toggled before it is submitted, so the
 * contract to pin is the add/remove payload and the selected-state rendering — a regression here
 * silently grants or drops access.
 */

import { describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen } from '../../../test-utils';
import { UserRoleEditor, type Role } from '../UserRoleEditor';

const ROLES: Role[] = [
  { name: 'Tenant_Admin', description: 'Full tenant administration', precedence: 1 },
  { name: 'Finance_Read', description: 'Read-only finance', precedence: 2 },
  { name: 'STR_CRUD', description: '', precedence: null },
];

function renderEditor(selected: string[], onRolesChange = vi.fn()) {
  render(
    <UserRoleEditor
      roles={ROLES}
      selectedRoles={selected}
      onRolesChange={onRolesChange}
      label="Roles"
    />,
  );
  return onRolesChange;
}

const checkboxFor = (name: string) => screen.getByRole('checkbox', { name: new RegExp(name) });

describe('UserRoleEditor', () => {
  it('renders the group label and every role name', () => {
    renderEditor([]);
    expect(screen.getByText('Roles')).toBeInTheDocument();
    for (const role of ROLES) {
      expect(screen.getByText(role.name)).toBeInTheDocument();
    }
  });

  it('renders a description only when the role has one', () => {
    renderEditor([]);
    expect(screen.getByText('Full tenant administration')).toBeInTheDocument();
    // STR_CRUD has an empty description — no empty Text node is rendered for it.
    expect(screen.queryByText('', { selector: 'p' })).toBeNull();
  });

  it('reflects the selected roles as checked boxes', () => {
    renderEditor(['Finance_Read']);
    expect(checkboxFor('Finance_Read')).toBeChecked();
    expect(checkboxFor('Tenant_Admin')).not.toBeChecked();
    expect(checkboxFor('STR_CRUD')).not.toBeChecked();
  });

  it('appends the role when an unchecked box is ticked', () => {
    const onRolesChange = renderEditor(['Finance_Read']);
    fireEvent.click(checkboxFor('STR_CRUD'));
    expect(onRolesChange).toHaveBeenCalledWith(['Finance_Read', 'STR_CRUD']);
  });

  it('removes the role when a checked box is unticked', () => {
    const onRolesChange = renderEditor(['Finance_Read', 'STR_CRUD']);
    fireEvent.click(checkboxFor('Finance_Read'));
    expect(onRolesChange).toHaveBeenCalledWith(['STR_CRUD']);
  });

  it('never emits duplicates for a role that is already selected', () => {
    const onRolesChange = renderEditor(['Finance_Read']);
    fireEvent.click(checkboxFor('Tenant_Admin'));
    const next = onRolesChange.mock.calls[0][0] as string[];
    expect(new Set(next).size).toBe(next.length);
  });
});
