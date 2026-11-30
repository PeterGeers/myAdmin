"""spec 50 - memberships — R1/R3 + R8.7 regression (Task 7).

VERIFICATION only (no rebuild): the vocabulary (R1) and the type-code reference check (R3) are LIVE
from 03b. These pin the SPEC's claims so a future change cannot silently regress them:

- the vocabulary lives on the ``membership_type`` FIELD's inline ``options`` (NOT a
  ``membershiptype#`` catalog) — asserted by a repo that RAISES if any catalog method is touched;
- an unknown value → 422 ``errors.membershiptype.unknownReference``;
- a retired (``allowed:false``) value → 422 ``errors.membershiptype.retired`` (existing members keep
  it — grandfather);
- config rows (``config#fields`` / ``config#membership_fees``) do NOT populate the sparse
  ``name_dob_index`` (R8.7 — they carry no ``name_dob_key``).
"""

import os
import sys

import pytest

_REPO_ROOT = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from sam.members.domain._membership_errors import (  # noqa: E402
    MEMBERSHIP_TYPE_FIELD_KEY,
    MemberValidationError,
)
from sam.members.domain.error_codes import (  # noqa: E402
    MEMBERSHIP_TYPE_RETIRED,
    MEMBERSHIP_TYPE_UNKNOWN_REFERENCE,
)
from sam.members.domain.field_resolver import (  # noqa: E402
    FixedFieldOverride,
    StaticOverlayProvider,
    TenantOverlay,
)
from sam.members.domain.fixed_fields import EnumOption  # noqa: E402
from sam.members.domain.membership_service import MembershipService  # noqa: E402
from sam.members.repository._table_schema import (  # noqa: E402
    NAME_DOB_KEY_ATTR,
    normalize_name_dob_key,
)
from sam.members.repository.projection_config_write_repository import (  # noqa: E402
    MembersConfigWriteRepository,
)

TENANT = "h-dcn"


class _NoCatalogRepo:
    """A repo that RAISES if the RETIRED ``membershiptype#`` catalog is touched at runtime (R1/R3)."""

    def get_membership_type(self, *args, **kwargs):
        raise AssertionError(
            "runtime path must NOT read the membershiptype# catalog (R1/R3 — field-options only)"
        )

    def list_membership_types(self, *args, **kwargs):
        raise AssertionError(
            "runtime path must NOT read the membershiptype# catalog (R1/R3 — field-options only)"
        )


def _service() -> MembershipService:
    """A service whose membership_type vocabulary is the FIELD's inline options (post-03b shape)."""
    overlay = TenantOverlay(
        overrides={
            "membership.membership_type": FixedFieldOverride(
                options=(
                    EnumOption(
                        value="gewoon_lid",
                        label={"nl": "Gewoon lid"},
                        allowed=True,
                        order=10,
                    ),
                    EnumOption(
                        value="erelid", label={"nl": "Erelid"}, allowed=False, order=20
                    ),
                )
            ),
        },
        fields={},
    )
    return MembershipService(
        _NoCatalogRepo(), overlay_provider=StaticOverlayProvider({TENANT: overlay})
    )


def _record(type_code):
    return {"tenant_id": TENANT, "membership": {"membership_type": type_code}}


class TestReferenceContract:
    def test_allowed_option_accepted_without_catalog_read(self):
        # No raise + the raising repo proves the check used FIELD options, not the catalog.
        _service()._validate_membership_type_reference(TENANT, _record("gewoon_lid"))

    def test_unknown_value_is_unknown_reference(self):
        with pytest.raises(MemberValidationError) as exc:
            _service()._validate_membership_type_reference(TENANT, _record("ghost"))
        assert (
            exc.value.errors[MEMBERSHIP_TYPE_FIELD_KEY].code
            == MEMBERSHIP_TYPE_UNKNOWN_REFERENCE
        )

    def test_retired_value_is_retired(self):
        with pytest.raises(MemberValidationError) as exc:
            _service()._validate_membership_type_reference(TENANT, _record("erelid"))
        assert (
            exc.value.errors[MEMBERSHIP_TYPE_FIELD_KEY].code == MEMBERSHIP_TYPE_RETIRED
        )

    def test_field_with_no_options_treats_any_value_as_unknown(self):
        # A field carrying NO inline options has an EMPTY vocabulary — every present value is
        # unknown (no catalog fallback, R1).
        overlay = TenantOverlay(
            overrides={"membership.membership_type": FixedFieldOverride(options=())},
            fields={},
        )
        service = MembershipService(
            _NoCatalogRepo(), overlay_provider=StaticOverlayProvider({TENANT: overlay})
        )
        with pytest.raises(MemberValidationError) as exc:
            service._validate_membership_type_reference(TENANT, _record("gewoon_lid"))
        assert (
            exc.value.errors[MEMBERSHIP_TYPE_FIELD_KEY].code
            == MEMBERSHIP_TYPE_UNKNOWN_REFERENCE
        )


class _FakeTable:
    def __init__(self):
        self.items = []

    def put_item(self, Item):
        self.items.append(dict(Item))
        return {}


class TestConfigRowsStayOutOfTheDobIndex:
    """R8.7 — config rows must NOT carry the sparse GSI key (``name_dob_index``)."""

    def _written_item(self, config_id, attributes):
        table = _FakeTable()
        MembersConfigWriteRepository(table=table, version_fn=lambda: "v1").put_config(
            tenant_id=TENANT, config_id=config_id, attributes=attributes, version="v1"
        )
        return table.items[-1]

    def test_config_fields_row_has_no_name_dob_key(self):
        item = self._written_item("fields", {"fields": {}})
        assert NAME_DOB_KEY_ATTR not in item

    def test_membership_fees_row_has_no_name_dob_key(self):
        item = self._written_item("membership_fees", {"currency": "EUR", "fees": {}})
        assert NAME_DOB_KEY_ATTR not in item

    def test_key_is_sparse_without_name_and_dob(self):
        assert normalize_name_dob_key(None, None, None, None) is None
        assert normalize_name_dob_key("Jan", None, "Jansen", None) is None
        assert normalize_name_dob_key("Jan", None, "Jansen", "") is None

    def test_key_is_present_with_name_and_dob(self):
        assert normalize_name_dob_key("Jan", None, "Jansen", "1990-01-01") is not None
