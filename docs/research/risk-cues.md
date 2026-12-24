# Risk cues: how an approval should look, and how often it may look alarming

Written 2026-12-24 for equerry and the approval surfaces around it. A person reads something an agent wants to do, then approves or declines. This report asks which visual cues carry risk quickly and rightly, how fast they wear out, when friction helps, and how rare the strongest look must be. It extends [decision-saturation.md](decision-saturation.md) (blind approval, canaries, budgets) and [briefs-and-attention-triage.md](briefs-and-attention-triage.md) (alarm rates per hour, override rates) and does not repeat them.

**Marks.** `strong`: a meta-analysis, a large field study, or several agreeing experiments. `moderate`: one good experiment, or several small ones that agree. `weak`: small, indirect, or perception only. `folklore`: widely repeated, not supported by what was found. In the references, *full* means the full text was opened and the cited parts read, *abstract* the abstract only, *secondary* seen through another source. No study found tests an expert approving many technical actions a day; carrying these results over to that person is inference throughout.

## 1. Summary and recommendation

1. **Use three looks, spaced far apart**: everyday, look first, stop and read. Readers merge yellow with orange, and "caution" with "warning" [1][2][3]. `strong` for the merging.
2. **Make the everyday look neutral.** Not green, no tick, no padlock: a reassuring mark is read as a verdict on everything [4][5]. Say what was checked, never "safe".
3. **A strong look wears out in about 20 views when it is only a style.** What keeps working is being rare, having a different outline from the everyday page, and being answered in a different way [6][7][8].
4. **Let the friction pass through the deciding fact.** Retyping the key text went from 71% to 87% of people noticing over 20 repeats; a highlight fell from 51% to 14%; a delay from 83% to 60% [6]. An extra click does little [9].
5. **Say the consequence, with names and counts, beside the buttons.** In the study nearest to this case, unsafe approvals of an agent's actions fell from 55% with a conventional prompt to 24% with the full set of additions, ending with the consequence stated against the person's own instruction [10]. `moderate`: 80 people, a preprint.
6. **Show "not known" as its own state, never as calm.** When some items carry warnings, items without one are believed more [11][12].
7. **Ration the strong looks and count them.** About 80/15/5 is the usual target in alarm management. It is a convention; no experiment behind it was found.

## 2. The cues, one by one

| Cue | What it does | Evidence |
|---|---|---|
| Red | Read as the most hazardous colour in every rating study opened [13][2]; more people put on the gloves when the label was red [13] | `strong` for the rating, `moderate` for behaviour |
| Orange against yellow | On a full label the step disappears (5.20 against 5.08 on 9) [2] | `moderate` |
| Yellow as a background | Did worse than grey in a field experiment (53.3% against 58.3% stayed safe) [14] | `strong`, one design |
| Shape | Carries the meaning whatever its colour; Google required that the shape alone tell the level [15] | `strong` in that setting |
| Exclamation triangle | Says "attention", not "how much"; adding it to a strong word raised nothing [3] | `moderate` |
| Merely conspicuous picture | No measurable effect (r = .03); one that means something, r = .23 [16] | `strong` |
| Position | The strongest property of a label in the meta-analysis (r = .32) [16] | `strong`, wide spread between contexts |
| Small badge | Removing one from a browser changed most behaviour not at all [17] | `strong` |
| Bold, larger type | Rated easier to read [18]; no effect on decisions found | `weak` |
| Hard-to-read type, to force care | Nothing gained [19] | `folklore` |
| Monospace or another typeface as a risk cue | No study found | none |
| Motion | Best for being noticed (under 2% missed) [20]; still wears out, and needs an off switch [21] | `strong` for noticing |
| Which button stands out | New text alone: 30.9% to 32.1% stayed safe; with the safe button prominent and the other demoted: 58.3% [14] | `strong` |
| Numbers against words | "Common" or "rare" make people overestimate more than numbers do [22] | `strong` |

Three outcomes must be kept apart: being noticed, being understood, being acted on [23]. A red background with clearer text made people look 2.6 times longer at a warning and changed no decision, in a small sample [24].

