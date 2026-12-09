"""Unit tests for the file-length ceiling guard.

``backend/scripts/check_file_length_ceiling.py`` exists because the 800-line ceiling was only ever
MEASURED (``prompt-code-quality.md`` dimension 1) and never enforced: ``code-quality-fixes-2026-12-01``
task 14 drove the tree to zero files > 800 on 2026-12-03, and by 2026-12-09 one file had already
reopened it (``sam/members/domain/execute_and_deliver.py``, 802 lines) with nothing failing.

Each test pins one rule the guard must keep: the exact 800/801 boundary, the ``wc -l`` counting
semantics, the "source file" classification (so tests and build output are never counted), the
allow-list contract (empty at ship, and a stale exemption fails), the CLI/exit-code contract, and a
real-tree sweep so a future 801-line file fails ``pytest`` too.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_REPO_ROOT / "backend" / "scripts"))

from check_file_length_ceiling import (
    ALLOW_LIST,
    CEILING,
    EXCLUDED_FILENAMES,
    PRUNED_DIRS,
    SCAN_ROOTS,
    TEST_PATTERNS,
    check_paths,
    count_lines,
    is_source_file,
    main,
    plane_of,
    report,
    scan,
    stale_allow_list,
)


def _write(path: Path, line_count: int, *, trailing_newline: bool = True) -> Path:
    """Write ``line_count`` newline-terminated lines (or one fewer newline at EOF)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n".join(["x = 1"] * line_count)
    path.write_text(body + ("\n" if trailing_newline else ""), encoding="utf-8")
    return path


def _make_roots(root: Path) -> None:
    """Create the three scanned roots so full-scan mode does not fail on a missing root."""
    for rel in SCAN_ROOTS:
        (root / rel).mkdir(parents=True, exist_ok=True)


class TestCountLines:
    """``wc -l`` semantics — the guard and the scan must never disagree by one."""

    def test_counts_newline_terminated_lines(self, tmp_path: Path) -> None:
        assert count_lines(_write(tmp_path / "a.py", 3)) == 3

    def test_final_line_without_newline_does_not_count(self, tmp_path: Path) -> None:
        path = _write(tmp_path / "a.py", 4, trailing_newline=False)
        assert count_lines(path) == 3  # wc -l agrees: 3 newlines

    def test_empty_file_is_zero(self, tmp_path: Path) -> None:
        path = tmp_path / "empty.py"
        path.write_text("", encoding="utf-8")
        assert count_lines(path) == 0

    def test_crlf_still_counted(self, tmp_path: Path) -> None:
        path = tmp_path / "a.py"
        path.write_bytes(b"x = 1\r\nx = 2\r\n")
        assert count_lines(path) == 2


class TestBoundary:
    """P1 — a file is a violation iff it exceeds 800 lines."""

    def test_exactly_at_ceiling_passes(self, tmp_path: Path) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "backend/src/at.py", CEILING)
        assert scan(tmp_path) == []

    def test_one_over_ceiling_fails(self, tmp_path: Path) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "backend/src/over.py", CEILING + 1)
        violations = scan(tmp_path)
        assert [v.path for v in violations] == ["backend/src/over.py"]
        assert violations[0].lines == CEILING + 1
        assert violations[0].overage == 1
        assert violations[0].plane == "backend"

    def test_far_over_ceiling_fails(self, tmp_path: Path) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "frontend/src/Over.tsx", 1200)
        violations = scan(tmp_path)
        assert len(violations) == 1
        assert violations[0].plane == "frontend"

    def test_800_without_trailing_newline_passes(self, tmp_path: Path) -> None:
        # 800 physical lines, last one unterminated -> 799 by wc -l, exactly like the scan.
        _make_roots(tmp_path)
        _write(tmp_path / "backend/src/edge.py", 800, trailing_newline=False)
        assert scan(tmp_path) == []


