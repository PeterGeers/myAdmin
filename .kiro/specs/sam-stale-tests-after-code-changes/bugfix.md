# Bugfix Requirements Document

## Introduction

The SAM suite (`cd sam && python -m pytest tests -q`) reports 3928 passed and 31 failed. The failures come from product-code changes that were merged without updating their paired tests, which violates the change-with-tests contract. They are pre-existing and unrelated to the `sam-members-stack-delete-failed` spec. The failures fall into three groups:

- **Group 1 (23 failures)**: `sam/tests/test_execute_and_deliver_service.py`. The domain code in `sam/members/domain/execute_and_deliver.py` (around lines 437 and 527) now calls `create_mail_run(..., requester_sub=...)`. The test `FakeRepo.create_mail_run()` does not accept that keyword argument.
- **Group 2 (6 failures)**: `sam/tests/test_members_routes.py` (3) and `sam/tests/test_members_parity_harness.py` (3). The route map now has 51 routes, with 27 analytics routes. The tests expect 50 and 26. The parity harness does not exercise the new `ai_improve_template` route. The route came from commits `bf455364` (Merge PR 265, AI_IMPROVE) and `e7845ebf`.
- **Group 3 (2 failures)**: `test_members_env_stack_contract.py::test_authorizer_pool_is_a_parameter` and `test_public_api_stack_contract.py::test_authenticated_api_keeps_its_cognito_authorizer`. In `sam/members/template.yaml` (around line 1488), `MembersApi` sets `DefaultAuthorizer: MockAuthorizer`. The tests expect `CognitoAuthorizer`. The change came in commit `f55ceb3b` ("AI improve members templates + deploy fix (Mock authorizer)"). The template comment above the resource still describes a Cognito authorizer as the production gate.

Groups 1 and 2 are stale tests, and the fix is to update the tests to the intended behavior. Group 3 is a template regression: the owner decided (OQ-1, resolved below) that `MockAuthorizer` was a temporary workaround and the Cognito authorizer must be restored (Option B). The tests stay unchanged. Commit `f55ceb3b` did more than rename the authorizer: it also deleted the `Authorizers: CognitoAuthorizer: UserPoolArn: !Ref CognitoUserPoolArn` block, and `MockAuthorizer` is not defined anywhere in the repo, so the template currently references an undefined authorizer.

**Constraints for the fix:**
- Do not weaken or delete assertions to get green.
- Update tests and fixtures to the intended new behavior.
- If two tests contradict each other, stop and surface the conflict.

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN `execute_and_deliver` calls `repo.create_mail_run(..., requester_sub=...)` in a `test_execute_and_deliver_service.py` test THEN the test `FakeRepo.create_mail_run()` raises `TypeError` for the unexpected keyword argument `requester_sub`, and 23 tests fail (fan-out, tenant pinning, stable job id, sender stamping and export-name stamping classes).

1.2 WHEN the Members route map is built THEN it contains 51 routes, including 27 analytics routes. `test_route_map_covers_eighteen_behaviours_total`, `test_route_map_groups_match_the_design_c1_counts` and `test_route_map_includes_each_named_behaviour` assert 50 and 26 and fail.

1.3 WHEN the parity harness runs THEN it does not exercise the declared `ai_improve_template` route. `test_api_contract_exercises_every_declared_route`, `test_parity_walkthrough_all_asserted_checks_pass` and `test_harness_is_repeatable` fail.

1.4 WHEN the stack-contract tests read `sam/members/template.yaml` THEN `MembersApi.Auth.DefaultAuthorizer` is `MockAuthorizer`, which is defined nowhere, and the `Authorizers` block is gone. `test_authorizer_pool_is_a_parameter` and `test_authenticated_api_keeps_its_cognito_authorizer` expect `CognitoAuthorizer` and fail.

1.5 WHEN a product behavior change merges without its paired test update THEN the SAM suite goes red, and no gate flags it before the nightly Full Test Suite.

### Expected Behavior (Correct)

2.1 WHEN `execute_and_deliver` calls `repo.create_mail_run(..., requester_sub=...)` THEN the test `FakeRepo.create_mail_run()` SHALL accept `requester_sub`, matching the real repository signature. The tests SHALL pass without removing assertions. Where `requester_sub` is observable (for example `triggered_by`), the tests SHALL also assert it is recorded.

2.2 WHEN the Members route map is built THEN the route-map tests SHALL expect the current route map, 51 routes with 27 analytics routes, and SHALL include `ai_improve_template` among the named behaviours. Any test name or docstring that hardcodes the old counts SHALL be updated to match.

2.3 WHEN the parity harness runs THEN it SHALL exercise `ai_improve_template` with an asserted check, so every declared route is covered. The parity walkthrough and repeatability tests SHALL pass.

