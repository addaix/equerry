# Differentiable classical-ML pipelines: warm-start, then fine-tune end to end

**The direction, in one line:** write each step of a classical, interpretable pipeline (scaler, PCA, kernel, linear model, kNN, k-means, tree) as a differentiable module, initialise every module from its classical fit, then train the whole chain by backpropagation so the parts are optimised together, while each part keeps its classical reading.

Read this before any ask that proposes a neural model for tabular or signal data, a pipeline of fitted transforms, or "make this classical model better". Numbers in brackets point to the REFERENCES at the end. Last checked 2026-12-12; the deep-research report that verifies and extends it is named in the team's private references (`<Teams>/data-science/references/README.md` in the instance).

## 1. The three steps

![The three steps: fit classically, map to modules with the same parameters, train the chain pulled towards the start](pipeline.svg)

```text
  fit classically          map to modules             train the chain
  ───────────────          ──────────────             ───────────────
  scaler.fit(X)      ─▶    Affine(μ, σ)         ─┐
  PCA.fit(X)         ─▶    Linear(Wᵀ), frozen?   ├─▶  loss(y, f(X)) + λ·Σ‖θ − θ₀‖²
  kernel / RFF       ─▶    RFF(ω, b)             │     backprop through every module,
  LogReg / LDA       ─▶    Linear + softmax     ─┘     staged unfreezing, held-out check
```

1. **Fit classically.** Each step is fitted the usual way (closed form or a convex solver). This is the baseline and the warm start θ₀.
2. **Map to modules.** Each fitted step becomes a module with the same parameters, so the chain's output equals the classical pipeline's at step zero. Check that equality numerically before training (tolerance 1e-5 on validation data). Where a stage is approximated (random Fourier or Nyström features for a kernel) or relaxed (soft trees, soft kNN at a finite τ), the equality is against the pipeline with that approximation or relaxation, which becomes the baseline, and the tolerance is stated for it; the gap to the original pipeline is reported once.
3. **Train the chain.** Optimise all parameters on the task loss, starting from θ₀. The gain is joint optimisation: PCA picks the directions the downstream model needs, not those of largest variance; the kernel's bandwidth fits the decision boundary, and so on.

**The closest precedent** is a translation of fitted scikit-learn pipelines into networks that were then fine-tuned [1]: warm starts beat cold starts and the best level rose with the data; on its smallest dataset only the most constrained of its four levels of tree parametrisation improved the result. Those levels concern the trees only; for a whole pipeline the dial is §3.

## 2. Classical → neural mapping

| Classical step | Module | Warm start from | Relaxation needed | Notes |
|---|---|---|---|---|
| Standard scaler | fixed affine layer (or batch norm [2], in eval mode with its running statistics set to μ and σ², ε≈0: in training mode it normalises by each batch and breaks the step-zero equality) | μ, σ | none | usually frozen; freeing it changes little |
| Linear / multilinear regression, logistic regression | linear layer (+ sigmoid / softmax) | OLS or ridge coefficients | none | exact equivalence |
| LDA | linear layer; Deep LDA as the end-to-end form [3] | the discriminant directions | none | |
| PCA | linear autoencoder, or a linear layer initialised to the components | the top-k eigenvectors | none | an unregularised linear AE learns the PCA *subspace* only [4]; with L2 regularisation the decoder's left singular vectors are the principal directions [5], and non-uniform L2 recovers them ordered and axis-aligned, though slowly under gradient descent [6] |
| Kernel methods (SVM, kernel ridge, GP) | random Fourier features [7] or Nyström features [8], then a linear layer; deep kernel learning [9]; kernel networks [10] | ω sampled from the kernel's spectrum, bandwidth from the fit | none | RFF makes a kernel machine a two-layer net with trainable frequencies |
| kNN | soft nearest neighbours: attention over stored prototypes [11][12][13] | the training points or a k-means subset | softmax over negative distances, temperature τ | NCA [11] learns the metric end to end |
| k-means | soft k-means / RBF layer [14]; DEC [15] | the fitted centroids | softmax responsibilities, τ | RBF networks have placed their centres by k-means since 1989 [14] (there the centres stay fixed and only the output layer is trained) |
| Decision trees, forests, boosting | soft trees [16], entropy nets [17], neural random forests [18], NODE [19]; Hummingbird's tensor compilation [20] | the fitted splits and leaves | sigmoid at each split, τ | Hummingbird reproduces the fitted model's predictions as tensor ops (to floating-point tolerance), but with every parameter frozen (`requires_grad=False`) and hard comparisons at the splits; making splits trainable needs the soft forms |
| Sorting, ranking, top-k (inside kNN, quantile features) | differentiable sorting [21][22][23] | none | regularised permutation | |
| An iterative solver (ISTA, EM, power iteration) | unrolled layers: one iteration per layer, its constants made trainable [24][25][26][27] | the solver's own constants | none | the named field: algorithm unrolling, deep unfolding |
| A convex optimisation step | an optimisation layer [28][29] | the problem's data | implicit differentiation | |

