"""update: verify, widening, preflight, switch, health, rollback, signatures, pruning."""

import json
import os
import shutil
import subprocess

import pytest

from equerry.kit import state as st
from equerry.kit.adopt import run_adopt
from equerry.kit.release import write_release
from equerry.kit.update import accept, decline, mark_verified, rollback, run_update, set_paused, stage_release
from kit_support import copy_install, make_home, make_source, run_generation_cli


@pytest.fixture
def installed(tmp_path):
    """A home with the v1 copy-install adopted (generation 0)."""
    v1 = make_source(tmp_path / "v1", tag="1")
    home = make_home(tmp_path)
    copy_install(home, v1)
    assert run_adopt(home=home, source=v1).status == "applied"
    return home, tmp_path


def _gen(home, link="current"):
    lay = st.layout(home)
    return st.link_generation(getattr(lay, link.replace("-", "_")))


def _skill_text(home):
    return (home / ".claude/skills/fix-at-source/SKILL.md").read_text()


def test_update_happy_path(installed):
    home, tmp = installed
    v2 = make_source(tmp / "v2", tag="2", version="1.0.1")
    outcome = run_update(home=home, source=v2, yes=True)
    assert outcome.status == "applied" and outcome.generation == 1, outcome
    assert _gen(home) == 1 and _gen(home, "last-good") == 0  # not last-good until its own updater has run
    assert "The rule, 2." in _skill_text(home)
    assert st.load_state(st.layout(home))["kit_code_verified"] == [0]
    run = run_generation_cli(home, 1, "selfcheck")
    assert run.returncode == 0, run.stderr
    assert _gen(home, "last-good") == 1 and st.load_state(st.layout(home))["kit_code_verified"] == [0, 1]
    assert os.path.realpath(home / ".claude/hooks/fix_at_source.py").endswith("generations/1/hooks/fix_at_source.py")
    assert "applied" in [row["action"] for row in st.read_ledger(st.layout(home))]
    assert run_update(home=home, source=v2, yes=True).status == "up-to-date"


def test_an_unsigned_release_is_announced_not_applied_without_yes(installed):
    home, tmp = installed
    v2 = make_source(tmp / "v2", tag="2", version="1.0.1")
    outcome = run_update(home=home, source=v2)
    assert outcome.status == "available" and "an update is available" in outcome.message
    assert _gen(home) == 0 and st.generation_numbers(st.layout(home)) == [0]
    assert "an update is available" in st.layout(home).notice_file.read_text()


def test_a_hook_that_crashes_on_fixture_input_is_refused_at_preflight(installed):
    home, tmp = installed
    bad = make_source(tmp / "bad", tag="2", hook_exit=3)
    outcome = run_update(home=home, source=bad, yes=True)
    assert outcome.status == "refused" and "fix_at_source.py" in outcome.message
    lay = st.layout(home)
    assert _gen(home) == 0 and "The rule, 1." in _skill_text(home)
    assert st.generation_numbers(lay) == [0]  # the staged generation went to the trash
    assert any("refused" in p.name for p in lay.trash_dir.iterdir())
    assert run_update(home=home, source=bad, yes=True).status == "held"  # not retried on this machine


def test_a_release_that_fails_health_is_rolled_back_on_its_own(installed):
    home, tmp = installed
    v2 = make_source(tmp / "v2", tag="2", version="1.0.1")

    def health(*, home, base, release, optional, settled):
        return ["injected failure"] if os.path.realpath(base).endswith("/1") else []

    outcome = run_update(home=home, source=v2, yes=True, health=health)
    assert outcome.status == "rolled-back"
    assert _gen(home) == 0 and _gen(home, "last-good") == 0
    assert "The rule, 1." in _skill_text(home)
    assert os.path.realpath(home / ".claude/hooks/fix_at_source.py").endswith("generations/0/hooks/fix_at_source.py")
    ledger = st.read_ledger(st.layout(home))
    assert "injected failure" in next(r for r in ledger if r["action"] == "rolled-back")["why"]
    assert st.load_state(st.layout(home))["held"][0]["item"].startswith("release:1.0.1")


def test_a_capability_not_yet_accepted_holds_the_release_before_anything_is_staged(installed):
    home, tmp = installed
    wide = make_source(tmp / "wide", tag="2", version="1.0.1", events=("SessionEnd",))
    outcome = run_update(home=home, source=wide, yes=True)
    lay = st.layout(home)
    assert outcome.status == "held" and "SessionEnd" in outcome.message
    assert st.generation_numbers(lay) == [0] and _gen(home) == 0
    assert any(r["action"] == "held" and r["widened"] for r in st.read_ledger(lay))
    assert "SessionEnd" in lay.notice_file.read_text()
    assert accept("1.0.1", home=home).status == "applied"
    assert run_update(home=home, source=wide, yes=True).status == "applied"
    settings = json.loads((home / ".claude/settings.json").read_text())
    assert "SessionEnd" in settings["hooks"] and _gen(home) == 1


