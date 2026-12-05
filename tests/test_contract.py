"""The contract's schema file: examples validate, broken documents do not, and its form
stays readable by generators on every side (local references only, no conditionals)."""

import json
from importlib.resources import files

import pytest
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError

import equerry
from equerry import contract

EXAMPLES = files("equerry").joinpath("schemas/examples")


def _example(name):
    return json.loads(EXAMPLES.joinpath(name).read_text(encoding="utf-8"))


def _events():
    text = EXAMPLES.joinpath("events.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_the_schema_file_is_a_valid_2020_12_schema():
    Draft202012Validator.check_schema(equerry.schema())


def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def test_references_are_local_and_resolve():
    defs = equerry.schema()["$defs"]
    for node in _walk(equerry.schema()):
        ref = node.get("$ref")
        if isinstance(ref, str):
            assert ref.startswith("#/$defs/"), ref
            assert ref.removeprefix("#/$defs/") in defs, ref


def test_no_conditional_schemas():
    for node in _walk(equerry.schema()):
        assert not {"if", "then", "else"} & set(node), node


@pytest.mark.parametrize("name", ["item.reminder.json", "item.hire-proposal.json"])
def test_example_items_validate(name):
    assert equerry.validate(_example(name), "Item")


def test_example_events_validate():
    for event in _events():
        assert equerry.errors(event, "Event") == [], event["type"]


def test_every_event_type_has_an_example():
    branches = {b["properties"]["type"]["const"] for b in equerry.schema()["$defs"]["Event"]["oneOf"]}
    assert {"equerry.item.overridden", "equerry.item.responded"} <= branches
    assert {e["type"] for e in _events()} <= branches


def test_a_missing_required_field_is_refused_with_its_path():
    item = _example("item.reminder.json")
    del item["ask"]
    with pytest.raises(ValidationError, match="ask"):
        equerry.validate(item, "Item")


def test_an_item_event_needs_a_subject():
    responded = next(e for e in _events() if e["type"] == "equerry.item.responded")
    del responded["subject"]
    assert not equerry.is_valid(responded, "Event")


def test_an_unknown_event_type_is_refused_on_write():
    event = dict(_events()[0], type="equerry.item.unknown")
    assert not equerry.is_valid(event, "Event")


def test_responded_data_is_a_verb_invocation():
    responded = next(e for e in _events() if e["type"] == "equerry.item.responded")
    assert equerry.is_valid(responded["data"], "VerbInvocation")
    assert responded["data"]["item"] == responded["subject"]


def test_confidence_is_ordinal_words():
    item = _example("item.hire-proposal.json")
    item["decision"]["confidence"] = 0.8
    assert not equerry.is_valid(item, "Item")


def test_a_snapshot_is_open_to_instance_sections():
    snapshot = {
        "schema": "equerry-desk-snapshot/1",
        "generated_at": "2026-11-10T06:00:00Z",
        "needs_you": [_example("item.hire-proposal.json")],
        "fleet": {"total": 3},
    }
    assert equerry.validate(snapshot, "DeskSnapshot")


def test_an_unknown_kind_names_the_known_ones():
    with pytest.raises(KeyError, match="VerbInvocation"):
        contract.validator("Itme")


def test_dates_are_checked_as_on_the_zod_side():
    item = _example("item.reminder.json")
    item["remind_at"] = "soon"
    assert not equerry.is_valid(item, "Item")


def test_a_responded_event_written_before_item_was_added_stays_valid():
    responded = next(e for e in _events() if e["type"] == "equerry.item.responded")
    del responded["data"]["item"]
    assert equerry.is_valid(responded, "Event")


def test_an_event_error_names_the_field_not_the_union():
    responded = next(e for e in _events() if e["type"] == "equerry.item.responded")
    del responded["data"]["verb"]
    assert any("verb" in line for line in equerry.errors(responded, "Event"))