## 3. Keeping the classical reading (interpretability drift)

Joint training moves parameters away from θ₀, and the classical reading (these are the principal components, these are the class centroids) fades. Four controls, in order of strength:

1. **Freeze** a block (the scaler, often PCA) and train only the rest.
2. **Regularise towards the start**: add λ·‖θ − θ₀‖² (L2-SP [30]; EWC weights it by importance [31]). λ is a dial from "classical" to "free".
3. **Stage the unfreezing**: train the head first, then unfreeze earlier blocks one at a time with smaller learning rates (gradual unfreezing [32]; linear probe then fine-tune [33]).
4. **Measure the drift** and report it beside the score: principal angles between the trained projection and the PCA subspace; centroid displacement in units of cluster spread; weight distance ‖θ − θ₀‖ / ‖θ₀‖ per block.

Early stopping, λ, τ and the unfreezing order are chosen on the validation split; the test set gives the final score once. A result is reported as a pair: the gain on the test set, and the drift per block. A gain bought with large drift is a different model, not a tuned classical one, and is said to be so.

## 4. When it is worth it, and when not

- **Tabular data**: on medium-sized tables (about 10k rows) tuned tree ensembles still beat deep models [34], and no family wins everywhere [35]; on small tables a pretrained tabular foundation model (TabPFN) now beats tuned tree ensembles [36]. Start from the classical pipeline, keep the strongest of these as a second baseline, and treat end-to-end training as a challenger that must beat both on the same splits.
- **Warm starts can generalise worse** than a fresh start: a network trained on part of the data, then trained on further as the data grow, generalises worse than one trained from scratch on all of it [37] (a neural warm start, not a classical one). Use a validation split for early stopping, the pull towards θ₀, and the test set once for the score; never judge on the training loss.
- **Relaxations have a temperature**: too high and the soft model is not the classical one at step zero; too low and gradients vanish. Anneal τ, and check the step-zero equality at the chosen τ.
- **Interpretable by construction** is the other route: neural additive models [38] keep one shape function per feature instead of warm-starting a classical pipeline.
- **Worth it when** the pipeline's stages were fitted to proxy objectives (variance, reconstruction, within-cluster distance) that differ from the task's, when the data are large enough to move many parameters, or when the stages must adapt together to a new domain.

## 5. Tooling

| Need | Use |
|---|---|
| Fitted scikit-learn pipeline (trees included) to PyTorch tensors, same predictions | Microsoft Hummingbird [20] (`hummingbird.ml.convert(model, "torch")`); its parameters come frozen, so set `requires_grad=True` on the linear blocks before training, and replace trees with a soft form |
| Scikit-learn interface over a PyTorch module, for grid search and pipelines | skorch [39] |
| Random Fourier / Nyström features | scikit-learn's `RBFSampler`, `Nystroem` (fit there, copy the weights into a module) |
| Optimisation layers | cvxpylayers [29] |
| Differentiable sorting | torchsort (PyTorch, implements [22]); OTT-JAX's soft sort (implements [21]); diffsort (sorting networks) |
| The field's vocabulary and patterns | differentiable programming [40][41]; algorithm unrolling surveys [25][27] |

