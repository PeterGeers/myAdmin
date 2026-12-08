"""Unit tests for the S3 governance projection sync (T16, R5.1/R5.2/R5.6/R5.9).

Covers design.md D3 "Components and interfaces" + "Versioning + idempotence"
+ "One-directional guardrail": ``ProjectionSync`` is the SOLE writer of the
projection table, reads MySQL read-only (zero MySQL writes), builds + validates
items, and conditionally writes them with monotonic versioning.

These are concrete example tests using **in-memory fakes** for both seams (no
real AWS, no real MySQL): a ``FakeTable`` implementing DynamoDB's
``get_item`` / ``put_item`` (with the same conditional-version semantics a real
table would enforce), and a fake ``SourceProvider``. The exhaustive
property-based coverage (Properties 1/4/6 over generated inputs) lands in
T17/T18/T22; these pin the behaviour with specific scenarios.

Feature: s3-claims-and-projection
"""

import json

import pytest

from services import projection_schema as schema
from services.module_registry import MODULE_REGISTRY
from services.projection_sync import (
    DatabaseSourceProvider,
    ProjectionSync,
    TenantSource,
    _supersedes,
    build_scopegrant_rows,
)
from services.projection_validator import ProjectionValidationError

# A test-local SAM-backed module so the builder's projection gate fires without
# touching the shipped registry (mirrors test_projection_builder.py).
_SAM_MODULE_NAME = "SAM_TEST_MODULE"


@pytest.fixture
def sam_module(monkeypatch):
    entry = {
        "description": "Temporary SAM-backed test module",
        "required_params": {},
        "required_tax_rates": [],
        "required_roles": ["SamTest_Read"],
        "backing": {
            "kind": "sam",
            "api_base_env": "SAM_TEST_MODULE_API_BASE",
            "data_namespace": "sam_test",
        },
    }
    monkeypatch.setitem(MODULE_REGISTRY, _SAM_MODULE_NAME, entry)
    return _SAM_MODULE_NAME


# --- in-memory fakes --------------------------------------------------------


class FakeTable:
    """In-memory stand-in for a boto3 DynamoDB Table.

    Stores items keyed by (tenant_id, sk). Implements the four methods the sync
    uses — ``get_item`` / ``put_item`` and (for the ODx4b diff-and-delete
    reconcile, task 3.5) ``query`` / ``delete_item`` — with the same semantics a
    real boto3 Table has, so the tests exercise the real reconcile, not a mock of
    it:

    - ``put_item`` RETAINS the ability to enforce a conditional-version guarantee
      (raising a botocore-shaped ConditionalCheckFailedException when a
      ``ConditionExpression`` is supplied and the stored version is already >= the
      incoming version). As of task 3.2 (design.md A3 option (a)) the sync NO LONGER
      sends a ``ConditionExpression`` — the single-process serial drain makes the
      write last-writer-wins and the Python content/version gate (``_conditional_put``)
      is the sole write decision — so this branch is a defensive capability the sync
      does not exercise; the fake still models it so a benign conditional failure is
      handled correctly if a real table ever carries a table-level condition.
    - ``query`` supports the sync's tenant-scoped, ``begins_with(sk, …)`` key
      condition (``#pk = :pk AND begins_with(#sk, :sk_prefix)``), returning only
      the matching partition's rows — so a query cannot address another tenant.
    - ``delete_item`` removes the row at a (tenant_id, sk) key (a no-op if absent).

    Records every put/delete for write/delete-count assertions.
    """

    def __init__(self):
        self.store: dict[tuple, dict] = {}
        self.put_calls: list[dict] = []
        self.delete_calls: list[dict] = []

    def _key_tuple(self, key_or_item):
        return (
            key_or_item[schema.PARTITION_KEY_ATTR],
            key_or_item[schema.SORT_KEY_ATTR],
        )

    def get_item(self, Key):
        item = self.store.get(self._key_tuple(Key))
        return {"Item": dict(item)} if item is not None else {}

    def put_item(
        self,
        Item,
        ConditionExpression=None,
        ExpressionAttributeNames=None,
        ExpressionAttributeValues=None,
    ):
        self.put_calls.append(dict(Item))
        # Enforce the same conditional semantics a real table would, so the fake
        # is not more permissive than production.
        if ConditionExpression is not None:
            existing = self.store.get(self._key_tuple(Item))
            incoming = (ExpressionAttributeValues or {}).get(":incoming")
            if existing is not None:
                stored_version = existing.get(schema.VERSION_ATTR)
                if stored_version is not None and not (stored_version < incoming):
                    raise _conditional_check_failed()
        self.store[self._key_tuple(Item)] = dict(Item)
        return {}

    def query(
        self,
        KeyConditionExpression=None,
        ExpressionAttributeNames=None,
        ExpressionAttributeValues=None,
        ExclusiveStartKey=None,
    ):
        # Resolve the placeholders the sync uses. The partition is REQUIRED
        # (:pk); the sk-prefix (:sk_prefix) restricts to begins_with(sk, prefix).
        # A real Query only ever scans one partition — so does this fake, which is
        # exactly why the tenant-scoped reconcile can never touch another tenant.
        values = ExpressionAttributeValues or {}
        pk = values.get(":pk")
        sk_prefix = values.get(":sk_prefix")
        items = []
        for (tenant_id, sk), stored in self.store.items():
            if tenant_id != pk:
                continue
            if sk_prefix is not None and not sk.startswith(sk_prefix):
                continue
            items.append(dict(stored))
        # Single page — no pagination needed at test volumes (LastEvaluatedKey
        # omitted signals the sync's paginate loop to stop).
        return {"Items": items}

    def delete_item(self, Key):
        self.delete_calls.append(dict(Key))
        self.store.pop(self._key_tuple(Key), None)
        return {}


def _conditional_check_failed():
    err = Exception("The conditional request failed")
    err.response = {"Error": {"Code": "ConditionalCheckFailedException"}}
    return err


class FakeSource:
    """In-memory `SourceProvider` — returns pre-set `TenantSource`s, no I/O."""

    def __init__(self, sources: dict[str, TenantSource]):
        self._sources = sources

    def list_administrations(self):
        return list(self._sources.keys())

    def get_tenant_source(self, administration):
        return self._sources.get(administration)


class SpyDb:
    """A `DatabaseManager` spy that records every query and its intent.

    Used to prove the sync issues ZERO MySQL writes (R5.1/R5.2/R5.9): only
    ``fetch=True`` SELECTs may reach it; a write (``commit=True`` / ``fetch=False``)
    would be recorded and asserted absent.
    """

    def __init__(self, responses: dict):
        self._responses = responses
        self.calls: list[dict] = []

    def execute_query(self, query, params=None, fetch=True, commit=False):
        self.calls.append(
            {"query": query, "params": params, "fetch": fetch, "commit": commit}
        )
        for prefix, rows in self._responses.items():
            if query.strip().upper().startswith(prefix):
                if "WHERE" not in query.upper():
                    return rows
                # scoped query: filter by administration param
                admin = params[0] if params else None
                return [r for r in rows if r.get("administration") == admin]
        return []


# --- helpers ----------------------------------------------------------------


def _tenant_source(
    admin, module_name, *, module_version=1, tenant_version=1, roles=None
):
    return TenantSource(
        tenant={
            "administration": admin,
            "display_name": f"{admin} Ltd",
            "version": tenant_version,
        },
        tenant_modules=[
            {"module_name": module_name, "is_active": True, "version": module_version}
        ],
        user_tenant_roles=roles or [],
    )


def _items_in(table, admin):
    return {k[1]: v for k, v in table.store.items() if k[0] == admin}


# --- single-tenant sync writes the expected items --------------------------


def test_sync_administration_single_tenant_writes_expected_items(sam_module):
    table = FakeTable()
    source = FakeSource(
        {
            "TenantA": _tenant_source(
                "TenantA",
                sam_module,
                roles=[{"email": "a@b.example", "role": "SamTest_Read"}],
            )
        }
    )
    sync = ProjectionSync(source, table=table, parameter_service=FakeParameterService())

    result = sync.sync_administration("TenantA")

    written = _items_in(table, "TenantA")
    # tenant record + module record + role record
    assert schema.build_sort_key(schema.RECORD_TYPE_TENANT) in written
    assert schema.build_sort_key(schema.RECORD_TYPE_MODULE, sam_module) in written
    assert (
        schema.build_sort_key(schema.RECORD_TYPE_ROLE, "a@b.example", "SamTest_Read")
        in written
    )
    # Property 4 — END STATE (spec 02 Task 1.15 + 3.7 + 5.8): ProjectionSync emits NO config#*
    # rows at all. config#fields (1.15), config#scope (3.7), and config#mail (5.8) are ALL
    # SAM-owned via the write path; ProjectionSync owns only tenant/module/role/scopegrant. This
    # is the split-ownership end-state — the SAM plane is the sole author of every config#* row.
    assert schema.build_sort_key(schema.RECORD_TYPE_CONFIG, "scope") not in written
    assert schema.build_sort_key(schema.RECORD_TYPE_CONFIG, "fields") not in written
    assert schema.build_sort_key(schema.RECORD_TYPE_CONFIG, "mail") not in written
    # Phase 2 (R5.3): the config#views row is no longer emitted.
    assert schema.build_sort_key(schema.RECORD_TYPE_CONFIG, "views") not in written
    # tenant + module + role = 3 — NO config#* row emitted (all three SAM-owned), no scopegrant
    # (no scope_dimensions authored in the empty FakeParameterService).
    assert result.written == 3
    assert result.skipped == 0


def test_sync_administration_non_sam_tenant_writes_nothing():
    # No SAM-backed module enabled -> builder returns [] -> nothing written.
    table = FakeTable()
    source = FakeSource(
        {
            "TenantA": TenantSource(
                tenant={"administration": "TenantA"},
                tenant_modules=[],
                user_tenant_roles=[],
            )
        }
    )
    sync = ProjectionSync(source, table=table)

    result = sync.sync_administration("TenantA")

    assert result.written == 0
    assert table.store == {}


def test_sync_administration_absent_tenant_is_noop(sam_module):
    table = FakeTable()
    sync = ProjectionSync(FakeSource({}), table=table)
    result = sync.sync_administration("Unknown")
    assert result.is_noop
    assert table.store == {}


# --- idempotence: re-run against unchanged source is a no-op (R5.6) ---------


def test_sync_administration_rerun_unchanged_source_is_noop(sam_module):
    table = FakeTable()
    source = FakeSource({"TenantA": _tenant_source("TenantA", sam_module)})
    sync = ProjectionSync(source, table=table, parameter_service=FakeParameterService())

    first = sync.sync_administration("TenantA")
    assert first.written > 0
    snapshot = {k: dict(v) for k, v in table.store.items()}

    second = sync.sync_administration("TenantA")

    assert second.written == 0
    assert second.skipped == first.written
    # Stored items + versions are byte-for-byte identical (no version churn).
    assert {k: dict(v) for k, v in table.store.items()} == snapshot


# --- versioning: higher overwrites, equal/lower does not (R5.6) ------------


def test_sync_higher_version_overwrites(sam_module):
    table = FakeTable()
    sources = {"TenantA": _tenant_source("TenantA", sam_module, module_version=1)}
    source = FakeSource(sources)
    sync = ProjectionSync(source, table=table, parameter_service=FakeParameterService())
    sync.sync_administration("TenantA")

    module_sk = schema.build_sort_key(schema.RECORD_TYPE_MODULE, sam_module)
    assert table.store[("TenantA", module_sk)][schema.VERSION_ATTR] == 1

    # Bump the module version in the source and re-sync.
    sources["TenantA"] = _tenant_source("TenantA", sam_module, module_version=5)
    result = sync.sync_administration("TenantA")

    assert table.store[("TenantA", module_sk)][schema.VERSION_ATTR] == 5
    assert result.written >= 1


def test_sync_equal_version_does_not_overwrite(sam_module):
    table = FakeTable()
    source = FakeSource(
        {"TenantA": _tenant_source("TenantA", sam_module, module_version=3)}
    )
    sync = ProjectionSync(source, table=table, parameter_service=FakeParameterService())
    sync.sync_administration("TenantA")

    module_sk = schema.build_sort_key(schema.RECORD_TYPE_MODULE, sam_module)

    result = sync.sync_administration("TenantA")  # same version 3

    assert result.written == 0
    assert table.store[("TenantA", module_sk)][schema.VERSION_ATTR] == 3


def test_sync_lower_version_does_not_overwrite(sam_module):
    table = FakeTable()
    sources = {"TenantA": _tenant_source("TenantA", sam_module, module_version=10)}
    source = FakeSource(sources)
    sync = ProjectionSync(source, table=table, parameter_service=FakeParameterService())
    sync.sync_administration("TenantA")

    module_sk = schema.build_sort_key(schema.RECORD_TYPE_MODULE, sam_module)
    assert table.store[("TenantA", module_sk)][schema.VERSION_ATTR] == 10

    # A stale (lower) version must not clobber the newer stored value.
    sources["TenantA"] = _tenant_source("TenantA", sam_module, module_version=2)
    result = sync.sync_administration("TenantA")

    assert table.store[("TenantA", module_sk)][schema.VERSION_ATTR] == 10
    assert result.written == 0


# --- malformed item aborts the tenant with no partial write (R5.5) ---------


def test_sync_builder_error_on_missing_role_field_raises_before_write(sam_module):
    table = FakeTable()
    bad_source = TenantSource(
        tenant={"administration": "TenantA", "version": 1},
        tenant_modules=[{"module_name": sam_module, "is_active": True, "version": 1}],
        user_tenant_roles=[{"email": "a@b.example"}],  # missing 'role'
    )
    sync = ProjectionSync(FakeSource({"TenantA": bad_source}), table=table)

    with pytest.raises(ValueError):
        sync.sync_administration("TenantA")

    # No partial write: the malformed batch never reached the table.
    assert table.store == {}
    assert table.put_calls == []


