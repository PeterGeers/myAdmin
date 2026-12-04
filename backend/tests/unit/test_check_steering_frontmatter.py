"""Unit tests for the ``.kiro`` steering/skills front-matter guard.

``backend/scripts/check_steering_frontmatter.py`` exists because three always-on steering files
(``30``, ``41``, ``43``) were found silently dead on 2026-12-03: a leading space, a stray line, and
``inclusion: always`` each disable a file's inclusion mode, so Kiro never loads it — the API
conventions, terminal rules and CI/CD runbook all injected ZERO context while looking present.

Each test below pins one rule the guard must enforce, plus the report-only ceiling behaviour and a
regression sweep over the REAL tree (so a future bad edit fails here, not silently in production).
"""

import sys
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_REPO_ROOT / "backend" / "scripts"))

from check_steering_frontmatter import (
    LEGAL_INCLUSION_MODES,
    LINE_CEILING,
    MAX_FRONT_MATTER_CLOSE_LINE,
    check_file,
    main,
)


def _write_steering(root: Path, body: str, name: str = "sample.md") -> Path:
    path = root / ".kiro" / "steering" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    return path


def test_clean_auto_file_has_no_violations(tmp_path: Path) -> None:
    path = _write_steering(tmp_path, "---\ninclusion: auto\n---\n\n# Title\n\nRule.\n")
    violations, warnings = check_file(path, tmp_path)
    assert violations == []
    assert warnings == []


def test_leading_space_before_fence_is_flagged(tmp_path: Path) -> None:
    path = _write_steering(tmp_path, " ---\ninclusion: auto\n---\n\n# Title\n")
    violations, _ = check_file(path, tmp_path)
    assert len(violations) == 1
    assert "line 1" in violations[0]
    assert "leading space" in violations[0]


def test_stray_line_before_fence_is_flagged(tmp_path: Path) -> None:
    path = _write_steering(tmp_path, "Yes\ninclusion: auto\n---\n\n# Title\n")
    violations, _ = check_file(path, tmp_path)
    assert any("line 1" in v for v in violations)


def test_late_closing_fence_is_flagged(tmp_path: Path) -> None:
    body = (
        "---\n"
        + "\n".join(f"key{i}: value" for i in range(MAX_FRONT_MATTER_CLOSE_LINE))
        + "\n---\n"
    )
    path = _write_steering(tmp_path, body)
    violations, _ = check_file(path, tmp_path)
    assert any("does not close" in v for v in violations)


@pytest.mark.parametrize("mode", sorted(LEGAL_INCLUSION_MODES))
def test_every_legal_mode_is_accepted(tmp_path: Path, mode: str) -> None:
    pattern = '\nfileMatchPattern: "sam/**/*.py"' if mode == "fileMatch" else ""
    path = _write_steering(
        tmp_path, f"---\ninclusion: {mode}{pattern}\n---\n\n# Title\n"
    )
    violations, _ = check_file(path, tmp_path)
    assert violations == []


def test_always_is_rejected(tmp_path: Path) -> None:
    path = _write_steering(tmp_path, "---\ninclusion: always\n---\n\n# Title\n")
    violations, _ = check_file(path, tmp_path)
    assert any("not a legal Kiro mode" in v for v in violations)


def test_missing_inclusion_is_flagged(tmp_path: Path) -> None:
    path = _write_steering(tmp_path, '---\nfileMatchPattern: "sam/**/*.py"\n---\n')
    violations, _ = check_file(path, tmp_path)
    assert any("no `inclusion:` mode" in v for v in violations)


def test_filematch_without_pattern_is_flagged(tmp_path: Path) -> None:
    path = _write_steering(tmp_path, "---\ninclusion: fileMatch\n---\n\n# Title\n")
    violations, _ = check_file(path, tmp_path)
    assert any("requires a `fileMatchPattern" in v for v in violations)


def test_missing_script_reference_is_flagged(tmp_path: Path) -> None:
    path = _write_steering(
        tmp_path,
        "---\ninclusion: auto\n---\n\nRun `scripts/does_not_exist.py` first.\n",
    )
    violations, _ = check_file(path, tmp_path)
    assert any("does_not_exist.py" in v for v in violations)


def test_existing_script_reference_passes(tmp_path: Path) -> None:
    script = tmp_path / "scripts" / "real_guard.py"
    script.parent.mkdir(parents=True)
    script.write_text("", encoding="utf-8")
    path = _write_steering(
        tmp_path, "---\ninclusion: auto\n---\n\nRun `scripts/real_guard.py`.\n"
    )
    violations, _ = check_file(path, tmp_path)
    assert violations == []


def test_backend_prefixed_script_resolves_from_scripts_token(tmp_path: Path) -> None:
    script = tmp_path / "backend" / "scripts" / "railway-db.sh"
    script.parent.mkdir(parents=True)
    script.write_text("#!/bin/sh\n", encoding="utf-8")
    path = _write_steering(
        tmp_path,
        "---\ninclusion: auto\n---\n\nUse `scripts/railway-db.sh` (backend copy).\n",
    )
    violations, _ = check_file(path, tmp_path)
    assert violations == []


def test_missing_workflow_reference_is_flagged(tmp_path: Path) -> None:
    path = _write_steering(
        tmp_path, "---\ninclusion: auto\n---\n\nSee `.github/workflows/nope.yml`.\n"
    )
    violations, _ = check_file(path, tmp_path)
    assert any("nope.yml" in v for v in violations)


def test_missing_kiro_reference_is_flagged(tmp_path: Path) -> None:
    path = _write_steering(
        tmp_path, "---\ninclusion: auto\n---\n\nSee `.kiro/steering/nope.md`.\n"
    )
    violations, _ = check_file(path, tmp_path)
    assert any("nope.md" in v for v in violations)


def test_over_ceiling_warns_but_does_not_fail(tmp_path: Path) -> None:
    body = "---\ninclusion: auto\n---\n\n" + "\n".join(
        f"- rule {i}" for i in range(LINE_CEILING)
    )
    path = _write_steering(tmp_path, body + "\n")
    violations, warnings = check_file(path, tmp_path)
    assert violations == []
    assert len(warnings) == 1
    assert "ceiling" in warnings[0]


def test_at_ceiling_does_not_warn(tmp_path: Path) -> None:
    lines = ["---", "inclusion: auto", "---", ""]
    lines.extend(f"- rule {i}" for i in range(LINE_CEILING - len(lines)))
    path = _write_steering(tmp_path, "\n".join(lines) + "\n")
    _, warnings = check_file(path, tmp_path)
    assert warnings == []


def test_main_returns_nonzero_for_a_bad_file(tmp_path: Path) -> None:
    path = _write_steering(tmp_path, " ---\ninclusion: auto\n---\n")
    assert main([str(path)]) == 1


def test_main_returns_zero_for_a_good_file(tmp_path: Path) -> None:
    path = _write_steering(tmp_path, "---\ninclusion: auto\n---\n\n# Title\n")
    assert main([str(path)]) == 0


def test_real_tree_has_no_violations() -> None:
    """The committed `.kiro` context layer must always load (regression sweep)."""
    violations = []
    for directory in (".kiro/steering", ".kiro/skills"):
        for path in sorted((_REPO_ROOT / directory).glob("*.md")):
            file_violations, _ = check_file(path, _REPO_ROOT)
            violations.extend(file_violations)
    assert violations == []
