# Referencing a source: the original, the card, the index

"Reference it" means the same three things for any source a team will rely on (a research report, a book, a paper, an article, a standard): **the original has one home**, **a synopsis card sits in the team's references folder**, and **a routed index row says when to read the card**. The card is what a lead reads; the original is what a decision rests on. The mechanical side (reading the cards, checking them, writing the index) is `python -m equerry team-refs` (`equerry.refs`).

Why this shape: a synopsis written by a model drops the source's qualifiers before anything else and shifts what remains towards certainty, and asking for accuracy does not fix it [1][2]; what does help is keeping the source retrievable, anchoring each claim to a passage, and editing by small deltas instead of regenerating [3][4]. Sources: last section.

## 1. The original: one home, never a copy in the team folder

| The source is | Its home | How |
|---|---|---|
| A book, paper or article file (PDF, EPUB) | the host's library, when it has one (a tool that keeps the file, cuts it into sections with page numbers and makes the text searchable); otherwise one documents folder outside every code repository | add it to the library, record where the copy came from, and remove the stray copy (a downloads folder is never a home) |
| A research report the organisation wrote | where it already is: its repository's research folder | nothing to move; add it to the library in place when it deserves takeaways there too |
| A web page or online document | its URL | record the URL and the retrieval date, and an archived copy's URL when the card leans on it |

Use only a copy that is legal to hold (the principal's own file, an open-access or author's edition, a purchase without a lock). A team folder never holds the original: there it is invisible to the library's search and to every other team.

## 2. The card: `<Teams>/<team>/references/<slug>.md`

One flat file per source. The frontmatter is the single source for the index row and the roster entry. Required keys first (through `status`), then the optional ones; the example is a made-up source.

```yaml
---
ref: things-hold-2025               # equals the file name; the roster id is <team>/<ref>
title: "Things mostly hold: a study of ten settings"   # quote any value that contains ": " or starts with a special character
kind: paper                         # paper | book | report | article | standard | dataset | talk
original: shelf:things-hold-2025    # how to reach the original: see "Locators" below
retrieved: 2026-12-14               # when the original was obtained or last read
read_when: "an ask about whether things hold, or how many settings were tested"   # the asks that should open this card, in the asker's words
verdict: use-with-care              # use | use-with-care | background | do-not-use
recheck: 2027-06-01                 # when to verify again (table below), or never
status: active                      # proposed | active | superseded | retired
jurisdiction: [general, EU, FR]     # where its rules hold: general (anywhere), then country or bloc codes
authors: "A. Author, B. Author"
year: 2025
edition: 2                          # edition or version, when it matters
identifier: "10.1234/things.2025"   # DOI or ISBN
url: https://example.org/things
archived: https://archive.example.org/things   # an archived copy, for a web source
claims_as_of: 2025-06               # date of the underlying claims (publication, or the data's cut-off)
not_for: "pricing of things"        # asks that look close but that this card does not settle
evidence: "one lab, ten settings, no replication"   # what kind of evidence, how strong
recheck_on: [a change of the model the team runs on, a new edition]   # events that should trigger a recheck
conflicts_with: [things-do-not-hold]   # another card of this team that disagrees; recorded on both cards
read_by: {model: some-model, date: 2026-12-14, depth: full}   # full | skim | sections <a>-<b>
---
```

Add `superseded_by: <slug>` when `status` is `superseded` (the check requires it). The keys and their words are the contract's (`ReferenceCard` in `equerry.schema.json`); a key the contract does not know is kept and not indexed. The body follows the frontmatter in the same file:

```markdown
# <Title, as a claim when possible>

## Use this when
<the triggers, and what it is not for>

## Verdict
<two or three sentences: is it good, how far to trust it, for what>

## Takeaways
1. <a claim with the source's own qualifier kept> (§3.2, p.14; "a quote of at most 25 words") [evidence]
2. `[FR]` <a rule of one jurisdiction, tagged before its text> (§4) [authors' claim]
3. … [interpretation]

## Where it disagrees
<with the team's other cards or its current practice: each position, the context in which it holds, the evidence. "None found" is a valid entry; a flattened winner is not.>

## Limits
<what it does not cover; threats to validity; what has changed since claims_as_of>

## Open the original for
<the questions this card cannot answer, with pointers: a section, a page range, a heading>
```

**Locators** (`original:`): `<library>:<source-id>` for a source in the host's library, where `<library>` is the library's command (the check runs `<library> path <source-id>`: exit 0 says the library holds that source, exit 1 that it does not, anything else leaves the card unchecked; and only for a library the caller named with `--libraries` or `EQUERRY_LIBRARIES`: a card never chooses the command that runs); a path relative to the instance's root; `$PP/<path>` under the host's projects folder; a URL or a DOI.

**Rules for the card.**

