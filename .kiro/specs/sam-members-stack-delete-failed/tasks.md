# Implementation Plan

- [x] 1. Write bug condition exploration test
  - **Property 1: Bug Condition** - Non-updatable stack not guarded and SharedBucket not retained
  - **CRITICAL**: This test MUST FAIL on unfixed code - failure confirms the bug exists
  - **DO NOT attempt to fix the test or the code when it fails**
  - **NOTE**: This test encodes the expected behavior - it will validate the fix when it passes after implementation
  - **GOAL**: Surface counterexamples that demonstrate the bug exists
  - **Scoped PBT Approach**: The bug is deterministic. Scope the property to the concrete artifacts (`sam/members/template.yaml`, `.github/workflows/deploy-sam-members.yml`) and to the finite set of blocked statuses `DELETE_FAILED`, `DELETE_IN_PROGRESS`, `ROLLBACK_COMPLETE`, `CREATE_FAILED`, `ROLLBACK_FAILED`, `UPDATE_ROLLBACK_FAILED`, plus arbitrary unknown status strings
  - Create `sam/tests/test_members_stack_delete_guard.py` in the style of `test_members_env_stack_contract.py` (CloudFormation tag-aware YAML loader, Hypothesis for the classifier)
  - Bucket policy test: `SharedBucket.DeletionPolicy == "Retain"` and `UpdateReplacePolicy == "Retain"` (from Bug Condition: `deleteAttempted AND DeletionPolicy != Retain`)
  - Workflow guard test: a step running `check_stack_deployable.py` exists in `build-and-deploy` and precedes both `SAM Build` and `SAM Deploy`
  - Classifier test: for every blocked status, `classify(status)` is blocked and the message names the stack, the status and `sam-members-stack-recovery.md`; `DELETE_FAILED` adds the owner warning
  - Fail-safe test: an unknown status string is blocked
  - Run test on UNFIXED code: `cd sam && python -m pytest tests/test_members_stack_delete_guard.py -q`
  - **EXPECTED OUTCOME**: Test FAILS (this is correct - it proves the bug exists)
  - Document counterexamples found (e.g., "SharedBucket has no DeletionPolicy/UpdateReplacePolicy", "no status check step between OIDC login and SAM Build", "scripts/check_stack_deployable.py does not exist")
  - Mark task complete when test is written, run, and failure is documented
  - _Requirements: 1.1, 1.2, 1.3, 2.2, 2.3_

- [x] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Healthy and first-time deploys are unchanged
  - **IMPORTANT**: Follow observation-first methodology
  - Observe on UNFIXED files: the set of resource logical IDs and types in `sam/members/template.yaml`, its `Parameters` keys, that no `AWS::DynamoDB::Table` resource exists, and the exact `run` bodies of the `SAM Build` and `SAM Deploy` steps in `deploy-sam-members.yml`
  - Observe: `SharedBucket` has `BucketName: !Ref SharedBucketName`, versioning enabled, public access block intact
  - Observe: `deploy-sam-pretokengen.yml`, `deploy-frontend.yml` and `samconfig.toml` content
  - Write tests in `sam/tests/test_members_stack_delete_guard_preservation.py` asserting these observed values, with committed baseline constants (logical ID/type map, step bodies) so the check does not depend on git state
  - Write a Hypothesis property for the classifier that applies after the fix: for all statuses in the updatable set (`CREATE_COMPLETE`, `UPDATE_COMPLETE`, `UPDATE_ROLLBACK_COMPLETE`, `IMPORT_COMPLETE`, `IMPORT_ROLLBACK_COMPLETE`) and `None` (stack missing), `classify` passes. Mark this part as skipped/xfail until task 3.1 provides the script, so the template and workflow preservation tests still run and pass on unfixed code
  - Run tests on UNFIXED code: `cd sam && python -m pytest tests/test_members_stack_delete_guard_preservation.py -q`
  - **EXPECTED OUTCOME**: Template and workflow preservation tests PASS (this confirms baseline behavior to preserve)
  - Mark task complete when tests are written, run, and passing on unfixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