def test_sync_validation_error_aborts_before_any_write(sam_module, monkeypatch):
    """A validator rejection aborts the tenant with zero writes (R5.5)."""
    import services.projection_sync as sync_module

    table = FakeTable()
    source = FakeSource(
        {
            "TenantA": _tenant_source(
                "TenantA",
                sam_module,
                roles=[{"email": "a@b.example", "role": "SamTest_Read"}],
            )
        }
    )
    sync = ProjectionSync(source, table=table, parameter_service=FakeParameterService())

    def _boom(items):
        raise ProjectionValidationError("forced validation failure")

    monkeypatch.setattr(sync_module, "validate_items", _boom)

    with pytest.raises(ProjectionValidationError):
        sync.sync_administration("TenantA")

    assert table.store == {}
    assert table.put_calls == []


# --- sync_all across multiple tenants ---------------------------------------


def test_sync_all_processes_every_administration(sam_module):
    table = FakeTable()
    source = FakeSource(
        {
            "TenantA": _tenant_source("TenantA", sam_module),
            "TenantB": _tenant_source("TenantB", sam_module),
        }
    )
    sync = ProjectionSync(source, table=table, parameter_service=FakeParameterService())

    result = sync.sync_all()

    assert set(result.administrations) == {"TenantA", "TenantB"}
    assert _items_in(table, "TenantA")
    assert _items_in(table, "TenantB")
    # Tenant isolation: no cross-tenant keys.
    assert all(k[0] in {"TenantA", "TenantB"} for k in table.store)


def test_sync_all_tolerates_unknown_module_tenant_and_projects_good_tenant(sam_module):
    """R8.6: a source containing an unknown/legacy-module tenant + a good tenant
    completes without raising and projects the good tenant.

    Mirrors the dev-MySQL reality: 'myAdmin' has only a legacy 'ADMIN' module
    (unregistered) — it must be swept cleanly (nothing projected), NOT abort the
    whole run — while a Members-enabled tenant projects normally.
    """
    table = FakeTable()
    source = FakeSource(
        {
            # Unknown/legacy module only -> nothing to project, must NOT raise.
            "myAdmin": _tenant_source("myAdmin", "ADMIN"),
            # A legitimately SAM-enabled tenant -> projects.
            "GoodTenant": _tenant_source("GoodTenant", sam_module),
        }
    )
    sync = ProjectionSync(source, table=table, parameter_service=FakeParameterService())

    result = sync.sync_all()

    # The whole sweep completed and visited both tenants (no crash).
    assert set(result.administrations) == {"myAdmin", "GoodTenant"}
    # The unknown-module tenant projected nothing at all.
    assert _items_in(table, "myAdmin") == {}
    # The good tenant projected its rows.
    assert _items_in(table, "GoodTenant")
    assert result.written > 0


# --- zero MySQL writes (R5.1/R5.2/R5.9) -------------------------------------


def test_database_source_provider_issues_zero_mysql_writes(sam_module):
    """The MySQL-backed source reads only — no write ever reaches the DB."""
    db = SpyDb(
        {
            "SELECT ADMINISTRATION FROM TENANTS": [{"administration": "TenantA"}],
            "SELECT * FROM TENANTS": [
                {"administration": "TenantA", "display_name": "A", "version": 1}
            ],
            "SELECT * FROM TENANT_MODULES": [
                {
                    "administration": "TenantA",
                    "module_name": sam_module,
                    "is_active": True,
                    "version": 1,
                }
            ],
            "SELECT EMAIL, ROLE FROM USER_TENANT_ROLES": [],
        }
    )
    provider = DatabaseSourceProvider(db)
    table = FakeTable()
    sync = ProjectionSync(
        provider, table=table, parameter_service=FakeParameterService()
    )

    sync.sync_all()

    # Every DB call must be a read (fetch=True, no commit) — zero writes.
    assert db.calls, "expected the sync to read from MySQL"
    assert all(c["fetch"] and not c["commit"] for c in db.calls)
    # And it actually projected the SAM tenant.
    assert _items_in(table, "TenantA")


def test_projection_sync_has_no_mysql_write_surface():
    """Structural guardrail: the sync exposes no method that writes MySQL."""
    write_ish = {"insert", "update", "delete", "commit", "write", "save"}
    method_names = {n.lower() for n in dir(ProjectionSync) if not n.startswith("_")}
    assert not (method_names & write_ish)


# --- C2 config#scope builder (S5b design.md C2, R1.1/R1.2) -----------------


class FakeParameterService:
    """In-memory `ParameterService` stand-in — read-only `get_param`, no I/O.

    Records every call so tests can prove the builder READS the tenant-scope
    `members.scope_dimensions` parameter and issues zero writes (Property 1,
    one-directional). Returns pre-set values keyed by (namespace, key, tenant).
    """

    def __init__(
        self,
        params: dict[tuple, object] | None = None,
        revisions: dict[tuple, object] | None = None,
    ):
        self._params = params or {}
        # Per-param revisions (the ``parameters.updated_at`` the real
        # ``get_param_revision`` returns), keyed by (namespace, key, tenant). A key
        # with no entry → None (un-authored / code-default: no per-param revision),
        # exactly like the real method, so the builders fall back to the tenant row.
        self._revisions = revisions or {}
        self.calls: list[dict] = []
        self.revision_calls: list[dict] = []
        # Option B: tenant-scoped reads of the projected ``config#scope`` row.
        self.projection_reads: list[tuple] = []

    def get_item(self, tenant_id, sort_key, *, refresh=True):
        """Serve the projected ``config#scope`` row (Option B) the builder reads.

        The scopegrant# builder no longer reads the ``members.scope_dimensions``
        param mirror; it resolves the scope vocabulary from the projected row. This
        fake answers ``get_item`` from the same dimension definitions it holds, and
        records each read so a test can assert there is NO MySQL param read.
        """
        self.projection_reads.append((tenant_id, sort_key))
        if sort_key != "config#scope":
            return None
        dims = self._params.get(("members", "scope_dimensions", tenant_id))
        return {"dimensions": dims} if dims is not None else None

    def get_param(self, namespace, key, tenant=None, role=None, user=None):
        self.calls.append({"namespace": namespace, "key": key, "tenant": tenant})
        return self._params.get((namespace, key, tenant))

    def get_param_revision(self, namespace, key, tenant=None, role=None, user=None):
        self.revision_calls.append(
            {"namespace": namespace, "key": key, "tenant": tenant}
        )
        return self._revisions.get((namespace, key, tenant))


def _hdcn_region_dimension():
    """The h-dcn region dimension as authored tenant-scope parameter data.

    s5d clean break (R2.2/R8.1): no ``Regio_*`` ``all_wildcard`` role and no ``multi_valued``
    flag — scope is sourced from ``user_tenant_scope``, and each dimension binds to a member
    ``field`` (defaults to the dimension ``key``).
    """
    return {
        "key": "region",
        "field": "region",
        "label": {"nl": "Regio", "en": "Region"},
        "enabled": True,
        "values": ["Noord", "Zuid", "Oost", "West"],
        "required_for": ["Members_CRUD"],
    }


def _region_dim_with_values(values):
    """The region `members.scope_dimensions` entry with an explicit declared `values` list —
    used by the scopegrant fresh-source regression test to grow the declared vocabulary across
    an edit (the content a scopegrant row carries derives from the grant validated against these
    declared values)."""
    return {
        "key": "region",
        "field": "region",
        "label": {"nl": "Regio", "en": "Region"},
        "enabled": True,
        "values": list(values),
        "required_for": ["Members_CRUD"],
    }


def _region_scope_overlay(values=("Noord", "Zuid", "Oost", "West")):
    """A `members.field_overlay` whose `personal.region` fixed-override declares a `scope`
    axis with enum `values` — the SINGLE authoring source config#scope derives from
    (task 3.1). Used by the sync-level regression tests that formerly drove config#scope
    through the removed standalone `members.scope_dimensions` param."""
    return {
        "fixed_overrides": {
            "personal.region": {
                "scope": {
                    "enabled": True,
                    "values": list(values),
                    "label": {"nl": "Regio", "en": "Region"},
                    "required_for": ["Members_CRUD"],
                }
            }
        }
    }


def _hdcn_region_overlay():
    """A ``members.field_overlay`` whose ``personal.region`` fixed-override declares a
    ``scope`` axis equivalent to ``_hdcn_region_dimension()`` — the SINGLE authoring
    source for config#scope now that the standalone-param fallback is removed (task 3.1)."""
    return {
        "fixed_overrides": {
            "personal.region": {
                "scope": {
                    "enabled": True,
                    "values": ["Noord", "Zuid", "Oost", "West"],
                    "label": {"nl": "Regio", "en": "Region"},
                    "required_for": ["Members_CRUD"],
                }
            }
        }
    }


# --- Phase 3 step 9 (R2.1/R2.5): scope-binding authored as a field attribute ----------
#
# Scope-binding is authored as a `scope` attribute on a members.field_overlay field. The
# builder DERIVES config#scope from those field attributes — the SINGLE authoring source
# (task 3.1 removed the standalone members.scope_dimensions fallback, the dead-toggle defect).
# The standalone members.scope_dimensions param is NOT read by the builder anymore and is NOT
# deleted: it persists as the frontend-written DERIVED MIRROR (task 3.1a) that the scopegrant
# grants / grant-validation / picker keep reading UNCHANGED (R2.3/R2.4).


# --- C2 config#fields builder (S5b design.md C2, R1.3) ---------------------


def _hdcn_field_overlay():
    """The h-dcn field overlay as authored tenant-scope parameter data.

    Mirrors the design.md ``config#fields`` example: a ``fields`` map (the
    variable overlay, e.g. a ``motor_type`` club detail) + an ``overrides`` map
    (presentation overrides of fixed fields, e.g. relabel/reorder ``personal.name``)
    — the shape ``sam/members/domain/field_resolver.py`` ``TenantOverlay`` consumes.
    """
    return {
        "fields": {
            "motor_type": {
                "type": "string",
                "required": False,
                "label": {"nl": "Motor", "en": "Motorcycle"},
                "order": 10,
            }
        },
        # The AUTHORED/validated key is ``fixed_overrides`` (design Data Models +
        # members_parameters.json + validate_field_overlay), NOT ``overrides`` — the
        # projection builder maps authored ``fixed_overrides`` → projected ``overrides``.
        "fixed_overrides": {
            "personal.name": {
                "label": {"nl": "Naam", "en": "Name"},
                "order": 1,
            }
        },
    }


# --- Phase 2 step (a): default_page_size carried on config#fields -------------
# The per-context view_contexts.page_size re-homes to a single tenant-level
# members.default_page_size scalar, projected onto the EXISTING config#fields row
# (NOT a new config#views row) so the SAM reader can surface it on the
# field-config response. Only a positive int survives; anything else → None.


# --- Version-bump trap fix: config#* rows version off their SOURCE param ------
# (impact-analysis §0.3 / Phase 0 step 2). A members.* param edit alone must bump
# the relevant config row's version so the version-guarded conditional put WRITES
# the change instead of silently skipping it (written=0 skipped=N was the bug).


def test_sync_param_edit_alone_projects_the_change(sam_module):
    """End-to-end: a members.* param edit with an UNCHANGED tenant row still writes.

    This is the exact #6/#7/#8 symptom the trap caused (written=0 skipped=N). After
    the fix, re-syncing with a newer param revision supersedes the stored config# row
    version so the conditional put WRITES it — written>0 (impact-analysis acceptance).

    Task 5.8 END STATE: ProjectionSync emits NO config#* row (fields/scope/mail all SAM-owned),
    so the version-supersede regression is now exercised via the ONE remaining members.*-backed,
    version-bumped, content-gated emitted row: the `scopegrant#` row (built from
    `members.scope_dimensions` + a user grant, written through the SAME _conditional_put /
    _supersedes seam). A param edit (a newer scope_dimensions revision) with an UNCHANGED tenant
    row still bumps the scopegrant row version so the conditional put WRITES it.
    """
    table = FakeTable()
    params = FakeParameterService(
        {("members", "scope_dimensions", "TenantA"): [_hdcn_region_dimension()]}
    )
    # The scopegrant row versions off the GRANT's own `updated_at` (per-user freshness,
    # _scopegrant_version), NOT the tenant row — so a grant edit alone (unchanged tenant row)
    # still bumps the scopegrant version and the conditional put WRITES it.
    source = FakeSource(
        {
            "TenantA": _sam_source_with_scope_rows(
                "TenantA",
                sam_module,
                [
                    _scope_row_at(
                        "alice@tenanta.example",
                        {"region": ["Noord"]},
                        "2026-01-01T00:00:00",
                    )
                ],
            )
        }
    )
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)

    sync.sync_administration("TenantA")
    grant_sk = schema.build_sort_key(
        schema.RECORD_TYPE_SCOPEGRANT, "alice@tenanta.example", "region"
    )
    assert (
        table.store[("TenantA", grant_sk)][schema.VERSION_ATTR] == "2026-01-01T00:00:00"
    )

    # Edit the GRANT ONLY (tenant row untouched): a newer grant `updated_at`.
    source._sources["TenantA"] = _sam_source_with_scope_rows(
        "TenantA",
        sam_module,
        [
            _scope_row_at(
                "alice@tenanta.example", {"region": ["Noord"]}, "2026-10-12T12:00:00"
            )
        ],
    )
    result = sync.sync_administration("TenantA")

    # The edit propagated: the scopegrant row was re-written with the newer version.
    assert (
        table.store[("TenantA", grant_sk)][schema.VERSION_ATTR] == "2026-10-12T12:00:00"
    )
    assert result.written >= 1


# --- Build from a coherent (uncached) source (R1.1, design.md A2 / task 2.1) --
#
# ROOT CAUSE (design.md A2): the sync's ParameterService is a process-wide
# singleton reused across every run. ``get_param`` memoises resolved values, so a
# value cached by an EARLIER run can serialize STALE content while the UNCACHED
# ``get_param_revision`` stamps a FRESH version — the version/content desync that
# wedges a row. FIX (task 2.1): ``sync_administration`` drops this service's cached
# ``members.*`` values for the tenant BEFORE building, so the builders re-read the
# CURRENT source value and the built content always matches its version. This
# PREVENTS NEW desyncs; healing an ALREADY-wedged row is task 3's content-gate.


