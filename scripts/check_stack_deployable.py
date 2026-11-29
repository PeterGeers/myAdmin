#!/usr/bin/env python3
"""Pre-deploy check: fail early if the Members CloudFormation stack cannot be updated.

Read-only (cloudformation:DescribeStacks). Run from ``sam/members`` so ``samconfig.toml``
resolves, with ``--env test|prod``. A stack that does not exist yet passes (first deploy).
Any status not explicitly known to be updatable is blocked, so a new CloudFormation state
fails safe.

See docs/runbooks/sam-members-stack-recovery.md.
"""

from __future__ import annotations

import argparse
import sys
import tomllib

RUNBOOK = "docs/runbooks/sam-members-stack-recovery.md"

UPDATABLE_STATUSES = frozenset(
    {
        "CREATE_COMPLETE",
        "UPDATE_COMPLETE",
        "UPDATE_ROLLBACK_COMPLETE",
        "IMPORT_COMPLETE",
        "IMPORT_ROLLBACK_COMPLETE",
    }
)


def classify(status, stack_name="sam-members"):
    """Return (ok, message). ``status`` is None when the stack does not exist."""
    if status is None:
        return True, f"Stack '{stack_name}' does not exist yet (first deploy)."
    if status in UPDATABLE_STATUSES:
        return True, f"Stack '{stack_name}' is in {status}."
    message = f"Stack '{stack_name}' is in {status} and cannot be updated. See {RUNBOOK}"
    if status == "DELETE_FAILED":
        message += (
            "\nDo NOT delete or retry without the owner; the bucket holds tenant data."
        )
    return False, message


def resolve_stack_name(env, samconfig_path="samconfig.toml"):
    with open(samconfig_path, "rb") as fh:
        cfg = tomllib.load(fh)
    return cfg[env]["deploy"]["parameters"]["stack_name"]


def get_stack_status(stack_name, client=None):
    """Return the stack status, or None if the stack does not exist."""
    if client is None:
        import boto3

        client = boto3.client("cloudformation")
    try:
        resp = client.describe_stacks(StackName=stack_name)
    except Exception as exc:  # botocore ClientError
        code = getattr(exc, "response", {}).get("Error", {}).get("Code")
        if code == "ValidationError" and "does not exist" in str(exc):
            return None
        raise
    return resp["Stacks"][0]["StackStatus"]


def main(argv=None, client=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", required=True, help="samconfig environment (test | prod)")
    parser.add_argument("--samconfig", default="samconfig.toml")
    args = parser.parse_args(argv)

    try:
        stack_name = resolve_stack_name(args.env, args.samconfig)
        status = get_stack_status(stack_name, client)
    except Exception as exc:
        print(f"Stack check failed: {exc}", file=sys.stderr)
        return 1

    ok, message = classify(status, stack_name)
    if ok:
        print(message)
        return 0
    print(message, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