- [x] 3. Fix for sam-members stack DELETE_FAILED (template hardening, deploy pre-check, runbook)

  - [x] 3.1 Implement the fix
    - `sam/members/template.yaml`: add `DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain` to `SharedBucket` as siblings of `Type`, and update the comment above it (retained on stack deletion because it holds tenant data). Change nothing else in the template
    - Create `scripts/check_stack_deployable.py`: pure `classify(status) -> (ok, message)` with explicit updatable set (`CREATE_COMPLETE`, `UPDATE_COMPLETE`, `UPDATE_ROLLBACK_COMPLETE`, `IMPORT_COMPLETE`, `IMPORT_ROLLBACK_COMPLETE`, `None`); everything else, including unknown and `*_IN_PROGRESS`, is blocked
    - `main`: resolve the stack name from `samconfig.toml [<env>].deploy.parameters.stack_name` with `tomllib` (`--env` argument), call boto3 `describe_stacks`, treat a `ValidationError` containing "does not exist" as missing, exit non-zero with the error text on any other error
    - On block, print to stderr `Stack '<name>' is in <STATUS> and cannot be updated. See docs/runbooks/sam-members-stack-recovery.md` and exit 1; for `DELETE_FAILED` add the "do NOT delete or retry without the owner; the bucket holds tenant data" warning. On pass, print the status and exit 0
    - `.github/workflows/deploy-sam-members.yml`: add step "Check stack is deployable" after "Configure AWS credentials (OIDC)" and before "SAM Build", running `python3 ../../scripts/check_stack_deployable.py --env "$CONFIG_ENV"` with `working-directory: sam/members` and the same resolved `config_env`. Leave `SAM Build`, `SAM Deploy`, parameters and concurrency unchanged
    - Create `docs/runbooks/sam-members-stack-recovery.md` (confirm the docs layout first): root cause and timeline; Step 0 read-only checks (identity `506221081911`, `describe-stacks`, bucket object and versioning check, CloudTrail `DeleteStack` lookup); Step 1 **destructive/owner confirmation** safety copy of `myadmin-shared`; Step 2 **destructive/owner confirmation** `delete-stack --retain-resources SharedBucket`; Step 3 import changeset for `SharedBucket` using a minimal template with `Retain`; Step 4 re-run the prod deploy after a `--no-execute-changeset` preview with no `Replacement: True` on `SharedBucket`; Step 5 smoke checks; "who may delete a production stack" (owner only, never agents or CI); note that `NonprofitDeployRole` needs `cloudformation:DescribeStacks`; list termination protection and the steering 43 link as owner decisions, not part of this change
    - Do NOT run any live recovery command (`delete-stack`, import changeset, bucket sync). Those are owner-run steps in the runbook
    - Do NOT edit `deploy-sam-pretokengen.yml`, `deploy-frontend.yml`, `samconfig.toml` or steering files
    - _Bug_Condition: isBugCondition(X) where X.stackStatus IN {DELETE_FAILED, DELETE_IN_PROGRESS, ROLLBACK_COMPLETE, CREATE_FAILED, ROLLBACK_FAILED, UPDATE_ROLLBACK_FAILED} OR (X.deleteAttempted AND X.template.SharedBucket.DeletionPolicy != Retain)_
    - _Expected_Behavior: blocked statuses fail before sam deploy with a message naming stack, status and runbook; SharedBucket has DeletionPolicy and UpdateReplacePolicy Retain; no data lost in myadmin-shared, sam-members, governance_projection_
    - _Preservation: healthy and missing stacks pass the pre-check and run the same sam build/deploy; logical IDs, DynamoDB external management, other workflows unchanged_
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 2.1, 2.2, 2.3, 2.4, 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

  - [x] 3.2 Add unit tests for the pre-check script
    - Add `sam/tests/test_check_stack_deployable.py`
    - `classify` for each named updatable status, each named blocked status, `None` and an unknown string
    - Message content: stack name, status and runbook path present; `DELETE_FAILED` adds the owner warning
    - `main` with a stubbed boto3 client: existing stack, missing stack (`ValidationError` "does not exist"), other client error (non-zero exit)
    - Stack name resolution from `samconfig.toml` for `test` and `prod` matches the file (`test-sam-members`, `sam-members`)
    - Hypothesis: any status outside the updatable set is blocked; any generated stack name plus blocked status appears in the message
    - _Requirements: 2.3, 3.1, 3.2, 3.3_

  - [x] 3.3 Verify bug condition exploration test now passes
    - **Property 1: Expected Behavior** - Non-updatable stack guarded and SharedBucket retained
    - **IMPORTANT**: Re-run the SAME test from task 1 - do NOT write a new test
    - The test from task 1 encodes the expected behavior
    - When this test passes, it confirms the expected behavior is satisfied
    - Run: `cd sam && python -m pytest tests/test_members_stack_delete_guard.py -q`
    - **EXPECTED OUTCOME**: Test PASSES (confirms bug is fixed)
    - _Requirements: 2.2, 2.3_

  - [x] 3.4 Verify preservation tests still pass
    - **Property 2: Preservation** - Healthy and first-time deploys are unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 2 - do NOT write new tests
    - Remove the skip/xfail marker on the classifier property now that the script exists
    - Run: `cd sam && python -m pytest tests/test_members_stack_delete_guard_preservation.py -q`
    - Also run the existing SAM suite (`cd sam && python -m pytest tests -q`) and `git diff --stat` to confirm only the template, the members workflow, the new script, the runbook and tests changed
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6_

- [x] 4. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.
  - Remind the owner that production recovery (runbook Steps 1 to 4) is not performed by this change and needs explicit owner confirmation