2.4 WHEN `sam/members/template.yaml` is read THEN `MembersApi.Properties.Auth.DefaultAuthorizer` SHALL be `CognitoAuthorizer`, defined under `Auth.Authorizers.CognitoAuthorizer.UserPoolArn: !Ref CognitoUserPoolArn` (the block removed by `f55ceb3b` is restored). `test_authorizer_pool_is_a_parameter` and `test_authenticated_api_keeps_its_cognito_authorizer` SHALL pass with no change to either test.

2.4a WHEN the template is searched for `MockAuthorizer` THEN no reference or definition SHALL remain. Pre-check already done: the only occurrence is the `DefaultAuthorizer` line (~1488) and there is no `MockAuthorizer` definition, resource or parameter in `sam/` or `.github/`, so there is nothing else to remove. The implementer SHALL re-run `grep -rn MockAuthorizer sam .github` before and after the edit to confirm.

2.4b WHEN the comment above `MembersApi` is read THEN it SHALL stay accurate: it already describes a Cognito `DefaultAuthorizer` as the production gate (R6.1), which the restored template matches. The CORS comment inside `Auth` and the `AddDefaultAuthorizerToCorsPreflight: false` and `Cors` settings SHALL stay unchanged.

2.4c WHEN the restored template is validated THEN `sam validate --lint` SHALL pass and `sam deploy --config-env test --no-execute-changeset` SHALL show an `AWS::ApiGateway::Authorizer` (Cognito type) being added and no `Replacement: True` on stateful resources.

2.4d WHEN the Group 3 change is released THEN it SHALL NOT ship before the `sam-members` stack is recovered. The stack is currently `DELETE_FAILED`, and the new deploy pre-check blocks deploys to it. The release order is: recover the stack (per the `sam-members-stack-delete-failed` spec), preview on `test` with `--no-execute-changeset`, deploy to `test` by push, verify, then promote `test` to `main` through the runbook.

2.5 WHEN a product change is made in `sam/` THEN the paired tests SHALL be updated in the same change, and the full SAM suite SHALL be green (0 failures).

### Unchanged Behavior (Regression Prevention)

3.1 WHEN `execute_and_deliver` runs with or without a `requester_sub` THEN the system SHALL CONTINUE TO produce the same jobs, job ids, sender stamping, tenant pinning and export-name stamping as today. No product code in `execute_and_deliver.py` changes.

3.2 WHEN the other routes in the route map are exercised THEN the system SHALL CONTINUE TO register them with unchanged methods and paths. The route-map and parity assertions for existing routes SHALL stay as strict as before.

3.3 WHEN the other 3928 passing SAM tests run THEN they SHALL CONTINUE TO pass.

3.4 WHEN `MembersApi` handles real requests THEN the module edge SHALL CONTINUE TO verify the bearer token itself (`get_verified_claims`, ADR 0004).

3.5 WHEN `sam/tests/test_members_stack_delete_guard_preservation.py` runs THEN it SHALL CONTINUE TO pass without edits. Checked: it hashes only `deploy-sam-pretokengen.yml`, `deploy-frontend.yml` and `samconfig.toml`, and asserts template resource logical IDs and types, `Parameters` keys (`CognitoUserPoolArn` is in `BASELINE_PARAMETERS`), no DynamoDB table, and `SharedBucket` properties. Restoring the authorizer changes only nested properties of `MembersApi`, so no resource or parameter is added or removed and no update to that test is required. If a later edit does change the resource map, the test baseline SHALL be updated explicitly in the same change, not weakened.

3.6 WHEN other stack-contract tests run (for example `PublicApi` having no authorizer, or the `CognitoUserPoolArn` parameter) THEN they SHALL CONTINUE TO pass unchanged.

## Decisions

**OQ-1 (RESOLVED, owner): Remove `MockAuthorizer` and restore the Cognito authorizer (Option B).**

- `DefaultAuthorizer: MockAuthorizer` on `MembersApi` was a temporary workaround to recover the failing stack (commit `f55ceb3b`, "deploy fix (Mock authorizer)"). It is not needed.
- Option A (change the tests to accept a mock authorizer) is rejected. The two stack-contract tests stay as they are.
- Finding: the same commit removed the `Authorizers` block, so restoring means re-adding it, not only changing the name back. `sam/members/deploy_temp.sh` was added in that commit; it is not referenced anywhere and hardcodes prod parameters. Removing it is outside this spec unless the owner asks.

**Risk (production auth change).** The edit changes authentication on the live Members API. It deploys to TEST on push to `test` and to PRODUCTION on merge to `main` (CI/CD runbook, steering 43).

- Preview first with `sam deploy --config-env test --no-execute-changeset` and read the changeset.
- Do not ship before the `sam-members` stack is recovered. It is `DELETE_FAILED`, and the deploy pre-check blocks the deploy.
- The module edge verifies the bearer token itself (ADR 0004), so the authorizer is a second gate; a wrong `UserPoolArn` would still lock every real request out at API Gateway. Verify with an authenticated call and an unauthenticated 401 on TEST.
