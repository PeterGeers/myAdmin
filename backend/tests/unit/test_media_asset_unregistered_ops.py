"""Focused unit tests for the unregistered-object scan/delete mixin.

Target: ``backend/src/services/media_asset/unregistered_ops.py``
(``UnregisteredOpsMixin``). Covers the branching behaviour the route-level
suite (``tests/api/test_media_asset_maintenance_routes.py``) mocks past:
``.folder`` marker skipping, registered-key exclusion, cross-bucket scan,
delete safety guards (registered / non-tenant / unresolvable-bucket), bucket
resolution by key path, and the ``ClientError`` swallows.

Closes the Low-risk coverage gap recorded in
``code-quality-fixes-2026-12-03`` task 25.
"""

import os
import sys
from unittest.mock import MagicMock, patch

from botocore.exceptions import ClientError

# Add src to path (mirrors the sibling backend unit tests)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "src"))

from services.media_asset.unregistered_ops import UnregisteredOpsMixin

MOD = "services.media_asset.unregistered_ops"


class _Svc(UnregisteredOpsMixin):
    """Host the mixin with an injected ``db`` (the only collaborator it reads)."""

    def __init__(self, db):
        self.db = db


def _boto3_with(client):
    """A fake ``boto3`` module whose ``client("s3")`` returns ``client``."""
    boto3_mock = MagicMock()
    boto3_mock.client.return_value = client
    return boto3_mock


def _client_error(op="ListObjectsV2"):
    return ClientError({"Error": {"Code": "AccessDenied", "Message": "nope"}}, op)


class TestGetUnregisteredObjects:
    """``get_unregistered_objects`` — scan + compare against the registry."""

    def test_lists_only_unregistered_objects_across_buckets(self, monkeypatch):
        """Skips zero-byte ``.folder`` markers and registered keys; scans both buckets; sorted."""
        monkeypatch.setenv("S3_SHARED_BUCKET", "shared-b")
        monkeypatch.setenv("LANDING_PAGES_BUCKET", "pages-b")

        contents = {
            "shared-b": [
                {"Key": "t1/a.png", "Size": 10, "LastModified": None},
                {"Key": "t1/registered.png", "Size": 20},
                {
                    "Key": "t1/marker.folder",
                    "Size": 0,
                },  # zero-byte folder marker → skipped
                {"Key": "t1/keep.folder", "Size": 5},  # non-zero → kept
            ],
            "pages-b": [{"Key": "t1/landing-pages/x.html", "Size": 30}],
        }

        client = MagicMock()
        paginator = MagicMock()
        paginator.paginate.side_effect = lambda Bucket, Prefix: [
            {"Contents": contents.get(Bucket, [])}
        ]
        client.get_paginator.return_value = paginator

        db = MagicMock()
        db.execute_query.return_value = [{"s3_key": "t1/registered.png"}]

        svc = _Svc(db)
        with (
            patch(f"{MOD}._mas_boto3", return_value=_boto3_with(client)),
            patch(f"{MOD}._maslog"),
        ):
            out = svc.get_unregistered_objects("t1")

        assert out["success"] is True
        keys = [o["s3_key"] for o in out["data"]]
        assert keys == ["t1/a.png", "t1/keep.folder", "t1/landing-pages/x.html"]
        # The registry read is tenant-scoped
        db.execute_query.assert_called_once()
        assert db.execute_query.call_args[0][1] == ("t1",)

    def test_list_client_error_is_swallowed(self, monkeypatch):
        """A ClientError while listing is logged and yields an empty result (never raises)."""
        monkeypatch.setenv("S3_SHARED_BUCKET", "shared-b")
        monkeypatch.delenv("LANDING_PAGES_BUCKET", raising=False)

        client = MagicMock()
        paginator = MagicMock()
        paginator.paginate.side_effect = _client_error()
        client.get_paginator.return_value = paginator

        db = MagicMock()
        db.execute_query.return_value = []

        svc = _Svc(db)
        with (
            patch(f"{MOD}._mas_boto3", return_value=_boto3_with(client)),
            patch(f"{MOD}._maslog"),
        ):
            out = svc.get_unregistered_objects("t1")

        assert out == {"success": True, "data": []}


