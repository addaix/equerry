"""The consent table as code: classify an action, look up its setting, narrow it, route it.

The first half of the gate in ``docs/consent-table.md``: which class an action is, and
whether an agent may take it without the principal. Everything here is a pure function
over the table as data (``templates/consent.yaml`` is the default; an instance names its
own copy on a ``- Consent:`` line), so the same verdict comes out on every machine and
every surface. The class is decided by a rule, never by a model, and the table fails
closed: an action no rule recognises is ``unknown``; the raiser never supplies a fact; a
classification that reads a value nobody resolved falls to the action's strictest rule;
and a rule that would widen a class reads only facts and never applies on a guess.

>>> table = default_table()
>>> v = decide("merge_pr", {"owner": "acme"}, table=table)   # owner not resolved: the raiser's word is dropped
>>> v.action_class, v.setting, v.consent()
('merge_outside_orgs', 'ask_first', {'setting': 'ask_first', 'from': 'default', 'rule': 'merge_pr'})
>>> own = table.replace(own_orgs=("acme",))
>>> decide("merge_pr", facts={"owner": "Acme"}, table=own).action_class   # facts come from the forge
'reversible'
>>> decide("set_secret", table=table).setting
'off'
>>> decide("publish_page", table=table, layers=[("letter:marketing", {"publish": "off"})]).consent()
{'setting': 'off', 'from': 'letter:marketing', 'rule': 'publish_page'}
>>> decide("teleport", table=table).consent()
{'setting': 'ask_first', 'from': 'default'}

:class:`Gate` is what the desk's ``submit`` runs (``equerry.verbs.submit(..., gate=Gate())``):
it routes an item's ``action_request`` and writes ``equerry.item.routed``. Not here yet
(addaix/equerry#44): ``auto`` through the representative, the "always for this" response,
per-class spend budgets and time-boxed grants.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
import threading
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from functools import cache, lru_cache
from importlib.resources import files
from pathlib import Path
from types import MappingProxyType
from typing import Any

import yaml
from dol.atomic import file_lock

from equerry.contract import schema
from equerry.events import machine_id

#: The three settings, least strict first: combining two always keeps the later one.
SETTINGS = ("allowed", "ask_first", "off")
#: Where the default table lives in a wheel (copied there at build time) and in a checkout.
PACKAGED_TABLE = "data/consent.yaml"
SOURCE_TABLE = Path(__file__).resolve().parents[1] / "templates" / "consent.yaml"
#: The names a condition may read besides ``args.*`` and the resolved facts.
_RESERVED = frozenset({"args", "own_orgs"})


class ConsentError(ValueError):
    """The table, a rule, a layer or a condition is malformed: refused before any verdict."""


@cache
def action_classes() -> tuple[str, ...]:
    """The classes the contract knows (``ActionClass`` in the schema)."""
    return tuple(schema()["$defs"]["ActionClass"]["enum"])


def _rank(setting: str) -> int:
    return SETTINGS.index(setting)


def stricter(a: str, b: str) -> str:
    """The stricter of two settings.

    >>> stricter("allowed", "off"), stricter("ask_first", "allowed")
    ('off', 'ask_first')
    """
    return a if _rank(a) >= _rank(b) else b


def setting_of(value: Any, *, where: str) -> str:
    """A setting from YAML, refusing the boolean a bare ``off`` turns into."""
    if value is False:
        raise ConsentError(f"{where}: a bare off reads as the boolean false in YAML; write \"off\" in quotes")
    if value not in SETTINGS:
        raise ConsentError(f"{where}: not a setting; one of {', '.join(SETTINGS)}")  # no value: #63
    return value


# --------------------------------------------------------------------------------------
# Conditions: the small language of `when` and `match`, evaluated by code.
#
#   condition  := conjunction ("or" conjunction)*
#   conjunction:= comparison ("and" comparison)*
#   comparison := operand ("==" | "!=" | "in" | "not in") operand
#   operand    := name | 'string' | "string" | integer | [literal, ...]
#   name       := identifier ("." identifier)*        e.g. args.owner, own_orgs, default_branch
#
# Three-valued: a comparison that reads a value nobody supplied is *unknown*, not false.
# "and" is false if any side is false, "or" true if any side is true; otherwise unknown
# wins over the remaining side. There is no "not": negating unknown would make it true.
# --------------------------------------------------------------------------------------

UNKNOWN = None  # the third truth value
_MISSING = object()
_TOKENS = re.compile(r"""\s*(?:(?P<str>'[^']*'|"[^"]*")|(?P<num>-?\d+)\b|(?P<op>==|!=|\[|\]|,)|(?P<word>[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*))""")
_KEYWORDS = frozenset({"and", "or", "in", "not"})


@dataclass(frozen=True)
class Condition:
    """A parsed condition: its tree and how many comparisons it makes (its specificity)."""

    text: str
    tree: tuple[Any, ...]
    specificity: int
    #: Every name it reads, as a path (``("args", "owner")``, ``("own_orgs",)``).
    names: frozenset[Any] = frozenset()

    def __call__(self, namespace: Mapping[str, Any]) -> bool | None:
        """True, False, or :data:`UNKNOWN` when a value it compares was not supplied."""
        return _evaluate(self.tree, namespace)


class ConditionError(ConsentError):
    """A condition that cannot be parsed. Its message quotes the condition (for a caller
    parsing its own text); ``reason`` says what is wrong without quoting anything."""

    def __init__(self, message: str, reason: str):
        super().__init__(message)
        self.reason = reason


def _tokenize(text: str) -> list[tuple[str, str]]:
    out, at = [], 0
    text = text.rstrip()
    while at < len(text):
        found = _TOKENS.match(text, at)
        if not found or found.end() == at:
            raise ConditionError(f"cannot read the condition {text!r} at {text[at:]!r}", "a character it cannot read")
        kind = found.lastgroup
        out.append((kind, found.group(kind)))
        at = found.end()
    return out


@lru_cache(maxsize=512)
def parse(text: str) -> Condition:
    """Parse a condition, or raise :class:`ConsentError` saying where it stops making sense.

    >>> parse("args.owner in own_orgs and args.visibility == 'private'").specificity
    2
    >>> parse("args.x is 1")
    Traceback (most recent call last):
    ...
    equerry.consent.ConditionError: the condition 'args.x is 1' needs ==, !=, in or not in after args.x
    """
    tokens = _tokenize(str(text))
    at = 0

    def peek(offset: int = 0) -> tuple[str, str] | None:
        return tokens[at + offset] if at + offset < len(tokens) else None

    def take() -> tuple[str, str]:
        nonlocal at
        if at >= len(tokens):
            raise ConditionError(f"the condition {text!r} ends too soon", "it ends too soon")
        at += 1
        return tokens[at - 1]

    def literal(kind: str, value: str) -> Any:
        if kind == "str":
            return value[1:-1]
        try:
            return int(value)
        except ValueError:  # longer than Python converts
            number = None
        if number is None:
            raise ConditionError("a number in the condition is too long", "a number too long")

    def operand() -> tuple[Any, ...]:
        kind, value = take()
        if kind in ("str", "num"):
            return ("lit", literal(kind, value))
        if kind == "op" and value == "[":
            items = []
            while peek() != ("op", "]"):
                k, v = take()
                if k not in ("str", "num"):
                    raise ConditionError(f"the condition {text!r}: a list holds only quoted strings or numbers",
                                         "a list holds only quoted strings or numbers")
                items.append(literal(k, v))
                if peek() == ("op", ","):
                    take()
                elif peek() != ("op", "]"):
                    raise ConditionError(f"the condition {text!r}: a list needs commas between its items",
                                         "a list needs commas between its items")
            take()
            return ("lit", tuple(items))
        if kind == "word" and value not in _KEYWORDS:
            return ("name", tuple(value.split(".")))
        raise ConditionError(f"the condition {text!r}: expected a name, a quoted string, a number or a list, got {value!r}",
                             "expected a name, a quoted string, a number or a list")

    def comparison() -> tuple[Any, ...]:
        left = operand()
        nxt = peek()
        if nxt in (("op", "=="), ("op", "!=")) or nxt == ("word", "in"):
            op = take()[1]
        elif nxt == ("word", "not") and peek(1) == ("word", "in"):
            take(), take()
            op = "not in"
        else:
            name = ".".join(left[1]) if left[0] == "name" else repr(left[1])
            raise ConditionError(f"the condition {text!r} needs ==, !=, in or not in after {name}",
                                 "a comparison needs ==, !=, in or not in")
        return ("cmp", op, left, operand())

    def joined(word: str, part) -> tuple[Any, ...]:
        parts = [part()]
        while peek() == ("word", word):
            take()
            parts.append(part())
        return parts[0] if len(parts) == 1 else (word, tuple(parts))

    tree = joined("or", lambda: joined("and", comparison))
    if at != len(tokens):
        raise ConditionError(f"the condition {text!r} has something left over: {' '.join(v for _, v in tokens[at:])!r}",
                             "something is left over after it")
    return Condition(str(text), tree, _count(tree), frozenset(_names(tree)))


def _count(tree: tuple[Any, ...]) -> int:
    """Comparisons a match must pass: an ``or`` counts only its least specific branch."""
    if tree[0] == "cmp":
        return 1
    counts = [_count(t) for t in tree[1]]
    return min(counts) if tree[0] == "or" else sum(counts)


def _names(tree: tuple[Any, ...]) -> Iterable[tuple[Any, ...]]:
    if tree[0] == "cmp":
        yield from (side[1] for side in tree[2:] if side[0] == "name")
    else:
        for t in tree[1]:
            yield from _names(t)


_COLLECTIONS = (list, tuple, set, frozenset, dict)


def _norm(value: Any) -> Any:
    """Text compares as its NFKC form, without case, surrounding spaces or invisible
    format characters (zero-width and the like), in lists too."""
    if isinstance(value, str):
        text = unicodedata.normalize("NFKC", value)
        return "".join(c for c in text if unicodedata.category(c) != "Cf").strip().casefold()
    if isinstance(value, (list, tuple, set, frozenset)):
        return tuple(_norm(v) for v in value)
    return value


def _resolve(operand: tuple[Any, ...], namespace: Mapping[str, Any]) -> Any:
    if operand[0] == "lit":
        return operand[1]
    value: Any = namespace
    for part in operand[1]:
        if not isinstance(value, Mapping) or part not in value or value[part] is None:
            return _MISSING
        value = value[part]
    if isinstance(value, str) and not _norm(value):
        return _MISSING  # a blank fact is a value nobody resolved: it never widens
    return value


def _compare(op: str, left: Any, right: Any) -> bool | None:
    if left is _MISSING or right is _MISSING:
        return UNKNOWN
    if op in ("in", "not in"):
        if not isinstance(right, (list, tuple, set, frozenset)) or isinstance(left, _COLLECTIONS):
            return UNKNOWN  # a string is not a set of names: "acme" in "acme-other" must not pass
        try:
            found = _norm(left) in _norm(right)
        except TypeError:
            return UNKNOWN
        return found if op == "in" else not found
    if isinstance(left, _COLLECTIONS) != isinstance(right, _COLLECTIONS):
        return UNKNOWN  # ["x"] is neither equal nor unequal to "x": nobody said which was meant
    same = _norm(left) == _norm(right)
    return same if op == "==" else not same


def _evaluate(tree: tuple[Any, ...], namespace: Mapping[str, Any]) -> bool | None:
    kind = tree[0]
    if kind == "cmp":
        _, op, left, right = tree
        return _compare(op, _resolve(left, namespace), _resolve(right, namespace))
    values = [_evaluate(t, namespace) for t in tree[1]]
    decisive = kind == "or"  # "or": any True decides; "and": any False decides
    if decisive in values:
        return decisive
    return UNKNOWN if UNKNOWN in values else (not decisive)


# --------------------------------------------------------------------------------------
# The table
# --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Table:
    """A consent table, validated: class settings, classification rules, saved rules."""

    classes: Mapping[str, str]
    #: The names only the gate resolves; the raiser's ``args`` never supply them.
    facts: frozenset[str] = frozenset()
    classify: tuple[Mapping[str, Any], ...] = ()
    rules: tuple[Mapping[str, Any], ...] = ()
    own_orgs: tuple[str, ...] = ()
    #: What a verdict cites in ``consent.from``: ``default`` or the file's name.
    source: str = "default"
    #: The classes whose setting came from the built-in default, not from this file.
    inherited: frozenset[str] = field(default_factory=frozenset)

    def replace(self, *, own_orgs: Sequence[str]) -> Table:
        """A copy with other owners (lowercased). Anything else changes through a file,
        so that it is validated: :func:`table_from`."""
        return replace(self, own_orgs=_owners(own_orgs, "own_orgs"))


def _owners(value: Any, where: str) -> tuple[str, ...]:
    if isinstance(value, str) or not isinstance(value, (list, tuple)) or not all(isinstance(o, str) for o in value):
        raise ConsentError(f"{where}: a list of owner names")
    names = tuple(o.strip().lower() for o in value)
    if not all(_norm(n) for n in names):
        raise ConsentError(f"{where}: a blank owner name")
    return names


def _readable_by_widening(path: tuple[Any, ...], facts: frozenset[str]) -> bool:
    return path == ("own_orgs",) or (len(path) == 1 and path[0] in facts) or (
        len(path) == 2 and path[0] == "args" and path[1] in facts)


def _reads_only_facts(condition: Condition, facts: frozenset[str]) -> bool:
    return all(_readable_by_widening(n, facts) for n in condition.names)


def _only_facts(condition: Condition, facts: frozenset[str], where: str) -> None:
    raisers = sorted(".".join(n) for n in condition.names if not _readable_by_widening(n, facts))
    if raisers:
        error = ConsentError(f"{where}: reads {', '.join(raisers)}, which the raiser supplies; "
                             "a rule that can widen may read only facts (add the name to `facts:` if the gate resolves it)")
        # a surface that is handed a file it must not echo (``consent-decide``) says this instead: the count, not the names
        error.safe = (f"{where}: reads {len(raisers)} name{'s' if len(raisers) != 1 else ''} the raiser supplies; "
                      "a rule that can widen may read only facts")
        raise error


def _unique(entries: Sequence[Mapping[str, Any]], where: str) -> None:
    seen: set[str] = set()
    for i, entry in enumerate(entries):
        if entry["id"] in seen:
            raise ConsentError(f"{where}[{i}]: its id is used twice")  # by position, never the id: #70
        seen.add(entry["id"])


def _class_of(value: Any, where: str, *, key: bool = False, echo: bool = False) -> str:
    """``value`` if it is a class; the error never names what a table holds (#63, #70), only,
    with ``echo``, what the caller passed itself (a layer)."""
    if value not in action_classes():
        # A table's key can be a value that lost its colon (#70): only the caller's own input is echoed.
        what = f"{value!r} is not a class" if echo else "a key is not a class" if key else "not a class"
        raise ConsentError(f"{where}: {what}; one of {', '.join(action_classes())}")
    return value


def _condition(text: Any, where: str, facts: frozenset[str]) -> "Condition":
    """A table's condition, refused without quoting it (#63, #70). The refusal is raised
    outside the handler, so the parser's message (which quotes the text) is not attached."""
    if not isinstance(text, str):
        raise ConsentError(f"{where}: a condition is text")
    try:
        condition = parse(text)
    except ConditionError as e:  # its fixed reason, never its message
        reason = e.reason
    else:
        _no_bare_words(condition, facts, where)
        return condition
    raise ConsentError(f"{where}: cannot be read as a condition ({reason})")


def _no_bare_words(condition: "Condition", facts: frozenset[str], where: str) -> None:
    """A name a condition reads is ``args.*``, ``own_orgs`` or a fact: anything else is a
    literal that lost its quotes, and is refused without being named."""
    stray = [n for n in condition.names if n[0] != "args" and n != ("own_orgs",) and not (len(n) == 1 and n[0] in facts)]
    if stray:
        raise ConsentError(f"{where}: reads {len(stray)} word(s) that are neither args.*, own_orgs nor a fact; "
                           "quote a literal ('...')")


def _label(value: Any, where: str) -> str:
    """``str(value)`` for an id or an action, refused (unquoted) when it cannot be."""
    try:
        return str(value)
    except (ValueError, RecursionError):  # an integer longer than Python prints
        text = None
    if text is None:
        raise ConsentError(f"{where}: cannot be read as text")
    return text


def table_from(data: Mapping[str, Any], *, source: str = "default", base: Table | None = None,
               latched: bool = False) -> Table:
    """Validate a table read from YAML. ``latched`` reads a table this machine kept in its latch, where a
    ``revoked`` written before time parts were refused may still be a date-time (read as its day). Classes it leaves out keep ``base``'s setting, and
    with no ``classify`` key at all it keeps ``base``'s classification rules."""
    if not isinstance(data, Mapping):
        raise ConsentError(f"{source}: a consent table is a mapping, not {type(data).__name__}")
    if data.get("version") != 1:
        raise ConsentError(f"{source}: its version is not one this code reads (1)")  # no value: #63
    for key, kind in (("classes", Mapping), ("classify", list), ("rules", list), ("facts", list)):
        if data.get(key) is not None and not isinstance(data[key], kind):
            raise ConsentError(f"{source} {key}: a {'mapping' if kind is Mapping else 'list'}")
    given = data.get("classes") or {}
    classes = {_class_of(k, f"{source} classes", key=True): setting_of(v, where=f"{source} classes.{k}") for k, v in given.items()}
    missing = [c for c in action_classes() if c not in classes]
    if missing and base is None:
        raise ConsentError(f"{source}: no setting for {', '.join(missing)}")
    inherited = frozenset(missing)
    for c in missing:
        classes[c] = base.classes[c]

    named = data.get("facts")
    if named is None and base is None:
        raise ConsentError(f"{source}: a table with no base names its `facts:`")
    if not all(isinstance(f, str) for f in named or ()):
        raise ConsentError(f"{source} facts: a list of names")
    facts = frozenset(named or ()) | (base.facts if base else frozenset())  # a file adds facts, never removes one
    if facts & _RESERVED:
        raise ConsentError(f"{source} facts: {', '.join(sorted(facts & _RESERVED))} cannot be a fact")

    classify = []
    for i, rule in enumerate(data.get("classify") or ()):
        where = f"{source} classify[{i}]"
        if not isinstance(rule, Mapping) or not {"id", "action", "class"} <= set(rule):
            raise ConsentError(f"{where}: needs id, action and class")
        entry = {"id": _label(rule["id"], f"{where}.id"), "action": _label(rule["action"], f"{where}.action"),
                 "class": _class_of(rule["class"], where)}
        if rule.get("when") is not None:
            entry["when"] = _condition(rule["when"], f"{where}.when", facts)
            _only_facts(entry["when"], facts, f"{where}.when")
        classify.append(MappingProxyType(entry))
    _unique(classify, f"{source} classify")
    if "classify" in data and not classify:
        raise ConsentError(f"{source} classify: empty; leave the key out to keep the default classification")
    closed: set[str] = set()
    for i, entry in enumerate(classify):
        if entry["action"] in closed:
            raise ConsentError(f"{source} classify[{i}]: comes after an unconditioned rule for the same action, "
                               "so it could never apply")
        if "when" not in entry:
            closed.add(entry["action"])
    if "classify" not in data and base is not None:
        classify = list(base.classify)  # a file that leaves classification out keeps the default's

    rules = []
    for i, rule in enumerate(data.get("rules") or ()):
        where = f"{source} rules[{i}]"
        if not isinstance(rule, Mapping) or not {"id", "class", "match", "setting"} <= set(rule):
            raise ConsentError(f"{where}: needs id, class, match and setting")
        entry = {**rule, "id": _label(rule["id"], f"{where}.id"), "class": _class_of(rule["class"], where),
                 "setting": setting_of(rule["setting"], where=f"{where}.setting"), "match": _condition(rule["match"], f"{where}.match", facts),
                 "revoked": _day(rule.get("revoked"), f"{where}.revoked", strict=not latched)}
        if _rank(entry["setting"]) < _rank(classes[entry["class"]]):
            _only_facts(entry["match"], facts, f"{where}.match")
        # A rule over what the raiser says may only ever tighten (see look_up).
        entry["trusted"] = _reads_only_facts(entry["match"], facts)
        rules.append(MappingProxyType(entry))
    _unique(rules, f"{source} rules")

    return Table(classes=MappingProxyType(classes), facts=facts, classify=tuple(classify), rules=tuple(rules),
                 own_orgs=_owners(data.get("own_orgs") or [], f"{source} own_orgs"), source=source, inherited=inherited)


def _day(value: Any, where: str, *, strict: bool = True) -> date | None:
    """A ``revoked`` day. ``strict`` (a live table) refuses a time part: it would be cut to its date and compared
    with the machine's local date, ending a tightening rule up to a day early without a word (#82). A latched
    table (``strict=False``) may still hold a date-time an older version accepted, as text, and reads its day."""
    if value is None or (isinstance(value, date) and not isinstance(value, datetime)):
        return value
    if isinstance(value, datetime):
        if strict:
            raise ConsentError(f"{where}: a day (YYYY-MM-DD), not a date and time")
        return value.date()
    for parse in (date.fromisoformat, *(() if strict else (lambda text: datetime.fromisoformat(text).date(),))):
        try:
            return parse(str(value))
        except ValueError:
            continue
    # raised outside the handlers, so no exception carries the value along (#63, #76)
    raise ConsentError(f"{where}: not a date (YYYY-MM-DD)")


_YAML_FAULTS = {
    "ScannerError": "a token that cannot be read",
    "ParserError": "a structure that does not parse",
    "ComposerError": "an alias or anchor that cannot be resolved",
    "ConstructorError": "a value that cannot be built",
    "ReaderError": "a character that cannot be read",
}


class _UniqueKeyLoader(yaml.SafeLoader):
    """A safe loader that refuses a key given twice, which YAML would silently keep last,
    and anchors and aliases, which a table never needs and which can blow up its size."""

    def compose_node(self, parent: Any, index: Any) -> Any:
        event = self.peek_event()
        if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None):
            mark = event.start_mark
            raise ConsentError(f"cannot read the table: an anchor or alias (line {mark.line + 1}, column "
                               f"{mark.column + 1}); a consent table never needs one")
        return super().compose_node(parent, index)


