/**
 * Tenant Admin API Service - Unit Tests
 * 
 * Tests for all API service functions with mocked fetch calls.
 * Target: 15+ tests
 */

import { vi } from 'vitest';
import { fetchAuthSession } from 'aws-amplify/auth';
import * as api from '../../../services/tenantAdminApi';
import { createMockResponse } from '@/test-utils/mockHelpers';

// Mock AWS Amplify
vi.mock('aws-amplify/auth');

const mockFetchAuthSession = vi.mocked(fetchAuthSession);

describe('Tenant Admin API Service', () => {
  const mockToken = 'mock-jwt-token';
  const mockTenant = 'TestTenant';

  beforeEach(() => {
    // Reset mocks
    vi.clearAllMocks();

    // Mock localStorage
    Storage.prototype.getItem = vi.fn((key) => {
      if (key === 'selectedTenant') return mockTenant;
      return null;
    });

    // Mock fetchAuthSession
    mockFetchAuthSession.mockResolvedValue({
      tokens: {
        idToken: {
          toString: () => mockToken,
        },
      },
    } as any);

    // Mock fetch
    global.fetch = vi.fn();
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  // ============================================================================
  // User Management API Tests
  // ============================================================================

  describe('User Management API', () => {
    test('createUser sends POST request with correct data', async () => {
      const mockResponse = { success: true, username: 'test@example.com' };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      const userData = {
        email: 'test@example.com',
        given_name: 'Test',
        family_name: 'User',
      };

      const result = await api.createUser(userData);

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/users'),
        expect.objectContaining({
          method: 'POST',
          headers: expect.objectContaining({
            'Authorization': `Bearer ${mockToken}`,
            'X-Tenant': mockTenant,
          }),
          body: JSON.stringify(userData),
        })
      );
      expect(result).toEqual(mockResponse);
    });

    test('listUsers sends GET request with filters', async () => {
      const mockResponse = { users: [] };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      await api.listUsers({ role: 'Tenant_Admin', search: 'test' });

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('role=Tenant_Admin'),
        expect.any(Object)
      );
      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('search=test'),
        expect.any(Object)
      );
    });

    test('assignRole sends POST request to correct endpoint', async () => {
      const mockResponse = { success: true };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      await api.assignRole('testuser', 'Tenant_Admin');

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/users/testuser/groups'),
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ group_name: 'Tenant_Admin' }),
        })
      );
    });

    test('removeRole sends DELETE request to correct endpoint', async () => {
      const mockResponse = { success: true };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      await api.removeRole('testuser', 'Tenant_Admin');

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/users/testuser/groups/Tenant_Admin'),
        expect.objectContaining({
          method: 'DELETE',
        })
      );
    });

    test('removeUser sends DELETE request', async () => {
      const mockResponse = { success: true };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      await api.removeUser('testuser');

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/users/testuser'),
        expect.objectContaining({
          method: 'DELETE',
        })
      );
    });
  });

  // ============================================================================
  // Credentials Management API Tests
  // ============================================================================

  describe('Credentials Management API', () => {
    test('uploadCredentials sends FormData with file', async () => {
      const mockResponse = { success: true };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      const mockFile = new File(['{}'], 'credentials.json', { type: 'application/json' });
      await api.uploadCredentials(mockFile, 'google_drive');

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/credentials'),
        expect.objectContaining({
          method: 'POST',
          headers: expect.objectContaining({
            'Authorization': `Bearer ${mockToken}`,
            'X-Tenant': mockTenant,
          }),
        })
      );

      const callArgs = vi.mocked(global.fetch).mock.calls[0]!;
      expect(callArgs[1]!.body).toBeInstanceOf(FormData);
    });

    test('listCredentials sends GET request', async () => {
      const mockResponse = { credentials: [] };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      const result = await api.listCredentials();

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/credentials'),
        expect.any(Object)
      );
      expect(result).toEqual(mockResponse);
    });

    test('testCredentials sends POST request with credential type', async () => {
      const mockResponse = { success: true, accessible: true };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      await api.testCredentials('google_drive');

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/credentials/test'),
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ credential_type: 'google_drive' }),
        })
      );
    });

    test('startOAuth sends POST request with service', async () => {
      const mockResponse = { auth_url: 'https://oauth.example.com', state: 'abc123' };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      const result = await api.startOAuth('google_drive');

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/credentials/oauth/start'),
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ service: 'google_drive' }),
        })
      );
      expect(result).toEqual(mockResponse);
    });

    test('completeOAuth sends POST request with code and state', async () => {
      const mockResponse = { success: true };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      await api.completeOAuth('auth-code', 'state-token');

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/credentials/oauth/complete'),
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ code: 'auth-code', state: 'state-token', service: 'google_drive' }),
        })
      );
    });
  });

  // ============================================================================
  // Storage Configuration API Tests
  // ============================================================================

  describe('Storage Configuration API', () => {
    test('browseFolders sends GET request', async () => {
      const mockResponse = { folders: [] };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      const result = await api.browseFolders();

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/storage/folders'),
        expect.any(Object)
      );
      expect(result).toEqual(mockResponse);
    });

    test('getStorageConfig sends GET request', async () => {
      const mockResponse = { config: {} };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      const result = await api.getStorageConfig();

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/storage/config'),
        expect.any(Object)
      );
      expect(result).toEqual(mockResponse);
    });

    test('updateStorageConfig sends PUT request with config', async () => {
      const mockResponse = { success: true };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      const config = { google_drive_invoices_folder_id: 'folder123' };
      await api.updateStorageConfig(config, true);

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/storage/config'),
        expect.objectContaining({
          method: 'PUT',
          body: JSON.stringify({ ...config, validate: true }),
        })
      );
    });

    test('testFolder sends POST request with folder ID', async () => {
      const mockResponse = { accessible: true };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      await api.testFolder('folder123');

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/storage/test'),
        expect.objectContaining({
          method: 'POST',
          body: JSON.stringify({ folder_id: 'folder123' }),
        })
      );
    });

    test('getStorageUsage sends GET request', async () => {
      const mockResponse = { usage: {} };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      const result = await api.getStorageUsage();

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/storage/usage'),
        expect.any(Object)
      );
      expect(result).toEqual(mockResponse);
    });
  });

  // ============================================================================
  // Tenant Details API Tests
  // ============================================================================

  describe('Tenant Details API', () => {
    test('getTenantDetails sends GET request', async () => {
      const mockResponse = { tenant: { administration: 'TestTenant' } };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      const result = await api.getTenantDetails();

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/details'),
        expect.any(Object)
      );
      expect(result).toEqual(mockResponse);
    });

    test('updateTenantDetails sends PUT request with details', async () => {
      const mockResponse = { success: true };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      const details = { display_name: 'New Name', contact_email: 'test@example.com' };
      await api.updateTenantDetails(details);

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/details'),
        expect.objectContaining({
          method: 'PUT',
          body: JSON.stringify(details),
        })
      );
    });
  });

  // ============================================================================
  // Error Handling Tests
  // ============================================================================

  describe('Error Handling', () => {
    test('handles HTTP error responses', async () => {
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ ok: false, status: 403, statusText: 'Forbidden', body: { error: 'Access denied' } }));

      await expect(api.listUsers()).rejects.toThrow('Access denied');
    });

    test('handles network errors', async () => {
      vi.mocked(global.fetch).mockRejectedValueOnce(new Error('Network error'));

      await expect(api.listUsers()).rejects.toThrow('Network error');
    });

    test('handles authentication failure', async () => {
      mockFetchAuthSession.mockRejectedValueOnce(new Error('Auth failed'));

      await expect(api.listUsers()).rejects.toThrow('Authentication failed');
    });
  });

  // ============================================================================
  // Settings API Tests
  // ============================================================================

  describe('Settings API', () => {
    test('getSettings sends GET request', async () => {
      const mockResponse = { settings: {} };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      const result = await api.getSettings();

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/settings'),
        expect.any(Object)
      );
      expect(result).toEqual(mockResponse);
    });

    test('updateSettings sends PUT request', async () => {
      const mockResponse = { success: true };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      const settings = { notifications: { email_enabled: true } };
      await api.updateSettings(settings);

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/settings'),
        expect.objectContaining({
          method: 'PUT',
          body: JSON.stringify(settings),
        })
      );
    });

    test('getActivity sends GET request with date range', async () => {
      const mockResponse = { activity: { total_actions: 0 } };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      await api.getActivity({ start_date: '2026-01-01', end_date: '2026-01-31' });

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('start_date=2026-01-01'),
        expect.any(Object)
      );
      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('end_date=2026-01-31'),
        expect.any(Object)
      );
    });
  });

  // ============================================================================
  // Member-Scope Authoring API Tests (s5d task 6.1)
  // ============================================================================

  describe('Member-Scope Authoring API', () => {
    test('getUserScope sends GET request to the scope endpoint with tenant/auth headers', async () => {
      const mockResponse = {
        success: true,
        tenant: mockTenant,
        module: 'MEMBERS',
        username: 'member@example.com',
        scopes: { region: ['Oost', 'Friesland'] },
      };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      const result = await api.getUserScope('member@example.com', 'members');

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/users/member%40example.com/scope/members'),
        expect.objectContaining({
          headers: expect.objectContaining({
            'Authorization': `Bearer ${mockToken}`,
            'X-Tenant': mockTenant,
          }),
        })
      );
      // Unwraps to the typed ScopeGrant.
      expect(result).toEqual({ region: ['Oost', 'Friesland'] });
    });

    test('getUserScope returns an empty grant when the user has no scope', async () => {
      vi.mocked(global.fetch).mockResolvedValueOnce(
        createMockResponse({ body: { success: true, scopes: {} } })
      );

      const result = await api.getUserScope('nobody@example.com', 'members');

      expect(result).toEqual({});
    });

    test('getUserScope defaults to {} when the body omits scopes', async () => {
      vi.mocked(global.fetch).mockResolvedValueOnce(
        createMockResponse({ body: { success: true } })
      );

      const result = await api.getUserScope('nobody@example.com', 'members');

      expect(result).toEqual({});
    });

    test('setUserScope sends PUT with the scopes body and returns the normalized grant', async () => {
      const normalized = { region: ['oost'] };
      vi.mocked(global.fetch).mockResolvedValueOnce(
        createMockResponse({ body: { success: true, scopes: normalized } })
      );

      const result = await api.setUserScope('member@example.com', 'members', { region: ['Oost'] });

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/users/member%40example.com/scope/members'),
        expect.objectContaining({
          method: 'PUT',
          headers: expect.objectContaining({
            'Authorization': `Bearer ${mockToken}`,
            'X-Tenant': mockTenant,
          }),
          body: JSON.stringify({ scopes: { region: ['Oost'] } }),
        })
      );
      expect(result).toEqual(normalized);
    });

    test('setUserScope supports the all-access sentinel', async () => {
      vi.mocked(global.fetch).mockResolvedValueOnce(
        createMockResponse({ body: { success: true, scopes: { region: ['*'] } } })
      );

      await api.setUserScope('member@example.com', 'members', { region: ['*'] });

      const callArgs = vi.mocked(global.fetch).mock.calls[0]!;
      expect(callArgs[1]!.body).toBe(JSON.stringify({ scopes: { region: ['*'] } }));
    });

    test('setUserScope propagates a 400 validation error', async () => {
      vi.mocked(global.fetch).mockResolvedValueOnce(
        createMockResponse({
          ok: false,
          status: 400,
          statusText: 'Bad Request',
          body: { success: false, error: "Unknown dimension 'bogus'" },
        })
      );

      await expect(
        api.setUserScope('member@example.com', 'members', { bogus: ['x'] })
      ).rejects.toThrow("Unknown dimension 'bogus'");
    });

    test('getScopeDimensions sends GET and returns the dimension options', async () => {
      const dimensions = [
        { key: 'region', label: 'Region', values: ['Oost', 'West'], field: 'region' },
      ];
      vi.mocked(global.fetch).mockResolvedValueOnce(
        createMockResponse({ body: { success: true, dimensions, count: 1 } })
      );

      const result = await api.getScopeDimensions('members');

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/scope-dimensions/members'),
        expect.objectContaining({
          headers: expect.objectContaining({
            'Authorization': `Bearer ${mockToken}`,
            'X-Tenant': mockTenant,
          }),
        })
      );
      expect(result).toEqual(dimensions);
    });

    test('getScopeDimensions returns an empty list when none are configured', async () => {
      vi.mocked(global.fetch).mockResolvedValueOnce(
        createMockResponse({ body: { success: true, dimensions: [], count: 0 } })
      );

      const result = await api.getScopeDimensions('members');

      expect(result).toEqual([]);
    });

    test('resyncProjection sends POST and returns the written/removed summary', async () => {
      const mockResponse = { success: true, tenant: mockTenant, written: 3, removed: 1 };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: mockResponse }));

      const result = await api.resyncProjection();

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/projection/resync'),
        expect.objectContaining({
          method: 'POST',
          headers: expect.objectContaining({
            'Authorization': `Bearer ${mockToken}`,
            'X-Tenant': mockTenant,
          }),
        })
      );
      expect(result).toEqual(mockResponse);
    });

    test('resyncProjection propagates a 500 failure', async () => {
      vi.mocked(global.fetch).mockResolvedValueOnce(
        createMockResponse({
          ok: false,
          status: 500,
          statusText: 'Internal Server Error',
          body: { success: false, error: 'Projection sync failed' },
        })
      );

      await expect(api.resyncProjection()).rejects.toThrow('Projection sync failed');
    });

    test('getProjectionStatus sends GET and returns the record-classes payload', async () => {
      const payload = {
        success: true,
        tenant: mockTenant,
        module: 'MEMBERS',
        as_of: '2026-12-09T15:00:00+00:00',
        record_classes: {
          roles: {
            expected: 2,
            delivered: 2,
            missing: 0,
            stale: 0,
            orphaned: 0,
            in_sync: true,
            version_max: '2026-12-01T09:12:44',
          },
          scope_grants: {
            expected: 1,
            delivered: 0,
            missing: 1,
            stale: 0,
            orphaned: 0,
            in_sync: false,
            version_max: null,
            dimensions: { region: { expected: 1, delivered: 0 } },
          },
        },
      };
      vi.mocked(global.fetch).mockResolvedValueOnce(createMockResponse({ body: payload }));

      const result = await api.getProjectionStatus();

      expect(global.fetch).toHaveBeenCalledWith(
        expect.stringContaining('/api/tenant-admin/projection/status'),
        expect.objectContaining({
          headers: expect.objectContaining({
            'Authorization': `Bearer ${mockToken}`,
            'X-Tenant': mockTenant,
          }),
        })
      );
      // The GET must not be a write: no method override on the request init.
      expect(vi.mocked(global.fetch).mock.calls[0][1]).not.toHaveProperty('method', 'POST');
      expect(result?.record_classes.roles.in_sync).toBe(true);
      expect(result?.record_classes.scope_grants.dimensions?.region.delivered).toBe(0);
    });

    test('getProjectionStatus resolves null on a 404 (backend predates the endpoint)', async () => {
      vi.mocked(global.fetch).mockResolvedValueOnce(
        createMockResponse({
          ok: false,
          status: 404,
          statusText: 'Not Found',
          body: { success: false, error: 'Not found' },
        })
      );

      await expect(api.getProjectionStatus()).resolves.toBeNull();
    });

    test('getProjectionStatus resolves null when the fetch rejects (status unavailable)', async () => {
      vi.mocked(global.fetch).mockRejectedValueOnce(new Error('network down'));

      await expect(api.getProjectionStatus()).resolves.toBeNull();
    });
  });
});
