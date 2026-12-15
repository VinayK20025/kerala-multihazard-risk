> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../../feature_study/REPRODUCE.md).

# Feature diagnostics

Descriptive Spearman correlations were computed on a deterministic sample of 10,000 cells across the numeric feature store; 820 feature pairs were saved in `data/derived/phase_ii/diagnostics/feature_pairwise_spearman.parquet`. These diagnostics are not fitted transformations or feature selection. Correlation thresholds are in `config/phase_ii.yaml`.
