# Frontend Testing Guide — Vitest + React Testing Library

## Overview

myAdmin uses **Vitest 4.x** as the test runner (migrated from Jest in April 2026). Tests run in a **jsdom** environment with **React Testing Library** for component testing and **fast-check 4.x** for property-based testing. Playwright handles e2e tests separately.

## Quick Reference

```bash
# Watch mode (development)
npm test

# Single run (CI)
npm run test:run

# Run specific file
npx vitest run src/__tests__/myFile.test.ts

# Run specific test by name
npx vitest run src/__tests__/myFile.test.ts -t "test name"

# Run with coverage
npx vitest run --coverage
```

## Configuration

### vite.config.ts (test block)

```typescript
test: {
  globals: true,          // describe, it, expect, vi available globally
  environment: 'jsdom',   // DOM simulation
  setupFiles: './src/setupTests.ts',
  css: true,              // Process CSS imports
  include: ['src/**/*.{test,spec}.{ts,tsx}', 'tests/**/*.{test,spec}.{ts,tsx}'],
  exclude: ['tests/e2e/**', 'node_modules/**', 'build/**'],
}
```

### Key differences from Jest

| Jest                   | Vitest                                                                       |
| ---------------------- | ---------------------------------------------------------------------------- |
| `jest.fn()`            | `vi.fn()`                                                                    |
| `jest.mock()`          | `vi.mock()`                                                                  |
| `jest.spyOn()`         | `vi.spyOn()`                                                                 |
| `jest.clearAllMocks()` | `vi.clearAllMocks()`                                                         |
| `jest.resetAllMocks()` | `vi.resetAllMocks()`                                                         |
| `jest.requireActual()` | `await vi.importActual()` (async!)                                           |
| `jest.useFakeTimers()` | `vi.useFakeTimers()`                                                         |
| `jest.setTimeout(ms)`  | `vi.setConfig({ testTimeout: ms })` or `{ timeout: ms }` on individual tests |
| `(x as jest.Mock)`     | `vi.mocked(x)`                                                               |
| `@fast-check/jest`     | `@fast-check/vitest`                                                         |
| `jest-axe`             | `vitest-axe`                                                                 |

### vi.importActual is async

```typescript
// Jest (sync)
jest.mock("./module", () => {
  const actual = jest.requireActual("./module");
  return { ...actual, myFn: jest.fn() };
});

// Vitest (async)
vi.mock("./module", async () => {
  const actual = await vi.importActual("./module");
  return { ...actual, myFn: vi.fn() };
});
```

## Test File Structure

### Standard test file

```typescript
import { vi } from 'vitest';
import { render, screen, waitFor } from '../test-utils';  // Custom render with ChakraProvider
import userEvent from '@testing-library/user-event';
import { MyComponent } from '../components/MyComponent';

// Mocks go here (hoisted to top by Vitest)
vi.mock('../services/apiService', () => ({
  authenticatedGet: vi.fn(),
  authenticatedPost: vi.fn(),
}));

describe('MyComponent', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it('renders correctly', () => {
    render(<MyComponent />);
    expect(screen.getByText(/expected text/i)).toBeInTheDocument();
  });
});
```

### Custom render (test-utils.tsx)

All component tests should import `render` from `test-utils` (not directly from `@testing-library/react`) to get the ChakraProvider wrapper:

```typescript
import { render, screen } from "../test-utils";
```

Exception: tests that mock `@chakra-ui/react` entirely should import from `@testing-library/react` directly.

## Mocking Patterns

### Mocking modules

```typescript
// Simple mock
vi.mock("../services/apiService", () => ({
  authenticatedGet: vi.fn(),
}));

// Partial mock (keep real implementation, override specific exports)
vi.mock("../services/apiService", async () => {
  const actual = await vi.importActual("../services/apiService");
  return { ...actual, authenticatedGet: vi.fn() };
});
```

### Mocking fetch

The global `fetch` mock is in `setupTests.ts`. To override per-test, use `createMockResponse()` from `@/test-utils/mockHelpers`:

```typescript
import { createMockResponse } from "@/test-utils/mockHelpers";

// Success response with JSON body
vi.mocked(global.fetch).mockResolvedValueOnce(
  createMockResponse({ body: { data: "test" } }),
);

// Error response
vi.mocked(global.fetch).mockResolvedValueOnce(
  createMockResponse({ ok: false, status: 404, body: { error: "Not found" } }),
);

// Response with custom headers
vi.mocked(global.fetch).mockResolvedValueOnce(
  createMockResponse({
    body: { result: "ok" },
    headers: new Headers({ "Content-Type": "application/json" }),
  }),
);
```

