"""A team's reference cards: read from frontmatter, checked, and the index generated from them."""

from pathlib import Path

import pytest

from equerry import refs, tools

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


def test_a_good_card_with_its_index_row_passes(tmp_path):
    folder = _team(tmp_path)
    _write(folder, "things")
    assert refs.check(str(tmp_path))["problems"] == ["teams/legal/references/things.md: its row in README.md is missing or out of date (run team-refs with write_index)"]
    out = tools.team_refs(str(tmp_path), write_index=True)
    assert out["ok"] and out["problems"] == [] and out["index"] == [str(folder / "README.md")]
    assert "**an ask about things, or whether a thing holds**" in (folder / "README.md").read_text()


def test_the_index_keeps_hand_written_rows_and_is_stable(tmp_path):
    folder = _team(tmp_path)
    (folder / "README.md").write_text("# Legal: references\n\n| Pointer | For |\n|---|---|\n| `somewhere/else` | a pointer that is not a card |\n")
    _write(folder, "things")
    refs.write_index(str(tmp_path), team="legal")
    first = (folder / "README.md").read_text()
    assert "a pointer that is not a card" in first and first.count(refs.END) == 1
    _write(folder, "more-things", extra="not_for: pricing\n")
    refs.write_index(str(tmp_path), team="legal")
    second = (folder / "README.md").read_text()
    assert second.count(refs.END) == 1 and "more-things.md" in second and "Not for: pricing" in second
    refs.write_index(str(tmp_path), team="legal")
    assert (folder / "README.md").read_text() == second


def test_a_file_with_no_frontmatter_is_legacy_not_a_failure(tmp_path):
    folder = _team(tmp_path)
    (folder / "old.md").write_text("# An older reference\n")
    out = refs.check(str(tmp_path))
    assert out["ok"] and out["cards"] == [] and out["legacy"] == ["teams/legal/references/old.md"]


@pytest.mark.parametrize("edit, expect", [
    (lambda s: s.replace("kind: paper", "kind: scroll"), "kind: 'scroll' is not one of"),
    (lambda s: s.replace("read_when: an ask about things, or whether a thing holds\n", ""), "read_when: missing"),
    (lambda s: s.replace("ref: things", "ref: other"), "ref: 'other' is not the file name 'things'"),
    (lambda s: s.replace("## Limits\nOne lab, one year.\n\n", ""), "section missing: Limits"),
    (lambda s: s.replace(" [authors' claim]", ""), "Takeaways without a mark"),
    (lambda s: s.replace("recheck: 2099-01-01", "recheck: soon"), "recheck: 'soon' is neither a date"),
    (lambda s: s.replace("status: active", "status: superseded"), "superseded_by: missing"),
])
def test_what_is_wrong_with_a_card_is_named(tmp_path, edit, expect):
    path = _write(_team(tmp_path), "things")
    path.write_text(edit(path.read_text()))
    assert any(expect in problem for problem in refs.check(str(tmp_path))["problems"])


def test_an_original_that_is_a_path_must_exist(tmp_path, monkeypatch):
    folder = _team(tmp_path)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "report.md").write_text("# report")
    _write(folder, "here", original="docs/report.md")
    _write(folder, "gone", original="docs/missing.md")
    monkeypatch.setenv("PP", str(tmp_path))
    _write(folder, "pp", original="$PP/docs/report.md")
    refs.write_index(str(tmp_path), team="legal")
    assert refs.check(str(tmp_path))["problems"] == ["teams/legal/references/gone.md: original: no file at docs/missing.md"]


def test_a_library_original_is_asked_of_the_resolver(tmp_path):
    folder = _team(tmp_path)
    _write(folder, "book", original="shelf:some-book")
    refs.write_index(str(tmp_path), team="legal")
    known = refs.check(str(tmp_path), resolver=lambda locator, root: "")
    unknown = refs.check(str(tmp_path), resolver=lambda locator, root: "shelf has no source 'some-book'")
    unchecked = refs.check(str(tmp_path), resolver=lambda locator, root: "unchecked: no shelf command on this machine")
    assert known["ok"] and not unknown["ok"] and unchecked["ok"]
    assert unchecked["notes"] == ["teams/legal/references/book.md: original: unchecked: no shelf command on this machine"]


