"""spec 50 - memberships — unit tests for the ``config#membership_fees`` WRITE path (Task 2.3).

Covers the fees write via :class:`ConfigWriteService` (the per-id validator + whole-object
``put_config``, mirroring ``scope``/``mail``): valid body → reader-shaped ``{currency, rounding,
fees}`` with ``Decimal`` money + defaults; ``counts_as_member`` dropped; overlap/gap periods rejected;
negative/non-numeric money rejected; both ``_WRITABLE_CONFIG_IDS`` allowlists include
``membership_fees``; and a real write→read round-trip. No live AWS (in-memory table + fake repo).
"""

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

from services import projection_schema as schema

from sam.members.domain.config_write_service import (
    ConfigWriteService,
    ConfigWriteValidationError,
)
from sam.members.handler._dispatch_services_shared import (
    _WRITABLE_CONFIG_IDS as HANDLER_WRITABLE_CONFIG_IDS,
)
from sam.members.repository.projection_config_reader import MembersProjectionReader
from sam.members.repository.projection_config_write_repository import (
    _WRITABLE_CONFIG_IDS as REPO_WRITABLE_CONFIG_IDS,
)
from sam.members.repository.projection_config_write_repository import (
    MembersConfigWriteRepository,
)

FEES = schema.CONFIG_ID_MEMBERSHIP_FEES
TENANT = "h-dcn"


class RecordingRepo:
    """A fake write repository that records ``put_config`` calls (no storage)."""

    def __init__(self):
        self.calls = []

    def put_config(self, tenant_id, config_id, attributes, version):
        self.calls.append((tenant_id, config_id, attributes, version))
        return {"success": True}


class FakeTable:
    def __init__(self):
        self.store: dict[tuple, dict] = {}

    def put(self, item: dict) -> None:
        self.store[(item[schema.PARTITION_KEY_ATTR], item[schema.SORT_KEY_ATTR])] = (
            dict(item)
        )

    def put_item(self, Item: dict) -> dict:
        self.put(Item)
        return {}

    def query(self, KeyConditionExpression=None):
        tenant = KeyConditionExpression.get_expression()["values"][1]
        return {"Items": [dict(v) for k, v in self.store.items() if k[0] == tenant]}


def _period(
    period="2026", fee="77.90", start="2026-01-01", end="2026-12-31", split="monthly"
):
    return {
        "period": period,
        "fee_per_period": fee,
        "start_date": start,
        "end_date": end,
        "split_type": split,
    }


def _body(**overrides):
    body = {
        "fees": {
            "gewoon_lid": {"registration_fee": "12.00", "periods": [_period()]},
        }
    }
    body.update(overrides)
    return body


def _service(repo=None):
    return ConfigWriteService(
        repository=repo or RecordingRepo(), version_fn=lambda: "v1"
    )