class TestClassification:
    """D2 — "source file" is defined once, and tests / build output are never counted."""

    @pytest.mark.parametrize(
        "rel_path",
        [
            "backend/tests/unit/test_big.py",
            "backend/src/routes/tests/fixture.py",
            "sam/members/tests/test_big.py",
            "frontend/src/components/__tests__/big.test.tsx",
            "frontend/src/components/__mocks__/bigMock.tsx",
            "frontend/src/components/Big.test.tsx",
            "frontend/src/components/Big.spec.ts",
            "frontend/src/types/big.d.ts",
            "backend/src/routes/__init__.py",
            "backend/src/conftest.py",
            "backend/src/test_helper.py",
            "backend/src/helper_test.py",
            "sam/members/.aws-sam/build/MembersLayer/python/idna/uts46data.py",
            "frontend/node_modules/pkg/big.js",
        ],
    )
    def test_never_counted(self, rel_path: str) -> None:
        assert is_source_file(rel_path) is False

    @pytest.mark.parametrize(
        "rel_path",
        [
            "backend/src/app.py",
            "backend/src/routes/str_routes.py",
            "sam/members/domain/execute_and_deliver.py",
            "frontend/src/App.tsx",
            "frontend/src/utils/financialReportUtils.ts",
        ],
    )
    def test_counted(self, rel_path: str) -> None:
        assert is_source_file(rel_path) is True

    def test_outside_scanned_roots_is_not_source(self) -> None:
        assert is_source_file("scripts/dead_code_scan.py") is False
        assert (
            is_source_file("backend/test_something.py") is False
        )  # backend/ root, not src

    def test_test_file_does_not_hide_a_sibling_offender(self, tmp_path: Path) -> None:
        """A huge test file must not mask, nor be counted with, a huge source file."""
        _make_roots(tmp_path)
        _write(tmp_path / "backend/src/Big.test.tsx", 2000)
        _write(tmp_path / "backend/src/big.ts", 900)
        violations = scan(tmp_path)
        assert [v.path for v in violations] == ["backend/src/big.ts"]

    def test_aws_sam_build_output_ignored(self, tmp_path: Path) -> None:
        _make_roots(tmp_path)
        _write(
            tmp_path / "sam/members/.aws-sam/build/Layer/python/idna/uts46data.py", 5000
        )
        assert scan(tmp_path) == []

    def test_barrel_init_ignored(self, tmp_path: Path) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "sam/members/domain/__init__.py", 1200)
        assert scan(tmp_path) == []

    def test_plane_labels(self) -> None:
        assert plane_of("backend/src/app.py") == "backend"
        assert plane_of("sam/members/domain/x.py") == "sam"
        assert plane_of("frontend/src/App.tsx") == "frontend"
        assert plane_of("other/x.py") == "other"


class TestAllowList:
    """Requirement 2.4/2.5 — an exemption is reviewed, and it may not outlive its reason."""

    def test_listed_file_is_not_an_offender(self, tmp_path: Path) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "backend/src/big.py", 900)
        allow = {"backend/src/big.py": ("one cohesive unit", 900)}
        assert scan(tmp_path, allow_list=allow) == []

    def test_missing_path_is_a_violation(self, tmp_path: Path) -> None:
        _make_roots(tmp_path)
        allow = {"backend/src/gone.py": ("gone", 900)}
        stale, _warnings = stale_allow_list(tmp_path, allow_list=allow)
        assert len(stale) == 1
        assert "does not exist" in stale[0]

    def test_now_under_ceiling_is_a_violation(self, tmp_path: Path) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "backend/src/small.py", 700)
        allow = {"backend/src/small.py": ("split", 900)}
        stale, _warnings = stale_allow_list(tmp_path, allow_list=allow)
        assert len(stale) == 1
        assert "retire" in stale[0]

    def test_non_source_entry_is_a_violation(self, tmp_path: Path) -> None:
        _make_roots(tmp_path)
        allow = {"backend/tests/unit/test_x.py": ("nope", 900)}
        stale, _warnings = stale_allow_list(tmp_path, allow_list=allow)
        assert len(stale) == 1
        assert "not in the scan set" in stale[0]

    def test_drifted_count_is_only_a_warning(self, tmp_path: Path) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "backend/src/big.py", 903)
        allow = {"backend/src/big.py": ("one cohesive unit", 900)}
        stale, warnings = stale_allow_list(tmp_path, allow_list=allow)
        assert stale == []
        assert len(warnings) == 1
        assert "903" in warnings[0] and "900" in warnings[0]

    def test_default_allow_list_is_empty(self) -> None:
        assert ALLOW_LIST == {}


class TestConfig:
    """The constants themselves are part of the contract."""

    def test_ceiling_is_800(self) -> None:
        assert CEILING == 800

    def test_scan_roots(self) -> None:
        assert SCAN_ROOTS == ("backend/src", "sam", "frontend/src")

    def test_tests_and_build_output_are_pruned(self) -> None:
        for segment in (
            "tests",
            "__tests__",
            "__mocks__",
            ".aws-sam",
            "node_modules",
            ".venv",
        ):
            assert segment in PRUNED_DIRS

    def test_barrels_and_conftest_excluded(self) -> None:
        assert "__init__.py" in EXCLUDED_FILENAMES
        assert "conftest.py" in EXCLUDED_FILENAMES

    def test_test_patterns(self) -> None:
        assert "test_*.py" in TEST_PATTERNS
        assert "*.test.*" in TEST_PATTERNS


