"""The catalogue of vetted tools a host can install on demand: its schema, and its reader.

``data/catalogue.yaml`` ships with the package; a host adds files of its own (the ``Catalogue:`` line
of its ``## equerry`` block). The schema is a file, ``schemas/catalogue.schema.json``, and is the one
source of truth. An entry says what a tool is for, how it is installed and removed, and everything it
changes. **This module runs none of it**: a session shows the entry to the principal, and runs its
commands after a yes. See ``docs/catalogue.md``.

>>> tool("printerkit")["changes"]["agents"]
['printer']
>>> tool("no-such-tool")
Traceback (most recent call last):
...
equerry.catalogue.CatalogueError: no tool is called 'no-such-tool'; known: printerkit
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import date
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import Any

import jsonschema

from equerry.consent import ConsentError, read_yaml

SCHEMA_FILE = "schemas/catalogue.schema.json"
SHIPPED = "data/catalogue.yaml"
#: What a one-line listing shows of an entry; the kinds of change that reach past the agent home are among it.
SUMMARY = ("name", "source", "use", "answers", "vetted", "consent", "note")
FAR_CHANGES = ("hooks", "system_packages")


class CatalogueError(ValueError):
    """A catalogue file is malformed, or a name is not in the catalogue."""


@cache
def schema() -> dict[str, Any]:
    """The catalogue's schema, read from its file."""
    return json.loads(files("equerry").joinpath(SCHEMA_FILE).read_text(encoding="utf-8"))


def validate(doc: Any) -> dict[str, Any]:
    """``doc`` if it is a valid catalogue; else a :class:`CatalogueError` naming each fault: a value is never quoted, an unknown field's name is."""
    if not isinstance(doc, Mapping):
        raise CatalogueError("a catalogue is a mapping")
    validator = jsonschema.Draft202012Validator(schema(), format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER)
    faults = sorted(validator.iter_errors(doc), key=lambda e: list(map(str, e.path)))
    if faults:
        raise CatalogueError("; ".join(_fault(e) for e in faults))
    names = [t["name"] for t in doc["tools"]]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise CatalogueError(f"a tool is given twice: {', '.join(twice)}")
    return dict(doc)


def _fault(error: jsonschema.ValidationError) -> str:
    where = "/".join(map(str, error.path)) or "(document)"
    # these two keep jsonschema's words: they name properties, not values
    return f"{where}: {error.message}"[:300] if error.validator in ("additionalProperties", "required") else f"{where}: invalid value"


def read_text(text: str) -> list[dict[str, Any]]:
    """The entries of a catalogue's YAML text (unique keys, no anchors or aliases), validated, defaults filled in."""
    try:
        doc = read_yaml(text)
    except ConsentError as exc:
        raise CatalogueError(str(exc).replace("the table", "the file").replace("a consent table", "a catalogue")) from None
    tools = doc.get("tools") if isinstance(doc, Mapping) else None
    for entry in tools if isinstance(tools, list) else ():
        vetted = entry.get("vetted") if isinstance(entry, Mapping) else None
        if isinstance(vetted, dict) and type(vetted.get("date")) is date:  # YAML reads a bare 2026-12-10 as a date
            vetted["date"] = vetted["date"].isoformat()
    default = schema()["$defs"]["Tool"]["properties"]["consent"]["default"]
    return [{"consent": default, **entry} for entry in validate(doc)["tools"]]


def load(extra: Iterable[str | Path] = ()) -> list[dict[str, Any]]:
    """The shipped entries, then those of each file in ``extra``, by name. A later entry of the same name takes
    the whole place of the earlier one, so a host can pin another version or say ``consent: "off"``. ``source`` is
    added to each: the file it comes from."""
    shipped = read_text(files("equerry").joinpath(SHIPPED).read_text(encoding="utf-8"))
    entries = {t["name"]: {**t, "source": f"equerry/{SHIPPED}"} for t in shipped}
    for path in map(Path, extra):
        try:
            own = read_text(path.expanduser().read_text(encoding="utf-8"))
        except (OSError, ValueError, RuntimeError) as exc:  # not there, not text or no path at all; no such home
            why = exc if isinstance(exc, CatalogueError) else type(exc).__name__
            raise CatalogueError(f"{path.name}: {why}") from None
        entries.update((t["name"], {**t, "source": str(path)}) for t in own)
    return [entries[name] for name in sorted(entries)]


def tool(name: str, extra: Iterable[str | Path] = ()) -> dict[str, Any]:
    """One entry, whole, by its exact name."""
    entries = {t["name"]: t for t in load(extra)}
    if name not in entries:
        raise CatalogueError(f"no tool is called {name!r}; known: {', '.join(entries) or 'none'}")
    return entries[name]


def summary(entry: Mapping[str, Any]) -> dict[str, Any]:
    """What a reader matching a need looks at, with what the tool changes beyond the agent home."""
    return {**{k: entry[k] for k in SUMMARY if k in entry}, **{k: entry["changes"][k] for k in FAR_CHANGES}}


def main(argv: list[str]) -> int:
    """``equerry catalogue list|show|check [name] [--file FILE ...]``: JSON on stdout, exit 1 on a refusal. Reads only."""
    import argparse

    ap = argparse.ArgumentParser(prog="equerry catalogue", description="Vetted tools this host could install. Reads only.")
    ap.add_argument("command", choices=["list", "show", "check"])
    ap.add_argument("name", nargs="?", help="a tool's name (show)")
    ap.add_argument("--file", action="append", default=[], help="a catalogue file of the host's own; may be repeated")
    args = ap.parse_args(argv)
    if (args.command == "show") != bool(args.name):
        ap.error("`show` needs a tool's name; `list` and `check` take none")
    try:
        if args.command == "show":
            out: Any = tool(args.name, args.file)
        elif args.command == "list":
            out = [summary(t) for t in load(args.file) if t["consent"] != "off"]
        else:
            out = {"ok": True, "checked": [t["name"] for t in load(args.file)]}
    except CatalogueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}))
        return 1
    print(json.dumps(out, indent=2, ensure_ascii=False))
    return 0
