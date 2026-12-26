"""The wall: who is refused, who is not, and names coming out of shared pages. All names invented."""

import json
import os
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

import pytest

from equerry import walls

SCRIPT = Path(walls.__file__).with_name("wall.py")


@pytest.fixture
def world(tmp_path):
    """Two projects, one walled, a second walled folder elsewhere, and two live sessions."""
    home = tmp_path / "home"
    pp = tmp_path / "pp"
    port, other, extra = pp / "projects" / "acme-port", pp / "projects" / "garden", tmp_path / "clients" / "acme"
    for folder in (port / ".claude", other, extra, home / ".claude" / "sessions", home / ".config"):
        folder.mkdir(parents=True)
    (port / "PLAN.md").write_text("plan")
    (port / walls.WALL_FILE).write_text(json.dumps({
        "schema": walls.SCHEMA, "code": "larkspur", "folders": [str(extra)], "repos": ["example/acme-port"],
        "sessions": ["acme-lead"], "names": ["acme"]}))
    for sid, name in (("s-in", "acme-lead"), ("s-out", "gardener")):
        (home / ".claude" / "sessions" / f"{sid}.json").write_text(json.dumps({"sessionId": sid, "name": name}))
    config = home / "walls.json"
    config.write_text(json.dumps({"roots": [str(pp / "projects")]}))

    def ask(tool, args, *, session="s-out", started_in=other, cwd=None):
        env = {k: v for k, v in os.environ.items() if k != "PP"}
        out = subprocess.run(
            [sys.executable, str(SCRIPT), "hook"], text=True, capture_output=True,
            input=json.dumps({"session_id": session, "cwd": str(cwd or started_in), "tool_name": tool, "tool_input": args}),
            env={**env, "HOME": str(home), "CLAUDE_PROJECT_DIR": str(started_in), walls.CONFIG_ENV: str(config)})
        assert out.returncode == 0
        return json.loads(out.stdout)["hookSpecificOutput"] if out.stdout.strip() else None

    ask.pp, ask.port, ask.other, ask.extra, ask.config, ask.home = pp, port, other, extra, config, home
    return ask


def _calls(w):
    return [
        ("Read", {"file_path": str(w.port / "PLAN.md")}),
        ("Read", {"file_path": str(w.port / "PLAN.md").upper()} if sys.platform == "darwin" else {"file_path": str(w.port)}),
        ("Read", {"file_path": str(w.extra / "a.txt")}),
        ("Write", {"file_path": str(w.port / "new.md"), "content": "x"}),
        ("Grep", {"pattern": "x", "path": str(w.port)}),
        ("Bash", {"command": f"cat {w.port}/PLAN.md"}),
        ("Bash", {"command": "cat ../acme-port/PLAN.md | head"}),
        ("Bash", {"command": f"cd '{w.port}' && ls"}),
        ("Bash", {"command": "cd .. && cd acme-port && cat PLAN.md"}),
        ("Bash", {"command": 'rg x "$PP/projects/acme-port"'}),
        ("Bash", {"command": "rg --file=${PP}/projects/acme-port/PLAN.md x"}),
        ("Bash", {"command": "gh api repos/Example/acme-port/contents/PLAN.md"}),
        ("WebFetch", {"url": "https://github.com/example/acme-port", "prompt": "x"}),
        ("mcp__forge__read_file", {"repo": "example/acme-port", "path": "PLAN.md"}),
    ]


def test_an_unrelated_session_is_refused_and_told_the_code_name_only(world):
    for tool, args in _calls(world):
        answer = world(tool, args)
        assert answer and answer["permissionDecision"] == "deny", (tool, args)
        assert "larkspur" in answer["permissionDecisionReason"]
        assert "acme" not in answer["permissionDecisionReason"].lower()