class TestCheckPaths:
    """Requirement 4.4 — hook mode is the same check on the given paths, never weaker."""

    def test_staged_over_ceiling_fails(self, tmp_path: Path) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "sam/members/domain/big.py", 801)
        violations = check_paths(tmp_path, ["sam/members/domain/big.py"])
        assert len(violations) == 1
        assert violations[0].overage == 1

    def test_staged_test_file_is_skipped(self, tmp_path: Path) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "backend/src/Big.test.tsx", 2000)
        assert check_paths(tmp_path, ["backend/src/Big.test.tsx"]) == []

    def test_sub_800_path_passes_even_if_a_neighbour_is_over(
        self, tmp_path: Path
    ) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "backend/src/over.py", 900)
        _write(tmp_path / "backend/src/fine.py", 700)
        assert check_paths(tmp_path, ["backend/src/fine.py"]) == []

    def test_missing_path_is_skipped(self, tmp_path: Path) -> None:
        _make_roots(tmp_path)
        assert check_paths(tmp_path, ["backend/src/gone.py"]) == []

    def test_path_outside_scanned_roots_is_skipped(self, tmp_path: Path) -> None:
        (tmp_path / "scripts").mkdir()
        _write(tmp_path / "scripts/big.py", 900)
        assert check_paths(tmp_path, ["scripts/big.py"]) == []

    def test_duplicate_paths_checked_once(self, tmp_path: Path) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "backend/src/big.py", 900)
        violations = check_paths(tmp_path, ["backend/src/big.py", "backend/src/big.py"])
        assert len(violations) == 1


class TestReport:
    """The message must name the file, the overage, and the one home of the split convention."""

    def test_report_names_offender_and_guidance(self, tmp_path: Path, capsys) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "sam/members/domain/big.py", 802)
        report(scan(tmp_path), [], [])
        out = capsys.readouterr().out
        assert "802  (over by 2)  sam/members/domain/big.py" in out
        assert "1 file(s) over the 800-line ceiling" in out
        assert "12-project-structure.md" in out
        assert "allow-list entry" in out

    def test_report_is_deterministic(self, tmp_path: Path, capsys) -> None:
        """P5 — two runs over the same tree print byte-identical output."""
        _make_roots(tmp_path)
        _write(tmp_path / "sam/members/b.py", 950)
        _write(tmp_path / "backend/src/a.py", 900)
        violations = scan(tmp_path)
        report(violations, [], [])
        first = capsys.readouterr().out
        report(violations, [], [])
        second = capsys.readouterr().out
        assert first == second
        assert first.index("backend (") < first.index("sam (")

    def test_clean_report_says_ok(self, tmp_path: Path, capsys) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "backend/src/fine.py", 700)
        report(scan(tmp_path), [], [], report_only=True)
        out = capsys.readouterr().out
        assert "OK — 0 files over the 800-line ceiling (report-only)" in out


class TestMainExitCodes:
    """0 = clean, 1 = violations/stale, 2 = usage/IO error."""

    def test_clean_tree_exits_0(self, tmp_path: Path, monkeypatch) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "backend/src/fine.py", 700)
        monkeypatch.chdir(tmp_path)
        assert main([]) == 0

    def test_offender_exits_1(self, tmp_path: Path, monkeypatch) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "backend/src/big.py", 801)
        monkeypatch.chdir(tmp_path)
        assert main([]) == 1

    def test_report_only_exits_0_despite_offenders(
        self, tmp_path: Path, monkeypatch
    ) -> None:
        """P4 — report-only never fails the build, even on a tree full of offenders."""
        _make_roots(tmp_path)
        _write(tmp_path / "backend/src/big.py", 900)
        _write(tmp_path / "sam/x.py", 1200)
        monkeypatch.chdir(tmp_path)
        assert main(["--report-only"]) == 0

    def test_unknown_flag_exits_2(self, tmp_path: Path, monkeypatch) -> None:
        _make_roots(tmp_path)
        monkeypatch.chdir(tmp_path)
        assert main(["--nope"]) == 2

    def test_missing_root_exits_2(self, tmp_path: Path, monkeypatch) -> None:
        """A partial checkout must not read as a false green."""
        monkeypatch.chdir(tmp_path)
        assert main([]) == 2

    def test_positional_path_mode(self, tmp_path: Path, monkeypatch) -> None:
        _make_roots(tmp_path)
        _write(tmp_path / "backend/src/big.py", 900)
        monkeypatch.chdir(tmp_path)
        assert main(["backend/src/big.py"]) == 1
        assert main(["backend/src/other_missing.py"]) == 0


class TestRealTree:
    """The tripwire: the REAL tree must be clean, so a future 801-line file fails pytest too."""

    def test_repo_tree_has_no_offender(self) -> None:
        violations = scan(_REPO_ROOT)
        assert violations == [], [(v.path, v.lines) for v in violations]

    @pytest.mark.parametrize(
        "rel_path",
        [
            "frontend/src/components/members/analytics/MemberPivotViews.test.tsx",
            "frontend/src/services/membersApiService.test.ts",
            "sam/members/.aws-sam/build/MembersLayer/python/idna/uts46data.py",
            "sam/members/domain/__init__.py",
            "backend/tests/unit/test_check_file_length_ceiling.py",
        ],
    )
    def test_real_exclusion_cases(self, rel_path: str) -> None:
        assert is_source_file(rel_path) is False

    def test_real_counted_cases(self) -> None:
        assert is_source_file("sam/members/domain/execute_and_deliver.py") is True
        assert is_source_file("backend/src/database.py") is True
