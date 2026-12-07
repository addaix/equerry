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
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_the_error_quotes_nothing_from_the_file(name, tmp_path):
    path = tmp_path / "t.yaml"
    path.write_text("version: 1\n" + CASES[name])
    out = tools.consent_decide("open_pr", table=str(path))
    assert "error" in out, out
    assert "SECRET" not in out["error"], out["error"]


def test_the_error_still_says_where_and_why():
    with pytest.raises(ConsentError, match=r"rules\[0\]\.match: cannot be read as a condition \(.*==.*\)"):
        table_from(read_yaml("version: 1\n" + CASES["a bare name"]), source="t", base=default_table())
    with pytest.raises(ConsentError, match=r"classify\[1\]: comes after an unconditioned rule"):
        table_from(read_yaml("version: 1\n" + CASES["a classify action"]), source="t", base=default_table())
    with pytest.raises(ConsentError, match=r"line 2, column"):
        read_yaml("version: 1\n" + CASES["a yaml alias"])