> **Do NOT** use inline partial objects with `as Response` casts. The `createMockResponse()` factory provides a complete `Response` object that satisfies TypeScript's strict type checker without casts.

### Type-safe mock access

Use `vi.mocked()` to get type-safe access to mock methods. Never use `as vi.MockedFunction<typeof fn>` casts.

```typescript
// Access mock calls/results
vi.mocked(global.fetch).mock.calls        // all call arguments
vi.mocked(global.fetch).mockClear()       // clear call history
vi.mocked(global.fetch).mockResolvedValueOnce(...)  // next return value
vi.mocked(global.fetch).mockRejectedValueOnce(...)  // next error
vi.mocked(global.fetch).mockImplementation(...)      // custom implementation
```

### vi.mock scope — critical limitation

`vi.mock()` is hoisted to the top of **the file it appears in**. It does NOT intercept transitive dependencies in `node_modules`.

```typescript
// This mocks '@chakra-ui/react' for THIS test file's imports
vi.mock('@chakra-ui/react', () => ({ Box: ({ children }) => <div>{children}</div> }));

// But if a component you import uses @chakra-ui/react internally,
// that component still gets the REAL @chakra-ui/react
```

For transitive mocks, use `resolve.alias` in `vite.config.ts` instead.

## Type Safety Patterns

These patterns ensure `tsc --noEmit` passes with zero errors across all test files. Follow them in all new and modified tests.

### vi.mocked() — the only way to type mock functions

Always use `vi.mocked(fn)` to access mock methods. Never use `as vi.MockedFunction<typeof fn>` casts.

```typescript
import { fetchAuthSession } from 'aws-amplify/auth';
vi.mock('aws-amplify/auth');

// ✅ Correct — vi.mocked() returns properly typed mock
vi.mocked(fetchAuthSession).mockResolvedValue({ tokens: { ... } } as any);

// ✅ Also correct — variable for repeated use
const mockFetchAuth = vi.mocked(fetchAuthSession);
mockFetchAuth.mockResolvedValue({ tokens: { ... } } as any);

// ❌ NEVER do this — causes namespace resolution errors
const mockFn = fetchAuthSession as vi.MockedFunction<typeof fetchAuthSession>;
```

### createMockResponse() — the only way to mock fetch responses

Import from `@/test-utils/mockHelpers`. Never create partial Response objects with `as Response` casts.

```typescript
import { createMockResponse } from "@/test-utils/mockHelpers";

// ✅ Correct — complete Response object, no casts needed
vi.mocked(global.fetch).mockResolvedValue(
  createMockResponse({ body: { users: [] } }),
);

// ❌ NEVER do this — missing required Response properties
vi.mocked(global.fetch).mockResolvedValue({
  ok: true,
  json: async () => ({ users: [] }),
} as Response);
```

`createMockResponse()` options (all optional):

| Option       | Default         | Description                      |
| ------------ | --------------- | -------------------------------- |
| `status`     | `200`           | HTTP status code                 |
| `ok`         | `true`          | Whether response is ok (200-299) |
| `statusText` | `"OK"`          | HTTP status text                 |
| `headers`    | `new Headers()` | Response headers                 |
| `body`       | `{}`            | Value returned by `.json()`      |
| `textBody`   | `""`            | Value returned by `.text()`      |
| `redirected` | `false`         | Whether response was redirected  |
| `type`       | `"basic"`       | Response type                    |
| `url`        | `""`            | Response URL                     |

### mockImplementation() — always pass a function argument

Vitest 4.x requires at least one argument. Always pass an explicit no-op function:

```typescript
// ✅ Correct
vi.spyOn(console, "error").mockImplementation(() => {});

// ❌ Type error in Vitest 4.x — zero arguments not allowed
vi.spyOn(console, "error").mockImplementation();
```

### Null guards for .mock.calls access

Use non-null assertions (`!`) when accessing mock call arguments:

```typescript
// ✅ Correct — non-null assertion for array element access
const fetchCall = vi.mocked(global.fetch).mock.calls[0]!;
const requestInit = fetchCall[1]!;
const headers = requestInit.headers;

// ❌ Type error — possibly undefined
const fetchCall = vi.mocked(global.fetch).mock.calls[0];
const headers = fetchCall[1].headers; // TS2532: Object is possibly 'undefined'
```

### tsconfig.json types configuration

The `types` array must include both `vitest/globals` (for global describe/it/expect) and `vitest` (for the `vi` namespace types):

```jsonc
{
  "compilerOptions": {
    "types": ["vitest/globals", "vitest", "node"],
  },
}
```

New test files automatically get Vitest types — no per-file triple-slash directives needed.

## Chakra UI Testing

### Every test uses the centralized mock

