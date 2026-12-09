"""Build and read ``release.json``: what a release ships and what it may do.

``build_release(source)`` reads a checkout (or an unpacked tag) of the shipping repository
and describes it: the commit, the version, each component (files, where it is placed, hash),
the hashes of every earlier shipped version of each component (``previous_hashes``, from the
repository's tags, else from the history of those files, so an installer can tell an old copy
from a person's edit), and the release's declared ``capabilities``. CI generates it; it is not
committed.

The shipping layout is the constants below. A generation (the folder an update stages) has
the same shape: ``skills/<name>/``, ``hooks/<file>``, ``hooks/registrations.json``,
``claude-md/<name>.md``, ``kit_code/equerry_kit/`` and ``release.json``.
"""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from pathlib import Path

from .hashing import (IGNORED_NAMES, sha256_bytes, text_hash, tree_files, tree_hash, tree_hash_of)

SCHEMA = 1
RELEASE_FILE = "release.json"
SIGNATURE_FILE = "release.json.sig"
SHIPPED_SKILLS = ("fix-at-source",)
SKILLS_SRC = ".claude/skills"
HOOKS_SRC = "hooks"
REGISTRATIONS_SRC = "hooks/registrations.json"
INSTRUCTIONS_SRC = "templates/claude-md"
KIT_SRC = "equerry/kit"
KIT_CODE_DIR = "kit_code/equerry_kit"
BOOTSTRAP_REL = "data/bootstrap.py"
CAPABILITIES_EXTRA = "capabilities_extra.json"
HOOKS_LIVE = ".claude/hooks"
SKILLS_LIVE = ".claude/skills"
CLAUDE_MD_LIVE = ".claude/CLAUDE.md"
SETTINGS_LIVE = ".claude/settings.json"
LIST_CAPABILITIES = ("hook_events", "skills", "agents", "allowed_tools", "packages", "hosts",
                     "paths", "permission_rules", "env")
_MARKER_ID = re.compile(r"^<!-- equerry: (.+?)(?:\.| -->)")


# --- reading the source -------------------------------------------------------------------------

def frontmatter(text: str) -> dict:
    """The top-level ``key: value`` pairs of a ``---`` frontmatter block (folded text joined).

    >>> frontmatter("---\\nname: x\\ndescription: >-\\n  one\\n  two\\n---\\nbody")
    {'name': 'x', 'description': 'one two'}
    """
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    out: dict = {}
    key = None
    for line in lines[1:]:
        if line.strip() == "---":
            break
        match = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", line)
        if match:
            key, value = match.group(1), match.group(2).strip()
            out[key] = "" if value in (">", ">-", "|", "|-") else value
        elif key and line.startswith((" ", "\t", "-")):
            out[key] = (out[key] + " " + line.strip()).strip()
    return out


def region_id(template_text: str) -> str:
    """The stable id in a block template's first marker line: ``fix-at-source block``."""
    match = _MARKER_ID.match(template_text.lstrip().splitlines()[0])
    if not match:
        raise ValueError("the instruction template does not start with an equerry marker")
    return match.group(1)


def render_command(registrations: dict, *, hooks_dir: str, file: str) -> str:
    """The ``command`` of a hook entry: the template of ``registrations.json`` filled in."""
    return registrations["command"].replace("{hooks}", hooks_dir).replace("{file}", file)


def settings_entries(registrations: dict, *, hooks_dir: str) -> list[dict]:
    """The settings entries as registrations render them: ``{event, matcher?, hook:{...}}``."""
    entries = []
    for row in registrations["hooks"]:
        entry = {"event": row["event"],
                 "hook": {"type": "command", "timeout": row["timeout"],
                          "command": render_command(registrations, hooks_dir=hooks_dir, file=row["file"])}}
        if row.get("matcher"):
            entry["matcher"] = row["matcher"]
        entries.append(entry)
    return entries


def _version(source: Path) -> str:
    try:
        return tomllib.loads((source / "pyproject.toml").read_text())["project"]["version"]
    except (OSError, KeyError, tomllib.TOMLDecodeError):
        return "0"


