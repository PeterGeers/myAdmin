# Implementation Plan

- [x] 1. Write bug condition exploration test
  - **Property 1: Bug Condition** - Stale SAM tests and Mock authorizer
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **GOAL**: Surface counterexamples that demonstrate the bug exists
  - **Scoped PBT Approach**: The bug is deterministic, so scope to the concrete cases: `FakeRepo.create_mail_run(requester_sub=...)`, route count 51 with 27 analytics, `ai_improve_template` in the parity harness, and `MembersApi` authorizer in the template
  - Run the 31 known failing tests on UNFIXED code: `cd sam && python -m pytest tests/test_execute_and_deliver_service.py tests/test_members_routes.py tests/test_members_parity_harness.py tests/test_members_env_stack_contract.py tests/test_public_api_stack_contract.py -q`
  - Run `grep -rn MockAuthorizer sam .github` and record that it has one reference and no definition
  - **EXPECTED OUTCOME**: Tests FAIL (this is correct - it proves the bug exists)
  - Document counterexamples (`TypeError` on `requester_sub`, `51 != 50`, `MockAuthorizer != CognitoAuthorizer`)
  - Do not change any code in this task
  - _Requirements: 1.1, 1.2, 1.3, 1.4_

- [x] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Unrelated SAM behavior unchanged
  - **IMPORTANT**: Follow observation-first methodology
  - Record the passing test set from the full SAM run on UNFIXED code (expected 3928 passed): `cd sam && python -m pytest tests -q`
  - Confirm `sam/tests/test_members_stack_delete_guard_preservation.py` passes on unfixed code
  - Capture the template baseline: `{resource id: Type}` map and `Parameters` keys of `sam/members/template.yaml`, for later diff
  - Add a small property check that `FakeRepo.create_mail_run` behavior for calls without `requester_sub` is identical before and after (observed on unfixed code)
  - **EXPECTED OUTCOME**: Tests PASS (this confirms baseline behavior to preserve)
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

