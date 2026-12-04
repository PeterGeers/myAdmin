"""Tests for the four extracted repository support modules (code-quality 2026-12-03 task 20).

``projection_change_op_contracts`` (the Change-Op vocabulary + caller-safe errors),
``projection_change_op_paths`` (the overlap guard + truncation-bucket projections),
``mail_send_queue`` (the SQS enqueue adapter) and ``template_body_store`` (the S3 body store)
were split out of the write repository / mail worker and had no test naming them. The contract
worth pinning is the caller-safe rejection (overlap + truncation scoring), the fail-fast env
resolution, and the not-found mapping (a missing body is `None`, not a crash).
"""

import io
import json
import os
import sys
from typing import ClassVar

import pytest

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_BACKEND_SRC = os.path.join(_REPO_ROOT, "backend", "src")
if _BACKEND_SRC not in sys.path:
    sys.path.insert(0, _BACKEND_SRC)

from services.dynamodb_client import DynamoDBConfigError

from sam.members.repository.mail_send_queue import (
    MAIL_SEND_QUEUE_URL_ENV_VAR,
    SqsMailSendQueue,
    resolve_mail_send_queue_url,
)
from sam.members.repository.projection_change_op_contracts import (
    REMOVE,
    SET,
    ChangeOpError,
    StaleVersionError,
    TruncationTripwireError,
)
from sam.members.repository.projection_change_op_paths import (
    bucket_entry_count,
    project_bucket,
    reject_overlapping_paths,
)
from sam.members.repository.template_body_store import (
    SHARED_BUCKET_ENV_VAR,
    S3TemplateBodyStore,
    resolve_shared_bucket_name,
)

pytestmark = pytest.mark.unit


class TestContracts:
    def test_verbs_are_the_two_change_op_actions(self):
        assert (SET, REMOVE) == ("SET", "REMOVE")

    def test_error_taxonomy(self):
        # A malformed op set is caller-safe (ValueError); a lost race / tripwire is server-side.
        assert issubclass(ChangeOpError, ValueError)
        assert issubclass(StaleVersionError, RuntimeError)
        assert issubclass(TruncationTripwireError, RuntimeError)


class TestOverlapGuard:
    def test_disjoint_paths_pass(self):
        reject_overlapping_paths(
            [("fields", "a"), ("fields", "b"), ("overrides", "x.y")]
        )
        reject_overlapping_paths([])
        reject_overlapping_paths([("fields", "a", "label")])

    def test_identical_paths_are_rejected(self):
        with pytest.raises(ChangeOpError, match="overlap"):
            reject_overlapping_paths([("fields", "a"), ("fields", "a")])

    def test_prefix_paths_are_rejected(self):
        with pytest.raises(ChangeOpError, match="overlap"):
            reject_overlapping_paths([("overrides", "x"), ("overrides", "x", "label")])

    def test_the_message_names_both_paths(self):
        with pytest.raises(ChangeOpError) as excinfo:
            reject_overlapping_paths([("fields", "k"), ("fields", "k", "label")])
        message = str(excinfo.value)
        assert "['fields', 'k']" in message and "['fields', 'k', 'label']" in message


class TestBucketProjection:
    STORED: ClassVar[dict] = {
        "functional_groups": {"personal": {}, "address": {}},
        "fields": {"a": {}, "b": {}},
        "overrides": {"personal.x": {}},
    }

    def test_entry_count_sums_the_parent_maps(self):
        assert bucket_entry_count(self.STORED, ("functional_groups",)) == 2
        assert bucket_entry_count(self.STORED, ("fields", "overrides")) == 3

    def test_missing_or_non_map_parent_counts_zero(self):
        assert bucket_entry_count({}, ("fields",)) == 0
        assert bucket_entry_count({"fields": ["not", "a", "map"]}, ("fields",)) == 0

    def test_set_of_a_new_entry_grows_the_bucket(self):
        normalized = [{"action": SET, "path": ("fields", "new"), "value": {}}]
        projected, deletes = project_bucket(self.STORED, ("fields",), normalized)
        assert (projected, deletes) == (3, 0)

    def test_set_of_an_existing_entry_replaces_in_place(self):
        normalized = [{"action": SET, "path": ("fields", "a"), "value": {}}]
        assert project_bucket(self.STORED, ("fields",), normalized) == (2, 0)

    def test_remove_of_a_whole_entry_is_counted_as_an_explicit_delete(self):
        normalized = [{"action": REMOVE, "path": ("fields", "a")}]
        assert project_bucket(self.STORED, ("fields",), normalized) == (1, 1)

    def test_attribute_and_foreign_bucket_ops_do_not_change_the_count(self):
        normalized = [
            {"action": SET, "path": ("fields", "a", "label"), "value": "X"},
            {"action": REMOVE, "path": ("functional_groups", "personal")},
        ]
        assert project_bucket(self.STORED, ("fields",), normalized) == (2, 0)

    def test_whole_parent_replace_is_scored_by_the_new_map_size(self):
        # The silent-truncation vector: a partial whole-map payload would shrink the bucket.
        normalized = [{"action": SET, "path": ("fields",), "value": {"only": {}}}]
        assert project_bucket(self.STORED, ("fields",), normalized) == (1, 0)

    def test_whole_parent_remove_empties_the_bucket(self):
        normalized = [{"action": REMOVE, "path": ("fields",)}]
        assert project_bucket(self.STORED, ("fields",), normalized) == (0, 0)


