"""A team's reference cards: read from frontmatter, checked, and the index generated from them."""

import re
from pathlib import Path

import pytest

from equerry import contract, refs, tools
from equerry.kit import regions

STALE = "the generated rows differ from the cards"
CONVENTION = Path(__file__).parent.parent / ".claude" / "skills" / "equerry-team" / "references" / "reference-convention.md"

CARD = """---
ref: {ref}
title: A study of things
kind: paper
authors: A. Author
year: 2025
original: {original}
retrieved: 2026-12-14
claims_as_of: 2025-06
read_when: an ask about things, or whether a thing holds
verdict: use-with-care
recheck: {recheck}
status: active
{extra}---
# Things mostly hold

## Use this when
An ask about things.

## Verdict
Good for the mechanism, weak on numbers.

## Takeaways
1. Things held in 8 of 10 settings, "in the settings we tested" (§3, p.4) [evidence]
2. The authors expect this to generalise (§5) [authors' claim]

## Where it disagrees
None found.

## Limits
One lab, one year.

## Open the original for
The per-setting table: §3.
"""


def _team(root: Path, team: str = "legal") -> Path:
    folder = root / "teams" / team / "references"
    folder.mkdir(parents=True)
    return folder


def _write(folder: Path, ref: str, *, original: str = "https://example.org/things", recheck: str = "2099-01-01", extra: str = "") -> Path:
    path = folder / f"{ref}.md"
    path.write_text(CARD.format(ref=ref, original=original, recheck=recheck, extra=extra))
    return path


def _index(root: Path, team: str = "legal") -> dict:
    return refs.write_index(str(root), team=team)


def test_a_good_card_with_its_index_row_passes(tmp_path):
    folder = _team(tmp_path)
    _write(folder, "things")
    assert refs.check(str(tmp_path))["problems"] == [f"teams/legal/references/README.md: {STALE} (write the index again)"]
    assert tools.team_refs(str(tmp_path))["ok"] is False and not (folder / "README.md").exists()  # the check writes nothing
    assert tools.team_refs_index(str(tmp_path)) == {"ok": True, "indexes": [{"ok": True, "path": str(folder / "README.md"), "changed": True}]}
    out = tools.team_refs(str(tmp_path))
    assert out["ok"] and out["problems"] == []
    assert "**an ask about things, or whether a thing holds**" in (folder / "README.md").read_text()


def test_the_index_keeps_hand_written_rows_and_is_stable(tmp_path):
    folder = _team(tmp_path)
    (folder / "README.md").write_text("# Legal: references\n\n| Pointer | For |\n|---|---|\n| `somewhere/else` | a pointer that is not a card |\n")
    _write(folder, "things")
    assert _index(tmp_path)["changed"]
    first = (folder / "README.md").read_text()
    assert "a pointer that is not a card" in first and regions.count_regions(first, refs.INDEX_REGION) == 1
    (folder / "README.md").write_text(first + "\n## After the cards\n\nA section a person added below.\n")
    _write(folder, "more-things", extra="not_for: pricing\n")
    _index(tmp_path)
    second = (folder / "README.md").read_text()
    assert regions.count_regions(second, refs.INDEX_REGION) == 1 and "more-things.md" in second and "Not for: pricing" in second
    assert second.endswith("\n## After the cards\n\nA section a person added below.\n")
    assert _index(tmp_path)["changed"] is False and (folder / "README.md").read_text() == second


def test_markers_that_are_duplicated_or_unpaired_are_refused_and_nothing_is_written(tmp_path):
    folder = _team(tmp_path)
    _write(folder, "things")
    _index(tmp_path)
    good = (folder / "README.md").read_text()
    end = [line for line in good.splitlines() if line.startswith(regions.END_PREFIX)][0]
    for broken, why in [(good.replace(end, "") + "\nText a person wrote after the rows.\n", "lost its end marker"),
                        (good + "\n" + good, "2 generated regions"),
                        ("# Legal\n\n" + end + "\n", "an end marker with no generated region")]:
        (folder / "README.md").write_text(broken)
        answer = _index(tmp_path)
        assert answer["ok"] is False and why in answer["problem"]
        assert (folder / "README.md").read_text() == broken  # the person's text is not touched
        assert any(why in problem for problem in refs.check(str(tmp_path))["problems"])
        assert tools.team_refs_index(str(tmp_path))["ok"] is False


