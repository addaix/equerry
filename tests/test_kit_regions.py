"""The conffile rule: regions are found by id prefix, replaced only if untouched, written compare-and-swap."""

import json

import pytest

from equerry.kit import regions
from equerry.kit.release import settings_entries
from kit_support import REGISTRATIONS, block_text

RID = "fix-at-source block"


def _block(path="/x/current/claude-md/a.md"):
    return regions.render_block(block_text("1"), RID, import_path=path)


def test_find_region_matches_on_the_prefix_not_the_whole_line():
    text = "mine\n\n" + block_text("1") + "\nafter\n"
    found = regions.find_region(text, RID)
    assert found.complete and found.text.startswith("<!-- equerry: fix-at-source block") and "after" not in found.text


def test_a_block_without_an_end_marker_runs_to_the_next_heading_or_the_end():
    old = block_text("1", end_marker=False)
    assert regions.find_region("# Mine\n\n" + old, RID).text.endswith("version 1.")
    with_next = "# Mine\n\n" + old + "\n## Another\n\nmore\n"
    assert "Another" not in regions.find_region(with_next, RID).text


def test_write_replaces_only_what_it_wrote(tmp_path):
    path = tmp_path / "CLAUDE.md"
    path.write_text("# Mine\n")
    status, digest = regions.write_region(path, RID, _block(), recorded=None)
    assert status == "written" and path.read_text().startswith("# Mine\n\n<!-- equerry")
    assert regions.write_region(path, RID, _block(), recorded=digest)[0] == "unchanged"
    new = _block("/y/other.md")
    assert regions.write_region(path, RID, new, recorded=digest)[0] == "written"
    path.write_text(path.read_text().replace("other.md", "other.md edited by me"))
    edited = path.read_text()
    assert regions.write_region(path, RID, _block(), recorded=digest)[0] == "held"
    assert path.read_text() == edited


def test_a_removed_region_counts_as_declined(tmp_path):
    path = tmp_path / "CLAUDE.md"
    path.write_text("# Mine\n")
    _, digest = regions.write_region(path, RID, _block(), recorded=None)
    path.write_text("# Mine\n")
    assert regions.write_region(path, RID, _block(), recorded=digest)[0] == "declined"
    assert path.read_text() == "# Mine\n"


def test_remove_region_only_if_it_matches(tmp_path):
    path = tmp_path / "CLAUDE.md"
    path.write_text("# Mine\n")
    _, digest = regions.write_region(path, RID, _block(), recorded=None)
    assert regions.remove_region(path, RID, recorded="0" * 64) == "held"
    assert regions.remove_region(path, RID, recorded=digest) == "removed"
    assert path.read_text() == "# Mine\n"


def test_block_mode_is_checked():
    assert "equerry" in regions.render_block(block_text("1"), RID, mode="inline")
    with pytest.raises(ValueError):
        regions.render_block(block_text("1"), RID, mode="nope")


def test_settings_write_adds_then_leaves_a_matching_file_alone(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"model": "mine"}))
    entries = settings_entries(REGISTRATIONS, hooks_dir="/h")
    status, digest = regions.write_settings(path, entries, recorded=None)
    assert status == "written" and json.loads(path.read_text())["model"] == "mine"
    before = path.read_bytes()
    assert regions.write_settings(path, entries, recorded=None)[0] == "unchanged"
    assert path.read_bytes() == before
    changed = json.loads(before)
    changed["hooks"]["Stop"][0]["hooks"][0]["timeout"] = 99  # the person tuned it
    path.write_text(json.dumps(changed))
    assert regions.write_settings(path, entries, recorded=digest)[0] == "held"


def test_a_concurrent_write_between_read_and_rename_aborts_and_leaves_the_file_alone(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"model": "mine"}))
    theirs = json.dumps({"model": "claude wrote this meanwhile"})
    entries = settings_entries(REGISTRATIONS, hooks_dir="/h")
    with pytest.raises(regions.Conflict):
        regions.write_settings(path, entries, recorded=None, before_commit=lambda: path.write_text(theirs))
    assert path.read_text() == theirs
    block_path = tmp_path / "CLAUDE.md"
    block_path.write_text("# Mine\n")
    with pytest.raises(regions.Conflict):
        regions.write_region(block_path, RID, _block(), recorded=None, before_commit=lambda: block_path.write_text("x"))
    assert block_path.read_text() == "x"


def test_invalid_settings_json_is_never_touched(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("{ not json")
    assert regions.write_settings(path, settings_entries(REGISTRATIONS, hooks_dir="/h"), recorded=None)[0] == "held"
    assert path.read_text() == "{ not json"
