# SAM Members Stack DELETE_FAILED Bugfix Design

## Overview

The production CloudFormation stack `sam-members` (data account 506221081911, eu-west-1) is in `DELETE_FAILED`. A user-initiated delete on 2026-11-28 removed every resource except `SharedBucket` (`myadmin-shared`), which S3 refused to delete because the versioned bucket is not empty. CloudFormation rejects `CreateChangeSet` on a `DELETE_FAILED` stack, so `deploy-sam-members.yml` fails and production Members is down.

The fix has four parts:

1. **Recover the stack** (one-time, owner-confirmed): delete the stack with `--retain-resources SharedBucket`, then re-create it by first importing the existing bucket into a new stack and running the normal `sam deploy` on top. No object in `myadmin-shared` and no DynamoDB item is touched.
2. **Template hardening**: add `DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain` to `SharedBucket` in `sam/members/template.yaml`.
3. **Workflow pre-check**: a new step in `deploy-sam-members.yml` reads the stack status before `sam build`/`sam deploy` and fails early with a clear message when the stack cannot be updated.
4. **Runbook**: document root cause, recovery order, destructive steps, and who may delete a production stack.

Parts 2 and 3 are code changes with paired tests. Parts 1 and 4 are operational and documented. The Lambdas, APIs, queues, SNS, SES, scheduler and IAM roles, and their logical IDs, are not changed.

## Glossary

- **Bug_Condition (C)**: A deploy attempt against a stack in a non-updatable state (`DELETE_FAILED`, `DELETE_IN_PROGRESS`, `ROLLBACK_COMPLETE`, `CREATE_FAILED`, `ROLLBACK_FAILED`, `UPDATE_ROLLBACK_FAILED`), or a stack delete against a template whose `SharedBucket` lacks `DeletionPolicy: Retain`.
- **Property (P)**: The deploy either fails early with a message naming stack, status and runbook, or ends in `UPDATE_COMPLETE`/`CREATE_COMPLETE`, and no data in `myadmin-shared` or the two DynamoDB tables is lost.
- **Preservation**: Deploys of healthy or non-existent stacks, TEST deploys, other resources and their logical IDs, and the externally managed DynamoDB tables stay unchanged.
- **SharedBucket**: The `AWS::S3::Bucket` resource in `sam/members/template.yaml` (about line 1393). It is named by `SharedBucketName` (`myadmin-shared` prod, `myadmin-shared-test` test) and holds tenant mail-template bodies and logos under `<tenant>/members/mail/...`.
- **Retain-resources delete**: `aws cloudformation delete-stack --retain-resources <LogicalId>`, allowed only for stacks in `DELETE_FAILED`. It removes the stack record and leaves the named resource in place.
- **Import changeset**: A CloudFormation change set of type `IMPORT` that adopts an existing resource into a stack. It can create a new stack that contains only imported resources.
- **Updatable status**: `CREATE_COMPLETE`, `UPDATE_COMPLETE`, `UPDATE_ROLLBACK_COMPLETE`, `IMPORT_COMPLETE`, `IMPORT_ROLLBACK_COMPLETE`, or stack does not exist.
- **check_stack_deployable**: The new pre-check script (`scripts/check_stack_deployable.py`) that classifies a stack status.

## Bug Details

### Bug Condition

The bug manifests when `sam deploy` runs against a stack that CloudFormation will not update, or when a delete runs against a template that lets the stateful bucket be deleted. `SharedBucket` has no `DeletionPolicy`, so CloudFormation tries to delete it with the stack. Only S3's non-empty check stopped the data loss. The workflow has no step that reads the stack state, so the operator sees only the raw `ValidationError`.

**Formal Specification:**
```
FUNCTION isBugCondition(X)
  INPUT: X of type DeployAttempt  // { stackName, stackStatus, template, deleteAttempted }
  OUTPUT: boolean

  RETURN X.stackStatus IN { DELETE_FAILED, DELETE_IN_PROGRESS, ROLLBACK_COMPLETE, CREATE_FAILED,
                            ROLLBACK_FAILED, UPDATE_ROLLBACK_FAILED }
         OR (X.deleteAttempted AND X.template.SharedBucket.DeletionPolicy != Retain)
END FUNCTION
```

### Examples

