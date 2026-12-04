# A small controlled vocabulary for talking to an agent organisation: method

Research theme 1 for equerry's entry-level vocabulary (team, agent, department, room, secretary first; session, sub-agent, skill and function, business unit, chief of staff as equivalents). It does not repeat the per-reader lexicon and overlay model in [communicating-with-the-principal.md](communicating-with-the-principal.md); it supplies the method for the vocabulary itself. Date: 2026-12-04. Searches used: 9 of about 25.

## Summary and recommendation

The problem has an old, well-named shape: one concept, many labels, several audiences. Three bodies of practice solve parts of it, and they fit together.

1. **Model it as a thesaurus, not as a glossary.** A small concept scheme in the SKOS/ISO 25964 sense: one stable concept id (`team`), one preferred label per register, any number of alternative labels (the words people say), hidden labels (misspellings and speech-recognition variants), a plain definition and a scope note [1][2][3]. "Connect me to my marketing department" then resolves because "department" is an alternative label of the concept whose preferred everyday label is "team". The standard's own rule that a concept has at most one preferred label per language tag [1] means registers need an explicit device; section 2 gives one (a design of mine, not part of the standard).
2. **Use DDD's bounded context to decide where two words may differ, and a translation layer to join them.** Evans says to use one language inside a context and warns that "translation blunts communication" [4]; Fowler gives the polyseme problem ("customer", "meter") and the cure of separate contexts with mappings [5]. For equerry the principal's everyday talk and the engineering names (session, sub-agent, skill) are two contexts. The vocabulary file is the translation layer between them. Do not force one word on both; make the mapping explicit and the front agent answer in the register it was addressed in.
3. **Resolve by the voice-assistant pattern: canonical id plus synonyms, ordered candidates, ask back only on a real tie.** Alexa, Dialogflow and Rasa all store a canonical value with synonyms and branch on the id, not the spoken word [6][7][8]. Alexa returns several candidates ordered best first but leaves disambiguation to the developer [6][9]. Microsoft's guidance says frequent "did you mean" prompts reveal overlapping topics and trigger phrases [10]; the further claim that too many clarifying questions frustrate users is unverified (the page cited for it, [22], could not be opened, and [10] does not say it). Recommended rule (my design): exact alias hit acts and echoes the resolved name; one clear fuzzy winner acts and echoes; two close candidates get one A-or-B question; none gets a short list. Thresholds are estimates to tune on logged utterances.
4. **Source the words from users, not from the design team.** Furnas et al. found two people chose the same term for an object less than 20 percent of the time, and proposed unlimited aliasing [11]. That is the empirical case for many alternative labels on few concepts. NN/g's "match between system and real world" [12], GOV.UK's "only say civil penalty if there is evidence users are searching for the term" [13] and Mailchimp's constant voice with shifting tone [14] give the writing rules.
5. **Keep it small by a budget and a gate, not by taste.** There is no evidence I could find for a specific number of learnable terms in a glossary. What exists is working-memory research (about four chunks [15]) and folklore ("seven plus or minus two", a number its own author described as rough [15]). Recommended budget (estimate, to test): about seven everyday concepts at the entry tier, the rest behind progressive disclosure. A term is added only when a real utterance failed to resolve, and retired by demotion to a hidden label with a history note [2].

Build now: one YAML file (section 2), a resolver with the four-step rule, and a regression set of utterance-to-concept cases. Run an open card sort and a tree test (synthetic first, human later) before freezing the entry tier.

## 1. DDD: ubiquitous language, glossary, bounded contexts

