> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../../feature_study/REPRODUCE.md).

# Feature engineering

The shared cell feature store contains 620,877 land-cell rows and 55 columns including coordinates, stable identifiers and 47 registered raster/native-grid features. Terrain features were computed at 30 m before target-grid aggregation. Annual rainfall metrics remain on the native 0.25 degree grid. See `data/metadata/phase_ii/MASTER_FEATURE_DICTIONARY.csv`.

No target labels, normalization fit, learned transformation or final risk score was added.
