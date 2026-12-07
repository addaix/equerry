"""Facts for the consent gate, resolved from their source and never from what the raiser wrote (#44).

A rule that widens may read only facts (``owner``, ``repo``, ``visibility``, ``default_branch``...),
and the gate strips a fact's name from the raiser's ``args``, so a fact is whatever the host resolved.
This module is that resolution for a code forge: :func:`repo_facts` asks the forge about one
repository, and :func:`forge_facts` makes the function of an item that ``Gate(facts=...)`` takes.

Nothing it cannot resolve is guessed: a repository the forge does not answer for, a malformed name,
an offline machine all give *no* fact, and a condition on a fact nobody resolved is undecided, so
the gate takes the strictest reading (see :func:`equerry.consent.decide`).

>>> got = repo_facts("acme/site", lookup=lambda name: {"full_name": name, "owner": {"login": "Acme"}, "private": True})
>>> got["visibility"], got["owner"]
('private', 'Acme')
>>> repo_facts("not a repo", lookup=lambda name: {})
{}
"""

from __future__ import annotations

import json
import re
import subprocess
import time
from collections.abc import Callable, Mapping
from typing import Any

#: What names a repository to look up: ``owner/name``, plain forge characters only (it reaches a command line).
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
#: The visibilities a forge gives; anything else is not a fact.
VISIBILITIES = ("public", "private", "internal")
#: Seconds one forge call may take before it counts as "not resolved".
DFLT_TIMEOUT_S = 15

Lookup = Callable[[str], Mapping[str, Any] | None]


def gh_lookup(repo: str, *, timeout: float = DFLT_TIMEOUT_S) -> Mapping[str, Any] | None:
    """The forge's record of ``repo`` through the ``gh`` command, or ``None`` when it cannot be had
    (no ``gh``, offline, not found, a slow answer, not JSON). Never raises."""
    try:
        done = subprocess.run(["gh", "api", f"repos/{repo}"], capture_output=True, text=True, timeout=timeout, check=False)
        if done.returncode != 0:
            return None
        found = json.loads(done.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return found if isinstance(found, Mapping) else None


def _visibility(record: Mapping[str, Any]) -> str | None:
    given = record.get("visibility")
    if given in VISIBILITIES:
        return given
    private = record.get("private")
    return None if not isinstance(private, bool) else "private" if private else "public"


def repo_facts(repo: Any, *, lookup: Lookup | None = None) -> dict[str, str]:
    """``owner``, ``repo``, ``visibility`` and ``default_branch`` of ``repo`` (``owner/name``) as the
    forge reports them, leaving out each one it did not give. ``repo`` is only the name to look up:
    the facts are the forge's, including the canonical name of a renamed repository."""
    if not isinstance(repo, str) or not REPO.fullmatch(repo) or {".", ".."} & set(repo.split("/")):
        return {}
    try:
        record = (lookup or gh_lookup)(repo)
    except Exception:  # a lookup seam may fail in any way: that is "not resolved", never an error in the gate
        return {}
    if not isinstance(record, Mapping):
        return {}
    owner = record.get("owner")
    facts = {
        "owner": owner.get("login") if isinstance(owner, Mapping) else None,
        "repo": record.get("full_name"),
        "visibility": _visibility(record),
        "default_branch": record.get("default_branch"),
    }
    return {k: v for k, v in facts.items() if isinstance(v, str) and v}


#: How long a desk's gate remembers what the forge said about a repository (seconds).
DFLT_DESK_CACHE_S = 300


def forge_facts(*, targets: Mapping[str, str], lookup: Lookup | None = None, cache_s: float = 0,
                clock: Callable[[], float] = time.monotonic) -> Callable[[Mapping[str, Any]], dict[str, str]]:
    """The ``facts`` seam of :class:`equerry.consent.Gate`: the forge's facts about the repository an
    action targets. ``targets`` maps each action to the one argument that holds its target repository
    (``{"comment": "repo", "publish_page": "source_repo"}``); an action it does not list gets no facts.

    The map is required, not defaulted, because the raiser writes ``args``: looking up whatever ``repo``
    it supplies would let it name an own private repository on an action aimed elsewhere and widen the
    verdict. Naming the argument is the contract that the code which performs the action takes its
    target from that same argument. It runs ``gh`` once per call, so a host resolves facts before it
    takes the desk's writer lock (or caches them), never inside it. ``cache_s`` (default 0: none) remembers
    an answer that long, an unresolved one included (so a forge that timed out is not asked again inside the
    lock it was warmed before)."""
    seen: dict[str, tuple[float, dict[str, str]]] = {}

    def facts(item: Mapping[str, Any]) -> dict[str, str]:
        request = item.get("action_request")
        if not isinstance(request, Mapping):
            return {}
        arg = targets.get(request.get("action"))
        args = request.get("args")
        repo = args.get(arg) if arg and isinstance(args, Mapping) else None
        if cache_s > 0 and isinstance(repo, str) and repo in seen and clock() - seen[repo][0] < cache_s:
            return dict(seen[repo][1])
        got = repo_facts(repo, lookup=lookup)
        if cache_s > 0 and isinstance(repo, str):
            seen[repo] = (clock(), got)  # a failure too: a slow forge is not asked again within the call it failed in
        return got

    facts.warmable = cache_s > 0  # safe to call before a lock: the verdict inside it reads the remembered answer
    return facts