- Prod deploy with stack `sam-members` in `DELETE_FAILED`: today it fails at `CreateChangeSet` with "is in DELETE_FAILED state and can not be updated". Expected: the pre-check fails first with a message naming `sam-members`, `DELETE_FAILED` and the runbook path.
- Stack delete on the current template: `SharedBucket` delete is attempted and blocked only because the bucket is non-empty. Expected: the bucket is retained and the stack delete completes.
- Stack delete on a bucket that is empty (for example `myadmin-shared-test` before any upload): today the bucket would be deleted. Expected: retained.
- First deploy, stack does not exist (`describe-stacks` returns "does not exist"): expected to pass the pre-check and create the stack.
- Stack in `UPDATE_ROLLBACK_COMPLETE`: expected to pass the pre-check, because CloudFormation accepts updates in that state.

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- Deploys of stacks in `CREATE_COMPLETE`, `UPDATE_COMPLETE`, `UPDATE_ROLLBACK_COMPLETE` run through the same `sam build` / `sam deploy --config-env <env>` flow with the same `samconfig.toml` parameters and OIDC role.
- First deploy of a non-existent stack still creates it.
- TEST (`test-sam-members`) deploys behave the same; the pre-check applies the same rule and passes no new parameters.
- All other template resources keep their logical IDs and properties.
- `sam-members` and `governance_projection` DynamoDB tables stay externally managed.
- `deploy-sam-pretokengen.yml` and `deploy-frontend.yml` are not edited.

**Scope:**
Adding `Retain` policies changes behavior only when the bucket would otherwise be deleted or replaced. A normal update does not change the bucket resource, so the changeset is unaffected. The pre-check is read-only and only blocks states CloudFormation would reject anyway.

## Hypothesized Root Cause

Root cause is established by the read-only investigation in `bugfix.md`; the open points are noted.

1. **Missing DeletionPolicy on a stateful resource** (confirmed): `SharedBucket` has no `DeletionPolicy` or `UpdateReplacePolicy`, so a stack delete targets it.
2. **No stack-state guard in the workflow** (confirmed): `deploy-sam-members.yml` goes from OIDC login to `sam build` and `sam deploy` without reading stack status, so the failure is the raw CloudFormation error.
3. **No runbook or guard on production stack deletion** (confirmed): nothing records who may delete the stack or how to recover. Who started the 2026-11-28 delete and why remains unknown. The runbook cannot determine this; the CloudTrail `DeleteStack` event (eu-west-1, 2026-11-28 16:14 UTC) identifies the principal and is listed as a runbook step.
4. **Recovery constraint** (design input): a plain re-create of `sam-members` would fail with "bucket already exists" because `myadmin-shared` survives outside any stack. That is why recovery uses an import changeset.

## Correctness Properties

Property 1: Bug Condition - Non-updatable stacks fail early, and the bucket cannot be deleted by the stack

_For any_ deploy attempt where the bug condition holds (isBugCondition returns true), the fixed workflow SHALL either fail before `sam deploy` with a message that names the stack, its status and the runbook path, or (after recovery) end in `UPDATE_COMPLETE` or `CREATE_COMPLETE`; and the fixed template SHALL declare `DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain` on `SharedBucket`, so that no stack delete or replacement removes or is blocked on `myadmin-shared`, and no data in `myadmin-shared`, `sam-members` or `governance_projection` is lost.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4**

Property 2: Preservation - Healthy and first-time deploys are unchanged

_For any_ deploy attempt where the bug condition does NOT hold (stack is `CREATE_COMPLETE`, `UPDATE_COMPLETE`, `UPDATE_ROLLBACK_COMPLETE`, or does not exist, in test or prod), the fixed workflow SHALL pass the pre-check and then run the same `sam build` and `sam deploy` as before with the same parameters, leave all other template resources and logical IDs unchanged, and leave the DynamoDB tables externally managed.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6**

## Fix Implementation

### Changes Required

**File 1**: `sam/members/template.yaml`

**Resource**: `SharedBucket`

1. Add `DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain` at the resource level (siblings of `Type`).
2. Update the comment above the resource: the bucket is still created by this stack but is retained on stack deletion because it holds tenant data.

**File 2**: `scripts/check_stack_deployable.py` (new)

