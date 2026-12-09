"""Unit tests for services/projection_status_service.py (Members/05).

The status surface compares what the MySQL system of record says should be projected against what
the tenant's projection partition actually holds, for the two record classes that are genuinely
projected from the Flask plane: ``role#<email>#<role>`` and ``scopegrant#<email>#<dimension>``.

Covered:
- blank tenant guard (cross-tenant hazard)
- in-sync classes (counts match, versions match) -> ``in_sync``
- missing / stale / orphaned detection -> drift
- per-dimension breakdown incl. a MySQL-only dimension (delivered 0)
- empty-is-valid (no source rows; unknown record types ignored)
- read-only discipline (a writer-raising fake is never asked to write)
- version serialisation (DynamoDB ``Decimal`` -> JSON number)

Reference: .kiro/specs/Members/05 - projection-status-banner-truth/
"""

import json
from datetime import datetime
from decimal import Decimal

import pytest

from services import projection_schema as schema
from services._projection_source import TenantSource
from services.projection_status_service import (
    RECORD_CLASS_ROLES,
    RECORD_CLASS_SCOPE_GRANTS,
    get_projection_status,
)
from services.scope_vocabulary import SCOPE_CONFIG_SORT_KEY

TENANT = "test_admin"
USER_EMAIL = "user" + "@" + "test.local"
OTHER_EMAIL = "other" + "@" + "test.local"

DIMENSIONS = [
    {
        "key": "region",
        "enabled": True,
        "values": ["Noord Holland", "Zuid Holland"],
        "label": {"nl": "Regio", "en": "Region"},
    },
    {
        "key": "team",
        "enabled": True,
        "values": ["Team A", "Team B"],
        "label": {"nl": "Ploeg", "en": "Team"},
    },
]

TENANT_UPDATED_AT = datetime(2026, 1, 1, 12, 0, 0)
TENANT_ROW = {"administration": TENANT, "updated_at": TENANT_UPDATED_AT}


def _role_item(email, role, version="2026-01-01T12:00:00"):
    return {
        schema.PARTITION_KEY_ATTR: TENANT,
        schema.SORT_KEY_ATTR: schema.build_sort_key(
            schema.RECORD_TYPE_ROLE, email, role
        ),
        schema.VERSION_ATTR: version,
        "email": email,
        "role": role,
    }


def _grant_item(email, dimension, version="2026-01-01T12:00:00"):
    return {
        schema.PARTITION_KEY_ATTR: TENANT,
        schema.SORT_KEY_ATTR: schema.build_sort_key(
            schema.RECORD_TYPE_SCOPEGRANT, email, dimension
        ),
        schema.VERSION_ATTR: version,
        "dimension": dimension,
        "values": ["Noord Holland"],
    }


def _scope_row(email, scopes, module="MEMBERS", updated_at=TENANT_UPDATED_AT):
    return {
        "email": email,
        "module": module,
        "scopes": json.dumps(scopes),
        "updated_at": updated_at,
    }


class _FakeSourceProvider:
    """In-memory ``SourceProvider`` — the read-only MySQL seam."""

    def __init__(self, tenant=None, roles=(), scopes=()):
        self._source = (
            None
            if tenant is None
            else TenantSource(
                tenant=tenant,
                tenant_modules=(),
                user_tenant_roles=list(roles),
                user_tenant_scope=list(scopes),
            )
        )
        self.get_tenant_source_calls: list[str] = []

    def get_tenant_source(self, administration):
        self.get_tenant_source_calls.append(administration)
        return self._source


class _NoWriteReader:
    """``ProjectionReader`` stand-in that FAILS the test on any write attempt."""

    def __init__(self, partition=(), dimensions=DIMENSIONS):
        self._partition = list(partition)
        self._dimensions = dimensions
        self.wrote = False

    def query_tenant(self, tenant_id):
        return list(self._partition)

    def get_item(self, tenant_id, sort_key, refresh=True):
        if sort_key == SCOPE_CONFIG_SORT_KEY:
            return {"dimensions": self._dimensions}
        return None

    # Any write surface a caller might reach for — the status must never use these.
    def put_item(self, *args, **kwargs):
        self.wrote = True
        raise AssertionError("projection status must never write")

    def delete_item(self, *args, **kwargs):
        self.wrote = True
        raise AssertionError("projection status must never write")