What the sources say. Evans defines the ubiquitous language as using "the model as the backbone of a language", exercised "in all communication within the team and in the code", within one bounded context; "a change in the language is a change to the model"; confusion over terms is resolved in conversation "in just the way we come to agree on the meaning of ordinary words" [4]. He names the failure this research targets: domain experts and developers each use their own dialect, "translation blunts communication" [4]. Fowler's bliki entry repeats that the language is shared by developers and users, must be rigorous because "software doesn't cope well with ambiguity", and evolves as understanding grows; the page does not discuss glossaries or maintenance ownership [16]. Fowler's bounded-context entry names "polysemes" (customer, product) and the electricity "meter" with three meanings, and says boundaries are usually drawn by human culture: a different model is needed where the language changes [5]. Evans asks for each context to be named, "the names part of the ubiquitous language", with explicit translation at the points of contact [4]. I did not retrieve Vernon's *Implementing Domain-Driven Design* and so say nothing on its glossary advice; teams commonly keep the glossary in the repository, but I could not verify that claim from a source here.

What follows for equerry (my reading).

- The principal is not on a software team, so "one language for everyone" is the wrong target. Two contexts, two languages, one mapping. Evans's cost of translation is real; the way to pay it once is to make the mapping a data file that both the resolver and the writer agent read.
- **When the same word must mean two things.** Allow it only across a context boundary and mark it. Example found in the host platform: Claude Code documents "agent teams" as a coordinated team of sessions [17], while equerry's "team" is a lead agent with skills, references and an engagement letter. Same word, two contexts. Keep "team" as the everyday label for the equerry concept, record the collision in its scope note, and never use the platform's sense in the principal's context.
- The glossary is a deliverable the front agent obeys in its replies: say "marketing team" back to someone who said "department", unless asked otherwise, so the principal's own word stays stable [4].

## 2. SKOS and ISO 25964: the vocabulary as data

Facts. SKOS distinguishes preferred, alternative and hidden labels; hidden labels serve text search so misspelled queries still match and are not shown to avoid encouraging the mistake [1]. A concept may have at most one preferred label per language tag [1]. An alternative label may not equal the preferred label [3]. Scope note gives "some, possibly partial" information on intended meaning; definition a complete one; both are notes [3]. broader, narrower and related are the hierarchical and associative links; exactMatch, closeMatch and broadMatch map between separate schemes, which suits mapping equerry's vocabulary to an outside one [1][3]. changeNote and historyNote record change and meaning drift; the primer gives no deprecation procedure [3]. ISO 25964-1:2011 covers building and maintaining thesauri for retrieval, with preferred and non-preferred terms linked by equivalence (USE / UF in print notation) and a data model for exchange; it was confirmed current in 2022 [18]. ANSI/NISO Z39.19 is the US sibling for controlled vocabularies; I did not retrieve it and do not quote it.

Registers need a device. SKOS has one preferred label per language tag, so two preferred labels "team" and "business unit" for the same concept cannot sit under plain `en`. Options: (a) BCP 47 private-use subtags such as `en-x-everyday` and `en-x-tech` (valid by the language-tag rules as I know them; I did not re-fetch RFC 5646 here); (b) a plain data model with a `register` key, exported to SKOS later. For a YAML source of truth, (b) is simpler and loses nothing.

Sketch (invented concepts and wording; not a final vocabulary):

```yaml
scheme: equerry-entry-vocabulary
registers: [everyday, technical, business]     # an audience profile picks one default register
concepts:
  team:
    id: team
    tier: entry                                # entry | core | advanced (progressive disclosure)
    pref:   {everyday: team, technical: lead-agent bundle, business: business unit}
    alt:    {everyday: [department, crew, group], business: [function, division]}
    hidden: [teem, "the team's"]               # ASR and typo variants, never displayed
    definition: A named group you can ask for help in one area, such as marketing or finance.
    scope_note: Not the same as "agent teams" in the host coding tool; see collision.
    broader: organisation
    related: [agent, room]
    collision: {host_tool: "agent teams = coordinated sessions"}
  front-agent:
    id: front-agent
    tier: entry
    pref:   {everyday: secretary, technical: front agent, business: chief of staff}
    alt:    {everyday: [assistant, dispatcher]}
    definition: The one you talk to; it passes work to everyone else and does none itself.
  agent:
    id: agent
    tier: entry
    pref:   {everyday: agent, technical: sub-agent}
    alt:    {everyday: [helper, worker]}
  room:
    id: room
    tier: entry
    pref:   {everyday: room, technical: session}
    alt:    {everyday: [chat, conversation]}
    definition: A running conversation with one of them that keeps its memory.
history:
  - {concept: team, change: "alt 'department' added", why: "unresolved utterance logged", date: 2026-12-04}
```