def _no_duplicates(loader: yaml.SafeLoader, node: yaml.MappingNode, deep: bool = False) -> dict[str, Any]:
    keys = [loader.construct_object(k, deep=deep) for k, _ in node.value]
    twice = sorted({str(k) for k in keys if keys.count(k) > 1})
    if twice:
        raise ConsentError(f"cannot read the table: a key is given twice (line {node.start_mark.line + 1}, "
                           f"column {node.start_mark.column + 1})")
    return loader.construct_mapping(node, deep=deep)


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _no_duplicates)


def read_yaml(text: str) -> Any:
    """YAML as data, refusing duplicate keys."""
    # The reason and the place, never the line itself: a table path may be any file the
    # caller names. The refusal is raised after the handler, so PyYAML's error (which
    # quotes the file) is not attached to it (#70).
    try:
        return yaml.load(text, Loader=_UniqueKeyLoader)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        why = _YAML_FAULTS.get(type(exc).__name__, "not valid YAML")
        where = f" (line {mark.line + 1}, column {mark.column + 1})" if mark else ""
    except ConsentError:  # the loader's own refusals (a key twice, an anchor) quote nothing
        raise
    except (ValueError, TypeError, RecursionError):  # a tag or a date that cannot be built, nesting too deep
        why, where = "a value that cannot be built", ""
    raise ConsentError(f"cannot read the table: {why}{where}")


