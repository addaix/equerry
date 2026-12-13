# Data science checklists

Each checklist is something the `checker` sub-agent can verify a deliverable against: every item is a yes or no with the evidence that makes it yes. Numbers in brackets point to `sources.md`; numbers in braces point to the REFERENCES of `differentiable-classical-ml.md`. Last checked 2026-12-12.

## 1. Framing and experiment plan

- [ ] **Decision**: the decision the model serves, and what changes if it is right or wrong.
- [ ] **Target and unit**: what is predicted, for which unit (a row, a user, a session, a time step), at which moment, with which information available then.
- [ ] **Metric**: one primary metric that matches the decision's costs, plus its interval, computed by script: a bootstrap of the test rows, or nested cross-validation (the naive cross-validation interval covers less than stated [5]).
- [ ] **Splits written before the first fit**: train, validation, test; grouped or time-ordered when rows are not independent; the test set touched once [1].
- [ ] **Leakage listed**: features computed after the prediction moment, duplicates across splits, preprocessing fitted on all data (fit every transform inside the pipeline, on training folds only [2]).
- [ ] **Baseline**: a trivial one (majority, mean, last value) and a classical one (linear or tree ensemble), on the same splits.
- [ ] **Challengers**: each with why it might win; how many will be tried (more tries need a held-out set untouched by the choice).
- [ ] **Stopping rule**: what result ends the experiment, either way.
- [ ] **Data terms**: where the data came from and under which terms; personal or client data routed to legal first.
- [ ] **Written down**: the framing, the split definition (seed, grouping, file or query) and the baseline score are in the experiment folder before the first challenger is fitted; the worker that runs the fits is named.

## 2. Review of a plan, notebook or model (modelling concern)

1. **Question before model.** The decision and target are stated before the method.
2. **Baseline present.** A classical baseline on the same splits; the challenger's gain is the paired difference on the same test rows (a paired bootstrap, or the corrected resampled t-test over repeated splits [6]) and its interval excludes zero, never two separate intervals compared.
3. **No leakage.** Transforms fitted inside cross-validation; no future information; no duplicates across splits.
4. **Uncertainty reported.** Every headline number has an interval (a bootstrap of the test rows, or nested cross-validation); a spread over seeds is not one.
5. **Held-out, once.** The test set was not used to choose anything.
6. **Classical start considered.** A neural model trained from scratch on data a classical pipeline already fits is a finding: "no classical baseline and no warm start" (`differentiable-classical-ml.md` §4).
7. **Interpretability kept or declared.** What each part of the model means is stated, or the loss of it is declared and justified.
8. **Reproducible.** Seeds, versions and the script that produced each number are named.
9. **Data terms routed.** Personal, client or scraped data has a legal consult on record.

## 3. A warm-started, end-to-end fine-tuned pipeline

After `differentiable-classical-ml.md` §1 to §4.

- [ ] **Classical fit first**: each stage fitted classically; its test score recorded as the baseline.
- [ ] **Mapping per stage**: the module, the warm start, frozen or free, and the relaxation and its temperature where one is needed (mapping table, §2).
- [ ] **Step-zero equality**: before any training, the module chain reproduces the classical pipeline, or its stated approximation or relaxation (the gap to the original reported), on validation data, within a stated tolerance.
- [ ] **Pull towards the start**: λ for ‖θ − θ₀‖² per free block, or a stated reason for none {30}.
- [ ] **Staged unfreezing**: the order in which blocks are freed and their learning rates.
- [ ] **Tuned on validation, scored on test once**: early stopping, λ, τ and the unfreezing order are chosen on the validation split, never on the training loss (warm starts can generalise worse {37}) and never on the test set, which gives the final score once.
- [ ] **Drift reported per block** beside the gain: principal angles to the PCA subspace, centroid displacement in units of cluster spread, ‖θ − θ₀‖ / ‖θ₀‖.
- [ ] **Verdict as a pair**: gain with its interval, drift per block; a large drift is called a different model.
- [ ] **Tool named**: Hummingbird for an exact tensor copy of fitted trees; hand-written modules otherwise.