def _git(source: Path, *args: str) -> str | None:
    try:
        run = subprocess.run(["git", "-C", str(source), *args], capture_output=True, text=True)
    except OSError:
        return None
    return run.stdout if run.returncode == 0 else None


def _file_entries(root: Path, base: Path, target_prefix: str) -> list[dict]:
    """``{path, sha256}`` for each counted file of ``root`` (a file or folder), generation-relative."""
    if root.is_file():
        return [{"path": target_prefix, "sha256": sha256_bytes(root.read_bytes())}]
    return [{"path": f"{target_prefix}/{rel.as_posix()}", "sha256": sha256_bytes((root / rel).read_bytes())}
            for rel in tree_files(root)]


# --- previous hashes (git tags, else history) -----------------------------------------------------

def _tree_hash_at(source: Path, rev: str, path: str) -> str | None:
    """The :func:`tree_hash` of ``path`` as it was at ``rev``, or ``None`` if it did not exist."""
    listing = _git(source, "ls-tree", "-r", "-z", rev, "--", path)
    if not listing:
        return None
    entries = []
    for row in filter(None, listing.split("\0")):
        meta, name = row.split("\t", 1)
        blob = subprocess.run(["git", "-C", str(source), "cat-file", "blob", meta.split()[2]], capture_output=True)
        if Path(name).name in IGNORED_NAMES or name.endswith(".pyc"):
            continue
        rel = "" if name == path else name[len(path) + 1:]
        entries.append((rel, sha256_bytes(blob.stdout)))
    if len(entries) == 1 and entries[0][0] == "":
        return entries[0][1]
    return tree_hash_of(entries)


def _text_hash_at(source: Path, rev: str, path: str) -> str | None:
    shown = _git(source, "show", f"{rev}:{path}")
    return None if shown is None else text_hash(shown)


def historical_revisions(source: Path, path: str) -> list[str]:
    """Revisions to read earlier versions of ``path`` from: the tags, else the commits touching it."""
    tags = (_git(source, "tag", "--list") or "").split()
    if tags:
        return tags
    return (_git(source, "log", "--format=%H", "--", path) or "").split()


def previous_hashes(source: Path, path: str, *, text: bool = False) -> list[str]:
    """Every distinct hash ``path`` ever had in the repository's tags (else history), sorted."""
    hasher = _text_hash_at if text else _tree_hash_at
    found = {hasher(source, rev, path) for rev in historical_revisions(source, path)}
    return sorted(h for h in found if h)


# --- the release --------------------------------------------------------------------------------

def _kit_root(source: Path) -> Path:
    """The kit package to ship: the source's own copy, else the one running now."""
    own = source / KIT_SRC
    return own if own.is_dir() else Path(__file__).parent


def _skill_component(source: Path, name: str) -> dict:
    src = f"{SKILLS_SRC}/{name}"
    return {"id": f"skill:{name}", "kind": "skill", "src": src, "hash": tree_hash(source / src),
            "files": _file_entries(source / src, source, f"skills/{name}"),
            "placement": {"live": f"{SKILLS_LIVE}/{name}", "target": f"skills/{name}"},
            "previous_hashes": previous_hashes(source, src)}


def _hook_component(source: Path, file: str) -> dict:
    src = f"{HOOKS_SRC}/{file}"
    return {"id": f"hook:{file}", "kind": "hook", "src": src, "hash": tree_hash(source / src),
            "files": _file_entries(source / src, source, f"hooks/{file}"),
            "placement": {"live": f"{HOOKS_LIVE}/{file}", "target": f"hooks/{file}"},
            "previous_hashes": previous_hashes(source, src)}


def _instruction_component(source: Path, template: Path) -> dict:
    src = template.relative_to(source).as_posix()
    text = template.read_text()
    return {"id": f"instruction:{template.stem}", "kind": "instruction", "src": src, "hash": text_hash(text),
            "files": _file_entries(template, source, f"claude-md/{template.name}"),
            "placement": {"file": CLAUDE_MD_LIVE, "region": region_id(text),
                          "target": f"claude-md/{template.name}"},
            "previous_hashes": previous_hashes(source, src, text=True)}