**Colour vision, dark mode, small screens.** Red, orange, yellow and green collapse into each other for a common share of men, and to some of them red looks nearly black [25][26]. So word, shape and colour must say the same thing, and the look must survive a greyscale picture. WCAG asks 4.5:1 for text and 3:1 for icons and edges [21]. In dark mode the order reverses: yellow shouts and a mid red sinks, so dark needs its own values. Pale tints are the first thing lost outdoors [27].

**Culture.** Colour and emotion go together much the same way across 30 nations (average r = .88) [28]. Red as bad is weaker in mainland China, not reversed [29]. "Red means luck there, so it does not mean danger" is `folklore`: both meanings live side by side. The larger difference appears when red is set against green, one more reason not to use green for the everyday page.

**Red myths.** "Red impairs thinking" does not survive correction for publication bias [30] and "red makes attractive" shrank to nearly nothing [31][32]. Neither belongs in a design argument.

## 3. Wearing out

Share of people who noticed a changed instruction, computed from the paper's counts (about 105 people per cell) [6]:

| Dialog | 1 view | 3 | 20 | after 150 s of repeats |
|---|---|---|---|---|
| Plain | 47% | 40% | 21% | 7% |
| Highlight on the text | 51% | 46% | 14% | 12% |
| Animation and a delay | 83% | 80% | 60% | 44% |
| Swipe over the key text | 58% | 54% | 55% | 59% |
| Retype the key text | 71% | 76% | 87% | 87% |

- **It spreads to look-alikes.** After 14 everyday notifications, a warning never seen before but similar in look was 2 to 2.6 times more likely to be dismissed [7][8]. People could tell the two apart when asked, and it happened anyway. `strong`
- **A different gesture protects even when the look is the same**: with an ordinary button the warning was 2.8 times more likely to be dismissed after 29 notifications; with a slider there was no significant change [8]. `strong` for one well-controlled experiment.
- **Varying the look slows it**: in a three-week field study people heeded changing warnings 76% of the time and fixed ones 55% after 15 days [33]. `moderate`, seen through a press release.
- **It is not the only cause.** Of over 6,000 people asked while facing a browser warning, no single failure dominated [34]; people who can check a warning against the evidence are less harmed by false ones [35].

## 4. Friction: when it helps, when it backfires

- **Waiting** works at first, then decays; 10 seconds did no better than 5, and the wait cut harmless approvals as much as suspicious ones [36]. A guard of about a second against stray presses is another feature with its own reason [37].
- **Acting on the key text** holds up (section 3). What was typed was the fact that decides the matter. No study was found of typing DELETE or a resource's name on a developer platform: common advice [38][39], plausible, `folklore` as evidence.
- **Hold to confirm, a checkbox, shuffled buttons**: no good evidence either way.
- **Hard stops work and do harm.** In a randomised trial a near-hard stop raised the desired response from 13.5% to 57.2%, and the trial was stopped early because treatment was delayed for four patients [40]. The often-quoted "100% of severe drug alerts accepted" was a stop with no override; the fair comparison is the middle tier, 29% against 10% [41].
- **A frightening dialog that is the same for a trivial and a disastrous target fails.** A maintainer hid a repository with about 54,000 stars believing it was an empty one; the dialog said the right words and gave no count [42]. `weak`, one case, exactly this mechanism.
- **Leave Decline free of friction and in a fixed place.**

## 5. How many at each level

- **The split.** About 80% low, 15% medium, 5% high, with at most a handful above, is the target attributed to ISA-18.2, IEC 62682 and EEMUA 191 [43][44][45]; the standards are paywalled and were not opened. The 1998 survey that fed them gives no such figure and no experiment [46]. `strong` that it is the guidance, `folklore` that 5% is the right number.
- **Left alone, the top level fills.** One plant had 98% of its alarms at top priority before a review [47]; a gas platform had half [48]. `moderate`
- **Count what was shown, not the rules** [43], and define a level by the severity of what happens and the time to stop it [45].
- **Every strong item names something to do** [49]. If there is nothing to check, it does not deserve the look.
- **Rarity has a floor.** If the top level fires once a year its definition may be too strict [46]. `weak`, expert opinion.
- **Rare things are missed more** (7% missed when common, 30% when rare) [50], which seems to argue against rarity. It does not: in those studies the *target* is rare and unmarked. A rare *mark* on a rare danger removes the search. The effect stays in full force for the dangerous item that was given the calm look.
- **Levels creep.** When real threats became rare, people began to call neutral things threatening [51]. Written criteria, not impressions, are the defence, for models that grade as well.

