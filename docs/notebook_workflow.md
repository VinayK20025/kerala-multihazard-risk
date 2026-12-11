# Notebook workflow and handoffs

| Stage | Notebook | Reads | Writes | Gate / interpretation |
|---|---|---|---|---|
| 1 | 01_data_preparation_and_exploratory_analysis.ipynb | raw, interim and processed inputs; `data/interim/notebook_datasets/dataset_readiness.json` | inventory, dashboard, provisional DEM summary | DEM identity and vertical units remain unverified; annual-source metadata and missingness are reviewed here. |
| 2 | 02_geospatial_preprocessing_and_feature_engineering.ipynb | boundaries, source rasters and vector layers, including the Kerala LULC mosaic and Dynamic World 250 m class/probability layers | aligned predictors, feature register and preprocessing QA | LULC uses 99.3% valid pixel-center coverage (98.9% geodesic area); uncovered cells remain NoData. Dynamic World class coverage is 43.3% and probability coverage is 37.6%; provenance and temporal alignment remain provisional. |
| 3 | 03_individual_hazard_modelling.ipynb | predictors and map-derived flood/landslide layers; optional preparation handoffs are audited in Notebook 01 | hazard readiness JSON/CSV and explicitly exploratory pseudo-absence model outputs | Candidate positives are map-derived; fold groups do not make those labels independently validated or establish a target-aware holdout design. Existing Notebook 03 metrics measure agreement with sampled candidates. |
| 4 | 04_multi_hazard_spatial_fusion_and_interaction.ipynb | validated prediction manifests | fusion readiness JSON/CSV | No fusion from event footprints or unvalidated predictions. |
| 5 | 05_exposure_and_vulnerability_modelling.ipynb | population, infrastructure and Notebook 02 land-cover feature | exposure tables and vulnerability readiness | Re-run after Notebook 02 to refresh class-by-zone summaries. |
| 6 | 06_integrated_multi_hazard_risk_modelling.ipynb | validated hazard, exposure and vulnerability handoffs | integrated risk readiness | No score without compatible validated components. |

Notebooks communicate by saved artifacts, not live kernel variables. Existing raw inputs and processed datasets are not renamed or moved.

## Current readiness evidence
Available data include map-derived flood extents, approximate map-derived landslide locations, drought candidates with unresolved semantics, coarse climate and fire summaries, and exposure summaries using modeled population and mapped OSM assets. Positive candidate cells and fixed spatial folds are available for later sample construction. They do not provide verified negatives, validated labels, predictive skill, vulnerability, causal interactions or calibrated risk.

The clipped DEM is `data/processed/terrain_layers/dem_kerala.tif`. Notebook 02 currently derives slope, aspect, curvature and hydrology proxies under a plausibility override, but the DEM source product and vertical units remain unverified, so these derivatives are provisional.
