"""Unregistered-object scan + delete (S3 objects absent from the asset registry).

Extracted from ``services/media_asset/lifecycle.py`` (code-quality-fixes-2026-12-01 task 14):
the lifecycle mixin was 852 lines and this pair of methods is a self-contained concern —
"what is in the bucket that the registry does not know about, and may we delete it?". It owns
no lifecycle transitions, so it does not belong with delete/retain.

The methods read ``self.db`` from the composed ``MediaAssetService`` and resolve boto3 + the
logger through the main module (see ``services/media_asset/base.py``), so the existing test
patches still observe them.
"""

import os

from botocore.exceptions import ClientError

from services.media_asset.base import _mas_boto3, _maslog


class UnregisteredOpsMixin:
    def get_unregistered_objects(self, tenant: str) -> dict:
        """List S3 objects that are not registered in the asset registry.

        Performs a scan of S3 buckets for this tenant and compares against
        the registry. Returns detailed metadata for unregistered objects
        including size and last_modified.

        Args:
            tenant: Tenant identifier (administration).

        Returns:
            Dict with 'success' and 'data' containing list of unregistered objects.
        """
        s3_objects = {}  # {s3_key: {bucket, size, last_modified}}

        s3_client = _mas_boto3().client("s3")

        def list_with_metadata(bucket, prefix):
            """List S3 objects with full metadata."""
            try:
                paginator = s3_client.get_paginator("list_objects_v2")
                page_iterator = paginator.paginate(Bucket=bucket, Prefix=prefix)

                for page in page_iterator:
                    for obj in page.get("Contents", []):
                        key = obj["Key"]
                        size = obj.get("Size", 0)
                        # Filter out .folder markers
                        if key.endswith(".folder") and size == 0:
                            continue
                        s3_objects[key] = {
                            "bucket": bucket,
                            "size": size,
                            "last_modified": obj.get("LastModified", "").isoformat()
                            if obj.get("LastModified")
                            else None,
                        }
            except ClientError as e:
                _maslog().error(
                    "S3 list failed: bucket=%s, prefix=%s, error=%s",
                    bucket,
                    prefix,
                    str(e),
                )

        # Scan shared bucket
        shared_bucket = os.environ.get("S3_SHARED_BUCKET")
        if shared_bucket:
            list_with_metadata(shared_bucket, f"{tenant}/")

        # Scan public-pages bucket
        pages_bucket = os.environ.get("LANDING_PAGES_BUCKET")
        if pages_bucket:
            list_with_metadata(pages_bucket, f"{tenant}/")

        # Get registered keys
        registry_query = """
            SELECT s3_key FROM s3_assets
            WHERE administration = %s
        """
        registry_rows = self.db.execute_query(registry_query, (tenant,), fetch=True)
        registered_keys = {row["s3_key"] for row in registry_rows}

        # Find unregistered objects
        unregistered = []
        for key in sorted(s3_objects.keys()):
            if key not in registered_keys:
                info = s3_objects[key]
                unregistered.append(
                    {
                        "s3_key": key,
                        "bucket": info["bucket"],
                        "size": info["size"],
                        "last_modified": info["last_modified"],
                    }
                )

        return {"success": True, "data": unregistered}

    def delete_unregistered_objects(
        self, tenant: str, s3_keys: list, operator: str
    ) -> dict:
        """Delete unregistered S3 objects permanently.

        Verifies each key is truly unregistered before deletion. Skips any
        key that exists in the registry (safety guard).

        Args:
            tenant: Tenant identifier (administration).
            s3_keys: List of S3 keys to delete.
            operator: Email of the user performing the deletion.

        Returns:
            Dict with 'success', 'deleted', and 'skipped' counts.
        """
        # Safety check: verify keys are not registered
        if s3_keys:
            placeholders = ", ".join(["%s"] * len(s3_keys))
            check_query = f"""
                SELECT s3_key FROM s3_assets
                WHERE administration = %s AND s3_key IN ({placeholders})
            """
            params = [tenant] + s3_keys
            registered = self.db.execute_query(check_query, tuple(params), fetch=True)
            registered_set = {row["s3_key"] for row in registered}
        else:
            registered_set = set()

        # Resolve bucket for each key
        shared_bucket = os.environ.get("S3_SHARED_BUCKET")
        pages_bucket = os.environ.get("LANDING_PAGES_BUCKET")

        s3_client = _mas_boto3().client("s3")
        deleted = 0
        skipped = 0

        for key in s3_keys:
            # Skip registered keys
            if key in registered_set:
                skipped += 1
                _maslog().warning(
                    "Skipping delete of registered key: tenant=%s, key=%s", tenant, key
                )
                continue

            # Verify key belongs to this tenant
            if not key.startswith(f"{tenant}/"):
                skipped += 1
                _maslog().warning(
                    "Skipping delete of non-tenant key: tenant=%s, key=%s", tenant, key
                )
                continue

            # Determine bucket from key path
            # landing-pages go in pages_bucket, others in shared_bucket
            bucket = pages_bucket if "/landing-pages/" in key else shared_bucket

            if not bucket:
                skipped += 1
                continue

            try:
                s3_client.delete_object(Bucket=bucket, Key=key)
                deleted += 1
                _maslog().info(
                    "Deleted unregistered S3 object: tenant=%s, key=%s, operator=%s",
                    tenant,
                    key,
                    operator,
                )
            except ClientError as e:
                skipped += 1
                _maslog().error(
                    "Failed to delete S3 object: key=%s, error=%s", key, str(e)
                )

        return {"success": True, "deleted": deleted, "skipped": skipped}