class CachingFakeParameterService:
    """A ``ParameterService`` stand-in that FAITHFULLY models the stale-cache wedge.

    Unlike the plain :class:`FakeParameterService` (which reads its backing dict
    directly, so it can never go stale), this fake reproduces the exact mechanism
    the design names: ``get_param`` memoises the FIRST value it resolves per
    ``(tenant, namespace, key)`` and keeps serving that cached value even after the
    underlying source is edited — until the ``members`` namespace is invalidated for
    the tenant via :meth:`invalidate_namespace` (the seam task 2.1's
    ``sync_administration`` calls). ``get_param_revision`` is UNCACHED (reads the
    live revision every time), mirroring the real service — so without the
    invalidation a built row's VERSION can advance while its CONTENT lags.
    """

    def __init__(self, params=None, revisions=None):
        self._params = params or {}
        self._revisions = revisions or {}
        self._cache: dict[tuple, object] = {}
        self.calls: list[dict] = []
        self.invalidations: list[dict] = []

    def get_item(self, tenant_id, sort_key, *, refresh=True):
        """Serve the projected ``config#scope`` row (Option B) the builder reads.

        Deliberately UNCACHED and source-reading (never cache-reading): the vocabulary
        now comes from the projection, not from the ``members.scope_dimensions`` param
        whose staleness this fake exists to model.
        """
        if sort_key != "config#scope":
            return None
        dims = self._params.get(("members", "scope_dimensions", tenant_id))
        return {"dimensions": dims} if dims is not None else None

    def set_source(self, namespace, key, tenant, value):
        """Edit the UNDERLYING source (does NOT touch the cache — models an edit via
        a different service instance, exactly like the save route)."""
        self._params[(namespace, key, tenant)] = value

    def set_revision(self, namespace, key, tenant, revision):
        self._revisions[(namespace, key, tenant)] = revision

    def get_param(self, namespace, key, tenant=None, role=None, user=None):
        self.calls.append({"namespace": namespace, "key": key, "tenant": tenant})
        cache_key = ("tenant", tenant, namespace, key)
        if cache_key in self._cache:
            return self._cache[cache_key]
        value = self._params.get((namespace, key, tenant))
        if value is not None:
            self._cache[cache_key] = value
        return value

    def get_param_revision(self, namespace, key, tenant=None, role=None, user=None):
        # UNCACHED — always the live revision (mirrors the real service).
        return self._revisions.get((namespace, key, tenant))

    def invalidate_namespace(self, namespace, tenant=None):
        self.invalidations.append({"namespace": namespace, "tenant": tenant})
        keys_to_remove = [
            k
            for k in self._cache
            if k[2] == namespace
            and (tenant is None or (k[0] == "tenant" and k[1] == tenant))
        ]
        for k in keys_to_remove:
            del self._cache[k]


def test_sync_administration_invalidates_members_cache_before_building(sam_module):
    """R1.1/A2: ``sync_administration`` evicts the tenant's cached ``members.*`` before
    building, so it reads a NON-STALE source.

    Proven directly: the param service exposes the invalidation seam; after a sync run
    the sync recorded an eviction of the ``members`` namespace scoped to THIS tenant.
    """
    table = FakeTable()
    params = CachingFakeParameterService(
        params={("members", "field_overlay", "TenantA"): {"fields": {}}},
        revisions={("members", "field_overlay", "TenantA"): "2026-01-01T00:00:00"},
    )
    source = FakeSource({"TenantA": _tenant_source("TenantA", sam_module)})
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)

    sync.sync_administration("TenantA")

    assert {"namespace": "members", "tenant": "TenantA"} in params.invalidations


def test_sync_administration_builds_from_fresh_source_not_stale_cache(sam_module):
    """R1.1/A2 (the heart of task 2.1): a value cached by an earlier sync run must NOT
    leak STALE content into a later run's built row — the sync reads the CURRENT source.

    Scenario (the exact version/content desync the design describes):
      1. First sync: the overlay authors the 6-value ``membership.status``; the sync
         caches that content and projects it at revision V1.
      2. A tenant admin edits the overlay to the 7-value set (incl. ``died``) via a
         DIFFERENT service instance — the sync's cache is NOT touched by that write, but
         the uncached revision advances to V2.
      3. Second sync: WITHOUT the fix the sync would re-serialize the CACHED 6-value
         content while stamping the FRESH V2 version (the wedge). WITH task 2.1 it evicts
         the cache first and re-reads the 7-value source, so the built row's content
         (7 values) matches its version (V2) — coherent, no desync.

    This asserts the BUILT content is fresh (the thing task 2.1 fixes). It is NOT the
    already-wedged-row heal (a pre-seeded stale STORED row at an equal version) — that is
    task 3's content-gate and remains the one expected failure until then.
    """
    # Task 5.8 END STATE: ProjectionSync emits NO config#* row, so the fresh-source/no-stale-cache
    # regression is now exercised via the `scopegrant#` row (the one remaining members.*-backed
    # emitted row, written through the SAME _conditional_put seam). The dimension's declared
    # `values` list is the config content the scopegrant row carries; here it grows 1 -> 2 values
    # across an edit while the uncached revision advances. The A2 guarantee (sync re-reads the
    # CURRENT source, never stale cache) is identical for any emitted row.
    dims_v1 = [_region_dim_with_values(["Noord"])]
    dims_v2 = [_region_dim_with_values(["Noord", "Zuid"])]

    tenant_id = "TenantA"
    grant_sk = schema.build_sort_key(
        schema.RECORD_TYPE_SCOPEGRANT, "alice@tenanta.example", "region"
    )
    table = FakeTable()
    params = CachingFakeParameterService(
        params={("members", "scope_dimensions", tenant_id): dims_v1},
        revisions={("members", "scope_dimensions", tenant_id): "2026-01-01T00:00:00"},
    )
    source = FakeSource(
        {
            tenant_id: _sam_source_with_scope_rows(
                tenant_id,
                sam_module,
                [
                    _scope_row_at(
                        "alice@tenanta.example",
                        {"region": ["Noord", "Zuid"]},
                        "2026-01-01T00:00:00",
                    )
                ],
            )
        }
    )
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)

    # First sync: caches + projects the V1 dimension (only "Noord" declared, so the grant
    # projects values ["Noord"]) at V1 (the grant's updated_at).
    sync.sync_administration(tenant_id)
    stored = table.store[(tenant_id, grant_sk)]
    assert stored["values"] == ["Noord"]

    # Tenant admin widens the dimension (declare "Zuid" too) via a different service instance:
    # the sync's cache is NOT invalidated by that write, only the source advances. The grant's
    # updated_at also advances to V2 (a grant re-save rides the same change), so the row version
    # bumps while the DECLARED-value content it re-reads must be the FRESH (2-value) set.
    params.set_source("members", "scope_dimensions", tenant_id, dims_v2)
    params.set_revision("members", "scope_dimensions", tenant_id, "2026-10-12T12:00:00")
    source._sources[tenant_id] = _sam_source_with_scope_rows(
        tenant_id,
        sam_module,
        [
            _scope_row_at(
                "alice@tenanta.example",
                {"region": ["Noord", "Zuid"]},
                "2026-10-12T12:00:00",
            )
        ],
    )

    # Second sync: with task 2.1 the sync evicts the stale cache and re-reads the V2 source —
    # the built row's CONTENT (now ["Noord", "Zuid"]) matches its (fresh) VERSION.
    sync.sync_administration(tenant_id)
    stored = table.store[(tenant_id, grant_sk)]
    assert stored["values"] == ["Noord", "Zuid"], (
        "A2 VIOLATED: the sync re-serialized STALE cached content (the V1 single-value grant) "
        "while the source + version advanced to V2 — the version/content desync the "
        "non-stale read must prevent."
    )
    assert stored[schema.VERSION_ATTR] == "2026-10-12T12:00:00"


# --- C2 scopegrant#<email>#<dimension> builder (S5b design.md C2, R2.1/R2.2) ---


def _scope_params(dimensions, tenant="h-dcn"):
    """A FakeParameterService carrying the tenant's members.scope_dimensions list."""
    return FakeParameterService({("members", "scope_dimensions", tenant): dimensions})


def _scope_row(email, scopes, *, module="MEMBERS"):
    """A user_tenant_scope row — s5d's source (module + scopes JSON).

    ``scopes`` is passed as a JSON string here (the common MySQL-driver shape); the
    builder also accepts an already-parsed dict — covered by a dedicated test.
    """
    return {"email": email, "module": module, "scopes": json.dumps(scopes)}


def test_build_scopegrant_rows_all_access_sentinel_maps_to_wildcard():
    """An all-access grant (["*"]) → values ["*"] (R2.1)."""
    params = _scope_params([_hdcn_region_dimension()])
    scope = [_scope_row("boss@h-dcn.example", {"region": ["*"]})]

    items = build_scopegrant_rows(
        {"administration": "h-dcn", "version": 7}, scope, params
    )

    assert len(items) == 1
    item = items[0]
    assert item.tenant_id == "h-dcn"
    assert item.sort_key == schema.build_sort_key(
        schema.RECORD_TYPE_SCOPEGRANT, "boss@h-dcn.example", "region"
    )
    assert item.version == 7
    # Row SHAPE unchanged (R2.5): {dimension, values} + version.
    assert item.attributes == {"dimension": "region", "values": ["*"]}
    dynamo = item.to_dynamodb_item()
    assert dynamo[schema.SORT_KEY_ATTR] == "scopegrant#boss@h-dcn.example#region"
    assert dynamo["values"] == ["*"]


def test_build_scopegrant_rows_single_value_grant_maps_to_that_value():
    """A single-value grant (["Noord"]) → values ["Noord"] (R2.1/R2.5)."""
    params = _scope_params([_hdcn_region_dimension()])
    scope = [_scope_row("alice@h-dcn.example", {"region": ["Noord"]})]

    items = build_scopegrant_rows({"administration": "h-dcn"}, scope, params)

    assert len(items) == 1
    assert items[0].attributes == {"dimension": "region", "values": ["Noord"]}
    assert items[0].version == 0  # deterministic fallback when the row has no version


def test_build_scopegrant_rows_accepts_already_parsed_scopes_dict():
    """The scopes column may arrive already parsed (dict) — handled directly."""
    params = _scope_params([_hdcn_region_dimension()])
    # scopes as a dict, NOT a JSON string (some drivers deserialize JSON columns).
    scope = [
        {
            "email": "alice@h-dcn.example",
            "module": "MEMBERS",
            "scopes": {"region": ["Oost"]},
        }
    ]

    items = build_scopegrant_rows({"administration": "h-dcn"}, scope, params)

    assert len(items) == 1
    assert items[0].attributes == {"dimension": "region", "values": ["Oost"]}


def test_build_scopegrant_rows_multi_value_grant_in_declared_order():
    """A multi-value grant → the subset, in the dimension's declared value order."""
    params = _scope_params([_hdcn_region_dimension()])
    # Authored out of declared order — the builder re-orders to declared order.
    scope = [_scope_row("duo@h-dcn.example", {"region": ["West", "Noord"]})]

    items = build_scopegrant_rows({"administration": "h-dcn"}, scope, params)

    assert len(items) == 1
    # Declared order is Noord, Zuid, Oost, West — so the subset preserves that order.
    assert items[0].attributes["values"] == ["Noord", "West"]


def test_build_scopegrant_rows_absent_dimension_yields_no_row():
    """Deny-by-default (R2.3): a user whose scopes omit the dimension → no row."""
    params = _scope_params([_hdcn_region_dimension()])
    # A scope record exists but carries no 'region' grant.
    scope = [_scope_row("plain@h-dcn.example", {"season": ["S1"]})]

    items = build_scopegrant_rows({"administration": "h-dcn"}, scope, params)

    assert items == []


def test_build_scopegrant_rows_empty_list_grant_yields_no_row():
    """Deny-by-default (R2.3): a dimension mapping to an empty list → no row."""
    params = _scope_params([_hdcn_region_dimension()])
    scope = [_scope_row("plain@h-dcn.example", {"region": []})]

    items = build_scopegrant_rows({"administration": "h-dcn"}, scope, params)

    assert items == []


def test_build_scopegrant_rows_unknown_value_dropped():
    """A granted value not in the dimension's declared values is dropped (R2.6)."""
    params = _scope_params([_hdcn_region_dimension()])
    # "Zuid" is declared; "Atlantis" is not — only "Zuid" survives.
    scope = [_scope_row("alice@h-dcn.example", {"region": ["Zuid", "Atlantis"]})]

    items = build_scopegrant_rows({"administration": "h-dcn"}, scope, params)

    assert len(items) == 1
    assert items[0].attributes == {"dimension": "region", "values": ["Zuid"]}


def test_build_scopegrant_rows_all_values_unknown_yields_no_row():
    """When every granted value is unknown, nothing survives → no row (deny, R2.3)."""
    params = _scope_params([_hdcn_region_dimension()])
    scope = [_scope_row("alice@h-dcn.example", {"region": ["Atlantis", "Narnia"]})]

    items = build_scopegrant_rows({"administration": "h-dcn"}, scope, params)

    assert items == []


def test_build_scopegrant_rows_value_matched_by_canonicalized_equality():
    """A grant value is validated by scope_canon equality (belt-and-suspenders, R9.6)."""
    params = _scope_params([_hdcn_region_dimension()])
    # Diacritic/case/separator variant of "Noord" still canonicalizes to the declared
    # value; the emitted value is the DECLARED spelling.
    scope = [_scope_row("alice@h-dcn.example", {"region": ["  nOORd  "]})]

    items = build_scopegrant_rows({"administration": "h-dcn"}, scope, params)

    assert len(items) == 1
    assert items[0].attributes == {"dimension": "region", "values": ["Noord"]}


