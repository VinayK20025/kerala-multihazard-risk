> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../../feature_study/REPRODUCE.md).

# Validation readiness

Five deterministic spatial fold candidates are grouped into 25 km blocks and saved at `data/processed/validation/phase_ii/SPATIAL_BLOCK_FOLDS.parquet`. This is a geographic partition design only; event-wise grouping, spatial exclusion buffers and label independence remain to be verified. Candidate event partitions are retained as holdout candidates, not independent validation results.