def _settings_component(source: Path) -> dict:
    registrations = source / REGISTRATIONS_SRC
    return {"id": "settings:hooks", "kind": "settings", "src": REGISTRATIONS_SRC,
            "hash": tree_hash(registrations),
            "files": _file_entries(registrations, source, "hooks/registrations.json"),
            "placement": {"file": SETTINGS_LIVE, "target": "hooks/registrations.json"},
            "previous_hashes": []}


def _code_component(source: Path) -> dict:
    root = _kit_root(source)
    return {"id": "code:kit", "kind": "code", "src": KIT_SRC, "hash": tree_hash(root),
            "files": _file_entries(root, source, KIT_CODE_DIR), "placement": None, "previous_hashes": []}


def derive_capabilities(source: Path, components: list[dict]) -> dict:
    """What the release may do, derived from its files plus the hand-kept ``capabilities_extra.json``."""
    registrations = json.loads((source / REGISTRATIONS_SRC).read_text())
    events = sorted({f"{r['event']}:{r['matcher']}" if r.get("matcher") else r["event"]
                     for r in registrations["hooks"]})
    skills, tools = [], set()
    for comp in components:
        if comp["kind"] != "skill":
            continue
        skills.append(comp["id"].split(":", 1)[1])
        raw = frontmatter((source / comp["src"] / "SKILL.md").read_text()).get("allowed-tools", "")
        tools.update(t.strip() for t in raw.split(",") if t.strip())
    extra_file = _kit_root(source) / CAPABILITIES_EXTRA
    extra = json.loads(extra_file.read_text()) if extra_file.exists() else {}
    caps = {key: sorted(extra.get(key, [])) for key in LIST_CAPABILITIES}
    caps.update(hook_events=events, skills=sorted(skills), allowed_tools=sorted(tools | set(caps["allowed_tools"])),
                bootstrap_sha256=tree_hash(_kit_root(source) / BOOTSTRAP_REL),
                instructions_sha256=sha256_bytes("".join(c["hash"] for c in components if c["kind"] == "instruction").encode()))
    return caps


def build_release(source: str | Path) -> dict:
    """Describe the checkout at ``source`` as a release manifest (a plain dict)."""
    source = Path(source).resolve()
    registrations = json.loads((source / REGISTRATIONS_SRC).read_text())
    hook_files = sorted({row["file"] for row in registrations["hooks"]})
    components = [_skill_component(source, name) for name in SHIPPED_SKILLS]
    components += [_hook_component(source, f) for f in hook_files]
    components += [_instruction_component(source, t) for t in sorted((source / INSTRUCTIONS_SRC).glob("*.md"))]
    components += [_settings_component(source), _code_component(source)]
    return {"schema": SCHEMA, "source": "equerry", "version": _version(source),
            "commit": (_git(source, "rev-parse", "HEAD") or "").strip() or None,
            "components": components, "capabilities": derive_capabilities(source, components)}


def write_release(source: str | Path, *, out: str | Path | None = None) -> Path:
    """Build the manifest of ``source`` and write it (default ``<source>/release.json``)."""
    out = Path(out) if out else Path(source) / RELEASE_FILE
    out.write_text(json.dumps(build_release(source), indent=2, sort_keys=True) + "\n")
    return out


def load_release(path: str | Path) -> dict:
    """Read a ``release.json`` (a file, or a folder holding one)."""
    path = Path(path)
    return json.loads((path / RELEASE_FILE if path.is_dir() else path).read_text())


def component(release: dict, kind: str) -> list[dict]:
    """The components of ``release`` of one kind."""
    return [c for c in release["components"] if c["kind"] == kind]


def target_prefix(comp: dict) -> str:
    """Where a component's files sit inside a generation (the folder or file path they share)."""
    return KIT_CODE_DIR if comp["kind"] == "code" else comp["placement"]["target"]


def source_files(source: str | Path, comp: dict):
    """Yield ``(manifest entry, path in the source tree)`` for each file of ``comp``."""
    source = Path(source)
    root = _kit_root(source) if comp["kind"] == "code" else source / comp["src"]
    prefix = target_prefix(comp)
    for entry in comp["files"]:
        rel = entry["path"][len(prefix) + 1:]
        yield entry, (root / rel if rel else root)