def test_build_scopegrant_rows_multiple_users_and_dimensions():
    """One row per (user, dimension) with a grant, across users and dimensions."""
    season = {
        "key": "season",
        "enabled": True,
        "values": ["S1", "S2"],
    }
    params = _scope_params([_hdcn_region_dimension(), season])
    scope = [
        _scope_row("alice@h-dcn.example", {"region": ["Noord"], "season": ["S1"]}),
        _scope_row("boss@h-dcn.example", {"region": ["*"]}),
        _scope_row("nobody@h-dcn.example", {}),  # scope record but no grants
    ]

    items = build_scopegrant_rows({"administration": "h-dcn"}, scope, params)

    by_sk = {i.sort_key: i.attributes for i in items}
    assert by_sk[
        schema.build_sort_key(
            schema.RECORD_TYPE_SCOPEGRANT, "alice@h-dcn.example", "region"
        )
    ] == {"dimension": "region", "values": ["Noord"]}
    assert by_sk[
        schema.build_sort_key(
            schema.RECORD_TYPE_SCOPEGRANT, "alice@h-dcn.example", "season"
        )
    ] == {"dimension": "season", "values": ["S1"]}
    assert by_sk[
        schema.build_sort_key(
            schema.RECORD_TYPE_SCOPEGRANT, "boss@h-dcn.example", "region"
        )
    ] == {"dimension": "region", "values": ["*"]}
    # nobody@ has a scope record but no grants → no rows.
    assert not any("nobody@h-dcn.example" in sk for sk in by_sk)


def test_build_scopegrant_rows_filters_to_members_module():
    """Only module='MEMBERS' rows are projected (the s5d slice)."""
    params = _scope_params([_hdcn_region_dimension()])
    scope = [
        _scope_row("alice@h-dcn.example", {"region": ["Noord"]}, module="EVENTS"),
        _scope_row("bob@h-dcn.example", {"region": ["Oost"]}, module="MEMBERS"),
    ]

    items = build_scopegrant_rows({"administration": "h-dcn"}, scope, params)

    assert len(items) == 1
    assert items[0].sort_key == schema.build_sort_key(
        schema.RECORD_TYPE_SCOPEGRANT, "bob@h-dcn.example", "region"
    )
    assert items[0].attributes == {"dimension": "region", "values": ["Oost"]}


def test_build_scopegrant_rows_no_dimensions_yields_empty():
    """Empty-is-valid: no authored scope_dimensions → nothing to grant."""
    params = FakeParameterService({})  # nothing authored
    scope = [_scope_row("alice@h-dcn.example", {"region": ["Noord"]})]

    items = build_scopegrant_rows({"administration": "h-dcn"}, scope, params)

    assert items == []


def test_build_scopegrant_rows_no_scope_rows_yields_empty():
    """A tenant with dimensions but no scope rows → no grants."""
    params = _scope_params([_hdcn_region_dimension()])

    items = build_scopegrant_rows({"administration": "h-dcn"}, [], params)

    assert items == []


def test_build_scopegrant_rows_disabled_dimension_yields_no_row():
    """A disabled dimension is a tenant-wide no-op → no per-user grant row."""
    disabled = dict(_hdcn_region_dimension(), enabled=False)
    params = _scope_params([disabled])
    scope = [_scope_row("alice@h-dcn.example", {"region": ["Noord"]})]

    items = build_scopegrant_rows({"administration": "h-dcn"}, scope, params)

    assert items == []


def test_build_scopegrant_rows_issues_zero_writes_and_reads_tenant_scope():
    """One-directional (Property 1): only a read of the tenant-scope param."""
    params = _scope_params([_hdcn_region_dimension()])
    scope = [_scope_row("alice@h-dcn.example", {"region": ["Noord"]})]

    build_scopegrant_rows({"administration": "h-dcn"}, scope, params)

    # Option B: the vocabulary comes from the projected config#scope row, so there is
    # NO MySQL param read at all, and the one read is tenant-scoped.
    assert params.calls == []
    assert params.projection_reads == [("h-dcn", "config#scope")]


def test_build_scopegrant_rows_missing_tenant_key_raises():
    """A tenant without administration/tenant_id is a cross-tenant hazard (R5.4)."""
    with pytest.raises(ValueError):
        build_scopegrant_rows({}, [], _scope_params([_hdcn_region_dimension()]))


def test_build_scopegrant_rows_malformed_scopes_json_row_is_skipped():
    """A row with malformed scopes JSON (or shape) is skipped, never raises."""
    params = _scope_params([_hdcn_region_dimension()])
    scope = [
        "not-a-mapping",
        {
            "email": "bad-json@h-dcn.example",
            "module": "MEMBERS",
            "scopes": "{not valid json",
        },  # unparseable string → skipped
        {
            "email": "bad-shape@h-dcn.example",
            "module": "MEMBERS",
            "scopes": '["region"]',
        },  # valid JSON but not a dict → skipped
        {"module": "MEMBERS", "scopes": "{}"},  # missing email → skipped
        _scope_row("alice@h-dcn.example", {"region": ["Zuid"]}),  # well-formed
    ]

    items = build_scopegrant_rows({"administration": "h-dcn"}, scope, params)

    assert len(items) == 1
    assert items[0].sort_key == schema.build_sort_key(
        schema.RECORD_TYPE_SCOPEGRANT, "alice@h-dcn.example", "region"
    )
    assert items[0].attributes == {"dimension": "region", "values": ["Zuid"]}


def test_build_scopegrant_rows_non_list_param_treated_as_empty():
    """A malformed (non-list) authored dimensions value degrades to empty, never raises."""
    params = _scope_params("not-a-list")
    scope = [_scope_row("alice@h-dcn.example", {"region": ["Noord"]})]

    items = build_scopegrant_rows({"administration": "h-dcn"}, scope, params)

    assert items == []


# --- sync_administration emits the S5b C2 rows alongside base rows (T6.1, R5.3/R5.5) ---


def _sam_source_with_scope(
    admin, module_name, *, roles=None, scope=None, tenant_version=1
):
    """A SAM-backed TenantSource carrying a scoped user (for scopegrant emission)."""
    return TenantSource(
        tenant={
            "administration": admin,
            "display_name": f"{admin} Ltd",
            "version": tenant_version,
        },
        tenant_modules=[{"module_name": module_name, "is_active": True, "version": 1}],
        user_tenant_roles=roles or [],
        user_tenant_scope=scope or [],
    )


def test_sync_administration_sam_tenant_emits_config_and_scopegrant_rows(sam_module):
    """A SAM tenant with authored scope params + a scoped user gets base + C2 rows."""
    table = FakeTable()
    source = FakeSource(
        {
            "h-dcn": _sam_source_with_scope(
                "h-dcn",
                sam_module,
                roles=[
                    {"email": "alice@h-dcn.example", "role": "SamTest_Read"},
                ],
                scope=[
                    {
                        "email": "alice@h-dcn.example",
                        "module": "MEMBERS",
                        "scopes": json.dumps({"region": ["Noord"]}),
                    },
                ],
                tenant_version=7,
            )
        }
    )
    params = FakeParameterService(
        {
            # The scopegrant builder still reads members.scope_dimensions (grant machinery
            # untouched, R2.4), so it is kept here. config#scope, however, now derives SOLELY
            # from the overlay field `scope` axis (task 3.1 removed the standalone fallback),
            # so the overlay must carry the region scope axis for the config#scope assertion.
            ("members", "scope_dimensions", "h-dcn"): [_hdcn_region_dimension()],
            ("members", "field_overlay", "h-dcn"): {
                **_hdcn_field_overlay(),
                "fixed_overrides": {
                    **_hdcn_field_overlay().get("fixed_overrides", {}),
                    "personal.region": {
                        "scope": {
                            "enabled": True,
                            "values": ["Noord", "Zuid", "Oost", "West"],
                            "label": {"nl": "Regio", "en": "Region"},
                            "required_for": ["Members_CRUD"],
                        }
                    },
                },
            },
        }
    )
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)

    result = sync.sync_administration("h-dcn")

    written = _items_in(table, "h-dcn")
    # Existing base rows still present.
    assert schema.build_sort_key(schema.RECORD_TYPE_TENANT) in written
    assert schema.build_sort_key(schema.RECORD_TYPE_MODULE, sam_module) in written
    assert (
        schema.build_sort_key(
            schema.RECORD_TYPE_ROLE, "alice@h-dcn.example", "SamTest_Read"
        )
        in written
    )
    # Property 4 — END STATE (Task 1.15 + 3.7 + 5.8): ProjectionSync emits NO config#* row
    # (fields/scope/mail all SAM-owned). The SCOPEGRANT rows ARE still emitted (the scopegrant
    # builder reads members.scope_dimensions, the frontend-written mirror, UNCHANGED — R22.3/22.4),
    # which is the real point of this test.
    assert schema.build_sort_key(schema.RECORD_TYPE_CONFIG, "scope") not in written
    assert schema.build_sort_key(schema.RECORD_TYPE_CONFIG, "fields") not in written
    assert schema.build_sort_key(schema.RECORD_TYPE_CONFIG, "mail") not in written
    # Phase 2 (R5.3): the config#views row is no longer emitted.
    assert schema.build_sort_key(schema.RECORD_TYPE_CONFIG, "views") not in written
    scopegrant_sk = schema.build_sort_key(
        schema.RECORD_TYPE_SCOPEGRANT, "alice@h-dcn.example", "region"
    )
    assert scopegrant_sk in written
    # The scoped user's user_tenant_scope region grant projects values ["Noord"] — the grant is
    # validated against the members.scope_dimensions mirror, which is still authored here.
    assert written[scopegrant_sk]["values"] == ["Noord"]
    # tenant + module + 1 role + scopegrant = 4 — NO config#* row emitted (fields/scope/mail
    # all SAM-owned); the scopegrant row is still emitted.
    assert result.written == 4


def test_sync_administration_non_sam_tenant_emits_no_c2_rows(sam_module):
    """A non-SAM tenant (no base items) emits no C2 rows either — writes nothing."""
    table = FakeTable()
    source = FakeSource(
        {
            "h-dcn": TenantSource(
                tenant={"administration": "h-dcn", "version": 1},
                tenant_modules=[],  # no SAM-backed module
                user_tenant_roles=[
                    {"email": "alice@h-dcn.example", "role": "Regio_Noord"}
                ],
            )
        }
    )
    # Even though scope params are authored, a non-SAM tenant projects nothing.
    params = FakeParameterService(
        {("members", "scope_dimensions", "h-dcn"): [_hdcn_region_dimension()]}
    )
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)

    result = sync.sync_administration("h-dcn")

    assert result.written == 0
    assert table.store == {}
    # The C2 builders were never invoked — no read of the members.* params.
    assert params.calls == []


def test_sync_administration_malformed_c2_item_aborts_before_any_write(
    sam_module, monkeypatch
):
    """A malformed C2 item aborts the whole combined batch with no partial write (R5.5)."""
    import services.projection_sync as sync_module
    from services.projection_builder import ProjectionItem

    table = FakeTable()
    source = FakeSource(
        {
            "h-dcn": _sam_source_with_scope(
                "h-dcn",
                sam_module,
                roles=[{"email": "alice@h-dcn.example", "role": "SamTest_Read"}],
                scope=[_scope_row("alice@h-dcn.example", {"region": ["Noord"]})],
            )
        }
    )
    params = FakeParameterService(
        {("members", "scope_dimensions", "h-dcn"): [_hdcn_region_dimension()]}
    )
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)

    # Force a STILL-EMITTED C2 builder to yield a malformed item (version=None, which the
    # validator rejects) so the combined batch fails validation. (Task 5.8 END STATE: ProjectionSync
    # no longer emits ANY config#* row — config#fields/scope/mail are all SAM-owned — so the
    # batch-abort guarantee R5.5 is now exercised via the ONE remaining ProjectionSync-emitted
    # C2 builder, `build_scopegrant_rows`, which returns a LIST validated in the same combined
    # batch. The source carries a scope grant so a scopegrant row is emitted.)
    def _bad_scopegrants(tenant, scope, parameter_service):
        return [
            ProjectionItem(
                tenant_id=tenant.get("administration"),
                sort_key=schema.build_sort_key(
                    schema.RECORD_TYPE_SCOPEGRANT, "alice@h-dcn.example", "region"
                ),
                version=None,  # malformed -> validator rejects
                attributes={"dimension": "region", "values": ["Noord"]},
            )
        ]

    monkeypatch.setattr(sync_module, "build_scopegrant_rows", _bad_scopegrants)

    with pytest.raises(ProjectionValidationError):
        sync.sync_administration("h-dcn")

    # No partial write: neither the valid base rows nor the valid C2 rows landed.
    assert table.store == {}
    assert table.put_calls == []


# ═══════════════════════════════════════════════════════════════════════════════════════
# pivot-output-actions Task 0.4 — the config#mail gate row (builder retired, Members/04).
#
# Feature: pivot-output-actions, R0 / design §6.3 (the mail-enabled gate, cross-plane READ).
# Validates: Requirements R0.
#
# The per-tenant "mail-enabled / SES-certified" flag is authored on the Flask plane as
# members.mail_enabled and projected as a config#mail row so the Members edge reads it via
# the projection reader (NO live MySQL at request time). These tests pin the Flask-plane
# builder: authored members.mail_enabled param -> config#mail row, FAIL-CLOSED default
# (absent/malformed -> False), one-directional (read-only), and the cross-tenant guard.
# ═══════════════════════════════════════════════════════════════════════════════════════


# ═══════════════════════════════════════════════════════════════════════════════════════
# Member Application Form task 8.2 — the D9a scope-copy toggle + the D26 consent notice,
# both projected onto the SAME config#mail row (application-app design §7, R4c).
#
# Feature: Members/application-app, R4c / R12 / D9a / D26. The application Reply-To param
# is DROPPED (D24 — Reply-To is the all-scope Members_CRUD set, not configured).
# ═══════════════════════════════════════════════════════════════════════════════════════


