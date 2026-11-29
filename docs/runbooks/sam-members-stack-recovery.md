# SAM Members stack recovery (`sam-members` in DELETE_FAILED)

Applies to the production stack `sam-members` (data account `506221081911`, eu-west-1). The same rules apply to `test-sam-members`.

## Root cause and timeline

- 2026-11-27 22:48 UTC: last successful `UPDATE_COMPLETE`.
- 2026-11-28 16:14 UTC: a stack delete was started ("User Initiated"). The principal is not yet known; find it in CloudTrail (Step 0).
- Every resource was deleted except `SharedBucket` (`myadmin-shared`). S3 returned 409 because the versioned bucket is not empty. `MembersLayer7db7e6a703` is `DELETE_SKIPPED`.
- CloudFormation rejects `CreateChangeSet` on a `DELETE_FAILED` stack, so `deploy-sam-members.yml` fails and production Members is down.
- `SharedBucket` had no `DeletionPolicy`, so the data was protected only because the bucket was not empty. The template now sets `DeletionPolicy: Retain` and `UpdateReplacePolicy: Retain`.
- The `sam-members` and `governance_projection` DynamoDB tables are not stack resources and were not touched.

The deploy workflow now runs `scripts/check_stack_deployable.py` before `sam build` and fails with a pointer to this runbook for any status CloudFormation will not update. The deploy role (`NonprofitDeployRole`) needs `cloudformation:DescribeStacks` for that step. If it lacks it, the step fails with an access error and the role must be extended out of band.

## Destructive steps need owner confirmation

Steps 1 and 2 are **destructive or hard to reverse**. Only the repository owner runs them, after confirming in writing. Agents and CI never run them.

## Step 0: read-only checks

```bash
env -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN \
  aws sts get-caller-identity --profile nonprofit-deploy --region eu-west-1 --output json   # must print 506221081911

aws cloudformation describe-stacks --stack-name sam-members --profile nonprofit-deploy --region eu-west-1 --output json
aws s3api get-bucket-versioning --bucket myadmin-shared --profile nonprofit-deploy --region eu-west-1
aws s3api list-object-versions --bucket myadmin-shared --max-items 20 --profile nonprofit-deploy --region eu-west-1
aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=DeleteStack \
  --start-time 2026-11-28T16:00:00Z --end-time 2026-11-28T17:00:00Z --profile nonprofit-deploy --region eu-west-1
```

Record who started the delete and why.

## Step 1 (DESTRUCTIVE RISK, owner confirmation): safety copy

Copy the current objects of `myadmin-shared` to a backup bucket or prefix before any stack action, for example `aws s3 sync s3://myadmin-shared s3://<backup-bucket>/myadmin-shared-<date>/`. Verify object counts match.

## Step 2 (DESTRUCTIVE, owner confirmation): delete the stack, retaining the bucket

```bash
aws cloudformation delete-stack --stack-name sam-members --retain-resources SharedBucket \
  --profile nonprofit-deploy --region eu-west-1
aws cloudformation wait stack-delete-complete --stack-name sam-members --profile nonprofit-deploy --region eu-west-1
```

The stack record disappears. The bucket and its objects remain.

## Step 3: import the existing bucket into a new stack

A plain re-create would fail with "bucket already exists". Create the stack with an import change set that holds only `SharedBucket`, using a minimal template with the same properties as `sam/members/template.yaml` (`BucketName: myadmin-shared`, versioning, encryption, public access block) and `DeletionPolicy: Retain`:

```bash
aws cloudformation create-change-set --stack-name sam-members --change-set-name import-shared-bucket \
  --change-set-type IMPORT --template-body file://shared-bucket-only.yaml \
  --resources-to-import '[{"ResourceType":"AWS::S3::Bucket","LogicalResourceId":"SharedBucket","ResourceIdentifier":{"BucketName":"myadmin-shared"}}]' \
  --parameters ParameterKey=SharedBucketName,ParameterValue=myadmin-shared \
  --profile nonprofit-deploy --region eu-west-1
aws cloudformation execute-change-set --stack-name sam-members --change-set-name import-shared-bucket \
  --profile nonprofit-deploy --region eu-west-1
```

The stack ends in `IMPORT_COMPLETE` and owns the bucket.

## Step 4: re-deploy

Preview first and confirm there is no `Replacement: True` on `SharedBucket`:

```bash
cd sam/members && sam deploy --config-env prod --no-execute-changeset
```

Then re-run `deploy-sam-members.yml` on `main`, or `workflow_dispatch` with `prod`. Expect `UPDATE_COMPLETE`.

## Step 5: smoke checks

API health, mail queue and worker, scheduler rule exists, template objects under `<tenant>/members/mail/...` readable. The SES configuration set, SNS topic and scheduler are re-created with the same names.

## Who may delete a production stack

Only the repository owner, with a written reason in a PR or issue, and aware of `--retain-resources`. Never agents or CI.

## Owner decisions (not part of this change)

- Enable termination protection: `aws cloudformation update-termination-protection --enable-termination-protection --stack-name sam-members`.
- Add a link to this runbook from `.kiro/steering/43-cicd-deploys.md`.
