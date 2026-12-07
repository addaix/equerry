"""The command line parses a tool's object argument as JSON (#72)."""

import json

import pytest

from equerry.__main__ import main


def _run(capsys, *argv):
    code = main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_submit_takes_its_item_as_json(tmp_path, capsys):
    code, out, err = _run(capsys, "submit", json.dumps({"title": "t", "ask": "a", "why_now": "w", "raised_by": "session:s", "dedupe_key": "k"}), "--rootdir", str(tmp_path))
    assert code == 0, err
    assert json.loads(out)["created"] is True


def test_record_takes_its_invocation_as_json(tmp_path, capsys):
    invocation = {"item": "itm-x", "verb": "accept", "revision": 1, "by": "principal", "surface": "terminal",
                  "idempotency_key": "cli-json-test-0001"}
    code, out, err = _run(capsys, "record", json.dumps(invocation), "--rootdir", str(tmp_path))
    assert code == 0, err
    assert json.loads(out)["created"] is True


@pytest.mark.parametrize("text", ["not json", "[1, 2]", '"a string"', '{"unclosed": '])
def test_text_that_is_not_a_json_object_is_a_usage_error(text, tmp_path, capsys):
    code, out, err = _run(capsys, "submit", text, "--rootdir", str(tmp_path))
    assert code == 2 and "JSON object" in err and "Traceback" not in err
    assert text not in err  # the text itself is never echoed
