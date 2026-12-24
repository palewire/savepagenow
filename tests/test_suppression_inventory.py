"""Tests for the suppression inventory check."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from click.testing import CliRunner

from scripts import check_suppression_inventory as inventory

if TYPE_CHECKING:
    from pathlib import Path

ONE = "x = 1  # noqa: E501 - long line\n"
TWO = ONE + "y = 2  # ty: ignore[invalid-assignment] - stub gap\n"


def run(root: Path, *flags: str) -> tuple[int, str]:
    """Run the command against a temporary project."""
    baseline = root / "baseline.json"
    result = CliRunner().invoke(
        inventory.main, ["--root", str(root), "--baseline", str(baseline), *flags]
    )
    return result.exit_code, result.output


def make_project(tmp_path: Path, source: str) -> Path:
    """Create a one-file project and record its baseline."""
    (tmp_path / "module.py").write_text(source)
    assert run(tmp_path, "--write-baseline", "--allow-growth")[0] == 0
    return tmp_path


def test_repository_baseline_is_current():
    result = CliRunner().invoke(inventory.main, [])
    assert result.exit_code == 0, result.output


def test_no_growth_passes(tmp_path):
    root = make_project(tmp_path, TWO)
    code, output = run(root)
    assert code == 0
    assert "No new suppressions" in output


def test_growth_fails_and_names_entry(tmp_path):
    root = make_project(tmp_path, ONE)
    (root / "module.py").write_text(TWO)
    code, output = run(root)
    assert code == 1
    assert "invalid-assignment" in output
    assert (
        "New suppression entries require --allow-growth and reviewer agreement."
        in output
    )


def test_changed_reason_counts_as_growth(tmp_path):
    root = make_project(tmp_path, ONE)
    (root / "module.py").write_text("x = 1  # noqa: E501 - different\n")
    code, output = run(root)
    assert code == 1
    assert "different" in output


def test_stale_entry_fails_with_hint(tmp_path):
    root = make_project(tmp_path, TWO)
    (root / "module.py").write_text(ONE)
    code, output = run(root)
    assert code == 1
    assert "no longer exist" in output
    assert "--write-baseline" in output


def test_check_never_changes_baseline(tmp_path):
    root = make_project(tmp_path, ONE)
    snapshot = (root / "baseline.json").read_text()
    (root / "module.py").write_text(TWO)
    run(root)
    (root / "module.py").write_text("")
    run(root)
    assert (root / "baseline.json").read_text() == snapshot


def test_write_baseline_shrinks(tmp_path):
    root = make_project(tmp_path, TWO)
    (root / "module.py").write_text(ONE)
    code, _ = run(root, "--write-baseline")
    assert code == 0
    entries = json.loads((root / "baseline.json").read_text())["entries"]
    assert [entry["rule"] for entry in entries] == ["E501"]


def test_write_baseline_refuses_growth(tmp_path):
    root = make_project(tmp_path, ONE)
    snapshot = (root / "baseline.json").read_text()
    (root / "module.py").write_text(TWO)
    code, output = run(root, "--write-baseline")
    assert code == 1
    assert "--allow-growth" in output
    assert (root / "baseline.json").read_text() == snapshot


def test_allow_growth_adds(tmp_path):
    root = make_project(tmp_path, ONE)
    (root / "module.py").write_text(TWO)
    assert run(root, "--write-baseline", "--allow-growth")[0] == 0
    assert run(root)[0] == 0
    entries = json.loads((root / "baseline.json").read_text())["entries"]
    assert len(entries) == 2


def test_allow_growth_alone_is_a_usage_error(tmp_path):
    root = make_project(tmp_path, ONE)
    assert run(root, "--allow-growth")[0] == 2


def test_only_real_comments_count(tmp_path):
    (tmp_path / "module.py").write_text(
        '"""Docs mention # noqa: E501 here."""\n'
        'text = "# type: ignore"\n'
        "value = 1  # type: ignore[assignment] - stub gap\n"
    )
    found = inventory.scan(tmp_path)
    assert [(item.tool, item.rule) for item in found] == [("ty", "assignment")]


def test_hidden_and_build_folders_are_skipped(tmp_path):
    for folder in (".venv", "build", "venv", "env", "ENV", "nested/venv"):
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "module.py").write_text(ONE)
    assert inventory.scan(tmp_path) == []


def test_environment_with_marker_file_is_skipped(tmp_path):
    (tmp_path / "tools").mkdir()
    (tmp_path / "tools" / "pyvenv.cfg").write_text("home = /usr/bin\n")
    (tmp_path / "tools" / "module.py").write_text(ONE)
    assert inventory.scan(tmp_path) == []


def test_reason_without_dash_is_still_found(tmp_path):
    (tmp_path / "module.py").write_text(
        "a = 1  # type: ignore[assignment] legacy workaround\n"
        "b = 2  # ty: ignore[invalid-assignment] stub gap\n"
        "c = 3  # type: ignore legacy\n"
    )
    found = inventory.scan(tmp_path)
    assert [(item.rule, item.reason) for item in found] == [
        ("assignment", "legacy workaround"),
        ("invalid-assignment", "stub gap"),
        ("unscoped", "legacy"),
    ]


def test_ty_ignore_all_is_found(tmp_path):
    (tmp_path / "module.py").write_text(
        "# ty: ignore-all\n"
        "# ty: ignore-all[unresolved-import] - generated\n"
        "x = 1  # ty: ignore\n"
    )
    found = inventory.scan(tmp_path)
    assert [(item.tool, item.rule, item.reason) for item in found] == [
        ("ty", "unscoped", ""),
        ("ty", "unresolved-import", "generated"),
        ("ty", "unscoped", ""),
    ]


def test_noqa_reason_without_dash_is_not_read_as_rules(tmp_path):
    (tmp_path / "module.py").write_text(
        "a = 1  # noqa: E501 long url\n"
        "b = 2  # noqa: S603, S607 fixed list\n"
        "c = 3  # noqa: E501 - dashed reason\n"
    )
    found = inventory.scan(tmp_path)
    assert [(item.rule, item.reason) for item in found] == [
        ("E501", "long url"),
        ("S603", "fixed list"),
        ("S607", "fixed list"),
        ("E501", "dashed reason"),
    ]


def test_noqa_with_trailing_comma_is_still_found(tmp_path):
    (tmp_path / "module.py").write_text(
        "a = 1  # noqa: E501,\nb = 2  # noqa: S603, S607, - fixed list\n"
    )
    found = inventory.scan(tmp_path)
    assert [(item.rule, item.reason) for item in found] == [
        ("E501", ""),
        ("S603", "fixed list"),
        ("S607", "fixed list"),
    ]