def test_a_recheck_date_that_passed_is_due(tmp_path):
    folder = _team(tmp_path)
    _write(folder, "stale", recheck="2026-01-01")
    _write(folder, "fresh", recheck="never")
    assert refs.check(str(tmp_path), today="2026-12-14")["due"] == ["teams/legal/references/stale.md"]


def test_a_conflict_is_recorded_on_both_cards(tmp_path):
    folder = _team(tmp_path)
    _write(folder, "a", extra="conflicts_with: [b, c]\n")
    _write(folder, "b")
    refs.write_index(str(tmp_path), team="legal")
    problems = refs.check(str(tmp_path))["problems"]
    assert any("'b' does not name 'a' back" in p for p in problems) and any("no card 'c'" in p for p in problems)
    _write(folder, "b", extra="conflicts_with: [a]\n")
    _write(folder, "a", extra="conflicts_with: [b]\n")
    assert refs.check(str(tmp_path))["ok"]


def test_a_retired_card_leaves_the_index_and_a_team_filter_holds(tmp_path):
    legal, finance = _team(tmp_path), _team(tmp_path, "finance")
    path = _write(legal, "things")
    path.write_text(path.read_text().replace("status: active", "status: retired"))
    _write(finance, "rates")
    out = tools.team_refs(str(tmp_path), write_index=True)
    assert out["ok"] and "things.md" not in (legal / "README.md").read_text() if (legal / "README.md").exists() else True
    assert [row["ref"] for row in refs.check(str(tmp_path), team="finance")["cards"]] == ["rates"]


def test_a_library_locator_runs_the_library_command(tmp_path, monkeypatch):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    shelf = bin_dir / "shelf"
    shelf.write_text('#!/bin/sh\n[ "$1" = path ] && [ "$2" = held-book ]\n')
    shelf.chmod(0o755)
    assert refs.resolve_original("shelf:held-book", tmp_path).startswith("unchecked: shelf is not a library named")
    assert refs.resolve_original("shelf:held-book", tmp_path, libraries=("shelf",)).startswith("unchecked: no shelf command")
    monkeypatch.setenv("PATH", str(bin_dir), prepend=":")
    assert refs.resolve_original("shelf:held-book", tmp_path).startswith("unchecked: shelf is not a library named")  # a card never picks the command
    assert refs.resolve_original("shelf:held-book", tmp_path, libraries=("shelf",)) == ""
    assert refs.resolve_original("shelf:other", tmp_path, libraries=("shelf",)) == "shelf has no source 'other'"
    monkeypatch.setenv(refs.LIBRARIES_ENV, "other, shelf")
    assert refs.resolve_original("shelf:held-book", tmp_path) == ""
    card = tmp_path / "teams" / "legal" / "references"
    card.mkdir(parents=True)
    _write(card, "book", original="shelf:other")
    monkeypatch.delenv(refs.LIBRARIES_ENV)
    assert tools.team_refs(str(tmp_path), write_index=True)["ok"]
    assert tools.team_refs(str(tmp_path), libraries="shelf")["problems"] == ["teams/legal/references/book.md: original: shelf has no source 'other'"]
    assert refs.resolve_original("https://example.org/x", tmp_path) == "" and refs.resolve_original("doi:10.1/x", tmp_path) == ""


def test_a_card_whose_frontmatter_does_not_parse_is_a_problem_not_a_legacy_file(tmp_path):
    folder = tmp_path / "teams" / "legal" / "references"
    folder.mkdir(parents=True)
    _write(folder, "book")
    text = (folder / "book.md").read_text()
    (folder / "book.md").write_text(text.replace("title: ", "title: Evals: a guide, part ", 1).replace("read_when: ", "read_when: asked: ", 1))
    answer = refs.check(str(tmp_path))
    assert answer["legacy"] == [] and not answer["ok"]
    (problem,) = answer["problems"]
    assert problem.startswith("teams/legal/references/book.md: frontmatter: not valid YAML at line ")
    assert "quote a value" in problem
    assert refs.index_rows(refs.cards(str(tmp_path))["cards"]) == []  # a broken card gets no index row
