"""Fixtures for the kit tests, built in code (never copied from a real home): a shipping repository
and a home with a copy-install in it."""

import json
import shutil
import subprocess
from pathlib import Path

import equerry.kit

KIT_PACKAGE = Path(equerry.kit.__file__).parent
MARKER_START = "<!-- equerry: fix-at-source block. An installer puts this section in the home's CLAUDE.md. -->"
MARKER_END = "<!-- /equerry: fix-at-source block -->"
REGISTRATIONS = {
    "command": '[ -f "{hooks}/{file}" ] && python3 "{hooks}/{file}" || true',
    "hooks": [
        {"file": "fix_at_source.py", "event": "UserPromptSubmit", "timeout": 10},
        {"file": "fix_at_source.py", "event": "PostToolUse", "matcher": "Bash", "timeout": 10},
        {"file": "fix_at_source.py", "event": "Stop", "timeout": 10},
    ],
}


def block_text(tag: str, *, end_marker: bool = True) -> str:
    return "\n".join([MARKER_START, "## Fix at the source", "", f"The rule, version {tag}.", "",
                      *([MARKER_END] if end_marker else [])]).rstrip("\n") + "\n"


def _other_shipped_skills() -> tuple:
    """The shipped skills besides fix-at-source, read at call time so a test that patches the list is honoured."""
    from equerry.kit import release
    return tuple(name for name in release.SHIPPED_SKILLS if name != "fix-at-source")


def make_source(root: Path, *, tag: str = "1", version: str = "1.0.0", hook_exit: int = 0,
                events: tuple = (), end_marker: bool = True, broken_kit: bool = False,
                allowed_tools: str = "", command: str | None = None, failing_selfcheck: bool = False,
                extra_skill: str | None = None) -> Path:
    """Write a shipping repository (not a git repo yet) whose files carry ``tag``."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "pyproject.toml").write_text(f'[project]\nname = "fixture"\nversion = "{version}"\n')
    skill = root / ".claude/skills/fix-at-source"
    (skill / "references").mkdir(parents=True, exist_ok=True)
    tools = f"allowed-tools: {allowed_tools}\n" if allowed_tools else ""
    (skill / "SKILL.md").write_text(f"---\nname: fix-at-source\ndescription: >-\n  The rule, {tag}.\n{tools}---\nBody {tag}.\n")
    (skill / "references/settings.md").write_text(f"settings {tag}\n")
    (root / "hooks").mkdir(exist_ok=True)
    (root / "hooks/fix_at_source.py").write_text(
        f"import json, sys\njson.load(sys.stdin)\nsys.exit({hook_exit})  # {tag}\n")
    registrations = json.loads(json.dumps(REGISTRATIONS))
    if command:
        registrations["command"] = command
    for name in _other_shipped_skills():  # every skill the kit ships must exist in a shipping repository
        other = root / ".claude/skills" / name
        other.mkdir(parents=True, exist_ok=True)
        (other / "SKILL.md").write_text(f"---\nname: {name}\ndescription: a shipped skill, {tag}\n---\nBody {tag}.\n")
    if extra_skill:
        extra = root / ".claude/skills" / extra_skill
        extra.mkdir(parents=True, exist_ok=True)
        (extra / "SKILL.md").write_text(f"---\nname: {extra_skill}\ndescription: another skill, {tag}\n---\nBody.\n")
    registrations["hooks"] += [{"file": "fix_at_source.py", "event": e, "timeout": 10} for e in events]
    (root / "hooks/registrations.json").write_text(json.dumps(registrations, indent=2))
    (root / "templates/claude-md").mkdir(parents=True, exist_ok=True)
    (root / "templates/claude-md/fix-at-source.md").write_text(block_text(tag, end_marker=end_marker))
    if broken_kit or failing_selfcheck:
        shutil.copytree(KIT_PACKAGE, root / "equerry/kit", ignore=shutil.ignore_patterns("__pycache__"),
                        dirs_exist_ok=True)
    if broken_kit:
        (root / "equerry/kit/update.py").write_text("this is not python (\n")
    if failing_selfcheck:  # imports fine, passes preflight, but its own first run fails
        with open(root / "equerry/kit/update.py", "a") as handle:
            handle.write("\n\ndef run_selfcheck(**_):\n    raise SystemExit(7)\n")
    return root


KIT_RUN = ("import sys; sys.path.insert(0, sys.argv[1]); "
           "from equerry_kit.cli import main; sys.exit(main(sys.argv[2:]))")


def run_generation_cli(home: Path, number: int, *args: str, python: str = "python3", env: dict | None = None):
    """Run a generation's own updater code the way the bootstrap does."""
    code = home / f".local/share/equerry-kit/sources/equerry/generations/{number}/kit_code"
    return subprocess.run([python, "-I", "-c", KIT_RUN, str(code), "--home", str(home), *args],
                          capture_output=True, text=True, env=env, timeout=240)


def git(root: Path, *args: str) -> str:
    run = subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
                         check=True, capture_output=True, text=True)
    return run.stdout


def commit(root: Path, message: str = "release") -> None:
    if not (root / ".git").exists():
        git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", message)


def make_home(tmp: Path) -> Path:
    home = tmp / "home"
    (home / ".claude").mkdir(parents=True)
    return home


def copy_install(home: Path, source: Path, *, block: str | None = None, person_text: str = "# My notes\n\nMine.\n",
                 settings_extra: dict | None = None) -> None:
    """What an earlier copying installer left: the skill, the hook, the settings entries, the block."""
    claude = home / ".claude"
    shutil.copytree(source / ".claude/skills/fix-at-source", claude / "skills/fix-at-source")
    (claude / "hooks").mkdir(exist_ok=True)
    shutil.copy2(source / "hooks/fix_at_source.py", claude / "hooks/fix_at_source.py")
    hooks_dir = str(claude / "hooks")
    command = REGISTRATIONS["command"].replace("{hooks}", hooks_dir).replace("{file}", "fix_at_source.py")
    settings: dict = {"model": "mine", "hooks": {}}
    for row in REGISTRATIONS["hooks"]:
        group = {"hooks": [{"type": "command", "command": command, "timeout": row["timeout"]}]}
        if row.get("matcher"):
            group["matcher"] = row["matcher"]
        settings["hooks"].setdefault(row["event"], []).append(group)
    settings.update(settings_extra or {})
    (claude / "settings.json").write_text(json.dumps(settings, indent=2))
    text = block if block is not None else (source / "templates/claude-md/fix-at-source.md").read_text()
    (claude / "CLAUDE.md").write_text(person_text + "\n" + text)
