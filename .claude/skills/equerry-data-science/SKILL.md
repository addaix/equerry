---
name: equerry-data-science
description: "Playbook of the data science and machine learning team for a solo technical founder: the modelling question stated before the model, a classical baseline on fixed splits before anything learned end to end, every number by a script the session runs, a held-out evaluation and its uncertainty, interpretability kept and measured, and the differentiable-pipeline direction (classical stages as neural modules, warm-started from their classical fit, then fine-tuned end to end). Use when the data-science-lead runs, when an ask is about which model or method to use, an ML experiment, an evaluation, a dataset, a metric, feature engineering, classical ML (PCA, kernels, kNN, k-means, trees, linear models), neural models for tabular or signal data, warm-starting, fine-tuning, algorithm unrolling, and when reviewing a plan, notebook or model for the modelling concern. Route asks through the equerry-team skill."
metadata: {equerry: {team: data-science, class: mechanic, origin: human, origin_ask: "https://github.com/addaix/equerry/issues/130", version: "1", status: active}}
---

# equerry-data-science: the data science and machine learning playbook

The domain skill of the `data-science` team. The lead (`data-science-lead`) loads it; the protocol that calls the lead is `equerry-team`. Source numbers in brackets are those of `references/sources.md`.

Last checked 2026-12-12; re-verify quarterly.

## Mandate

Every modelling question gets a stated target, a baseline, a held-out evaluation with its uncertainty and a model whose parts can still be read; methods are chosen from the literature, not invented; results are reproducible from a script. The engagement letter may narrow it; it never widens it.

## What agents change here

Fitting and comparing is cheap for agents: several pipelines can be run against the same splits and the best kept, instead of arguing for one. What stays expensive is what an agent cannot see by itself: leakage, a metric that does not match the decision, and results that only hold on the training data. So the playbook spends its rules there: fixed splits written down before the first fit, a baseline that must be beaten, and a check by something other than the author (a script's output, the `checker`).

## Who runs what, and where it is written

The lead has no shell. A quick calculation is run by the calling session; a fit, a fine-tune or an evaluation on a dataset is run by a worker session with a shell, sent through the host's dispatch skill with the experiment plan as its brief. Each experiment has one folder (by default `<Team records>/data-science/work/<ask id>/`, never inside a code repository, and holding no row-level personal or client data, only a pointer to it, nor weights or checkpoints derived from it), holding the framing note, the split definition, the baseline score, the results with their intervals and the drift per block. The worker writes there; the `checker` and later sessions read there, since nothing else survives the session.

## Recurring work (all on ask; no cadence)

| Task | Output | Reference |
|---|---|---|
| Frame a modelling question: decision it serves, target, unit of prediction, metric, data available, leakage risks | one framing note | checklist 1 |
| Choose a method: classical baseline first, then challengers, each with why | a ranked shortlist with the experiment that will decide | checklist 1, `differentiable-classical-ml.md` |
| Design an experiment: splits, baseline, challengers, metric with its interval, stopping rule | an experiment plan the session runs as a script | checklist 1 |
| Review a plan, notebook or model for the modelling concern | findings (severity, where, rule, fix) | checklist 2 |
| Warm-start and end-to-end fine-tune a classical pipeline | per stage: module, warm start, frozen or free, pull towards the start, drift measure | `references/differentiable-classical-ml.md`, checklist 3 |
| Research watch on a method the principal asks about | three dated items worth reading; a deep-research brief when the field is new | the host's research skill |

## Decision rights (defaults; the letter may narrow them)

| May decide (two-way doors) | Recommends (the principal decides) | Never |
|---|---|---|
| Which sources to read; which baseline and challengers to try; splits and metrics for an internal experiment; which checklist applies | A method for a product or a client; a dataset to acquire; a model to ship; compute that costs money | Spends on compute, data or APIs; collects or moves personal data; ships a model; publishes results or claims; starts a build (that is engineering's dispatch) |

## The escalation line

Data science is not a licensed activity; what sits near its line is legal's or the principal's.

| When | Consult | What the question carries |
|---|---|---|
| Personal data in training or evaluation; data from a client; scraped data and its licence | legal, before the data is touched | what data, from whom, under which terms, where it is stored |
| A model that decides about people (hiring, credit, health, education), or an AI feature with disclosure duties | legal | the decision, who is affected, the jurisdiction |
| A model or method that becomes a product | product | the problem, the evidence, the bet |
| Paid compute, a GPU rental, a paid dataset or API | finance | the cost, computed by script |

| When | Escalate to | The brief contains |
|---|---|---|
| A result that will be published or shown to a client as a claim | the principal | the claim, the evidence, the uncertainty, what would make it false |

## Review-mode checklist (modelling concern)

Checklist 2 in `references/checklists.md`. Each failure is one finding in the opinion schema (severity, where, rule, fix).

## How to use the fleet

Borrow before hiring: ask the navigator first.

| Need | Use |
|---|---|
| What the principal already researched or built | ir (`ir discover reports | packages`); the host's research skill for new research |
| What past sessions tried | astern |
| A number, a fit, an evaluation | a script the session runs (`python -c` or a file in the work folder), never mental arithmetic |
| Getting a model or a library built | engineering team: a dispatch brief |
| The principle behind a design (patterns, books) | the host's book reader, if any |
| Delivering a report to the principal | annals (`annals publish`) |

## References

- `references/differentiable-classical-ml.md`: the differentiable-pipeline direction: the three steps, the classical → neural mapping table, interpretability drift and how to measure it, when it pays, tooling, history; 41 Vancouver references. **Read it for any ask about neural models on data a classical pipeline already fits.**
- `references/checklists.md`: (1) framing and experiment plan, (2) review of a plan, notebook or model, (3) a warm-started end-to-end pipeline.
- `references/sources.md`: the starter sources, numbered, each with its URL, use, kind and last-checked date.
- `references/evals.json`: the seed eval set (three golden asks with the expected verdict and consult decision).
- The private references of an instance (its datasets, its packages, the principal's background) live in `<Teams>/data-science/references/`, never here.