def test_the_projects_own_sessions_are_not_locked_out(world):
    for tool, args in _calls(world):
        assert world(tool, args, session="s-in") is None, (tool, args)  # by name, from another folder
        assert world(tool, args, session="unknown", started_in=world.port) is None  # started in the project
        assert world(tool, args, session="unknown", started_in=world.extra) is None  # in its other folder


def test_unrelated_work_is_not_touched(world):
    for tool, args in [
        ("Read", {"file_path": str(world.other / "notes.md")}),
        ("Bash", {"command": f"ls {world.pp}/projects/acme-portal"}),
        ("Bash", {"command": "gh repo view example/acme-portal && echo acme-port-2"}),
        ("Bash", {"command": f"cd {world.other} && git status"}),
        ("WebFetch", {"url": "https://example.org/acme-port", "prompt": "x"}),
        ("Bash", {"command": "gh repo view example/acme-port.github.io"}),
        ("Bash", {"command": 'git commit -m "it works; see ../notes"'}),
    ]:
        assert world(tool, args) is None, (tool, args)


def test_being_in_the_folder_does_not_open_it(world):
    assert world("Bash", {"command": "ls"}, cwd=world.port)["permissionDecision"] == "deny"
    assert world("Grep", {"pattern": "x"}, cwd=world.port)["permissionDecision"] == "deny"
    assert world("Bash", {"command": f"cd {world.other} && git status"}, cwd=world.port) is None


def test_known_gap_a_search_from_above_is_not_seen(world):
    """Stated in docs/client-teams.md. If this starts to fail, correct the page."""
    assert world("Bash", {"command": f"rg plan {world.pp}"}) is None


@pytest.mark.parametrize("command", [
    "pushd .. && cat acme-port/PLAN.md", "cd -- .. && cat acme-port/PLAN.md", "cd -P .. ; cat acme-port/PLAN.md",
    "git -C .. show HEAD:x acme-port/PLAN.md", "gh repo view acme-port", "gh repo clone acme-port x",
    "make -C../acme-port all", "mkdir -p build && (cd build && cmake ..) && cat ../acme-port/PLAN.md",
    "(cd /tmp && ls); cat ../acme-port/PLAN.md", "cd nosuch/x || cat ../acme-port/PLAN.md", "cd && cat $OLDPWD/x ../acme-port/a",
    "curl -d @../acme-port/PLAN.md x", "docker run -v $PWD/../acme-port:/w x", "clang -I../acme-port a.c",
    "PYTHONPATH=/x:../acme-port/src python a.py", "cat {../acme-port/PLAN.md,x}", "cat ${PP}/projects/acme-port/PLAN.md", 'bash -c "cat ../acme-port/PLAN.md"', "cat <<X\nit's\nX\ncat ../acme-port/PLAN.md"])
def test_other_ways_to_say_the_same_folder(world, command):
    assert world("Bash", {"command": command}), command


def test_tools_that_are_neither_files_nor_shell(world):
    for args in ({"path": f"{world.port}/PLAN.md"}, {"path": "PP/projects/acme-port/PLAN.md"},
                 {"owner": "example", "repo": "acme-port"}, {"url": f"file://{world.port}/PLAN.md"}):
        assert world("mcp__x__read", args), args
    assert world("WebFetch", {"url": f"file://{world.port}/PLAN.md", "prompt": "x"})
    assert world("mcp__x__send", {"text": "either/or, and/or", "owner": "example", "repo": "garden"}) is None


def test_globs_are_read_from_their_own_folder(world):
    above = str(world.pp / "projects")
    assert world("Glob", {"path": above, "pattern": "acme-port/**"})
    assert world("Grep", {"path": above, "glob": "acme-port/*.md", "pattern": "x"})
    assert world("Glob", {"path": above, "pattern": "garden/**"}) is None


