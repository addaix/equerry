# Data science: starter sources

Kind: primary (the authority itself), secondary (someone describing it), vendor or practitioner. Re-verify quarterly. The method literature for the differentiable-pipeline direction is in `differentiable-classical-ml.md` (its own REFERENCES); these are the general practice sources.

- [1] [Hastie T, Tibshirani R, Friedman J. The Elements of Statistical Learning. 2nd ed. Springer; 2009](https://hastie.su.domains/ElemStatLearn/). For: model assessment and selection, held-out data used once, the bias-variance trade-off, classical methods (ch. 7, and the methods chapters). Kind: primary (textbook, free online). Last checked 2026-12-12.
- [2] [scikit-learn user guide: Common pitfalls and recommended practices](https://scikit-learn.org/stable/common_pitfalls.html). For: data leakage through preprocessing fitted outside cross-validation, controlling randomness; the basis of the leakage items. Kind: primary (the library's own guide). Last checked 2026-12-12.
- [3] [Kapoor S, Narayanan A. Leakage and the reproducibility crisis in machine-learning-based science. Patterns. 2023;4(9):100804](https://doi.org/10.1016/j.patter.2023.100804). For: a taxonomy of leakage and model info sheets. Kind: primary (peer-reviewed). Last checked 2026-12-12.
- [4] [Grinsztajn L, Oyallon E, Varoquaux G. Why do tree-based models still outperform deep learning on typical tabular data? NeurIPS 2022 Datasets and Benchmarks](https://arxiv.org/abs/2207.08815). For: the default that a tuned tree ensemble is the baseline to beat on tabular data. Kind: primary. Last checked 2026-12-12.
- [5] [Bates S, Hastie T, Tibshirani R. Cross-validation: what does it estimate and how well does it do it? J Am Stat Assoc. 2024;119(546):1434-45](https://arxiv.org/abs/2104.00673). For: naive cross-validation intervals are too narrow; nested cross-validation for the interval. Kind: primary (peer-reviewed). Last checked 2026-12-12.
- [6] [Nadeau C, Bengio Y. Inference for the generalization error. Machine Learning. 2003;52(3):239-81](https://doi.org/10.1023/A:1024068626366). For: the corrected resampled t-test when comparing two models over repeated splits. Kind: primary (peer-reviewed). Last checked 2026-12-12.

Borrowed from other teams when an ask crosses into them (read them in that team's `sources.md`): legal's GDPR and AI Act sources; finance's pricing scripts rule.