def _default_text() -> str:
    packaged = files("equerry").joinpath(PACKAGED_TABLE)
    if packaged.is_file():
        return packaged.read_text(encoding="utf-8")
    return SOURCE_TABLE.read_text(encoding="utf-8")


@cache
def default_table() -> Table:
    """The framework's default table (``templates/consent.yaml``): the strict settings."""
    return table_from(read_yaml(_default_text()), source="default")


def load_table(path: str | Path | None = None) -> Table:
    """The table in ``path`` (an instance's ``consent.yaml``), over the defaults; none: the defaults."""
    if path is None:
        return default_table()
    path = Path(path).expanduser()
    return table_from_text(path.read_text(encoding="utf-8"), source=path.name)


def table_from_text(text: str, *, source: str = "table", base: Table | None = None) -> Table:
    """A table from its YAML text, over ``base`` (default: the shipped table). Any fault is
    a :class:`ConsentError` naming the field and the kind of fault, never the file's text."""
    try:
        return table_from(read_yaml(text), source=source, base=default_table() if base is None else base)
    except ConsentError:
        raise
    except (ValueError, TypeError, RuntimeError, RecursionError) as exc:
        fault = type(exc).__name__
    raise ConsentError(f"{source}: cannot be read ({fault})")


# --------------------------------------------------------------------------------------
# The gate's steps
# --------------------------------------------------------------------------------------


def namespace(args: Mapping[str, Any] | None, facts: Mapping[str, Any] | None, *, table: Table) -> dict[str, Any]:
    """What a condition reads: ``args.*`` (the raiser's, minus fact names, plus the
    facts), ``own_orgs``, and each fact by its bare name. Text facts are lowercased."""
    facts = {k: (v.lower() if isinstance(v, str) else v) for k, v in (facts or {}).items()}
    clash = _RESERVED & set(facts)
    if clash:
        raise ConsentError(f"a fact may not be named {', '.join(sorted(clash))}")
    merged = {k: v for k, v in (args or {}).items() if k not in table.facts}
    merged.update(facts)
    return {**facts, "args": merged, "own_orgs": table.own_orgs}


def classify(action: str, ns: Mapping[str, Any], *, table: Table) -> tuple[tuple[str, str | None], ...]:
    """The classes the action may be, as ``(class, id of the classify rule)`` pairs.

    Decided: one pair, the first rule for this action whose ``when`` is true, or
    ``("unknown", None)``. A ``when`` that cannot be decided (it reads a value nobody
    resolved) makes every later rule that might apply a candidate too, up to the first
    that surely does (``unknown`` when none does): the gate then takes the strictest.
    """
    found: list[tuple[str, str | None]] = []
    for rule in (r for r in table.classify if r["action"] == action):
        holds = rule["when"](ns) if "when" in rule else True
        if holds is False:
            continue
        found.append((rule["class"], rule["id"]))
        if holds is True:
            return tuple(found)
    return (*found, ("unknown", None))


def _active(rule: Mapping[str, Any], today: date) -> bool:
    return rule["revoked"] is None or today < rule["revoked"]


def look_up(action_class: str, ns: Mapping[str, Any], *, table: Table, today: date | None = None) -> tuple[str, str]:
    """``(setting, from)`` for a class: its default, or the most specific saved rule that
    surely matches (a tie keeps the stricter).

    A rule whose match cannot be decided (a value nobody resolved), or that reads what the
    raiser says rather than facts, never wins outright: when it would have outranked the
    winner, it can only make the setting stricter. So not knowing never loosens a verdict.
    """
    today = _as_day(today)
    sure, unsure = [], []
    for rule in table.rules:
        if rule["class"] != action_class or not _active(rule, today):
            continue
        matched = rule["match"](ns)
        if matched is True and rule["trusted"]:
            sure.append(rule)
        elif matched is not False:
            unsure.append(rule)
    if sure:
        winner = max(sure, key=lambda r: (r["match"].specificity, _rank(r["setting"])))
        setting, source, floor = winner["setting"], f"{table.source}#{winner['id']}", winner["match"].specificity
    else:
        setting = table.classes[action_class]
        source, floor = ("default" if action_class in table.inherited else table.source), -1
    for rule in unsure:
        if rule["match"].specificity >= floor and stricter(rule["setting"], setting) != setting:
            setting, source = rule["setting"], f"{table.source}#{rule['id']}"
    return setting, source


def _as_day(today: date | None) -> date:
    if today is None:
        return date.today()
    return today.date() if isinstance(today, datetime) else today


def narrow(action_class: str, setting: str, source: str,
           layers: Iterable[tuple[str, Mapping[str, Any]]] = ()) -> tuple[str, str]:
    """Apply narrowing layers (a team letter's ``consent:`` map, a host's block), each
    ``(name, {class: setting})``. A layer only ever tightens; a layer that tries to widen
    is ignored, and a layer is cited only when it is what tightened the setting."""
    if isinstance(layers, Mapping):
        raise ConsentError("layers is a sequence of (name, {class: setting}) pairs, not a mapping")
    for name, mapping in layers:
        mapping = mapping or {}
        if not isinstance(mapping, Mapping):
            raise ConsentError(f"{name}: a layer is a mapping of class to setting")
        for cls in mapping:
            _class_of(cls, name, key=True, echo=True)  # a misspelt class would silently lose the narrowing it meant
        if action_class not in mapping:
            continue
        value = mapping[action_class]
        value = "off" if value is False else setting_of(value, where=f"{name}.{action_class}")  # a bare off: the strictest reading
        if stricter(value, setting) != setting:
            setting, source = value, name
    return setting, source


def reversibility(action_class: str) -> str:
    """``two_way`` for ``reversible`` and ``create_agent_primitive`` (undone by removing it),
    ``unknown`` for ``unknown``, ``one_way`` otherwise."""
    return {"reversible": "two_way", "create_agent_primitive": "two_way", "unknown": "unknown"}.get(action_class, "one_way")


@dataclass(frozen=True)
class Verdict:
    """What the table says about one action."""

    action_class: str
    classified_by: str | None
    setting: str
    source: str
    reversibility: str

    def consent(self) -> dict[str, str]:
        """The ``consent`` field of ``equerry.item.routed``."""
        out = {"setting": self.setting, "from": self.source}
        if self.classified_by:
            out["rule"] = self.classified_by
        return out


def decide(action: str, args: Mapping[str, Any] | None = None, *, table: Table | None = None,
           facts: Mapping[str, Any] | None = None, layers: Iterable[tuple[str, Mapping[str, Any]]] = (),
           today: date | None = None) -> Verdict:
    """Classify ``action``, look up its setting, narrow it: steps 1 to 4 of the gate.

    ``facts`` are what the caller resolved itself (``owner``, ``repo`` and ``visibility``
    from the forge, a dossier field's ``label``, ...); the raiser's ``args`` never supply
    a name the table lists under ``facts``. Whatever then performs the action must be
    bound to the same action name: the gate trusts the name it was given.
    """
    table = table or default_table()
    ns = namespace(args, facts, table=table)
    layers = list(layers) if not isinstance(layers, Mapping) else layers
    verdicts = []
    for action_class, rule in classify(action, ns, table=table):
        setting, source = look_up(action_class, ns, table=table, today=today)
        setting, source = narrow(action_class, setting, source, layers)
        verdicts.append(Verdict(action_class, rule, setting, source, reversibility(action_class)))
    return strictest(verdicts)


def strictest(verdicts: Iterable[Verdict]) -> Verdict:
    """The verdict an item with several options is routed by: its strictest option's."""
    verdicts = list(verdicts)
    if not verdicts:
        raise ConsentError("an item with no options has no verdict to route by")
    return max(verdicts, key=lambda v: (_rank(v.setting), v.reversibility != "two_way"))


def route(verdict: Verdict, *, risk: str | None = None, coverage: str | None = None,
          confidence: str | None = None) -> str:
    """Step 5: ``auto`` only for ``allowed`` with the representative's low risk and direct
    or adjacent coverage (and ``high`` confidence when the item carries one); else ``shown``.

    >>> v = decide("open_pr")
    >>> route(v), route(v, risk="low", coverage="direct"), route(v, risk="low", coverage="direct", confidence="medium")
    ('shown', 'auto', 'shown')
    """
    if verdict.setting != "allowed":
        return "shown"
    if risk == "low" and coverage in ("direct", "adjacent") and confidence in (None, "high"):
        return "auto"
    return "shown"


_route_for = route  # routed_data's ``route`` argument shadows the function


def routed_data(verdict: Verdict, *, route: str, revision: int, risk: str | None = None,
                coverage: str | None = None, confidence: str | None = None) -> dict[str, Any]:
    """The data of an ``equerry.item.routed`` event, valid against the contract.

    An ``auto`` route is refused unless :func:`route` would give it for the same inputs.
    """
    if route == "auto" and _route_for(verdict, risk=risk, coverage=coverage, confidence=confidence) != "auto":
        raise ConsentError(f"a {verdict.setting} verdict with risk={risk!r} and coverage={coverage!r} is not routed auto")
    data: dict[str, Any] = {"route": route, "action_class": verdict.action_class,
                            "reversibility": verdict.reversibility, "consent": verdict.consent(), "revision": revision}
    if risk is not None:
        data["risk"] = risk
    if coverage is not None:
        data["coverage"] = coverage
    return data


# --------------------------------------------------------------------------------------
# The gate as the desk runs it
# --------------------------------------------------------------------------------------

#: The item fields only the gate writes; a raiser's values for them are ignored.
GATE_FIELDS = ("action_class", "reversibility", "route", "consent")
#: The responses that hand the item's action to an agent: removed from an ``off`` item.
ACTING_RESPONSES = ("accept", "edit")
#: What an ``off`` item keeps when the raiser allowed nothing else: done by hand, or dropped.
BY_HAND_RESPONSES = ("respond", "ignore")

_ItemFn = Callable[[Mapping[str, Any]], Any]


def default_responses() -> list[str]:
    """The contract's default ``allowed_responses``: all five verbs."""
    return list(schema()["$defs"]["Item"]["properties"]["allowed_responses"]["default"])


