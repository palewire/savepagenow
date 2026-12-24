"""Tests for scripts/worktree_prune.py, using throwaway git repositories."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from scripts import worktree_prune
from scripts.worktree_prune import Pruner, main, run_git

if TYPE_CHECKING:
    from pathlib import Path

SAFE = {"merged-clean", "gone-clean", "pr-merged"}


def git(cwd: Path, *args: str) -> str:
    result = run_git(cwd, "-c", "user.name=t", "-c", "user.email=t@example.com", *args)
    if result.returncode != 0:
        msg = f"git {' '.join(args)} failed: {result.stderr}"
        raise RuntimeError(msg)
    return result.stdout.strip()


def commit(cwd: Path, name: str) -> None:
    (cwd / name).write_text(name)
    git(cwd, "add", name)
    git(cwd, "commit", "-m", name)


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Build a main checkout with a bare origin and several worktrees."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "--bare", "-b", "main", str(origin))
    main_dir = tmp_path / "work" / "repo"
    main_dir.parent.mkdir()
    git(tmp_path, "clone", str(origin), str(main_dir))
    git(main_dir, "checkout", "-b", "main")
    commit(main_dir, "base")
    git(main_dir, "push", "-u", "origin", "main")
    outside = tmp_path / "other-tool"
    outside.mkdir()

    def add(name: str, where: Path | None = None) -> Path:
        path = (where or main_dir.parent) / f"repo-{name}"
        git(main_dir, "worktree", "add", "-b", name, str(path), "origin/main")
        return path

    # Merged into main and pushed: safe.
    merged = add("merged-clean")
    commit(merged, "m1")
    git(merged, "push", "origin", "merged-clean")
    git(merged, "push", "origin", "merged-clean:main")
    # Merged but with an uncommitted edit, and another with an untracked file.
    dirty = add("merged-dirty")
    (dirty / "base").write_text("changed")
    untracked = add("merged-untracked")
    (untracked / "new.txt").write_text("keep me")
    # Unmerged with a commit only on this computer.
    unpushed = add("unpushed")
    commit(unpushed, "u1")
    # Remote branch deleted after being pushed and merged: safe.
    gone = add("gone-clean")
    commit(gone, "g1")
    git(gone, "push", "-u", "origin", "gone-clean")
    git(gone, "push", "origin", "gone-clean:main")
    git(main_dir, "push", "origin", "--delete", "gone-clean")
    git(main_dir, "fetch", "--prune", "origin")
    # Squash-merged pull request: not an ancestor, but a merged PR matches.
    pr = add("pr-merged")
    commit(pr, "p1")
    # Pushed, not merged.
    open_work = add("open-work")
    commit(open_work, "o1")
    git(open_work, "push", "origin", "open-work")
    # Outside the allowed folder.
    add("elsewhere", outside)
    git(main_dir, "fetch", "origin")

    pr_tip = git(pr, "rev-parse", "HEAD")

    def fake_pr(cwd: Path, branch: str, base_branch: str = "main"):
        if branch == "pr-merged" and base_branch == "main":
            return (77, pr_tip)
        return None

    monkeypatch.setattr(worktree_prune, "find_merged_pr", fake_pr)
    return main_dir


def verdicts(start: Path) -> dict[str, str]:
    return {wt.branch or "": wt.reason for wt in Pruner(start).judge_all()}


def count(repo: Path) -> int:
    return len(git(repo, "worktree", "list").splitlines())


def run_tool(
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
    args: list[str],
    answers: list[str],
) -> int:
    monkeypatch.chdir(repo)
    replies = iter(answers)
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(replies))
    return main(args)


@pytest.mark.unit
def test_only_safe_worktrees_are_candidates(repo: Path) -> None:
    result = verdicts(repo)
    assert {b for b, r in result.items() if r.startswith("candidate")} == SAFE
    assert "uncommitted" in result["merged-dirty"]
    assert "untracked" in result["merged-untracked"]
    assert "never pushed" in result["unpushed"]
    assert "not merged" in result["open-work"]
    assert "another tool" in result["elsewhere"]
    assert "main checkout" in result["main"]
    assert "PR #77" in result["pr-merged"]
    assert "merged into origin/main" in result["gone-clean"]


@pytest.mark.unit
def test_running_inside_a_worktree_keeps_it(repo: Path) -> None:
    result = verdicts(repo.parent / "repo-merged-clean")
    assert "right now" in result["merged-clean"]


@pytest.mark.unit
def test_listing_removes_nothing(
    repo: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    before = count(repo)
    assert run_tool(repo, monkeypatch, [], []) == 0
    assert "3 of 9 worktrees can be removed" in capsys.readouterr().out
    assert count(repo) == before


@pytest.mark.unit
def test_declining_removes_nothing(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    before = count(repo)
    run_tool(repo, monkeypatch, ["--apply"], ["n", "n", "n"])
    assert count(repo) == before


@pytest.mark.unit
def test_accepting_removes_only_safe_ones(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_tool(repo, monkeypatch, ["--apply"], ["y", "y", "y"])
    branches = set(git(repo, "branch", "--format=%(refname:short)").split())
    kept = {"merged-dirty", "merged-untracked", "unpushed", "open-work", "elsewhere"}
    assert kept <= branches
    assert (repo.parent / "repo-merged-untracked" / "new.txt").read_text() == "keep me"
    assert (repo.parent / "repo-merged-dirty" / "base").read_text() == "changed"
    assert not (repo.parent / "repo-merged-clean").exists()
    assert not (repo.parent / "repo-gone-clean").exists()
    assert not (repo.parent / "repo-pr-merged").exists()
    assert "merged-clean" not in branches
    # A squash-merged branch is kept: git branch -d refuses, and -D is never used.
    assert "pr-merged" in branches


@pytest.mark.unit
def test_yes_still_runs_the_safety_checks(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    run_tool(repo, monkeypatch, ["--apply", "--yes"], [])
    assert (repo.parent / "repo-merged-untracked" / "new.txt").exists()
    assert (repo.parent / "repo-unpushed").exists()
    assert not (repo.parent / "repo-merged-clean").exists()


@pytest.mark.unit
def test_check_runs_again_before_removal(repo: Path) -> None:
    pruner = Pruner(repo)
    target = next(w for w in pruner.judge_all() if w.branch == "merged-clean")
    (target.path / "late.txt").write_text("added after the listing")
    assert pruner.remove(target).startswith("skipped")
    assert target.path.exists()


@pytest.mark.unit
def test_untracked_files_count_even_when_git_is_told_to_hide_them(repo: Path) -> None:
    """Review rule 1: status.showUntrackedFiles=no must not hide untracked work."""
    git(repo, "config", "status.showUntrackedFiles", "no")
    assert "untracked" in verdicts(repo)["merged-untracked"]


@pytest.mark.unit
def test_a_pull_request_merged_into_another_branch_does_not_count(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review rule 2: only a pull request merged into the base branch counts."""
    pr_tip = git(repo.parent / "repo-pr-merged", "rev-parse", "HEAD")
    asked: list[str] = []

    def fake(cwd: Path, branch: str, base_branch: str = "main"):
        asked.append(base_branch)
        return (77, pr_tip) if base_branch == "release" else None

    monkeypatch.setattr(worktree_prune, "find_merged_pr", fake)
    result = verdicts(repo)
    assert "main" in asked
    assert not result["pr-merged"].startswith("candidate")


