# Methodology

## Status
The preprocessing workflow is implemented for available sources and deliberately stops before hazard model training and risk scoring. Product-specific limitations and generated layer records are in `docs/data_quality_report.md` and `outputs/audit/`. A generated map or raster is not an official hazard product, ground observation, or validated risk estimate.

## Spatial support
Use an authoritative Kerala boundary and a documented projected CRS. Construct the analysis grid in projected metres. Record grid origin, cell size, treatment of partial boundary cells, area weighting and raster resampling.

For source-native thematic products, retain native grids when practical: ESA WorldCover at 10 m, WorldPop and HWSD2 at 3 arc-seconds, and CHIRPS at 0.05 degrees. EPSG:32643 is used for metric infrastructure measurements and EPSG:6933 for equal-area district/land-area calculations. Population density uses geodesic source-cell area. District raster summaries use pixel-center inclusion. The current WorldCover mosaic covers 99.3% of Kerala by pixel count (98.9% by geodesic pixel area); the remaining western gap is NoData and all summaries must be reported as valid-data-only.

The elevation clip preserves the input int16 values and source grid. Because embedded metadata does not establish product identity or vertical units, slope, aspect, hillshade and flow derivatives are withheld. HWSD2 map-unit polygons follow the source 30-arc-second cells; they do not represent soil-survey parcel boundaries. D1 soil component values are aggregated using the database's SHARE percentages, excluding missing component values per attribute.

The two CHIRPS products are treated as annual totals. Their difference is a two-year contrast, not a climatological anomaly. Drought coordinate-value grids retain the original values and candidate date fields; dates, index calculations, units and severity thresholds are not inferred. OSM distance is Euclidean to mapped major roads, not network travel time.

## Hazard labels
For each hazard, document the inventory source/version, event dates, geometry, CRS, positive-label rule, negative-sampling frame and ratio, exclusion buffers, known detection bias, and whether validation events were excluded from training-label construction.

## Predictors
Maintain a per-hazard predictor manifest. Record provider, variable, units, spatial/temporal resolution, period, native CRS, transformations and rationale. Align data using variable-appropriate resampling. Resampling does not increase source information.

Raw source hashes are optional inventory fields and can be generated with the `--checksums` flag. Each processing manifest records source paths, CRS, resolution, nodata handling and coverage where those values can be measured. Keep every generated derivative separate from its source.

## Model and fusion
Recover estimator list, hyperparameters, preprocessing and fusion weights from the verified Kerala implementation. Compare every base estimator and fusion model using identical spatial folds. Report failed fits and missing predictions; do not silently impute.

## Cascade and risk
Spatial co-occurrence and feature importance do not establish physical triggering. Treat directional relationships as hypotheses unless supported by chronology, mechanism and held-out predictive tests. Describe an aggregate score as an index unless calibrated against observed loss or impact data.