def test_a_file_with_no_frontmatter_is_legacy_not_a_failure(tmp_path):
    folder = _team(tmp_path)
    (folder / "old.md").write_text("# An older reference\n")
    out = refs.check(str(tmp_path))
    assert out["ok"] and out["cards"] == [] and out["legacy"] == ["teams/legal/references/old.md"]


@pytest.mark.parametrize("edit, expect", [
    (lambda s: s.replace("kind: paper", "kind: scroll"), "kind: 'scroll' is not one of"),
    (lambda s: s.replace("read_when: an ask about things, or whether a thing holds\n", ""), "'read_when' is a required property"),
    (lambda s: s.replace("ref: things", "ref: other"), "ref: 'other' is not the file name 'things'"),
    (lambda s: s.replace("## Limits\nOne lab, one year.\n\n", ""), "section missing: Limits"),
    (lambda s: s.replace(" [authors' claim]", ""), "Takeaways without a mark"),
    (lambda s: s.replace("recheck: 2099-01-01", "recheck: soon"), "recheck: 'soon'"),
    (lambda s: s.replace("status: active", "status: superseded"), "superseded_by: missing on a superseded card"),
    (lambda s: s.replace("status: active", "status: active\nrecheck_on: a model change"), "recheck_on: 'a model change'"),
])
def test_what_is_wrong_with_a_card_is_named(tmp_path, edit, expect):
    path = _write(_team(tmp_path), "things")
    path.write_text(edit(path.read_text()))
    problems = refs.check(str(tmp_path))["problems"]
    assert any(expect in problem for problem in problems), problems


def test_the_conventions_own_example_is_a_valid_card():
    text = CONVENTION.read_text()
    block = re.search(r"```yaml\n---\n(.*?)\n---\n```", text, re.S)
    assert block, "the convention shows a card's frontmatter in a fenced yaml block"
    import yaml

    example = refs._plain(yaml.safe_load(block.group(1)))
    assert contract.errors(example, "ReferenceCard") == []
    assert set(example) <= set(refs.CARD_REQUIRED) | set(refs.CARD_OPTIONAL)  # every key the convention shows is the contract's
    for word in (*contract.schema()["$defs"]["RefKind"]["enum"], *contract.schema()["$defs"]["RefVerdict"]["enum"], *contract.schema()["$defs"]["RefStatus"]["enum"]):
        assert f"`{word}`" in text or word in block.group(1), word  # the convention names each word of the vocabulary


def test_the_convention_shows_every_section_and_mark_the_check_requires():
    text = CONVENTION.read_text()
    template = text[text.index("# <Title"):]
    order = [template.index(f"\n## {name}\n") for name in refs.CARD_SECTIONS]
    assert order == sorted(order)  # each section is in the template, in the order the check wants
    assert all(mark in text for mark in refs.CARD_MARKS)


def test_a_team_whose_cards_went_still_gets_its_index_rewritten(tmp_path):
    folder = _team(tmp_path)
    path = _write(folder, "things")
    assert tools.team_refs_index(str(tmp_path))["ok"] and refs.indexed_teams(str(tmp_path)) == ["legal"]
    path.rename(folder / "things.txt")  # the last card is gone; the region still lists it
    assert not tools.team_refs(str(tmp_path))["ok"] and refs.indexed_teams(str(tmp_path)) == ["legal"]
    assert tools.team_refs_index(str(tmp_path))["indexes"][0]["changed"] and tools.team_refs(str(tmp_path))["ok"]


