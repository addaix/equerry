"""A team's reference cards: read them from their frontmatter, check them, write the index.

A team "references" a source (a book, a paper, a report, an article) with one synopsis card,
``<teams>/<team>/references/<slug>.md``. Its frontmatter says what the source is, where the
original lives, when to read the card and when to verify it again; its body holds anchored
takeaways, where the source disagrees with others, its limits, and when to open the original.
The convention is ``equerry-team/references/reference-convention.md``; this module is its
mechanical side: the index a lead routes by is generated from the cards and compared with them,
and a card whose original is gone is found by a check instead of by a reader.

Judgment stays prose (the verdict on a source, its takeaways). A file in ``references/`` with no
``ref`` in its frontmatter is not a card: it is listed as ``legacy`` and never failed, so a team
adopts the convention one source at a time.

What this module owns: reading (:func:`cards`), checking (:func:`check`) and the generated index
region (:func:`render_index`, :func:`write_index`). The frontmatter's vocabulary is the contract's
(``ReferenceCard`` in ``equerry.schema.json``), never restated here. It knows nothing of any
surface, reads no environment variable except ``PP`` (the root a ``$PP/...`` locator is read
against), and runs a command only for a library its caller named.

It imports the contract, :mod:`equerry.teams` (the frontmatter reader) and three primitives of
:mod:`equerry.kit.regions` (finding a marked region, replacing it, the compare-and-swap write);
nothing imports it back but the tools.

>>> import tempfile, pathlib
>>> root = pathlib.Path(tempfile.mkdtemp())
>>> folder = root / "teams" / "legal" / "references"; folder.mkdir(parents=True)
>>> _ = (folder / "old-note.md").write_text("# A note with no frontmatter")
>>> out = check(str(root), team="legal")
>>> out["ok"], out["legacy"]
(True, ['teams/legal/references/old-note.md'])
"""

from __future__ import annotations

import datetime as _dt
import os
import re
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from equerry import contract
from equerry.kit import regions
from equerry.teams import FRONTMATTER, frontmatter

_CARD = contract.schema()["$defs"]["ReferenceCard"]
#: the frontmatter keys every card carries, and those it may carry: the contract's
CARD_REQUIRED = tuple(_CARD["required"])
CARD_OPTIONAL = tuple(key for key in _CARD["properties"] if key not in CARD_REQUIRED)
#: the body's sections, in order
CARD_SECTIONS = ("Use this when", "Verdict", "Takeaways", "Where it disagrees", "Limits", "Open the original for")
#: how a takeaway says what it rests on; a mark may carry a qualifier: ``[evidence, abstract only]``
CARD_MARKS = ("[evidence]", "[authors' claim]", "[interpretation]")
_MARK = re.compile(r"\[(?:" + "|".join(re.escape(mark[1:-1]) for mark in CARD_MARKS) + r")(?:[,;+ ][^\]\n]*)?\]")
INDEX_NAME = "README.md"
#: the id of the generated region in a team's index (found by its prefix, as the kit finds its own)
INDEX_REGION = "reference cards"
_BEGIN = f"{regions.START_PREFIX}{INDEX_REGION} (generated from the cards' frontmatter; edit the cards, not these rows) -->"
_END = f"{regions.END_PREFIX}{INDEX_REGION} -->"
_HEADER = "| Card | Read when | What it holds |\n|---|---|---|"
#: the header when a card of the team names its jurisdictions: a column a lead filters by
_HEADER_JURISDICTION = "| Card | Read when | Jurisdiction | What it holds |\n|---|---|---|---|"
_URL = re.compile(r"(https?://\S+|doi:\S+|10\.\d{4,9}/\S+)\Z")
_LIBRARY = re.compile(r"([a-z][a-z0-9_-]*):([A-Za-z0-9][\w.-]*)")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")

#: a resolver's answer: ``(state, why)`` with state ``ok``, ``missing`` (a problem) or ``unchecked`` (a note)
Resolver = Callable[[str, Path], tuple[str, str]]


