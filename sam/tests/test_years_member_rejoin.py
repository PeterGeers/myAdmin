"""Years-member rejoin support — write-path tests (R5, R10.3).

`membership.previous_years` is ordinary admin-entered membership data: the standard member CRUD
persists it (create + update) with no transition logic. These tests pin the write/read round-trip,
the optional/default-0 behavior, validation atomicity, and change-at-any-time with a fake repo and
an overlay that only supplies the `membership_type` option the create spine needs.
"""

from __future__ import annotations

import copy
import os
import sys
from datetime import date

import pytest

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from sam.members.domain.error_codes import (
    VALIDATION_MUST_BE_A_STRING,
    VALIDATION_MUST_BE_NON_NEGATIVE_INTEGER,
)
from sam.members.domain.field_resolver import (
    FixedFieldOverride,
    StaticOverlayProvider,
    TenantOverlay,
)
from sam.members.domain.fixed_fields import EnumOption
from sam.members.domain.membership_service import (
    MembershipService,
    MemberValidationError,
)

TENANT = "h-dcn"
ALL = {"region": ["*"]}
_MID = "m1"


class _FakeRepo:
    """In-memory member store for the create/update/read round-trip."""

    def __init__(self):
        self.members: dict[tuple[str, str], dict] = {}
        self.get_calls = 0
        self.list_calls = 0

    def get_member(self, tenant_id, member_id):
        self.get_calls += 1
        record = self.members.get((tenant_id, member_id))
        return copy.deepcopy(record) if record is not None else None

    def save_member(self, tenant_id, record):
        if not record.get("member_id"):
            raise ValueError("member must carry a non-empty 'member_id'")
        self.members[(tenant_id, record["member_id"])] = copy.deepcopy(record)
        return copy.deepcopy(record)

    def list_members(self, tenant_id, filters=None):
        self.list_calls += 1
        return [
            copy.deepcopy(record)
            for (tenant, _mid), record in self.members.items()
            if tenant == tenant_id
        ]


def _overlay() -> TenantOverlay:
    # The create spine's membership_type reference check reads the FIELD's resolved options.
    return TenantOverlay(
        overrides={
            "membership.membership_type": FixedFieldOverride(
                options=(
                    EnumOption(
                        value="gewoon",
                        label={"nl": "Gewoon", "en": "Regular"},
                        allowed=True,
                        order=10,
                    ),
                )
            )
        }
    )


@pytest.fixture()
def service() -> MembershipService:
    return MembershipService(
        _FakeRepo(),
        overlay_provider=StaticOverlayProvider({TENANT: _overlay()}),
    )


def _member(member_id=_MID, **membership) -> dict:
    return {
        "tenant_id": TENANT,
        "member_id": member_id,
        "personal": {"last_name": "Jansen"},
        "membership": {
            "status": "left",
            "membership_type": "gewoon",
            "joined_date": "2020-01-01",
            **membership,
        },
    }


def _create_body(**membership) -> dict:
    return {
        "personal": {"last_name": "Jansen"},
        "membership": {
            "status": "active",
            "membership_type": "gewoon",
            "joined_date": "2020-01-01",
            **membership,
        },
    }


def _current_years(joined="2020-01-01") -> int:
    # Match the derivation's local-date reference (production uses `date.today()`).
    return date.today().year - int(joined[:4])


def _seed(service: MembershipService, record: dict | None = None) -> dict:
    record = copy.deepcopy(record or _member())
    service._repo.members[(TENANT, record["member_id"])] = record
    return record


# ── create / update persistence ───────────────────────────────────────────────────────


def test_create_persists_previous_years_and_derives_total(service):
    created = service.create_member(TENANT, _create_body(previous_years="6"), ALL)
    assert created["membership"]["previous_years"] == "6"
    read = service.get_member(TENANT, created["member_id"], ALL)
    assert read["membership"]["years_member"] == 6 + _current_years()


def test_create_without_previous_years_defaults_to_current_tenure(service):
    created = service.create_member(TENANT, _create_body(), ALL)
    assert "previous_years" not in created["membership"]
    read = service.get_member(TENANT, created["member_id"], ALL)
    assert read["membership"]["years_member"] == _current_years()