def test_a_folder_with_a_space_or_an_accent(world):
    wall = world.port / walls.WALL_FILE
    doc = json.loads(wall.read_text())
    for name in ("Acme Corp", unicodedata.normalize("NFD", "société")):
        folder = world.home / name
        folder.mkdir()
        wall.write_text(json.dumps({**doc, "folders": [str(folder)]}))
        typed = unicodedata.normalize("NFC", str(folder))
        assert world("Bash", {"command": f'cat "{typed}/a.txt"'}) and world("Read", {"file_path": f"{typed}/a.txt"})


def test_git_worktrees_are_inside_the_wall(world):
    def git(*args):
        subprocess.run(["git", "-C", str(world.port), "-c", "user.name=a", "-c", "user.email=a@example.org", *args],
                       check=True, capture_output=True)
    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "x")
    tree = world.home / "trees" / "one"
    git("worktree", "add", "-q", str(tree))
    assert world("Read", {"file_path": str(tree / "PLAN.md")})
    assert world("Bash", {"command": "gh pr list -R example/acme-port"}, started_in=tree) is None


@pytest.mark.parametrize("bad", [
    {"repos": "example/acme-port"}, {"repos": [""]}, {"repos": ["acme-port"]}, {"folders": "/x"}, {"folders": ["/"]},
    {"folders": ["~"]}, {"folders": [".."]}, {"folders": ["$PP/clients/acme"]}, {"names": [""]}])
def test_a_malformed_wall_is_refused_whole_and_stops_nobody(world, bad):
    wall = world.port / walls.WALL_FILE
    wall.write_text(json.dumps({**json.loads(wall.read_text()), **bad}))
    with pytest.raises(ValueError):
        walls.load_wall(wall)
    assert world("Bash", {"command": 'git status && git commit -m "fix a bug" | wc -l'}) is None


def test_a_name_that_is_no_expression_keeps_the_wall_and_is_hidden(world):
    wall = world.port / walls.WALL_FILE
    wall.write_text(json.dumps({**json.loads(wall.read_text()), "names": ["C++ Corp"]}))
    assert world("Read", {"file_path": str(world.port / "PLAN.md")})
    assert walls.neutralise("for C++ Corp", walls.load([world.pp / "projects"])) == "for larkspur"


def test_many_folders_and_long_commands_stay_quick(world):
    lines = "\n".join(f"git -C ../garden{i} log | grep -C 3 x" for i in range(60))
    long = "cat <<X > a\n" + "\n".join(f"word{i} a/b{i}" for i in range(20_000)) + "\nX"
    for command in (lines, long):
        begun = time.monotonic()
        assert world("Bash", {"command": command}) is None
        assert time.monotonic() - begun < walls.wall.HOOK_TIMEOUT_S / 2
    assert world("Bash", {"command": lines + "\ncat ../acme-port/PLAN.md"})


def _asked(monkeypatch, command, cwd):
    """The paths a command names, and how often the disk was asked about one."""
    real, asked = os.lstat, []
    monkeypatch.setattr(os, "lstat", lambda path, **more: asked.append(path) or real(path, **more))
    paths = walls.wall._paths({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(cwd)}, {})
    monkeypatch.undo()
    return paths, len(asked)


def test_the_disk_is_asked_about_each_part_of_a_path_once(world, monkeypatch):
    (world.other / "a").mkdir()
    few = _asked(monkeypatch, "cat a/b", world.other)[1]
    paths, asked = _asked(monkeypatch, "cat " + " ".join(f"a/b{i} none/c{i}" for i in range(500)), world.other)
    assert {str(world.other / "a" / "b499"), str(world.other / "none" / "c499")} <= paths
    assert asked <= few + 500 + 2


@pytest.mark.parametrize("odd", ["\ud83d", "a/\ud83d", "x" * 300, "é/ü"])
def test_a_word_that_is_no_file_name_leaves_the_wall_up(world, odd):
    assert world("Bash", {"command": f"cat {world.port}/PLAN.md; echo {odd}"})
    assert world("Bash", {"command": f"cd {world.port} && git commit -m 'fix {odd}'"})
    assert world("Bash", {"command": f"echo {odd}"}) is None


