"""The desk store: compare-and-set items, create-once responses, keys as file names."""

import pytest

from equerry.store import KeyConflict, WriteConflict, mk_desk


@pytest.fixture
def desk(tmp_path):
    return mk_desk(tmp_path / "desk")


def test_layout(desk):
    assert {p.name for p in desk.rootdir.iterdir()} >= {"items", "responses", "watermarks"}


def test_any_item_id_is_a_key(desk):
    for key in ["acme/widget#7", "itm-01ab", "a b/c?d"]:
        desk.items[key] = {"id": key}
    assert sorted(desk.items) == sorted(["acme/widget#7", "itm-01ab", "a b/c?d"])
    assert desk.items["acme/widget#7"] == {"id": "acme/widget#7"}


def test_put_if_match_writes_on_the_current_version(desk):
    v1 = desk.items.put("k", {"n": 1})
    v2 = desk.items.put("k", {"n": 2}, if_match=v1)
    assert v2 != v1
    assert desk.items.get_versioned("k") == ({"n": 2}, v2)


def test_put_on_a_moved_version_raises_and_writes_nothing(desk):
    v1 = desk.items.put("k", {"n": 1})
    desk.items.put("k", {"n": 2}, if_match=v1)
    with pytest.raises(WriteConflict) as caught:
        desk.items.put("k", {"n": 3}, if_match=v1)
    assert caught.value.expected == v1
    assert desk.items["k"] == {"n": 2}


def test_if_none_match_creates_only(desk):
    desk.items.put("k", {"n": 1}, if_none_match=True)
    with pytest.raises(WriteConflict):
        desk.items.put("k", {"n": 2}, if_none_match=True)


def test_if_match_star_needs_an_existing_record(desk):
    with pytest.raises(WriteConflict):
        desk.items.put("k", {"n": 1}, if_match="*")


def test_version_is_the_content_not_the_write(desk):
    v1 = desk.items.put("k", {"a": 1, "b": 2})
    v2 = desk.items.put("k", {"b": 2, "a": 1})
    assert v1 == v2


def test_responses_are_create_once(desk):
    assert desk.responses.add("key1", {"verb": "accept"}) is True
    assert desk.responses.add("key1", {"verb": "accept"}) is False
    with pytest.raises(KeyConflict):
        desk.responses["key1"] = {"verb": "ignore"}
    with pytest.raises(TypeError):
        del desk.responses["key1"]
    assert desk.responses["key1"] == {"verb": "accept"}


def test_lock_files_and_temp_files_are_not_keys(desk):
    desk.items["k"] = {}
    (desk.items.rootdir / ".k.json.tmp").write_text("{}")
    assert list(desk.items) == ["k"]


def test_missing_key(desk):
    with pytest.raises(KeyError):
        desk.items["nope"]
    with pytest.raises(KeyError):
        desk.items.get_versioned("nope")
    assert "nope" not in desk.items


def test_keys_differing_in_case_are_different_files(desk):
    desk.items["A"] = {"n": 1}
    desk.items["a"] = {"n": 2}
    assert desk.items["A"] == {"n": 1} and desk.items["a"] == {"n": 2}
    assert sorted(desk.items) == ["A", "a"]


def test_a_leading_dot_is_still_a_key(desk):
    desk.items[".x"] = {}
    assert list(desk.items) == [".x"]


def test_an_over_long_key_is_refused_clearly(desk):
    with pytest.raises(KeyError, match="too long"):
        desk.items["https://example.com/" + "a" * 300] = {}