@dataclass(frozen=True)
class Gate:
    """The consent gate as the desk's ``submit`` runs it, for an item's ``action_request``.

    Each part is a seam with a safe default: ``table`` (the shipped default table),
    ``layers`` (narrowing layers, or a function of the item giving them, such as the
    raising team's letter), ``facts`` (what the host resolved about the item's own target, or a
    function of the item that finds the target in its ``action_request`` alone, since it is
    called once per action with that action in place; none leaves conditions on facts
    undecided, so the strictest candidate class wins, and an option is never judged with
    facts resolved for the item's own target).

    >>> g = Gate()
    >>> fields = g.fields({"action_request": {"action": "set_secret"}, "allowed_responses": ["accept", "ignore"]})
    >>> fields["route"], fields["consent"]["setting"], fields["allowed_responses"]
    ('shown', 'off', ['ignore'])
    >>> Gate().fields({"ask": "nothing to act on"}) is None
    True
    """

    table: Table | None = None
    layers: Sequence[tuple[str, Mapping[str, Any]]] | _ItemFn = ()
    facts: Mapping[str, Any] | _ItemFn | None = None
    today: date | None = None
    #: Tables no verdict may be looser than (a desk's own gate: the shipped table, and every
    #: desk table this machine has latched).
    floor: Table | Sequence[Table] | None = None
    #: The desk's writer of record (a machine id): ``attempt`` hands actions out only there.
    writer: str | None = None
    #: Narrowing layers this machine's latch holds from gate files it read (``latched:<name>``): they apply to
    #: every table above, so a tightening only a layer made is not forgotten when a later gate drops it (#82).
    held_layers: Sequence[tuple[str, Mapping[str, Any]]] = ()
    #: The narrowing of each team's engagement letter (``{team: [{class: setting}, ...]}``), applied as a
    #: ``letter:<team>`` layer to an item labelled ``team:<team>``; ``None`` when the gate reads no letters
    #: (then such labels are ignored). With letters, a label naming no team's letter is an error.
    letters: Mapping[str, Sequence[Mapping[str, Any]]] | None = None
    #: Teams whose letter this gate could not read or validate, each with the reason (the fault, never the letter's
    #: text): their items are judged ``off`` for every class, cited as ``letter:<team>:unreadable``, so one broken
    #: letter never stops the desk. ``python -m equerry gate-check`` shows the reasons.
    unreadable: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))  # 3.11 refuses an unhashable default
    #: Whether the shipped table, as a floor, is judged with the facts too (default) or without any: a desk's
    #: gate reads them, so a fact can never widen a verdict past what the shipped table gives with none (#44).
    floor_facts: bool = True

    def verdict(self, item: Mapping[str, Any]) -> Verdict | None:
        """The verdict on the item's actions: its ``action_request`` and each of its options' (the strictest of
        them); ``None`` when it has none."""
        requests = actions(item)
        if not requests:
            return None
        layers = (list((self.layers(item) if callable(self.layers) else self.layers) or ()) + list(self.held_layers)
                  + self.letter_layers(item))
        floors = [] if self.floor is None else [self.floor] if isinstance(self.floor, Table) else list(self.floor)
        blind = [] if self.floor_facts else [t for t in floors if t.source == "default"]  # judged without facts
        verdicts, own = [], item.get("action_request")
        for request in requests:  # each action with the facts about its own target, never another's
            if callable(self.facts):  # it finds the target from the action_request it is given, and only there
                facts = self.facts({**item, "action_request": request})
            else:  # facts resolved for the item's own target say nothing about an option's: none, the strictest
                facts = self.facts if request is own else None
            verdicts += [decide(request["action"], request.get("args"), table=t,
                                facts=None if any(t is b for b in blind) else facts, layers=layers, today=self.today)
                         for t in [self.table] + floors]
        return strictest(verdicts)

    def letter_layers(self, item: Mapping[str, Any]) -> list[tuple[str, Mapping[str, Any]]]:
        """The ``letter:<team>`` layers for the teams the item's labels name (``team:<team>``). A label is the
        raiser's word, which is safe here: a letter only narrows, so naming a team can tighten, never widen (and
        the desk keeps an item's team labels across its revisions). A team this gate knows no letter for is read
        as ``off`` for every class: the desk refuses such a label when it is first given
        (:meth:`unknown_teams`), so this holds an item whose team's letter went away after it was routed."""
        if self.letters is None:
            return []
        closed = dict.fromkeys(action_classes(), "off")
        layers: list[tuple[str, Mapping[str, Any]]] = []
        for team in team_labels(item):
            if not _TEAM_NAME.fullmatch(team):
                layers.append(("letter:?", closed))  # never the raiser's text in a citation
                continue
            layers += [(f"letter:{team}", m) for m in self.letters.get(team, ())]
            if team in self.unreadable:
                layers.append((f"letter:{team}:unreadable", closed))
            elif team not in self.letters:
                layers.append((f"letter:{team}:missing", closed))
        return layers

    def unknown_teams(self, item: Mapping[str, Any]) -> list[str]:
        """The teams the item's labels name that this gate has no letter for (none when it reads no letters)."""
        if self.letters is None:
            return []
        return [t for t in team_labels(item)
                if not (_TEAM_NAME.fullmatch(t) and (t in self.letters or t in self.unreadable))]

    def route_item(self, item: Mapping[str, Any], *, allowed: Sequence[str] | None = None
                   ) -> tuple[dict[str, Any] | None, Verdict | None]:
        """The gate's fields for ``item`` and the verdict they come from (computed once),
        or ``(None, None)`` when it has no action to route.

        The fields are ``action_class``, ``reversibility``, ``route``, ``consent`` (bound to
        the action and args it was given for: see :func:`bound`) and ``allowed_responses``.
        ``allowed`` is the raiser's list (default: the item's, else all five); an ``off``
        verdict removes the responses that hand the action to an agent. Every route is
        ``shown`` until the representative's assessment is wired in.
        """
        v = self.verdict(item)
        if v is None:
            return None, None
        decision = item.get("decision") if isinstance(item.get("decision"), Mapping) else {}
        responses = list(allowed if allowed is not None else item.get("allowed_responses") or default_responses())
        if v.setting == "off":
            responses = [r for r in responses if r not in ACTING_RESPONSES] or list(BY_HAND_RESPONSES)
        request = item.get("action_request")
        bind = binding(request) if isinstance(request, Mapping) and request.get("action") else {}
        if not bind:  # only options name actions: accept names the one chosen, and an edit has no action to edit
            responses = [r for r in responses if r != "edit"] or list(BY_HAND_RESPONSES)
        fields = {"action_class": v.action_class, "reversibility": v.reversibility,
                  "route": route(v, confidence=decision.get("confidence")),
                  "consent": {**v.consent(), **bind, **options_binding(item)}, "allowed_responses": responses}
        return fields, v

    def fields(self, item: Mapping[str, Any], *, allowed: Sequence[str] | None = None) -> dict[str, Any] | None:
        """The gate's fields for ``item``, or ``None``: see :meth:`route_item`."""
        return self.route_item(item, allowed=allowed)[0]


def actions(item: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The actions an item can hand to an agent: its ``action_request``, then each option's (``decision.options``
    entries that are objects with an ``action_request``), those that name an action. The gate routes the item by
    the strictest of them, so an option that would do more than the item's own action is never let through by it.

    >>> actions({"action_request": {"action": "open_pr"}, "decision": {"question": "?", "options": [
    ...     "plain", {"id": "b", "label": "B", "action_request": {"action": "merge_pr"}}]}})
    [{'action': 'open_pr'}, {'action': 'merge_pr'}]
    """
    request = item.get("action_request")
    return ([request] if isinstance(request, Mapping) and request.get("action") else []) + option_actions(item)


#: The most options of one item that may name an action: each is a target the gate resolves before the
#: writer lock (one forge call of up to 15 s each), and all of them must still be remembered inside it.
MAX_OPTION_ACTIONS = 16


def option_actions(item: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The ``action_request`` of each of ``item``'s options that names an action, in order."""
    decision = item.get("decision")
    options = decision.get("options") if isinstance(decision, Mapping) else None
    return [r for option in (options if isinstance(options, list) else ()) if (r := _action_of(option))]


def _action_of(option: Any) -> Mapping[str, Any] | None:
    """The ``action_request`` of an option that names an action, else ``None``."""
    request = option.get("action_request") if isinstance(option, Mapping) else None
    return request if isinstance(request, Mapping) and request.get("action") else None


def option_id(option: Any) -> str | None:
    """What a response names ``option`` by: its ``id``, or the text itself for an option that is only a text."""
    found = option.get("id") if isinstance(option, Mapping) else option
    return found if isinstance(found, str) else None


def options_named(item: Mapping[str, Any], name: str) -> list[Any]:
    """``item``'s options that ``name`` names: one, unless the name is wrong (none) or two options share it."""
    decision = item.get("decision")
    options = decision.get("options") if isinstance(decision, Mapping) else None
    return [o for o in (options if isinstance(options, list) else ()) if option_id(o) == name]


def handed_action(item: Mapping[str, Any], *, option: str | None = None) -> Mapping[str, Any] | None:
    """The action an ``accept`` of ``item`` hands to an agent, or ``None`` when it hands over none.

    With no ``option`` it is the item's own ``action_request``. A chosen option that names an action hands over
    that one, instead of the item's. One that names none hands over the item's own when no option names an action
    (the choice is then a detail of it), and nothing when others do: beside options that each say what they would
    do, one that says nothing must not start the item's own action.

    >>> item = {"action_request": {"action": "open_pr"}, "decision": {"question": "?", "options": [
    ...     "leave it", {"id": "m", "label": "Merge", "action_request": {"action": "merge_pr"}}]}}
    >>> [handed_action(item, option=o) for o in (None, "m", "leave it")]
    [{'action': 'open_pr'}, {'action': 'merge_pr'}, None]
    """
    request = item.get("action_request")
    own = request if isinstance(request, Mapping) and request.get("action") else None
    if option is None:
        return own
    named = options_named(item, option)
    if len(named) != 1:
        return None
    return _action_of(named[0]) or (None if option_actions(item) else own)


def team_labels(item: Mapping[str, Any]) -> list[str]:
    """The teams an item's labels name: ``team:<team>``, the prefix in any case, once each, in order."""
    labels = item.get("labels")
    if not isinstance(labels, list):  # not labels at all: the contract's validation reports it
        return []
    return list(dict.fromkeys(x[len(TEAM_LABEL):] for x in labels
                              if isinstance(x, str) and x[:len(TEAM_LABEL)].lower() == TEAM_LABEL))