- [ ] 3. Fix for stale SAM tests and Mock authorizer

  - [x] 3.1 Fix Group 1: `FakeRepo.create_mail_run` accepts `requester_sub`
    - Match the real repository signature
    - Record `requester_sub` and assert it where observable (for example `triggered_by`)
    - Do not remove or weaken any assertion
    - Files: `sam/tests/test_execute_and_deliver_service.py`
    - _Bug_Condition: isBugCondition(X) where X.target = FakeRepo.create_mail_run_
    - _Expected_Behavior: expectedBehavior(result) from design, Property 1_
    - _Preservation: execute_and_deliver product code unchanged_
    - _Requirements: 2.1, 3.1_

  - [x] 3.2 Fix Group 2: route-map counts and parity harness
    - Update 50/26 to 51/27 in `sam/tests/test_members_routes.py`, including test names and docstrings
    - Add `ai_improve_template` to the named behaviours
    - Add an asserted `ai_improve_template` check to the parity harness (no network)
    - Keep existing route assertions as strict as before
    - _Bug_Condition: isBugCondition(X) where X.target = routeMapTests or parityHarness_
    - _Expected_Behavior: expectedBehavior(result) from design, Property 1_
    - _Preservation: existing route assertions unchanged_
    - _Requirements: 2.2, 2.3, 3.2_

  - [x] 3.3 Fix Group 3: restore the Cognito authorizer in `sam/members/template.yaml`
    - Run `grep -rn MockAuthorizer sam .github` first; known result is one reference and no definition, so there is nothing else to remove
    - Set `DefaultAuthorizer: CognitoAuthorizer`
    - Restore `Authorizers: CognitoAuthorizer: UserPoolArn: !Ref CognitoUserPoolArn` under `Auth`
    - Keep `AddDefaultAuthorizerToCorsPreflight: false`, the `Cors` block and the comment above `MembersApi` unchanged
    - Do not edit `test_authorizer_pool_is_a_parameter` or `test_authenticated_api_keeps_its_cognito_authorizer`
    - Re-run the grep to confirm no `MockAuthorizer` remains
    - Diff the resource map and `Parameters` keys against the task 2 baseline; they must be identical, so `test_members_stack_delete_guard_preservation.py` needs no edit. If they differ, list the baseline update explicitly in the change instead of weakening the test
    - Run `sam validate --lint` on the template
    - Do NOT deploy in this task (see 3.6)
    - _Bug_Condition: isBugCondition(X) where X.target = template.MembersApi_
    - _Expected_Behavior: expectedBehavior(result) from design, Property 1_
    - _Preservation: resource ids/types, Parameters keys, bearer token verification_
    - _Requirements: 2.4, 2.4a, 2.4b, 3.4, 3.5_

  - [x] 3.4 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Tests and template match current intended behavior
    - **IMPORTANT**: Re-run the SAME tests from task 1 - do NOT write new tests
    - **EXPECTED OUTCOME**: Tests PASS (confirms bug is fixed)
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5_

  - [x] 3.5 Verify preservation tests still pass
    - **Property 2: Preservation** - Unrelated SAM behavior unchanged
    - **IMPORTANT**: Re-run the SAME checks from task 2 - do NOT write new tests
    - Full SAM suite reports 0 failures and the previously passing set is still passing
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

  - [x] 3.6 Release gating for the authorizer change (production auth change)
    - Confirm the `sam-members` stack is recovered from `DELETE_FAILED` first (per the `sam-members-stack-delete-failed` spec); the deploy pre-check blocks it otherwise
    - **Stack recovery (owner-run; follow `docs/runbooks/sam-members-stack-recovery.md`; agents never run Steps 1-4)**:
      - Step 0, read-only: verify identity prints `506221081911` (`env -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN aws sts get-caller-identity --profile nonprofit-deploy --region eu-west-1`); `describe-stacks` for `sam-members` shows `DELETE_FAILED` with only `SharedBucket` remaining; check `myadmin-shared` objects and versioning; look up the CloudTrail `DeleteStack` event (eu-west-1, 2026-11-28 16:14 UTC) to identify the principal
      - Step 1, **destructive, owner confirmation required**: take a safety copy of `myadmin-shared` (S3 sync to a backup bucket or prefix) before any stack action
      - Step 2, **destructive, owner confirmation required**: `aws cloudformation delete-stack --stack-name sam-members --retain-resources SharedBucket`; wait for `DELETE_COMPLETE`; confirm `myadmin-shared` and its objects are still present. Only the stack record is removed; the DynamoDB tables `sam-members` and `governance_projection` are not touched
      - Step 3: create an `IMPORT` changeset adopting `SharedBucket` (`BucketName=myadmin-shared`) into a new `sam-members` stack using a minimal template with `DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain`; execute it and confirm `IMPORT_COMPLETE`
      - Step 4: preview the prod deploy with `sam deploy --config-env prod --no-execute-changeset`; expect no `Replacement: True` on `SharedBucket` (bucket properties must match the import); then run `deploy-sam-members.yml` on `main` (or `workflow_dispatch` with `prod`); expect `UPDATE_COMPLETE`
      - Step 5, smoke checks: API health, API Gateway IDs/URLs unchanged or consumers updated, mail queue, scheduler rule, template objects readable, SES configuration set and SNS topic re-created with the same names
      - Confirm `NonprofitDeployRole` has `cloudformation:DescribeStacks` (needed by the pre-check)
      - Owner decisions (not part of this change): enable termination protection on `sam-members`; link the runbook from `.kiro/steering/43-cicd-deploys.md`
    - Preview on test: `sam deploy --config-env test --no-execute-changeset`; expect an added Cognito authorizer and no `Replacement: True` on stateful resources
    - Push to `test` only after the preview is read and accepted; verify authenticated 200 and unauthenticated 401
    - Promote `test` to `main` through the runbook with a merge commit; this is a production deploy
    - _Requirements: 2.4c, 2.4d_

- [ ] 4. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.
