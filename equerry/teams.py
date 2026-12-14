"""The mechanical steps of the team protocol: append a validated log line, list the register.

``docs/teams.md`` keeps three append-only logs per team under the instance's records root
(``<records>/<team>/coverage.jsonl``, ``growth.jsonl`` and ``exams.jsonl``, the exam registry) and
a register of primitives. Writing
a line was a shell heredoc inside a skill; the register was kept by hand in three places. Here
the first is one validated call and the second is read from the files themselves: every agent and
skill a team owns carries ``metadata.equerry`` in its frontmatter, so the roster can be generated
rather than kept.

Judgment stays prose (the coverage verdict, the checker's cases, admission). Only what is
mechanical is code, and it knows nothing of any surface: :data:`equerry.tools.TOOLS` wraps it.

>>> import tempfile
>>> root = tempfile.mkdtemp()
>>> line = {"id": "legal-1", "when": "2026-12-06T09:00", "team": "legal", "ask": "a question", "verdict": "covered"}
>>> log_line("coverage", line, records=root)["written"].endswith("legal/coverage.jsonl")
True
>>> log_line("coverage", {"id": "legal-1", "when": "2026-12-06T10:00", "outcome": "accepted"}, team="legal", records=root)["ok"]
True
>>> log_line("coverage", {**line, "verdict": "fine"}, records=root)["ok"]
False
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dol.atomic import LockedAppender

from equerry import contract

#: where the teams' logs live unless told otherwise: the instance's records root, never a code repository
DFLT_RECORDS = "~/.local/share/equerry/teams"
RECORDS_ENV = "EQUERRY_TEAM_RECORDS"


def _vocabulary(name: str) -> tuple[str, ...]:
    return tuple(contract.schema()["$defs"][name]["enum"])


#: the closed vocabularies are the schema's (``equerry.schema.json``), never restated here
VERDICTS = _vocabulary("TeamVerdict")
OUTCOMES = _vocabulary("TeamOutcome")
GROWTH_KINDS = _vocabulary("GrowthKind")
GROWTH_STATUSES = _vocabulary("GrowthStatus")
GROWTH_CLASSES = _vocabulary("GrowthClass")
EXAM_KINDS = _vocabulary("ExamKind")
#: each log and the contract definition its lines satisfy (a coverage line is one of two: see :func:`_kind`)
_LOG_KINDS = {"coverage": "CoverageLine", "growth": "GrowthLine", "exams": "ExamLine"}
LOGS = tuple(_LOG_KINDS)
FRONTMATTER = re.compile(r"\A\ufeff?---\r?\n(.*?)\r?\n---", re.S)
TEAM_ID = re.compile(r"[a-z][a-z0-9-]*")  # used with fullmatch: "$" would let a trailing newline through
#: frontmatter folders scanned for the register, relative to a repository root
PRIMITIVE_GLOBS = (".claude/agents/*.md", ".claude/skills/*/SKILL.md")


def records_root(records: str = "") -> Path:
    """``records``, else ``$EQUERRY_TEAM_RECORDS``, else :data:`DFLT_RECORDS`, expanded."""
    return Path(records or os.environ.get(RECORDS_ENV) or DFLT_RECORDS).expanduser()


def _kind(log: str, line: Mapping[str, Any]) -> str | None:
    """The contract definition a line of ``log`` must satisfy."""
    if log == "coverage":
        return "CoverageLine" if "ask" in line else "OutcomeLine"  # a line without an ask follows an earlier one
    return _LOG_KINDS.get(log)


def _count_rules(result: Mapping[str, Any], where: str) -> list[str]:
    if ("pass" in result) != ("total" in result):
        return [f"{where}pass, {where}total: they come together"]
    if "pass" in result and isinstance(result["pass"], int) and isinstance(result["total"], int) and result["pass"] > result["total"]:
        return [f"{where}pass: more than total"]
    return []


def _exam_rules(line: Mapping[str, Any]) -> list[str]:
    """What the contract's ``ExamLine`` cannot say (it has no conditional rules): how a result and a status go together."""
    out = _count_rules(line, "$.")
    if isinstance(line.get("baseline"), Mapping):
        out += _count_rules(line["baseline"], "$.baseline.")
    result = ("pass" in line and "total" in line) or "rate" in line
    if line.get("status") == "written" and ("pass" in line or "total" in line or "rate" in line):
        out.append("$.status: cases written and not run carry no pass, total or rate")
    if line.get("status") == "run" and not result:
        out.append("$.status: a run carries pass and total, or a rate")
    return out


