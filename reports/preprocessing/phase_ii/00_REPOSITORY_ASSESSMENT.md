> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../../feature_study/REPRODUCE.md).

# Repository assessment

Phase II extended the existing `preprocessing_pipeline` CLI with a separate resumable `phase_ii` stage and a separate run marker. It reused Phase I inventory, grid, population, WorldCover and event-candidate products. The frozen 250 m EPSG:32643 grid is the only analysis grid. Pre-existing tracked deletions/changes were preserved.

Run `kerala-phase-ii-20261214T195012Z` status: `partial_with_documented_scientific_gaps`. New outputs are isolated under `data/interim/phase_ii`, `data/derived/phase_ii`, `data/processed/*/phase_ii`, `data/metadata/phase_ii`, and `reports/preprocessing/phase_ii`.