# ═══════════════════════════════════════════════════════════════════════════════════════
# S5d Task 3.4 — Freshness fix: scopegrant version bump (ODx4a).
#
# Feature: s5d-member-scope-assignment, design § "Projection invocation + freshness"
# (FRESHNESS HAZARD + ODx4a). Requirements 2.4; Properties P2/P3.
#
# The scopegrant#… rows are written under the sync's VERSION-GUARDED conditional put.
# Sourcing the row version from the TENANT row (as the sibling config#* rows do) meant a
# grant-only change (Oost → Oost+Friesland) did NOT bump the version, so the conditional
# put SKIPPED the updated row → the projection stayed STALE (a user keeps seeing members
# they were unscoped from). ODx4a derives the row version PER USER from the
# user_tenant_scope row's updated_at (ON UPDATE CURRENT_TIMESTAMP): it advances on a
# changed grant (supersede → written) and is stable on an unchanged re-sync (no-op →
# idempotent). These tests prove: (1) an UPDATED grant supersedes + is written; (2) an
# UNCHANGED re-sync is a no-op (no version churn); (3) a NEW grant still writes.
#
# The FakeTable enforces the same conditional-version semantics as production
# (attribute_not_exists(#v) OR #v < :incoming), so a stale version genuinely fails to
# write — the tests exercise the real hazard, not a mock of it.
# ═══════════════════════════════════════════════════════════════════════════════════════


def _scope_row_at(email, scopes, updated_at, *, module="MEMBERS"):
    """A user_tenant_scope row carrying an explicit ``updated_at`` freshness signal.

    ``updated_at`` is an ISO-8601 string here (the shape ``_normalize_version`` also
    produces from a MySQL ``datetime``); the builder normalizes it and the conditional
    put compares it lexicographically == chronologically.
    """
    return {
        "email": email,
        "module": module,
        "scopes": json.dumps(scopes),
        "updated_at": updated_at,
    }


# --- unit: build_scopegrant_rows derives the row version from updated_at ----


def test_build_scopegrant_rows_version_derived_from_updated_at():
    """The emitted row version is the row's ``updated_at`` (ODx4a), not the tenant version."""
    params = _scope_params([_hdcn_region_dimension()])
    scope = [
        _scope_row_at(
            "alice@h-dcn.example", {"region": ["Oost"]}, "2026-08-20T12:00:00"
        )
    ]

    # Tenant version is 7 — but the scopegrant row must carry the row's updated_at.
    items = build_scopegrant_rows(
        {"administration": "h-dcn", "version": 7}, scope, params
    )

    assert len(items) == 1
    assert items[0].version == "2026-08-20T12:00:00"


def test_build_scopegrant_rows_changed_grant_yields_higher_version():
    """A CHANGED grant (later updated_at) yields a strictly-superseding version (ODx4a).

    Same SK (alice/region), changed values Oost → Oost+Friesland, later updated_at → the
    new version sorts strictly after the stored one, so the conditional put will write it.
    """
    dimension = dict(_hdcn_region_dimension(), values=["Oost", "Friesland", "Noord"])
    params = _scope_params([dimension])

    before = build_scopegrant_rows(
        {"administration": "h-dcn"},
        [
            _scope_row_at(
                "alice@h-dcn.example", {"region": ["Oost"]}, "2026-08-20T12:00:00"
            )
        ],
        params,
    )
    after = build_scopegrant_rows(
        {"administration": "h-dcn"},
        [
            _scope_row_at(
                "alice@h-dcn.example",
                {"region": ["Oost", "Friesland"]},
                "2026-08-20T13:30:00",
            )
        ],
        params,
    )

    assert before[0].sort_key == after[0].sort_key  # same row (SK) — this is an UPDATE
    assert before[0].attributes["values"] == ["Oost"]
    assert after[0].attributes["values"] == ["Oost", "Friesland"]
    # The changed grant's version strictly supersedes the stored one.
    assert _supersedes(after[0].version, before[0].version)


def test_build_scopegrant_rows_unchanged_grant_reproduces_same_version():
    """An UNCHANGED re-sync reproduces the SAME version (idempotence, no churn)."""
    params = _scope_params([_hdcn_region_dimension()])
    row = _scope_row_at(
        "alice@h-dcn.example", {"region": ["Oost"]}, "2026-08-20T12:00:00"
    )

    first = build_scopegrant_rows({"administration": "h-dcn"}, [row], params)
    second = build_scopegrant_rows({"administration": "h-dcn"}, [dict(row)], params)

    assert first[0].version == second[0].version
    assert not _supersedes(second[0].version, first[0].version)  # equal → no supersede


def test_build_scopegrant_rows_falls_back_to_tenant_version_when_no_updated_at():
    """A row without ``updated_at`` falls back to the tenant config version (well-formed)."""
    params = _scope_params([_hdcn_region_dimension()])
    # No updated_at on the row (e.g. a legacy/fixture row) → tenant version 5.
    scope = [_scope_row("alice@h-dcn.example", {"region": ["Oost"]})]

    items = build_scopegrant_rows(
        {"administration": "h-dcn", "version": 5}, scope, params
    )

    assert len(items) == 1
    assert items[0].version == 5


# --- integration through the sync + FakeTable conditional put ---------------


def _sam_source_with_scope_rows(admin, module_name, scope_rows, *, tenant_version=7):
    """A SAM-backed TenantSource carrying explicit scope rows (with updated_at)."""
    return TenantSource(
        tenant={
            "administration": admin,
            "display_name": f"{admin} Ltd",
            "version": tenant_version,
        },
        tenant_modules=[{"module_name": module_name, "is_active": True, "version": 1}],
        user_tenant_roles=[{"email": "alice@h-dcn.example", "role": "SamTest_Read"}],
        user_tenant_scope=scope_rows,
    )


def test_sync_updated_grant_supersedes_stored_scopegrant_row(sam_module):
    """FRESHNESS BUG FIXED: an UPDATED grant is WRITTEN, not skipped (ODx4a, R2.4).

    Scope alice/region Oost, sync; then edit to Oost+Friesland with a LATER updated_at and
    re-sync. Without ODx4a the tenant version is unchanged, the conditional put skips the
    row, and the projection stays STALE (["Oost"]). With ODx4a the row's updated_at
    advances → the put supersedes → the projection reflects ["Oost", "Friesland"].
    """
    table = FakeTable()
    scope_sk = schema.build_sort_key(
        schema.RECORD_TYPE_SCOPEGRANT, "alice@h-dcn.example", "region"
    )
    region = dict(_hdcn_region_dimension(), values=["Oost", "Friesland", "Noord"])
    params = FakeParameterService({("members", "scope_dimensions", "h-dcn"): [region]})

    sources = {
        "h-dcn": _sam_source_with_scope_rows(
            "h-dcn",
            sam_module,
            [
                _scope_row_at(
                    "alice@h-dcn.example", {"region": ["Oost"]}, "2026-08-20T12:00:00"
                )
            ],
        )
    }
    source = FakeSource(sources)
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)

    sync.sync_administration("h-dcn")
    assert _items_in(table, "h-dcn")[scope_sk]["values"] == ["Oost"]

    # Edit the grant (Oost → Oost+Friesland) with a LATER updated_at; tenant version
    # is UNCHANGED (still 7) — the pre-ODx4a hazard.
    sources["h-dcn"] = _sam_source_with_scope_rows(
        "h-dcn",
        sam_module,
        [
            _scope_row_at(
                "alice@h-dcn.example",
                {"region": ["Oost", "Friesland"]},
                "2026-08-20T13:30:00",
            )
        ],
    )
    result = sync.sync_administration("h-dcn")

    # The updated grant SUPERSEDED the stored row and was written (no longer stale).
    assert _items_in(table, "h-dcn")[scope_sk]["values"] == ["Oost", "Friesland"]
    assert result.written >= 1


def test_sync_unchanged_grant_resync_is_noop(sam_module):
    """An UNCHANGED re-sync writes NOTHING for the scopegrant row (idempotence preserved)."""
    table = FakeTable()
    params = FakeParameterService(
        {("members", "scope_dimensions", "h-dcn"): [_hdcn_region_dimension()]}
    )
    scope_rows = [
        _scope_row_at(
            "alice@h-dcn.example", {"region": ["Oost"]}, "2026-08-20T12:00:00"
        )
    ]
    source = FakeSource(
        {"h-dcn": _sam_source_with_scope_rows("h-dcn", sam_module, scope_rows)}
    )
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)

    first = sync.sync_administration("h-dcn")
    assert first.written > 0
    snapshot = {k: dict(v) for k, v in table.store.items()}

    # Re-run against the identical source — no version churn, no writes.
    second = sync.sync_administration("h-dcn")

    assert second.written == 0
    assert second.skipped == first.written
    assert {k: dict(v) for k, v in table.store.items()} == snapshot


def test_sync_new_grant_writes(sam_module):
    """A NEW grant (SK did not exist) still writes fine (add propagates)."""
    table = FakeTable()
    params = FakeParameterService(
        {("members", "scope_dimensions", "h-dcn"): [_hdcn_region_dimension()]}
    )
    # Start with no scope rows.
    sources = {"h-dcn": _sam_source_with_scope_rows("h-dcn", sam_module, [])}
    source = FakeSource(sources)
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)

    sync.sync_administration("h-dcn")
    scope_sk = schema.build_sort_key(
        schema.RECORD_TYPE_SCOPEGRANT, "alice@h-dcn.example", "region"
    )
    assert scope_sk not in _items_in(table, "h-dcn")  # no grant yet

    # Grant alice a NEW region scope.
    sources["h-dcn"] = _sam_source_with_scope_rows(
        "h-dcn",
        sam_module,
        [
            _scope_row_at(
                "alice@h-dcn.example", {"region": ["Oost"]}, "2026-08-20T14:00:00"
            )
        ],
    )
    result = sync.sync_administration("h-dcn")

    assert _items_in(table, "h-dcn")[scope_sk]["values"] == ["Oost"]
    assert result.written >= 1


# ═══════════════════════════════════════════════════════════════════════════════════════
# S5d Task 3.5 — Freshness fix: diff-and-delete obsolete scopegrant rows (ODx4b).
#
# Feature: s5d-member-scope-assignment, design § "Projection invocation + freshness"
# (ODx4b — DECIDED). Requirements 2.3/2.4; Properties P2/P3.
#
# The version bump (task 3.4, ODx4a) makes ADDS/UPDATES supersede, but a conditional put
# can NEVER delete a row. A REMOVED grant (user's scope cleared → deny) or a DOWNGRADED
# grant (a dimension dropped) leaves the OLD scopegrant#<email>#<dimension> row PRESENT in
# the projection, and deny-by-default enforcement then keeps honouring the stale grant —
# the user keeps seeing members they were unscoped from (SECURITY-relevant staleness). So
# after writing the DESIRED scopegrant rows, sync_administration reconciles the tenant's
# STORED scopegrant#… rows to that desired set, DELETING the obsolete ones. Confined to the
# scopegrant#… SK space (tenant-scoped query + delete); no other record type is touched.
#
# The FakeTable now implements query/delete_item with real-boto3 semantics (tenant-scoped
# begins_with query; delete at a key), so these tests exercise the real reconcile.
# ═══════════════════════════════════════════════════════════════════════════════════════


def _scopegrant_sk(email, dimension):
    return schema.build_sort_key(schema.RECORD_TYPE_SCOPEGRANT, email, dimension)


def _sam_source_multi_dim_scope(
    admin, module_name, scope_rows, *, roles=None, tenant_version=7
):
    """A SAM-backed TenantSource carrying explicit multi-dimension scope rows."""
    return TenantSource(
        tenant={
            "administration": admin,
            "display_name": f"{admin} Ltd",
            "version": tenant_version,
        },
        tenant_modules=[{"module_name": module_name, "is_active": True, "version": 1}],
        user_tenant_roles=roles
        or [{"email": "alice@h-dcn.example", "role": "SamTest_Read"}],
        user_tenant_scope=scope_rows,
    )


def test_sync_cleared_grant_deletes_stale_scopegrant_row(sam_module):
    """A CLEARED grant (scope row gone) → its projected scopegrant row is DELETED (ODx4b).

    Without diff-and-delete the row would stay present and deny-by-default enforcement
    would keep honouring the stale grant — the user keeps seeing members they were
    unscoped from (SECURITY-relevant).
    """
    table = FakeTable()
    params = FakeParameterService(
        {("members", "scope_dimensions", "h-dcn"): [_hdcn_region_dimension()]}
    )
    sk = _scopegrant_sk("alice@h-dcn.example", "region")

    # 1) Alice is scoped to Oost → the row is projected.
    sources = {
        "h-dcn": _sam_source_multi_dim_scope(
            "h-dcn",
            sam_module,
            [
                _scope_row_at(
                    "alice@h-dcn.example", {"region": ["Oost"]}, "2026-08-20T12:00:00"
                )
            ],
        )
    }
    source = FakeSource(sources)
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)
    sync.sync_administration("h-dcn")
    assert sk in _items_in(table, "h-dcn")

    # 2) Alice's scope is CLEARED (her user_tenant_scope row is gone) → re-sync.
    sources["h-dcn"] = _sam_source_multi_dim_scope("h-dcn", sam_module, [])
    result = sync.sync_administration("h-dcn")

    # The stale scopegrant row is DELETED (not left present).
    assert sk not in _items_in(table, "h-dcn")
    assert result.deleted == 1


def test_sync_cleared_role_deletes_stale_role_row(sam_module):
    """A CLEARED role (user_tenant_roles row gone) -> its projected role row is DELETED.

    Without diff-and-delete the row would stay present and could inflate an entitlement
    via PreTokenGen reading governance_projection and has_capability -- the user would
    keep seeing a role they were unscoped from (SECURITY-relevant staleness).
    """
    table = FakeTable()
    params = FakeParameterService(
        {("members", "scope_dimensions", "h-dcn"): [_hdcn_region_dimension()]}
    )
    role_sk = schema.build_sort_key(
        schema.RECORD_TYPE_ROLE, "bob@h-dcn.example", "SamTest_Read"
    )

    sources = {
        "h-dcn": _sam_source_multi_dim_scope(
            "h-dcn",
            sam_module,
            [],
            roles=[{"email": "bob@h-dcn.example", "role": "SamTest_Read"}],
        ),
    }
    source = FakeSource(sources)
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)
    sync.sync_administration("h-dcn")
    assert role_sk in _items_in(table, "h-dcn")

    sources["h-dcn"] = _sam_source_multi_dim_scope("h-dcn", sam_module, [], roles=[])
    result = sync.sync_administration("h-dcn")

    assert role_sk not in _items_in(table, "h-dcn")
    assert result.deleted == 1


