# Design: which primitive, how big, and how it is found

Source numbers are those of `sources.md`. Where a number comes from one vendor's study it says so; treat it as a direction, not a constant.

## 1. Which rung

A need is met at the highest rung that fits; each rung down is less reliable and costs more context or attention.

| Rung | Use it when | It costs | It fails when |
|---|---|---|---|
| A check or a hook that blocks | the rule must hold every time and a program can decide it (a path, a pattern, a command) | maintenance of code that runs in every session; a false positive stops real work | the rule needs judgement: it then blocks the legitimate case |
| A hook that adds one line at the moment of the act | the rule is relevant only when a recognisable act happens (a file of a kind is written), and the session should decide | one line of context, once | the pattern is too broad: the line becomes noise and is ignored |
| A line in an always-loaded index or instruction file | a session must know that something exists before it can ask for it | context in every session, for ever | the file grows: every added line dilutes the others |
| A skill named by a router, a brief or a roster | a procedure a session follows in its own context, on a recognisable kind of ask | its description in the listing; its body when loaded | nothing names it: left to trigger by itself it is often not loaded (41% unforced in one study [2]; never invoked in 56% of cases in another [3]) |
| A sub-agent | the work reads much and returns little, needs other tools or permissions, or must not share its caller's view (a review, an exam) | a separate context, several times the tokens (3 to 10 times for multi-agent work, by the vendor's account [6]) | the task needs the caller's context: the hand-off drops it |
| A reference | knowledge with a source, a date and disagreements, read when a decision needs it | nothing until read | nothing routes to it |
| Nothing | the base model already does it, or one case does not make a pattern | nothing | the case returns: then build |

**Skill or sub-agent.** A skill by default. A sub-agent when one of three things is true: its output is large and the caller needs only the conclusion; it needs different tools or permissions from its caller; it must be independent (it grades, reviews or contradicts). A sub-agent that needs a method preloads the skill that holds it; the method is then written once.

**Hardening.** A rule that was stated and still broken is not restated louder. Move it up a rung: a prose rule becomes a routed line, a routed line becomes a one-line hook, a hook that advises becomes a check that fails. When a rule gets a code form, remove its prose form.

## 2. What goes where

- **Description**: what the primitive does and the asks that should load it, in the words an asker uses, plus the near things it is not for when a neighbour exists. The specification allows 1,024 characters [16]; a harness may cut the listing further [4], so the first sentence must stand alone.
- **Body**: the procedure and the short defaults. A session should be able to act after one screen. The specification suggests under 500 lines [16]; long comprehensive skills measured about flat in one benchmark while focused ones helped [1].
- **References**: everything with a source and a date, and every "it depends": the context in which each position holds. One level deep: the body links to a reference, a reference does not link to another that must also be read.
- **A rule**: its condition and its reason travel with it ("in a public repository, because..."). An unconditional rule with no reason is the first candidate for review: recent models follow instructions closely, and emphasis written for older models can now make a rule fire where it should not [7]; one vendor removed most of its own system prompt for its newest models without measured loss [8]. Keep emphasis for the few rules whose breach is costly, and prefer a check for those.
- **Not in a primitive**: an incident (it goes in the commit or the private rationale), a copy of a source (it goes in a reference card), a number that will change (it goes where it is measured).

## 3. Being found

A harness lists every skill's name and, within a budget, its description; over budget, descriptions are cut, least-used first [4]. Selection quality also drops as the number of choices grows (reported for tools past 30 to 50 [23]; no equivalent figure was found for skills). The remedy is not a better description on each of several hundred skills. In order of preference:

1. **Scope**: a primitive that serves one project lives in that project, so other sessions never list it.
2. **A generated index, always loaded and short**: one line per domain or router, naming where to look, generated from the skills themselves so that it cannot drift. A passive index outperformed self-triggering skills in the one study that compared them [3].
3. **Routers**: a small number of skills listed with their description, each routing by name to a tail of skills listed by name only. A name-only skill is still invocable by name.
4. **Tiers by measured use**: which skills keep their description is decided from invocation counts, recomputed by a command whenever the listing is regenerated, never by hand and never on a date somebody must remember.
5. **Search on demand**, where the harness or the host offers one, for the long tail.

Check reachability by construction, not by hope: for each skill, is there a path from something a session always sees (an instruction file, a listed description, an agent's preloaded skills, a roster) to its name? A skill with no path is either routed or retired.

## 4. When not to build

- The need is one case. Write the case down; build on the second.
- A primitive nearby could take one more row. Extend it.
- The model does it unaided. An encoded-preference skill (how we want it done) can still be worth it; a capability skill that no longer changes the outcome is retired when its exam says so [10].
- It would be always-loaded and only sometimes relevant. Find the act that makes it relevant and attach it there.