def problems(log: str, line: Mapping[str, Any]) -> list[str]:
    """What is wrong with ``line`` for ``log`` (``coverage``, ``growth`` or ``exams``); ``[]`` when it can be written.

    The rules are the contract's: a coverage line is an ask (``CoverageLine``) or a later line about one
    (``OutcomeLine``: the same ``id`` and an ``outcome``, a re-check's ``quality`` or a ``note``); a growth line
    is a ``GrowthLine``; an exams line is an ``ExamLine``. Two things
    are checked here because the schema cannot say them: the team id's folder-name safety (a pattern cannot refuse a
    trailing newline) and how an exam's result goes with its status (:func:`_exam_rules`).
    """
    kind = _kind(log, line)
    if kind is None:
        return [f"log: one of {LOGS}"]
    out = contract.errors(line, kind)
    if log == "exams":
        out += _exam_rules(line)
    if line.get("team") and not TEAM_ID.fullmatch(str(line["team"])) and not any(e.startswith("$.team") for e in out):
        out.append("$.team: lower-case words joined by '-' (it names a folder)")
    return out


def log_line(log: str, line: dict[str, Any], *, team: str = "", records: str = "") -> dict[str, Any]:
    """Append one validated line to ``<records>/<team>/<log>.jsonl``; refuse, writing nothing, when it is not valid.

    ``team`` names the folder when the line does not carry it (an outcome line). Returns
    ``{"ok": True, "written": path}`` or ``{"ok": False, "problems": [...]}``.
    """
    mismatch = bool(team and line.get("team") and team != line["team"])
    team = team or str(line.get("team") or "")
    bad = ["team: the argument and the line's own team differ"] if mismatch else []
    bad += problems(log, {**line, "team": team} if team else line)
    if not team and log in LOGS:
        bad.append("team: required (in the line or as the argument)")
    try:
        json.dumps(line, allow_nan=False)
    except (TypeError, ValueError) as exc:
        bad.append(f"line: not JSON ({exc})")
    if bad:
        return {"ok": False, "problems": bad}
    path = records_root(records) / team / f"{log}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    LockedAppender(path, line_end=b"\n").append(json.dumps(line, ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n")
    return {"ok": True, "written": str(path)}


def frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """``(the YAML frontmatter of text, "")``; ``({}, why)`` when the block is there and is not valid YAML.

    A text with no frontmatter block, or whose block is not a mapping, gives ``({}, "")``.
    """
    import yaml

    found = FRONTMATTER.match(text)
    if not found:
        return {}, ""
    try:
        data = yaml.safe_load(found.group(1))
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        return {}, "not valid YAML" + (f" at line {mark.line + 2}" if mark else "")
    return (data if isinstance(data, dict) else {}), ""


def _frontmatter(path: Path) -> dict[str, Any]:
    """The YAML frontmatter of ``path``, or ``{}``."""
    return frontmatter(path.read_text(encoding="utf-8"))[0]


def roster(root: str = ".", *, team: str = "") -> list[dict[str, Any]]:
    """A subset of the register, generated from the files (no references, checklists or borrowed tools): one row per agent or skill carrying ``metadata.equerry``.

    ``root`` is a repository (or any folder holding ``.claude/``). Each row has ``id``
    (``<team>/<name>``), ``kind`` (``subagent`` or ``skill``), ``where`` and the frontmatter's
    own facts (``class``, ``origin``, ``version``, ``status``...).
    """
    base = Path(root).expanduser()
    rows = []
    for pattern in PRIMITIVE_GLOBS:
        for path in sorted(base.glob(pattern)):
            meta = (_frontmatter(path).get("metadata") or {}).get("equerry")
            if not isinstance(meta, dict) or not meta.get("team"):
                continue
            kind = "subagent" if path.parent.name == "agents" else "skill"
            name = path.stem if kind == "subagent" else path.parent.name
            if not team or meta["team"] in (team, "all"):
                rows.append({**{k: v for k, v in meta.items() if k != "team"}, "id": f"{meta['team']}/{name}", "kind": kind,
                             "where": str(path.relative_to(base)), "team": meta["team"]})
    return rows


def _exam_lines(records: str = "") -> list[dict[str, Any]]:
    """Every readable line of every team's exam log, oldest first."""
    out = []
    for path in sorted(records_root(records).glob("*/exams.jsonl")):
        for raw in path.read_text(encoding="utf-8").splitlines():
            try:
                line = json.loads(raw)
            except ValueError:
                continue
            if isinstance(line, dict) and line.get("subject"):
                out.append(line)
    return sorted(out, key=lambda line: str(line.get("when", "")))


