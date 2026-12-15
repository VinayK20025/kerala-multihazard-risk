> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../feature_study/REPRODUCE.md).

# Temporal coverage and harmonisation

The file-level temporal registry has 524 rows. Evidence types: `{"unknown": 316, "filename_inferred": 207, "netcdf_coordinate_metadata": 1}`. Years inferred from filenames remain candidates; NetCDF coordinates are retained as source metadata. A single common observation period was not forced because event, seasonal, annual, and multi-year products have different temporal meanings.

Use `data/metadata/TEMPORAL_COVERAGE_MATRIX.csv`, `OBSERVATION_PERIODS.csv`, and `PREDICTOR_TEMPORAL_ELIGIBILITY.parquet` before selecting predictors for any future event-specific analysis. Unknown or post-event predictors are not declared temporally eligible.
