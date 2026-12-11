# Kerala Multi-Hazard Risk and Fusion Modelling

A reproducible research codebase for multi-hazard susceptibility, event validation, ensemble fusion, spatial co-occurrence, cascade sensitivity, and risk assessment in Kerala, India.

> Research scaffold: these files do not assert model results, hazard labels, ensemble weights, cascade relationships, or validated risk estimates. Confirm all methods against verified data and implementation.

## Candidate Hazards
Flood, landslide, drought, coastal erosion, cyclone, and wildfire. Confirm final operational definitions and periods against the authoritative methods before training.

## Structure
- `config/`: study area and model settings.
- `data/`: raw, intermediate, processed data and provenance register. Large/restricted data are excluded from Git.
- `notebooks/`: staged analysis workflows.
- `src/`: reusable modules for ingestion, preprocessing, hazard models, fusion, validation, cascade and risk.
- `tests/`: tests.
- `outputs/`: generated metrics, figures, maps and audits.
- `docs/`: methodology and reproducibility protocols.

## Setup
Python 3.10+ recommended.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m pytest
```

## Data policy
Record provider, product/version, dates, native resolution, CRS, licence, download date, checksum and processing. Do not commit raw or restricted NRSC/GSI/NCCR products without confirming redistribution rights. See the [raw dataset guide](data/raw/RAW_DATASET_README.md), [dataset citation register](data/raw/DATASET_CITATION.md), and [source register](docs/data_sources.md) for the input inventory, citation requirements, provenance and known caveats.

## Geospatial preprocessing
Run the staged, configuration-driven input workflow from the repository root in PowerShell. It inventories sources first, then prepares boundaries, rasters, HWSD2 soils, OSM layers and PDF-derived event references:

```powershell
python scripts/inventory/generate_dataset_inventory.py
python scripts/inventory/check_dem_tile_overlaps.py
python scripts/preprocessing/prepare_boundaries.py
python scripts/preprocessing/run_raster_processing.py --products dem,worldcover,population,rainfall,drought --overwrite
python scripts/preprocessing/process_soil.py --overwrite
python scripts/preprocessing/process_osm.py --overwrite
python scripts/preprocessing/process_building_coverage.py --overwrite
python scripts/pdf_extraction/process_event_maps.py
python scripts/preprocessing/derive_flood_exposure.py
python scripts/preprocessing/prepare_notebook_datasets.py --verbose
python scripts/visualization/create_preprocessing_maps.py
python scripts/validation/validate_preprocessing_outputs.py
```

The final preparation step preserves annual climate/fire layers at source resolution, exports IMD daily rainfall, aggregates Dynamic World classes and probabilities to the common 250 m grid, and writes an all-cell predictor matrix with spatial folds and positive-only map-derived candidate labels. The nine source probability bands also remain available in the interim virtual mosaic. The dominant-class raster covers 43.3% and the probability raster 37.6% of in-state grid cells; the remainder is NoData. See [the processing workflow](docs/processing_workflow.md), [source register](docs/data_sources.md), and generated audit reports in `outputs/audit/`. Do not use candidates as validated labels or unrecorded cells as hazard-free labels; this workflow prepares data and handoffs but does not fit a production model. Terrain derivatives are present from Notebook 02 but remain provisional because DEM source identity and vertical units are unverified.

See the [detailed existing-dataset assessment](docs/existing_dataset_assessment.md) for the source inventory, processed layers, coverage and missingness, event evidence, and modeling-readiness review.

## Scientific safeguards
1. Separate event inventories from predictors.
2. Document positive labels and negative-sampling rules per hazard.
3. Audit target-derived predictors and event overlap.
4. Use geographically separated folds and report fold-level and pooled out-of-fold metrics.
5. Distinguish model scores from calibrated probabilities.
6. Compare fusion against base learners on identical folds.
7. Treat spatial co-occurrence as association, not proof of triggering.
8. Test sensitivity to hazard overlap, weights and vulnerability/cascade parameters.
9. Report failed fits and missing predictions; do not silently impute them.

See `docs/validation_protocol.md` and `docs/reproducibility.md` before production analysis.


## Six-stage research notebooks

Run the ordered notebooks documented in notebooks/README.md. They exchange saved artifacts under data/interim/, results/ and outputs/, allowing stages to run in fresh kernels. Current event and vulnerability evidence does not support validated training or calibrated risk estimates. Notebook 03 includes explicitly exploratory pseudo-absence models; their scores are agreement with map-derived candidates, not independent validation or probability of occurrence.

Notebook 1 discovers the project root and uses the existing clipped DEM under data/processed/terrain_layers/. It does not require data/raw/srtm/; DEM source identity and vertical units remain unverified.