def test_only_a_folder_given_with_big_c_is_where_later_words_start(world):
    assert world("Bash", {"command": "make -C/" + str(world.port.parent).lstrip("/") + " acme-port"})
    assert world("Bash", {"command": "clang -I/" + str(world.port.parent).lstrip("/") + " acme-port"}) is None


def test_a_path_through_links_is_where_they_lead(world):
    here = world.other
    for name, to in {"up": "..", "in": "../acme-port", "chain": "in", "one": "two", "two": "one", "file": "a"}.items():
        (here / name).symlink_to(to)
    (here / "a").write_text("x")
    words = ["up/acme-port/x", "up/garden/in/x", "chain/../garden/a", "none/../in", "in/none/..", "./file", "file/x", "one/x", "one/../in",
             "~/x", "/", "//", "..", "", "in//.//x", f"{here}/up/up", "PLAN.md"]
    known = {}
    for word in words:
        leads = os.path.realpath(walls.wall._real(word, str(here)))  # twice, for what follows a loop
        assert walls.wall._join(word, str(here), known) == leads, word
        assert walls.wall._join(word, str(here), {}) == leads, word
    assert world("Bash", {"command": "cd one/../in && cat PLAN.md"})  # after links that go round
    assert world("Bash", {"command": "cat chain/PLAN.md"}) and world("Bash", {"command": "cat none/x a file"}) is None


@pytest.mark.parametrize("odd", ["\0", "a\0b", "a/\0", "~\0", "\ud83d", "~\ud83d", "a/\ud83d", "~\ud83d/x"])
def test_every_tool_reads_a_name_no_file_can_have_as_a_path_that_is_not_there(world, odd):
    port, above = str(world.port), str(world.port.parent)
    refused = [
        ("Bash", {"command": f"cat {port}/PLAN.md; echo {odd}"}),
        ("Bash", {"command": f"echo '{odd}' it's; cd {above}; cat acme-port/PLAN.md"}),
        ("Bash", {"command": f"cd {odd}; cat {port}/PLAN.md"}),
        ("Read", {"file_path": f"{port}/{odd}"}),
        ("Read", {"file_path": f"../acme-port/{odd}/x"}),
        ("Grep", {"path": port, "pattern": "x", "glob": odd}),
        ("Glob", {"path": above, "pattern": f"acme-port/{odd}"}),
        ("mcp__x__send", {"path": f"{port}/PLAN.md", "text": f"a/{odd}"}),
    ]
    for tool, args in refused:
        assert world(tool, args), (tool, args)
    assert world("Bash", {"command": "ls"}, cwd=f"{port}/{odd}")
    assert world("Read", {"file_path": f"{port}/PLAN.md"}, cwd=f"{world.other}/{odd}")
    for tool, args in [("Bash", {"command": f"echo {odd}"}), ("Read", {"file_path": f"{world.other}/{odd}"}),
                       ("mcp__x__send", {"text": f"a/{odd}"}), ("Glob", {"pattern": odd})]:
        assert world(tool, args) is None, (tool, args)


def test_a_zero_byte_ends_a_word(world):
    assert world("Bash", {"command": f"cat {world.port}\0x"})
    assert world("Bash", {"command": f"cat x\0{world.port}/PLAN.md"})


def test_a_zero_byte_in_a_name_is_dropped_as_a_shell_does(world):
    assert world("Bash", {"command": f"cat {world.port.parent}/ac\0me-port/PLAN.md"})


def test_a_connector_s_text_is_read_however_deep_it_is():
    value = {"owner": "a", "repo": "b/c"}
    for _ in range(5000):
        value = [{"in": value}]
    assert sorted(walls.wall._texts(value)) == ["a", "b/c"] and list(walls.wall._pairs(value)) == ["a/b/c"]


