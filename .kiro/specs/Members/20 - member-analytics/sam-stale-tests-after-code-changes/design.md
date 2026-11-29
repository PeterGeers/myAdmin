# SAM Stale Tests After Code Changes Bugfix Design

## Overview

31 SAM tests fail because product changes merged without their paired test updates. Groups 1 and 2 (29 tests) are stale tests: the fix is test-only. Group 3 (2 tests) is a template regression: commit `f55ceb3b` replaced `DefaultAuthorizer: CognitoAuthorizer` with `MockAuthorizer` and deleted the `Authorizers` block. The owner decided (OQ-1) to restore the Cognito authorizer, so the fix is a template edit and the two tests stay unchanged.

The Group 3 edit is a production authentication change. It must be previewed on `test` and must not ship until the `sam-members` stack is recovered from `DELETE_FAILED`.

## Glossary

- **Bug_Condition (C)**: A SAM test whose expectation no longer matches the code or template it covers.
- **Property (P)**: After the fix, the test asserts the current intended behavior (Groups 1, 2) or the template matches the test contract (Group 3).
- **Preservation**: The other 3928 SAM tests, all existing route-map and parity assertions, and `execute_and_deliver` product behavior stay unchanged.
- **FakeRepo**: Test double in `sam/tests/test_execute_and_deliver_service.py` standing in for the Members repository.
- **MockAuthorizer**: Undefined authorizer name referenced by `MembersApi` after `f55ceb3b`.
- **CognitoAuthorizer**: The authorizer under `Auth.Authorizers` that validates the Cognito user pool token (pool ARN from `CognitoUserPoolArn`).

## Bug Details

### Bug Condition

The bug manifests in three places:

- `execute_and_deliver.py` (around lines 437 and 527) calls `create_mail_run(..., requester_sub=...)`, but `FakeRepo.create_mail_run` does not accept `requester_sub`.
- The route map has 51 routes (27 analytics) after `ai_improve_template` was added, but route-map tests assert 50 and 26, and the parity harness never exercises the new route.
- `MembersApi.Auth.DefaultAuthorizer` is `MockAuthorizer` and `Authorizers` is missing.

**Formal Specification:**
```
FUNCTION isBugCondition(X)
  INPUT: X of type SamTestOrTemplateCheck
  OUTPUT: boolean

  RETURN (X.target = FakeRepo.create_mail_run AND X.callPassesKeyword("requester_sub")
          AND NOT X.signatureAccepts("requester_sub"))
      OR (X.target = routeMapTests AND X.expectedRoutes <> currentRouteMap.count)
      OR (X.target = parityHarness AND "ai_improve_template" IN declaredRoutes
          AND NOT harnessExercises("ai_improve_template"))
      OR (X.target = template.MembersApi AND
          (X.DefaultAuthorizer <> "CognitoAuthorizer" OR X.Authorizers.CognitoAuthorizer IS MISSING))
END FUNCTION
```

### Examples

- `execute_and_deliver` fan-out test: `FakeRepo.create_mail_run(..., requester_sub="u1")` raises `TypeError: unexpected keyword argument 'requester_sub'` (23 tests).
- `test_route_map_covers_eighteen_behaviours_total` asserts 50, actual is 51.
- `test_parity_walkthrough_all_asserted_checks_pass` fails because `ai_improve_template` has no asserted check.
- `test_authorizer_pool_is_a_parameter` reads `auth["DefaultAuthorizer"]` and gets `MockAuthorizer`, and `auth["Authorizers"]` raises `KeyError`.
- Edge: `PublicApi` has no authorizer and must stay that way.

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- `execute_and_deliver` jobs, job ids, sender stamping, tenant pinning and export-name stamping.
- Methods and paths of the 50 pre-existing routes, with assertions as strict as before.
- The module-edge bearer token verification (`get_verified_claims`, ADR 0004).
- `sam/tests/test_members_stack_delete_guard_preservation.py` passes with no edit. Checked: it asserts resource logical IDs and types, `Parameters` keys (`CognitoUserPoolArn` is in `BASELINE_PARAMETERS`), no DynamoDB table, `SharedBucket` properties, and sha256 of `deploy-sam-pretokengen.yml`, `deploy-frontend.yml` and `samconfig.toml`. The authorizer restore edits only nested `MembersApi` properties, so no resource or parameter is added or removed. If the resource map ever changes, that test's baseline is updated explicitly, never weakened.

**Scope:**
Everything outside the three groups above, including `MembersPublicApi` (no `Auth` block, no `Cors` block).

## Hypothesized Root Cause

1. **Missing change-with-tests update (Groups 1, 2)**: `requester_sub` and `ai_improve_template` landed (commits `bf455364`, `e7845ebf`) without updating `FakeRepo`, the hardcoded counts, or the parity harness.
2. **Temporary deploy workaround left in place (Group 3)**: `f55ceb3b` ("deploy fix (Mock authorizer)") swapped the authorizer to recover a failing stack and was never reverted. The same diff removed the `Authorizers` block, so the template references an undefined authorizer.
3. **No pre-merge gate**: Backend CI and Frontend CI are disabled, and only the nightly Full Test Suite catches this.

## Correctness Properties

Property 1: Bug Condition - Tests and template match current intended behavior