class TestFeesWriteValidation:
    def test_happy_path_shapes_decimals_and_defaults(self):
        repo = RecordingRepo()
        out = _service(repo).put_config(TENANT, FEES, _body())
        assert out["success"] is True and out["configId"] == FEES
        (_tenant, config_id, attributes, _version) = repo.calls[0]
        assert config_id == FEES
        assert attributes["currency"] == "EUR"  # default
        assert attributes["rounding"] == "HALF_UP"  # default
        entry = attributes["fees"]["gewoon_lid"]
        assert entry["registration_fee"] == Decimal("12.00")
        assert isinstance(entry["registration_fee"], Decimal)
        p = entry["periods"][0]
        assert p["fee_per_period"] == Decimal("77.90")
        assert p["start_date"] == "2026-01-01" and p["end_date"] == "2026-12-31"

    def test_counts_as_member_is_dropped(self):
        repo = RecordingRepo()
        fees = {
            "gewoon_lid": {
                "counts_as_member": True,
                "registration_fee": "0.00",
                "periods": [],
            }
        }
        _service(repo).put_config(TENANT, FEES, {"fees": fees})
        assert "counts_as_member" not in repo.calls[0][2]["fees"]["gewoon_lid"]

    def test_registration_fee_defaults_to_zero_when_absent(self):
        repo = RecordingRepo()
        _service(repo).put_config(TENANT, FEES, {"fees": {"contact": {"periods": []}}})
        assert repo.calls[0][2]["fees"]["contact"]["registration_fee"] == Decimal(
            "0.00"
        )

    def test_overlapping_periods_rejected(self):
        repo = RecordingRepo()
        periods = [
            _period(start="2026-01-01", end="2026-06-30"),
            _period("2026b", start="2026-06-15", end="2026-12-31"),
        ]
        with pytest.raises(ConfigWriteValidationError):
            _service(repo).put_config(
                TENANT, FEES, {"fees": {"gewoon_lid": {"periods": periods}}}
            )
        assert repo.calls == []  # nothing written on rejection

    def test_gapping_periods_rejected(self):
        repo = RecordingRepo()
        periods = [
            _period(start="2026-01-01", end="2026-06-30"),
            _period(
                "2026b", start="2026-07-02", end="2026-12-31"
            ),  # gap: expected 07-01
        ]
        with pytest.raises(ConfigWriteValidationError):
            _service(repo).put_config(
                TENANT, FEES, {"fees": {"gewoon_lid": {"periods": periods}}}
            )
        assert repo.calls == []

    def test_contiguous_periods_across_years_accepted(self):
        repo = RecordingRepo()
        periods = [
            _period("2026", start="2026-01-01", end="2026-12-31"),
            _period("2027", start="2027-01-01", end="2027-12-31"),
        ]
        _service(repo).put_config(
            TENANT, FEES, {"fees": {"gewoon_lid": {"periods": periods}}}
        )
        assert len(repo.calls[0][2]["fees"]["gewoon_lid"]["periods"]) == 2

    def test_negative_money_rejected(self):
        repo = RecordingRepo()
        with pytest.raises(ConfigWriteValidationError):
            _service(repo).put_config(
                TENANT,
                FEES,
                {"fees": {"gewoon_lid": {"registration_fee": "-1.00", "periods": []}}},
            )
        assert repo.calls == []

    def test_non_numeric_money_rejected(self):
        repo = RecordingRepo()
        with pytest.raises(ConfigWriteValidationError):
            _service(repo).put_config(
                TENANT,
                FEES,
                {"fees": {"gewoon_lid": {"registration_fee": "lots", "periods": []}}},
            )
        assert repo.calls == []

    def test_bad_split_type_rejected(self):
        repo = RecordingRepo()
        with pytest.raises(ConfigWriteValidationError):
            _service(repo).put_config(
                TENANT,
                FEES,
                {"fees": {"gewoon_lid": {"periods": [_period(split="weekly")]}}},
            )


class TestAllowlistsAndRoundTrip:
    def test_both_allowlists_include_membership_fees(self):
        assert FEES in HANDLER_WRITABLE_CONFIG_IDS
        assert FEES in REPO_WRITABLE_CONFIG_IDS

    def test_write_repo_accepts_membership_fees(self):
        table = FakeTable()
        item = MembersConfigWriteRepository(
            table=table, version_fn=lambda: "v1"
        ).put_config(
            tenant_id=TENANT,
            config_id=FEES,
            attributes={"currency": "EUR", "rounding": "HALF_UP", "fees": {}},
            version="v1",
        )
        assert item[schema.SORT_KEY_ATTR] == schema.build_sort_key(
            schema.RECORD_TYPE_CONFIG, FEES
        )

    def test_write_then_read_round_trip(self):
        table = FakeTable()
        repo = MembersConfigWriteRepository(table=table, version_fn=lambda: "v1")
        service = ConfigWriteService(repository=repo, version_fn=lambda: "v1")
        service.put_config(TENANT, FEES, _body())
        out = MembersProjectionReader(table=table).get_membership_fees(TENANT)
        assert out["currency"] == "EUR"
        assert out["rounding"] == "HALF_UP"
        assert out["version"] == "v1"
        assert out["fees"]["gewoon_lid"]["periods"][0]["fee_per_period"] == Decimal(
            "77.90"
        )