@pytest.fixture
def linked(world):
    """``garden/lk`` leads to a folder deeper elsewhere, and ``garden/up`` to the folder of projects."""
    deep = world.home / "one" / "two" / "three"
    deep.mkdir(parents=True)
    (world.other / "sub").mkdir()
    (world.other / "lk").symlink_to(deep)
    (world.other / "up").symlink_to("..")
    (deep / "back").symlink_to(world.other / "sub")
    return world


@pytest.mark.parametrize("command", [
    "cd lk/../../acme-port; cat PLAN.md",
    "cd lk && cd ../../acme-port && cat PLAN.md",
    "cd lk; cd ..; cd ..; cat acme-port/PLAN.md",
    "pushd lk/../..; cat acme-port/PLAN.md",
    "cd lk && cd ../.. && git -C . show HEAD:x acme-port",
    "cd lk && cd ../.. && make -C./acme-port",
    "cd lk && cd ../.. && git -C acme-port log",
    "(cd sub && ls); cd lk/../../acme-port && ls",
    'bash -c "cd lk/../../acme-port && ls"',
    "cd -P lk/back; cat ../../acme-port/PLAN.md",
    "cd -P lk/back/../../acme-port; ls",
    "cd lk/back && cat ../../acme-port/PLAN.md",
    "cd -P lk/back && cd ../lk && cd ../../acme-port && cat PLAN.md",
    "cd lk/.. && cd up/../projects && cat acme-port/PLAN.md",  # not there but through the link
    "cd lk/back/../..; cat acme-port/PLAN.md",
    "cd lk && cd ../../.. && git -C projects show acme-port",
    "cd -PL lk/../..; cat acme-port/PLAN.md",  # the last of the two counts
    "cd -P -L lk; cd ../../acme-port && cat PLAN.md",
    "cd -LP lk/back; cd ../..; ls acme-port",
    "cd lk && cd .. && cd -P -e lk/back && cd .. && cd .. && ls acme-port",  # another option leaves -P be
    "cd lk && cd .. && cd up/../projects/.. && cat projects/acme-port/PLAN.md",  # some shells look at each part
    "cd lk/back && cd .. && git -C .. show acme-port",
    "cd lk && cd .. && git -C .. show acme-port",
    "cd lk/back && cd .. && make -C../ acme-port",
    "cd none; cd lk/../../acme-port; ls",
    "cd lk; cd ~/l; cd ..; cat $WAY/PLAN.md",
    "cd lk; cd; cd b; cd ..; cd ..; ls acme-port",
])
def test_cd_through_a_link_is_read_as_the_shell_and_as_the_system_do(linked, command):
    (linked.home / "l").symlink_to("one/two/three")
    (linked.home / "b").symlink_to(linked.other / "sub")
    command = command.replace("$WAY", os.path.relpath(linked.port, linked.home))
    assert linked("Bash", {"command": command}), command


@pytest.mark.parametrize("cwd, command", [
    ("garden/lk/..", "cd none; cat ../acme-port/PLAN.md"),
    ("garden/up/../projects/garden", "cd none; cat ../acme-port/PLAN.md"),
    ("garden/up/../projects/garden", "cd none; cd ../acme-port; ls"),
    ("garden/lk/../..", "ls acme-port"),
    ("garden/up/../projects", "ls acme-port"),
    (".", "git -C garden log; ls acme-port"),
])
def test_later_words_are_read_from_where_the_shell_began_too(linked, cwd, command):
    assert linked("Bash", {"command": command}, cwd=f"{linked.other.parent}/{cwd}")