## 6. The two errors

A dangerous item that looks calm meets three effects at once: a rare target is missed, no warning is read as "checked", and nothing slows the hand. A harmless item that looks alarming costs seconds now and credibility later, and so causes the first error over time. No source gives a ratio. Set it as data, visibly, by the person who pays for the error, and compare designs by expected cost under a limit on how often the strong looks may appear, never by accuracy.

## 7. What to show about the consequence

Four dimensions recur across agent-safety, interface and security work [52][53][54]: can it be undone, how far does it reach, what kind of harm, how sure is the reading. Reversibility needs three things together: the prior state recorded, the authority to restore it, and nobody outside having seen it; so a disclosure is never undone [52]. People agreed on reversibility only 55.5% of the time [53], so compute it from facts where possible. Keep reversibility and severity apart: something repairable can still do serious harm.

Two ideas worth taking from existing tools: Terraform shows the *kind* of change as a symbol with its cause beside it [55], and Geist drops its red "cannot be undone" band when the action can be undone [56]. None of the tools whose documentation was read says how often its strongest prompt may appear.

## 8. Not settled

- Nobody has tested risk colouring on an expert who approves many technical actions a day. Expect faster wear than in any study here.
- Evidence on *graded* looks is thin: ratings [1][2], weather briefings, where a colour scale calmed as well as alarmed [57], and hospital alerts [41].
- Specific text helps in the meta-analysis [16] and hardly moved behaviour in the field [14]; it probably helps those who read.
- Not opened: ISO 3864, IEC 60601-1-8 beyond its preview, EEMUA 191, ISA-18.2.

## 9. What this means for the build

1. Three looks at most; red only on the top one; the everyday page neutral.
2. The top look has another outline (what comes first, background, block), a stop shape, and is answered by typing the deciding fact. That step is added to the existing rules, never put in place of one.
3. The strongest cue sits on the consequence, right above the buttons, with names and counts.
4. Not known is shown as not known, and is never calm.
5. The mapping from facts to looks, the words, the colours, the costs of the errors and the budget live in one data file.
6. Count the looks over the items shown, and warn when a strong one is common. Answer by reviewing the rules, never by holding an item's look down.
7. Judge a design by decisions on seeded bad items (canaries, [decision-saturation.md](decision-saturation.md)), not by whether people say it is clearer.

A first implementation is openloops' run-plan page: its [ADR-030](https://github.com/addaix/openloops/blob/main/docs/adr/030-what-is-at-stake-sets-the-look-of-an-approval.md) records the choices, and its `stake_cues` module is separate from the page so that other approval surfaces can use it.

## REFERENCES