def test_update_persists_previous_years_and_read_derives_total(service):
    _seed(service)
    updated = service.update_member(
        TENANT,
        _MID,
        {
            "membership": {
                "status": "active",
                "joined_date": "2020-01-01",
                "previous_years": "6",
            }
        },
        ALL,
    )
    assert updated["membership"]["previous_years"] == "6"
    read = service.get_member(TENANT, _MID, ALL)
    assert read["membership"]["years_member"] == 6 + _current_years()


def test_second_update_replaces_the_value(service):
    _seed(service)
    service.update_member(TENANT, _MID, {"membership": {"previous_years": "6"}}, ALL)
    service.update_member(TENANT, _MID, {"membership": {"previous_years": "9"}}, ALL)
    read = service.get_member(TENANT, _MID, ALL)
    assert read["membership"]["previous_years"] == "9"
    assert read["membership"]["years_member"] == 9 + _current_years()


def test_admin_can_change_it_independent_of_status_or_join_date(service):
    # A plain field edit: status stays `left`, joined_date untouched — the value still changes.
    _seed(service)
    updated = service.update_member(
        TENANT, _MID, {"membership": {"previous_years": "5"}}, ALL
    )
    assert updated["membership"]["status"] == "left"
    assert updated["membership"]["joined_date"] == "2020-01-01"
    assert updated["membership"]["previous_years"] == "5"


def test_update_without_previous_years_is_allowed_and_reads_as_zero(service):
    # No rejoin guard: absent stays absent → derivation treats it as 0.
    _seed(service)
    service.update_member(
        TENANT,
        _MID,
        {"membership": {"status": "active", "joined_date": "2024-01-01"}},
        ALL,
    )
    read = service.get_member(TENANT, _MID, ALL)
    assert "previous_years" not in read["membership"]
    assert read["membership"]["years_member"] == _current_years("2024-01-01")


# ── validation / atomicity ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "bad,code",
    [
        ("-1", VALIDATION_MUST_BE_NON_NEGATIVE_INTEGER),
        ("1.5", VALIDATION_MUST_BE_NON_NEGATIVE_INTEGER),
        ("abc", VALIDATION_MUST_BE_NON_NEGATIVE_INTEGER),
        (7, VALIDATION_MUST_BE_A_STRING),
    ],
)
def test_invalid_previous_years_rejected_atomically(service, bad, code):
    _seed(service)
    before = copy.deepcopy(service._repo.members[(TENANT, _MID)])
    with pytest.raises(MemberValidationError) as exc:
        service.update_member(
            TENANT, _MID, {"membership": {"previous_years": bad}}, ALL
        )
    assert exc.value.errors["membership.previous_years"].code == code
    # Nothing persisted: the store still holds the exact seeded record.
    assert service._repo.members[(TENANT, _MID)] == before


# ── read path ────────────────────────────────────────────────────────────────────────


def test_list_members_enriches_tenure_without_extra_reads(service):
    seeded = [
        _member("m1", previous_years="4"),
        _member("m2", previous_years="0"),
        _member("m3", previous_years="2", joined_date="2015-01-01"),
    ]
    for record in seeded:
        service._repo.members[(TENANT, record["member_id"])] = copy.deepcopy(record)

    rows = {r["member_id"]: r for r in service.list_members(TENANT, ALL)}
    assert rows["m1"]["membership"]["years_member"] == 4 + _current_years()
    assert rows["m2"]["membership"]["years_member"] == _current_years()
    assert rows["m3"]["membership"]["years_member"] == 2 + _current_years("2015-01-01")
    # ONE list read; enrichment adds zero further repository calls.
    assert service._repo.list_calls == 1
    assert service._repo.get_calls == 0


def test_get_member_derives_previous_plus_current(service):
    _seed(service, _member(previous_years="6"))
    read = service.get_member(TENANT, _MID, ALL)
    assert read["membership"]["years_member"] == 6 + _current_years()
    assert service._repo.get_calls == 1


def test_get_member_omits_years_member_when_joined_date_is_invalid(service):
    service._repo.members[(TENANT, _MID)] = copy.deepcopy(
        _member(joined_date="not-a-date")
    )
    read = service.get_member(TENANT, _MID, ALL)
    assert "years_member" not in read["membership"]
    assert service._repo.get_calls == 1  # only the member fetch, no extra read