@pytest.mark.skipif(os.sep != "/", reason="elsewhere a move is read one way")
@pytest.mark.parametrize("moves, leads", [
    (["lk"], "THREE"), (["lk", ".."], "GARDEN"), (["lk/.."], "GARDEN"), (["lk/back/.."], "THREE"),
    (["-P lk", ".."], "TWO"), (["-P lk", "../../.."], "HOME"), (["-P lk/.."], "TWO"),
    (["none"], "GARDEN/none"), (["none", ".."], "GARDEN"), (["none/a/b", ".."], "GARDEN/none/a"),
    (["none", "a", "../.."], "GARDEN"), (["none/a", "../../.."], "PROJECTS"), (["none", "lk", ".."], "GARDEN/none"),
    (["-P none", "a", ".."], "GARDEN/none"), (["-P none", "../lk"], "THREE"),
    (["loop"], "GARDEN/loop"), (["loop", ".."], "GARDEN"),
    (["/"], "/"), (["/", "..", "../.."], "/"), (["/", "../.."], "/"), (["-P /", ".."], "/"),
    (["lk", "GARDEN", ".."], "PROJECTS"), (["none", "GARDEN", ".."], "PROJECTS"),
    (["lk/../only"], "TWO/only"), (["lk/../only", ".."], "TWO"),  # not there but through the link
    (["lk/../file"], "TWO/file"),  # a file there, a folder through the link
    (["lk/../nowhere"], "GARDEN/nowhere"),
    (["a/" * 200, "../" * 199], "GARDEN/a"), (["a/" * 200, "../" * 200], "GARDEN"), (["a"] * 200 + [".."] * 201, "PROJECTS"),
    (["a/" * 200, "GARDEN/lk/../only"], "TWO/only"),
])
def test_where_a_shell_is_after_some_moves(linked, moves, leads):
    two = linked.home / "one" / "two"
    for folder in ("only", "file"):
        (two / folder).mkdir()
    (linked.other / "file").write_text("")
    (linked.other / "loop").symlink_to("loop")
    names = {"THREE": two / "three", "TWO": two, "HOME": linked.home, "GARDEN": linked.other, "PROJECTS": linked.other.parent}

    def real(path):
        name, slash, rest = path.partition("/")
        return f"{os.path.realpath(names[name])}{slash}{rest}" if name in names else path

    trail = walls.wall._Trail(real("GARDEN"), {})
    for move in moves:
        word = move.removeprefix("-P ")
        reached = trail.move(real(word), links_first=word != move)
        assert trail.leads in reached
    assert trail.leads == real(leads)


def test_a_start_reached_through_a_link_is_read_both_ways(linked):
    cwd = f"{linked.other}/lk/back"
    assert linked("Bash", {"command": "cd ../../..; cat acme-port/PLAN.md"}, cwd=cwd)
    assert linked("Bash", {"command": "cd ../..; cat acme-port/PLAN.md"}, cwd=cwd)


def test_a_bare_cd_goes_home(linked):
    way = os.path.relpath(linked.port, linked.home)
    assert linked("Bash", {"command": f"cd lk; cd; cat {way}/PLAN.md"})
    (linked.home / "l").symlink_to("one/two/three")
    assert linked("Bash", {"command": f"cd lk; cd; cd l; cd ..; cat {way}/PLAN.md"})


def test_cd_through_a_link_to_open_folders_passes(linked):
    for command in ("cd lk && ls", "cd lk/.. && cat notes.md", "cd lk && cd .. && cat a/b", "cd lk/../../garden && ls",
                    "cd lk && cat ../../acme-port/PLAN.md"):  # from three, up two: not the project folders
        assert linked("Bash", {"command": command}) is None, command


def test_a_file_tool_or_a_connector_that_tidies_its_paths_is_read_so(linked):
    for tool, args in [("Read", {"file_path": f"{linked.other}/lk/../../acme-port/PLAN.md"}),
                       ("Read", {"file_path": f"{linked.other}/lk/back/../../acme-port/PLAN.md"}),
                       ("Grep", {"pattern": "x", "path": "lk/../../acme-port"}),
                       ("Glob", {"path": "lk", "pattern": "../../acme-port/*"}),
                       ("Glob", {"path": "lk/../..", "pattern": "acme-port/*"}),
                       ("Grep", {"path": "lk/../..", "pattern": "x", "glob": "acme-port/**"}),
                       ("mcp__x__read", {"path": f"{linked.other}/lk/../../acme-port/PLAN.md"})]:
        assert linked(tool, args), (tool, args)
    assert linked("Bash", {"command": "cat ../acme-port/PLAN.md"}, cwd=f"{linked.other}/lk/..")
    assert linked("Read", {"file_path": f"{linked.other}/lk/../notes.md"}) is None