@pytest.mark.unit
def test_a_branch_tracking_a_differently_named_remote_is_not_gone(repo: Path) -> None:
    """Review rule 3: an upstream that exists under another name keeps the worktree."""
    work = repo.parent / "repo-open-work"
    git(work, "push", "origin", "open-work:review-open-work")
    git(work, "branch", "--set-upstream-to=origin/review-open-work", "open-work")
    git(repo, "push", "origin", "--delete", "open-work")
    git(repo, "fetch", "--prune", "origin")
    assert "not merged" in verdicts(repo)["open-work"]


@pytest.mark.unit
def test_a_worktree_switched_to_another_branch_is_skipped(repo: Path) -> None:
    """Review rule 4: the final check reads the worktree list again."""
    pruner = Pruner(repo)
    candidate = next(w for w in pruner.judge_all() if w.branch == "merged-clean")
    git(candidate.path, "switch", "-c", "different-work")
    commit(candidate.path, "d1")
    message = pruner.remove(candidate)
    assert message.startswith("skipped")
    assert candidate.path.is_dir()


@pytest.mark.unit
def test_outside_a_repository_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    assert main([]) == 1
    assert "Not inside a git repository" in capsys.readouterr().out


@pytest.mark.unit
def test_a_folder_with_non_ascii_letters_is_read_correctly(repo: Path) -> None:
    """Git quotes unusual paths unless told otherwise; the list must still match."""
    path = repo.parent / "repo-café"
    git(repo, "worktree", "add", "-b", "cafe", str(path), "origin/main")
    git(repo, "push", "origin", "cafe:main")
    git(repo, "fetch", "origin")
    pruner = Pruner(repo)
    assert path.resolve() in [wt.path for wt in pruner.worktrees]
    result = {wt.branch: wt for wt in pruner.judge_all()}
    assert result["cafe"].is_candidate


@pytest.mark.unit
def test_a_local_base_branch_keeps_its_slash(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A local branch named release/1.0 must not be cut down to 1.0."""
    git(repo, "branch", "release/1.0", "origin/main")
    asked: list[str] = []

    def fake(cwd: Path, branch: str, base_branch: str = "main"):
        asked.append(base_branch)

    monkeypatch.setattr(worktree_prune, "find_merged_pr", fake)
    Pruner(repo, "release/1.0").judge_all()
    assert set(asked) == {"release/1.0"}
    asked.clear()
    Pruner(repo, "origin/main").judge_all()
    assert set(asked) == {"main"}


@pytest.mark.unit
def test_a_branch_with_no_upstream_is_not_called_gone(repo: Path) -> None:
    """Without a known upstream, 'no remote copy' proves nothing."""
    work = repo.parent / "repo-open-work"
    git(work, "push", "origin", "open-work:somewhere-else")
    git(work, "branch", "--unset-upstream", "open-work")
    git(repo, "push", "origin", "--delete", "open-work")
    git(repo, "fetch", "--prune", "origin")
    assert "not merged" in verdicts(repo)["open-work"]