class TestTenantGuard:
    def test_blank_tenant_raises(self):
        with pytest.raises(ValueError, match="cross-tenant hazard"):
            get_projection_status("", source_provider=_FakeSourceProvider(TENANT_ROW))

    def test_reads_only_the_verified_tenant_partition(self):
        source = _FakeSourceProvider(
            TENANT_ROW, roles=[{"email": USER_EMAIL, "role": "R"}]
        )
        reader = _NoWriteReader([_role_item(USER_EMAIL, "R")])
        get_projection_status(TENANT, source_provider=source, reader=reader)
        assert source.get_tenant_source_calls == [TENANT]


class TestInSync:
    def test_roles_and_grants_matching_are_in_sync(self):
        source = _FakeSourceProvider(
            TENANT_ROW,
            roles=[{"email": USER_EMAIL, "role": "Members_CRUD"}],
            scopes=[_scope_row(USER_EMAIL, {"region": ["Noord Holland"]})],
        )
        reader = _NoWriteReader(
            [
                _role_item(USER_EMAIL, "Members_CRUD", version="2026-01-01T12:00:00"),
                _grant_item(USER_EMAIL, "region", version="2026-01-01T12:00:00"),
            ]
        )

        status = get_projection_status(TENANT, source_provider=source, reader=reader)

        roles = status["record_classes"][RECORD_CLASS_ROLES]
        assert (roles["expected"], roles["delivered"]) == (1, 1)
        assert roles["in_sync"] is True
        assert roles["version_max"] == "2026-01-01T12:00:00"

        grants = status["record_classes"][RECORD_CLASS_SCOPE_GRANTS]
        assert (grants["expected"], grants["delivered"]) == (1, 1)
        assert grants["in_sync"] is True
        assert grants["dimensions"] == {
            "region": {
                "label": {"nl": "Regio", "en": "Region"},
                "expected": 1,
                "delivered": 1,
            }
        }
        assert reader.wrote is False

    def test_empty_source_is_valid_not_an_error(self):
        status = get_projection_status(
            TENANT, source_provider=_FakeSourceProvider(None), reader=_NoWriteReader([])
        )
        for record_class in (RECORD_CLASS_ROLES, RECORD_CLASS_SCOPE_GRANTS):
            cls = status["record_classes"][record_class]
            assert (cls["expected"], cls["delivered"], cls["in_sync"]) == (0, 0, True)
            assert cls["version_max"] is None
        assert status["record_classes"][RECORD_CLASS_SCOPE_GRANTS]["dimensions"] == {}

    def test_unknown_record_types_are_ignored(self):
        """tenant/module/config rows are not part of the two projected classes."""
        partition = [
            {"tenant_id": TENANT, "sk": "tenant", "version": "2026-01-01T00:00:00"},
            {
                "tenant_id": TENANT,
                "sk": "module#members",
                "version": "2026-01-01T00:00:00",
            },
            {
                "tenant_id": TENANT,
                "sk": "config#fields",
                "version": "2026-12-08T18:45:55",
            },
            {"tenant_id": TENANT, "sk": "", "version": "x"},
        ]
        status = get_projection_status(
            TENANT,
            source_provider=_FakeSourceProvider(TENANT_ROW),
            reader=_NoWriteReader(partition),
        )
        for record_class in (RECORD_CLASS_ROLES, RECORD_CLASS_SCOPE_GRANTS):
            assert status["record_classes"][record_class]["delivered"] == 0