@pytest.mark.parametrize("moves", ["cd lk && cd .. && ", "cd sub && ", "cd none; cat a; ", "cd sub/../lk; ", "cd a..b; ", "cd a/b && cd ../c && ",
                                   "cd lk; cd a/b/c/d; cd ..; ", "cd a\n", "cd -P a\n", "cd a..\n", "DEEP cd .\n", "DEEP cd -P .\n"])
def test_many_moves_stay_quick(linked, moves):
    deep = "cd " + "a/" * 15_000 + "\n" if moves.startswith("DEEP ") else ""
    moves = moves.removeprefix("DEEP ")
    begun = time.monotonic()
    assert linked("Bash", {"command": deep + moves * (50_000 // len(moves)) + f"cat {linked.port}/PLAN.md"})
    assert time.monotonic() - begun < walls.wall.HOOK_TIMEOUT_S / 2


@pytest.mark.parametrize("command", ["", "cd", "cd -", "echo 'it", "cat a\0b", "cd &&", "-C", "git -C"])
def test_odd_commands_pass_quietly(world, command):
    assert world("Bash", {"command": command}) is None
    assert world("Bash", {"command": 3}) is None and world("Read", {}) is None


def test_the_switch(world):
    env = {**os.environ, "HOME": str(world.home), walls.CONFIG_ENV: str(world.config)}
    call = ("Read", {"file_path": str(world.port / "PLAN.md")})
    for command, shut in (("off", False), ("on", True)):
        out = subprocess.run([sys.executable, str(SCRIPT), command], env=env, text=True, capture_output=True, check=True)
        assert "larkspur" in out.stdout and "acme" not in out.stdout
        assert bool(world(*call)) is shut


def test_a_broken_wall_or_input_lets_calls_through_and_says_so(world):
    (world.port / walls.WALL_FILE).write_text("{")
    assert world("Read", {"file_path": str(world.port / "PLAN.md")}) is None
    with pytest.raises(ValueError):
        walls.load([world.pp / "projects"], strict=True)


def test_install_registers_once_and_keeps_a_copy(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(walls.CONFIG_ENV, str(tmp_path / "c.json"))
    settings = tmp_path / "settings.json"
    settings.write_text('{"model": "x", "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": []}]}}')
    for _ in range(2):
        assert walls.main(["install", "--root", str(tmp_path), "--settings", str(settings)]) == 0
    doc = json.loads(settings.read_text())
    assert doc["model"] == "x" and len(doc["hooks"]["PreToolUse"]) == 2
    assert len(list(tmp_path.glob("settings.json.bak-walls-*"))) == 1
    assert "already registered" in capsys.readouterr().out


def test_install_repairs_a_dead_registration_and_keeps_the_files_mode(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(walls.CONFIG_ENV, str(tmp_path / "c.json"))
    settings, empty = tmp_path / "settings.json", tmp_path / "empty.json"
    dead = f"[ -f {tmp_path}/walls/wall.py ] && x"
    settings.write_text(json.dumps({"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"command": dead}]}]}}))
    settings.chmod(0o600)
    empty.write_text("")
    ask = ["--settings", str(empty), "--settings", str(settings)]
    walls.main(["status", *ask])
    assert "its file is gone" in capsys.readouterr().out
    assert walls.main(["install", "--root", str(tmp_path), *ask]) == 1  # the empty file is said, and left
    assert empty.read_text() == "" and dead not in settings.read_text()
    assert "now points to this copy" in capsys.readouterr().out
    for path in (settings, *tmp_path.glob("settings.json.bak-walls-*")):
        assert path.stat().st_mode & 0o777 == 0o600


def test_install_mends_a_narrow_matcher_and_leaves_odd_files(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(walls.CONFIG_ENV, str(tmp_path / "c.json"))
    other = {"type": "command", "command": "mine"}
    files = {"a": {"hooks": {"PreToolUse": 5}}, "b": [], "c": {"hooks": {"PreToolUse": ["x"]}}, "d": {"x": "\ud83d"},
             "z": {"hooks": {"PreToolUse": [{"matcher": "Read", "hooks": [other, {"command": walls.wall.hook_command()}]}]}}}
    for name, doc in files.items():
        (tmp_path / name).write_text(json.dumps(doc))
    ask = [x for name in files for x in ("--settings", str(tmp_path / name))]
    assert walls.main(["status", *ask]) == 0
    assert "for some tools only" in capsys.readouterr().out
    before = {name: (tmp_path / name).read_text() for name in "abcd"}
    assert walls.main(["install", "--root", str(tmp_path), *ask]) == 1
    assert {name: (tmp_path / name).read_text() for name in "abcd"} == before
    assert not list(tmp_path.glob(".*"))  # no half-written file is left
    first, ours = json.loads((tmp_path / "z").read_text())["hooks"]["PreToolUse"]
    assert first == {"matcher": "Read", "hooks": [other]} and ours["matcher"] == walls.wall.MATCHER


def test_names_that_would_spoil_each_other():
    wall = walls.Wall("larkspur", (), names=(r"(a)b\1", r"(z)orb\1", "(?i)acme"))
    assert walls.neutralise("aba, zorbz, ACME", [wall]) == "larkspur, larkspur, larkspur"


def test_neutralise_keeps_the_text_around_an_address_and_short_words():
    wall = walls.Wall("larkspur", ("/p/oak-house",), repos=("example/tiller",), names=("acme", "Jo Field", "ace"))
    for before, after in [
        ('<a href="https://x.org/acme" class="b">', '<a href="(link withheld: larkspur)" class="b">'),
        ("|https://x.org/acme/1|next|", "|(link withheld: larkspur)|next|"),
        ("Jo-Field, jo_field, JoField, Jo%20Field, Jo\nField", ", ".join(["larkspur"] * 5)),
        ("a workplace interface, ACE", "a workplace interface, larkspur"),
        ("acme_port, claude/acme_fix, AcmeCorp, my_tiller", "larkspur_port, claude/larkspur_fix, larkspurCorp, my_larkspur"),
        ("OakHouse, oak_house_2", "larkspur, larkspur_2"),
        ("~/p/tiller and oak-house", "~/p/larkspur and larkspur"),
    ]:
        assert walls.neutralise(before, [wall]) == after


def test_neutralise_leaves_no_name_and_no_address():
    wall = walls.Wall("larkspur", (), repos=("example/tiller",), names=("acme", r"jo\s+field"))
    text = ("[example/ACME-port 9](https://github.com/example/acme-port/pull/9), https://x.org/acme?a=1 and "
            "[tool](https://x.org/tool) by Jo  Field in example/tiller; `cd ~/p/acme-port`")
    out = walls.neutralise(text, [wall])
    assert out == ("example/larkspur-port 9, (link withheld: larkspur) and [tool](https://x.org/tool) "
                   "by larkspur in larkspur; `cd ~/p/larkspur-port`")
    assert walls.neutralise(text, []) == text


@pytest.mark.skipif(not Path("/usr/bin/python3").exists(), reason="no system python3")
def test_it_runs_under_the_system_python(world):
    env = {**os.environ, "HOME": str(world.home), walls.CONFIG_ENV: str(world.config)}
    out = subprocess.run(["/usr/bin/python3", str(SCRIPT), "status"], env=env, text=True, capture_output=True)
    assert out.returncode == 0 and "larkspur" in out.stdout, out.stderr