class TestMailSendQueue:
    def test_env_resolution_fails_fast_when_unset(self, monkeypatch):
        monkeypatch.delenv(MAIL_SEND_QUEUE_URL_ENV_VAR, raising=False)
        with pytest.raises(DynamoDBConfigError):
            resolve_mail_send_queue_url()

    def test_env_resolution_returns_the_configured_url(self, monkeypatch):
        monkeypatch.setenv(MAIL_SEND_QUEUE_URL_ENV_VAR, "https://sqs.example/q")
        assert resolve_mail_send_queue_url() == "https://sqs.example/q"

    def test_enqueue_serialises_the_job_and_returns_the_message_id(self):
        class FakeSqs:
            def __init__(self):
                self.sent = []

            def send_message(self, **kwargs):
                self.sent.append(kwargs)
                return {"MessageId": "msg-1"}

        client = FakeSqs()
        queue = SqsMailSendQueue(client=client, queue_url="https://sqs.example/q")

        assert queue.enqueue({"job_id": "j1", "attempts": 1}) == "msg-1"
        assert client.sent[0]["QueueUrl"] == "https://sqs.example/q"
        assert json.loads(client.sent[0]["MessageBody"]) == {
            "job_id": "j1",
            "attempts": 1,
        }

    def test_non_mapping_job_fails_loud_instead_of_sending_nothing(self):
        queue = SqsMailSendQueue(client=object(), queue_url="https://sqs.example/q")
        with pytest.raises(TypeError):
            queue.enqueue(["not-a-mapping"])  # type: ignore[arg-type]

    def test_enqueue_many_sends_one_message_per_job_in_order(self):
        class FakeSqs:
            def __init__(self):
                self.sent = []

            def send_message(self, **kwargs):
                self.sent.append(kwargs)
                return {"MessageId": f"msg-{len(self.sent)}"}

        client = FakeSqs()
        queue = SqsMailSendQueue(client=client, queue_url="q")
        ids = queue.enqueue_many([{"job_id": "a"}, {"job_id": "b"}])

        assert ids == ["msg-1", "msg-2"]
        assert [json.loads(m["MessageBody"])["job_id"] for m in client.sent] == [
            "a",
            "b",
        ]


class FakeClientError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code}}


class FakeS3:
    def __init__(self):
        self.objects = {}
        self.deleted = []

    def put_object(self, **kwargs):
        self.objects[kwargs["Key"]] = kwargs["Body"]
        self.last_put = kwargs

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise FakeClientError("NoSuchKey")
        return {"Body": io.BytesIO(self.objects[Key])}

    def delete_object(self, **kwargs):
        self.deleted.append(kwargs["Key"])
        self.objects.pop(kwargs["Key"], None)


class TestTemplateBodyStore:
    def test_env_resolution_fails_fast_when_unset(self, monkeypatch):
        monkeypatch.delenv(SHARED_BUCKET_ENV_VAR, raising=False)
        with pytest.raises(DynamoDBConfigError):
            resolve_shared_bucket_name()

    def test_put_then_get_round_trips_utf8_html(self):
        s3 = FakeS3()
        store = S3TemplateBodyStore(client=s3, bucket="shared")

        store.put_body("t-1/templates/mail.html", "<p>€ café</p>")

        assert s3.last_put["ContentType"] == "text/html; charset=utf-8"
        assert s3.last_put["Bucket"] == "shared"
        assert store.get_body("t-1/templates/mail.html") == "<p>€ café</p>"

    def test_empty_key_is_rejected_on_write_and_is_a_no_op_on_read_delete(self):
        store = S3TemplateBodyStore(client=FakeS3(), bucket="shared")
        with pytest.raises(ValueError):
            store.put_body("", "<p>x</p>")
        assert store.get_body("") is None
        store.delete_body("")  # no-op, no client call

    def test_missing_body_maps_to_none_not_an_error(self):
        store = S3TemplateBodyStore(client=FakeS3(), bucket="shared")
        assert store.get_body("absent.html") is None

    def test_a_real_s3_failure_propagates(self):
        class BrokenS3(FakeS3):
            def get_object(self, Bucket, Key):
                raise FakeClientError("AccessDenied")

        store = S3TemplateBodyStore(client=BrokenS3(), bucket="shared")
        with pytest.raises(FakeClientError):
            store.get_body("any.html")

    def test_delete_is_idempotent(self):
        s3 = FakeS3()
        store = S3TemplateBodyStore(client=s3, bucket="shared")
        store.delete_body("t-1/x.html")
        store.delete_body("t-1/x.html")
        assert s3.deleted == ["t-1/x.html", "t-1/x.html"]