class TestDrift:
    def test_missing_delivered_row_is_reported(self):
        source = _FakeSourceProvider(
            TENANT_ROW,
            roles=[
                {"email": USER_EMAIL, "role": "Members_CRUD"},
                {"email": OTHER_EMAIL, "role": "Members_CRUD"},
            ],
        )
        reader = _NoWriteReader([_role_item(USER_EMAIL, "Members_CRUD")])

        roles = get_projection_status(TENANT, source_provider=source, reader=reader)[
            "record_classes"
        ][RECORD_CLASS_ROLES]

        assert (roles["expected"], roles["delivered"], roles["missing"]) == (2, 1, 1)
        assert roles["in_sync"] is False

    def test_stale_delivered_row_is_reported(self):
        """A delivered row older than its source row is drift (ODx4a freshness)."""
        source = _FakeSourceProvider(
            TENANT_ROW,
            roles=[
                {
                    "email": USER_EMAIL,
                    "role": "Members_CRUD",
                    "updated_at": datetime(2026, 2, 1, 9, 0, 0),
                }
            ],
        )
        reader = _NoWriteReader(
            [_role_item(USER_EMAIL, "Members_CRUD", version="2026-01-01T09:00:00")]
        )

        roles = get_projection_status(TENANT, source_provider=source, reader=reader)[
            "record_classes"
        ][RECORD_CLASS_ROLES]

        assert roles["stale"] == 1
        assert roles["in_sync"] is False

    def test_stale_scope_grant_is_reported(self):
        source = _FakeSourceProvider(
            TENANT_ROW,
            scopes=[
                _scope_row(
                    USER_EMAIL,
                    {"region": ["Noord Holland"]},
                    updated_at=datetime(2026, 2, 1, 9, 0, 0),
                )
            ],
        )
        reader = _NoWriteReader(
            [_grant_item(USER_EMAIL, "region", version="2026-01-01T09:00:00")]
        )

        grants = get_projection_status(TENANT, source_provider=source, reader=reader)[
            "record_classes"
        ][RECORD_CLASS_SCOPE_GRANTS]

        assert grants["stale"] == 1
        assert grants["in_sync"] is False

    def test_orphaned_delivered_row_breaks_in_sync(self):
        """A removed grant whose projected row still exists still grants access -> drift."""
        source = _FakeSourceProvider(
            TENANT_ROW, scopes=[_scope_row(USER_EMAIL, {"region": ["Noord Holland"]})]
        )
        reader = _NoWriteReader(
            [
                _grant_item(USER_EMAIL, "region"),
                _grant_item(OTHER_EMAIL, "team"),
            ]
        )

        grants = get_projection_status(TENANT, source_provider=source, reader=reader)[
            "record_classes"
        ][RECORD_CLASS_SCOPE_GRANTS]

        assert grants["orphaned"] == 1
        assert grants["in_sync"] is False
        # The orphaned dimension is still visible (expected 0), never averaged away — and it is
        # labelled with the tenant's own wording rather than its storage key.
        assert grants["dimensions"]["team"]["expected"] == 0
        assert grants["dimensions"]["team"]["delivered"] == 0
        assert grants["dimensions"]["team"]["label"] == {"nl": "Ploeg", "en": "Team"}

    def test_incomparable_versions_are_not_claimed_stale(self):
        """An int source version vs an ISO delivered version must not raise or false-positive."""
        source = _FakeSourceProvider(
            TENANT_ROW, roles=[{"email": USER_EMAIL, "role": "Members_CRUD"}]
        )
        reader = _NoWriteReader(
            [_role_item(USER_EMAIL, "Members_CRUD", version="2026-01-01T09:00:00")]
        )

        roles = get_projection_status(TENANT, source_provider=source, reader=reader)[
            "record_classes"
        ][RECORD_CLASS_ROLES]

        assert roles["stale"] == 0
        assert roles["in_sync"] is True


class TestDimensionBreakdown:
    def test_mysql_only_dimension_appears_with_zero_delivered(self):
        source = _FakeSourceProvider(
            TENANT_ROW,
            scopes=[
                _scope_row(
                    USER_EMAIL, {"region": ["Noord Holland"], "team": ["Team A"]}
                )
            ],
        )
        reader = _NoWriteReader([_grant_item(USER_EMAIL, "region")])

        grants = get_projection_status(TENANT, source_provider=source, reader=reader)[
            "record_classes"
        ][RECORD_CLASS_SCOPE_GRANTS]

        assert grants["dimensions"]["region"]["expected"] == 1
        assert grants["dimensions"]["region"]["delivered"] == 1
        assert grants["dimensions"]["region"]["label"] == {
            "nl": "Regio",
            "en": "Region",
        }
        # A MySQL-only dimension appears with zero delivered, under its own label.
        assert grants["dimensions"]["team"]["expected"] == 1
        assert grants["dimensions"]["team"]["delivered"] == 0
        assert grants["dimensions"]["team"]["label"] == {"nl": "Ploeg", "en": "Team"}
        assert grants["missing"] == 1

    def test_wildcard_grant_counts_as_one_expected_row(self):
        source = _FakeSourceProvider(
            TENANT_ROW, scopes=[_scope_row(USER_EMAIL, {"region": ["*"]})]
        )
        reader = _NoWriteReader([_grant_item(USER_EMAIL, "region")])

        grants = get_projection_status(TENANT, source_provider=source, reader=reader)[
            "record_classes"
        ][RECORD_CLASS_SCOPE_GRANTS]

        assert grants["expected"] == 1
        assert grants["in_sync"] is True


