"""
Spec 21 Task 1.3 -- unit tests for the pre-deploy SCOPE-VOCABULARY AUDIT
(``scripts/audit_scope_slug_vocabulary.py``), the gate that must be green BEFORE the load-time
validator reaches an environment (R7.1).

Two layers, mirroring the sibling ``test_scan_membership_type_integrity.py``:

1. **Pure classification** (``classify_values`` / ``duplicate_groups`` / ``slug_collisions`` /
   ``audit_dimension`` / ``audit_tenant``) over the design's worked-example table and its four
   failure classes: valid, lossy, canonical duplicate, slug collision. No AWS, no boto3.
2. **The live driver + exit-code contract** (``_fetch_scope_row`` / ``_resolve_rows`` /
   ``audit_tenants`` / ``_print_summary`` / ``main``) over an in-memory ``FakeTable`` -- no mocking
   of the read mechanics, per steering 39's round-trip rule, proving 0 = PASS / 1 = FAIL / 2 = could
   not run.

**Validates: Requirements 1.3, 2.1, 2.2, 2.3, 7.1**
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys

import pytest

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
_BACKEND_SRC = os.path.join(_REPO_ROOT, "backend", "src")
if _BACKEND_SRC not in sys.path:
    sys.path.insert(0, _BACKEND_SRC)


def _load_audit_module():
    """Load the audit script from ``scripts/`` (it is not part of an importable package)."""
    path = os.path.join(_REPO_ROOT, "scripts", "audit_scope_slug_vocabulary.py")
    spec = importlib.util.spec_from_file_location("audit_scope_slug_vocabulary", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


audit = _load_audit_module()

from services import projection_schema as schema

_SCOPE_SK = schema.build_sort_key(schema.RECORD_TYPE_CONFIG, schema.CONFIG_ID_SCOPE)

#: A clean h-dcn-shaped vocabulary (design §4 worked table).
_GOOD_DIMS = [
    {
        "key": "region",
        "field": "region",
        "enabled": True,
        "values": ["Noord Holland", "Zuid-Holland", "Groningen/Drenthe", "Caf\u00e9", "jan/katrel piet"],
    }
]


# ═══════════════════════════════════════════════════════════════════════════════════════════
# 1. Pure classification -- the four classes the audit must tell apart
# ═══════════════════════════════════════════════════════════════════════════════════════════


@pytest.mark.unit
def test_valid_vocabulary_is_clean_and_reports_every_value():
    result = audit.audit_tenant("h-dcn", _GOOD_DIMS)
    assert result.clean, result.findings
    assert result.findings == ()
    assert len(result.dimensions) == 1
    dim = result.dimensions[0]
    assert dim.key == "region" and dim.field == "region" and dim.enabled
    assert [v.slug for v in dim.verdicts] == [
        "noord-holland", "zuid-holland", "groningen-drenthe", "cafe", "jan-katrel-piet",
    ]
    assert all(v.addressable and v.problem is None for v in dim.verdicts)


@pytest.mark.unit
def test_lossy_value_is_a_blocking_finding_naming_the_value():
    result = audit.audit_tenant("h-dcn", [{"key": "region", "enabled": True, "values": ["\u00d8st"]}])
    assert not result.clean
    dim = result.dimensions[0]
    assert dim.verdicts[0].slug is None and not dim.verdicts[0].addressable
    assert "\u00d8st" in result.findings[0]
    assert "cannot be used as an email address part" in result.findings[0]


@pytest.mark.unit
def test_canonical_duplicate_is_reported_separately_from_a_collision():
    # One scope, two spellings: canon-equal (the load-time duplicate check rejects it).
    result = audit.audit_tenant(
        "h-dcn", [{"key": "region", "enabled": True, "values": ["Noord Holland", "Noord-Holland"]}]
    )
    dim = result.dimensions[0]
    assert dim.duplicate_groups == (("noord holland", ("Noord Holland", "Noord-Holland")),)
    assert dim.collisions == (("noord-holland", ("Noord Holland", "Noord-Holland")),)
    assert len(dim.findings) == 2      # both the duplicate AND the collision are named


@pytest.mark.unit
def test_slug_collision_is_reported_for_distinct_scopes_that_share_a_mailbox():
    # Distinct canons, one slug -- the DD-9 case the FUNCTION can never detect.
    result = audit.audit_tenant(
        "h-dcn", [{"key": "region", "enabled": True, "values": ["Nord & Zuid", "Nord Zuid"]}]
    )
    dim = result.dimensions[0]
    assert dim.duplicate_groups == ()          # not the same canon
    assert dim.collisions == (("nord-zuid", ("Nord & Zuid", "Nord Zuid")),)
    assert len(dim.findings) == 1


@pytest.mark.unit
def test_underscore_vs_space_is_a_collision_although_the_canons_differ():
    # ``_`` is not a canon separator, so the canons differ -- but both slug to noord-holland.
    result = audit.audit_tenant(
        "h-dcn", [{"key": "region", "enabled": True, "values": ["Noord_Holland", "Noord Holland"]}]
    )
    dim = result.dimensions[0]
    assert dim.duplicate_groups == ()
    assert [slug for slug, _ in dim.collisions] == ["noord-holland"]


@pytest.mark.unit
def test_a_disabled_dimension_is_reported_but_never_blocks():
    result = audit.audit_tenant(
        "h-dcn",
        [{"key": "retired", "enabled": False, "values": ["!!!", "\u00d8st"]}],
    )
    assert result.clean, "a disabled dimension is a no-op: its vocabulary must not block the gate"
    dim = result.dimensions[0]
    assert dim.enabled is False
    assert all(not v.addressable for v in dim.verdicts)   # still REPORTED for information


@pytest.mark.unit
def test_an_enabled_dimension_without_values_is_a_finding():
    result = audit.audit_tenant("h-dcn", [{"key": "region", "enabled": True, "values": []}])
    assert result.findings == ("an enabled dimension declares no values",)


@pytest.mark.unit
def test_a_tenant_without_dimensions_is_clean_and_tenant_wide():
    assert audit.audit_tenant("empty-tenant", []).clean


@pytest.mark.unit
def test_tenant_report_denormalises_every_dimension_for_the_json_sink():
    report = audit.audit_tenant("h-dcn", _GOOD_DIMS).as_dict()
    assert report["tenant_id"] == "h-dcn" and report["clean"] is True
    assert report["findings"] == []
    assert report["dimensions"][0]["values"][0] == {
        "value": "Noord Holland",
        "canonical": "noord holland",
        "slug": "noord-holland",
        "problem": None,
    }


# ═══════════════════════════════════════════════════════════════════════════════════════════
# 2. The driver: read -> classify -> report -> exit code
# ═══════════════════════════════════════════════════════════════════════════════════════════


class FakeTable:
    """An in-memory stand-in for the boto3 table: ``get_item`` + paginated ``scan``."""

    def __init__(self, rows: dict[str, list[dict]] | None = None, scan_pages: list[list[dict]] | None = None):
        self._rows = rows or {}
        self._pages = scan_pages or []

    def get_item(self, *, Key, ConsistentRead=False):
        assert ConsistentRead is True, "the gate must not pass on a stale view"
        tenant_id = Key[schema.PARTITION_KEY_ATTR]
        sort_key = Key[schema.SORT_KEY_ATTR]
        assert sort_key == _SCOPE_SK
        dims = self._rows.get(tenant_id)
        return {"Item": {"dimensions": dims}} if dims is not None else {}

    def scan(self, **kwargs):
        assert kwargs["ExpressionAttributeNames"]["#sk"] == schema.SORT_KEY_ATTR
        page = self._pages.pop(0) if self._pages else []
        response = {"Items": page}
        if self._pages:
            response["LastEvaluatedKey"] = {"stub": 1}
        return response


@pytest.mark.unit
def test_fetch_scope_row_reads_the_config_scope_item_strongly_consistent():
    table = FakeTable({"h-dcn": _GOOD_DIMS})
    row = audit._fetch_scope_row(table, "h-dcn")
    assert audit._raw_dimensions(row) == tuple(_GOOD_DIMS)
    assert audit._fetch_scope_row(table, "nobody") is None
    assert audit._raw_dimensions(None) == ()


@pytest.mark.unit
def test_audit_tenants_reports_per_tenant_and_summarises(capsys):
    rows = [("h-dcn", tuple(_GOOD_DIMS)), ("broken", ({"key": "team", "values": ["\u00d8st"]},))]
    results = audit.audit_tenants(rows)
    assert [r.tenant_id for r in results] == ["h-dcn", "broken"]
    assert results[0].clean and not results[1].clean

    out = io.StringIO()
    exit_code = audit._print_summary(results, out=out)
    summary = out.getvalue()
    assert exit_code == 1                       # FAIL is blocking
    assert "FAIL (BLOCKING)" in summary and "broken" in summary
    assert "PUT /members/config/scope" in summary


@pytest.mark.unit
def test_print_summary_passes_when_every_tenant_is_clean():
    out = io.StringIO()
    exit_code = audit._print_summary([audit.audit_tenant("h-dcn", _GOOD_DIMS)], out=out)
    assert exit_code == 0 and "PASS" in out.getvalue()


@pytest.mark.unit
def test_discovery_paginates_and_keeps_only_config_scope_partitions():
    table = FakeTable(
        scan_pages=[
            [
                {schema.PARTITION_KEY_ATTR: "b-tenant", schema.SORT_KEY_ATTR: _SCOPE_SK},
                {schema.PARTITION_KEY_ATTR: "ignored", schema.SORT_KEY_ATTR: "config#fields"},
            ],
            [{schema.PARTITION_KEY_ATTR: "a-tenant", schema.SORT_KEY_ATTR: _SCOPE_SK}],
        ]
    )
    assert audit._discover_tenants_with_scope_rows(table) == ["a-tenant", "b-tenant"]


@pytest.mark.unit
def test_main_exits_zero_on_a_clean_tenant_and_writes_the_json_report(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(audit, "_build_table", lambda **kwargs: FakeTable({"h-dcn": _GOOD_DIMS}))
    report_path = tmp_path / "reports" / "audit.json"
    exit_code = audit.main(["--tenant", "h-dcn", "--json", str(report_path)])
    assert exit_code == 0
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["verdict"] == "pass" and report["tenant_count"] == 1
    assert report["tenants"][0]["dimensions"][0]["key"] == "region"


@pytest.mark.unit
def test_main_exits_one_and_names_the_offender_on_a_colliding_tenant(monkeypatch, capsys):
    monkeypatch.setattr(
        audit, "_build_table", lambda **kwargs: FakeTable({"h-dcn": [{"key": "region", "values": ["Nord & Zuid", "Nord Zuid"]}]})
    )
    assert audit.main(["--tenant", "h-dcn"]) == 1
    assert "FAIL (BLOCKING)" in capsys.readouterr().out


@pytest.mark.unit
def test_main_exits_two_when_the_table_cannot_be_resolved(monkeypatch, capsys):
    def _boom(**kwargs):
        raise RuntimeError("GOVERNANCE_PROJECTION_TABLE is missing")

    monkeypatch.setattr(audit, "_build_table", _boom)
    assert audit.main(["--tenant", "h-dcn"]) == 2
    assert "AUDIT CANNOT RUN" in capsys.readouterr().err


@pytest.mark.unit
def test_main_fixture_mode_needs_no_aws(monkeypatch, tmp_path, capsys):
    def _boom(**kwargs):   # proves the fixture path never builds a table
        raise AssertionError("_build_table must not be called in --from-fixture mode")

    monkeypatch.setattr(audit, "_build_table", _boom)
    path = tmp_path / "scope.json"
    path.write_text(json.dumps({"tenant_id": "h-dcn", "dimensions": _GOOD_DIMS}), encoding="utf-8")
    assert audit.main(["--from-fixture", str(path)]) == 0
    assert "PASS" in capsys.readouterr().out


@pytest.mark.unit
def test_main_fixture_mode_reads_a_multi_tenant_export(tmp_path):
    path = tmp_path / "tenants.json"
    payload = {"tenants": {"a": {"dimensions": _GOOD_DIMS}, "b": [{"key": "region", "values": ["\u00d8st"]}]}}
    path.write_text(json.dumps(payload), encoding="utf-8")
    assert audit.main(["--from-fixture", str(path)]) == 1     # 'b' is unaddressable


@pytest.mark.unit
def test_load_fixture_rejects_a_shape_it_cannot_read(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps({"nothing": 1}), encoding="utf-8")
    with pytest.raises(ValueError):
        audit._load_fixture(str(path))
    assert audit.main(["--from-fixture", str(path)]) == 2      # surfaced as "could not run"
