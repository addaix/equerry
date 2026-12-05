"""The functions every surface wraps: JSON-ready arguments in, JSON-ready dicts out.

This module is the one list (:data:`TOOLS`) that the CLI (``python -m equerry``) and
any later MCP or HTTP adapter expose; the core knows nothing of them.

>>> import json, os, tempfile
>>> path = os.path.join(tempfile.mkdtemp(), 'item.json')
>>> _ = open(path, 'w').write(json.dumps({'id': 'x'}))
>>> report = validate_file(path, kind='Item')
>>> report['ok'], report['documents']
(False, 1)
"""

from __future__ import annotations

import json
from pathlib import Path

from equerry import contract


def _documents(path: Path) -> list:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    return [json.loads(text)]


def validate_file(path: str, *, kind: str = "") -> dict:
    """Validate a ``.json`` document, or every line of a ``.jsonl`` file, against the contract.

    ``kind`` is a definition name (``Item``, ``Event``, ...); by default ``Event`` for
    ``.jsonl`` and ``Item`` otherwise.
    """
    p = Path(path)
    kind = kind or ("Event" if p.suffix == ".jsonl" else "Item")
    docs = _documents(p)
    problems = [
        {"document": i, "errors": errs}
        for i, doc in enumerate(docs)
        if (errs := contract.errors(doc, kind))
    ]
    return {"ok": not problems, "kind": kind, "documents": len(docs), "problems": problems}


def kinds() -> list[str]:
    """The definitions in the contract."""
    return list(contract.kinds())


TOOLS = [validate_file, kinds]
