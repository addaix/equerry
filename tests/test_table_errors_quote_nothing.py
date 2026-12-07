"""A bad consent table's error names the field and the fault, never what the file holds there (#70)."""

import pytest

from equerry import tools
from equerry.consent import ConsentError, default_table, read_yaml, table_from

RULE = "rules: [{{id: r, class: reversible, match: {match}, setting: allowed}}]\n"
CASES = {
    "a bare name": RULE.format(match="ghp_SECRET123abc"),
    "a lone literal": RULE.format(match="\"'sk-SECRET1'\""),
    "trailing spaces": RULE.format(match="'x == \"sk-SECRET2  '"),
    "a list without commas": RULE.format(match="\"x in ['SECRET6' 'SECRET7']\""),
    "a list of names": RULE.format(match="\"x in [SECRET8]\""),
    "something left over": RULE.format(match="\"x == 'a' SECRET9\""),
    "ends too soon": RULE.format(match="\"x == 'a' and SECRETA ==\""),
    "a classify action": "classify: [{id: a, action: SECRET3, class: reversible}, {id: b, action: SECRET3, class: reversible}]\n",
    "an id used twice": "classify: [{id: SECRETB, action: x, class: reversible, when: \"owner == 'a'\"}, {id: SECRETB, action: y, class: reversible}]\n",
    "a yaml alias": "classes: {reversible: *SECRET5}\n",
    "a yaml scanner fault": "classes: {reversible: \"SECRETC\\q\"}\n",
    "an unquoted value in a when": "classify: [{id: a, action: x, class: reversible, when: \"repo == SECRETK\"}]\n",
    "an unquoted value in a widening match": "classes: {reversible: ask_first}\nrules: [{id: r, class: reversible, match: \"args.token == ghp_SECRET2\", setting: allowed}]\n",
    "an unquoted value in a tightening match": "rules: [{id: r, class: reversible, match: \"args.token == SECRETL\", setting: 'off'}]\n",
    "a token as a class key": "classes:\n  ghp_SECRET4: allowed\n",
    "a flow entry with no colon": "classes: {reversible: allowed, ghp_SECRET3}\n",
    "a duplicate set member": "own_orgs: {ghp_SECRET5, ghp_SECRET5}\n",
    "an int tag": "classify: [{id: !!int SECRET6, action: x, class: reversible}]\n",
    "a float tag": "classify: [{id: !!float SECRET7, action: x, class: reversible}]\n",
    "an impossible date": "rules: [{id: r, class: reversible, match: \"args.a == 'b'\", setting: 'off', revoked: 2026-02-30}]\n",
    "a long number in a condition": "rules: [{id: r, class: reversible, match: \"args.a == " + "9" * 5000 + "\", setting: 'off'}]\n",
    "a long hex id": "classify: [{id: 0x" + "f" * 5000 + ", action: x, class: reversible}]\n",
    "deep nesting": "facts: " + "[" * 5000 + "]" * 5000 + "\n",
    "a condition that is not text": "rules: [{id: r, class: reversible, match: {SECRETM: 1}, setting: 'off'}]\n",
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_the_error_quotes_nothing_from_the_file(name, tmp_path):
    path = tmp_path / "t.yaml"
    path.write_text("version: 1\n" + CASES[name])
    out = tools.consent_decide("open_pr", table=str(path))
    assert "error" in out, out
    assert "secret" not in out["error"].lower().replace("secret_or_account_change", ""), out["error"]


def test_the_error_still_says_where_and_why():
    with pytest.raises(ConsentError, match=r"rules\[0\]\.match: cannot be read as a condition \(.*==.*\)"):
        table_from(read_yaml("version: 1\n" + CASES["a bare name"]), source="t", base=default_table())
    with pytest.raises(ConsentError, match=r"classify\[1\]: comes after an unconditioned rule"):
        table_from(read_yaml("version: 1\n" + CASES["a classify action"]), source="t", base=default_table())
    with pytest.raises(ConsentError, match=r"line 2, column"):
        read_yaml("version: 1\n" + CASES["a yaml alias"])


def test_a_bare_word_in_a_condition_is_refused_as_an_unquoted_literal():
    for case in ("an unquoted value in a when", "an unquoted value in a tightening match"):
        with pytest.raises(ConsentError, match="quote"):
            table_from(read_yaml("version: 1\n" + CASES[case]), source="t", base=default_table())


def test_the_refusal_keeps_nothing_of_the_file_attached():
    for case in ("a bare name", "a yaml alias"):
        try:
            table_from(read_yaml("version: 1\n" + CASES[case]), source="t", base=default_table())
        except ConsentError as exc:
            assert exc.__context__ is None and exc.__cause__ is None
        else:
            raise AssertionError(case)


def test_anchors_and_aliases_are_refused():
    with pytest.raises(ConsentError, match=r"anchor.*line 2"):
        read_yaml("version: 1\nclasses: &c {reversible: allowed}\n")