The business and technical equivalents are carried by the same concept ids, so a consultant deploying it for a client can switch the default register without touching code. A JSON-LD export is a mechanical mapping (pref to `skos:prefLabel` with a tagged language, alt to `skos:altLabel`, hidden to `skos:hiddenLabel`, definition and scope_note to the same-named SKOS notes) [1].

## 3. Synonym resolution in voice and natural-language interfaces

| System | Mechanism | Ambiguity | Source |
|---|---|---|---|
| Alexa custom slot types | Each value has a canonical name, optional synonyms and a stable id; code should branch on the id, not on the word spoken | Several candidates can come back, ordered most to least likely; the first is the best match; Alexa does not ask the user on its own, the skill must do so (e.g. an elicit-slot directive in Amazon's Pet Match sample) | [6][9] |
| Dialogflow ES custom entities | Map entity: reference value plus synonyms; the reference value is automatically a synonym | Fuzzy matching, when on, makes word order irrelevant in a value or synonym (it is not documented there as typo tolerance); automated expansion can recognise unlisted values but "doesn't guarantee" extraction | [7][19] |
| Rasa | Synonyms map an extracted entity to a normalised value; lookup tables are case-insensitive regex lists | Forum reports: unlisted variants are missed, so list every form including typos | [8][20] |
| Speech-to-text phrase hints | A phrase set biases recognition toward expected words ("weather" not "whether") | Higher boost raises false positives | [21] |

Reading across (my synthesis). All three store the same triple (canonical value, id, synonyms) that section 2 holds, so the vocabulary file can be compiled into any of them; none does the work of deciding. Synonym lists are exact, so coverage comes from logging misses [8][20]. Spoken input adds a layer SKOS lacks: the recogniser may mishear "team" or "room", which is what hidden labels and phrase hints are for [1][21].

On ambiguity, the sources support asking back but caution on its cost: Microsoft says disambiguation adds turns and too many clarifying questions frustrate users, suggests removing overlapping trigger phrases and treating frequent "did you mean" as a sign of overlap [10][22]. Pearl's "Springfield" case (as summarised by a search result, not read in full) shows the better design asks one narrowing question and offers a choice [23]. Recommended resolver (my design):

1. Exact alias (any register, case and punctuation folded): act, and echo the canonical everyday label.
2. Fuzzy match (edit distance and word-order-free); one candidate clearly ahead: act, echo, and log the alias as a candidate.
3. Two candidates close: ask once, as A or B ("marketing team or marketing room?").
4. None: offer the entry-tier list; log the utterance.
5. Any step whose action is hard to undo (start work, send, spend) confirms regardless.

The margin and edit-distance cut-offs are not in any source; set them from the regression set (estimate: start strict, loosen with evidence).

## 4. Registers, audiences, personas

- **Plain language.** The US government's guide describes content "clear and easy to understand" and ties it to the Plain Writing Act's requirement that public-facing content be written for its specific audience [24]. ISO 24495-1:2023 is the international standard; the full text is paywalled and ISO's page refused automated access (HTTP 403), so I rely on secondary listings: it covers governing principles and guidelines, with four principles (readers get what they need, find it, understand it, use it) [25]. Its audience-first stance matches this problem; I cannot quote its clauses.
- **Use the user's words.** NN/g: "The design should speak the users' language"; never assume your words match theirs [12]. The same page's consistency heuristic ("users should not have to wonder whether different words ... mean the same thing") argues for one preferred label per concept within a register [12].
- **Technical terms are not forbidden.** GOV.UK: technical terms "are not jargon" if explained the first time; metaphors "lead to slower comprehension" [13]. This cuts both ways for equerry: "room" and "department" are metaphors, so each needs a one-line definition at the entry tier, and the test below must show the metaphor is understood before it ships.
- **Voice and tone.** Mailchimp: "the same voice all the time, but your tone changes"; adjust to the reader's state; clarity before entertainment [14]. Map: voice is the stable vocabulary; the register is the part that changes by audience.
- **Personas.** NN/g defines a persona as a fictional but research-grounded description, useful as shared shorthand, and warns against irrelevant detail and against using personas instead of tests [26]. Suggested four register profiles (invented, to be confirmed by research with real users): a non-technical founder (everyday register, metaphors defined, no technical labels shown), a developer (technical register, ids visible), a corporate manager (business register: function, business unit, chief of staff), and a consultant deploying it for a client (business register by default, plus a client-vocabulary overlay and the technical register on demand for hand-over). The profile sets the default register; every alias of every register resolves for everyone, since people mix registers.
- **Findability testing.** Open card sorting shows how people group and name things; its labels need not be final; tree testing is better for evaluating a navigation structure [27]. Plan: open sort on the entry concepts, tree test on the tasks ("connect me to marketing", "what is it working on"). Whether language-model personas can stand in for participants is an open question I did not research; label any such run as synthetic.

## 5. Keeping it small and evolvable

- **Why aliases, not more concepts.** Spontaneous naming varies so much (agreement under 0.20 [11]) that no single label works; Furnas et al. reported single-word access failing in 80 to 90 percent of cases and proposed unlimited aliasing [11] (second-hand figures from the abstract and citing papers; the paper is paywalled). Aliases cost nothing to the learner; new concepts do.
- **How many concepts.** Working memory: Cowan argues the evidence supports about four chunks, against Miller's 1956 "seven, plus or minus two" [15]. Hick's law says choice time grows with the number and complexity of options [28]; it concerns reaction time on choices, not vocabulary learning, so it does not set a vocabulary size. I found no study giving a learnable glossary size; treat any number as an estimate. My estimate: entry tier at most about seven concepts, grouped so no more than four are new at a time; the rest appear when first needed (progressive disclosure, the same "introduce features gradually" idea [28]).
- **Governance** (my design, with the standard mechanics cited). One owner (the principal's front agent proposes, the principal approves). Add a label when a logged utterance failed to resolve, never from the designer's imagination alone [11][13]. Add a concept only when two audiences need different handling. Retire by demoting a preferred label to an alternative or hidden label, with a history note recording date and reason [3]; SKOS gives the note, not the procedure [3]. Keep a regression file of utterance-to-concept cases and run it on every vocabulary change; this also catches overlaps, the problem Microsoft's "did you mean" metric surfaces [10].

## Standard terminology

Controlled vocabulary; thesaurus; concept scheme; preferred term / non-preferred term; alternative label; hidden label; scope note; equivalence, hierarchical and associative relationships; ubiquitous language; bounded context; context map; anti-corruption layer (Evans's translation layer, a pattern name I did not find in the excerpt I read, see [4] for "translation layer"); polyseme; entity resolution; slot / entity, synonym, reference value; intent disambiguation, "did you mean", fallback; fuzzy matching; speech adaptation (phrase hints, biasing); information architecture, card sorting, tree testing; plain language; voice and tone; persona; progressive disclosure; controlled natural language (the adjacent field of restricted writing for humans and machines, which I did not research).

## Not asked, but important

1. **Platform collisions.** Host tools already use "agent teams", "subagent", "session", "skill" [17]. Audit every entry term against them before freezing, and record each hit as a collision.
2. **Speech is the dominant channel,** so a label is also a sound: avoid near-homophones across entry concepts and test the labels through the recogniser, not just on paper [21].
3. **Echo is part of the vocabulary.** Replies using the resolved label teach the principal the canonical term without a lesson (my inference from [4] and [14]).
4. **Language dimension.** The principal or a client may speak another language; the register-and-language key in section 2 extends without redesign, as SKOS was built for multilingual labels [1][18].
5. **The vocabulary file is private data once it holds real aliases,** since aliases come from the principal's own speech; keep the schema and linter public and the instance private, as the earlier report advises.
6. **Not verified:** Vernon's glossary advice, ANSI/NISO Z39.19 text, ISO 24495-1 clauses, RFC 5646 details, Pearl's text, and any study of terminology size. Queries not run: none refused; these were left for want of an open address or budget.

## REFERENCES

1. W3C. [SKOS Simple Knowledge Organization System Reference](https://www.w3.org/TR/skos-reference/). W3C Recommendation, 2009. Sections 4.1, 5.1, 5.4, 8.1 (read to character 100000 of 145377).
2. ISO. [ISO 25964-1:2011 Thesauri and interoperability with other vocabularies, Part 1](https://www.iso.org/standard/53657.html). Via NISO: [ISO 25964](https://www.niso.org/standards-committees/iso-25964).
3. W3C. [SKOS Primer](https://www.w3.org/TR/skos-primer/). Sections 2.2, 2.4, 3.1, 4.2.
4. Evans E. [Domain-Driven Design Reference: Definitions and Pattern Summaries](https://www.domainlanguage.com/wp-content/uploads/2016/05/DDD_Reference_2015-03.pdf). Dog Ear Publishing; 2015. Chapters "Ubiquitous Language", "Bounded Context" (text extracted locally with pdftotext).
5. Fowler M. [Bounded Context](https://martinfowler.com/bliki/BoundedContext.html). Bliki.
6. Amazon. [Entity Resolution for Custom Slot Types](https://developer.amazon.com/en-US/docs/alexa/custom-skills/entity-resolution-for-custom-slot-types.html). Alexa Skills Kit documentation.
7. Google Cloud. [Dialogflow ES: Custom entities](https://docs.cloud.google.com/dialogflow/es/docs/entities-custom).
8. Rasa. [Training data format: synonyms and lookup tables](https://rasa.com/docs/rasa/training-data-format/).
9. Amazon. [Alexa skill teardown: understanding entity resolution with Pet Match](https://developer.amazon.com/blogs/alexa/post/cfbd2f5e-c72f-4b03-8040-8628bbca204c/alexa-skill-teardown-understanding-entity-resolution-with-pet-match). Seen as a search result, not opened.
10. Microsoft. [Topic authoring best practices, Copilot Studio](https://learn.microsoft.com/en-us/microsoft-copilot-studio/guidance/topic-authoring-best-practices) (the disambiguation page requested returned this one; the "too many questions" claim is from search result text for [22]).
11. Furnas GW, Landauer TK, Gomez LM, Dumais ST. The vocabulary problem in human-system communication. Commun ACM 1987;30(11):964-971. Abstract and citing papers via [search result](https://dblp1.uni-trier.de/rec/journals/cacm/FurnasLGD87.html); full text not read.
12. Nielsen Norman Group. [10 Usability Heuristics for User Interface Design](https://www.nngroup.com/articles/ten-usability-heuristics/).
13. GOV.UK. [A to Z style guide](https://guidance.publishing.service.gov.uk/writing-to-gov-uk-standards/style-guides/a-to-z-style-guide/).
14. Mailchimp. [Voice and Tone, Content Style Guide](https://styleguide.mailchimp.com/voice-and-tone/).
15. Cowan N. [The magical number 4 in short-term memory](https://pubmed.ncbi.nlm.nih.gov/11515286/). Behav Brain Sci 2001;24:87-114. From abstract and search summary; Miller's rhetorical-device remark is from a related abstract, not read in the original.
16. Fowler M. [Ubiquitous Language](https://martinfowler.com/bliki/UbiquitousLanguage.html). Bliki.
17. Anthropic. [Create custom subagents, Claude Code documentation](https://code.claude.com/docs/en/sub-agents).
18. NISO/ISO 25964 summary: [ISO 25964 overview](https://niso.org/schemas/iso25964) and [ANSI preview of Part 1](https://webstore.ansi.org/preview-pages/ISO/preview_ISO+25964-1-2011.pdf), seen as search results.
19. Google Cloud. [Dialogflow ES: Entity options](https://docs.cloud.google.com/dialogflow/es/docs/entities-options).
20. Rasa community. [Entity synonyms threads](https://forum.rasa.com/t/entitysynonymmapper-is-not-working/29766) and [component reference](https://rasa.com/docs/rasa/reference/rasa/nlu/extractors/entity_synonyms), seen as search results.
21. Google Cloud. [Speech-to-Text: Improve transcription with model adaptation](https://docs.cloud.google.com/speech-to-text/docs/adaptation-model).
22. Microsoft. [Disambiguate customer intent](https://learn.microsoft.com/en-us/microsoft-copilot-studio/guidance/cux-disambiguate-intent). Search result summary only.
23. Pearl C. Designing Voice User Interfaces. O'Reilly; 2016. "Springfield" example via [UXmatters summary list](https://uxmatters.com/mt/archives/2018/01/designing-voice-user-interfaces.php) as returned by search; not read.
24. Digital.gov. [Plain language guide](https://digital.gov/guides/plain-language) (redirected from plainlanguage.gov).
25. ISO. [ISO 24495-1:2023 Plain language, Part 1](https://www.iso.org/standard/78907.html) (HTTP 403 to automated fetch); content via [AccessibleEU listing](https://accessible-eu-centre.ec.europa.eu/content-corner/digital-library/iso-24495-12023-plain-language-part-1-governing-principles-and-guidelines_en) and search results.
26. Nielsen Norman Group. [Personas Make Users Memorable for Product Team Members](https://www.nngroup.com/articles/persona/).
27. Nielsen Norman Group. [Card Sorting: Definition](https://www.nngroup.com/articles/card-sorting-definition/).
28. Laws of UX. [Hick's Law](https://lawsofux.com/hicks-law/). A secondary source; Hick 1952 not read.

## Reference check (2026-12-04)

Each summary-cited reference was opened by URL and compared with the sentence citing it. No searches were run.

[1] ok (one prefLabel per language tag, hidden labels, exact/close/broadMatch; first 100000 of 145377 characters read)
[2] ok | ISO page returned 403; NISO page confirms scope and the data model for exchange; the "confirmed current in 2022" claim not re-checked
[3] ok (scope note vs definition, altLabel must differ from prefLabel, changeNote and historyNote)
[4] ok (the phrase "Translation blunts communication" found in the PDF text; the web fetch itself could not read the PDF)
[5] ok (polysemes, "meter" example, mappings between contexts)
[6] ok (canonical value, synonyms, matches ordered best first)
[7] ok (reference value plus synonyms)
[8] ok (synonyms normalise to a canonical value)
[9] ok (several candidates returned, the developer disambiguates by re-eliciting the slot)
[10] fixed: the page supports only "did you mean" prompts revealing overlap; the "too many clarifying questions frustrate users" claim is now marked unverified in the summary
[11] unverified: dblp record blocked automated access and the ACM page returned 403; the "less than 20 percent" and "unlimited aliasing" claims rest on memory and search snippets
[12] ok (heuristic "Match between system and the real world")
[13] ok (quote is under the "fine" entry, not a separate "civil penalty" entry)
[14] ok ("Our voice doesn't change much from day to day, but our tone changes all the time")
[15] unverified: PubMed and Cambridge pages blocked automated access; the "about four chunks" and Miller remarks not re-read
[22] unverified: the URL resolved to the topic-authoring page [10], which lacks the claim
