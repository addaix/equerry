"""Probes: is what is placed in a home actually working?

One suite, run three ways: on a throwaway fixture home against a staged generation
(preflight), on the live home after a switch (health), and on demand (``equerry kit check``).
Each probe returns problems as plain strings; an empty list is healthy.

* each skill: the link resolves and ``SKILL.md`` has a ``name`` and a ``description``;
* each hook script: run directly (not through the registered command, whose ``|| true`` guard
  would hide a crash) with fixture JSON on stdin for each registered event, exit 0 within the
  event's timeout, with ``HOME`` and ``CLAUDE_CONFIG_DIR`` pointed at the home being checked;
* each block: its markers are present exactly once;
* ``settings.json``: valid JSON holding the expected entries;
* the updater code of the generation imports under ``python3 -I``.

Every probe runs ``python3`` from the PATH (a stock Mac has 3.9), never the interpreter running the updater.
"""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from . import regions
from .place import hook_entries, live_path
from .release import KIT_CODE_DIR, component, frontmatter, load_release

HOOK_FIXTURES = {
    "UserPromptSubmit": {"hook_event_name": "UserPromptSubmit", "session_id": "kit-check", "prompt": "hello"},
    "PostToolUse": {"hook_event_name": "PostToolUse", "session_id": "kit-check", "tool_name": "Bash",
                    "tool_input": {"command": "ls"}, "tool_response": {}},
    "Stop": {"hook_event_name": "Stop", "session_id": "kit-check", "stop_hook_active": True,
             "transcript_path": ""},
}
PYTHON = "python3"  # what the registered hook commands and the bootstrap run: a stock interpreter, found on PATH
DEFAULT_HOOK_TIMEOUT_S = 10
IMPORT_TIMEOUT_S = 20
KIT_IMPORT_CODE = ("import sys; sys.path.insert(0, sys.argv[1]); "
                   "import equerry_kit.cli, equerry_kit.update")


def isolated_env(home: Path) -> dict[str, str]:
    """An environment that sees only ``home``: ``HOME`` and ``CLAUDE_CONFIG_DIR`` point at it."""
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(home), "CLAUDE_CONFIG_DIR": str(Path(home) / ".claude")}
    return env


def probe_skill(live: Path) -> list[str]:
    skill_md = live / "SKILL.md"
    if not skill_md.is_file():
        return [f"skill {live.name}: SKILL.md does not resolve"]
    meta = frontmatter(skill_md.read_text(encoding="utf-8"))
    return [f"skill {live.name}: frontmatter has no {key}" for key in ("name", "description") if not meta.get(key)]


def probe_hook(live: Path, rows: list[dict], *, home: Path, python: str = PYTHON) -> list[str]:
    """Run the hook script at ``live`` once per registered event on fixture input."""
    if not live.is_file():
        return [f"hook {live.name}: does not resolve"]
    problems = []
    for row in rows:
        payload = HOOK_FIXTURES.get(row["event"], {"hook_event_name": row["event"]})
        try:
            run = subprocess.run([python, str(live)], input=json.dumps(payload), text=True,
                                 capture_output=True, env=isolated_env(home), cwd=home,
                                 timeout=row.get("timeout", DEFAULT_HOOK_TIMEOUT_S))
        except subprocess.TimeoutExpired:
            problems.append(f"hook {live.name} on {row['event']}: timed out")
            continue
        except OSError:
            problems.append(f"hook {live.name} on {row['event']}: cannot run {python}")
            continue
        if run.returncode != 0:
            problems.append(f"hook {live.name} on {row['event']}: exit {run.returncode}")
    return problems


def probe_block(path: Path, rid: str, *, optional: bool) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
    except UnicodeDecodeError:
        return [] if optional else [f"{path.name}: is not UTF-8"]
    starts, ends = regions.count_regions(text, rid), sum(1 for line in text.splitlines() if line.startswith(regions.END_PREFIX + rid))
    if starts == 0 and optional:
        return []
    if (starts, ends) != (1, 1):
        return [f"block {rid}: {starts} start and {ends} end markers (expected one each)"]
    return []


def probe_settings(path: Path, expected: list[dict], *, optional: bool, settled: bool = True) -> list[str]:
    try:
        settings = json.loads(path.read_text())
    except FileNotFoundError:
        return [] if optional else [f"{path.name}: missing"]
    except ValueError:
        return [f"{path.name}: not valid JSON"]
    if optional or not settled:
        return []
    found = {regions._entry_key(e) for e in regions.entries_in(settings, [e["hook"]["command"] for e in expected])}
    return [f"{path.name}: entry for {e['event']} is missing" for e in expected if regions._entry_key(e) not in found]


def probe_code(base: Path, *, python: str = PYTHON) -> list[str]:
    code = Path(base) / KIT_CODE_DIR
    try:
        run = subprocess.run([python, "-I", "-c", KIT_IMPORT_CODE, str(code.parent)],
                             capture_output=True, text=True, timeout=IMPORT_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired):
        return [f"updater code of the generation cannot be run with {python}"]
    return [] if run.returncode == 0 else ["updater code of the generation does not import"]


def run_checks(*, home: str | Path, base: str | Path, release: dict | None = None,
               optional: frozenset[str] = frozenset(), settled: bool = True, python: str = PYTHON) -> list[str]:
    """Every problem found in ``home`` for the generation at ``base`` (empty: healthy).

    ``optional`` names components the person declined or holds; their absence is not a problem.
    ``settled=False`` is the health check right after a switch, before the shared regions are
    brought in line: new settings entries and a new block are not expected yet (the file must still be valid)."""
    home, base = Path(home), Path(base)
    release = release or load_release(base)
    problems: list[str] = []
    registrations = json.loads((base / "hooks" / "registrations.json").read_text(encoding="utf-8"))
    for comp in component(release, "skill"):
        if comp["id"] not in optional:
            problems += probe_skill(live_path(home, comp))
    for comp in component(release, "hook"):
        if comp["id"] not in optional:
            rows = [r for r in registrations["hooks"] if r["file"] == comp["placement"]["live"].rsplit("/", 1)[-1]]
            problems += probe_hook(live_path(home, comp), rows, home=home, python=python)
    for comp in component(release, "instruction"):
        problems += probe_block(home / comp["placement"]["file"], comp["placement"]["region"],
                                optional=comp["id"] in optional or not settled)
    for comp in component(release, "settings"):
        problems += probe_settings(home / comp["placement"]["file"], hook_entries(base, home),
                                   optional=comp["id"] in optional, settled=settled)
    problems += probe_code(base, python=python)
    return problems
