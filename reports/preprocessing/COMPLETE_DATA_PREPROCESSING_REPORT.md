> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../feature_study/REPRODUCE.md).

# Complete data preprocessing report

Run ID: `kerala-prep-20261214T170005Z`; generated `2026-12-14T18:03:21.261750+00:00`.

## Executive summary

The recursive inventory contains 524 files (16.41 GiB) and 417 conservative logical dataset groups. Archive contents were listed and streamed for CRC/size/SHA checks without broad extraction. The only analysis grid created is 250 m in EPSG:32643.

This run establishes inventory, provenance, file-level QA, reference-grid, and readiness products. It does not recreate the manuscript’s trained models, 5 km co-occurrence summaries, weighted risk outputs, or model performance.

## Repository and data inventory

See `00_repository_assessment.md`, `01_inventory_summary.md`, and the master metadata files under `data/metadata/`. Files without source evidence remain unresolved.

## Quality, spatial framework, and time

Format audit record counts: `{"raster": {"readable": 1316}, "vector": {"readable": 59, "requires_manual_review": 3, "partially_verified": 1}, "tabular": {"readable": 81, "unsupported_format": 1}, "netcdf": {"readable": 2}, "documents": {"readable": 25}, "other": {"not_assessed": 94, "corrupt_or_unreadable": 33, "readable": 3}}`. Grid: None × None pixels, None land-mask cells, status `partially_verified`. The reported manuscript dimensions/count are comparison targets, not forced values.

Temporal sources remain separate; filename-derived years are candidates. No shared observation interval was imposed. Native resolutions and incomplete coverage remain in per-source metadata.

## Hazard readiness

Flood and landslide event candidates can support a future inventory comparison, but event geometries and independence from label-construction windows require verification. Coastal flooding remains a deterministic subset in the manuscript’s operational rule, not evidence of a separate marine mechanism. Drought and wildfire files are observation/proxy candidates, not verified occurrence or absence labels. Coastal erosion atlases and shoreline extracts need geospatial and positional-accuracy review. Cyclone tracks remain optional and are not local impact inventories.

## Exposure, vulnerability, and healthcare

Population estimates were aggregated with a sum resampler to the 250 m grid; their source support remains approximately 3 arc-seconds. WorldCover dominant classes were mode-aggregated, with full target land-cell coverage observed for this run. Other infrastructure and socioeconomic files remain candidate indicators until definitions, temporal match, and licensing are verified. Healthcare access was not assigned a direction or substituted for the undocumented `hosp` variable.

## Leakage, validation, interaction, and risk readiness

The leakage matrix records the manuscript’s operational label rules. Flood slope is a direct positive-rule dependency and elevation enters hard-negative selection; predictor ablations were not run. Candidate event partitions are recorded for August 2018 flooding and the 30 July 2024 Wayanad landslide, but no model was refit. Hydrological graph products are withheld unless flow direction and linkage are validated. No event-loss catalogue supports independent expected-loss validation.

Preprocessing establishes input and label provenance only; it does not estimate model metrics, test causal links, or update manuscript claims.

## Reproducibility and limitations

Use `python -m preprocessing_pipeline.cli --config config/preprocessing.yaml --stage all --manuscript <path> --reviews <path> --resume` to rerun the documented stages. Raw input checksums are recorded and rechecked. The current worktree lacks the previously tracked scripts and notebooks; no attempt was made to restore them. The 250 m grid does not increase the effective resolution of coarse climate products.

See `DATASET_GAP_ANALYSIS.md`, `06_cascade_data_readiness.md`, and `07_risk_validation_readiness.md` before future modelling.
