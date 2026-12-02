"""Unit tests for scripts/dead_code_scan.py (dead-code scan wrapper).

Pins the two defects the wrapper closes (2026-12-01):
  1. **binary** — vulture lives in `backend/.venv` (pinned `vulture==2.16`), not the root
     `.venv` / PATH, so the prompt's bare `vulture ...` failed depending on the active venv;
  2. **scope** — `vulture sam` walks `sam/tests`, and pytest fixtures emit 100%-confidence
     `unused variable` hits that are NOT dead source (341 raw vs 0 real in the canonical scope).
"""

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

_ROOT = Path(__file__).resolve().parents[3]
_SCRIPT = _ROOT / "scripts" / "dead_code_scan.py"


def _load_scanner():
    spec = importlib.util.spec_from_file_location("dead_code_scan", _SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


scan = _load_scanner()


def _stdout(*lines):
    return "\n".join(lines) + "\n"


def test_parse_keeps_source_and_drops_tests_and_build_copies():
    out = _stdout(
        "backend/src/app.py:12: unused function 'orphan' (90% confidence)",
        "sam/tests/test_a.py:3: unused variable 'commit' (100% confidence)",
        "sam/members/.aws-sam/build/app.py:9: unused import 'boto3' (100% confidence)",
    )
    findings, excluded = scan.parse_findings(out, include_tests=False)
    assert [f[0] for f in findings] == ["backend/src/app.py"]
    assert findings[0][1] == 12
    assert excluded == 2


def test_include_tests_keeps_test_hits_but_still_drops_build_copies():
    out = _stdout(
        "sam/tests/test_a.py:3: unused variable 'commit' (100% confidence)",
        "sam/members/.aws-sam/build/app.py:9: unused import 'boto3' (100% confidence)",
    )
    findings, excluded = scan.parse_findings(out, include_tests=True)
    assert [f[0] for f in findings] == ["sam/tests/test_a.py"]
    assert excluded == 1


def test_parse_ignores_non_finding_lines():
    out = _stdout("", "Usage: vulture [options] [PATH ...]", "  12: not a finding")
    assert scan.parse_findings(out, include_tests=False) == ([], 0)


def test_plane_scope_is_source_only_by_default():
    for name, plane in scan.PLANES.items():
        for target in plane["targets"]:
            assert "tests" not in target, (name, target)
        assert plane["test_targets"], name
        assert "__pycache__" in plane["exclude"], name


def test_backend_scope_uses_the_whitelist_and_skips_validate_pattern():
    assert "backend/vulture_whitelist.py" in scan.PLANES["backend"]["targets"]
    assert "validate_pattern" in scan.PLANES["backend"]["exclude"]


def test_sam_scope_excludes_the_sam_build_tree():
    assert ".aws-sam" in scan.PLANES["sam"]["exclude"]


def test_resolve_prefers_the_backend_venv(tmp_path, monkeypatch):
    binary = tmp_path / "backend" / ".venv" / "bin" / "vulture"
    binary.parent.mkdir(parents=True)
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    binary.chmod(0o755)
    monkeypatch.setattr(scan, "_ROOT", tmp_path)
    monkeypatch.setattr(scan.shutil, "which", lambda _name: None)
    assert scan.resolve_vulture() == str(binary)


def test_resolve_falls_back_to_path(tmp_path, monkeypatch):
    monkeypatch.setattr(scan, "_ROOT", tmp_path)
    monkeypatch.setattr(scan.shutil, "which", lambda _name: "/usr/bin/vulture")
    assert scan.resolve_vulture() == "/usr/bin/vulture"


def test_main_errors_when_vulture_is_missing(monkeypatch, capsys):
    monkeypatch.setattr(scan, "resolve_vulture", lambda: None)
    assert scan.main([]) == 2
    assert "vulture not found" in capsys.readouterr().err


def test_main_reports_a_clean_scan(monkeypatch, capsys):
    monkeypatch.setattr(scan, "resolve_vulture", lambda: "/fake/vulture")
    monkeypatch.setattr(scan, "scan_plane", lambda *a, **k: ([], 0, ""))
    assert scan.main([]) == 0
    assert "TOTAL: 0" in capsys.readouterr().out


def test_main_fails_on_findings(monkeypatch, capsys):
    monkeypatch.setattr(scan, "resolve_vulture", lambda: "/fake/vulture")

    def one_finding_in_sam(binary, name, *args, **kwargs):
        if name == "sam":
            return [("sam/x.py", 1, "unused")], 0, ""
        return [], 0, ""

    monkeypatch.setattr(scan, "scan_plane", one_finding_in_sam)
    assert scan.main([]) == 1
    assert "TOTAL: 1" in capsys.readouterr().out


def test_show_binary_prints_the_resolved_path(monkeypatch, capsys):
    monkeypatch.setattr(scan, "resolve_vulture", lambda: "/fake/vulture")
    monkeypatch.setattr(
        scan.subprocess,
        "run",
        lambda *a, **k: type("R", (), {"stdout": "vulture 2.16"})(),
    )
    assert scan.main(["--show-binary"]) == 0
    assert "/fake/vulture" in capsys.readouterr().out
