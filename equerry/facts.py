"""Facts for the consent gate, resolved from their source and never from what the raiser wrote (#44).

A rule that widens may read only facts (``owner``, ``repo``, ``visibility``, ``default_branch``...),
and the gate strips a fact's name from the raiser's ``args``, so a fact is whatever the host resolved.
This module is that resolution for a code forge: :func:`repo_facts` asks the forge about one
repository, and :func:`forge_facts` makes the function of an item that ``Gate(facts=...)`` takes.
:func:`egress_facts` makes the same for the publication check: ``egress`` is ``pass`` or ``hold``,
what the check says of the words an action would publish; :func:`all_facts` joins the two.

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
from collections.abc import Callable, Iterator, Mapping
from typing import Any

#: What names a repository to look up: ``owner/name``, plain forge characters only (it reaches a command line).
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
#: The visibilities a forge gives; anything else is not a fact.
VISIBILITIES = ("public", "private", "internal")
#: Seconds one forge call may take before it counts as "not resolved".
DFLT_TIMEOUT_S = 15

Lookup = Callable[[str], Mapping[str, Any] | None]


def _names_a_repo(repo: Any) -> bool:
    """Whether ``repo`` is an ``owner/name`` that is safe to look up: no path step, nothing a command line would
    read as a flag."""
    return (isinstance(repo, str) and REPO.fullmatch(repo) is not None and not repo.startswith("-")
            and not {".", ".."} & set(repo.split("/")))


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
    if not _names_a_repo(repo):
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


#: What the publication check decided, as the ``egress`` fact: held for a finding, or free to go. Any other
#: decision (it could not be made, or someone overrode it) is no fact. ``pubcheck`` passes a private repository
#: without reading a word, so there ``pass`` says only that nothing goes public.
EGRESS = {"pass": "pass", "flag": "hold"}

Check = Callable[..., Any]


def publication_check(words: list[str], *, repo: str) -> str | None:
    """The decision of ``pubcheck`` on ``words`` for ``repo``, made as for a publication nobody watches (it asks
    the forge for the visibility, and an override does not count); ``None`` when ``pubcheck`` is not installed.
    The words are read joined and each by itself: joined only, a quote or code mark opened in one argument and
    closed in another would hide what stands between."""
    try:
        from pubcheck import check
    except ImportError:
        return None
    return check("\n\n".join(words), more=words, repo=repo, unattended=True, surface="equerry egress", writer="equerry",
                 budget=DFLT_TIMEOUT_S).decision


def _words(value: Any) -> Iterator[str]:
    """Every string in ``value``, the keys of its mappings too, and its numbers as text; each list's words joined as
    well, for a phrase split over them; mappings in the order of their keys, so a stored copy reads the same.
    ``TypeError`` for what JSON cannot hold."""
    if isinstance(value, Mapping):
        if not all(isinstance(key, str) for key in value):
            raise TypeError("a key that is no string")
        for key, inner in sorted(value.items(), key=lambda pair: pair[0]):
            yield key
            yield from _words(inner)
    elif isinstance(value, (list, tuple)):
        words = [word for inner in value for word in _words(inner)]
        yield from words
        if len(words) > 1:
            yield "\n\n".join(words)
    elif isinstance(value, (str, int, float)):
        if not isinstance(value, bool):
            yield str(value)
    elif value is not None:
        raise TypeError(f"{type(value).__name__} is no JSON value")


def egress_facts(*, targets: Mapping[str, str], check: Check | None = None, cache_s: float = 0,
                 clock: Callable[[], float] = time.monotonic) -> Callable[[Mapping[str, Any]], dict[str, str]]:
    """The ``egress`` fact as a ``facts`` seam of :class:`equerry.consent.Gate`: ``pass`` or ``hold``, what the
    publication check says of everything in an action's ``args`` for the repository it goes to, or no fact when
    the check could not decide. ``targets`` maps each action to the argument that holds that repository, as
    for :func:`forge_facts`; ``check(words, repo=)`` gives the decision on the
    list of those strings (default :func:`publication_check`).

    List only an action whose ``args`` hold all it publishes. The check reads the words it is given, never
    what they point to: for an action that takes a file, a folder or a link, ``pass`` would speak of the path. Nor
    does it know how the action joins them: a phrase split over two arguments may pass.

    >>> facts = egress_facts(targets={"comment": "repo"}, check=lambda words, **kw: "flag" if "secret" in " ".join(words) else "pass")
    >>> item = {"action_request": {"action": "comment", "args": {"repo": "acme/site", "body": "fixed"}}}
    >>> facts(item)
    {'egress': 'pass'}
    >>> facts({"action_request": {"action": "send_message", "args": {"body": "fixed"}}})
    {}
    """
    seen: dict[str, tuple[float, dict[str, str]]] = {}

    def decided(args: Mapping[str, Any], repo: str) -> dict[str, str]:
        try:
            decision = EGRESS.get((check or publication_check)(list(_words(args)), repo=repo))
        except Exception:  # the check is a seam: whatever it raises is "not decided", never an error in the gate
            return {}
        return {"egress": decision} if decision else {}

    def facts(item: Mapping[str, Any]) -> dict[str, str]:
        request = item.get("action_request")
        if not isinstance(request, Mapping):
            return {}
        args, arg = request.get("args"), targets.get(request.get("action"))
        repo = args.get(arg) if arg and isinstance(args, Mapping) else None
        if not _names_a_repo(repo):
            return {}
        if cache_s <= 0:
            return decided(args, repo)
        try:
            key = json.dumps([repo, args], sort_keys=True)
        except (TypeError, ValueError, RecursionError):  # nothing a store could hold
            return {}
        if key not in seen or clock() - seen[key][0] >= cache_s:
            got = decided(args, repo)
            seen[key] = (clock(), got)
        return dict(seen[key][1])

    facts.warmable = cache_s > 0
    return facts


def all_facts(*seams: Callable[[Mapping[str, Any]], Mapping[str, str]]) -> Callable[[Mapping[str, Any]], dict[str, str]]:
    """Several ``facts`` seams as one: what each resolves, a later one's word standing over an earlier one's."""

    def facts(item: Mapping[str, Any]) -> dict[str, str]:
        return {name: value for seam in seams for name, value in seam(item).items()}

    facts.warmable = all(getattr(seam, "warmable", False) for seam in seams)
    return facts


#: How long a desk's gate remembers what the forge and the publication check said (seconds): longer than both take,
#: each at its time limit, for every option of the largest decision, so what was asked before the lock is still known in it.
DFLT_DESK_CACHE_S = 600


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