def test_a_mark_may_carry_a_qualifier_and_an_empty_key_is_not_set(tmp_path):
    path = _write(_team(tmp_path), "things", extra="url:\nsuperseded_by:\n")
    path.write_text(path.read_text().replace("[evidence]", "[evidence, abstract only]").replace("[authors' claim]", "[authors' claim + one vendor's figures]"))
    (row,) = refs.cards(str(tmp_path))["cards"]
    assert row["problems"] == [] and "url" not in row
    path.write_text(path.read_text().replace("[evidence, abstract only]", "[evidently]"))
    assert refs.cards(str(tmp_path))["cards"][0]["problems"] == ["Takeaways without a mark ([evidence] | [authors' claim] | [interpretation]): 1"]


def test_optional_facts_keep_their_shape(tmp_path):
    folder = _team(tmp_path)
    _write(folder, "things", extra="recheck_on: [a model change, a new edition]\nread_by: {model: some-model, date: 2026-12-14, depth: full}\n")
    (row,) = refs.cards(str(tmp_path))["cards"]
    assert row["recheck_on"] == ["a model change", "a new edition"] and row["read_by"]["date"] == "2026-12-14"
    assert row["retrieved"] == "2026-12-14" and row["year"] == 2025 and row["problems"] == []


def test_an_original_that_is_a_path_must_exist(tmp_path, monkeypatch):
    folder = _team(tmp_path)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "report.md").write_text("# report")
    _write(folder, "here", original="docs/report.md")
    _write(folder, "gone", original="docs/missing.md")
    monkeypatch.setenv("PP", str(tmp_path))
    _write(folder, "pp", original="$PP/docs/report.md")
    _index(tmp_path)
    assert refs.check(str(tmp_path))["problems"] == ["teams/legal/references/gone.md: original: no file at docs/missing.md"]


def test_a_library_original_is_asked_of_the_resolver_once(tmp_path):
    folder = _team(tmp_path)
    _write(folder, "book", original="shelf:some-book")
    asked = []
    refs.cards(str(tmp_path))
    _index(tmp_path)  # reading and indexing ask nothing of a library
    known = refs.check(str(tmp_path), resolver=lambda locator, root: asked.append(locator) or ("ok", ""))
    assert asked == ["shelf:some-book"]
    unknown = refs.check(str(tmp_path), resolver=lambda locator, root: ("missing", "shelf has no source 'some-book'"))
    unchecked = refs.check(str(tmp_path), resolver=lambda locator, root: ("unchecked", "no shelf command on this machine"))
    assert known["ok"] and not unknown["ok"] and unchecked["ok"]
    assert unchecked["notes"] == ["teams/legal/references/book.md: original: unchecked: no shelf command on this machine"]


def test_a_recheck_date_that_passed_is_due(tmp_path):
    folder = _team(tmp_path)
    _write(folder, "old", recheck="2026-01-01")
    _write(folder, "kept", recheck="never")
    assert refs.check(str(tmp_path), today="2026-12-14")["due"] == ["teams/legal/references/old.md"]


def test_a_conflict_is_recorded_on_both_cards(tmp_path):
    folder = _team(tmp_path)
    _write(folder, "a", extra="conflicts_with: [b, c]\n")
    _write(folder, "b")
    _index(tmp_path)
    assert refs.check(str(tmp_path))["problems"] == [
        "teams/legal/references/a.md: conflicts_with: 'b' does not name 'a' back",
        "teams/legal/references/a.md: conflicts_with: no card 'c' in team legal",
    ]


def test_a_retired_card_leaves_the_index_and_its_stale_row_is_found(tmp_path):
    legal, finance = _team(tmp_path), _team(tmp_path, "finance")
    path = _write(legal, "things")
    _write(finance, "rates")
    assert tools.team_refs_index(str(tmp_path))["ok"] and tools.team_refs(str(tmp_path))["ok"]
    path.write_text(path.read_text().replace("status: active", "status: retired"))
    assert tools.team_refs(str(tmp_path))["problems"] == [f"teams/legal/references/README.md: {STALE} (write the index again)"]  # the row left behind
    tools.team_refs_index(str(tmp_path), team="legal")
    assert "things.md" not in (legal / "README.md").read_text() and tools.team_refs(str(tmp_path))["ok"]
    assert [row["ref"] for row in refs.check(str(tmp_path), team="finance")["cards"]] == ["rates"]


