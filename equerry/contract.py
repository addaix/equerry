"""The desk contract: one schema file, and validation against its definitions.

``equerry/schemas/equerry.schema.json`` is the single source of the contract. Every
definition the organisation layer exchanges (``Item``, ``Event``, ``VerbInvocation``,
``Actor``, ``DeskSnapshot`` and their parts) is under its ``$defs``, with local
references only, so a generator on any side reads it without a bundler.
:mod:`equerry.types` and the TypeScript package's Zod module are generated from it;
nothing restates it by hand.

Writers validate what they write; readers of the event log do not validate it (they
skip types and fields they do not know), so a newer writer never breaks an older reader.

>>> 'Item' in kinds() and 'Event' in kinds()
True
>>> is_valid({'id': 'x'}, 'Item')
False
>>> errors({'specversion': '1.0'}, 'Event')[0]
"$: 'id' is a required property"
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from functools import cache
from importlib.resources import files
from typing import Any

from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError, best_match

SCHEMA_RESOURCE = "schemas/equerry.schema.json"


@cache
def schema() -> dict[str, Any]:
    """The contract as a dict, read once from the package data."""
    text = files("equerry").joinpath(SCHEMA_RESOURCE).read_text(encoding="utf-8")
    return json.loads(text)


def kinds() -> tuple[str, ...]:
    """The names of the definitions a document can be validated against."""
    return tuple(sorted(schema()["$defs"]))


@cache
def validator(kind: str) -> Draft202012Validator:
    """A validator for one definition of the contract, e.g. ``validator('Item')``."""
    defs = schema()["$defs"]
    if kind not in defs:
        raise KeyError(f"no definition {kind!r} in the contract; one of: {', '.join(kinds())}")
    return Draft202012Validator(
        {"$schema": schema()["$schema"], "$ref": f"#/$defs/{kind}", "$defs": defs},
        format_checker=Draft202012Validator.FORMAT_CHECKER,  # date-time needs rfc3339-validator
    )


def _where(error: ValidationError) -> str:
    return "$" + "".join(f"[{p!r}]" if isinstance(p, int) else f".{p}" for p in error.absolute_path)


def _deepest(error: ValidationError) -> ValidationError:
    """The error inside a failed ``oneOf``/``anyOf`` that says what is wrong (the branch
    that came closest), rather than "not valid under any of the given schemas"."""
    while error.context:
        branches: dict[str, Any] = {}
        for sub in error.context:
            branches.setdefault(sub.relative_schema_path[0], []).append(sub)
        # A branch refused on a discriminator (a const, e.g. an event's type) or on the
        # document's own type (null versus object) is the wrong branch, not the closest
        # one; among the rest, the fewest errors wins.
        def wrong(e):
            return e.validator == "const" or (e.validator == "type" and not e.relative_path)

        right = [b for b in branches.values() if not any(wrong(e) for e in b)]
        error = best_match(min(right or branches.values(), key=len))
    return error


def _message(error: ValidationError) -> str:
    """What a failure says, without the value that failed (a pasted secret must not come back in an error).

    Names the rule and what the schema expects. ``required`` and ``additionalProperties`` keep jsonschema's
    words: they quote property names, not values.
    """
    rule, expected = error.validator, error.validator_value
    if rule in ("required", "additionalProperties"):
        return error.message
    if rule == "type":
        return f"is not of type {expected!r}"
    if rule == "enum":
        return f"is not one of {expected!r}"
    if rule == "const":
        return f"must be {expected!r}"
    if rule == "pattern":
        return f"does not match {expected!r}"
    if rule == "format":
        return f"is not a valid {expected}"
    if rule == "uniqueItems":
        return "has the same item twice"
    if rule == "minLength":
        return "is empty" if expected == 1 else f"is shorter than {expected} characters"
    if rule == "minItems":
        return "is empty" if expected == 1 else f"has fewer than {expected} items"
    return f"fails the {rule} rule ({expected!r})"


def errors(doc: Any, kind: str) -> list[str]:
    """Every way ``doc`` breaks the ``kind`` definition, as ``'<path>: <message>'`` lines."""
    found = (_deepest(e) for e in validator(kind).iter_errors(doc))
    return [f"{_where(e)}: {_message(e)}" for e in sorted(found, key=lambda e: list(e.absolute_path))]


def is_valid(doc: Any, kind: str) -> bool:
    """Whether ``doc`` is a valid ``kind``."""
    return validator(kind).is_valid(doc)


def validate(doc: Mapping[str, Any], kind: str) -> Mapping[str, Any]:
    """Return ``doc`` if it is a valid ``kind``; raise the most relevant error otherwise.

    The error is :class:`jsonschema.exceptions.ValidationError`, whose message names the
    failing path.
    """
    error = best_match(validator(kind).iter_errors(doc))
    if error is not None:
        error = _deepest(error)
        # No cause and no instance: jsonschema's own text and its "On instance" dump print the value.
        raise ValidationError(f"{kind} invalid at {_where(error)}: {_message(error)}") from None
    return doc
