/**
 * MainMenu — the "Members Mail" menu block is gone.
 *
 * The applications inbox itself is untouched: route `members-mail`
 * (`AppRoutes.tsx`), `PageType` + deep link `/leden/mail` (`appPages.tsx`) and
 * `pages/MembersMailPage.tsx` (with its own suite) all still work. Only the
 * top-level entry was removed — the orphan block that rendered AFTER the
 * ⚙️ Admin group at the end of the menu, gated by `Tenant_Admin` alone
 * (`hasMEMBERS` / Members roles ignored) and named like the mail CONFIGURATION
 * in Tenant Administration → Members → Mail.
 *
 * Header widgets need auth/tenant context and network, so they are stubbed;
 * this stays a pure menu test.
 */

import { vi, describe, it, expect, beforeEach } from 'vitest';
import type { User } from '../../context/AuthContext';
import i18n from '../../i18n';
import { MainMenu } from '../MainMenu';
import { render, screen, fireEvent } from '@/test-utils';

vi.mock('../TenantSelector', () => ({ default: () => <div data-testid="stub-tenant-selector" /> }));
vi.mock('../UserMenu', () => ({ default: () => <div data-testid="stub-user-menu" /> }));
vi.mock('../LanguageSelector', () => ({
  LanguageSelector: () => <div data-testid="stub-language-selector" />,
}));
vi.mock('../help', () => ({ HelpButton: () => <div data-testid="stub-help-button" /> }));
vi.mock('../EnvironmentIndicator', () => ({
  default: () => <div data-testid="stub-environment-indicator" />,
}));

function userWithRoles(roles: string[]): User {
  return { username: 'test-user', email: null, name: null, roles, tenants: ['h-dcn'], sub: 'test-user' };
}

describe('MainMenu — "Members Mail" block removed', () => {
  beforeEach(() => {
    i18n.changeLanguage('en');
  });

  it('no longer offers a members-mail entry, while the rest of the menu is intact', () => {
    const setCurrentPage = vi.fn();
    render(
      <MainMenu
        currentPage="menu"
        setCurrentPage={setCurrentPage}
        user={userWithRoles(['Tenant_Admin', 'Members_CRUD'])}
        status={{ mode: 'Test', database: 'testfinance', folder: 'testFacturen' }}
        logout={() => {}}
        hasFIN={false}
        hasSTR={false}
        hasZZP={false}
        hasMEMBERS
        hasFunction={() => false}
        modulesLoading={false}
        showPasskeyPrompt={false}
        setShowPasskeyPrompt={() => {}}
        dismissPasskeyPrompt={() => {}}
      />,
    );

    // The removed block: its label is gone, and no remaining menu button routes
    // to the members-mail page any more.
    expect(screen.queryByRole('button', { name: /Members Mail/ })).toBeNull();
    screen.getAllByRole('button').forEach((button) => fireEvent.click(button));
    expect(setCurrentPage).not.toHaveBeenCalledWith('members-mail');

    // The menu itself is intact: the Members section and Tenant Administration render.
    expect(screen.getByRole('button', { name: /Overview/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Tenant Administration/ })).toBeInTheDocument();
  });
});