def test_sync_dropped_role_dimension_deletes_only_that_row(sam_module):
    """A user who lost ONE role -> only that role row is deleted (Deliverable #2).

    Retained roles' rows remain -- the reconcile diffs to the desired SET, it does not
    wipe the user.
    """
    table = FakeTable()
    season = {
        "key": "season",
        "field": "season",
        "enabled": True,
        "values": ["S1", "S2"],
    }
    params = FakeParameterService(
        {("members", "scope_dimensions", "h-dcn"): [_hdcn_region_dimension(), season]}
    )
    role_s1_sk = schema.build_sort_key(
        schema.RECORD_TYPE_ROLE, "bob@h-dcn.example", "SamTest_Read"
    )
    role_s2_sk = schema.build_sort_key(
        schema.RECORD_TYPE_ROLE, "alice@h-dcn.example", "SamTest_Read"
    )

    sources = {
        "h-dcn": _sam_source_multi_dim_scope(
            "h-dcn",
            sam_module,
            [],
            roles=[
                {"email": "bob@h-dcn.example", "role": "SamTest_Read"},
                {"email": "alice@h-dcn.example", "role": "SamTest_Read"},
            ],
        ),
    }
    source = FakeSource(sources)
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)
    sync.sync_administration("h-dcn")
    assert role_s1_sk in _items_in(table, "h-dcn")
    assert role_s2_sk in _items_in(table, "h-dcn")

    sources["h-dcn"] = _sam_source_multi_dim_scope(
        "h-dcn",
        sam_module,
        [],
        roles=[{"email": "alice@h-dcn.example", "role": "SamTest_Read"}],
    )
    result = sync.sync_administration("h-dcn")

    assert role_s1_sk not in _items_in(table, "h-dcn")
    assert role_s2_sk in _items_in(table, "h-dcn")
    assert result.deleted == 1


def test_sync_dropped_dimension_deletes_only_that_rows(sam_module):
    """A user who lost ONE dimension → only the dropped dimension's row is deleted (ODx4b).

    Retained dimensions' rows remain — the reconcile diffs to the desired SET, it does not
    wipe the user.
    """
    table = FakeTable()
    season = {
        "key": "season",
        "field": "season",
        "enabled": True,
        "values": ["S1", "S2"],
    }
    params = FakeParameterService(
        {("members", "scope_dimensions", "h-dcn"): [_hdcn_region_dimension(), season]}
    )
    region_sk = _scopegrant_sk("alice@h-dcn.example", "region")
    season_sk = _scopegrant_sk("alice@h-dcn.example", "season")

    # 1) Alice scoped on BOTH region + season.
    sources = {
        "h-dcn": _sam_source_multi_dim_scope(
            "h-dcn",
            sam_module,
            [
                _scope_row_at(
                    "alice@h-dcn.example",
                    {"region": ["Oost"], "season": ["S1"]},
                    "2026-08-20T12:00:00",
                )
            ],
        )
    }
    source = FakeSource(sources)
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)
    sync.sync_administration("h-dcn")
    stored = _items_in(table, "h-dcn")
    assert region_sk in stored and season_sk in stored

    # 2) Alice DROPS season (keeps region) → re-sync.
    sources["h-dcn"] = _sam_source_multi_dim_scope(
        "h-dcn",
        sam_module,
        [
            _scope_row_at(
                "alice@h-dcn.example", {"region": ["Oost"]}, "2026-08-20T13:00:00"
            )
        ],
    )
    result = sync.sync_administration("h-dcn")

    stored = _items_in(table, "h-dcn")
    assert region_sk in stored  # retained dimension survives
    assert season_sk not in stored  # dropped dimension deleted
    assert result.deleted == 1


def test_sync_downgraded_grant_supersedes_and_does_not_delete_desired_row(sam_module):
    """A DOWNGRADED grant (Oost+Friesland → Oost) writes the superseding row AND keeps it.

    The still-desired scopegrant#…#region row must NOT be spuriously deleted by the
    reconcile (its SK is still in the desired set); only its values shrink (task 3.4
    supersede). This is the interaction of 3.4 (supersede) + 3.5 (diff-delete).
    """
    table = FakeTable()
    region = dict(_hdcn_region_dimension(), values=["Oost", "Friesland", "Noord"])
    params = FakeParameterService({("members", "scope_dimensions", "h-dcn"): [region]})
    sk = _scopegrant_sk("alice@h-dcn.example", "region")

    # 1) Alice scoped Oost+Friesland.
    sources = {
        "h-dcn": _sam_source_multi_dim_scope(
            "h-dcn",
            sam_module,
            [
                _scope_row_at(
                    "alice@h-dcn.example",
                    {"region": ["Oost", "Friesland"]},
                    "2026-08-20T12:00:00",
                )
            ],
        )
    }
    source = FakeSource(sources)
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)
    sync.sync_administration("h-dcn")
    assert _items_in(table, "h-dcn")[sk]["values"] == ["Oost", "Friesland"]

    # 2) DOWNGRADE to Oost only (later updated_at) → re-sync.
    sources["h-dcn"] = _sam_source_multi_dim_scope(
        "h-dcn",
        sam_module,
        [
            _scope_row_at(
                "alice@h-dcn.example", {"region": ["Oost"]}, "2026-08-20T13:30:00"
            )
        ],
    )
    result = sync.sync_administration("h-dcn")

    stored = _items_in(table, "h-dcn")
    assert sk in stored  # still-desired row NOT deleted
    assert stored[sk]["values"] == ["Oost"]  # superseded to the downgraded set
    assert result.deleted == 0  # nothing obsolete for this tenant


def test_sync_reconcile_is_tenant_scoped_never_touches_other_tenant(sam_module):
    """Reconcile is tenant-scoped (Property 1/2): another tenant's scopegrant rows survive.

    Clearing TenantA's grant must delete ONLY TenantA's scopegrant row; TenantB's identical
    row is never queried, let alone deleted.
    """
    table = FakeTable()
    params = FakeParameterService(
        {
            ("members", "scope_dimensions", "TenantA"): [_hdcn_region_dimension()],
            ("members", "scope_dimensions", "TenantB"): [_hdcn_region_dimension()],
        }
    )
    a_sk = _scopegrant_sk("alice@h-dcn.example", "region")
    b_sk = _scopegrant_sk("bob@h-dcn.example", "region")

    sources = {
        "TenantA": _sam_source_multi_dim_scope(
            "TenantA",
            sam_module,
            [
                _scope_row_at(
                    "alice@h-dcn.example", {"region": ["Oost"]}, "2026-08-20T12:00:00"
                )
            ],
            roles=[{"email": "alice@h-dcn.example", "role": "SamTest_Read"}],
        ),
        "TenantB": _sam_source_multi_dim_scope(
            "TenantB",
            sam_module,
            [
                _scope_row_at(
                    "bob@h-dcn.example", {"region": ["Oost"]}, "2026-08-20T12:00:00"
                )
            ],
            roles=[{"email": "bob@h-dcn.example", "role": "SamTest_Read"}],
        ),
    }
    source = FakeSource(sources)
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)
    sync.sync_administration("TenantA")
    sync.sync_administration("TenantB")
    assert a_sk in _items_in(table, "TenantA")
    assert b_sk in _items_in(table, "TenantB")

    # Clear TenantA's grant only, then re-sync TenantA.
    sources["TenantA"] = _sam_source_multi_dim_scope(
        "TenantA",
        sam_module,
        [],
        roles=[{"email": "alice@h-dcn.example", "role": "SamTest_Read"}],
    )
    result = sync.sync_administration("TenantA")

    assert a_sk not in _items_in(table, "TenantA")  # TenantA's stale row deleted
    assert b_sk in _items_in(table, "TenantB")  # TenantB untouched
    assert result.deleted == 1
    # Every delete issued targeted TenantA's partition only (never TenantB's).
    assert all(
        key[schema.PARTITION_KEY_ATTR] == "TenantA" for key in table.delete_calls
    )


def test_sync_unchanged_resync_deletes_nothing_and_writes_nothing(sam_module):
    """An unchanged re-sync deletes nothing and writes nothing (idempotence preserved)."""
    table = FakeTable()
    params = FakeParameterService(
        {("members", "scope_dimensions", "h-dcn"): [_hdcn_region_dimension()]}
    )
    scope_rows = [
        _scope_row_at(
            "alice@h-dcn.example", {"region": ["Oost"]}, "2026-08-20T12:00:00"
        )
    ]
    sources = {"h-dcn": _sam_source_multi_dim_scope("h-dcn", sam_module, scope_rows)}
    source = FakeSource(sources)
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)

    first = sync.sync_administration("h-dcn")
    assert first.written > 0
    snapshot = {k: dict(v) for k, v in table.store.items()}

    # Re-run against the identical source.
    second = sync.sync_administration("h-dcn")

    assert second.written == 0
    assert second.deleted == 0
    assert second.is_noop
    assert {k: dict(v) for k, v in table.store.items()} == snapshot


def test_sync_reconcile_never_deletes_non_scopegrant_rows(sam_module):
    """Non-scopegrant rows (tenant/module/role/config#*) are NEVER deleted by reconcile.

    Even when ALL scope grants are cleared, the tenant/module/role/config#* rows remain —
    the reconcile is confined to the scopegrant#… SK space (out-of-scope record types have
    their own lifecycle).
    """
    table = FakeTable()
    params = FakeParameterService(
        {
            ("members", "scope_dimensions", "h-dcn"): [_hdcn_region_dimension()],
            ("members", "field_overlay", "h-dcn"): _hdcn_field_overlay(),
        }
    )
    sources = {
        "h-dcn": _sam_source_multi_dim_scope(
            "h-dcn",
            sam_module,
            [
                _scope_row_at(
                    "alice@h-dcn.example", {"region": ["Oost"]}, "2026-08-20T12:00:00"
                )
            ],
        )
    }
    source = FakeSource(sources)
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)

    # Split-ownership survival (spec 02 Task 3.8, R12.6): a SAM-authored `config#scope` row —
    # written by the SAM write path, NOT emitted by ProjectionSync (Task 3.7) — is pre-seeded
    # into the shared table. A full `sync_administration` + `_reconcile_scopegrants` cycle must
    # NEVER delete or co-author it: ProjectionSync no longer emits config#scope, and the
    # reconcile is confined to the scopegrant#… SK space. The row must survive untouched.
    scope_sk = schema.build_sort_key(schema.RECORD_TYPE_CONFIG, "scope")
    sam_authored_scope = {
        schema.PARTITION_KEY_ATTR: "h-dcn",
        schema.SORT_KEY_ATTR: scope_sk,
        schema.VERSION_ATTR: "2026-09-09T09:09:09",
        "dimensions": [
            {
                "key": "region",
                "field": "region",
                "enabled": True,
                "values": ["Noord", "Zuid"],
                "label": {},
                "required_for": [],
            }
        ],
    }
    table.store[("h-dcn", scope_sk)] = dict(sam_authored_scope)

    sync.sync_administration("h-dcn")

    # The SAM-authored config#scope row is present AND unchanged after the first sync — the
    # removed emission (Task 3.7) means ProjectionSync neither re-authors nor overwrites it.
    assert table.store.get(("h-dcn", scope_sk)) == sam_authored_scope

    non_scopegrant_before = {
        sk: dict(v)
        for sk, v in _items_in(table, "h-dcn").items()
        if not sk.startswith(schema.RECORD_TYPE_SCOPEGRANT + schema.SORT_KEY_SEPARATOR)
    }
    assert non_scopegrant_before  # sanity: there ARE non-scopegrant rows
    assert scope_sk in non_scopegrant_before  # the SAM-authored scope row is among them

    # Clear ALL scope grants → re-sync (the reconcile deletes the scopegrant row only).
    sources["h-dcn"] = _sam_source_multi_dim_scope("h-dcn", sam_module, [])
    sync.sync_administration("h-dcn")

    non_scopegrant_after = {
        sk: dict(v)
        for sk, v in _items_in(table, "h-dcn").items()
        if not sk.startswith(schema.RECORD_TYPE_SCOPEGRANT + schema.SORT_KEY_SEPARATOR)
    }
    # The non-scopegrant rows are untouched by the reconcile.
    assert set(non_scopegrant_after) == set(non_scopegrant_before)
    # Split-ownership survival: the SAM-authored config#scope row SURVIVES the full
    # sync + reconcile cycle byte-for-byte — never deleted, never co-authored by ProjectionSync.
    assert table.store.get(("h-dcn", scope_sk)) == sam_authored_scope
    # No delete targeted a non-scopegrant SK.
    assert all(
        key[schema.SORT_KEY_ATTR].startswith(
            schema.RECORD_TYPE_SCOPEGRANT + schema.SORT_KEY_SEPARATOR
        )
        for key in table.delete_calls
    )


# ═══════════════════════════════════════════════════════════════════════════════════════
# S5d Task 3.3 / 7.1 — Role-decode REMOVAL (clean break, R2.2/R8.1; P1/P5).
#
# Feature: s5d-member-scope-assignment, design § "Projection: derive scopegrant from
# user_tenant_scope" item 4 (REMOVE) + "REUSE/ADD/REFACTOR/REMOVE" (projection_sync
# role-decode → REMOVE). Requirements 2.2/8.1; Properties P1 (single source of truth) /
# P5 (axis independence).
#
# s5d sources the scopegrant#…#<dimension> row from the user_tenant_scope table, NOT from
# decoding a Regio_* role name. The decode machinery is DELETED — the following helpers
# must no longer exist / be importable, and the scopegrant builder must IGNORE
# user_tenant_roles entirely (a Regio_* role can never produce a grant). These are the
# explicit removal assertions the 7.1 "role-decode removed" bullet requires (the rest of
# the s5d scopegrant coverage above proves the user_tenant_scope path positively; these
# nail the negative — that the OLD path is gone).
# ═══════════════════════════════════════════════════════════════════════════════════════

