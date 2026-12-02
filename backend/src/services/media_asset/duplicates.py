"""Duplicate-content grouping and merge for the asset registry.

Extracted from ``services/media_asset/lifecycle.py`` (code-quality-fixes-2026-12-01 task 14).
"Which assets have identical content, and how do we collapse them?" is its own concern: the
merge re-homes every reference onto the kept asset, then removes the duplicates' S3 objects and
rows — a data-integrity operation that deserves a module a reviewer can read on its own.

Byte-verbatim move: no behaviour change. ``merge_duplicates`` still tolerates a failed S3
delete (the reference re-home is what matters) and still forces the kept asset back to ACTIVE.
"""

from datetime import datetime, timezone

from db_exceptions import IntegrityError
from services.media_asset.base import _maslog


class DuplicatesMixin:
    def get_duplicate_groups(self, tenant: str) -> dict:
        """List duplicate content_hash groups for this tenant.

        Finds all content_hash values that have more than one asset row,
        then returns the grouped assets for each hash.

        Args:
            tenant: Tenant identifier (administration).

        Returns:
            Dict with 'success' and 'data' containing list of duplicate groups.
        """
        # Find hashes with duplicates
        hash_query = """
            SELECT content_hash, COUNT(*) AS cnt
            FROM s3_assets
            WHERE administration = %s
              AND content_hash IS NOT NULL
              AND content_hash != ''
            GROUP BY content_hash
            HAVING COUNT(*) > 1
            ORDER BY cnt DESC
        """
        hash_rows = self.db.execute_query(hash_query, (tenant,), fetch=True)

        groups = []
        for row in hash_rows:
            content_hash = row["content_hash"]
            count = row["cnt"]

            # Get the assets for this hash
            assets_query = """
                SELECT id, original_filename, file_size, category, status, created_at,
                       (SELECT COUNT(*) FROM s3_asset_references r
                        WHERE r.asset_id = a.id AND r.administration = %s) AS reference_count
                FROM s3_assets a
                WHERE a.administration = %s AND a.content_hash = %s
                ORDER BY a.created_at ASC
            """
            asset_rows = self.db.execute_query(
                assets_query, (tenant, tenant, content_hash), fetch=True
            )

            assets = []
            for asset_row in asset_rows:
                assets.append(
                    {
                        "id": asset_row["id"],
                        "original_filename": asset_row["original_filename"],
                        "file_size": asset_row["file_size"],
                        "category": asset_row["category"],
                        "status": asset_row["status"],
                        "created_at": asset_row["created_at"],
                        "reference_count": asset_row["reference_count"],
                    }
                )

            groups.append(
                {
                    "content_hash": content_hash,
                    "count": count,
                    "assets": assets,
                }
            )

        return {"success": True, "data": groups}

    def merge_duplicates(
        self, tenant: str, keep_asset_id: str, duplicate_asset_ids: list
    ) -> dict:
        """Merge duplicate assets: keep one, re-attach refs, delete the rest.

        For each duplicate asset:
        1. Re-attach all references from the duplicate to the kept asset
        2. Delete the duplicate's S3 object
        3. Remove the duplicate's DB records

        Args:
            tenant: Tenant identifier (administration).
            keep_asset_id: The asset ID to keep (primary).
            duplicate_asset_ids: List of asset IDs to merge into the kept one.

        Returns:
            Dict with 'success', 'kept', 'merged', and 'deleted' counts.
        """
        # Verify the keep asset exists and belongs to tenant
        keep_query = """
            SELECT id, content_hash FROM s3_assets
            WHERE id = %s AND administration = %s
        """
        keep_rows = self.db.execute_query(
            keep_query, (keep_asset_id, tenant), fetch=True
        )
        if not keep_rows:
            return {
                "success": False,
                "error": f"Keep asset '{keep_asset_id}' not found",
            }

        merged = 0
        deleted = 0
        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

        for dup_id in duplicate_asset_ids:
            if dup_id == keep_asset_id:
                continue  # Skip if someone accidentally includes the keep asset

            with self.db.transaction() as (cursor, _):
                # Verify duplicate belongs to tenant
                cursor.execute(
                    "SELECT id, s3_key, bucket FROM s3_assets "
                    "WHERE id = %s AND administration = %s",
                    (dup_id, tenant),
                )
                dup_row = cursor.fetchone()
                if not dup_row:
                    continue  # Skip non-existent or wrong-tenant assets

                # Re-attach all references from duplicate to the kept asset
                cursor.execute(
                    """
                    SELECT id, entity_type, entity_id
                    FROM s3_asset_references
                    WHERE asset_id = %s AND administration = %s
                    """,
                    (dup_id, tenant),
                )
                refs = cursor.fetchall()

                for ref in refs:
                    entity_type = (
                        ref["entity_type"] if isinstance(ref, dict) else ref[1]
                    )
                    entity_id = ref["entity_id"] if isinstance(ref, dict) else ref[2]

                    # Try to insert the reference for the kept asset (ignore if exists)
                    try:
                        cursor.execute(
                            """
                            INSERT INTO s3_asset_references
                            (administration, asset_id, entity_type, entity_id, created_at)
                            VALUES (%s, %s, %s, %s, %s)
                            """,
                            (tenant, keep_asset_id, entity_type, entity_id, now),
                        )
                    except IntegrityError:
                        # Reference already exists on kept asset — skip
                        pass

                # Delete duplicate's references
                cursor.execute(
                    "DELETE FROM s3_asset_references WHERE asset_id = %s AND administration = %s",
                    (dup_id, tenant),
                )

                # Delete duplicate's S3 object (delete-tolerance, P1): a failed
                # S3 delete must not abort the merge — log and continue removing
                # the DB row; the reference re-home is what matters for the user.
                s3_key = dup_row["s3_key"] if isinstance(dup_row, dict) else dup_row[1]
                bucket = dup_row["bucket"] if isinstance(dup_row, dict) else dup_row[2]
                deleted_s3 = self._delete_raw(bucket, s3_key)
                if not deleted_s3:
                    _maslog().warning(
                        "Merge duplicates: S3 delete failed, tolerating and "
                        "removing DB row anyway: tenant=%s, dup_id=%s, bucket=%s, "
                        "s3_key=%s",
                        tenant,
                        dup_id,
                        bucket,
                        s3_key,
                    )

                # Delete duplicate's DB record
                cursor.execute(
                    "DELETE FROM s3_assets WHERE id = %s AND administration = %s",
                    (dup_id, tenant),
                )

                merged += len(refs)
                deleted += 1

        # Ensure kept asset is ACTIVE (it now has references)
        self.db.execute_query(
            "UPDATE s3_assets SET status = 'ACTIVE', orphaned_at = NULL, updated_at = %s "
            "WHERE id = %s AND administration = %s AND status != 'ACTIVE'",
            (now, keep_asset_id, tenant),
            fetch=False,
            commit=True,
        )

        _maslog().info(
            "Merge duplicates: kept=%s, deleted=%d, refs_moved=%d, tenant=%s",
            keep_asset_id,
            deleted,
            merged,
            tenant,
        )

        return {
            "success": True,
            "kept": keep_asset_id,
            "merged": merged,
            "deleted": deleted,
        }