def test_decline_stops_a_held_release_for_good(installed):
    home, tmp = installed
    wide = make_source(tmp / "wide", tag="2", version="1.0.1", events=("SessionEnd",))
    run_update(home=home, source=wide, yes=True)
    decline("1.0.1", home=home)
    assert run_update(home=home, source=wide, yes=True).status == "held"
    assert st.load_state(st.layout(home))["declined"]


def test_a_broken_updater_in_the_release_is_caught_at_preflight(installed):
    home, tmp = installed
    broken = make_source(tmp / "broken", tag="2", broken_kit=True)
    assert run_update(home=home, source=broken, yes=True).status == "refused"
    assert _gen(home) == 0


def test_tampered_files_are_refused(installed):
    home, tmp = installed
    v2 = make_source(tmp / "v2", tag="2", version="1.0.1")
    write_release(v2)
    (v2 / "hooks/fix_at_source.py").write_text("import sys\nsys.exit(0)  # swapped\n")
    outcome = run_update(home=home, source=v2, yes=True)
    assert outcome.status == "refused" and _gen(home) == 0


def _make_key(tmp):
    key = tmp / "key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    pub = (tmp / "key.pub").read_text().strip()
    signers = tmp / "allowed_signers"
    signers.write_text(f'equerry-release namespaces="equerry-kit" {pub}\n')
    return key, signers


def _sign(key, manifest):
    subprocess.run(["ssh-keygen", "-Y", "sign", "-q", "-f", str(key), "-n", "equerry-kit", str(manifest)], check=True)


@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="ssh-keygen is not installed")
def test_a_signed_release_applies_without_yes_and_a_bad_signature_stops(tmp_path):
    key, signers = _make_key(tmp_path)
    v1 = make_source(tmp_path / "v1", tag="1")
    home = make_home(tmp_path)
    copy_install(home, v1)
    run_adopt(home=home, source=v1, allowed_signers=signers)
    v2 = make_source(tmp_path / "v2", tag="2", version="1.0.1")
    _sign(key, write_release(v2))
    assert run_update(home=home, source=v2).status == "applied"
    v3 = make_source(tmp_path / "v3", tag="3", version="1.0.2")
    _sign(key, write_release(v3))
    manifest = json.loads((v3 / "release.json").read_text())
    manifest["version"] = "9.9.9"  # changed after signing
    (v3 / "release.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    outcome = run_update(home=home, source=v3, yes=True)
    assert outcome.status == "refused" and "signature" in outcome.message and _gen(home) == 1


def test_older_generations_move_to_the_trash_keeping_three_and_last_good(installed):
    home, tmp = installed
    for n in range(2, 7):
        src = make_source(tmp / f"v{n}", tag=str(n), version=f"1.0.{n}")
        outcome = run_update(home=home, source=src, yes=True)
        assert outcome.status == "applied"
        mark_verified(st.layout(home), outcome.generation)
    lay = st.layout(home)
    assert st.generation_numbers(lay) == [3, 4, 5]  # numbered 1..5 after adopt's 0; last three kept
    assert _gen(home) == 5 and _gen(home, "last-good") == 5
    assert len([p for p in lay.trash_dir.iterdir() if "-generation-" in p.name]) == 3
    assert not lay.generation(0).exists()


def test_rollback_and_pause(installed):
    home, tmp = installed
    run_update(home=home, source=make_source(tmp / "v2", tag="2", version="1.0.1"), yes=True)
    assert rollback(home=home).status == "rolled-back" and _gen(home) == 0
    assert "The rule, 1." in _skill_text(home)
    set_paused(True, home=home)
    v3 = make_source(tmp / "v3", tag="3", version="1.0.2")
    assert run_update(home=home, source=v3).status == "paused"
    set_paused(False, home=home)
    assert run_update(home=home, source=v3, yes=True).status == "applied"


def test_update_before_adopt_says_so(tmp_path):
    assert run_update(home=make_home(tmp_path), source=make_source(tmp_path / "s")).status == "not-installed"


def test_stage_release_is_all_or_nothing_in_naming(installed):
    home, tmp = installed
    lay = st.layout(home)
    src = make_source(tmp / "v2", tag="2")
    from equerry.kit.release import build_release
    number = stage_release(lay, build_release(src), src)
    assert (lay.generation(number) / "release.json").is_file()
    assert not list(lay.generations_dir.glob(".staging-*"))