1. Pure function `classify(status: str | None) -> tuple[bool, str]` using explicit sets. Updatable: `CREATE_COMPLETE`, `UPDATE_COMPLETE`, `UPDATE_ROLLBACK_COMPLETE`, `IMPORT_COMPLETE`, `IMPORT_ROLLBACK_COMPLETE`, and `None` (stack missing). Everything else, including unknown and `*_IN_PROGRESS` states, is blocked, so a new CloudFormation state fails safe.
2. `main(stack_name)` calls `boto3` `describe_stacks`; a `ValidationError` whose message contains "does not exist" is treated as `None`. Any other error exits non-zero with the error text.
3. On block, print `Stack '<name>' is in <STATUS> and cannot be updated. See docs/runbooks/sam-members-stack-recovery.md` to stderr and exit 1. On pass, print the status and exit 0. For `DELETE_FAILED` the message adds "do NOT delete or retry without the owner; the bucket holds tenant data".
4. Stack name is read from `samconfig.toml [<env>].deploy.parameters.stack_name` using `tomllib`, so the script and `sam deploy` agree on the name (same source as the existing workflow code).

**File 3**: `.github/workflows/deploy-sam-members.yml`

1. Add step "Check stack is deployable" after "Configure AWS credentials (OIDC)" and before "SAM Build":
   `python3 ../../scripts/check_stack_deployable.py --env "$CONFIG_ENV"` with `working-directory: sam/members`. The step needs only `cloudformation:DescribeStacks`. If `NonprofitDeployRole` lacks it, the step fails with an access error and the role is extended out of band; this is listed in the runbook.
2. No change to `sam build`, `sam deploy`, parameters, concurrency, or the post-deploy pre-check.

**File 4**: `docs/runbooks/sam-members-stack-recovery.md` (new; path confirmed against the existing docs layout during implementation)

1. Root cause and timeline (UPDATE_COMPLETE 2026-11-27 22:48 UTC, delete 2026-11-28 16:14 UTC, `SharedBucket` S3 409).
2. Step 0, read-only: verify identity (`506221081911`), `describe-stacks`, `list-objects-v2`/versioning on `myadmin-shared`, CloudTrail lookup of `DeleteStack`.
3. Step 1, **destructive, owner confirmation required**: enable a safety copy (S3 sync of current versions to a backup prefix or bucket) before any stack action.
4. Step 2, **destructive, owner confirmation required**: `aws cloudformation delete-stack --stack-name sam-members --retain-resources SharedBucket`. Wait for `DELETE_COMPLETE`. The stack record disappears; the bucket and objects remain.
5. Step 3: create a one-resource import changeset (`--change-set-type IMPORT`, `--resources-to-import` for `SharedBucket` with `BucketName=myadmin-shared`) using a minimal template containing only `SharedBucket` with `DeletionPolicy: Retain`. Execute it. The stack `sam-members` now exists in `IMPORT_COMPLETE` and owns the bucket.
6. Step 4: re-run `deploy-sam-members.yml` on `main` (or `workflow_dispatch` with `prod`). `sam deploy` adds all other resources. The bucket definition in the real template must match the imported one (same properties) to avoid a replacement; the changeset is previewed with `--no-execute-changeset` first.
7. Step 5: smoke checks (API health, mail queue, scheduler rule exists, template objects readable) and note that the SES configuration set, SNS topic and scheduler are re-created with the same names.
8. "Who may delete a production stack": only the repository owner, after a written reason in the PR/issue, using `--retain-resources` awareness; never agents or CI. Recommend a CloudFormation stack policy or `TerminationProtection` on `sam-members` as a follow-up (enable with `aws cloudformation update-termination-protection`), listed as an owner decision, not part of this change.
9. A link to this runbook from `.kiro/steering/43-cicd-deploys.md` is offered as an owner decision; steering is not edited by this fix.

Not changed: DynamoDB tables, Lambda/API/queue/SNS/SES/scheduler/IAM resources, the PreTokenGen and frontend workflows, `samconfig.toml`.

**Open point for owner**: whether to let the new stack's `SharedBucket` import happen before the first re-deploy (recommended, as above) or to drop the bucket resource and make it externally managed like the DynamoDB tables. The design keeps the resource in the template to stay within the stated scope and preserve the logical ID.

## Testing Strategy

### Validation Approach

First show the bug on the unfixed artifacts (no `Retain` in the template; no pre-check in the workflow), then verify the fix and preservation. The live recovery cannot be run in CI; it is verified by the runbook's read-only checks and a prod `--no-execute-changeset` preview. Tests live in `sam/tests/` (template/workflow contract tests, same style as `test_members_env_stack_contract.py`) and `backend/tests/unit/` is not involved. Per the change-with-tests contract, the new tests ship in the same change.

### Exploratory Bug Condition Checking

**Goal**: Surface counterexamples before the fix and confirm the root cause.