def binding(action_request: Mapping[str, Any]) -> dict[str, str]:
    """What ties a verdict to the action it was given for: the action's name and a digest
    of its args (canonical JSON, sha256, first 32 hex digits)."""
    args = json.dumps(action_request.get("args") or {}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return {"action": str(action_request.get("action")), "args_sha256": hashlib.sha256(args.encode("utf-8")).hexdigest()[:32]}


def options_binding(item: Mapping[str, Any]) -> dict[str, str]:
    """What ties a verdict to the actions of ``item``'s options: a digest of each one's id (what an answer names
    it by), action and args, in order (canonical JSON, sha256, first 32 hex digits); empty when no option names an action, so an item without
    them is bound as before. A revision that adds, removes or changes an option's action without the gate
    no longer matches the verdict it keeps."""
    decision = item.get("decision")
    options = decision.get("options") if isinstance(decision, Mapping) else None
    requests = [{"id": option_id(option), "action": str(r.get("action")), "args": r.get("args") or {}}
                for option in (options if isinstance(options, list) else ()) if (r := _action_of(option))]
    if not requests:
        return {}
    text = json.dumps(requests, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return {"options_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]}


def options_bound(consent: Mapping[str, Any], item: Mapping[str, Any]) -> bool:
    """Whether ``consent`` was given for exactly ``item``'s options' actions (see :func:`options_binding`)."""
    return consent.get("options_sha256") == options_binding(item).get("options_sha256")


def bound(consent: Mapping[str, Any], action_request: Any) -> bool:
    """Whether ``consent`` was given for exactly this ``action_request``: an agent must
    never act on a verdict given for another action or other args."""
    if not isinstance(action_request, Mapping) or not action_request.get("action"):
        return False
    return all(consent.get(k) == v for k, v in binding(action_request).items())


#: The settings under which an accepted action may be performed.
_PERFORMABLE = frozenset({"allowed", "ask_first"})


def act_refusal(item: Mapping[str, Any], *, gate: Gate | None = None) -> tuple[str, str] | None:
    """Why an agent may not perform what the principal handed over (``item``'s ``action_request``, or
    that of the option an ``accept`` named: :func:`handed_action`) now, as ``(reason,
    detail)`` with a refusal reason of the contract, or ``None`` when it may.

    It may when the item is ``working`` because the principal accepted or edited its
    current revision, and the verdict is performable: the stored one (bound to the current
    ``action_request`` and to every option's) and ``gate``'s verdict now (default: the shipped table), the
    stricter of the two, so a narrowing made after routing holds, and an ``off`` action is
    refused whoever routed it or not.
    (An edit's new args are checked by :func:`equerry.verbs.attempt`, which reads them.)
    """
    state = item.get("state")
    if state != "working":
        return "not_allowed", f"the item is {state}, not handed to an agent"
    last = item.get("last_response") if isinstance(item.get("last_response"), Mapping) else {}
    if last.get("type") not in ACTING_RESPONSES:
        return "not_allowed", f"the principal answered {last.get('type')}, which hands over no action"
    if last.get("revision") != item.get("revision"):
        return "not_allowed", "the answer was to an earlier revision"
    option = last.get("option") if last.get("type") == "accept" else None
    request = handed_action(item, option=option)
    if request is None:
        return "not_allowed", "the item has no action" if option is None else "the option chosen hands over no action"
    own = item.get("action_request")
    if "consent" in item:
        verdict = item["consent"]
        if not isinstance(verdict, Mapping) or verdict.get("setting") not in _PERFORMABLE:
            return "off_by_consent", f"{item.get('action_class', 'its class')} is off or unreadable: no agent performs it"
        if isinstance(own, Mapping) and own.get("action") and not bound(verdict, own):
            return "off_by_consent", "the action changed since the gate routed it"
        if not options_bound(verdict, item):
            return "off_by_consent", "an option's action changed since the gate routed it"
    return _performable((gate or Gate()).verdict(item), item)  # now, too: the stricter of the stored and the current


def _performable(verdict: Verdict | None, item: Mapping[str, Any]) -> tuple[str, str] | None:
    if verdict is None or verdict.setting in _PERFORMABLE:
        return None
    return "off_by_consent", f"{verdict.action_class} is off: no agent performs it"


def may_act(item: Mapping[str, Any], *, gate: Gate | None = None) -> tuple[bool, str]:
    """Whether an agent may perform ``item``'s action now, and why not
    (:func:`act_refusal`). Acting sessions call :func:`equerry.verbs.attempt`, which also
    reads an edit's args, claims the action once and hands out exactly what to perform.

    >>> may_act({"state": "input-required"})
    (False, 'the item is input-required, not handed to an agent')
    """
    refusal = act_refusal(item, gate=gate)
    return (refusal is None, refusal[1] if refusal else "")
#: The desk's own gate, in the desk folder: ``{"table": "default" | <path>, "layers": {name: {class: setting}}}``.
GATE_FILE = "gate.json"
#: Written beside it once a gate has been read: from then on a missing ``gate.json`` is an
#: error, not "no gate" (a sync conflict or a checkout must not silently stop routing).
#: To drop the desk's gate on purpose, remove both files (and this machine's latch, with its .more.json).
GATE_LATCH = "gate.required"
MAX_GATE_BYTES = 1 << 20
#: The most a machine's latch may hold (the tables it keeps as floors) before it asks to be reset.
MAX_LATCH_BYTES = 8 << 20  # the gate file and its table: a megabyte is far more than either needs
_GATE_KEYS = frozenset({"table", "layers", "writer", "forge_targets", "egress_targets", "teams"})
#: The keys a latch holds. One this version does not know is refused, never ignored: a reader that ignored a key
#: and rewrote the latch without it would drop what a newer version held (#101).
_LATCH_KEYS = frozenset({"loosest", "tables", "layers", "letters"})
#: The keys of the latch's sibling file (:func:`_more_path`): what was added to the latch after its first version
#: (``layers`` in #82, ``letters`` in #100), written there as well, since an equerry from before an addition
#: rewrites the latch without it but never touches the sibling. Later additions go here only, so a version that does
#: not know one refuses the sibling (fails closed) rather than rewriting it without the addition.
_MORE_KEYS = frozenset({"layers", "letters"})
#: The label that names the team an item was raised under: ``team:<team>``.
TEAM_LABEL = "team:"
#: A team's folder name (and so its ``team:`` label).
_TEAM_NAME = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")


class GateError(ConsentError):
    """The desk's gate cannot be used: its message names the fault, never the files' text."""


class _FromDesk:
    def __repr__(self) -> str:
        return "FROM_DESK"


#: The default ``gate`` of the desk's verbs: the gate the desk names (:func:`desk_gate`).
FROM_DESK = _FromDesk()
#: What a desk verb's ``gate`` takes: a gate, :data:`FROM_DESK`, or ``None``.
GateArg = Gate | _FromDesk | None


def gate_latch_path(rootdir: str | Path) -> Path:
    """This machine's latch for the desk at ``rootdir``, outside the synced desk folder
    (``$XDG_STATE_HOME/equerry/gates``, an absolute ``XDG_STATE_HOME`` only, else
    ``~/.local/state``), keyed by the folder itself (device and inode), so two spellings of
    one folder, and a renamed or moved one, share it.

    A note beside it, keyed by the desk's path, names it, so a folder removed and made again
    at a path already used (a sync client replacing it, a remount) takes over what the old
    one had latched. Removing this file (with its ``.more.json`` sibling) resets the latch, through every spelling of the path:
    a take-over also points the notes of the other spellings of this folder at this file.

    It is per state folder, not per machine in every sense: a process with another
    ``XDG_STATE_HOME`` or ``HOME`` (a scheduled job, another account), a folder made again
    under a spelling of its path never used here (on macOS, another case or Unicode form of a
    name is the same spelling: :func:`_folded`), and a machine that has never read the gate
    (a new writer of record) each start without it, held only by the shipped table's floor."""
    env = os.environ.get("XDG_STATE_HOME", "")
    state = Path(env) if env and Path(env).is_absolute() else Path.home() / ".local" / "state"
    st = Path(rootdir).expanduser().stat()
    return state / "equerry" / "gates" / f"{st.st_dev}-{st.st_ino}.json"


def _spellings(rootdir: str | Path) -> list[str]:
    """The desk's path as written, and resolved (so that swapping the folder for a link to a
    fresh one does not shake the latch off)."""
    root = Path(rootdir).expanduser()
    return list(dict.fromkeys((_as_written(root), os.path.realpath(root))))


def _keys(rootdir: str | Path) -> list[str]:
    """What the desk's notes are kept under: its spellings, then on macOS each as macOS compares it
    (:func:`_folded`), so another case of a name already read finds the note."""
    plain = _spellings(rootdir)
    return list(dict.fromkeys((*plain, *_fold_keys(*plain))))


#: Begins a folded key. No absolute path does, so a note kept under one is never taken for that of a
#: path somebody typed.
_FOLD = "fold:"


def _fold_keys(*paths: str) -> list[str]:
    """The folded key of each path; none where a name is its bytes."""
    return [_FOLD + _folded(p) for p in paths] if sys.platform == "darwin" else []


#: macOS's ``_PC_CASE_SENSITIVE`` (``<sys/unistd.h>``), which Python's ``os.pathconf_names`` leaves out
_PC_CASE_SENSITIVE = 11


def _folded(path: str) -> str:
    """``path`` in one form for every way macOS lets it be typed: there ``Desk`` and ``desk`` name one
    folder (unless its volume is case-sensitive), and so do ``é`` as one character or as two, while
    ``realpath`` keeps what was typed (#138). Each name is folded by the rule of the volume that holds
    it; one that cannot be asked is taken for macOS's usual, which ignores case (two desks that share a
    note hold each other: stricter, never looser). Elsewhere a name is its bytes: ``path`` unchanged.

    Three limits. A folder first read under another case is not held when its path was last read by a
    version without folded notes (which, run after this one, can also ask for one more reset), or when
    a link in the path was moved in between to a volume with the other rule. And two spellings are one here as well: once ``Desk`` has been read as another folder (a
    link moved), ``desk`` follows it there, as a path typed one way always did, and no longer meets what
    the first folder latched after that."""
    if sys.platform != "darwin":
        return path
    here, out = Path(path).anchor, []
    for name in Path(path).parts[1:]:
        try:
            exact = os.pathconf(here, _PC_CASE_SENSITIVE) == 1
        except (OSError, ValueError):
            exact = False
        whole = unicodedata.normalize("NFD", name)
        out.append(unicodedata.normalize("NFC", whole if exact else whole.casefold()))
        here = os.path.join(here, name)
    return os.path.join(Path(path).anchor, *out)


def _as_written(root: Path) -> str:
    """``root`` made absolute as written. ``abspath`` collapses ``..`` lexically, so
    ``link/../desk`` would be kept under the ``desk`` beside the link, an unrelated folder,
    and the two desks would share a note (#99); a path with ``..`` is kept with its ``..``
    instead, so it stays its own spelling and still holds when a link in it is swapped."""
    if os.pardir in root.parts:
        return str(root.absolute())
    return os.path.abspath(root)


def _collapsed(rootdir: str | Path) -> str:
    """The key a path with ``..`` had before #99: its lexical ``abspath``."""
    return os.path.abspath(Path(rootdir).expanduser())


def _note_of(spelling: str, latch: Path) -> Path:
    return latch.with_name(f"path-{hashlib.sha256(os.fsencode(spelling)).hexdigest()[:32]}.at")


def _pending_of(note: Path) -> Path:
    """The marker beside a spelling's note while the collapsed key's note is still to be judged: a
    comparison failed when it was read, so it is read again until one succeeds (#138). Its name does
    not end in ``.at``, so it is never taken for a note."""
    return note.with_name(note.name + ".pending")


def _own_notes(rootdir: str | Path, latch: Path) -> list[Path]:
    """The note of the desk's path as written, and on macOS that of its folded key."""
    written = _spellings(rootdir)[0]
    return [_note_of(p, latch) for p in (written, *_fold_keys(written))]


def _path_notes(rootdir: str | Path, latch: Path) -> list[Path]:
    """The notes that name ``latch`` by the desk's path, one per key (:func:`_keys`).
    A note holds the latch's file name, then the spelling it is kept under (older notes: the
    name only), ended by :data:`_FRESH` when no earlier version can have written at its key, then, once a take-over
    redirected it (:func:`_redirect`), the name it held before."""
    return [_note_of(p, latch) for p in _keys(rootdir)]


#: Ends the spelling line of a note written where no note was (#120): no earlier version can have
#: written at that key, so it is not the note of a spelling with ``..`` that an earlier version kept
#: under its collapsed path (:func:`_collapsed`). A rewrite keeps the line as it was, so a key an
#: earlier version may have written stays unmarked. No path holds a NUL: an earlier version reads a
#: marked note as one that does not say its spelling, and rewrites it unmarked when it reads its path.
_FRESH = "\0"


def _note_spelling(note: Path, lines: Sequence[str]) -> str | None:
    """The spelling a note (read as ``lines``) says it is kept under, when its file name agrees; else ``None``."""
    spelling = lines[1].removesuffix(_FRESH) if len(lines) > 1 else ""
    return spelling if spelling and _note_of(spelling, note) == note else None


def _fresh(note: Path, lines: Sequence[str]) -> bool:
    """Whether a note (read as ``lines``) was written where no note was (:data:`_FRESH`)."""
    return len(lines) > 1 and lines[1].endswith(_FRESH) and _note_spelling(note, lines) is not None


_LATCH_NAME = re.compile(r"\d+-\d+\.json")


#: How long a path other than the desk's own is given to answer: one on a network volume whose server is
#: gone can block for minutes, or for ever.
PATH_ANSWER_S = 2.0


def _in_time(look: Callable[..., Any], *args: Any) -> Any:
    """``look(*args)``, or :class:`TimeoutError` (an ``OSError``) when it has not answered within
    :data:`PATH_ANSWER_S`; an ``OSError`` too when this process may start no more threads. A system call cannot be interrupted, so it is made in a daemon thread that is left
    behind when it hangs: it ends with its call, or with the process."""
    answer: list[tuple[bool, Any]] = []

    def run() -> None:
        try:
            answer.append((True, look(*args)))
        except Exception as error:  # raised again below, in the caller's thread
            answer.append((False, error))

    thread = threading.Thread(target=run, daemon=True, name="equerry-path-look")
    try:
        thread.start()
    except RuntimeError as error:
        raise OSError(f"no thread to look in: {error}") from None
    thread.join(PATH_ANSWER_S)
    if not answer:
        raise TimeoutError(f"no answer within {PATH_ANSWER_S} s")
    done, value = answer[0]
    if not done:
        raise value
    return value


def _reach(path: str, rootdir: str | Path) -> bool | None:
    """Whether ``path`` is the folder at ``rootdir`` now, or ``None`` when it cannot be told (an error
    other than "it does not exist": a symlink loop, a permission refused, a network volume that does not answer). A
    ``path`` that does not exist is not it (the folder at ``rootdir`` does, so it is somewhere else:
    #120's case). ``rootdir`` is looked at first, on its own, so its own disappearance is never read as
    ``path``'s (#138)."""
    root = Path(rootdir).expanduser()
    try:
        os.stat(root)
    except (OSError, ValueError):
        return None
    try:
        return _in_time(os.path.samefile, path, root)
    except (FileNotFoundError, NotADirectoryError):
        return False if os.path.isdir(root) else None  # rootdir gone in between: not path's doing
    except (OSError, ValueError):
        return None


def _reaches(path: str, rootdir: str | Path) -> bool:
    """Whether ``path`` is the folder at ``rootdir`` now; ``True`` when it cannot be told otherwise
    (fail closed: a marked note at the collapsed key is then this desk's own and holds it)."""
    return _reach(path, rootdir) is not False


def _latch_sources(rootdir: str | Path, *, uncertain: set[Path] | None = None) -> list[Path]:
    """The latches that hold the desk at ``rootdir``: the one of the folder that is there, and
    those of earlier folders at its path. A dangling link counts: it is damage, and so does a
    note that cannot be read or does not name a latch (it is returned itself, and reading it
    as a latch fails closed).

    A latch that holds only because a path could not be compared (:func:`_reach` is ``None``) is
    added to ``uncertain`` when it is given: it holds this read, and is never copied into this
    desk's own latch, so a passing error leaves no lasting stricter latch (#138)."""
    mine = gate_latch_path(rootdir)
    found = [mine]
    unsure: list[Path] = []  # found only through a note held because a comparison failed
    notes = _path_notes(rootdir, mine)
    skip_marked: list[Path] = []  # the collapsed key's notes, skipped when this version wrote them fresh (#120)
    collapsed = [_collapsed(rootdir), *_fold_keys(_collapsed(rootdir))]
    legacy = [n for own, n in zip(_own_notes(rootdir, mine), (_note_of(p, mine) for p in collapsed))
              if n not in notes and (not os.path.lexists(own) or os.path.lexists(_pending_of(own)))]
    if legacy:
        # a spelling with ``..`` not read since #99 changed its key: its note may still be under
        # the collapsed key, so read that too until it has a note of its own (as typed, or folded:
        # each key by its own note, #138). An unmarked note there
        # cannot be told from the own note of a folder now at the collapsed path, so it holds either
        # way (an extra hold on the spelling's first read, never a looser gate); a marked one
        # (:data:`_FRESH`) is that folder's own and is skipped (#120), unless the collapsed path reaches
        # this same folder now: the note is then this desk's own, written under its plain spelling
        # before a link in it was swapped, and holds it (#133)
        notes += legacy
        skip_marked = legacy
    for note in notes:
        try:
            lines = note.read_text(encoding="utf-8").split("\n")
        except FileNotFoundError:
            if note.is_symlink():  # a dangling link: damage
                found.append(note)
            continue
        except (OSError, ValueError):  # unreadable, a directory, not UTF-8: damage
            found.append(note)
            continue
        name = lines[0].strip()
        if not _LATCH_NAME.fullmatch(name):
            found.append(note)
            continue
        into = found
        if note in skip_marked and _fresh(note, lines):
            reach = _reach(_collapsed(rootdir), rootdir)
            if reach is False:
                continue
            if reach is None:
                into = unsure
        named = mine.with_name(name)
        into.append(named)
        before = lines[2].strip() if len(lines) > 2 else ""
        if before and named != mine and not (named.exists() or named.is_symlink()):
            # a redirected note whose latch was reset while the path now holds another folder
            # (a link retargeted since): the latch it named before still holds here
            into.append(mine.with_name(before) if _LATCH_NAME.fullmatch(before) else note)
    if uncertain is not None:
        uncertain.update(p for p in unsure if p not in found)
    return [p for p in dict.fromkeys([*found, *unsure]) if p.exists() or p.is_symlink()]



def loosest(table: Table, *, floor: Table | None = None,
            layers: Iterable[tuple[str, Mapping[str, Any]]] = ()) -> dict[str, str]:
    """For each class, the loosest setting a verdict can reach: its default or any saved
    rule, never below ``floor``'s own loosest, then narrowed by ``layers``. Comparing two
    of these says whether a gate is looser than another for some class."""
    def reach(t: Table, cls: str) -> int:
        return min([_rank(t.classes[cls])] + [_rank(r["setting"]) for r in t.rules if r["class"] == cls])

    out = {}
    for cls in table.classes:
        rank = reach(table, cls)
        if floor is not None and cls in floor.classes:
            rank = max(rank, reach(floor, cls))
        out[cls] = narrow(cls, SETTINGS[rank], "", list(layers))[0]
    return out


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [k for k, _ in pairs]
    if len(keys) != len(set(keys)):
        raise GateError(f"{GATE_FILE}: a key appears twice")  # last-wins would silently drop a narrowing
    return dict(pairs)


def _read_small(path: Path, what: str, *, limit: int | None = None) -> bytes:
    """A regular file's bytes, read no further than the cap: a FIFO or a device never hangs a verb."""
    limit = MAX_GATE_BYTES if limit is None else limit
    try:
        if not stat.S_ISREG(path.stat().st_mode):
            raise GateError(f"{GATE_FILE}: {what} is not a regular file")
        with path.open("rb") as f:
            data = f.read(limit + 1)
    except OSError as exc:
        raise GateError(f"{GATE_FILE}: {what} cannot be read ({type(exc).__name__})") from None
    if len(data) > limit:
        raise GateError(f"{GATE_FILE}: {what} is larger than {limit} bytes")
    return data


def _text(data: bytes, what: str) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise GateError(f"{GATE_FILE}: {what} is not UTF-8 text") from None


def desk_gate(rootdir: str | Path) -> Gate | None:
    """The gate the desk at ``rootdir`` names in its ``gate.json``, or ``None`` when it has
    none and never had one (see :data:`GATE_LATCH`, which a successful read writes).

    ``table`` is ``default`` (the shipped table) or a path, relative to the desk folder
    unless absolute (keep it relative on a synced desk); ``layers`` maps a layer's name to
    its ``{class: setting}`` narrowing, applied in the file's order. Its verdicts are never
    looser than the shipped table's (the gate's ``floor``): a file in the synced folder can
    only tighten. Each machine latches, outside the synced folder
    (:func:`gate_latch_path`), the loosest setting each class can reach: a later gate that
    is looser for any class is refused until someone removes that latch (and its sibling) by hand; an equal
    or stricter one is accepted. The latch also keeps every desk table it accepted, and
    each stays a floor: dropping a saved rule or a classification never loosens a verdict. The gate's
    layers are kept the same way (``Gate.held_layers``): a layer's narrowing is not forgotten when a later
    gate drops it and moves the action to another class. Anything that cannot be read, validated or latched raises
    :class:`GateError`, naming the fault, never the files' text: a broken or replaced gate
    never lets items through.
    """
    root = Path(rootdir).expanduser()
    path, latch = root / GATE_FILE, root / GATE_LATCH
    if not path.is_symlink() and not path.exists():  # a dangling link is a broken gate, not none
        held_by = [name for name, there in ((GATE_LATCH, latch.exists()), ("this machine's latch", _latched(root)))
                   if there]
        if held_by:
            raise GateError(f"{GATE_FILE} is missing, but this desk has had a gate ({' and '.join(held_by)})")
        return None
    raw = _read_small(path, "the file")
    try:
        data = json.loads(_text(raw, "the file"), object_pairs_hook=_no_duplicates)
    except GateError:
        raise
    except (ValueError, RecursionError):
        raise GateError(f"{GATE_FILE}: not JSON, or nested too deep") from None
    if not isinstance(data, dict):
        raise GateError(f"{GATE_FILE}: a JSON object with table and layers")
    if set(data) - _GATE_KEYS:
        raise GateError(f"{GATE_FILE}: unknown keys (only table, layers, writer, forge_targets, egress_targets and teams)")
    writer = data.get("writer")
    if writer is not None and (not isinstance(writer, str) or not writer or machine_id(writer) != writer):
        raise GateError(f"{GATE_FILE}: writer is a machine id ([a-z0-9-]+), as equerry.events.machine_id gives it")
    facts = _facts_of(data)
    table, table_entry = _gate_table(root, data.get("table", "default"))
    layers = data.get("layers", {})
    if not isinstance(layers, dict) or not all(isinstance(v, dict) for v in layers.values()):
        raise GateError(f"{GATE_FILE}: layers maps a name to {{class: setting}}")
    checked = []
    for n, (name, mapping) in enumerate(layers.items(), 1):
        normal = {}
        for cls, value in mapping.items():
            try:
                _class_of(cls, "layer")
                normal[cls] = "off" if value is False else setting_of(value, where="layer")
            except ConsentError:
                raise GateError(f"{GATE_FILE}: layer {n} names an unknown class or setting") from None
        checked.append((str(name), normal))
    shipped = default_table()
    layer_entries = [{"name": name, "data": json.loads(_canonical(mapping))} for name, mapping in checked]
    teams, unreadable = _team_letters(root, data["teams"]) if "teams" in data else (None, {})
    letter_entries = [{"team": t, "data": dict(m)} for t, m in (teams or {}).items()]  # {} too: a team once read stays known
    latched, kept_layers, kept_letters = _latch(root, loosest(table, floor=shipped, layers=checked), table_entry,
                                                layer_entries, letter_entries)
    floors = [shipped] + [_latched_table(entry) for entry in latched]
    held = tuple((f"latched:{entry['name']}", entry["data"]) for entry in kept_layers)
    letters: dict[str, list[Mapping[str, Any]]] | None = None
    if teams is not None or kept_letters:  # a letter once latched keeps narrowing its team's items
        letters = {t: [] for t in teams or {}}
        for entry in kept_letters:
            letters.setdefault(entry["team"], []).append(entry["data"])
    return Gate(table=table, layers=tuple(checked), floor=tuple(floors), writer=writer, held_layers=held, facts=facts,
                floor_facts=False, letters=letters, unreadable=MappingProxyType(dict(sorted(unreadable.items()))))


def _frontmatter_of(text: str, what: str) -> dict[str, Any]:
    """A letter's YAML frontmatter (``---`` lines around it, ``...`` closing too), ``{}`` when it has none. An
    opening ``---`` never closed, frontmatter that is not a mapping, and a ``consent:`` line outside the
    frontmatter are errors: a letter whose narrowing the gate cannot see must not pass as one with none."""
    body = text.lstrip("\ufeff").lstrip()
    m = re.match(r"---[ \t]*\r?\n(?:(.*?)\r?\n)?(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)", body, re.S)
    if m is None:
        if body.startswith("---"):
            raise GateError(f"{GATE_FILE}: {what} has frontmatter that is never closed")
        if _CONSENT_LINE.search(body):
            raise GateError(f"{GATE_FILE}: {what} has a consent line outside its frontmatter (an example in the body counts)")
        return {}
    try:
        front = read_yaml(m.group(1) or "")
    except (ValueError, TypeError, RecursionError, yaml.YAMLError, ConsentError):
        raise GateError(f"{GATE_FILE}: {what} has frontmatter that cannot be read") from None
    if front is None:
        return {}
    if not isinstance(front, dict):
        raise GateError(f"{GATE_FILE}: {what} has frontmatter that is not a mapping")
    if _CONSENT_LINE.search(body[m.end():]):
        raise GateError(f"{GATE_FILE}: {what} has a consent line outside its frontmatter (an example in the body counts)")
    if _stray_consent(front, top=True):
        raise GateError(f"{GATE_FILE}: {what} has a consent key the gate does not read (only a top-level 'consent')")
    return front


#: A YAML-shaped ``consent:`` line (a map follows, inline or below): prose such as "Consent: ask first" is not one.
_CONSENT_LINE = re.compile(r"(?im)^[ \t]*[\"']?consent[ \t]*[\"']?[ \t]*:[ \t]*(?:\{|#|$)")


def _stray_consent(value: Any, *, top: bool = False) -> bool:
    """Whether a key spelled like ``consent`` (any case, spaces around it) sits anywhere but at the top level."""
    if isinstance(value, dict):
        return any((str(k).strip().lower() == "consent" and not (top and k == "consent"))
                   or _stray_consent(v) for k, v in value.items())
    if isinstance(value, list):
        return any(_stray_consent(v) for v in value)
    return False


def _team_letters(root: Path, ref: Any) -> tuple[dict[str, dict[str, str]], dict[str, str]]:
    """Each team's ``consent:`` narrowing (``{}`` for a letter with none), read from the YAML frontmatter of
    ``<teams>/<team>/engagement.md``, and the teams whose letter cannot be read or validated, each with the reason
    (their items are judged ``off``: one team's broken letter never stops the desk); ``ref`` is the teams folder, relative to the
    desk unless absolute, and one that cannot be listed is a :class:`GateError`. A folder with no
    ``engagement.md`` is not a team."""
    if not isinstance(ref, str) or not ref:
        raise GateError(f"{GATE_FILE}: teams is the path of the teams folder")
    folder = Path(ref).expanduser()
    folder = folder if folder.is_absolute() else root / folder
    try:
        children = sorted(folder.iterdir())
    except OSError as exc:
        raise GateError(f"{GATE_FILE}: its teams folder cannot be read ({type(exc).__name__})") from None
    letters: dict[str, dict[str, str]] = {}
    unreadable: dict[str, str] = {}
    for child in children:
        if not _TEAM_NAME.fullmatch(child.name):
            continue
        try:
            found = _letter_of(child)
        except GateError as exc:
            unreadable[child.name] = str(exc).removeprefix(f"{GATE_FILE}: ")
            continue
        if found is not None:
            letters[child.name] = found
    return letters, unreadable


def _letter_of(child: Path) -> dict[str, str] | None:
    """One team folder's ``consent:`` narrowing; ``None`` when it holds no letter; :class:`GateError` naming the
    team when the letter cannot be read or validated."""
    what = f"the letter of team {child.name}"
    letter = child / "engagement.md"
    try:
        if not child.is_dir() or not (letter.exists() or letter.is_symlink()):
            return None
    except OSError as exc:
        raise GateError(f"{GATE_FILE}: {what} cannot be read ({type(exc).__name__})") from None
    front = _frontmatter_of(_text(_read_small(letter, what), what), what)
    if "consent" in front and front["consent"] is None:  # "consent:" with its map not indented under it
        raise GateError(f"{GATE_FILE}: {what}: consent is empty (indent its map under it, or remove it)")
    consent = front.get("consent", {})
    if not isinstance(consent, dict):
        raise GateError(f"{GATE_FILE}: {what}: consent maps a class to a setting")
    normal = {}
    for cls, value in consent.items():
        try:
            _class_of(cls, "letter")
            normal[cls] = "off" if value is False else setting_of(value, where="letter")
        except ConsentError:
            raise GateError(f"{GATE_FILE}: {what} names an unknown class or setting") from None
    return normal


def _facts_of(data: Mapping[str, Any]) -> Any:
    """The gate's ``facts`` seam from ``gate.json``'s ``forge_targets`` and ``egress_targets`` (each
    ``{action: argument}``), or ``None`` (the default: no facts are resolved). The forge is asked about the
    repository in that argument only (:func:`equerry.facts.forge_facts`), and the publication check about all
    the action's arguments for that repository (:func:`equerry.facts.egress_facts`)."""
    from equerry.facts import DFLT_DESK_CACHE_S, all_facts, egress_facts, forge_facts

    targets = {key: _targets_of(data[key], key) for key in ("forge_targets", "egress_targets") if data.get(key) is not None}
    forge, egress = targets.get("forge_targets", {}), targets.get("egress_targets", {})
    if any(forge[action] != egress[action] for action in forge.keys() & egress.keys()):
        raise GateError(f"{GATE_FILE}: forge_targets and egress_targets name different arguments for one action; "
                        "its facts are about one repository")
    make = {"forge_targets": forge_facts, "egress_targets": egress_facts}
    return all_facts(*(make[key](targets=of, cache_s=DFLT_DESK_CACHE_S) for key, of in targets.items())) if targets else None


def _targets_of(targets: Any, key: str) -> dict[str, str]:
    """``targets`` when it maps action names, in the table's own form, to argument names."""
    ok = isinstance(targets, dict) and targets and all(
        isinstance(a, str) and isinstance(v, str) and re.fullmatch(r"[a-z][a-z0-9_]*", a) and re.fullmatch(r"[a-z][a-z0-9_]*", v)
        for a, v in targets.items())
    if not ok:
        raise GateError(f"{GATE_FILE}: {key} maps an action to the name of the argument holding its repository")
    return targets


_RESET = ("to start again, remove this machine's latch (equerry.consent.gate_latch_path(<desk folder>) names it) "
          "and the .more.json file beside it")


def _from_home(path: Path) -> str:
    """``path`` with the home folder written ``~``."""
    try:
        return str(Path("~") / path.relative_to(Path.home()))
    except ValueError:
        return str(path)


def _valid_layers(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(e, dict) and isinstance(e.get("name"), str) and isinstance(e.get("data"), dict)
        and all(c in action_classes() and v in SETTINGS for c, v in e["data"].items()) for e in value)


def _valid_letters(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(e, dict) and isinstance(e.get("team"), str) and _TEAM_NAME.fullmatch(e["team"])
        and isinstance(e.get("data"), dict)
        and all(c in action_classes() and v in SETTINGS for c, v in e["data"].items()) for e in value)


def _more_path(latch: Path) -> Path:
    """The latch's sibling file, which holds what equerry versions older than an addition would drop (#101)."""
    return latch.with_name(f"{latch.name.removesuffix('.json')}.more.json")


def _read_json(path: Path, reset: str) -> Any:
    try:
        return json.loads(_text(_read_small(path, "this machine's latch", limit=MAX_LATCH_BYTES), "this machine's latch"))
    except GateError as exc:
        raise GateError(f"{exc}; {reset}") from None
    except (ValueError, RecursionError):
        raise GateError(f"{GATE_FILE}: this machine's latch is unreadable; {reset}") from None


def _held_latch(path: Path) -> dict[str, Any]:
    """This machine's latch, checked whole: ``{"loosest": {class: setting}, "tables":
    [{"sha256": text, "data": {...}, ...}]}``. Anything else (empty, not UTF-8, not JSON, a
    directory, a dangling link, an unknown setting, a malformed entry, a key this version does not know) is a
    :class:`GateError` that says how to start again: it never fails open. ``layers`` (optional, as older latches have
    none) is ``[{"name": text, "data": {class: setting}}]``; ``letters`` (optional too) is
    ``[{"team": text, "data": {class: setting}}]``. Both are also read from the latch's sibling file
    (:func:`_more_path`), when there is one, and joined to the latch's own: an older equerry that rewrote the latch
    without them leaves them there."""
    # it may be an earlier folder's latch or a note; named from ~, so the message carries no user name
    reset = f"{_RESET}, or the damaged file itself: {_from_home(path)}"
    held = _read_json(path, reset)
    if not isinstance(held, dict) or set(held) - _LATCH_KEYS:
        raise GateError(f"{GATE_FILE}: this machine's latch is unreadable (or written by a newer equerry); {reset}")
    loose, tables = held.get("loosest"), held.get("tables", [])
    layers, letters = held.get("layers", []), held.get("letters", [])
    if not (_valid_letters(letters) and _valid_layers(layers)
            and isinstance(loose, dict) and all(isinstance(c, str) and v in SETTINGS for c, v in loose.items())
            and isinstance(tables, list)
            and all(isinstance(t, dict) and isinstance(t.get("sha256"), str) and isinstance(t.get("data"), dict)
                    for t in tables)):
        raise GateError(f"{GATE_FILE}: this machine's latch is unreadable; {reset}")
    more = _more_path(path)
    if _LATCH_NAME.fullmatch(path.name) and (more.exists() or more.is_symlink()):
        reset_more = f"{_RESET}, or the damaged file itself: {_from_home(more)}"
        extra = _read_json(more, reset_more)
        if not (isinstance(extra, dict) and not set(extra) - _MORE_KEYS
                and _valid_layers(extra.get("layers", [])) and _valid_letters(extra.get("letters", []))):
            raise GateError(f"{GATE_FILE}: this machine's latch is unreadable (or written by a newer equerry); "
                            f"{reset_more}")
        seen = {(e["name"], _canonical(e["data"])) for e in layers}
        layers = layers + [e for e in extra.get("layers", []) if (e["name"], _canonical(e["data"])) not in seen]
        letters = _per_team([*letters, *extra.get("letters", [])])
    return {**held, "layers": layers, "letters": letters}


def _latched_table(entry: Any) -> Table:
    """A table kept in this machine's latch, as a floor citing ``latched:<its file>``."""
    try:
        if not isinstance(entry, dict) or not isinstance(entry.get("data"), dict):
            raise ValueError("not a latched table")
        return _parse_latched(_canonical(entry["data"]), str(entry.get("source", "")))
    except (ConsentError, ValueError, TypeError, RecursionError):
        raise GateError(f"{GATE_FILE}: this machine's latch holds a table that cannot be read; {_RESET}") from None


@lru_cache(maxsize=64)
def _parse_latched(canonical: str, source: str) -> Table:
    return table_from(json.loads(canonical), source=f"latched:{source}", base=default_table(), latched=True)


def _canonical(data: Any) -> str:
    """A parsed table as one JSON text: comments, key order and layout do not count."""
    def plain(value: Any) -> Any:
        if isinstance(value, (set, frozenset)):
            return sorted(map(str, value))
        return str(value)

    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=plain)


def _latch_entry(data: Mapping[str, Any], source: str) -> dict[str, Any]:
    canonical = _canonical(data)
    return {"sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest(), "source": source,
            "data": json.loads(canonical)}


def _latched(root: Path) -> bool:
    try:
        mine = gate_latch_path(root)
    except OSError:
        return False
    try:
        held = bool(_latch_sources(root))
    except OSError:  # an earlier latch that cannot be looked at: held, if ours is there
        held = mine.exists() or mine.is_symlink()
    if held:
        # gather it under this folder's name, so that removing gate_latch_path(root) resets
        # it; best effort: a state folder that cannot be written still holds the desk
        try:
            with file_lock(mine):
                _take_over(root, mine)
        except (OSError, ValueError, GateError):
            pass
    return held


def _together(held: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Several latches as one: the strictest setting of each class, every table, layer and letter."""
    loose: dict[str, str] = {}
    letters: dict[tuple[str, str], Any] = {}  # merged per team below
    tables: dict[str, Any] = {}
    layers: dict[tuple[str, str], Any] = {}
    for one in held:
        for cls, setting in one["loosest"].items():
            if cls not in loose or _rank(setting) > _rank(loose[cls]):
                loose[cls] = setting
        for table in one.get("tables", []):
            tables.setdefault(table["sha256"], table)
        for layer in one.get("layers", []):
            layers.setdefault((layer["name"], _canonical(layer["data"])), layer)
        for letter in one.get("letters", []):
            letters.setdefault((letter["team"], _canonical(letter["data"])), letter)
    return {"loosest": loose, "tables": list(tables.values()), "layers": list(layers.values()),
            "letters": _per_team(letters.values())}


def _per_team(entries: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Letter entries as one per team, each class at the strictest setting any of them gives: applying that one
    narrows exactly as applying them all would, and the latch grows with teams, not with a letter's versions."""
    teams: dict[str, dict[str, str]] = {}
    for entry in entries:
        held = teams.setdefault(entry["team"], {})
        for cls, setting in entry["data"].items():
            held[cls] = stricter(held.get(cls, setting), setting)
    return [{"team": t, "data": dict(sorted(d.items()))} for t, d in sorted(teams.items())]


def _replace(path: Path, text: str) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _write_latch(mine: Path, loose: Mapping[str, str], tables: list[Any], layers: list[Any],
                 letters: Sequence[Any]) -> None:
    """Write the latch and its sibling file (:func:`_more_path`), each only when its text changes. The sibling
    goes first: a write stopped between the two leaves the old latch and a sibling holding as much or more."""
    text = _latch_text(loose, tables, layers, letters)
    more = json.dumps({"layers": list(layers), "letters": list(letters)}, sort_keys=True, ensure_ascii=False) + "\n"
    for path, new in ((_more_path(mine), more), (mine, text)):
        try:
            same = stat.S_ISREG(path.lstat().st_mode) and path.read_text(encoding="utf-8") == new
        except (OSError, ValueError):
            same = False
        if not same:
            _replace(path, new)


def _latch_text(loose: Mapping[str, str], tables: list[Any], layers: list[Any], letters: Sequence[Any] = ()) -> str:
    text = json.dumps({"loosest": dict(sorted(loose.items())), "tables": tables, "layers": layers,
                       "letters": list(letters)}, sort_keys=True, ensure_ascii=False) + "\n"
    if len(text.encode("utf-8")) > MAX_LATCH_BYTES:
        raise GateError(f"{GATE_FILE}: this machine's latch is full ({len(tables)} tables, {len(layers)} layers, "
                        f"{len(letters)} letters); {_RESET}")
    return text


def _take_over(root: Path, mine: Path) -> dict[str, Any] | None:
    """What holds the desk, gathered into ``mine`` and noted under its path; ``None`` when
    nothing does. Call it holding the lock of ``mine``."""
    uncertain: set[Path] = set()
    sources = _latch_sources(root, uncertain=uncertain)
    if not sources:
        return None
    held = _together([_held_latch(path) for path in sources])
    certain = [p for p in sources if p not in uncertain]
    # what certainly holds the desk is copied into ``mine``; a latch held only through a failed
    # comparison holds this read (``held``) and is never copied (#138): ``held["certain"]``
    lasting = held if len(certain) == len(sources) else (
        _together([_held_latch(path) for path in certain]) if certain else None)
    if certain and certain != [mine]:
        _write_latch(mine, lasting["loosest"], lasting["tables"], lasting["layers"], lasting["letters"])
        _redirect(root, mine, {p.name for p in certain if p != mine})
    # the collapsed key's note is read only while this spelling has no note of its own: while a
    # comparison fails, a marker beside the spelling's notes keeps it read until it is judged (#138).
    # The marker is made before the note and removed after it, so no note stands without it.
    pending = [_pending_of(note) for note in _own_notes(root, mine)]
    if uncertain:
        with _notes_lock(mine.parent):
            for marker in pending:
                marker.touch()
    _note(root, mine)
    if not uncertain:
        with _notes_lock(mine.parent):
            for marker in pending:
                marker.unlink(missing_ok=True)
    return dict(held, certain=lasting, all_certain=lasting is held)


def _notes_lock(gates: Path) -> Any:
    """The lock every read-check-replace of the path notes in ``gates`` holds, so two folders
    taking over one earlier latch never both rewrite a shared note from a stale read (#99).
    It is taken inside a latch's own lock, never around one."""
    return file_lock(gates / "notes")


def _note(root: Path, mine: Path) -> None:
    """Name ``mine`` in the note of each spelling of ``root``'s path. A note written where none was is
    marked (:data:`_FRESH`); a rewritten one keeps its mark or its lack of one, so a key that an
    earlier version may have written (for a spelling with ``..``, under its collapsed path) never
    becomes one :func:`_latch_sources` skips."""
    with _notes_lock(mine.parent):
        for spelling in _keys(root):
            note = _note_of(spelling, mine)
            lines = note.read_text(encoding="utf-8").split("\n") if note.exists() else None
            if lines is not None and lines[0].strip() == mine.name and _note_spelling(note, lines) == spelling:
                continue  # names this latch under this spelling already
            # lexists, not exists: anything at the key (a link that dangles by now) may be an earlier version's
            fresh = not os.path.lexists(note) or (lines is not None and _fresh(note, lines))
            _replace(note, f"{mine.name}\n{spelling}{_FRESH if fresh else ''}\n")


def _redirect(root: Path, mine: Path, taken: set[str]) -> None:
    """Point at ``mine`` every note that names a latch it just took over and whose spelling
    reaches this same folder now: so a spelling not used in this call (a link, the real path)
    no longer brings the earlier latch back once ``mine`` is removed (#88). A note kept under
    a path that is now another folder (a moved one, still held by its own latch) is left
    alone, and so is an older note that does not say its spelling (it holds the earlier latch
    once more after a reset, and is rewritten the next time its spelling is read). A redirected
    note keeps the name it held, which still holds its path if that path comes to hold another
    folder (a link retargeted) after ``mine`` is reset. Notes that can hold nothing again
    (:func:`_inert`) are removed on the way. Every note is read and replaced under
    :func:`_notes_lock`."""
    with _notes_lock(mine.parent):
        for note in sorted(mine.parent.glob("path-*.at")):
            try:
                lines = note.read_text(encoding="utf-8").split("\n")
            except (OSError, ValueError):
                continue
            name, spelling = lines[0].strip(), _note_spelling(note, lines)
            if name not in taken:
                if _inert(note, lines, spelling):
                    try:
                        note.unlink(missing_ok=True)
                    except OSError:
                        pass  # pruning is housekeeping: it never stops a take-over
                continue
            try:
                same = spelling is not None and _in_time(os.path.samefile, spelling.removeprefix(_FOLD), root)
            except OSError:
                same = False
            if same:
                _replace(note, f"{mine.name}\n{lines[1]}\n{name}\n")  # its spelling line, mark and all


def _inert(note: Path, lines: Sequence[str], spelling: str | None) -> bool:
    """Whether a note can never hold anything again: every latch it names (its own, and the one
    it held before a redirect) is gone, and nothing is at its path. A note that is damage, or
    that does not say its spelling, is kept: :func:`_latch_sources` reads either as a hold; and so is
    one whose path does not answer."""
    if spelling is None:
        return False
    names = [lines[0].strip()] + ([lines[2].strip()] if len(lines) > 2 and lines[2].strip() else [])
    if not all(_LATCH_NAME.fullmatch(n) for n in names):
        return False
    if any(note.with_name(n).exists() or note.with_name(n).is_symlink() for n in names):
        return False
    try:  # last: the only look that leaves this folder
        return not _in_time(os.path.lexists, spelling.removeprefix(_FOLD))
    except OSError:  # no answer: something may be there
        return False


def _latch(root: Path, settings: Mapping[str, str], entry: Mapping[str, Any] | None,
           layer_entries: Sequence[Mapping[str, Any]] = (), letter_entries: Sequence[Mapping[str, Any]] = ()
           ) -> tuple[list[Any], list[Any], list[Any]]:
    """Hold this machine to the strictest gate it has read for the desk: an equal or
    stricter gate is accepted (and latched), a looser one for any class is refused. Every
    desk table accepted here is kept (parsed, once per content: comments and layout do not
    count) and returned: each stays a floor, so a tightening finer than a class (a saved
    rule, a classification) is never forgotten by dropping it. The gate's narrowing layers are kept the same way
    and returned beside the tables (a layer's tightening is otherwise held only per class), and so are the
    teams' letters (each keeps narrowing its team's items when a later gate or letter drops it). Then mark the desk gated
    (:data:`GATE_LATCH`). The read and the replace hold a lock beside the latch."""
    tables = [dict(entry)] if entry else []
    layers = [dict(e) for e in layer_entries]
    letters = [dict(e) for e in letter_entries]
    try:
        mine = gate_latch_path(root)
        mine.parent.mkdir(parents=True, exist_ok=True)
        with file_lock(mine):
            held = _take_over(root, mine)
            if held is None:
                letters = _per_team(letters)
                _write_latch(mine, settings, tables, layers, letters)
                _note(root, mine)
            else:
                before = held["loosest"]
                looser = [c for c, v in before.items() if _rank(settings.get(c, "allowed")) < _rank(v)]
                if looser:
                    raise GateError(f"{GATE_FILE}: the gate is looser than the one this machine latched "
                                    f"({len(looser)} classes); to accept it, remove this machine's latch "
                                    "(equerry.consent.gate_latch_path(<desk folder>) names it) and the .more.json file "
                                    "beside it")
                def joined(h: Mapping[str, Any] | None) -> tuple[list[Any], list[Any], list[Any]]:
                    kept_tables = h["tables"] if h else []
                    known = {t["sha256"] for t in kept_tables}
                    kept_layers = h["layers"] if h else []
                    seen = {(e["name"], _canonical(e["data"])) for e in kept_layers}
                    return (kept_tables + [t for t in tables if t["sha256"] not in known],
                            kept_layers + [e for e in layers if (e["name"], _canonical(e["data"])) not in seen],
                            _per_team([*(h["letters"] if h else []), *letters]))

                # this read is held by everything; the latch keeps only what certainly holds (#138)
                lasting = None if held["all_certain"] else joined(held["certain"])  # before tables etc. change
                tables, layers, letters = joined(held)
                lasting = lasting or (tables, layers, letters)
                _write_latch(mine, settings, *lasting)  # writes only what is stricter or new
        latch = root / GATE_LATCH
        if not latch.exists():
            latch.write_text("This desk routes with gate.json; remove both files to drop the gate.\n", encoding="utf-8")
    except GateError:
        raise
    except (OSError, ValueError) as exc:
        raise GateError(f"{GATE_FILE}: the gate cannot be latched ({type(exc).__name__})") from None
    return tables, layers, letters


def _gate_table(root: Path, ref: Any) -> tuple[Table, dict[str, Any] | None]:
    """The table ``gate.json`` names, and its latch entry (``None`` for the shipped table)."""
    if not isinstance(ref, str) or not ref:
        raise GateError(f"{GATE_FILE}: table is 'default' or a path")
    if ref == "default":
        return default_table(), None
    try:
        path = Path(ref).expanduser()
        path = path if path.is_absolute() else root / path
        raw = _read_small(path, "its table")
        data = read_yaml(_text(raw, "its table"))
        return table_from(data, source=path.name, base=default_table()), _latch_entry(data, path.name)
    except GateError:
        raise
    except ConsentError:
        raise GateError(f"{GATE_FILE}: its table is invalid") from None
    except (ValueError, TypeError, RuntimeError, RecursionError, yaml.YAMLError) as exc:  # TypeError: a key that is not text
        raise GateError(f"{GATE_FILE}: its table cannot be read ({type(exc).__name__})") from None
