# NB09 — Model Validation, Uncertainty and Robustness Report

Generated (UTC): 2026-12-11 13:19:07

## Scope

This report consolidates exported NB03 metrics and figures, NB06 integration sensitivity summaries, NB08 climate diagnostics, and calibrated-member disagreement rasters. It distinguishes imported summaries from analyses that cannot be replayed because row-level scores, fold assignments or dated event records are not exported.

## Individual hazard results

| Hazard | NB03 selected model | Base-algorithm spatial CV AUC | Base-algorithm random CV AUC | Spatial holdout AUC | PR-AUC | Test n | Sample prevalence |
|---|---|---:|---:|---:|---:|---:|---:|
| Flood | XGBoost (calibrated) | 0.988 | 0.995 | 0.997 | 0.998 | 1690 | 0.615 |
| Landslide | Soft voting (validation-weighted) | — | — | 0.685 | 0.306 | 306 | 0.170 |

For the six individual algorithms with matched aggregate results, random-split ROC-AUC exceeds spatial-block CV ROC-AUC for both hazards. The selected landslide soft-voting model has no exported fold-level score, so no selected-ensemble CV estimate is claimed. Spatial validation is the more conservative estimate of geographic generalisation. Holdout metrics evaluate map-derived candidate labels against sampled background, not independently verified real-world events. Precision, PR-AUC, Brier score and calibration are conditional on the case-control sampling prevalence and should not be read as landscape event probabilities.

The eight-algorithm audit shows four planned algorithms present in pipeline output. The pipeline also evaluates Logistic Regression and LightGBM, which are outside the named eight-algorithm plan. Missing planned methods are not assigned performance scores.

## Bootstrap and calibration

The supplied test ROC-AUC intervals use 500 bootstrap resamples of individual rows, not independent spatial blocks; spatial dependence may make them too narrow. Calibration summaries include Brier and log-loss comparisons. NB03 held-out curves, confusion matrices and calibration plots are copied into NB09 with provenance; reliability bins are not regenerated without row-level scores.

## Integrated-risk robustness

NB06 reports one-at-a-time sensitivity: Spearman=0.969–1.000; top-decile overlap=0.785–1.000. Hazard-weight sweep: rank correlation vs equal weights=0.728–1.000; fusion method comparison: fusion method rank correlation=0.972–0.991. District ranking outputs compare 14 districts across seven methods. These summarize stability of the current relative screening index and do not validate it against independent disaster impacts, losses or complete vulnerability data.

## Spatial model disagreement

Flood and landslide calibrated-member standard-deviation rasters are mapped and summarized in tables/spatial_model_disagreement_summary.csv. They show disagreement among ensemble members only and omit label, sampling, data, spatial-design and other uncertainty components.

## Analyses unavailable from current exports

- Independent row-level ROC/PR, confusion-matrix and reliability-bin recomputation: NB03 score vectors are not exported.
- Independent fold leakage replay: the exact sample-to-fold/block mapping is not exported.
- Alternative spatial block-size comparison and fold-wise feature-importance stability: no result tables are available.
- Equivalent supervised validation for drought, wildfire, heatwave and coastal erosion: verified dated event inventories are missing.
- Event/temporal holdout and confirmed cascade sequences: event dates and independently linked parent-child records are insufficient.
- External impact validation for integrated risk: no independent disaster-loss target is available.

## Climate multiple testing

NB08 trend diagnostics are Benjamini–Hochberg adjusted within the exported trend family. The short and heterogeneous time series remain exploratory and do not support climate attribution.

## Overall assessment

Current evidence supports a hazard-specific exploratory assessment: flood candidate-label discrimination is high on the reported spatial holdout, while landslide discrimination is more modest and uncertain. Spatially separated validation is more conservative than random CV. Integrated-risk method agreement and ensemble-member disagreement add context but do not remove limitations from incomplete labels, background sampling, absent impact validation or short temporal coverage. Report results as susceptibility and screening evidence, not validated probabilities or a validated risk forecast.

See tables/nb09_visualisation_catalogue.csv for generated and imported artifacts and tables/nb09_analysis_readiness.csv for evidence gates.
