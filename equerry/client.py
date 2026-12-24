"""A client team: one repository with its own leader, letters, logs and wall, made in one command.

``new`` writes the team's files into a project folder and never replaces one that is there:
the leader as the folder's main agent, the delivery manager who tracks what was said, the page that says whom to call for what, one letter per
team that applies, links to the leads this framework ships, and the wall (:mod:`equerry.walls`).
``check`` reports what went stale on that page. What the pieces are for: ``docs/client-teams.md``.

    python -m equerry client new <folder> --code <code name> --principal <id> --repo <owner/name>
    python -m equerry client check <folder>

>>> import tempfile
>>> folder = tempfile.mkdtemp()
>>> made = new(folder, code="larkspur", principal="ada-example", repo="example-org/port", teams=["legal"], link=False)
>>> "TEAM.md" in made["written"], new(folder, code="larkspur", principal="ada-example",
...     repo="example-org/port", teams=["legal"], link=False)["written"]
(True, [])
>>> links("see [a](docs/a.md), [b](https://github.com/o/r), [c](#top)")
['docs/a.md', 'https://github.com/o/r']
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from collections.abc import Callable, Iterable, Sequence
from datetime import date
from importlib.resources import files
from pathlib import Path

from equerry import projects, walls

TEMPLATES = "templates/client-team"
#: Template file -> where it goes in the client's repository. The team files are per team.
PLACES = {
    "project.yaml": "project.yaml", "CLAUDE.md": "CLAUDE.md", "PLAN.md": "PLAN.md", "LATER.md": "LATER.md", "TEAM.md": "TEAM.md",
    "settings.json": ".claude/settings.json", "team-lead.md": ".claude/agents/team-lead.md",
    "delivery-manager.md": ".claude/agents/delivery-manager.md",
    "file_before_stop.py": ".claude/hooks/file_before_stop.py",
}
TEAM_FILES = ("engagement.md", "roster.yaml")
#: What client work usually needs. Any team with a ``<team>-lead`` can be named instead.
DFLT_TEAMS = ("bizdev", "legal", "finance", "engineering", "testing")
SHARED_AGENTS = ("checker", "contradictor", "navigator")
SHARED_SKILLS = ("equerry-team", "equerry-lead", "equerry-council", "client-idea")
PAGE = "TEAM.md"
_ORG = re.compile(r"<!--\s*experts-org:\s*([A-Za-z0-9-]+)\s*-->")
_GITHUB = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+?)(?:/(?:blob|tree)/([^/]+)/(.+?))?/?(?:#.*)?$")
#: The placeholder the template leaves for the organisation that holds the experts.
NO_ORG = "OWNER"


def _fill(text: str, fields: dict[str, str]) -> str:
    for name, value in fields.items():
        text = text.replace("{{%s}}" % name, value)
    return text


def _template(name: str) -> str:
    return files("equerry").joinpath(f"{TEMPLATES}/{name}").read_text(encoding="utf-8")


def _framework() -> Path | None:
    """The checkout that holds the leads and their skills, or ``None`` (an installed wheel)."""
    root = Path(__file__).resolve().parents[1]
    return root if (root / ".claude" / "agents" / "checker.md").is_file() else None


def _team_row(team: str) -> str:
    return f"| `{team}-lead` | the {team} side of an ask | the `equerry-team` skill; letter: [teams/{team}](teams/{team}/engagement.md) |\n"


def new(folder: str | Path, *, code: str, principal: str, repo: str, teams: Sequence[str] = DFLT_TEAMS,
        names: Sequence[str] = (), sessions: Sequence[str] = (), folders: Sequence[str] = (),
        repos: Sequence[str] = (), link: bool = True, framework: str | Path | None = None) -> dict:
    """Write a client team into ``folder``. ``{written, kept, linked, notes}``, paths relative to it.

    ``code`` is the name others may say; ``names`` (regular expressions) are the ones they may
    not. ``folders``, ``repos`` and ``sessions`` widen the wall beyond this repository and the
    sessions opened in it. ``link`` adds relative links to the leads and skills in ``framework``
    (default: the checkout this module runs from).
    """
    root = Path(folder).expanduser().resolve()
    written, kept, linked, notes = [], [], [], []

    def put(where: str, text: str) -> None:
        target = root / where
        if target.exists() or target.is_symlink():
            kept.append(where)
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        written.append(where)

    fields = {"code": code, "principal": principal, "repo": repo, "date": date.today().isoformat(),
              "teams": "".join(map(_team_row, teams))}
    projects.validate(projects.read_card_text(_fill(_template("project.yaml"), fields)))  # refuse before writing
    for name, where in PLACES.items():
        put(where, _fill(_template(name), fields))
    for team in teams:
        for name in TEAM_FILES:
            put(f"teams/{team}/{name}", _fill(_template(name), {**fields, "team": team}))
    put("teams/records/README.md", "The team's logs, one folder per team. Kept here because each line repeats an ask.\n")
    put(walls.WALL_FILE, json.dumps({
        "schema": walls.SCHEMA, "code": code, "folders": list(folders),
        "repos": list(dict.fromkeys([repo, *repos])), "sessions": list(sessions), "names": list(names),
    }, indent=2, ensure_ascii=False) + "\n")
    if not names:
        notes.append("the wall lists no names yet: add the client's to .claude/wall.json, so pages can be neutralised")
    if link:
        source = Path(framework).resolve() if framework else _framework()
        if source is None:
            notes.append("the leads were not linked: this equerry is not a checkout; give --framework")
        else:
            wanted = [f"agents/{a}.md" for a in (*SHARED_AGENTS, *(f"{t}-lead" for t in teams))]
            wanted += [f"skills/{s}" for s in (*SHARED_SKILLS, *(f"equerry-{t}" for t in teams))]
            for item in wanted:
                target, place = source / ".claude" / item, root / ".claude" / item
                if not target.exists():
                    notes.append(f"no {item} in the framework: not linked")
                elif place.exists() or place.is_symlink():
                    kept.append(f".claude/{item}")
                else:
                    place.parent.mkdir(parents=True, exist_ok=True)
                    place.symlink_to(os.path.relpath(target, place.parent))
                    linked.append(f".claude/{item}")
    return {"folder": str(root), "written": written, "kept": kept, "linked": linked, "notes": notes}


# ------------------------------------------------------------------ check


def links(text: str) -> list[str]:
    """The addresses a page links to, anchors within the page left out."""
    found = re.findall(r"\]\(([^)\s]+)", text)
    return [f for f in dict.fromkeys(found) if not f.startswith("#")]


def _gh(*args: str) -> tuple[bool, str]:
    out = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60)
    return out.returncode == 0, out.stdout if out.returncode == 0 else out.stderr


def _anchor(heading: str) -> str:
    """The anchor GitHub gives a heading.

    >>> _anchor("Test **more** for less, L1 to L5")
    'test-more-for-less-l1-to-l5'
    """
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def _dead(address: str, root: Path, gh: Callable[..., tuple[bool, str]]) -> str | None:
    if not re.match(r"[a-z]+:", address):
        name, _, anchor = address.partition("#")
        path = root / name
        if not path.exists():
            return f"dead link: {address}"
        if not (anchor and path.suffix == ".md"):
            return None
        headings = re.findall(r"^#+ +(.+)$", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
        return None if anchor in map(_anchor, headings) else f"no such section: {address}"
    at_github = _GITHUB.match(address)
    if not at_github:
        return None  # other sites are not fetched
    repo, ref, path = at_github.groups()
    ok, said = gh("api", f"repos/{repo}" + (f"/contents/{path}?ref={ref}" if path else ""), "--silent")
    if ok:
        return None
    return f"dead link: {address}" if "404" in said else f"could not check: {address} ({said.strip()[:80]})"


def _clone(repo: str, into: str) -> None:
    subprocess.run(["gh", "repo", "clone", repo, into, "--", "--quiet"], check=True, capture_output=True, timeout=300)


def crossed(repo: str, never: Sequence[str], *, clone: Callable[[str, str], None] = _clone) -> list[str]:
    """What a repository the client may read holds that it must not: one line per file or commit.

    Reads the files as they are now, and everything the history of every branch ever added,
    names and messages included. Says where, never what: a file whose *name* is the problem is
    given by its folder.
    """
    pattern = re.compile("|".join(f"(?:{n})" for n in never), re.IGNORECASE)
    with tempfile.TemporaryDirectory() as into:
        clone(repo, into)
        root, found = Path(into), []
        for path in sorted(p for p in root.rglob("*") if p.is_file() and ".git" not in p.relative_to(root).parts):
            name = path.relative_to(root)
            if pattern.search(str(name)):
                top = name.parent == Path(".") or pattern.search(str(name.parent))
                found.append(f"{repo}: a file name in {'the top folder or below' if top else name.parent} must not be there")
            elif pattern.search(path.read_text(encoding="utf-8", errors="ignore")):
                found.append(f"{repo}: {name} holds something that must not be there")
        log = subprocess.run(["git", "-C", into, "log", "--all", "-p", "-m", "--no-color", "--format=%x00%h%x01%B%x02"],
                             capture_output=True, encoding="utf-8", errors="ignore", check=True).stdout
        for commit in filter(None, map(str.strip, log.split("\x00"))):
            sha, _, rest = commit.partition("\x01")
            message, _, patch = rest.partition("\x02")
            if pattern.search(message):
                found.append(f"{repo}: the message of commit {sha} holds something that must not be there")
            if any(pattern.search(line) for line in patch.splitlines() if line.startswith("+")):
                found.append(f"{repo}: commit {sha} added something that must not be there; it stays in the history")
    return list(dict.fromkeys(found))


def check(folder: str | Path, *, gh: Callable[..., tuple[bool, str]] = _gh,
          clone: Callable[[str, str], None] = _clone) -> dict:
    """``{ok, problems}`` for a client's repository.

    The card and the wall must read; every link of the page must resolve; every repository of
    the experts' organisation (the page's ``experts-org`` comment) must be mentioned on the
    page, if only to say it does not apply; every followed page must exist; nothing the card
    keeps out of a shared repository may be in it (:func:`crossed`); every
    linked agent and skill must still be there.
    """
    root = Path(folder).expanduser().resolve()
    problems = []
    try:
        card = projects.load_card(root / "project.yaml")
        code = walls.load_wall(root / walls.WALL_FILE).code
        if code != card["name"]:
            problems.append("project.yaml and .claude/wall.json give two code names")
        problems += [f"followed page missing: {f['page']}" for f in card.get("followed") or []
                     if not (root / f["page"]).is_file()]
        for shared in card.get("shared") or []:
            try:
                problems += crossed(shared["repo"], shared["never"], clone=clone)
            except subprocess.SubprocessError:
                problems.append(f"could not read {shared['repo']} to check it")
    except (OSError, ValueError, re.error) as exc:
        problems.append(f"the card or the wall cannot be read: {exc}")
    page = (root / PAGE).read_text(encoding="utf-8")
    problems += filter(None, (_dead(a, root, gh) for a in links(page)))
    for org in _ORG.findall(page):
        if org == NO_ORG:
            problems.append(f"{PAGE} does not say which organisation holds the experts (experts-org)")
            continue
        ok, said = gh("repo", "list", org, "--no-archived", "--limit", "200", "--json", "name", "-q", ".[].name")
        if not ok:
            problems.append(f"could not list the experts of {org}")
            continue
        problems += [f"expert not on the page: {org}/{name}" for name in said.split()
                     if not re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(name), page)]
    broken: Iterable[Path] = (p for kind in ("agents", "skills") for p in sorted((root / ".claude" / kind).glob("*"))
                              if p.is_symlink() and not p.exists())
    problems += [f"broken link to the framework: {p.relative_to(root)}" for p in broken]
    return {"ok": not problems, "problems": problems}


def main(argv: Sequence[str]) -> int:
    """``equerry client new|check <folder>``: JSON on stdout, exit 1 when something needs fixing."""
    import argparse

    ap = argparse.ArgumentParser(prog="equerry client")
    sub = ap.add_subparsers(dest="command", required=True)
    make = sub.add_parser("new", help="write a client team into a project folder; nothing there is replaced")
    make.add_argument("folder")
    make.add_argument("--code", required=True, help="the neutral name others may say (a slug)")
    make.add_argument("--principal", required=True, help="the principal's acquaint id")
    make.add_argument("--repo", required=True, help="owner/name of this repository")
    make.add_argument("--team", action="append", dest="teams", help=f"repeatable; default: {', '.join(DFLT_TEAMS)}")
    make.add_argument("--name", action="append", dest="names", default=[], help="a name that must not get out (a regular expression)")
    make.add_argument("--session", action="append", dest="sessions", default=[], help="a session elsewhere that may come in")
    make.add_argument("--also-folder", action="append", dest="folders", default=[], help="another folder to wall")
    make.add_argument("--also-repo", action="append", dest="repos", default=[], help="another repository to wall")
    make.add_argument("--framework", help="the equerry checkout to link the leads from")
    sub.add_parser("check", help="what went stale on the page").add_argument("folder")
    args = vars(ap.parse_args(list(argv)))
    command = args.pop("command")
    try:
        if command == "check":
            out = check(args["folder"])
        else:
            args["teams"] = args["teams"] or DFLT_TEAMS
            out = {"ok": True, **new(args.pop("folder"), **args)}
    except (projects.ProjectError, OSError) as exc:
        out = {"ok": False, "error": str(exc)}
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0 if out["ok"] else 1