Import `render` from `@/test-utils` (it wraps with `ChakraProvider`, which the alias already routes to
the mock module):

```typescript
import { render, screen } from "@/test-utils";
```

Works for every component, including `Checkbox` / `Radio` / `Accordion` — the old
`@zag-js/focus-visible` jsdom crash cannot occur, because the real Chakra package (and therefore
`@zag-js`) is never loaded (see Known Issues below).

### Approach 2: Automatic Chakra mock via `resolve.alias` (no per-file setup)

Chakra is mocked **automatically for every test file**. `vite.config.ts` (inside the `test` block
ONLY) redirects the packages to the centralized mock modules:

```typescript
// vite.config.ts — test block
alias: {
  '@chakra-ui/react': path.resolve(__dirname, './src/__mocks__/chakra-ui-react.tsx'),
  '@chakra-ui/icons': path.resolve(__dirname, './src/__mocks__/chakra-ui-icons.tsx'),
},
```

So there is **nothing to mock in the test file** — not even for transitive imports, which `vi.mock()`
cannot reach (see Known Issues below). Import `render` from `@/test-utils` and write the test; the
behaviours the mock preserves (Modal/Drawer/AlertDialog `isOpen`, Button `isDisabled`/`isLoading`,
Collapse `in`) and its limitations (no style assertions, fixed color mode, instant animations, no
Tabs/Accordion/Menu internal state → use Playwright) are in `33-frontend-testing.md`.

### Overriding one component per file

To change ONE component for one file, extend the automatic mock with `importOriginal` — never replace
the whole module, or the alias-provided components vanish for that file:

```typescript
vi.mock('@chakra-ui/react', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@chakra-ui/react')>();
  return { ...actual, Checkbox: (props) => <input type="checkbox" {...props} /> };
});
```

### Adding a component to the mock

If a component is missing, add it to `src/__mocks__/chakra-ui-react.tsx` (icons →
`chakra-ui-icons.tsx`) following the existing patterns — that fixes every test at once instead of
patching per file. Chakra style props are stripped by `src/__mocks__/chakra-prop-filter.ts` so React
does not warn about unknown DOM attributes.

## Property-Based Testing (fast-check)

```typescript
import fc from "fast-check";

it("property holds for all inputs", { timeout: 30000 }, () => {
  fc.assert(
    fc.property(fc.string(), fc.integer(), (str, num) => {
      // property assertion
      expect(myFunction(str, num)).toBeDefined();
    }),
    { numRuns: 100 },
  );
});
```

Note the `{ timeout: 30000 }` — property tests with 100+ iterations often exceed the default 5000ms timeout.

For async rendering tests (React hooks), use `fc.sample` + loop instead of `fc.assert`:

```typescript
const inputs = fc.sample(fc.record({ ... }), 100);
for (const input of inputs) {
  const { result } = renderHook(() => useMyHook(input));
  expect(result.current).toBeDefined();
  cleanup();
}
```

## Known Issues & Workarounds

### @zag-js/focus-visible crash in jsdom

**Problem:** Chakra UI v2's checkbox/radio hooks use `@zag-js/focus-visible` which monkey-patches `HTMLElement.prototype.focus`. In jsdom 29+, this crashes with "Cannot set property focus of HTMLElement which has only a getter".

**Solution:** nothing to do — `@chakra-ui/react` is mocked automatically via `resolve.alias` (see Chakra UI Testing above), and the centralized mock module never loads the real `@zag-js/focus-visible`, so the crash cannot occur.

**Why vi.mock doesn't work for this:** `vi.mock('@zag-js/focus-visible')` in a test file only intercepts direct imports, not transitive imports from `@chakra-ui/react` internals.

### React 19 "not wrapped in act()" warnings

Suppressed globally in `setupTests.ts`. React 19 warns aggressively about state updates outside `act()` even when React Testing Library handles them correctly.

### AWS Amplify auth mock

Mocked globally in `setupTests.ts` to prevent real AWS calls. Override per-test:

```typescript
const { fetchAuthSession } = await import("aws-amplify/auth");
vi.mocked(fetchAuthSession).mockResolvedValueOnce({
  tokens: { accessToken: { toString: () => "mock-token" } },
});
```

## File Organization

```
frontend/
├── src/
│   ├── __tests__/           # Service and integration tests
│   ├── components/
│   │   └── MyComponent.test.tsx   # Co-located component tests
│   ├── hooks/__tests__/     # Hook tests (unit + property)
│   ├── services/__tests__/  # Service layer tests
│   ├── tests/               # Cross-cutting integration tests
│   ├── utils/               # Utility tests (co-located)
│   ├── setupTests.ts        # Global test setup
│   └── test-utils.tsx       # Custom render with providers
├── tests/
│   └── unit/                # Additional unit tests outside src/
└── vite.config.ts           # Vitest config in test block
```

