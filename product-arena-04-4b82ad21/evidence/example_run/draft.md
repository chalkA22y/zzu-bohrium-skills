## 1. Research Background

The concrete problem this paper addresses is: Existing graph models are rarely evaluated under scaffold splits with calibration reported, which leaves unseen-scaffold robustness and uncertainty jointly unaddressed. The background statements below are traceable to supplied sources and establish why this problem remains open. (author synthesis)

Scaffold splits expose generalization failures that random splits can hide [1].

Calibration is rarely reported alongside accuracy in molecular benchmarks [2].

These issues motivate methods that separate representation learning from robust evaluation and that report limitations explicitly.

## 2. Related Work

The cited work is grouped by method route so that studies are compared on the same dimensions rather than listed chronologically.

### deep-learning

This route contains 2 cited work(s).

Grouping basis: canonical method-route lexicon fallback (singleton regroup).

Cited works in this route: [3] Rivera (2021); [4] Berg (2023).

Within this route, the works differ on problem setting, method route, data/evaluation, stated limitation; these dimensions define their trade-offs. (author synthesis)

On problem setting, [3] targets molecular property regression, whereas [4] targets label scarcity.

On the reported evaluation setting, [3] uses random split, one benchmark, MAE, whereas [4] uses random split, three benchmarks, MAE.

On method route, [3] uses graph neural network / message passing, whereas [4] uses self-supervised representation learning.

Their stated limitations differ: [3] reports Evaluation uses random splits only, so unseen-scaffold generalization is not tested; [4] reports Benchmark gains are uneven and sensitive to augmentation, and calibration is not reported.

### empirical-benchmark

This route contains 2 cited work(s).

Grouping basis: canonical method-route lexicon fallback (singleton regroup).

Cited works in this route: [1] Okafor (2022); [5] Laurent (2019).

Within this route, the works differ on problem setting, method route, data/evaluation, stated limitation; these dimensions define their trade-offs. (author synthesis)

On problem setting, [1] targets model evaluation under distribution shift, whereas [5] targets representation choice.

On the reported evaluation setting, [1] uses scaffold split, multiple benchmarks, classification metrics, whereas [5] uses qualitative comparison across studies.

On method route, [1] uses empirical benchmark, whereas [5] uses survey / review.

Their stated limitations differ: [1] reports The benchmark covers classification only and does not evaluate regression calibration; [5] reports Evaluation protocols are inconsistent across the surveyed studies, limiting direct comparison.

### statistical-model

This route contains 1 cited work(s).

Grouping basis: canonical method-route lexicon fallback (singleton regroup).

Only one supplied work falls on this route, so no within-route cross-work comparison is possible; its problem, data/evaluation and stated limitation are recorded in the comparison table instead.

Cited works in this route, in detail:

[2] H. Nakamura, J. Silva (2020), "Uncertainty estimation for molecular property models"; problem: calibration and uncertainty; method route: probabilistic / ensemble uncertainty; data/evaluation: random split, calibration error; stated limitation: Ensemble methods increase training and inference cost, limiting deployment at scale.

## 3. Research Gap

Existing graph models are rarely evaluated under scaffold splits with calibration reported, which leaves unseen-scaffold robustness and uncertainty jointly unaddressed.

This gap is addressed by C1, which states: We propose a scaffold-aware graph encoder that combines message passing with a calibration head. (author synthesis)

Derived from the cited limitation: Evaluation uses random splits only, so unseen-scaffold generalization is not tested. [3]

This gap is addressed by C2, which states: We evaluate the model under both scaffold and random splits on three public benchmarks. (author synthesis)

Derived from the cited limitation: The benchmark covers classification only and does not evaluate regression calibration. [1]

This gap is addressed by C2, which states: We evaluate the model under both scaffold and random splits on three public benchmarks. (author synthesis)

Derived from the cited limitation: It finds that random-split gains often shrink on scaffold splits, but the study is limited to classification tasks. [1]

This gap is addressed by C2, which states: We evaluate the model under both scaffold and random splits on three public benchmarks. (author synthesis)

Derived from the cited limitation: Ensemble methods increase training and inference cost, limiting deployment at scale. [2]

The link between this gap and a specific contribution is not established by the supplied materials and is flagged for author confirmation.

Derived from the cited limitation: Ensembles improve calibration but are expensive to train and deploy. [2]

This gap is addressed by C3, which states: We show that removing the calibration head increases expected calibration error in ablation. (author synthesis)

## 4. Contributions

C1. We propose a scaffold-aware graph encoder that combines message passing with a calibration head. Evidence: Figure 1: "Model architecture Scaffold-aware graph encoder with message passing and a calibration head."; method statement F8: "We propose a scaffold-aware graph encoder that combines message passing over atom and bond features with a calibration head trained on ...".

C2. We evaluate the model under both scaffold and random splits on three public benchmarks. Evidence: Table 1: "Scaffold-split results MAE and expected calibration error on three benchmarks under scaffold split."; reported result F10: "We evaluate on three public molecular benchmarks using scaffold and random splits, and we report mean absolute error and expected ...".

C3. We show that removing the calibration head increases expected calibration error in ablation. Evidence: Table 1: "Scaffold-split results MAE and expected calibration error on three benchmarks under scaffold split."; reported result F12: "The ablation removing the calibration head increases calibration error, which supports the role of that component.".

## References

- [1] L. Okafor, S. Patel. (2022). Scaffold-aware evaluation of graph models for drug discovery. Proceedings of the Example ML Conference. doi:10.5555/example.0002.
- [2] H. Nakamura, J. Silva. (2020). Uncertainty estimation for molecular property models. Example Journal of Cheminformatics. doi:10.5555/example.0003.
- [3] A. Rivera, M. Chen. (2021). Message passing networks for molecular property regression. Journal of Example Chemistry. doi:10.5555/example.0001.
- [4] T. Berg, R. Ali. (2023). Contrastive pretraining for molecular representations. Example Conference on Representation Learning. doi:10.5555/example.0004.
- [5] P. Laurent, K. Ito. (2019). A survey of molecular descriptors and learned representations. Example Reviews in Computational Science. doi:10.5555/example.0005.