1. Chapanis A. Hazards associated with three signal words and four colours on warning signs. Ergonomics, 1994. <https://doi.org/10.1080/00140139408963644> [abstract, through OpenAlex]
2. Gopang MA, Ali TH, Shaikh SA. Exploring Perception of Warning Labels: Insights from Color, Signal Words, and Symbol Evaluation. Safety 10(2):52, 2024. <https://www.mdpi.com/2313-576X/10/2/52> [full]
3. Wogalter MS, Jarrard SW, Simpson SN. Influence of warning label signal words on perceived hazard level. Human Factors, 1994. <https://doi.org/10.1177/001872089403600310> [abstract]
4. von Zezschwitz E, Chen S, Stark E. "It builds trust with the customers": exploring user perceptions of the padlock icon in browser UI. Google Research, 2022 (year from a search summary). <https://cs.brown.edu/courses/csci2390/2024/readings/padlock.pdf>
5. Chromium Blog. An Update on the Lock Icon, 2023. <https://blog.chromium.org/2023/05/an-update-on-lock-icon.html> [full]
6. Bravo-Lillo C, Cranor L, Komanduri S, Schechter S, Sleeper M. Harder to Ignore? Revisiting Pop-Up Fatigue and Approaches to Prevent It. SOUPS 2014. <https://www.usenix.org/system/files/soups14-paper-bravo-lillo.pdf> [full]
7. Vance A, Eargle D, Jenkins JL, Kirwan CB, Anderson BB. The Fog of Warnings: How Non-essential Notifications Blur with Security Warnings. SOUPS 2019. <https://par.nsf.gov/servlets/purl/10176924> [full]
8. Vance A, Eargle D, et al. The Fog of Warnings: How Non-Security-Related Notifications Diminish the Efficacy of Security Warnings. MIS Quarterly 49(4):1357-1384, 2025. <https://hdl.handle.net/10919/140860> [full]
9. Akhawe D, Felt AP. Alice in Warningland: A Large-Scale Field Study of Browser Security Warning Effectiveness. USENIX Security 2013. <https://research.google.com/pubs/archive/41323.pdf> [Tables 1 to 4 only]
10. Hossain SMA, Shayoni RK, Morol MK, Mridha MF. When a permitted action completes a forbidden workflow: designing consequence-oriented approval for LLM agents. arXiv 2611.28454, 2026. <https://arxiv.org/pdf/2611.28454>
11. Pennycook G, Bear A, Collins ET, Rand DG. The implied truth effect. Management Science 2020;66(11):4944-4957 (abstract). <https://dspace.mit.edu/handle/1721.1/130380>
12. MIT News. Report on the implied truth effect, March 2020. <https://news.mit.edu/2020/warning-labels-fake-news-trustworthy-0303>
13. Braun CC, Silver NC. Interaction of signal word and colour on warning labels: differences in perceived hazard and behavioural compliance. Ergonomics, 1995. <https://doi.org/10.1080/00140139508925263> [abstract, through OpenAlex]
14. Felt AP, Ainslie A, Reeder RW, Consolvo S, Thyagaraja S, Bettes A, Harris H, Grimes J. Improving SSL Warnings: Comprehension and Adherence. CHI 2015. <https://research.google.com/pubs/archive/43265.pdf> [full]
15. Felt AP, Reeder RW, Ainslie A, Harris H, Walker M, Thompson C, Acer ME, Morant E, Consolvo S. Rethinking Connection Security Indicators. SOUPS 2016. <https://www.usenix.org/system/files/conference/soups2016/soups2016-paper-porter-felt.pdf> [full]
16. Purmehdi M. Doctoral thesis, HEC Montréal, 2016, first essay (later: Purmehdi M, Legoux R, Carrillat F, Senecal S. The Effectiveness of Warning Labels for Consumers. Journal of Public Policy & Marketing 36(1):36-53, 2017). <https://biblos.hec.ca/biblio/theses/2016no9.pdf> [full thesis; journal article not opened, its numbers may differ]
17. Thompson C, Shelton M, Stark E, Walker M, Schechter E, Felt AP. The Web's Identity Crisis: Understanding the Effectiveness of Website Identity Indicators. USENIX Security 2019. <https://www.usenix.org/system/files/sec19-thompson.pdf> [abstract and parts]
18. Silver NC, Braun CC. Perceived Readability of Warning Labels With Varied Font Sizes and Styles. Safety Science 16, 1993. <https://stars.library.ucf.edu/facultybib1990/914> [abstract]
19. Huff MJ, Maxwell NP, Mitchell A. Distinctive Sans Forgetica font does not benefit memory accuracy in the DRM paradigm. Cognitive Research: Principles and Implications, 2022. <https://doi.org/10.1186/s41235-022-00448-9> [abstract]
20. Bartram L, Ware C, Calvert T. Moticons: detection, distraction and task. International Journal of Human-Computer Studies 58(5):515-545, 2003. <https://www.interruptions.net/literature/Bartram-IJHCS03.pdf> [full]
21. W3C. Understanding WCAG 2.2: use of color (1.4.1), contrast minimum (1.4.3), non-text contrast (1.4.11), pause-stop-hide (2.2.2), three flashes (2.3.1), animation from interactions (2.3.3). <https://www.w3.org/WAI/WCAG22/Understanding/> (each of the six pages opened) [full]
22. Büchter RB, Fechtelpeter D, Knelangen M, Ehrlich M, Waltering A. Words or numbers? Communicating risk of adverse effects in written consumer health information: a systematic review and meta-analysis. BMC Medical Informatics and Decision Making, 2014. <https://doi.org/10.1186/1472-6947-14-76> [abstract]
23. Wogalter MS, Conzola VC, Smith-Jackson TL. Research-based guidelines for warning design and evaluation. Applied Ergonomics 33:219-230, 2002. <https://about.fb.com/wp-content/uploads/2018/04/ArtElevenWogalterNine.pdf> [full]
24. Egelman S, Schechter S. The Importance of Being Earnest [in Security Warnings]. Financial Cryptography 2013. <https://blues.cs.berkeley.edu/wp-content/uploads/2014/07/2-1.pdf> [full]
25. Birch J. Worldwide prevalence of red-green color deficiency. Journal of the Optical Society of America A, 2012. <https://doi.org/10.1364/josaa.29.000313> [abstract]
26. UK Health and Safety Executive. Colour vision examination: a guide for occupational health providers. Guidance Note MS7, third edition. <https://www.hse.gov.uk/PUBNS/ms7.pdf> [full]
27. Nikitenko D, Flatla DR, et al. Seeing Your Screen Outside: Surround Effects on Brightness Discrimination. Graphics Interface 2026. <https://cs.uwaterloo.ca/~dvogel/gi2026/papers/1075b.pdf> [abstract]
28. Jonauskaite D, et al. Universal Patterns in Color-Emotion Associations Are Further Shaped by Linguistic and Geographic Proximity. Psychological Science 31(10):1245-1260, 2020. <https://eprints.whiterose.ac.uk/id/eprint/169496/> [abstract]
29. Kawai C, Zhang Y, Lukács G, Chu W, Zheng C, Gao C, Gozli D, Wang Y, Ansorge U. The good, the bad, and the red: implicit color-valence associations across cultures. Psychological Research 87:704-724, 2022. <https://doi.org/10.1007/s00426-022-01697-5> [full, through Europe PMC]
30. Gnambs T. Limited evidence for the effect of red color on cognitive performance: a meta-analysis. Psychonomic Bulletin & Review, 2020. <https://doi.org/10.3758/s13423-020-01772-1> [full, through Europe PMC]
31. Lehmann GK, Elliot AJ, Calin-Jageman RJ. Meta-Analysis of the Effect of Red on Perceived Attractiveness. Evolutionary Psychology, 2018. <https://doi.org/10.1177/1474704918802412> [abstract]
32. Wagge JR, et al. A Demonstration of the Collaborative Replication and Education Project: Replication Attempts of the Red-Romance Effect. Collabra: Psychology 5(1):5, 2019. <https://doi.org/10.1525/collabra.177> [abstract]
33. Brigham Young University news on Vance A et al. Tuning out security warnings: a longitudinal examination of habituation through fMRI, eye tracking, and field experiments. MIS Quarterly 2018;42(2) (press release opened, paper not). <https://news.byu.edu/news/study-android-users-how-get-people-pay-attention-mobile-security-notifications>
34. Reeder RW et al. An experience sampling study of user reactions to browser warnings in the field. CHI 2018. <https://blues.cs.berkeley.edu/wp-content/uploads/2018/01/chi18-warnings.pdf>
35. Wickens CD et al. False alerts in air traffic control conflict alerting system: is there a "cry wolf" effect? Human Factors 2009;51(4):446-462. <https://doi.org/10.1177/0018720809344720> (abstract, PMID 19899356)
36. Bravo-Lillo C, Cranor LF, Downs J, Komanduri S, Reeder RW, Schechter S, Sleeper M. Your Attention Please: Designing security-decision UIs to make genuine risks harder to ignore. SOUPS 2013. <https://www.microsoft.com/en-us/research/wp-content/uploads/2016/02/a6_Bravo-Lillo.pdf> [full]
37. Ruderman J. Race conditions in security dialogs (with comments), 2004. <https://www.squarefree.com/2004/07/01/race-conditions-in-security-dialogs/>
38. Nielsen Norman Group. Confirmation dialogs can prevent user errors, if not overused. <https://www.nngroup.com/articles/confirmation-dialog/>
39. Cloudscape Design System. Delete with additional confirmation. <https://cloudscape.design/patterns/resource-management/delete/delete-with-additional-confirmation/>
40. Strom BL et al. Unintended effects of a computerized physician order entry nearly hard-stop alert to prevent a drug interaction: a randomized controlled trial. Arch Intern Med 2010;170(17):1578-1583. <https://doi.org/10.1001/archinternmed.2010.324> (abstract, PMID 20876410)
41. Paterno MD et al. Tiering drug-drug interaction alerts by severity increases compliance rates. J Am Med Inform Assoc 2009;16(1):40-46. <https://pmc.ncbi.nlm.nih.gov/articles/PMC2605599/>
42. HTTPie. How we lost 54k GitHub stars, 2022. <https://httpie.io/blog/stardust>
43. Stauffer T. Which measure (rationalized or annunciated) is more important? exida blog, 2020. <https://www.exida.com/Blog/which-measure-rationalized-or-annunciated-is-more-important>
44. IChemE. Alarm management: a practical guide (slides), 6 May 2021. <https://www.icheme.org/media/16019/icheme-alarm-management-practical-guide-06_05_2021.pdf>
45. Electric Power Research Institute. Distributed control system alarm prioritization and standardization guide. Report 3002012970, 2018. <https://restservice.epri.com/publicdownload/000000003002012970/0/Product>
46. Bransby ML, Jenkinson J. The management of alarm systems. HSE Contract Research Report 166/1998. Opened through the Internet Archive copy of <http://www.hse.gov.uk/research/crr_pdf/1998/crr98166.pdf>
47. Reducing false alarms boosts efficiency. Power Engineering (trade article). <https://www.power-eng.com/coal/cover-story-reducing-false-alarms-boosts-efficiency/>
48. Foord AG. Human factors result in alarms and trips failing to achieve the expected risk reduction. IChemE Symposium Series 159, Hazards 24, 2014 (year inferred from the series). <https://www.icheme.org/media/8904/xxiv-paper-08.pdf>
49. Health and Safety Executive (UK). Better alarm handling. Information sheet CHIS6. <https://www.hse.gov.uk/pubns/chis6.pdf>
50. Van Wert MJ, Horowitz TS, Wolfe JM. Even in correctable search, some types of rare targets are frequently missed. Atten Percept Psychophys 2009;71(3):541-553. <https://doi.org/10.3758/APP.71.3.541> (full, PMC2701252). It reports the figures of Wolfe JM, Horowitz TS, Kenner NM. Rare items often missed in visual searches. Nature 2005;435:439-440. <https://doi.org/10.1038/435439a> (abstract)
51. Levari DE et al. Prevalence-induced concept change in human judgment. Science 2018;360:1465-1467. <https://doi.org/10.1126/science.aap8731> (abstract, PMID 29954981)
52. Waghmare D, Sufi S. Can you undo it? Reversibility classes for AI agent actions. arXiv 2611.22075, 2026. <https://arxiv.org/pdf/2611.22075>
53. Zhang ZJ, Schoop E, Nichols J et al. From interaction to impact: towards safer AI agents through understanding and evaluating mobile UI operation impacts. IUI 2025, arXiv 2410.09006. <https://arxiv.org/pdf/2410.09006>
54. OWASP. Risk rating methodology. <https://owasp.org/www-community/OWASP_Risk_Rating_Methodology>
55. HashiCorp. terraform plan command reference. <https://developer.hashicorp.com/terraform/cli/commands/plan>
56. Vercel Geist. Destructive action modal. <https://vercel.com/geist/destructive-action-modal>
57. Gulacsik G, Joslyn SL, Robinson J, Qin C. Do Advisories, Warnings, or Color Coding Matter to Risk Perception and Precautionary Decisions? Weather, Climate, and Society, 2022. <https://doi.org/10.1175/wcas-d-21-0070.1> [abstract; the PDF was refused]