## Writing New Tests — Checklist

1. Import `render` from `test-utils` (or `@testing-library/react` if mocking Chakra)
2. Use `vi.fn()` for mock functions, `vi.mock()` for module mocks
3. Use `vi.clearAllMocks()` in `beforeEach`
4. Use `screen.getByRole` / `screen.getByText` for queries (prefer accessible queries)
5. Use `waitFor` for async assertions
6. Use `userEvent.setup()` for user interactions (not `fireEvent` unless necessary)
7. Add `{ timeout: 30000 }` for property-based tests with 100+ iterations
8. Use `vi.mocked(fn)` for type-safe mock access — never `as vi.MockedFunction<typeof fn>`
9. Use `createMockResponse()` from `@/test-utils/mockHelpers` for fetch mocks — never inline `as Response`
10. Pass `() => {}` to `mockImplementation()` — never call with zero arguments
11. Use `!` non-null assertions when accessing `.mock.calls[n]` elements

## Best Practices — Do's and Don'ts

### DO ✅

**Test behavior, not markup.** Query by role, text, or label — not by CSS class or internal structure.

```typescript
// Good — tests what the user sees
await user.click(screen.getByRole("button", { name: /open/i }));
expect(screen.getByRole("dialog")).toBeVisible();

// Bad — tests implementation details
expect(container.firstChild).toMatchSnapshot();
```

**Test accessibility.** Chakra is strong on a11y — take advantage of it.

```typescript
expect(button).toHaveAccessibleName("Opslaan");
expect(screen.getByRole("alert")).toBeInTheDocument();
```

**Use `userEvent` over `fireEvent`.** `userEvent` simulates real user behavior (focus, blur, keyboard events). Use `fireEvent` only when `userEvent` can't handle it (e.g., typing `{` in JSON fields).

```typescript
const user = userEvent.setup();
await user.click(button);
await user.type(input, "hello");
```

**Test your business logic, not Chakra's.** Don't verify that `<Button>` renders a button — verify that clicking it triggers your handler, opens your modal, or submits your form.

**Use Vitest + Playwright together.** Vitest for fast unit/integration tests, Playwright for real browser flows. They complement each other.

### DON'T ❌

**Don't test on Chakra classnames.** They change between versions.

```typescript
// Bad — breaks on Chakra updates
expect(el).toHaveClass("css-abc123");

// Good — stable
expect(el).toBeVisible();
expect(el).toHaveTextContent("Expected text");
```

**Don't test pixel-perfect layout in jsdom.** jsdom has no layout engine — no widths, no animations, no responsive behavior. Use Playwright for visual testing.

**Don't forget portals.** Modal, Drawer, Menu render via portals to `document.body`. Always use `screen.getByRole('dialog')` — never search within `container`.

**Don't overuse snapshots.** They grow into archaeological layers that nobody reviews. Prefer explicit assertions.

**Don't blindly upgrade Chakra.** Lock versions, upgrade deliberately, let CI catch breakage first.

## Browser API Mocks (setupTests.ts)

jsdom doesn't implement several browser APIs that Chakra components use. These are mocked globally in `setupTests.ts`:

| API                           | Why needed              | Mock location   |
| ----------------------------- | ----------------------- | --------------- |
| `TextEncoder` / `TextDecoder` | MSW                     | `setupTests.ts` |
| `BroadcastChannel`            | MSW                     | `setupTests.ts` |
| `fetch`                       | API calls               | `setupTests.ts` |
| `aws-amplify/auth`            | Prevents real AWS calls | `setupTests.ts` |

If you encounter missing browser APIs in new tests, add mocks to `setupTests.ts` rather than per-test. Common ones to watch for:

- `ResizeObserver` — used by some Chakra layout components
- `matchMedia` — used by responsive/color mode features
- `IntersectionObserver` — used by lazy loading
- `scrollIntoView` — used by focus management

## Testing Strategy

```
┌─────────────────────────────────────────────┐
│  Playwright (e2e)                           │
│  Real browser, real backend, slow           │
│  → Auth flows, critical paths, visual       │
├─────────────────────────────────────────────┤
│  Vitest + RTL (integration)                 │
│  jsdom, mocked services, medium speed       │
│  → Component interactions, form flows       │
├─────────────────────────────────────────────┤
│  Vitest (unit)                              │
│  No DOM, fast                               │
│  → Utils, services, hooks, pure functions   │
├─────────────────────────────────────────────┤
│  fast-check (property-based)                │
│  Generated inputs, 100+ iterations          │
│  → Invariants, edge cases, sorting, filters │
└─────────────────────────────────────────────┘
```