#: the facts of a result that a standing row repeats
_RESULT_FACTS = ("when", "status", "pass", "total", "rate", "model", "subject_version", "cases_by")


def _rosters(root: str, teams_dir: str) -> tuple[list[dict[str, Any]], list[str]]:
    """Every entry of every ``<root>/<teams_dir>/*/roster.yaml`` (each with its ``team``), and the rosters that cannot be read."""
    import yaml

    base = Path(root).expanduser()
    entries, unreadable = [], []
    for path in sorted((base / teams_dir).glob("*/roster.yaml")):
        try:
            found = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        except (yaml.YAMLError, UnicodeDecodeError):
            found = None
        if not isinstance(found, list):
            unreadable.append(f"{path.relative_to(base)}: not a readable list of entries")
            continue
        entries += [{**entry, "team": path.parent.name} for entry in found if isinstance(entry, dict) and entry.get("id")]
    return entries, unreadable


def exam_standing(root: str = ".", *, team: str = "", teams_dir: str = "teams", records: str = "",
                  model: str = "") -> dict[str, Any]:
    """Where each rostered primitive stands in the exam registry, so that "never examined" is read, not remembered.

    Joins the active entries of ``<root>/<teams_dir>/<team>/roster.yaml`` (every team when ``team`` is empty) with
    the exam logs under ``records``: a line is about an entry when its ``subject`` is the entry's ``id``, whichever
    team's log holds it. One row per entry, with its last result of each exam kind (``last``: kind to facts; a
    result is a line whose ``status`` is not ``written``; lines are ordered by ``when``).

    Returns ``{"subjects": rows, ...}`` and lists of ids, an entry appearing in at most one of the first four:

    - ``no_cases``: no eval cases (``evals`` empty or ``none``, as for a borrowed tool) and no line: nothing is owed yet;
    - ``never``: has cases, and no line at all;
    - ``written``: lines, none of them a result (cases written and never run);
    - ``old_version``: results that record a version, none of them for the roster's ``version``;
    - ``other_model`` (only when ``model`` is given): results, none of a kind other than ``static`` that ran on
      ``model`` (a static check says nothing about a model);
    - ``unlisted``: subjects in the logs (those of ``team``'s log when it is given) that no roster names, whatever
      the entry's status;
    - ``problems``: rosters that could not be read (their primitives would otherwise look unlisted).
    """
    entries, unreadable = _rosters(root, teams_dir)
    lines = _exam_lines(records)
    by_subject: dict[str, list[dict[str, Any]]] = {}
    for line in lines:
        by_subject.setdefault(str(line["subject"]), []).append(line)
    rows = []
    for entry in entries:
        if (team and entry["team"] != team) or entry.get("status", "active") != "active":
            continue
        ident, version = str(entry["id"]), str(entry.get("version") or "")
        mine = by_subject.get(ident, [])
        results = [line for line in mine if line.get("status") != "written"]
        has_cases = str(entry.get("evals") or "none") != "none"
        versions = {str(line["subject_version"]) for line in results if "subject_version" in line}
        rows.append({
            "id": ident, "kind": entry.get("kind", ""), "class": entry.get("class", ""), "version": version,
            "evals": entry.get("evals") if has_cases else "", "lines": len(mine),
            "standing": "run" if results else "written" if mine else "never" if has_cases else "no_cases",
            "last": {str(line.get("kind")): {key: line[key] for key in _RESULT_FACTS if key in line} for line in results},
            "old_version": bool(version and versions and version not in versions),
            "on_model": any(line.get("kind") != "static" and line.get("model") == model for line in results) if model else None,
        })

    def ids(test) -> list[str]:
        return [row["id"] for row in rows if test(row)]

    named = {str(entry["id"]) for entry in entries}
    logged = {str(line["subject"]) for line in lines if not team or line.get("team") == team}
    return {
        "subjects": rows,
        "no_cases": ids(lambda row: row["standing"] == "no_cases"),
        "never": ids(lambda row: row["standing"] == "never"),
        "written": ids(lambda row: row["standing"] == "written"),
        "old_version": ids(lambda row: row["old_version"]),
        "other_model": ids(lambda row: row["standing"] == "run" and row["on_model"] is False),
        "unlisted": sorted(logged - named),
        "problems": unreadable,
    }
