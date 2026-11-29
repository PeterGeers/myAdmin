# Bugfix Requirements Document

## Introduction

The production deploy of the SAM Members stack (`deploy-sam-members.yml`, `--config-env prod`, stack `sam-members`, data account 506221081911, eu-west-1) fails at "Initiating deployment" with a `ValidationError` from `CreateChangeSet`: the stack is in `DELETE_FAILED` and cannot be updated.

Read-only investigation of the stack (profile `nonprofit-deploy`) found:

- A stack delete was started with "User Initiated" at 2026-11-28 16:14 UTC, one day after the last successful `UPDATE_COMPLETE` (2026-11-27 22:48 UTC). It is not known who started it or why.
- Every resource deleted successfully (all Lambdas, both API Gateways, queues, SNS topic, SES configuration set, scheduler, IAM roles) except `SharedBucket`. `MembersLayer7db7e6a703` is `DELETE_SKIPPED`.
- `SharedBucket` (`myadmin-shared`) failed with S3 409 "The bucket you tried to delete is not empty. You must delete all versions in the bucket." The bucket has versioning enabled, and the template defines it with no `DeletionPolicy` or `UpdateReplacePolicy`.
- The `sam-members` and `governance_projection` DynamoDB tables are not stack resources (the template only takes their names as parameters), so the delete did not touch them.

Impact: production Members is down (API Gateway, Lambdas, mail queue and scheduler are gone), and no deploy can run until the stack leaves `DELETE_FAILED`. The remaining stateful resource, `myadmin-shared`, holds tenant mail-template bodies and logos that must not be lost. The delete-failed state is recoverable only through an action that could destroy that data, so recovery needs explicit owner confirmation.

## Bug Analysis

### Current Behavior (Defect)

1.1 WHEN the `sam-members` stack is in `DELETE_FAILED` and the deploy workflow runs `sam deploy --config-env prod` THEN the system fails at `CreateChangeSet` with "is in DELETE_FAILED state and can not be updated" and the production deploy cannot proceed.

1.2 WHEN a stack delete is initiated on `sam-members` THEN the system attempts to delete `SharedBucket`, which has no `DeletionPolicy: Retain`, and the delete is blocked only because the versioned bucket is not empty. The bucket's data is protected by luck, not by design.

1.3 WHEN a delete of `sam-members` fails or the stack is otherwise in a non-updatable state (`DELETE_FAILED`, `ROLLBACK_COMPLETE`, `*_FAILED`) THEN the deploy workflow does not check the stack state before `sam deploy` and reports only the raw CloudFormation error.

1.4 WHEN the stack is left half-deleted THEN the production Members API, mail worker, scheduler and public application endpoints are removed while the stack still exists, with no alert and no documented recovery procedure.

### Expected Behavior (Correct)

2.1 WHEN the `sam-members` stack is in `DELETE_FAILED` THEN the system SHALL be recovered to a deployable state through a documented, owner-confirmed procedure that preserves all data in `myadmin-shared` and all items in the `sam-members` and `governance_projection` DynamoDB tables, and the next `deploy-sam-members.yml` run on `main` SHALL complete with `UPDATE_COMPLETE` or `CREATE_COMPLETE`.

2.2 WHEN a delete of the `sam-members` stack is attempted THEN the system SHALL retain `SharedBucket` (`DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain`) so that stack deletion or replacement can never remove or be blocked on tenant mail-template data.

2.3 WHEN the deploy workflow starts for any environment THEN the system SHALL read the target stack's status before `sam deploy` and fail early with a clear message naming the stack, its state and the recovery runbook if the state is `DELETE_FAILED`, `ROLLBACK_COMPLETE`, `DELETE_IN_PROGRESS`, or any other state that does not allow an update. A stack that does not exist yet (first deploy) SHALL pass the check.

2.4 WHEN the stack has been recovered THEN the system SHALL have a runbook that states the root cause, the safe recovery order (retain the bucket, then re-create or import the stack resources), and which steps are destructive and require owner confirmation. The runbook SHALL also record who may delete a production stack.

### Unchanged Behavior (Regression Prevention)

3.1 WHEN the stack is in a healthy updatable state (`CREATE_COMPLETE`, `UPDATE_COMPLETE`, `UPDATE_ROLLBACK_COMPLETE`) THEN the system SHALL CONTINUE TO deploy through the existing `deploy-sam-members.yml` flow, using the same parameters from `samconfig.toml [prod]` and OIDC role `NonprofitDeployRole`.

3.2 WHEN the stack does not exist yet THEN the system SHALL CONTINUE TO create it on first deploy.

3.3 WHEN the TEST stack (`test-sam-members`, branch `test`) is deployed THEN the system SHALL CONTINUE TO deploy normally, and the pre-check SHALL apply the same rule without changing its parameters.

3.4 WHEN `sam deploy` runs against an updatable stack THEN the system SHALL CONTINUE TO manage all other template resources (Lambdas, API Gateways, queues, SNS, SES, scheduler, IAM roles) exactly as before, with unchanged logical IDs.

3.5 WHEN the `sam-members` and `governance_projection` DynamoDB tables are referenced THEN the system SHALL CONTINUE TO treat them as externally managed, passed in by name parameter and never created or deleted by this stack.

3.6 WHEN `deploy-sam-pretokengen.yml` and `deploy-frontend.yml` run THEN the system SHALL CONTINUE TO behave exactly as before.

## Bug Condition

```pascal
FUNCTION isBugCondition(X)
  INPUT: X of type DeployAttempt  // { stackName, stackStatus, template }
  OUTPUT: boolean

  RETURN X.stackStatus IN { DELETE_FAILED, DELETE_IN_PROGRESS, ROLLBACK_COMPLETE, CREATE_FAILED,
                            ROLLBACK_FAILED, UPDATE_ROLLBACK_FAILED }
         OR (X.deleteAttempted AND X.template.SharedBucket.DeletionPolicy != Retain)
END FUNCTION

// Property: Fix Checking
FOR ALL X WHERE isBugCondition(X) DO
  result <- deploy'(X)
  ASSERT (result.failedEarly AND result.message NAMES stack, status, runbook)
         OR result.status IN { UPDATE_COMPLETE, CREATE_COMPLETE }
  ASSERT no_data_loss(myadmin-shared, sam-members table, governance_projection table)
END FOR

// Property: Preservation Checking
FOR ALL X WHERE NOT isBugCondition(X) DO
  ASSERT deploy(X) = deploy'(X)
END FOR
```
