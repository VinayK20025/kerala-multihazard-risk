# Validation protocol

1. Freeze and version the event inventory, label code, predictor manifests, configuration and seeds.
2. Define spatial blocks in a projected CRS and preserve identical folds for all model comparisons.
3. Keep preprocessing, feature selection, calibration and threshold selection inside training folds.
4. Retain out-of-fold predictions and fold-level metrics for every hazard and estimator.
5. For external event validation, exclude that event from training-label construction, refit the complete pipeline, and document event-specific sampling.
6. Report sample counts, prevalence, ROC-AUC, precision-recall metrics, calibration, score distributions and uncertainty.
7. Compare fusion against all base learners on identical held-out observations.
8. Ablate predictors involved in label construction or hard-negative selection.
9. Report failed fits and missing predictions explicitly.
10. Distinguish discrimination, thresholded classification, calibration and transfer to an independent event.
