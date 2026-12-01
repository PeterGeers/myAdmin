"""Unit tests for backend/scripts/check_projection_config_authorship.py.

Pins the split-ownership contract (Req 11.1/11.2): ``config#scope`` / ``config#fields`` /
``config#mail`` are authored by the SAM plane only. Flask code may IMPORT the
``build_config_*_row`` builders (facade contract, builder/round-trip tests, one-off
migrations) but must never CALL them — a call from Flask code re-creates the two-writer
split-brain this guard exists to stop.
"""

import sys
import textwrap
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent / "scripts"))

import check_projection_config_authorship as guard

pytestmark = pytest.mark.unit


class TestCheckFile:
    """Detection of config#* builder CALLS in one file."""

    def test_import_only_is_clean(self, tmp_path):
        f = tmp_path / "reader.py"
        f.write_text(
            "from services._projection_config_builders import build_config_fields_row\n",
            encoding="utf-8",
        )
        assert guard.check_file(f) == []

    def test_direct_call_is_a_violation(self, tmp_path):
        f = tmp_path / "writer.py"
        f.write_text(
            textwrap.dedent(
                """
                from services._projection_config_builders import build_config_fields_row

                def emit(tenant):
                    return build_config_fields_row(tenant)
                """
            ),
            encoding="utf-8",
        )
        violations = guard.check_file(f)
        assert len(violations) == 1, violations
        assert "build_config_fields_row" in violations[0]
        assert "sole author" in violations[0].lower()
        assert "steering 39" in violations[0]

    def test_attribute_call_is_a_violation(self, tmp_path):
        f = tmp_path / "writer.py"
        f.write_text(
            "import services._projection_config_builders as builders\n"
            "item = builders.build_config_scope_row(tenant)\n",
            encoding="utf-8",
        )
        violations = guard.check_file(f)
        assert any("build_config_scope_row" in v for v in violations), violations

    def test_every_sam_owned_builder_is_covered(self, tmp_path):
        for builder in sorted(guard.CONFIG_ROW_BUILDERS):
            f = tmp_path / f"{builder}.py"
            f.write_text(f"item = {builder}(tenant)\n", encoding="utf-8")
            assert guard.check_file(f), builder

    def test_unrelated_builder_call_is_clean(self, tmp_path):
        f = tmp_path / "sync.py"
        f.write_text(
            "from services.projection_builder import build_projection_items\n"
            "items = build_projection_items(tenant, [], [])\n",
            encoding="utf-8",
        )
        assert guard.check_file(f) == []

    def test_allow_listed_file_is_skipped(self, tmp_path):
        f = tmp_path / "sanctioned.py"
        f.write_text("item = build_config_mail_row(tenant)\n", encoding="utf-8")
        rel = f.as_posix().replace("\\\\", "/").lstrip("./")
        assert guard.check_file(f, {rel}) == []

    def test_unparseable_file_is_not_this_guards_finding(self, tmp_path):
        f = tmp_path / "broken.py"
        f.write_text("def broken(:\n", encoding="utf-8")
        assert guard.check_file(f) == []


class TestScanDirectory:
    """Tree scanning, including the baseline that the real tree is clean."""

    def test_repo_tree_has_no_config_builder_calls(self):
        assert guard.scan_directory(guard.DEFAULT_SCAN_ROOT) == []

    def test_finds_a_planted_violation(self, tmp_path):
        (tmp_path / "nested").mkdir()
        (tmp_path / "nested" / "rogue.py").write_text(
            "item = build_config_fields_row(tenant)\n", encoding="utf-8"
        )
        violations = guard.scan_directory(tmp_path)
        assert len(violations) == 1, violations
        assert "rogue.py" in violations[0]

    def test_skips_pycache(self, tmp_path):
        cache = tmp_path / "__pycache__"
        cache.mkdir()
        (cache / "stale.py").write_text(
            "item = build_config_mail_row(t)\n", encoding="utf-8"
        )
        assert guard.scan_directory(tmp_path) == []


class TestCli:
    """Exit-code contract for the CI wiring."""

    def test_default_scan_passes(self):
        assert guard.main([]) == 0

    def test_bad_path_fails(self, tmp_path):
        f = tmp_path / "rogue.py"
        f.write_text("item = build_config_scope_row(t)\n", encoding="utf-8")
        assert guard.main([str(f)]) == 1

    def test_clean_directory_passes(self, tmp_path):
        (tmp_path / "ok.py").write_text("x = 1\n", encoding="utf-8")
        assert guard.main([str(tmp_path)]) == 0

    def test_missing_scan_root_is_an_error(self, tmp_path, monkeypatch):
        monkeypatch.setattr(guard, "DEFAULT_SCAN_ROOT", tmp_path / "does-not-exist")
        assert guard.main([]) == 2
