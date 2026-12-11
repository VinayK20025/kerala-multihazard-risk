# Research notebooks

Run the six stages in order, preferably with a fresh kernel for each. Every notebook discovers the project root instead of assuming where Jupyter starts. Stages exchange saved files under data/interim/, results/ and outputs/.

1. 01_data_preparation_and_exploratory_analysis.ipynb - inventory and summarize available source layers.
2. 02_geospatial_preprocessing_and_feature_engineering.ipynb - prepare the analysis grid and predictor features.
3. 03_individual_hazard_modelling.ipynb - run clearly labelled exploratory pseudo-absence susceptibility analyses; these are not independently validated models.
4. 04_multi_hazard_spatial_fusion_and_interaction.ipynb - check validated prediction inputs.
5. 05_exposure_and_vulnerability_modelling.ipynb - summarize population, infrastructure and land-cover exposure.
6. 06_integrated_multi_hazard_risk_modelling.ipynb - check hazard, exposure and vulnerability handoffs.

## Kerala LULC handoff

The 10 m class mosaic is `data/processed/landcover_layers/landcover_esa_2021_kerala_partial.tif`. It combines the available N06E075, N09E075 and N12E075 ESA WorldCover 2021 v200 map tiles, preserves the native EPSG:4326 grid and class codes, and leaves uncovered cells as NoData. Current coverage is 99.3% by in-state pixel count and 98.9% by geodesic pixel area; the remaining western gap is outside the supplied tiles.

Notebook 02 reads this raster and writes the 250 m `landcover_class` feature. Notebook 05 uses that feature for class-by-zone exposure summaries. After adding or replacing WorldCover tiles, rerun Notebook 02 before Notebook 05 so the downstream feature and exposure tables are refreshed. The matching `InputQuality` files are ancillary observation layers and are not merged into class values.

## Model input preparation

After Notebook 02 and the source-specific preprocessing steps, run `python scripts/preprocessing/prepare_notebook_datasets.py --verbose`. The output handoff is `data/interim/notebook_datasets/dataset_readiness.json`; native-resolution annual rasters are under `data/processed/annual_layers/`; IMD daily rainfall is in `data/processed/rainfall_layers/imd_daily_rainfall_2020_2025_kerala.parquet`; the Dynamic World 250 m class and nine-band probability rasters are under `data/processed/landcover_layers/`; and the 250 m fold, positive candidate and predictor matrix tables are under `data/processed/model_inputs/`. The original probability mosaic also stays in `data/interim/notebook_datasets/`. Use `--include-dynamic-world-probabilities` to rebuild the probability raster. Dynamic World class coverage is 43.3% and probability coverage is 37.6% of in-state 250 m cells.

Notebook 3 must build hazard-specific predictor sets and verified sampling from these sources. The predictor matrix stacks current aligned feature rasters, the Dynamic World class and its nine probability bands; it also includes `flood_positive_candidate` and `landslide_positive_candidate`, where `1` means mapped positive candidate and null means unknown. The spatial fold table groups cells by fixed 20 km block. It contains no negative labels, and unrecorded cells remain unknown. Annual predictors from different years or native resolutions should not be combined until event-time alignment and any resampling are justified. Preparation does not fit a production model or report independent validation.

The project-local environment is .venv. In PowerShell, activate it with:

```powershell
.\.venv\Scripts\Activate.ps1
jupyter lab
```

The registered notebook kernel is Python (Kerala Multi-Hazard). Install or refresh dependencies with python -m pip install -r requirements.txt. Notebook 1 scans readable metadata across source and processed data and may take time on large geospatial datasets. Large data and generated model/output files remain outside Git. Notebooks do not invent observations, metrics, predictions or risk scores when inputs are missing.