def test_a_library_locator_runs_only_a_command_the_caller_named(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    shelf = bin_dir / "shelf"
    shelf.write_text('#!/bin/sh\n[ "$2" = crash ] && exit 2\n[ "$1" = path ] && [ "$2" = held-book ]\n')
    shelf.chmod(0o755)
    named = {"libraries": ("shelf",)}
    assert refs.resolve_original("shelf:held-book", tmp_path) == ("unchecked", "shelf is not a library named to this check")
    assert refs.resolve_original("shelf:held-book", tmp_path, **named) == ("unchecked", "no shelf command on this machine")
    monkeypatch.setenv("PATH", str(bin_dir), prepend=":")
    monkeypatch.setenv(tools.LIBRARIES_ENV, "other, shelf")
    assert refs.resolve_original("shelf:held-book", tmp_path)[0] == "unchecked"  # a card never picks the command, and the core reads no setting
    assert refs.resolve_original("shelf:held-book", tmp_path, **named) == ("ok", "")
    assert refs.resolve_original("shelf:other", tmp_path, **named) == ("missing", "shelf has no source 'other'")
    assert refs.resolve_original("shelf:crash", tmp_path, **named) == ("unchecked", "shelf path exited 2")
    assert refs.resolve_original("https://example.org/x", tmp_path) == ("ok", "") == refs.resolve_original("doi:10.1/x", tmp_path)
    _write(_team(tmp_path), "book", original="shelf:other")
    tools.team_refs_index(str(tmp_path))
    missing = ["teams/legal/references/book.md: original: shelf has no source 'other'"]
    assert tools.team_refs(str(tmp_path))["problems"] == missing  # the surface reads the environment
    monkeypatch.delenv(tools.LIBRARIES_ENV)
    assert tools.team_refs(str(tmp_path))["ok"] and tools.team_refs(str(tmp_path), libraries="shelf")["problems"] == missing


def test_a_card_whose_frontmatter_does_not_parse_is_a_problem_not_a_legacy_file(tmp_path):
    folder = _team(tmp_path)
    _write(folder, "book")
    text = (folder / "book.md").read_text()
    (folder / "book.md").write_text(text.replace("title: ", "title: Evals: a guide, part ", 1).replace("read_when: ", "read_when: asked: ", 1))
    answer = refs.check(str(tmp_path))
    assert answer["legacy"] == [] and not answer["ok"]
    assert answer["problems"][0].startswith("teams/legal/references/book.md: frontmatter: not valid YAML at line ")
    assert "quote a value" in answer["problems"][0]
    assert "book.md" not in refs.render_index(refs.cards(str(tmp_path))["cards"])  # a broken card gets no index row


def test_a_card_may_name_its_jurisdictions_and_the_check_holds_them_to_the_vocabulary(tmp_path):
    # equerry#152
    folder = _team(tmp_path)
    _write(folder, "eu-rules", extra="jurisdiction: [general, EU, FR, US-CA]\n")
    for bad, ref in (("[Europe]", "named"), ("[eu]", "lower"), ("[]", "empty"), ("[EU, EU]", "twice"), ("EU", "bare")):
        _write(folder, ref, extra=f"jurisdiction: {bad}\n")
    out = refs.check(str(tmp_path), team="legal")
    flagged = {p.split(":", 1)[0] for p in out["problems"] if "jurisdiction" in p}
    assert flagged == {f"teams/legal/references/{ref}.md" for ref in ("named", "lower", "empty", "twice", "bare")}, out["problems"]
    assert not [p for p in out["problems"] if p.startswith("teams/legal/references/eu-rules.md")]
    named = next(p for p in out["problems"] if p.startswith("teams/legal/references/named.md"))
    assert "'Europe'" in named and "EU, FR or US-CA" in named  # the value written, then what is expected


def test_a_bare_no_for_norway_is_flagged_with_how_to_write_it(tmp_path):
    folder = _team(tmp_path)
    _write(folder, "nordic", extra="jurisdiction: [general, NO]\n")
    _write(folder, "quoted", extra='jurisdiction: [general, "NO"]\n')
    problems = refs.check(str(tmp_path), team="legal")["problems"]
    assert [p for p in problems if "nordic.md" in p and "quote it" in p], problems
    assert not [p for p in problems if "quoted.md" in p]
    _write(folder, "yes", extra="jurisdiction: [general, yes]\n")
    _write(folder, "bare", extra="jurisdiction: NO\n")  # not a list either
    problems = refs.check(str(tmp_path), team="legal")["problems"]
    for ref in ("yes", "bare"):
        assert [p for p in problems if f"{ref}.md" in p and "as a boolean" in p and "Norway" in p], problems


@pytest.mark.parametrize("extra, expect", [
    ("jurisdiction: [EU, EU]", "jurisdiction: has the same item twice"),
    ("jurisdiction: [no, off]", "jurisdiction: has the same item twice"),
    ("jurisdiction: []", "jurisdiction: is empty"),
    ("jurisdiction: [[no]]", "jurisdiction[0]: [False] is not `general` or a code of two or three capitals such as EU, FR or US-CA"),
    ('title: ""', "title: '' is empty"),
    ("authors: [no, Smith]", "authors[0]: False is not of type 'string' (YAML reads a bare yes, no, on, off, true or false as a boolean: quote it)"),
    ("authors: [Smith, 7]", "authors[1]: 7 is not of type 'string'"),
    ("title: yes", "title: True is not of type 'string' (YAML reads a bare yes, no, on, off, true or false as a boolean: quote it)"),
])
def test_a_list_rule_and_a_list_item_are_named_in_plain_words(tmp_path, extra, expect):
    # equerry#156
    path = _write(_team(tmp_path), "things")
    key = extra.partition(":")[0]
    lines = [line for line in path.read_text().splitlines() if not line.startswith(key + ":")]
    path.write_text("\n".join([lines[0], extra, *lines[1:]]) + "\n")
    problems = refs.check(str(tmp_path), team="legal")["problems"]
    assert "teams/legal/references/things.md: " + expect in problems, problems


def test_the_index_gets_a_jurisdiction_column_only_when_a_card_names_one(tmp_path):
    folder = _team(tmp_path)
    _write(folder, "things")
    plain = refs.render_index(refs.cards(str(tmp_path))["cards"])
    assert "Jurisdiction" not in plain  # an index of cards that name none stays as it was
    _write(folder, "eu-rules", extra="jurisdiction: [general, EU]\n")
    rows = refs.render_index(refs.cards(str(tmp_path))["cards"]).splitlines()
    assert rows[1] == "| Card | Read when | Jurisdiction | What it holds |"
    assert all(row.count(" | ") == 3 for row in rows[3:-1]), rows
    assert "| general, EU |" in rows[3] and "| — |" in rows[4]
    assert tools.team_refs_index(str(tmp_path))["ok"] and tools.team_refs(str(tmp_path))["ok"]


def test_a_takeaway_tag_is_not_its_mark(tmp_path):
    folder = _team(tmp_path)
    path = _write(folder, "tagged", extra="jurisdiction: [general, FR]\n")
    text = path.read_text()
    path.write_text(text.replace("1. Things held", "1. `[FR]` Things held"))
    assert not [p for p in refs.check(str(tmp_path), team="legal")["problems"] if "mark" in p]
    path.write_text(text.replace("(§5) [authors' claim]", "(§5) `[FR]`"))
    assert [p for p in refs.check(str(tmp_path), team="legal")["problems"] if "without a mark" in p]
