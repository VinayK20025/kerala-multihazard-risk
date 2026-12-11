# Reproducibility

Each experiment should save the Git commit SHA; Python/package versions; configurations and seeds; source identifiers, URLs, versions, download dates and checksums; boundary/grid and CRS; label and negative-sampling rules; spatial fold assignments; fitted parameters and convergence/failure status; out-of-fold predictions; metrics/calibration/threshold diagnostics; and scripts used to generate figures and maps. The preprocessing validator records package versions, GDAL, processing timestamps and per-layer metadata in its JSON report.

For source-file checksums, run `python scripts/inventory/generate_dataset_inventory.py --checksums`. Processing reports are deterministic with respect to the inputs and configuration, except for generated timestamps and any source refresh. Keep the actual raw source versions and checksums alongside publication artifacts.

Do not commit restricted source data, personal data, API keys, credentials or large rasters. Keep secrets in local environment variables and outside Git.