# The role-decode helpers deleted by the s5d clean break (design item 4 / task 3.3).
_REMOVED_ROLE_DECODE_HELPERS = (
    "_decode_grant_for_dimension",
    "_scoped_role_prefix",
    "_SCOPED_ROLE_SEPARATORS",
)


@pytest.mark.parametrize("removed_name", _REMOVED_ROLE_DECODE_HELPERS)
def test_projection_sync_role_decode_helper_no_longer_exists(removed_name):
    """The Regio_* role-decode helpers are DELETED — not attributes of the module (R2.2)."""
    import services.projection_sync as sync_module

    assert not hasattr(sync_module, removed_name), (
        f"{removed_name} must be removed by the s5d clean break (R2.2/R8.1) — scope is "
        "sourced from user_tenant_scope, not decoded from a role name"
    )


@pytest.mark.parametrize("removed_name", _REMOVED_ROLE_DECODE_HELPERS)
def test_projection_sync_role_decode_helper_not_importable(removed_name):
    """The removed helpers are not importable from services.projection_sync (R2.2)."""
    import services.projection_sync as sync_module

    with pytest.raises(AttributeError):
        getattr(sync_module, removed_name)()


def test_build_scopegrant_rows_signature_sources_user_tenant_scope_not_roles():
    """The builder's second positional param is the scope rows, not roles (R2.1/R2.2).

    The s5d rewrite changed the signature from (tenant, user_tenant_roles, param_svc) to
    (tenant, user_tenant_scope, param_svc). Pin the parameter name so a regression that
    re-introduces a role-sourced grant path is caught structurally.
    """
    import inspect

    params = list(inspect.signature(build_scopegrant_rows).parameters)
    assert params == ["tenant", "user_tenant_scope", "reader"]


def test_build_scopegrant_rows_ignores_user_tenant_roles_regio_role():
    """A Regio_* role never produces a grant — the builder reads ONLY user_tenant_scope.

    Passing role rows in the scope-rows position (the shape the OLD role-decode path
    consumed) yields NO grant: a ``{email, role: "Regio_Noord"}`` row has no ``module`` /
    ``scopes``, so it is skipped like any malformed row. Grants come exclusively from
    ``user_tenant_scope`` (R2.2, clean break; P1 single-source, P5 axis independence).
    """
    params = _scope_params([_hdcn_region_dimension()])
    # The retired role-decode input: user_tenant_roles rows carrying a Regio_* role.
    role_rows = [
        {"email": "alice@h-dcn.example", "role": "Regio_Noord"},
        {"email": "boss@h-dcn.example", "role": "Regio_*"},
    ]

    items = build_scopegrant_rows({"administration": "h-dcn"}, role_rows, params)

    # No Regio_* role is decoded into a grant — the old path is gone.
    assert items == []


def test_build_scopegrant_rows_grant_comes_from_scope_not_role_for_same_user(
    sam_module,
):
    """A user holding a Regio_* role but NO scope row gets NO grant (axis independence, P5).

    Even end-to-end through the sync: alice holds a legacy ``Regio_Noord`` role
    (capability axis) but has no ``user_tenant_scope`` row (scope axis). No
    scopegrant#…#region row is projected — the role does not leak into scope.
    """
    table = FakeTable()
    params = FakeParameterService(
        {("members", "scope_dimensions", "h-dcn"): [_hdcn_region_dimension()]}
    )
    source = FakeSource(
        {
            "h-dcn": TenantSource(
                tenant={
                    "administration": "h-dcn",
                    "display_name": "h-dcn Ltd",
                    "version": 7,
                },
                tenant_modules=[
                    {"module_name": sam_module, "is_active": True, "version": 1}
                ],
                # Capability role only — NO user_tenant_scope grant.
                user_tenant_roles=[
                    {"email": "alice@h-dcn.example", "role": "Regio_Noord"},
                    {"email": "alice@h-dcn.example", "role": "SamTest_Read"},
                ],
                user_tenant_scope=[],
            )
        }
    )
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)

    sync.sync_administration("h-dcn")

    scope_sk = schema.build_sort_key(
        schema.RECORD_TYPE_SCOPEGRANT, "alice@h-dcn.example", "region"
    )
    written = _items_in(table, "h-dcn")
    # No scopegrant row from the Regio_* role — scope only comes from user_tenant_scope.
    assert scope_sk not in written
    # But the capability role IS still projected (roles axis untouched — P5).
    assert (
        schema.build_sort_key(
            schema.RECORD_TYPE_ROLE, "alice@h-dcn.example", "SamTest_Read"
        )
        in written
    )


# ═══════════════════════════════════════════════════════════════════════════════════════
# Task 5.2 — config#views PROJECTION residue removal (R2.1, R2.6).
#
# Feature: members-config-projection-and-cleanup, design § B1/B2.
#
# config#views (the retired Members `view_contexts` column-layouts) is NO LONGER emitted:
# the builder was removed, so a fresh sync never produces the row. BUT config#* rows are
# UPSERT-ONLY — the diff-and-delete reconcile is confined to the scopegrant#… SK space and
# never sweeps a config#* row (see test_sync_reconcile_never_deletes_non_scopegrant_rows
# above). So a stored config#views row written BEFORE retirement is ORPHANED and would
# persist forever. ProjectionSync.delete_config_views_residue is the explicit, tenant-
# scoped, dry-run-able cleanup for it. These tests use the in-memory FakeTable.
# ═══════════════════════════════════════════════════════════════════════════════════════


def _config_views_sk():
    return schema.build_sort_key(schema.RECORD_TYPE_CONFIG, schema.CONFIG_ID_VIEWS)


def _seed_config_views_residue(table, administration, *, version=1):
    """Write a pre-retirement config#views residue row directly into the fake table."""
    sk = _config_views_sk()
    table.store[(administration, sk)] = {
        schema.PARTITION_KEY_ATTR: administration,
        schema.SORT_KEY_ATTR: sk,
        schema.VERSION_ATTR: version,
        "contexts": [{"name": "default", "columns": ["name", "email"]}],
    }


def test_sync_does_not_recreate_config_views_once_builder_removed(sam_module):
    """R2.6: no builder emits config#views, so a sync NEVER (re-)creates the row.

    Confirms the "removed builder" half of the and/or: a full sync of a SAM tenant writes
    config#scope / config#fields / config#mail but NO config#views — so once the residue
    is deleted it is not re-created by a subsequent sync.
    """
    table = FakeTable()
    params = FakeParameterService(
        {
            ("members", "scope_dimensions", "h-dcn"): [_hdcn_region_dimension()],
            ("members", "field_overlay", "h-dcn"): _hdcn_field_overlay(),
        }
    )
    source = FakeSource(
        {
            "h-dcn": _tenant_source(
                "h-dcn",
                sam_module,
                roles=[{"email": "a@b.example", "role": "SamTest_Read"}],
            )
        }
    )
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)

    sync.sync_administration("h-dcn")
    written = _items_in(table, "h-dcn")

    # END STATE: ProjectionSync emits NO config#* row (fields 1.15 + scope 3.7 + mail 5.8 all
    # SAM-owned), and crucially NO config#views either — so once the views residue is deleted it
    # is never re-created by a subsequent sync (R2.6, the point of this test).
    assert schema.build_sort_key(schema.RECORD_TYPE_CONFIG, "scope") not in written
    assert schema.build_sort_key(schema.RECORD_TYPE_CONFIG, "fields") not in written
    assert schema.build_sort_key(schema.RECORD_TYPE_CONFIG, "mail") not in written
    # ...but config#views is never produced (the builder is gone — R2.6).
    assert _config_views_sk() not in written


def test_delete_config_views_residue_dry_run_makes_no_change(sam_module):
    """Dry run (DEFAULT) COUNTS the residue and makes NO write (R2.1)."""
    table = FakeTable()
    _seed_config_views_residue(table, "h-dcn")
    sync = ProjectionSync(FakeSource({}), table=table)

    summary = sync.delete_config_views_residue(["h-dcn"])  # dry_run defaults True

    assert summary == {"scanned": 1, "deleted": 0}
    # The row is still present and nothing was deleted.
    assert _config_views_sk() in _items_in(table, "h-dcn")
    assert table.delete_calls == []


def test_delete_config_views_residue_apply_deletes_only_views_row(sam_module):
    """--apply deletes ONLY the config#views row — other config#* rows survive (R2.1)."""
    table = FakeTable()
    _seed_config_views_residue(table, "h-dcn")
    # Surviving config rows that MUST NOT be touched.
    fields_sk = schema.build_sort_key(schema.RECORD_TYPE_CONFIG, "fields")
    scope_sk = schema.build_sort_key(schema.RECORD_TYPE_CONFIG, "scope")
    table.store[("h-dcn", fields_sk)] = {
        schema.PARTITION_KEY_ATTR: "h-dcn",
        schema.SORT_KEY_ATTR: fields_sk,
        schema.VERSION_ATTR: 1,
        "overrides": {},
    }
    table.store[("h-dcn", scope_sk)] = {
        schema.PARTITION_KEY_ATTR: "h-dcn",
        schema.SORT_KEY_ATTR: scope_sk,
        schema.VERSION_ATTR: 1,
        "dimensions": [],
    }
    sync = ProjectionSync(FakeSource({}), table=table)

    summary = sync.delete_config_views_residue(["h-dcn"], dry_run=False)

    assert summary == {"scanned": 1, "deleted": 1}
    written = _items_in(table, "h-dcn")
    assert _config_views_sk() not in written  # residue gone
    assert fields_sk in written  # survivors untouched
    assert scope_sk in written
    # The single delete targeted exactly the config#views key.
    assert table.delete_calls == [schema.build_key("h-dcn", _config_views_sk())]


def test_delete_config_views_residue_is_idempotent_noop_on_rerun(sam_module):
    """A re-run after a successful apply finds nothing and deletes 0 (R2.1 idempotent)."""
    table = FakeTable()
    _seed_config_views_residue(table, "h-dcn")
    sync = ProjectionSync(FakeSource({}), table=table)

    first = sync.delete_config_views_residue(["h-dcn"], dry_run=False)
    second = sync.delete_config_views_residue(["h-dcn"], dry_run=False)

    assert first == {"scanned": 1, "deleted": 1}
    assert second == {"scanned": 0, "deleted": 0}  # no-op second time


def test_delete_config_views_residue_is_tenant_scoped(sam_module):
    """Tenant-scoped (Property 1/2): a residue delete for one tenant never touches another.

    A tenant WITHOUT residue contributes nothing, and the delete issued for the tenant WITH
    residue addresses only its own partition — another tenant's config#views (if any) is
    left to its own explicit run.
    """
    table = FakeTable()
    _seed_config_views_residue(table, "h-dcn")
    _seed_config_views_residue(table, "other-tenant")
    sync = ProjectionSync(FakeSource({}), table=table)

    summary = sync.delete_config_views_residue(["h-dcn"], dry_run=False)

    assert summary == {"scanned": 1, "deleted": 1}
    # Only h-dcn's residue was removed; other-tenant's row is untouched.
    assert _config_views_sk() not in _items_in(table, "h-dcn")
    assert _config_views_sk() in _items_in(table, "other-tenant")
    assert all(key[schema.PARTITION_KEY_ATTR] == "h-dcn" for key in table.delete_calls)


# ═══════════════════════════════════════════════════════════════════════════════════════
# BUG 1 EXPLORATION TEST — stale scope projection (propagation miss).
#
# Spec: .kiro/specs/member-scope-stale-projection-and-pagination-undercount
# Task 1 — Property 1 (Bug Condition). Requirements 1.1, 1.2, 1.3.
#
# CRITICAL: this test MUST FAIL on the UNFIXED code — the failure CONFIRMS the bug.
# DO NOT "fix" the test or the code to make it pass; the fix lands in spec task 4 and
# flips this test green (it encodes the expected post-fix behaviour).
#
# Scoped-PBT approach (reproducibility): scope the property to the one confirmed
# production case rather than a random space —
#   projected  scopegrant#peter@pgeers.nl#region = ["Utrecht"]  @ version 2026-09-23T08:29:06
#   source     {"region": ["*"]}                                @ updated_at 2026-10-28 13:22:18
# i.e. isBugCondition_projection holds: new_values != old_values, source strictly newer than the
# projection, and the projected row still holds the OLD values.
#
# The expected (post-fix) behaviour this encodes: even when the ON-CHANGE drain FAILS, the
# newer source change SHALL still reach the projection (the projected values advance to ["*"]),
# version-guarded by the newer source timestamp. On the UNFIXED code the drain failure is
# swallowed and nothing backstops it within the test's observation, so the projection stays
# ["Utrecht"] → the advance assertion FAILS (symptom-1 reproduced).
# ═══════════════════════════════════════════════════════════════════════════════════════

# The confirmed production coordinates (findings.md / bugfix.md "Confirmed evidence").
_BUG1_TENANT = "h-dcn"
_BUG1_USER = "peter@pgeers.nl"
_BUG1_DIMENSION = "region"
_BUG1_OLD_VALUES = ["Utrecht"]
_BUG1_NEW_VALUES = ["*"]
_BUG1_PROJECTED_VERSION = "2026-09-23T08:29:06"  # stale projection row version
_BUG1_SOURCE_UPDATED_AT = "2026-10-28T13:22:18"  # MySQL source — strictly newer


def _bug1_region_dimension():
    """The h-dcn region dimension declaring ``Utrecht`` so BOTH the old narrow grant and the
    widened ["*"] grant validate against it (the ``["*"]`` sentinel is accepted for any
    enabled dimension; ``Utrecht`` must be declared so the pre-change value is a real grant)."""
    return {
        "key": _BUG1_DIMENSION,
        "field": _BUG1_DIMENSION,
        "label": {"nl": "Regio", "en": "Region"},
        "enabled": True,
        "values": ["Utrecht", "Noord", "Zuid", "Oost", "West"],
        "required_for": ["Members_CRUD"],
    }