- **Written from the original, never from another card or a summary of it.** An error in one synopsis otherwise travels to every page built on it.
- **A takeaway is a claim, not a topic label, and keeps the source's own qualifier** ("in two of three trials", "for teams under ten", "the authors suggest"). Each carries an anchor (section or page) and one mark: `[evidence]` (the source shows it), `[authors' claim]` (the source asserts it), `[interpretation]` (the card's author infers it). A mark may carry a qualifier after a comma, when the strength of the evidence matters to the reader: `[evidence, abstract only]`, `[evidence, one vendor's figures]`. Add a quote of at most 25 words to any takeaway a decision is likely to rest on.
- **Jurisdiction, when the rules depend on where.** A card that mixes rules holding anywhere with rules of one country or bloc lists them in `jurisdiction`: `general`, then ISO-like codes of two or three capitals (`EU`, `FR`, `US`, `UK`, `EEA`, a region as `US-CA`). Quote Norway's code (`"NO"`): YAML reads a bare `NO` as false. Each takeaway that holds in one jurisdiction only starts with its code as a tag in backticks (`` `[FR]` ``, `` `[general]` ``), the same codes the domain skills' row tags use. The tag says where; the mark at the end says what the claim rests on: a tag is never a second mark, and a takeaway still needs its mark. A card whose rules all hold anywhere needs no key.
- **Numbers, definitions and quotations are taken from the original at the moment a decision rests on them**, not from the card. The card says where to look.
- **Disagreement is recorded, not resolved.** When two sources disagree it is usually because they looked at different contexts; the card says which. `conflicts_with` names the other card, and that card names this one back.
- **A source judged `do-not-use` still gets a card**, with the reason in the verdict, so that the next agent does not read it again.
- **Edits are deltas**: add, change or remove one takeaway and say why in the commit. Do not regenerate a card from scratch; if the source has a new edition, write a new card and mark the old one `superseded`.
- **Nothing is deleted.** A card that no longer applies has its `status` changed to `superseded` or `retired` and stays in place.
- Keep a card under about 100 lines; a longer one starts with a contents list.

**Choosing `recheck`.** By how fast the subject moves, not by the source's age:

| The claims are about | Recheck after |
|---|---|
| AI tooling, model behaviour, API details, prices, store or platform rules, law in motion | 3 to 6 months |
| Engineering practice, market structure, benchmarks | about a year |
| Methods, statistics, design principles | 2 to 3 years |
| Mathematics, history, a text that will not change | `never` |

`recheck_on` adds events: a change of the model the team runs on, a new major version of the tool the source describes, a finding that the source contradicted reality.

## 3. Routing: the index, the domain skill, the roster, the exam

- **Index.** `<Teams>/<team>/references/README.md` has a generated region listing one row per card: the card, its `read_when` in bold (and `not_for`), then what it is and its recheck date. When a card of the team names its `jurisdiction`, the index gets a Jurisdiction column (`—` for a card that names none), so a lead can filter a library by the client's country; the first card to name one changes every row of its team's index, and the check asks for the index to be written again. Write it with `python -m equerry team-refs-index --root <instance root> [--team <team>]`; never edit those rows by hand. Only the region between its two marker lines changes, and a file whose markers are duplicated or have lost their pair is refused and left alone. Pointers that are not cards (a folder of another repository, a tool) stay in hand-written rows outside the region.
- **Domain skill.** The team's `SKILL.md` says: read the index before answering, open the card whose `read_when` matches the ask, and names any default lens (a card read for every ask of a kind). It never restates a card's content.
- **Roster.** One entry per card: `kind: reference`, `where: <Teams>/<team>/references/<slug>.md`, `sources: [<the original's locator>]`, `evals:` as below.
- **Exam.** `<Teams>/<team>/evals/<slug>.json`: three to six asks the card should settle (each with the expected point and the number of the takeaway it rests on) and one or two asks that look close and should not open it. Written by the `checker` or another agent that did not write the card. Each run of it is one line of the team's exam registry (`team-files.md`), `kind: reference-use`.

## 4. How the original stays discoverable

From the card: the `original:` locator and "Open the original for". Without the card: the library's own search reaches the text of every source it holds, and the host's search over research folders reaches a report. From the index: every row leads to a card, every card to its original.

## 5. The check

`python -m equerry team-refs --root <instance root> [--team <team>] [--libraries <library>]` reads and checks, and writes nothing. It prints `{ok, cards, legacy, problems, due, notes}`:

- `problems` (then `ok` is false): a card whose frontmatter is not valid YAML (an unquoted value containing `: ` is the usual cause) or breaks the contract (a required key missing, a kind, verdict or status outside the vocabulary, a date that is not one, a `jurisdiction` that is not a list of `general` and codes such as `EU` or `US-CA`), missing a body section, with a takeaway that has no mark, whose `original` is missing, whose `conflicts_with` is not mutual; and an index whose generated rows differ from the cards (a row missing, out of date, or left behind by a retired card: write the index again);
- `due`: active cards whose `recheck` date has passed;
- `legacy`: files in `references/` that are not cards (no `ref` in their frontmatter). They are never a problem: a team adopts the convention one source at a time;
- `notes`: what could not be checked on this machine (no library command, no projects folder set).

Run it after writing or editing a card. Nothing else has to remember it: a non-empty `due` or `problems` is the trigger for a maintenance pass, so the host's brief or the team review runs this command and acts on what it prints.

## Sources

1. Nnamdi MC, et al. Epistemic erosion: an error class beyond hallucination in LLM text generation. AACL 2026. [aclanthology.org/2026.aacl-long.223.pdf](https://aclanthology.org/2026.aacl-long.223.pdf)
2. Peters U, Chin-Yee B. Generalization bias in large language model summarization of scientific research. R Soc Open Sci. 2025;12:241776. [arxiv.org/abs/2504.00025](https://arxiv.org/abs/2504.00025)
3. Zhang Q, Hu C, Upasani S, et al. Agentic context engineering: evolving contexts for self-improving language models. arXiv:2510.04618; 2025. [arxiv.org/abs/2510.04618](https://arxiv.org/abs/2510.04618)
4. Anthropic. Citations. Claude platform documentation. [platform.claude.com/docs/en/build-with-claude/citations](https://platform.claude.com/docs/en/build-with-claude/citations)

The research behind this file, with its full reference list and how each source was read: `docs/research/agentops-skill-and-agent-lifecycle.md` (section 7).
