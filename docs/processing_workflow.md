# Preprocessing workflow

This workflow prepares source-aware thematic layers for later modelling. It stops before hazard model training and risk scoring. Never modify inputs under `data/raw/`.

## Environment

From the repository root in Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Pyogrio needs a GDAL build with the OSM PBF driver. MDBTools was used to inspect the Access database and produce an ignored SQLite working copy under `data/interim/hwsd2/`; the distributed MDB remains untouched. The current raw inventory contains the extracted `HWSD2.bil` grid and `.hdr`, `.prj` and `.stx` sidecars; the ZIP archive itself is absent. `process_soil.py` accepts the raw grid or the companion ZIP when available.

## Rebuild outputs

Run the phases in order. Commands resolve paths relative to the repository, and overwrite only generated outputs when `--overwrite` is supplied.

```powershell
python scripts/inventory/generate_dataset_inventory.py
python scripts/inventory/check_dem_tile_overlaps.py
python scripts/preprocessing/prepare_boundaries.py
python scripts/preprocessing/run_raster_processing.py --products dem,worldcover,population,rainfall,drought --overwrite --verbose
python scripts/preprocessing/process_soil.py --overwrite --verbose
python scripts/preprocessing/process_osm.py --overwrite --verbose
python scripts/preprocessing/process_building_coverage.py --overwrite
python scripts/pdf_extraction/process_event_maps.py
python scripts/preprocessing/derive_flood_exposure.py
python scripts/preprocessing/prepare_notebook_datasets.py --verbose
python scripts/visualization/create_preprocessing_maps.py
python scripts/validation/validate_preprocessing_outputs.py
```

The 10 m WorldCover mosaic is large and may take several minutes. Its class summaries report valid-data area and coverage by district. The DEM is clipped at native values; Notebook 02 also contains terrain derivatives under an explicit plausibility override, but DEM source identity and vertical units remain unverified, so these derivatives are provisional. The OSM extraction reads the regional PBF through GDAL and can take several minutes.

`prepare_notebook_datasets.py` supplements the existing products after the state boundary and event layers are ready. It retains annual TerraClimate, ERA5-Land, GPM IMERG, MODIS active-fire, JRC surface-water and GHSL population/built-up inputs at their native grid and mask; it exports IMD daily rainfall and annual summaries to Parquet; and it aggregates Dynamic World dominant class and all nine probabilities to the existing 250 m EPSG:32643 grid. The dominant-class raster covers 43.3% (268,676 cells) and the nine probability bands cover 37.6% (233,314 cells) of in-state 250 m cells; outside-source cells remain NoData. The original probabilities also remain available in the interim virtual mosaic. Rebuild the averaged probability raster with `--include-dynamic-world-probabilities`. It creates a 20 km spatial-block fold index, positive-only 250 m event candidates, and an all-cell predictor Parquet matrix from the aligned `feature_engineered` rasters, Dynamic World class and nine probability bands. Dynamic World aggregation may take several minutes; use `--skip-native` to reuse completed annual layers or `--skip-dynamic-world` to skip that aggregation. Use `--overwrite` only when intentionally rebuilding these generated outputs.

## Product interpretation

- The state boundary is the geoBoundaries ADM1 geometry; district boundaries are from a different source lineage/year, clipped to the state and validated separately.
- Population values remain counts per native cell. Density uses geodesic source-cell area. District counts use pixel-center inclusion and should be compared with independent official totals when available.
- CHIRPS rasters are annual totals on the original 0.05-degree grid. The 2025-minus-2024 difference is a two-year difference, not an anomaly.
- IMD rainfall is daily `mm/day` for 2020-2025 on a 0.25-degree grid. Annual sums are left null for incomplete cell-years, and missing daily values remain null.
- Annual climate, fire, surface-water and GHSL layers retain their source grid. Band descriptions are retained, but exact provider/version and date semantics need confirmation if not recorded in embedded metadata.
- Dynamic World dominant class is mode-aggregated and nine probability bands are averaged to the 250 m project grid. All source probabilities also remain in the interim virtual mosaic. This file's 2024 label is a filename candidate; acquisition dates and composite method are absent.
- Spatial folds assign fixed 20 km grid blocks to five groups; this supports later group-aware splitting but does not guarantee class balance or establish an independent test design.
- Event candidate tables contain only mapped positive cells and source references. Missing/unrecorded cells remain unknown and are not negative labels.
- WorldCover retains the source class codes and nearest-neighbour semantics. No class is inferred for missing coverage.
- HWSD map-unit raster codes join to attributes through `HWSD2_SMU_ID`. D1 continuous fields are share-weighted over soil components; categorical texture, drainage and root-depth fields retain their source classes.
- Drought files are retained as point values without severity labels because dates, units and construction metadata are absent.
- OSM features and metrics reflect mapped volunteered data. Major-road distance is Euclidean distance, not routed accessibility.
- Building footprint coverage is the mapped polygon area allocated to the same 1-km UTM grid; overlapping mapped footprints are summed.
- 2018/2019 flood PDFs and 2018/2019 landslide PDFs support map-derived outputs with explicit positional limitations. Population and OSM exposure summaries retain event identity; road length and building area use 1-km grids weighted by 100-m event-footprint sampling, while facility intersections use a 25 m topology-preserving simplification. Other PDFs remain documentary references where their geometry is insufficient.
- No standalone hydrology source, verified 2013/2020 flood geometry, or coordinate-accurate landslide event inventory was available.

## Audit outputs

`outputs/audit/` contains the raw inventory and JSON metadata, DEM tile overlap checks, boundary validation, per-product processing manifests, PDF/map extraction record, OSM and exposure reports, final validation report and layer catalogue. `data/interim/notebook_datasets/` contains the source mosaic, preparation log and readiness handoff; `data/processed/model_inputs/` contains the spatial fold, positive candidate and predictor matrix tables. `outputs/maps/preprocessing/` contains cartographic layer maps and supported event-exposure overlays. `docs/data_quality_report.md` explains key gaps and limitations. Generated data are excluded from Git by the project ignore rules.
