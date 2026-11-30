"""spec 50 - memberships — unit tests for the ``config#membership_fees`` reader (Task 1.3).

Covers :meth:`MembersProjectionReader.get_membership_fees`
(:mod:`sam.members.repository._membership_fees_reader`):

- a present row → the resolved ``{currency, rounding, fees{}, version}`` view;
- a missing row → ``{}`` (empty-is-valid, R2.8);
- a malformed ``fees`` attribute → ``{}`` (never raises);
- physical keys do NOT cross the boundary (steering 39);
- money is preserved verbatim (``Decimal`` not coerced to float);
- one ``Query`` per tenant partition (per-invocation cache);
- a different tenant never answers from another's partition.

DynamoDB is faked with the same in-memory ``FakeTable`` used by
``test_members_projection_reader.py`` (no live AWS).
"""

import os
import sys
from decimal import Decimal

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

# backend/src on sys.path so `services.projection_schema` resolves.
_BACKEND_SRC = os.path.join(_REPO_ROOT, "backend", "src")
if _BACKEND_SRC not in sys.path:
    sys.path.insert(0, _BACKEND_SRC)

from services import projection_schema as schema

from sam.members.repository.projection_config_reader import MembersProjectionReader


class FakeTable:
    """In-memory stand-in for a boto3 DynamoDB Table (query side only)."""

    def __init__(self):
        self.store: dict[tuple, dict] = {}
        self.query_counts: dict[str, int] = {}

    def put(self, item: dict) -> None:
        self.store[(item[schema.PARTITION_KEY_ATTR], item[schema.SORT_KEY_ATTR])] = (
            dict(item)
        )

    def query(self, KeyConditionExpression=None):
        tenant_id = _tenant_from_condition(KeyConditionExpression)
        self.query_counts[tenant_id] = self.query_counts.get(tenant_id, 0) + 1
        items = [dict(v) for k, v in self.store.items() if k[0] == tenant_id]
        return {"Items": items}


def _tenant_from_condition(condition):
    return condition.get_expression()["values"][1]


TENANT = "h-dcn"
FEES_SK = schema.build_sort_key(
    schema.RECORD_TYPE_CONFIG, schema.CONFIG_ID_MEMBERSHIP_FEES
)


def _row(**attrs) -> dict:
    return {schema.PARTITION_KEY_ATTR: TENANT, schema.SORT_KEY_ATTR: FEES_SK, **attrs}


def _reader(table) -> MembersProjectionReader:
    return MembersProjectionReader(table=table)


class TestGetMembershipFees:
    def test_present_row_returns_resolved_view(self):
        table = FakeTable()
        table.put(
            _row(
                currency="EUR",
                rounding="HALF_UP",
                version=3,
                fees={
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
                    }
                },
            )
        )
        out = _reader(table).get_membership_fees(TENANT)
        assert out["currency"] == "EUR"
        assert out["rounding"] == "HALF_UP"
        assert out["version"] == 3
        assert out["fees"]["gewoon_lid"]["periods"][0]["fee_per_period"] == Decimal(
            "77.90"
        )

    def test_missing_row_is_empty(self):
        table = FakeTable()
        assert _reader(table).get_membership_fees(TENANT) == {}

    def test_malformed_fees_is_empty(self):
        table = FakeTable()
        table.put(_row(currency="EUR", fees="not-a-map"))
        out = _reader(table).get_membership_fees(TENANT)
        assert out["fees"] == {}

    def test_physical_keys_do_not_cross_the_boundary(self):
        table = FakeTable()
        table.put(_row(currency="EUR", rounding="HALF_UP", version=1, fees={}))
        out = _reader(table).get_membership_fees(TENANT)
        assert set(out) == {"currency", "rounding", "fees", "version"}
        assert "tenant_id" not in out and "sk" not in out and "entity_type" not in out

    def test_money_is_not_coerced_to_float(self):
        table = FakeTable()
        table.put(
            _row(
                currency="EUR",
                rounding="HALF_UP",
                version=1,
                fees={"sponsor": {"registration_fee": Decimal("0.00"), "periods": []}},
            )
        )
        out = _reader(table).get_membership_fees(TENANT)
        assert isinstance(out["fees"]["sponsor"]["registration_fee"], Decimal)

    def test_one_query_per_partition(self):
        table = FakeTable()
        table.put(_row(currency="EUR", rounding="HALF_UP", version=1, fees={}))
        reader = _reader(table)
        reader.get_membership_fees(TENANT)
        reader.get_membership_fees(TENANT)
        assert table.query_counts[TENANT] == 1

    def test_other_tenant_not_read(self):
        table = FakeTable()
        table.put(_row(currency="EUR", rounding="HALF_UP", version=1, fees={}))
        assert _reader(table).get_membership_fees("other-org") == {}
