> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../feature_study/REPRODUCE.md).

# Initial repository assessment (historical snapshot)

Repository root: project checkout (local path omitted).

## Pre-existing state

This assessment records the repository state at the beginning of the Phase III preparation work. The current source tree and 36-notebook workflow were added later; statements below about previous modules and notebook availability describe that earlier snapshot, not the current repository.

The project includes existing Kerala state/district GeoPackages, an external source register, and audit manifests. The raster manifest references outputs that were absent during preflight. Existing manifests were therefore treated as claims to verify, not as proof that products exist.

## Runtime and dependencies

Python: `3.13.5 (tags/v3.13.5:6cb20a2, Jun 11 2025, 16:15:46) [MSC v.1943 64 bit (AMD64)]`; logical processors: 16; free disk at preflight: 69.7 GiB. Memory could not be reliably queried.

| package | version |
| --- | --- |
| numpy | 2.5.5 |
| pandas | 3.1.2 |
| geopandas | 1.2.1 |
| rasterio | 1.5.2 |
| rioxarray | 0.25.2 |
| xarray | 2026.12.0 |
| netCDF4 | 1.7.5.1.post1 |
| pyarrow | 26.0.1 |
| pyogrio | 0.13.0 |
| shapely | 2.2.0 |
| PyMuPDF | 2.2 |
| openpyxl | 3.1.5 |
| pytest | 9.2.0 |
| PyYAML | 6.0.4 |
| dask | not installed |
| zarr | not installed |
| pydantic | not installed |

## Data and execution constraints

Raw data occupied 16.41 GiB. ZIP central directories reported 8.31 GiB uncompressed total; no blanket extraction was performed.

The current configuration selects EPSG:32643 and was changed from 5 km to the user-selected 250 m resolution. The manuscript reports a 10 km processing buffer and expected 1192 × 2065 buffered dimensions; these are checked against the selected boundary during grid creation.