class TestSerialisation:
    def test_decimal_version_is_json_serialisable(self):
        source = _FakeSourceProvider(
            TENANT_ROW, roles=[{"email": USER_EMAIL, "role": "Members_CRUD"}]
        )
        reader = _NoWriteReader(
            [_role_item(USER_EMAIL, "Members_CRUD", version=Decimal(7))]
        )

        roles = get_projection_status(TENANT, source_provider=source, reader=reader)[
            "record_classes"
        ][RECORD_CLASS_ROLES]

        assert roles["version_max"] == 7
        json.dumps(roles)  # must not raise (Flask jsonify uses the same encoder rules)


class TestVersionMarker:
    """The marker is only shown when it is a REAL version, not the writer's 0 sentinel."""

    def test_default_version_marker_is_omitted(self):
        """A source row with no version column (0) must not render as 'loaded version: 0'."""
        source = _FakeSourceProvider(
            TENANT_ROW, roles=[{"email": USER_EMAIL, "role": "Members_CRUD"}]
        )
        reader = _NoWriteReader([_role_item(USER_EMAIL, "Members_CRUD", version=0)])

        roles = get_projection_status(TENANT, source_provider=source, reader=reader)[
            "record_classes"
        ][RECORD_CLASS_ROLES]

        assert roles["version_max"] is None
        # It is still a complete, in-sync class — only the meaningless marker is dropped.
        assert roles["in_sync"] is True

    def test_a_real_timestamp_marker_is_still_shown(self):
        source = _FakeSourceProvider(
            TENANT_ROW, roles=[{"email": USER_EMAIL, "role": "Members_CRUD"}]
        )
        reader = _NoWriteReader(
            [_role_item(USER_EMAIL, "Members_CRUD", version="2026-12-08T16:13:16")]
        )

        roles = get_projection_status(TENANT, source_provider=source, reader=reader)[
            "record_classes"
        ][RECORD_CLASS_ROLES]

        assert roles["version_max"] == "2026-12-08T16:13:16"


class TestDimensionLabels:
    """Dimensions are reported under the tenant's own wording, never only the storage key."""

    def test_dimension_label_is_resolved_from_the_config_scope_vocabulary(self):
        source = _FakeSourceProvider(
            TENANT_ROW, scopes=[_scope_row(USER_EMAIL, {"region": ["Noord Holland"]})]
        )
        reader = _NoWriteReader([_grant_item(USER_EMAIL, "region")])

        grants = get_projection_status(TENANT, source_provider=source, reader=reader)[
            "record_classes"
        ][RECORD_CLASS_SCOPE_GRANTS]

        assert grants["dimensions"]["region"]["label"] == {
            "nl": "Regio",
            "en": "Region",
        }

    def test_unlabelled_dimension_falls_back_to_an_empty_label_map(self):
        """No authored label → the UI falls back to the key; the entry still appears."""
        source = _FakeSourceProvider(
            TENANT_ROW, scopes=[_scope_row(USER_EMAIL, {"region": ["Noord Holland"]})]
        )
        reader = _NoWriteReader(
            [_grant_item(USER_EMAIL, "region")],
            dimensions=[
                {"key": "region", "enabled": True, "values": ["Noord Holland"]}
            ],
        )

        grants = get_projection_status(TENANT, source_provider=source, reader=reader)[
            "record_classes"
        ][RECORD_CLASS_SCOPE_GRANTS]

        assert grants["dimensions"]["region"]["label"] == {}
        assert grants["dimensions"]["region"]["delivered"] == 1
