"""release.json: what is shipped, the hashes of earlier versions, and the declared capabilities."""

import json
import os
import subprocess
from pathlib import Path

from kit_support import commit, make_source

from equerry.kit import regions
from equerry.kit.hashing import text_hash, tree_hash
from equerry.kit.release import build_release, component, region_id, write_release

ROOT = Path(__file__).resolve().parent.parent


def test_release_describes_components_and_capabilities(tmp_path):
    src = make_source(tmp_path / "src", events=("SessionEnd",), allowed_tools="Read, Bash(git:*)")
    release = build_release(src)
    ids = {c["id"] for c in release["components"]}
    assert ids == {"skill:fix-at-source", "skill:equerry-project", "hook:fix_at_source.py", "instruction:fix-at-source", "settings:hooks", "code:kit"}
    caps = release["capabilities"]
    assert caps["hook_events"] == ["PostToolUse:Bash", "SessionEnd", "Stop", "UserPromptSubmit"]
    assert sorted(caps["skills"]) == ["equerry-project", "fix-at-source"] and caps["allowed_tools"] == ["Bash(git:*)", "Read"]
    assert caps["packages"] == [] and caps["hosts"] == [] and caps["paths"] == []
    assert len(caps["bootstrap_sha256"]) == 64 and len(caps["instructions_sha256"]) == 64
    skill = next(c for c in release["components"] if c["id"] == "skill:fix-at-source")
    assert skill["hash"] == tree_hash(src / ".claude/skills/fix-at-source")
    assert {f["path"] for f in skill["files"]} == {"skills/fix-at-source/SKILL.md", "skills/fix-at-source/references/settings.md"}
    assert region_id((src / "templates/claude-md/fix-at-source.md").read_text()) == "fix-at-source block"
    assert release["version"] == "1.0.0"


def test_write_release_is_deterministic(tmp_path):
    src = make_source(tmp_path / "src")
    first = write_release(src).read_text()
    assert write_release(src).read_text() == first


def test_previous_hashes_come_from_history_when_there_are_no_tags(tmp_path):
    src = make_source(tmp_path / "src", tag="1")
    commit(src, "one")
    old_skill = tree_hash(src / ".claude/skills/fix-at-source")
    old_hook = tree_hash(src / "hooks/fix_at_source.py")
    old_block = text_hash((src / "templates/claude-md/fix-at-source.md").read_text())
    make_source(src, tag="2")
    commit(src, "two")
    release = build_release(src)
    by_kind = {c["kind"]: c for c in release["components"] if c["id"] != "skill:equerry-project"}
    assert {old_skill, by_kind["skill"]["hash"]} <= set(by_kind["skill"]["previous_hashes"])
    assert old_hook in by_kind["hook"]["previous_hashes"]
    assert old_block in by_kind["instruction"]["previous_hashes"]
    assert release["commit"]


def test_previous_hashes_come_from_tags_when_there_are_some(tmp_path):
    src = make_source(tmp_path / "src", tag="1")
    commit(src, "one")
    subprocess.run(["git", "-C", str(src), "tag", "v1"], check=True)
    old = tree_hash(src / "hooks/fix_at_source.py")
    make_source(src, tag="2")
    commit(src, "two")
    make_source(src, tag="3")  # uncommitted: not in any tag
    hook = next(c for c in build_release(src)["components"] if c["kind"] == "hook")
    assert hook["previous_hashes"] == [old]


def test_the_real_repository_builds_a_release(tmp_path):
    release = build_release(ROOT)
    caps = release["capabilities"]
    assert "PostToolUse:Bash" in caps["hook_events"] and sorted(caps["skills"]) == ["equerry-project", "fix-at-source"]
    block = component(release, "instruction")[0]
    text = (ROOT / "templates/claude-md/fix-at-source.md").read_text()
    assert block["placement"]["region"] == "fix-at-source block"
    assert regions.find_region(text, block["placement"]["region"]).complete
    assert json.loads(json.dumps(release)) == release
    assert os.path.isfile(ROOT / "equerry/kit/data/bootstrap.py")
