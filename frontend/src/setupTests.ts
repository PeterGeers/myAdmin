// @testing-library/jest-dom adds custom matchers for asserting on DOM nodes.
// Works with Vitest via globals — allows you to do things like:
// expect(element).toHaveTextContent(/react/i)
// learn more: https://github.com/testing-library/jest-dom
import '@testing-library/jest-dom';
import { vi } from 'vitest';
import { createMockResponse } from '@/test-utils/mockHelpers';

// Provide a default APP_ENV for the whole test run. The Environment_Resolver
// (src/config/appEnv.ts) and its consumers (e.g. src/aws-exports.ts) fail fast at
// module load when VITE_APP_ENV is unset, so a default keeps unrelated component
// tests that transitively import those modules loadable. Tests that need a specific
// environment override this with vi.stubEnv + vi.resetModules + a dynamic import.
vi.stubEnv('VITE_APP_ENV', 'test');

// Pin the idle-session policy to its locked defaults so the suite is deterministic.
// Without this, a developer's QA `.env.local` (VITE_IDLE_TIMEOUT_MINUTES=2, per the
// app-session-idle phase 7.2 runbook) leaks into vitest and makes every idle/guard
// test see a 2-minute threshold — the tests then fail for an unrelated reason.
vi.stubEnv('VITE_IDLE_TIMEOUT_MINUTES', '60');
vi.stubEnv('VITE_IDLE_WARN_MINUTES', '5');
vi.stubEnv('VITE_SESSION_CEILING_HOURS', '24');

// Suppress React 19 "not wrapped in act(...)" warnings.
// React 19 aggressively warns about state updates outside act() even when
// React Testing Library's waitFor/findBy* queries handle them correctly.
// See: https://github.com/testing-library/react-testing-library/issues/1061
const originalConsoleError = console.error;
console.error = (...args: any[]) => {
  if (
    typeof args[0] === 'string' &&
    args[0].includes('was not wrapped in act')
  ) {
    return;
  }
  originalConsoleError(...args);
};

// Polyfills needed by MSW
if (typeof global.TextEncoder === 'undefined') {
  const { TextEncoder, TextDecoder } = require('util');
  global.TextEncoder = TextEncoder;
  global.TextDecoder = TextDecoder;
}

// Mock BroadcastChannel for MSW
if (typeof global.BroadcastChannel === 'undefined') {
  class MockBroadcastChannel implements BroadcastChannel {
    name: string;
    onmessage: ((this: BroadcastChannel, ev: MessageEvent) => any) | null = null;
    onmessageerror: ((this: BroadcastChannel, ev: MessageEvent) => any) | null = null;

    constructor(name: string) {
      this.name = name;
    }

    postMessage(message: any): void { }
    close(): void { }
    addEventListener(type: string, listener: EventListenerOrEventListenerObject | null, options?: boolean | AddEventListenerOptions): void { }
    removeEventListener(type: string, listener: EventListenerOrEventListenerObject | null, options?: boolean | EventListenerOptions): void { }
    dispatchEvent(event: Event): boolean { return true; }
  }

  (global as any).BroadcastChannel = MockBroadcastChannel;
}

// Mock fetch for tests
if (typeof global.fetch === 'undefined') {
  global.fetch = vi.fn((input: RequestInfo | URL, init?: RequestInit) =>
    Promise.resolve(createMockResponse({
      body: { mode: 'Test', database: 'testfinance', folder: 'testFacturen' },
    }))
  );
}

// Global mock for AWS Amplify auth functions
// This prevents tests from trying to make real AWS calls which causes hangs
vi.mock('aws-amplify/auth', () => ({
  fetchAuthSession: vi.fn(() => Promise.resolve({ tokens: null })),
  getCurrentUser: vi.fn(() => Promise.reject(new Error('Not authenticated'))),
  signOut: vi.fn(() => Promise.resolve()),
  signInWithRedirect: vi.fn(() => Promise.resolve()),
}));
