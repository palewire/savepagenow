"""Check that every agent skill is laid out correctly."""

from pathlib import Path

import pytest

SKILLS_DIR = Path(__file__).parent.parent / ".github" / "skills"
SKILL_FOLDERS = sorted(path for path in SKILLS_DIR.iterdir() if path.is_dir())


def read_front_matter(path: Path) -> dict[str, str]:
    """Read the simple key: value front matter at the top of a skill file.

    Args:
        path: The `SKILL.md` file to read.

    Returns:
        The front matter keys and their values.

    Raises:
        AssertionError: If the file does not start with a front matter block.
    """
    lines = path.read_text().splitlines()
    assert lines, f"{path} is empty"
    assert lines[0] == "---", f"{path} has no front matter"
    end = lines.index("---", 1)
    pairs = (line.split(":", 1) for line in lines[1:end] if ":" in line)
    return {key.strip(): value.strip() for key, value in pairs}


@pytest.mark.unit
def test_skills_exist():
    """Make sure the skills folder is not empty."""
    assert SKILL_FOLDERS


@pytest.mark.unit
@pytest.mark.parametrize("folder", SKILL_FOLDERS, ids=lambda path: path.name)
def test_skill_layout(folder: Path):
    """Check one skill has a SKILL.md with a matching name and a description.

    Args:
        folder: The skill folder to check.
    """
    skill_file = folder / "SKILL.md"
    assert skill_file.is_file(), f"{folder.name} has no SKILL.md"
    front_matter = read_front_matter(skill_file)
    assert front_matter.get("name") == folder.name
    assert front_matter.get("description")