## 6. History, in one paragraph

The roots are old: linear autoencoders learn PCA (1989) [4], RBF networks start from k-means (1989) [14], trees become nets (1990) [17], random features make kernels shallow nets (2007) [7]. LISTA (2010) [24] started unrolling a solver into trainable layers; deep unfolding was named in 2014 [26]; the field took its name around 2019 to 2021 (the algorithm-unrolling survey [25]; model-based deep learning [27]). Before that the idea was scattered across signal processing, kernel methods and tabular ML under different names, which is why searches need all of them: differentiable programming, end-to-end pipeline training, algorithm unrolling, deep unfolding, model-based deep learning, informed initialisation, warm starting, hybrid models.

## 7. How the team uses this

- **Review mode:** a plan that trains a neural model from scratch on data a classical pipeline already fits gets the finding "no classical baseline and no warm start" (checklist 2 in `checklists.md`).
- **Advice:** a proposal names, per stage, the module, its warm start, frozen or free, λ, and the drift measure; the session runs the step-zero equality check and the baseline before any training.
- **Build:** a dispatch brief to engineering, never a build by this team.

## REFERENCES

1. Yu GI, Amizadeh S, Kim S, Pagnoni A, Chun BG, Weimer M, et al. Making classical machine learning pipelines differentiable: a neural translation approach. arXiv. 2019. [arXiv:1906.03822](https://arxiv.org/abs/1906.03822)
2. Ioffe S, Szegedy C. Batch normalization: accelerating deep network training by reducing internal covariate shift. In: Proc ICML 2015. PMLR 37:448-56. [arXiv:1502.03167](https://arxiv.org/abs/1502.03167)
3. Dorfer M, Kelz R, Widmer G. Deep linear discriminant analysis. In: ICLR 2016. [arXiv:1511.04707](https://arxiv.org/abs/1511.04707)
4. Baldi P, Hornik K. Neural networks and principal component analysis: learning from examples without local minima. Neural Netw. 1989;2(1):53-8. [doi:10.1016/0893-6080(89)90014-2](https://doi.org/10.1016/0893-6080(89)90014-2)
5. Kunin D, Bloom J, Goeva A, Seed C. Loss landscapes of regularized linear autoencoders. In: Proc ICML 2019. PMLR 97:3560-9. [arXiv:1901.08168](https://arxiv.org/abs/1901.08168)
6. Bao X, Lucas J, Sachdeva S, Grosse R. Regularized linear autoencoders recover the principal components, eventually. In: Advances in Neural Information Processing Systems 33 (NeurIPS 2020). [arXiv:2007.06731](https://arxiv.org/abs/2007.06731)
7. Rahimi A, Recht B. Random features for large-scale kernel machines. In: Advances in Neural Information Processing Systems 20 (NIPS 2007). 2008. [paper](https://papers.nips.cc/paper/3182-random-features-for-large-scale-kernel-machines)
8. Williams CKI, Seeger M. Using the Nyström method to speed up kernel machines. In: Advances in Neural Information Processing Systems 13 (NIPS 2000). 2001. [paper](https://papers.nips.cc/paper/1866-using-the-nystrom-method-to-speed-up-kernel-machines)
9. Wilson AG, Hu Z, Salakhutdinov R, Xing EP. Deep kernel learning. In: Proc AISTATS 2016. PMLR 51:370-8. [paper](https://proceedings.mlr.press/v51/wilson16.html)
10. Mairal J. End-to-end kernel learning with supervised convolutional kernel networks. In: Advances in Neural Information Processing Systems 29 (NIPS 2016). [arXiv:1605.06265](https://arxiv.org/abs/1605.06265)
11. Goldberger J, Roweis S, Hinton G, Salakhutdinov R. Neighbourhood components analysis. In: Advances in Neural Information Processing Systems 17 (NIPS 2004). 2005. [paper](https://papers.nips.cc/paper/2566-neighbourhood-components-analysis)
12. Plötz T, Roth S. Neural nearest neighbors networks. In: Advances in Neural Information Processing Systems 31 (NeurIPS 2018). [arXiv:1810.12575](https://arxiv.org/abs/1810.12575)
13. Snell J, Swersky K, Zemel R. Prototypical networks for few-shot learning. In: Advances in Neural Information Processing Systems 30 (NIPS 2017). [arXiv:1703.05175](https://arxiv.org/abs/1703.05175)
14. Moody J, Darken CJ. Fast learning in networks of locally-tuned processing units. Neural Comput. 1989;1(2):281-94. [doi:10.1162/neco.1989.1.2.281](https://doi.org/10.1162/neco.1989.1.2.281)
15. Xie J, Girshick R, Farhadi A. Unsupervised deep embedding for clustering analysis. In: Proc ICML 2016. PMLR 48:478-87. [arXiv:1511.06335](https://arxiv.org/abs/1511.06335)
16. Irsoy O, Yildiz OT, Alpaydin E. Soft decision trees. In: Proc ICPR 2012. p. 1819-22. Also: Kontschieder P, Fiterau M, Criminisi A, Rota Bulò S. Deep neural decision forests. In: Proc ICCV 2015. p. 1467-75. [doi:10.1109/ICCV.2015.172](https://doi.org/10.1109/ICCV.2015.172)
17. Sethi IK. Entropy nets: from decision trees to neural networks. Proc IEEE. 1990;78(10):1605-13. [doi:10.1109/5.58346](https://doi.org/10.1109/5.58346)
18. Biau G, Scornet E, Welbl J. Neural random forests. Sankhya A. 2019;81(2):347-86. [arXiv:1604.07143](https://arxiv.org/abs/1604.07143)
19. Popov S, Morozov S, Babenko A. Neural oblivious decision ensembles for deep learning on tabular data. In: ICLR 2020. [arXiv:1909.06312](https://arxiv.org/abs/1909.06312)
20. Nakandala S, Saur K, Yu GI, Karanasos K, Curino C, Weimer M, et al. A tensor compiler for unified machine learning prediction serving. In: Proc OSDI 2020. p. 899-917. [paper](https://www.usenix.org/conference/osdi20/presentation/nakandala); code: [microsoft/hummingbird](https://github.com/microsoft/hummingbird)
21. Cuturi M, Teboul O, Vert JP. Differentiable ranks and sorting using optimal transport. In: Advances in Neural Information Processing Systems 32 (NeurIPS 2019). [arXiv:1905.11885](https://arxiv.org/abs/1905.11885)
22. Blondel M, Teboul O, Berthet Q, Djolonga J. Fast differentiable sorting and ranking. In: Proc ICML 2020. PMLR 119:950-9. [arXiv:2002.08871](https://arxiv.org/abs/2002.08871)
23. Grover A, Wang E, Zweig A, Ermon S. Stochastic optimization of sorting networks via continuous relaxations. In: ICLR 2019. [arXiv:1903.08850](https://arxiv.org/abs/1903.08850)
24. Gregor K, LeCun Y. Learning fast approximations of sparse coding. In: Proc ICML 2010. p. 399-406. [paper](https://icml.cc/Conferences/2010/papers/449.pdf)
25. Monga V, Li Y, Eldar YC. Algorithm unrolling: interpretable, efficient deep learning for signal and image processing. IEEE Signal Process Mag. 2021;38(2):18-44. [arXiv:1912.10557](https://arxiv.org/abs/1912.10557)
26. Hershey JR, Le Roux J, Weninger F. Deep unfolding: model-based inspiration of novel deep architectures. arXiv. 2014. [arXiv:1409.2574](https://arxiv.org/abs/1409.2574)
27. Shlezinger N, Whang J, Eldar YC, Dimakis AG. Model-based deep learning. Proc IEEE. 2023;111(5):465-99. [arXiv:2012.08405](https://arxiv.org/abs/2012.08405)
28. Amos B, Kolter JZ. OptNet: differentiable optimization as a layer in neural networks. In: Proc ICML 2017. PMLR 70:136-45. [arXiv:1703.00443](https://arxiv.org/abs/1703.00443)
29. Agrawal A, Amos B, Barratt S, Boyd S, Diamond S, Kolter JZ. Differentiable convex optimization layers. In: Advances in Neural Information Processing Systems 32 (NeurIPS 2019). [arXiv:1910.12430](https://arxiv.org/abs/1910.12430)
30. Li X, Grandvalet Y, Davoine F. Explicit inductive bias for transfer learning with convolutional networks. In: Proc ICML 2018. PMLR 80:2825-34. [arXiv:1802.01483](https://arxiv.org/abs/1802.01483)
31. Kirkpatrick J, Pascanu R, Rabinowitz N, Veness J, Desjardins G, Rusu AA, et al. Overcoming catastrophic forgetting in neural networks. Proc Natl Acad Sci U S A. 2017;114(13):3521-6. [doi:10.1073/pnas.1611835114](https://doi.org/10.1073/pnas.1611835114)
32. Howard J, Ruder S. Universal language model fine-tuning for text classification. In: Proc ACL 2018. p. 328-39. [arXiv:1801.06146](https://arxiv.org/abs/1801.06146)
33. Kumar A, Raghunathan A, Jones R, Ma T, Liang P. Fine-tuning can distort pretrained features and underperform out-of-distribution. In: ICLR 2022. [arXiv:2202.10054](https://arxiv.org/abs/2202.10054)
34. Grinsztajn L, Oyallon E, Varoquaux G. Why do tree-based models still outperform deep learning on typical tabular data? In: NeurIPS 2022 Datasets and Benchmarks. [arXiv:2207.08815](https://arxiv.org/abs/2207.08815)
35. Gorishniy Y, Rubachev I, Khrulkov V, Babenko A. Revisiting deep learning models for tabular data. In: Advances in Neural Information Processing Systems 34 (NeurIPS 2021). [arXiv:2106.11959](https://arxiv.org/abs/2106.11959)
36. Hollmann N, Müller S, Purucker L, Krishnakumar A, Körfer M, Hoo SB, et al. Accurate predictions on small data with a tabular foundation model. Nature. 2025;637(8045):319-26. [doi:10.1038/s41586-024-08328-6](https://doi.org/10.1038/s41586-024-08328-6)
37. Ash JT, Adams RP. On warm-starting neural network training. In: Advances in Neural Information Processing Systems 33 (NeurIPS 2020). [arXiv:1910.08475](https://arxiv.org/abs/1910.08475)
38. Agarwal R, Melnick L, Frosst N, Zhang X, Lengerich B, Caruana R, et al. Neural additive models: interpretable machine learning with neural nets. In: Advances in Neural Information Processing Systems 34 (NeurIPS 2021). [arXiv:2004.13912](https://arxiv.org/abs/2004.13912)
39. skorch: a scikit-learn compatible neural network library that wraps PyTorch. [skorch-dev/skorch](https://github.com/skorch-dev/skorch)
40. Baydin AG, Pearlmutter BA, Radul AA, Siskind JM. Automatic differentiation in machine learning: a survey. J Mach Learn Res. 2018;18(153):1-43. [paper](https://jmlr.org/papers/v18/17-468.html)
41. Blondel M, Roulet V. The elements of differentiable programming. arXiv. 2024. [arXiv:2403.14606](https://arxiv.org/abs/2403.14606)