_For any_ check where the bug condition holds (isBugCondition returns true), the fixed suite SHALL pass: `FakeRepo.create_mail_run` accepts `requester_sub` and tests assert it where observable, route-map tests expect 51 routes with 27 analytics and include `ai_improve_template`, the parity harness exercises `ai_improve_template` with an asserted check, and `MembersApi` uses `DefaultAuthorizer: CognitoAuthorizer` with `Authorizers.CognitoAuthorizer.UserPoolArn: !Ref CognitoUserPoolArn`.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5**

Property 2: Preservation - Unrelated behavior unchanged

_For any_ check where the bug condition does NOT hold (isBugCondition returns false), the fixed code and tests SHALL produce the same result as before, preserving `execute_and_deliver` behavior, existing route assertions, the 3928 passing tests, bearer token verification, the delete-guard preservation test and the other stack-contract tests.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**

## Fix Implementation

### Changes Required

**Group 1** - `sam/tests/test_execute_and_deliver_service.py`
1. Add `requester_sub=None` to `FakeRepo.create_mail_run`, matching the real repository signature (confirm in the repository module), and store it on the recorded run.
2. Add an assertion where observable (for example `triggered_by`) that `requester_sub` is recorded.

**Group 2** - `sam/tests/test_members_routes.py`, `sam/tests/test_members_parity_harness.py` (and the harness module it drives)
1. Update counts to 51 total and 27 analytics, plus test names and docstrings that hardcode 50/26.
2. Add `ai_improve_template` to the named-behaviours list.
3. Add an asserted `ai_improve_template` check to the parity harness, reusing its existing fake-AI approach for neighbouring routes (no network).

**Group 3** - `sam/members/template.yaml` (`MembersApi`, around line 1488)
1. Run `grep -rn MockAuthorizer sam .github` first. Known result: one hit, the `DefaultAuthorizer` line. No definition, resource or parameter exists, so nothing else is removed.
2. Set `DefaultAuthorizer: CognitoAuthorizer`.
3. Restore under `Auth`:
   ```yaml
   Authorizers:
     CognitoAuthorizer:
       UserPoolArn: !Ref CognitoUserPoolArn
   ```
4. Keep `AddDefaultAuthorizerToCorsPreflight: false` and the `Cors` block unchanged. Keep the comment above `MembersApi`, which already describes the Cognito gate.
5. Do not edit `test_authorizer_pool_is_a_parameter` or `test_authenticated_api_keeps_its_cognito_authorizer`.

**Release gating (Group 3)**
- Do not push to `test` until `sam-members` is recovered from `DELETE_FAILED` (the deploy pre-check blocks it).
- Preview: `sam deploy --config-env test --no-execute-changeset`. Expect an added Cognito authorizer, no `Replacement: True` on stateful resources.
- After the TEST deploy, verify an authenticated call succeeds and an unauthenticated call returns 401. Then promote through the `test` to `main` runbook.
- Out of scope: `sam/members/deploy_temp.sh` (added in `f55ceb3b`, unreferenced). Remove only if the owner asks.

## Testing Strategy

### Validation Approach

Surface the failures on unfixed code, apply the fix, then confirm the failures are gone and nothing else changed.

### Exploratory Bug Condition Checking

**Goal**: Reproduce the 31 failures before any change.

**Test Plan**: Run the failing tests on unfixed code and record the error for each group.

**Test Cases**:
1. **Group 1**: `python -m pytest sam/tests/test_execute_and_deliver_service.py -q` fails with `TypeError` on `requester_sub` (23 tests).
2. **Group 2**: route-map and parity tests fail on 50/26 counts and the unexercised `ai_improve_template` (6 tests).
3. **Group 3**: the two stack-contract tests fail on `DefaultAuthorizer` and the missing `Authorizers` key.
4. **Edge**: `grep -rn MockAuthorizer sam .github` shows a reference but no definition.

**Expected Counterexamples**:
- `TypeError: create_mail_run() got an unexpected keyword argument 'requester_sub'`
- `assert 51 == 50`, `assert 'MockAuthorizer' == 'CognitoAuthorizer'`

### Fix Checking

**Pseudocode:**
```
FOR ALL X WHERE isBugCondition(X) DO
  result := run(X) on fixed code
  ASSERT result = pass AND assertions_not_weakened(X)
END FOR
```

### Preservation Checking

**Pseudocode:**
```
FOR ALL X WHERE NOT isBugCondition(X) DO
  ASSERT result_before(X) = result_after(X)
END FOR
```

**Testing Approach**: The existing 3928 passing tests are the baseline. Record the passing set before the change and compare after. For the template edit, also diff `Resources` types and `Parameters` keys before and after to prove they are identical.

**Test Cases**:
1. **Delete-guard preservation**: `sam/tests/test_members_stack_delete_guard_preservation.py` passes with no edit.
2. **Other stack contracts**: `PublicApi` has no authorizer, and the `CognitoUserPoolArn` parameter test still passes.
3. **Existing routes**: assertions for the 50 pre-existing routes are no looser than before.

### Unit Tests

- `FakeRepo.create_mail_run` accepts and records `requester_sub`.
- Route-map counts and named behaviours.
- Template authorizer contract (existing two tests, unchanged).

### Property-Based Tests

- Existing property tests for `execute_and_deliver` (if any) keep passing; the fake accepts `requester_sub` for any value including `None`.
- Template resource map: for the restored template, `{id: Type}` and `Parameters` keys equal the pre-edit values.

### Integration Tests

- Full `cd sam && python -m pytest tests -q` reports 0 failures.
- `sam validate --lint` on `sam/members/template.yaml`.
- On TEST after recovery: `--no-execute-changeset` preview, then authenticated 200 and unauthenticated 401.
