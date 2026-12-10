"""Projects: the card at a project repo's root, the registry in the principal's equerry, and name resolution.

The schema is a file, ``schemas/project.schema.json``, and is the one source of truth; this
module only loads documents and checks them against it. Both documents are untrusted input
(a card arrives with a cloned repo): YAML is read with consent's loader (unique keys, no
anchors or aliases), unknown keys are refused, a tool is a catalogue id and never a shell
string, and a path is ``$PP``-relative. See ``docs/projects.md``.

>>> entry = {"schema": "equerry/project-entry/v1", "name": "garden", "aliases": ["the garden"],
...          "repo": "example-org/garden", "status": "active"}
>>> resolve("The Garden", [entry])["name"]
'garden'
>>> entry_path(entry)
'$PP/garden'
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import Any

import jsonschema

from equerry.consent import ConsentError, read_yaml

SCHEMA_FILE = "schemas/project.schema.json"
#: Where a checkout lives when the entry gives no ``path``: ``$PP/<repo name>``.
PATH_ROOT = "$PP"


class ProjectError(ValueError):
    """A card or entry is malformed, or a name does not resolve to exactly one project."""


@cache
def schema() -> dict:
    """The project schema, read from its file."""
    return json.loads(files("equerry").joinpath(SCHEMA_FILE).read_text(encoding="utf-8"))


def validate(doc: Any) -> dict:
    """``doc`` if it is a valid card or registry entry; else a :class:`ProjectError` naming each fault."""
    if not isinstance(doc, Mapping):
        raise ProjectError("a project document is a mapping")
    kind = {"equerry/project/v1": "Card", "equerry/project-entry/v1": "RegistryEntry"}.get(doc.get("schema"))
    if kind is None:
        raise ProjectError("`schema` must be equerry/project/v1 (a card) or equerry/project-entry/v1 (a registry entry)")
    root = {**schema(), "oneOf": [{"$ref": f"#/$defs/{kind}"}]}
    validator = jsonschema.Draft202012Validator(root)
    faults = sorted(validator.iter_errors(dict(doc)), key=lambda e: list(map(str, e.path)))
    if faults:
        raise ProjectError("; ".join(_fault(e) for e in _leaves(faults)))
    return dict(doc)


def _leaves(errors: Iterable) -> list:
    out = []
    for e in errors:
        out.extend(_leaves(e.context) if e.context else [e])
    return out


def _fault(e) -> str:
    where = "/".join(map(str, e.path)) or "(document)"
    return f"{where}: {e.message}"[:300] if e.validator in ("additionalProperties", "required") else f"{where}: invalid value"


def _read(text: str) -> dict:
    try:
        return read_yaml(text)
    except ConsentError as exc:
        raise ProjectError(str(exc).replace("the table", "the document").replace("a consent table", "a project document")) from None


def read_card_text(text: str) -> dict:
    """YAML text as a mapping (unique keys, no anchors or aliases), not yet validated."""
    doc = _read(text)
    if not isinstance(doc, dict):
        raise ProjectError("a project document is a mapping")
    return doc


def _load(path: str | Path) -> dict:
    return validate(read_card_text(Path(path).read_text(encoding="utf-8")))


def load_card(path: str | Path) -> dict:
    """A project card (``project.yaml``), validated."""
    doc = _load(path)
    if doc["schema"] != "equerry/project/v1":
        raise ProjectError("not a project card (schema equerry/project/v1)")
    return doc


def load_entry(path: str | Path) -> dict:
    """One registry entry (``projects/<name>.yaml``), validated."""
    doc = _load(path)
    if doc["schema"] != "equerry/project-entry/v1":
        raise ProjectError("not a registry entry (schema equerry/project-entry/v1)")
    return doc


def load_registry(directory: str | Path) -> list[dict]:
    """Every ``*.yaml`` entry in ``directory`` (one file per project), validated; names must be unique."""
    entries = []
    for p in sorted(Path(directory).glob("*.yaml")):
        try:
            entries.append(load_entry(p))
        except ProjectError as exc:
            raise ProjectError(f"{p.name}: {exc}") from None
    names = [e["name"] for e in entries]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise ProjectError(f"a project name is given in two files: {', '.join(twice)}")
    return entries


def _key(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().casefold())


def resolve(name_or_alias: str, registry: Iterable[Mapping]) -> dict:
    """The one entry a name or alias denotes. Never guesses: none or several raises, listing the candidates."""
    entries = list(registry)
    want = _key(name_or_alias)
    hits = [e for e in entries if want in {_key(e["name"]), *map(_key, e.get("aliases", ()))}]
    if len(hits) == 1:
        return dict(hits[0])
    if not hits:
        known = ", ".join(sorted(e["name"] for e in entries)) or "none"
        raise ProjectError(f"no project is called {name_or_alias!r}; known: {known}")
    raise ProjectError(f"{name_or_alias!r} is ambiguous: {', '.join(sorted(e['name'] for e in hits))}")


def entry_path(entry: Mapping) -> str:
    """Where the checkout is: the entry's ``path`` ($PP-relative), else ``$PP/<repo name>``."""
    return entry.get("path") or f"{PATH_ROOT}/{entry['repo'].split('/', 1)[1]}"


def main(argv: list[str]) -> int:
    """``equerry projects list|show|resolve|check <dir> [name]``: JSON on stdout, exit 1 on a refusal."""
    import argparse

    ap = argparse.ArgumentParser(prog="equerry projects")
    ap.add_argument("command", choices=["list", "show", "resolve", "check"])
    ap.add_argument("directory", help="a registry folder (projects/); for `check`, also a project.yaml card")
    ap.add_argument("name", nargs="?", help="a project name or alias (show, resolve)")
    args = ap.parse_args(argv)
    try:
        if args.command == "check" and Path(args.directory).is_file():
            out: Any = {"ok": True, "checked": [load_card(args.directory)["name"]]}
        else:
            reg = load_registry(args.directory)
            if args.command == "check":
                out = {"ok": True, "checked": [e["name"] for e in reg]}
            elif args.command == "list":
                out = [{k: e.get(k) for k in ("name", "aliases", "repo", "status")} for e in reg]
            else:
                if not args.name:
                    ap.error(f"`{args.command}` needs a project name")
                e = resolve(args.name, reg)
                out = {**e, "path": entry_path(e)} if args.command == "resolve" else e
    except (ProjectError, OSError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1
    print(json.dumps(out, indent=2))
    return 0