class TestDeleteUnregisteredObjects:
    """``delete_unregistered_objects`` — safety guards + bucket resolution."""

    def test_skips_registered_and_non_tenant_then_deletes_by_bucket(self, monkeypatch):
        """Registered + non-tenant keys are skipped; landing-pages keys route to the pages bucket."""
        monkeypatch.setenv("S3_SHARED_BUCKET", "shared-b")
        monkeypatch.setenv("LANDING_PAGES_BUCKET", "pages-b")

        client = MagicMock()
        db = MagicMock()
        db.execute_query.return_value = [{"s3_key": "t1/registered.png"}]

        svc = _Svc(db)
        with (
            patch(f"{MOD}._mas_boto3", return_value=_boto3_with(client)),
            patch(f"{MOD}._maslog"),
        ):
            out = svc.delete_unregistered_objects(
                "t1",
                [
                    "t1/registered.png",  # registered → skipped
                    "other/x.png",  # non-tenant → skipped
                    "t1/a.png",  # shared bucket → deleted
                    "t1/landing-pages/p.html",  # pages bucket → deleted
                ],
                "admin@example.com",
            )

        assert out == {"success": True, "deleted": 2, "skipped": 2}
        routed = {
            call.kwargs["Key"]: call.kwargs["Bucket"]
            for call in client.delete_object.call_args_list
        }
        assert routed == {"t1/a.png": "shared-b", "t1/landing-pages/p.html": "pages-b"}

    def test_client_error_during_delete_is_skipped(self, monkeypatch):
        """A failed delete_object counts as skipped, not an error."""
        monkeypatch.setenv("S3_SHARED_BUCKET", "shared-b")
        monkeypatch.delenv("LANDING_PAGES_BUCKET", raising=False)

        client = MagicMock()
        client.delete_object.side_effect = _client_error("DeleteObject")
        db = MagicMock()
        db.execute_query.return_value = []

        svc = _Svc(db)
        with (
            patch(f"{MOD}._mas_boto3", return_value=_boto3_with(client)),
            patch(f"{MOD}._maslog"),
        ):
            out = svc.delete_unregistered_objects("t1", ["t1/a.png"], "op@example.com")

        assert out == {"success": True, "deleted": 0, "skipped": 1}

    def test_unresolvable_bucket_is_skipped_without_calling_s3(self, monkeypatch):
        """When neither bucket env var is set, the key is skipped and S3 is never called."""
        monkeypatch.delenv("S3_SHARED_BUCKET", raising=False)
        monkeypatch.delenv("LANDING_PAGES_BUCKET", raising=False)

        client = MagicMock()
        db = MagicMock()
        db.execute_query.return_value = []

        svc = _Svc(db)
        with (
            patch(f"{MOD}._mas_boto3", return_value=_boto3_with(client)),
            patch(f"{MOD}._maslog"),
        ):
            out = svc.delete_unregistered_objects("t1", ["t1/a.png"], "op@example.com")

        assert out == {"success": True, "deleted": 0, "skipped": 1}
        client.delete_object.assert_not_called()

    def test_empty_key_list_skips_registry_lookup(self, monkeypatch):
        """No keys → no registry query and an all-zero result."""
        monkeypatch.setenv("S3_SHARED_BUCKET", "shared-b")

        client = MagicMock()
        db = MagicMock()

        svc = _Svc(db)
        with (
            patch(f"{MOD}._mas_boto3", return_value=_boto3_with(client)),
            patch(f"{MOD}._maslog"),
        ):
            out = svc.delete_unregistered_objects("t1", [], "op@example.com")

        assert out == {"success": True, "deleted": 0, "skipped": 0}
        db.execute_query.assert_not_called()
