"""The mechanical steps of the team protocol: append a validated log line, list the register.

``docs/teams.md`` keeps two append-only logs per team under the instance's records root
(``<records>/<team>/coverage.jsonl`` and ``growth.jsonl``) and a register of primitives. Writing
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

#: where the teams' logs live unless told otherwise: the instance's records root, never a code repository
DFLT_RECORDS = "~/.local/share/equerry/teams"
RECORDS_ENV = "EQUERRY_TEAM_RECORDS"
#: the closed vocabularies of ``docs/teams.md`` (steps 3 and 10)
VERDICTS = ("covered", "covered-with-gaps", "train", "hire", "escalate")
OUTCOMES = ("accepted", "revised", "rejected")
GROWTH_KINDS = ("train", "hire", "retire", "merge", "quarantine", "tool", "admitted", "proposed")
LOGS = ("coverage", "growth")
TEAM_ID = re.compile(r"^[a-z][a-z0-9-]*$")
#: frontmatter folders scanned for the register, relative to a repository root
PRIMITIVE_GLOBS = (".claude/agents/*.md", ".claude/skills/*/SKILL.md")


def records_root(records: str = "") -> Path:
    """``records``, else ``$EQUERRY_TEAM_RECORDS``, else :data:`DFLT_RECORDS`, expanded."""
    return Path(records or os.environ.get(RECORDS_ENV) or DFLT_RECORDS).expanduser()


def problems(log: str, line: Mapping[str, Any]) -> list[str]:
    """What is wrong with ``line`` for ``log`` (``coverage`` or ``growth``); ``[]`` when it can be written.

    A coverage line is an ask (``ask``, ``team``, ``verdict``) or a later line about one (the same
    ``id`` and an ``outcome``, a re-check's ``quality``, a ``note``). A growth line names the ``team``, a ``kind`` and the ``primitive``.
    """
    out = [f"{k}: required" for k in ("id", "when") if log == "coverage" and not line.get(k)]
    if log == "coverage":
        if "ask" in line:
            out += [f"{k}: required" for k in ("team", "verdict") if not line.get(k)]
            if line.get("verdict") and line["verdict"] not in VERDICTS:
                out.append(f"verdict: one of {VERDICTS}")
        else:  # a later line about an earlier ask: its outcome, a re-check, a note
            if not set(line) - {"id", "when", "team"}:
                out.append("a line without `ask` follows an earlier one: it needs `outcome`, `quality` or `note`")
            if "outcome" in line and line["outcome"] not in OUTCOMES:
                out.append(f"outcome: one of {OUTCOMES}")
    elif log == "growth":
        out += [f"{k}: required" for k in ("when", "team", "kind", "primitive") if not line.get(k)]
        if line.get("kind") and line["kind"] not in GROWTH_KINDS:
            out.append(f"kind: one of {GROWTH_KINDS}")
    else:
        out.append(f"log: one of {LOGS}")
    if line.get("team") and not TEAM_ID.match(str(line["team"])):
        out.append("team: lower-case words joined by '-' (it names a folder)")
    return out


def log_line(log: str, line: dict, *, team: str = "", records: str = "") -> dict:
    """Append one validated line to ``<records>/<team>/<log>.jsonl``; refuse, writing nothing, when it is not valid.

    ``team`` names the folder when the line does not carry it (an outcome line). Returns
    ``{"ok": True, "written": path}`` or ``{"ok": False, "problems": [...]}``.
    """
    team = team or str(line.get("team") or "")
    bad = problems(log, {**line, "team": team} if team else line)
    if not team and log in LOGS:
        bad.append("team: required (in the line or as the argument)")
    try:
        json.dumps(line)
    except (TypeError, ValueError) as exc:
        bad.append(f"line: not JSON ({exc})")
    if bad:
        return {"ok": False, "problems": bad}
    path = records_root(records) / team / f"{log}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    return {"ok": True, "written": str(path)}


def _frontmatter(path: Path) -> dict:
    """The YAML frontmatter of ``path``, or ``{}``."""
    import yaml

    m = re.match(r"---\n(.*?)\n---", path.read_text(encoding="utf-8"), re.S)
    try:
        data = yaml.safe_load(m.group(1)) if m else {}
    except yaml.YAMLError:
        return {}
    return data if isinstance(data, dict) else {}


def roster(root: str = ".", *, team: str = "") -> list[dict]:
    """The register generated from the files: one row per agent or skill carrying ``metadata.equerry``.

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
            if not team or meta["team"] == team:
                rows.append({"id": f"{meta['team']}/{name}", "kind": kind,
                             "where": str(path.relative_to(base)), **{k: v for k, v in meta.items() if k != "team"}, "team": meta["team"]})
    return rows
