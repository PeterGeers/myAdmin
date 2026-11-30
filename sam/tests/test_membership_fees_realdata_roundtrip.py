"""spec 50 - memberships — REAL-DATA round-trip: fee catalog + vocabulary in one partition (Task 9.2).

Uses the ACTUAL stored h-dcn ``config#fields`` overlay (committed fixture
``sam/tests/fixtures/hdcn_config_fields_overlay.json`` — the real row, NOT a hand-built one) for the
vocabulary, plus a realistic ``config#membership_fees`` catalog (the design's h-dcn money), over the
REAL ``MembersConfigWriteRepository`` + ``MembersProjectionReader`` + an in-memory table.

Pins the steering-39 "trust runs, not inference" contract: a written fee catalog reads back
UNCHANGED (Decimal money, periods); writing it does NOT disturb the REAL ``config#fields`` row; and
one partition Query serves BOTH (per-invocation cache).
"""

import json
import os
import sys
from decimal import Decimal

import pytest

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_BACKEND_SRC = os.path.join(_REPO_ROOT, "backend", "src")
if _BACKEND_SRC not in sys.path:
    sys.path.insert(0, _BACKEND_SRC)

from services import projection_schema as schema  # noqa: E402

from sam.members.repository.projection_config_reader import (  # noqa: E402
    MembersProjectionReader,
)
from sam.members.repository.projection_config_write_repository import (  # noqa: E402
    MembersConfigWriteRepository,
)

_FIXTURE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "fixtures",
    "hdcn_config_fields_overlay.json",
)


def _load_real_overlay() -> dict:
    with open(_FIXTURE, encoding="utf-8") as f:
        return json.load(f)


class FakeTable:
    def __init__(self):
        self.store: dict[tuple, dict] = {}
        self.query_counts: dict[str, int] = {}

    def put(self, item: dict) -> None:
        self.store[(item[schema.PARTITION_KEY_ATTR], item[schema.SORT_KEY_ATTR])] = (
            dict(item)
        )

    def put_item(self, Item: dict) -> dict:
        self.put(Item)
        return {}

    def query(self, KeyConditionExpression=None):
        tenant = KeyConditionExpression.get_expression()["values"][1]
        self.query_counts[tenant] = self.query_counts.get(tenant, 0) + 1
        return {"Items": [dict(v) for k, v in self.store.items() if k[0] == tenant]}


#: A realistic h-dcn fee catalog (the design's money), keyed by the real type codes.
_REAL_FEES = {
    "currency": "EUR",
    "rounding": "HALF_UP",
    "fees": {
        "gewoon_lid": {
            "registration_fee": Decimal("12.00"),
            "periods": [
                {
                    "period": "2026",
                    "fee_per_period": Decimal("77.90"),
                    "start_date": "2026-01-01",
                    "end_date": "2026-12-31",
                    "split_type": "monthly",
                }
            ],
        },
        "gezins_lid": {
            "registration_fee": Decimal("12.00"),
            "periods": [
                {
                    "period": "2026",
                    "fee_per_period": Decimal("23.10"),
                    "start_date": "2026-01-01",
                    "end_date": "2026-12-31",
                    "split_type": "monthly",
                }
            ],
        },
        "erelid": {
            "registration_fee": Decimal("0.00"),
            "periods": [
                {
                    "period": "2026",
                    "fee_per_period": Decimal("0.00"),
                    "start_date": "2026-01-01",
                    "end_date": "2026-12-31",
                    "split_type": "none",
                }
            ],
        },
    },
}


def _seed_real_fields_row(table: FakeTable) -> str:
    overlay = _load_real_overlay()
    tenant = overlay["tenant_id"]
    table.put(
        {
            schema.PARTITION_KEY_ATTR: tenant,
            schema.SORT_KEY_ATTR: schema.build_sort_key(
                schema.RECORD_TYPE_CONFIG, "fields"
            ),
            "fields": overlay["fields"],
            "overrides": overlay["overrides"],
            "functional_groups": overlay["functional_groups"],
            schema.VERSION_ATTR: 1,
        }
    )
    return tenant


def _write_fees(table: FakeTable, tenant: str) -> None:
    MembersConfigWriteRepository(table=table, version_fn=lambda: "v-fee").put_config(
        tenant_id=tenant,
        config_id="membership_fees",
        attributes=_REAL_FEES,
        version="v-fee",
    )


@pytest.mark.unit
class TestRealDataRoundTrip:
    def test_fee_catalog_round_trips_unchanged(self):
        table = FakeTable()
        tenant = _seed_real_fields_row(table)
        _write_fees(table, tenant)
        fees = MembersProjectionReader(table=table).get_membership_fees(tenant)
        assert fees["currency"] == "EUR" and fees["rounding"] == "HALF_UP"
        gewoon = fees["fees"]["gewoon_lid"]
        assert gewoon["registration_fee"] == Decimal("12.00")
        period = gewoon["periods"][0]
        assert period["fee_per_period"] == Decimal("77.90")
        assert period["split_type"] == "monthly"
        assert fees["fees"]["erelid"]["periods"][0]["split_type"] == "none"

    def test_write_fees_does_not_disturb_the_real_fields_row(self):
        table = FakeTable()
        tenant = _seed_real_fields_row(table)
        overlay = _load_real_overlay()
        _write_fees(table, tenant)
        row = table.store[
            (tenant, schema.build_sort_key(schema.RECORD_TYPE_CONFIG, "fields"))
        ]
        assert row["overrides"] == overlay["overrides"]
        assert row["fields"] == overlay["fields"]

    def test_one_partition_query_serves_vocabulary_and_fees(self):
        table = FakeTable()
        tenant = _seed_real_fields_row(table)
        _write_fees(table, tenant)
        reader = MembersProjectionReader(table=table)
        reader.get_overlay(tenant)  # vocabulary read (the real config#fields row)
        fees = reader.get_membership_fees(tenant)  # fees — SAME cached partition
        assert fees.get("fees")
        assert table.query_counts[tenant] == 1  # one partition Query for both rows
