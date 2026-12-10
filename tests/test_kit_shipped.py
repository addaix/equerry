"""The skills the kit ships from this repository: each one listed is placed, and only those."""

from pathlib import Path

from equerry.kit.release import SHIPPED_SKILLS, build_release

ROOT = Path(__file__).resolve().parents[1]


def test_the_release_ships_the_project_skill():
    ids = {c["id"] for c in build_release(ROOT)["components"] if c["kind"] == "skill"}
    assert "skill:equerry-project" in ids
    assert ids == {f"skill:{name}" for name in SHIPPED_SKILLS}


def test_every_shipped_skill_exists_in_the_repo():
    for name in SHIPPED_SKILLS:
        assert (ROOT / ".claude/skills" / name / "SKILL.md").is_file(), name