def resolve_original(locator: str, root: Path, *, libraries: tuple[str, ...] = ()) -> tuple[str, str]:
    """Whether ``locator`` leads to an original: ``("ok", "")``, ``("missing", why)`` or ``("unchecked", why)``.

    ``<library>:<id>`` names a source in the host's library. It is checked only when ``<library>``
    is one of ``libraries`` and that command is installed: ``<library> path <id>`` is run; exit 0
    is found, exit 1 is not found, and anything else (another exit, no answer in 30 seconds) is
    left unchecked. A card is data, so a command it names is never run unless the caller listed
    it. A ``$PP/...`` path needs the ``PP`` environment variable; another path is read against
    ``root``; a URL or a DOI is only checked for its shape (no network).
    """
    locator = str(locator).strip()
    if _URL.match(locator):
        return "ok", ""
    if library := _LIBRARY.fullmatch(locator):
        command, source = library.groups()
        if command not in libraries:
            return "unchecked", f"{command} is not a library named to this check"
        if not shutil.which(command):
            return "unchecked", f"no {command} command on this machine"
        try:
            done = subprocess.run([command, "path", source], capture_output=True, text=True, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as exc:
            return "unchecked", f"{command} did not answer ({type(exc).__name__})"
        if done.returncode == 0:
            return "ok", ""
        if done.returncode == 1:
            return "missing", f"{command} has no source {source!r}"
        return "unchecked", f"{command} path exited {done.returncode}"
    if locator.startswith("$PP/"):
        if not os.environ.get("PP"):
            return "unchecked", "PP is not set"
        path = Path(os.environ["PP"]) / locator.removeprefix("$PP/")
    else:
        path = Path(locator).expanduser()
        path = path if path.is_absolute() else root / path
    return ("ok", "") if path.exists() else ("missing", f"no file at {locator}")


def _plain(value: Any) -> Any:
    """A frontmatter value as the contract reads it: a YAML date as its ISO string, the rest as written."""
    if isinstance(value, (_dt.date, _dt.datetime)):
        return value.isoformat()
    if isinstance(value, list):
        return [_plain(item) for item in value]
    if isinstance(value, dict):
        return {key: _plain(item) for key, item in value.items()}
    return value


def _named(error: str, meta: dict[str, Any]) -> str:
    """A contract error as a card's author reads it: the key, the value written, what is expected."""
    key, sep, why = error.removeprefix("$.").removeprefix("$: ").partition(": ")
    item = re.fullmatch(r"(\w+)\[(\d+)\]", key)
    name, index = (item.group(1), int(item.group(2))) if item else (key, None)
    value = meta.get(name)
    if index is not None and isinstance(value, list) and index < len(value):
        value = value[index]
    code = name == "jurisdiction" and index is not None
    if not sep or name not in meta or (isinstance(value, (dict, list)) and not code):
        return error.removeprefix("$.").removeprefix("$: ")
    if code:
        why = "is not `general` or a code of two or three capitals such as EU, FR or US-CA"
    example = ', as "NO" for Norway' if name == "jurisdiction" else ""
    return f"{key}: {value!r} {why}{_quote_it(example) if isinstance(value, bool) else ''}"


def _quote_it(example: str = "") -> str:
    """Why a value written as a word arrived as true or false."""
    return f" (YAML reads a bare yes, no, on, off, true or false as a boolean: quote it{example})"


def _body_problems(text: str) -> list[str]:
    body = FRONTMATTER.sub("", text, count=1)
    heads = [m.group(1).strip() for m in re.finditer(r"^## +(.+?)\s*$", body, re.M)]
    bad = [f"section missing: {name}" for name in CARD_SECTIONS if name not in heads]
    found = [h for h in heads if h in CARD_SECTIONS]
    if not bad and found != list(CARD_SECTIONS):
        bad.append("sections out of order: " + ", ".join(found))
    takeaways = re.search(r"^## +Takeaways\s*$(.*?)(?=^## |\Z)", body, re.M | re.S)
    items = re.findall(r"^\s*\d+\.\s+(.+)$", takeaways.group(1), re.M) if takeaways else []
    if takeaways and not items:
        bad.append("Takeaways: no numbered claim")
    unmarked = [n for n, item in enumerate(items, 1) if not _MARK.search(item)]
    if unmarked:
        bad.append("Takeaways without a mark (" + " | ".join(CARD_MARKS) + "): " + ", ".join(map(str, unmarked)))
    return bad


def _card(path: Path, base: Path, *, team: str, today: str) -> dict[str, Any] | None:
    """The row of one card, ``None`` for a file that is not one. Reads the file and nothing else."""
    text = path.read_text(encoding="utf-8")
    meta, broken = frontmatter(text)
    where = {"team": team, "path": str(path.relative_to(base))}
    if broken:  # a block with a ``ref:`` line that is not valid YAML is a broken card, not a legacy file
        block = FRONTMATTER.match(text)
        named = re.search(r"^ref:[ \t]*(\S.*?)[ \t]*$", block.group(1) if block else "", re.M)
        if not named:
            return None
        why = f"frontmatter: {broken} (quote a value that contains ': ' or starts with a special character)"
        return {**where, **dict.fromkeys(CARD_REQUIRED, ""), "ref": named.group(1).strip("'\""), "conflicts_with": [],
                "due": False, "unreadable": True, "problems": [why]}
    if "ref" not in meta:
        return None
    meta = {key: value for key, value in _plain(meta).items() if value is not None}  # a key left empty is a key not set
    row: dict[str, Any] = {**where, **{key: meta.get(key, "") for key in CARD_REQUIRED},
                           **{key: meta[key] for key in CARD_OPTIONAL if key in meta}}
    row["conflicts_with"] = [str(x) for x in meta.get("conflicts_with") or []] if isinstance(meta.get("conflicts_with") or [], list) else []
    bad = [_named(error, meta) for error in contract.errors(meta, "ReferenceCard")]
    if meta.get("status") == "superseded" and not meta.get("superseded_by"):
        bad.append("superseded_by: missing on a superseded card")
    if isinstance(meta.get("ref"), str) and meta["ref"] != path.stem:
        bad.append(f"ref: {meta['ref']!r} is not the file name {path.stem!r}")
    recheck = str(row["recheck"])
    row["due"] = bool(_DATE.fullmatch(recheck)) and recheck <= today and row["status"] == "active"
    return {**row, "problems": bad + _body_problems(text)}


def cards(root: str = ".", *, team: str = "", teams_dir: str = "teams", today: str = "") -> dict[str, Any]:
    """The cards under ``<root>/<teams_dir>/<team>/references/`` (every team when ``team`` is empty).

    Returns ``{"cards": [...], "legacy": [...]}``: one row per card (its frontmatter's facts,
    ``team``, ``path``, ``due`` when its recheck date has passed, and the ``problems`` of the file
    itself), and the paths of the reference files that are not cards. Reads files only: whether
    an original still exists is :func:`check`'s question. ``today`` is an ISO date (default: today).
    """
    base = Path(root).expanduser()
    today = today or _dt.date.today().isoformat()
    rows, legacy = [], []
    for folder in sorted((base / teams_dir).glob(f"{team or '*'}/references")):
        for path in sorted(folder.glob("*.md")):
            if path.name == INDEX_NAME:
                continue
            row = _card(path, base, team=folder.parent.name, today=today)
            legacy.append(str(path.relative_to(base))) if row is None else rows.append(row)
    return {"cards": rows, "legacy": legacy}


def indexed_teams(root: str = ".", *, teams_dir: str = "teams") -> list[str]:
    """The teams that owe an index: those with a card, and those whose index already has a generated region."""
    base = Path(root).expanduser()
    with_cards = {row["team"] for row in cards(root, teams_dir=teams_dir)["cards"]}
    with_region = {path.parent.parent.name for path in (base / teams_dir).glob(f"*/references/{INDEX_NAME}")
                   if regions.START_PREFIX + INDEX_REGION in path.read_text(encoding="utf-8", errors="replace")
                   or regions.END_PREFIX + INDEX_REGION in path.read_text(encoding="utf-8", errors="replace")}
    return sorted(with_cards | with_region)


def _cell(text: Any) -> str:
    return " ".join(str(text).split()).replace("|", "\\|")


def render_index(rows: list[dict[str, Any]]) -> str:
    """The generated region of a team's index: one row per card that is not retired and could be read.

    A ``Jurisdiction`` column appears when one of those cards names its jurisdictions (an index
    of cards that name none stays as it was); a card that names none shows ``—`` there.
    """
    shown = [row for row in rows if row["status"] != "retired" and not row.get("unreadable")]
    by_place = any(_jurisdictions(row) for row in shown)
    out = [_BEGIN, _HEADER_JURISDICTION if by_place else _HEADER]
    for row in shown:
        name = Path(row["path"]).name
        facts = ", ".join(str(x) for x in (row["kind"], row.get("year", "")) if x)
        state = "" if row["status"] == "active" else f" **{row['status']}**" + (f" by `{row['superseded_by']}`" if row.get("superseded_by") else "") + "."
        when = f"**{_cell(row['read_when'])}**" + (f" Not for: {_cell(row['not_for'])}" if row.get("not_for") else "")
        place = f" {_cell(', '.join(_jurisdictions(row)) or '—')} |" if by_place else ""
        out.append(f"| [`{name}`]({name}) | {when} |{place} {_cell(row['title'])} ({facts}). "
                   f"Verdict: {row['verdict']}. Recheck: {row['recheck']}.{state} |")
    return "\n".join([*out, _END])


def _jurisdictions(row: dict[str, Any]) -> list[str]:
    """The card's ``jurisdiction`` codes as strings (a broken value is the check's problem, not the index's)."""
    value = row.get("jurisdiction")
    return [str(x) for x in value] if isinstance(value, list) else []


def _region_problem(text: str) -> str:
    """Why the index's generated region cannot be trusted or rewritten; ``""`` when it can."""
    count = regions.count_regions(text, INDEX_REGION)
    if count > 1:
        return f"{count} generated regions: keep one"
    found = regions.find_region(text, INDEX_REGION)
    if found is not None and not found.complete:
        return "the generated region has lost its end marker: restore it or delete the region"
    ends = sum(1 for line in text.splitlines() if line.startswith(regions.END_PREFIX + INDEX_REGION))
    if found is None and ends:
        return "an end marker with no generated region before it: delete it"
    return ""


def write_index(root: str = ".", *, team: str, teams_dir: str = "teams") -> dict[str, Any]:
    """Rewrite the generated region of ``<team>/references/README.md`` from the cards.

    Only the region changes; everything written by hand around it stays. A file with no region
    gets it appended (the file is created when missing). Returns ``{"ok": True, "path": ..., "changed": bool}``, or
    ``{"ok": False, "path": ..., "problem": why}`` and writes nothing when the markers are
    duplicated or unpaired, or the file changed while it was being rewritten.
    """
    path = Path(root).expanduser() / teams_dir / team / "references" / INDEX_NAME
    block = render_index(cards(root, team=team, teams_dir=teams_dir)["cards"])
    refused: list[str] = []

    def rewrite(old: bytes | None) -> bytes | None:
        text = old.decode("utf-8") if old is not None else f"# {team}: references\n"
        if why := _region_problem(text):
            refused.append(why)
            return None
        return regions.with_region(text, INDEX_REGION, block).encode("utf-8")

    try:
        changed = regions.cas_edit(path, rewrite)
    except (regions.Conflict, UnicodeDecodeError) as exc:
        return {"ok": False, "path": str(path), "problem": str(exc)}
    if refused:
        return {"ok": False, "path": str(path), "problem": refused[0]}
    return {"ok": True, "path": str(path), "changed": changed}


def check(root: str = ".", *, team: str = "", teams_dir: str = "teams", today: str = "",
          resolver: Resolver = resolve_original) -> dict[str, Any]:
    """The cards with what is wrong with them: ``{ok, cards, legacy, problems, due, notes}``.

    ``problems`` (``ok`` is false when there are any): a card whose frontmatter breaks the
    contract, missing a body section or a takeaway's mark, whose original is missing (asked of
    ``resolver`` once per card), whose ``conflicts_with`` names a card that does not exist or does
    not name it back; and a team index whose generated region differs from the cards (a row
    missing, stale, or left behind by a retired card), or cannot be found among duplicated or
    unpaired markers. ``notes``: originals that could not be checked. ``due``: active cards whose
    recheck date has passed.
    """
    base = Path(root).expanduser()
    found = cards(root, team=team, teams_dir=teams_dir, today=today)
    problems = [f"{row['path']}: {p}" for row in found["cards"] for p in row["problems"]]
    notes = []
    for row in found["cards"]:
        if row["original"] and not row.get("unreadable"):
            state, why = resolver(str(row["original"]), base)
            if state == "missing":
                problems.append(f"{row['path']}: original: {why}")
            elif state != "ok":
                notes.append(f"{row['path']}: original: unchecked: {why}")
    by_ref = {(row["team"], row["ref"]): row for row in found["cards"]}
    for row in found["cards"]:
        for other in row["conflicts_with"]:
            there = by_ref.get((row["team"], other))
            if there is None:
                problems.append(f"{row['path']}: conflicts_with: no card {other!r} in team {row['team']}")
            elif row["ref"] not in there["conflicts_with"]:
                problems.append(f"{row['path']}: conflicts_with: {other!r} does not name {row['ref']!r} back")
    for name in indexed_teams(root, teams_dir=teams_dir):
        if team and name != team:
            continue
        mine = [row for row in found["cards"] if row["team"] == name]
        index = base / teams_dir / name / "references" / INDEX_NAME
        text = index.read_text(encoding="utf-8") if index.exists() else ""
        where = str(index.relative_to(base))
        if why := _region_problem(text):
            problems.append(f"{where}: {why}")
            continue
        region = regions.find_region(text, INDEX_REGION)
        if region is None or region.text != render_index(mine):
            problems.append(f"{where}: the generated rows differ from the cards (write the index again)")
    return {"ok": not problems, "cards": found["cards"], "legacy": found["legacy"], "problems": problems,
            "due": [row["path"] for row in found["cards"] if row["due"]], "notes": notes}