**Test Plan**: Parse `sam/members/template.yaml` (with the CloudFormation tag-aware loader already used by the existing contract tests) and the workflow YAML, and assert the intended properties. Run on the UNFIXED files.

**Test Cases**:
1. **Bucket policy test**: `SharedBucket.DeletionPolicy == "Retain"` and `UpdateReplacePolicy == "Retain"` (will fail on unfixed code).
2. **Workflow guard test**: a step running `check_stack_deployable.py` exists in `build-and-deploy` and precedes both `SAM Build` and `SAM Deploy` (will fail on unfixed code).
3. **Classifier test**: `classify("DELETE_FAILED")` returns blocked (will fail on unfixed code because the script does not exist).
4. **Fail-safe test**: an unknown status string is blocked (may fail on unfixed code).

**Expected Counterexamples**:
- `SharedBucket` has no policy keys.
- The workflow goes from "Configure AWS credentials" to "SAM Build" with no status read.
- Possible causes: policy never added when the bucket was introduced (mail-spec C4); no pre-flight design for stack state.

### Fix Checking

**Goal**: Verify that for all inputs where the bug condition holds, the fixed system produces the expected behavior.

**Pseudocode:**
```
FOR ALL X WHERE isBugCondition(X) DO
  result := checkStackDeployable_fixed(X.stackStatus)
  ASSERT result.blocked AND result.message CONTAINS X.stackName
         AND result.message CONTAINS X.stackStatus
         AND result.message CONTAINS "sam-members-stack-recovery.md"
  ASSERT template_fixed.SharedBucket.DeletionPolicy == Retain
         AND template_fixed.SharedBucket.UpdateReplacePolicy == Retain
END FOR
```

### Preservation Checking

**Goal**: Verify that for all inputs where the bug condition does NOT hold, behavior is unchanged.

**Pseudocode:**
```
FOR ALL X WHERE NOT isBugCondition(X) DO
  ASSERT checkStackDeployable_fixed(X.stackStatus).blocked == false
  ASSERT workflow_fixed.deployStep == workflow_original.deployStep
  ASSERT template_fixed MINUS SharedBucket.policies == template_original
END FOR
```

**Testing Approach**: Property-based testing (Hypothesis, already used in the repo) suits the classifier, because the status space is a finite enum plus arbitrary strings. Template and workflow preservation is a structural diff against the pre-change files.

**Test Plan**: Capture the logical IDs, resource types and `Parameters` keys of the unfixed template and the `SAM Build`/`SAM Deploy` step bodies, then assert they are identical after the fix.

**Test Cases**:
1. **Logical ID preservation**: the set of resource logical IDs and types is unchanged.
2. **Tables not stack-owned**: no `AWS::DynamoDB::Table` resource exists; table names stay parameters.
3. **Deploy step preservation**: `SAM Build` and `SAM Deploy` run blocks are byte-identical to before.
4. **Healthy and missing states pass**: `CREATE_COMPLETE`, `UPDATE_COMPLETE`, `UPDATE_ROLLBACK_COMPLETE`, and "stack does not exist" are allowed, for both `test` and `prod` configs.
5. **Other workflows**: `deploy-sam-pretokengen.yml` and `deploy-frontend.yml` are not modified (checked in review via `git diff --stat`).

### Unit Tests

- `classify` for each named updatable status, each named blocked status, `None`, and an unknown string.
- Message content: stack name, status and runbook path present; `DELETE_FAILED` adds the owner warning.
- `main` with a stubbed boto3 client: existing stack, missing stack (`ValidationError` "does not exist"), other client error (non-zero exit).
- Stack name resolution from `samconfig.toml` for `test` and `prod` returns `test-sam-members`-style and `sam-members` names matching the file.

### Property-Based Tests

- For any string status in the blocked set plus any generated string not in the updatable set, `classify` blocks.
- For any status in the updatable set, `classify` passes and the message is empty or informational.
- For any generated stack name and blocked status, the failure message contains both.

### Integration Tests

- Template contract: load `template.yaml`, assert `SharedBucket` retain policies, unchanged `BucketName: !Ref SharedBucketName`, versioning enabled, and public access block intact.
- Workflow contract: step order is OIDC, check, SAM Build, SAM Deploy, post-deploy pre-check; the check receives the same `config_env` output.
- Optional owner-run verification (not CI): `sam deploy --config-env prod --no-execute-changeset` after recovery, confirming no `Replacement: True` on `SharedBucket`, and `aws cloudformation validate-template` on the edited template.