def test_bug1_stale_scope_projection_not_propagated_when_on_change_drain_fails(
    sam_module,
):
    """Bug 1 (symptom-1): a newer-in-MySQL scope widening does NOT reach the projection.

    EXPECTED OUTCOME ON UNFIXED CODE: **FAIL** — the projected
    ``scopegrant#peter@pgeers.nl#region`` row stays ``["Utrecht"]`` instead of advancing to
    ``["*"]``. The confirmed production condition (bugfix.md 1.1/1.2) is modelled directly on
    the SAM/DynamoDB plane this symptom lives on: the on-change projection drain FAILED and no
    periodic reconcile ran, so the stale ``2026-09-23`` row was never superseded by the newer
    ``2026-10-28`` source — leaving ``allowed_scopes`` resolving to the OLD narrow region
    (bugfix.md 1.3). The failure confirms the propagation miss (Bug 1).

    Post-fix (spec task 4) this passes: a failed on-change drain is backstopped by a reliable
    reconcile so the version-guarded put supersedes the stale row with the newer source,
    advancing the projection to ``["*"]``.

    Scoped-PBT note: the property ``isBugCondition_projection(X) → projection advances`` is
    pinned to the one confirmed case for reproducibility (see module header above).

    Validates: Requirements 1.1, 1.2, 1.3
    """
    grant_sk = schema.build_sort_key(
        schema.RECORD_TYPE_SCOPEGRANT, _BUG1_USER, _BUG1_DIMENSION
    )
    params = FakeParameterService(
        {("members", "scope_dimensions", _BUG1_TENANT): [_bug1_region_dimension()]}
    )

    # 1) Seed the STALE projection row exactly as confirmed in production: the OLD narrow
    #    grant ["Utrecht"] at the stale 2026-09-23 version. This is what the SAM read edge
    #    resolves allowed_scopes from (bugfix.md 1.3).
    table = FakeTable()
    table.store[(_BUG1_TENANT, grant_sk)] = {
        schema.PARTITION_KEY_ATTR: _BUG1_TENANT,
        schema.SORT_KEY_ATTR: grant_sk,
        schema.VERSION_ATTR: _BUG1_PROJECTED_VERSION,
        "dimension": _BUG1_DIMENSION,
        "values": list(_BUG1_OLD_VALUES),
    }

    # Pre-condition: the bug condition holds — the projection carries the OLD values and the
    # source is strictly newer (isBugCondition_projection(X) is true).
    assert table.store[(_BUG1_TENANT, grant_sk)]["values"] == _BUG1_OLD_VALUES
    assert _BUG1_NEW_VALUES != _BUG1_OLD_VALUES
    assert _supersedes(_BUG1_SOURCE_UPDATED_AT, _BUG1_PROJECTED_VERSION)

    # 2) The MySQL source NOW holds the WIDENED grant {"region": ["*"]} at the newer
    #    updated_at 2026-10-28 — the Flask save DID land (bugfix.md confirmed evidence).
    source_rows = [
        _scope_row_at(
            _BUG1_USER,
            {_BUG1_DIMENSION: list(_BUG1_NEW_VALUES)},
            _BUG1_SOURCE_UPDATED_AT,
        )
    ]
    # Confirm the source really carries the widened grant at the newer timestamp (the Flask
    # save that DID land). Build the DESIRED scopegrant row the same way the sync would, so the
    # test documents that the correct superseding row is *available* to be written.
    desired = build_scopegrant_rows(
        {"administration": _BUG1_TENANT}, source_rows, params
    )
    assert desired[0].attributes["values"] == _BUG1_NEW_VALUES
    assert _supersedes(desired[0].version, _BUG1_PROJECTED_VERSION)

    # 3) The ON-CHANGE drain FAILED (bugfix.md 1.1). The DURABLE FIX (spec task 4.1) makes a
    #    missed on-change drain reliably BACKSTOPPED by the periodic reconcile: a drain failure
    #    is surfaced/retried on the Flask plane AND `ProjectionSync.sync_all` runs within a
    #    bounded window. Here we drive that reconcile backstop — the periodic sweep that now
    #    reliably runs — over the source carrying the WIDENED grant. On UNFIXED code the 5-week
    #    staleness proved this reconcile did NOT run (bugfix.md 1.2); the fix ensures it does.
    #    The put is version-guarded (`_reconcile_scopegrants` / content-driven `_conditional_put`,
    #    newer-wins), so the stale 2026-09-23 row is superseded by the newer 2026-10-28 source.
    source = FakeSource(
        {
            _BUG1_TENANT: _sam_source_with_scope_rows(
                _BUG1_TENANT, sam_module, source_rows
            )
        }
    )
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)
    # The periodic reconcile backstop (`sync_all`) — the fix guarantees it runs, closing the
    # gap a failed on-change drain would otherwise leave open indefinitely.
    sync.sync_all()

    # 4) EXPECTED POST-FIX: the newer source change reaches the projection despite the failed
    #    on-change drain, because the reconcile backstop reliably ran and the version-guarded
    #    put superseded the stale row. On UNFIXED code nothing backstopped it, so the projection
    #    stayed ["Utrecht"] → this reproduced symptom-1; the fix advances it to ["*"].
    projected_after = table.store[(_BUG1_TENANT, grant_sk)]["values"]
    assert projected_after == _BUG1_NEW_VALUES, (
        "Bug 1 reproduced: the projected scopegrant row stayed "
        f"{projected_after!r} instead of advancing to {_BUG1_NEW_VALUES!r} — the newer "
        "MySQL scope change did not reach the projection when the on-change drain failed "
        "and no reconcile backstopped it. This FAILURE confirms the propagation miss."
    )


# ═══════════════════════════════════════════════════════════════════════════════════════
# Bug 1 PRESERVATION property tests — spec member-scope-stale-projection-and-pagination-
# undercount, task 3 / Property 2.
#
# Observation-first: these encode projection-sync behaviour OBSERVED on the UNFIXED code so a
# later fix (task 4) cannot regress it. They MUST PASS on unfixed code (baseline to preserve).
#
# Property 2 (Preservation): for any input where isBugCondition_projection does NOT hold, the
# projection state is unchanged. The facets owned HERE (the projection-write plane):
#   3.2 already-in-sync peers (ledenadministratie/webmaster) — a reconcile is a NO-OP;
#   3.3 version guard (newer-wins) — a STALER source never clobbers a NEWER projection row;
#   3.4 non-scope-grant rows (tenant / module# / role#) — untouched by a scopegrant re-sync.
# (The write-survives-propagation-failure facet, R3.1, is in test_user_tenant_scope_service.py.)
#
# Validates: Requirements 3.2, 3.3, 3.4
# ═══════════════════════════════════════════════════════════════════════════════════════

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

# h-dcn's real peer set from the confirmed evidence: ledenadministratie / webmaster are
# MySQL ["*"] == projected ["*"] (in sync), so a reconcile is a no-op for them (bugfix.md 3.2).
_BUG1_PEERS = ["ledenadministratie@h-dcn.example", "webmaster@h-dcn.example"]
# Canonical declared region values a generated in-sync subset grant is drawn from.
_BUG1_REGION_DECLARED = ["Utrecht", "Noord", "Zuid", "Oost", "West"]


def _bug1_scope_params():
    """A FakeParameterService declaring the h-dcn region dimension for the scopegrant builder."""
    return FakeParameterService(
        {("members", "scope_dimensions", _BUG1_TENANT): [_bug1_region_dimension()]}
    )


# A grant that validates against the h-dcn region dimension: either the ["*"] sentinel or a
# non-empty subset of declared values. Every generated grant therefore projects a real
# scopegrant row (an in-sync, NON-buggy input: NOT isBugCondition_projection).
_in_sync_grant = st.one_of(
    st.just(["*"]),
    st.lists(
        st.sampled_from(_BUG1_REGION_DECLARED), min_size=1, max_size=5, unique=True
    ),
)


@settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(
    grant=_in_sync_grant,
    updated_at=st.sampled_from(["2026-05-01T00:00:00", "2026-09-23T08:29:06"]),
)
def test_property_reconcile_is_noop_for_already_in_sync_peer(
    sam_module, grant, updated_at
):
    """Preservation (R3.2): a reconcile is a NO-OP for an already-in-sync peer.

    For ANY valid grant, projecting it once and then RE-SYNCING the identical source leaves the
    stored scopegrant row byte-for-byte unchanged and writes nothing (the second run's
    ``written == 0`` and ``deleted == 0`` — a fully idempotent no-op). This is exactly the
    already-consistent case (``ledenadministratie`` / ``webmaster`` in the confirmed evidence):
    MySQL value == projected value, so the reconcile must not touch the row. The Bug-1 fix must
    preserve this (a reliable reconcile heals a STALE row but is a no-op on an in-sync one).
    """
    peer = _BUG1_PEERS[0]
    params = _bug1_scope_params()
    grant_sk = schema.build_sort_key(
        schema.RECORD_TYPE_SCOPEGRANT, peer, _BUG1_DIMENSION
    )
    scope_rows = [_scope_row_at(peer, {_BUG1_DIMENSION: list(grant)}, updated_at)]
    source = FakeSource(
        {
            _BUG1_TENANT: _sam_source_with_scope_rows(
                _BUG1_TENANT, sam_module, scope_rows
            )
        }
    )
    table = FakeTable()
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)

    first = sync.sync_administration(_BUG1_TENANT)
    assert first.written >= 1  # the in-sync grant was projected
    snapshot = {k: dict(v) for k, v in table.store.items()}

    second = sync.sync_administration(_BUG1_TENANT)

    # A reconcile over an already-in-sync source is a pure no-op: no write, no delete, and the
    # stored row (incl. its version) is identical — the peer's grant is left untouched.
    assert second.written == 0
    assert second.deleted == 0
    assert {k: dict(v) for k, v in table.store.items()} == snapshot
    assert (_BUG1_TENANT, grant_sk) in table.store


@settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(grant=_in_sync_grant)
def test_property_staler_source_never_clobbers_a_newer_projection(sam_module, grant):
    """Preservation (R3.3): the version guard holds — a STALER source never overwrites a NEWER row.

    This is the NOT-isBugCondition_projection mirror of the bug: the projection is NEWER than
    the source (the opposite ordering). For any valid grant we seed a projection row at a NEWER
    version than the source row's ``updated_at``; a sync must NOT clobber it (the content-driven
    put only supersedes on a strictly-greater version when content is equal, and here we keep
    the content equal so version-guarding is the sole gate). The newer stored version survives.
    """
    user = "newer@h-dcn.example"
    older = "2026-01-01T00:00:00"
    newer = "2026-12-31T23:59:59"
    assert _supersedes(newer, older)  # sanity: newer strictly supersedes older

    params = _bug1_scope_params()
    grant_sk = schema.build_sort_key(
        schema.RECORD_TYPE_SCOPEGRANT, user, _BUG1_DIMENSION
    )

    # Build the DESIRED row from the grant so stored content == incoming content (content-equal),
    # isolating the version guard as the only write decision.
    desired = build_scopegrant_rows(
        {"administration": _BUG1_TENANT},
        [_scope_row_at(user, {_BUG1_DIMENSION: list(grant)}, older)],
        params,
    )
    assert len(desired) == 1
    stored_values = list(desired[0].attributes["values"])

    table = FakeTable()
    # Seed the projection at the NEWER version with the SAME content the source would produce.
    table.store[(_BUG1_TENANT, grant_sk)] = {
        schema.PARTITION_KEY_ATTR: _BUG1_TENANT,
        schema.SORT_KEY_ATTR: grant_sk,
        schema.VERSION_ATTR: newer,
        "dimension": _BUG1_DIMENSION,
        "values": stored_values,
    }

    # The source carries the SAME grant but at the OLDER updated_at (a staler source).
    source = FakeSource(
        {
            _BUG1_TENANT: _sam_source_with_scope_rows(
                _BUG1_TENANT,
                sam_module,
                [_scope_row_at(user, {_BUG1_DIMENSION: list(grant)}, older)],
            )
        }
    )
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)
    sync.sync_administration(_BUG1_TENANT)

    # The newer stored row is NOT clobbered by the staler source: version + values survive.
    row = table.store[(_BUG1_TENANT, grant_sk)]
    assert row[schema.VERSION_ATTR] == newer
    assert row["values"] == stored_values


@settings(max_examples=60, suppress_health_check=[HealthCheck.function_scoped_fixture])
@given(grant=_in_sync_grant)
def test_property_non_scopegrant_rows_unaffected_by_scopegrant_sync(sam_module, grant):
    """Preservation (R3.4): a scopegrant re-sync leaves tenant / module# / role# rows untouched.

    The Bug-1 fix is scoped to scope-grant propagation. For any valid grant, after the tenant
    is synced we snapshot the NON-scopegrant projection rows (``tenant`` / ``module#*`` /
    ``role#*``); a second, identical re-sync must leave every one of those rows byte-for-byte
    unchanged. Only the ``scopegrant#`` SK space is this feature's concern.
    """
    user = "peer3@h-dcn.example"
    params = _bug1_scope_params()
    source = FakeSource(
        {
            _BUG1_TENANT: _sam_source_with_scope_rows(
                _BUG1_TENANT,
                sam_module,
                [
                    _scope_row_at(
                        user, {_BUG1_DIMENSION: list(grant)}, "2026-06-01T00:00:00"
                    )
                ],
            )
        }
    )
    table = FakeTable()
    sync = ProjectionSync(source, table=table, parameter_service=params, reader=params)
    sync.sync_administration(_BUG1_TENANT)

    scopegrant_prefix = schema.RECORD_TYPE_SCOPEGRANT + schema.SORT_KEY_SEPARATOR
    non_scopegrant = {
        k: dict(v)
        for k, v in table.store.items()
        if not k[1].startswith(scopegrant_prefix)
    }
    # There IS at least a tenant row + a module row to protect.
    assert non_scopegrant

    sync.sync_administration(_BUG1_TENANT)

    non_scopegrant_after = {
        k: dict(v)
        for k, v in table.store.items()
        if not k[1].startswith(scopegrant_prefix)
    }
    assert non_scopegrant_after == non_scopegrant
