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


def _exam_rules(line: Mapping[str, Any]) -> list[str]:
    """What the contract's ``ExamLine`` cannot say (it has no conditional rules): how a result and a status go together."""
    out = []
    counted, rated = "pass" in line and "total" in line, "rate" in line
    if ("pass" in line) != ("total" in line):
        out.append("$.pass, $.total: they come together")
    elif counted and isinstance(line["pass"], int) and isinstance(line["total"], int) and line["pass"] > line["total"]:
        out.append("$.pass: more than total")
    if line.get("status") == "written" and ("pass" in line or "total" in line or rated):
        out.append("$.status: cases written and not run carry no pass, total or rate")
    if line.get("status") == "run" and not (counted or rated):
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


def exam_standing(root: str = ".", *, team: str = "", teams_dir: str = "teams", records: str = "",
                  model: str = "") -> dict[str, Any]:
    """Where each rostered primitive stands in the exam registry, so that "never examined" is read, not remembered.

    Joins the active entries of ``<root>/<teams_dir>/<team>/roster.yaml`` (every team when ``team`` is empty) with
    the exam logs under ``records`` (any team's log may hold a line about a subject). One row per entry: its last
    result (``status`` run or imported) and whether cases were only written. Returns ``{"subjects": rows,
    "never": ids with no line, "written": ids whose cases were never run, "old_version": ids whose last result
    is for another ``version`` than the roster's, "other_model": ids whose last result is on another model than
    ``model`` (empty when ``model`` is not given), "unlisted": subjects in the logs that no roster read here names}``.
    """
    import yaml

    by_subject: dict[str, list[dict[str, Any]]] = {}
    for line in _exam_lines(records):
        by_subject.setdefault(str(line["subject"]), []).append(line)
    rows, seen = [], set()
    for path in sorted((Path(root).expanduser() / teams_dir).glob(f"{team or '*'}/roster.yaml")):
        try:
            entries = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        except yaml.YAMLError:
            continue  # an unreadable roster is the roster check's finding, not this one's
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict) or not entry.get("id") or entry.get("status", "active") != "active":
                continue
            ident = str(entry["id"])
            seen.add(ident)
            lines = by_subject.get(ident, [])
            results = [line for line in lines if line.get("status") != "written"]
            last = results[-1] if results else None
            rows.append({
                "id": ident, "kind": entry.get("kind", ""), "version": str(entry.get("version", "")),
                "evals": entry.get("evals") or "", "lines": len(lines),
                "standing": "run" if last else ("written" if lines else "never"),
                "last": {key: last[key] for key in ("when", "kind", "status", "pass", "total", "rate", "model", "subject_version", "cases_by") if key in last} if last else None,
            })
    def ids(test):
        return [row["id"] for row in rows if test(row)]
    return {
        "subjects": rows,
        "never": ids(lambda row: row["standing"] == "never"),
        "written": ids(lambda row: row["standing"] == "written"),
        "old_version": ids(lambda row: row["last"] and row["version"] and row["last"].get("subject_version") not in (None, row["version"])),
        "other_model": ids(lambda row: bool(model) and row["last"] and row["last"].get("model") != model),
        "unlisted": sorted(set(by_subject) - seen) if not team else [],
    }
