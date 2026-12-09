# Methodology

## Status
This is the intended analytical framework, not a claim that the full analysis has been implemented. Final choices must be tied to verified source data, code and outputs.

## Spatial support
Use an authoritative Kerala boundary and a documented projected CRS. Construct the analysis grid in projected metres. Record grid origin, cell size, treatment of partial boundary cells, area weighting and raster resampling.

## Hazard labels
For each hazard, document the inventory source/version, event dates, geometry, CRS, positive-label rule, negative-sampling frame and ratio, exclusion buffers, known detection bias, and whether validation events were excluded from training-label construction.

## Predictors
Maintain a per-hazard predictor manifest. Record provider, variable, units, spatial/temporal resolution, period, native CRS, transformations and rationale. Align data using variable-appropriate resampling. Resampling does not increase source information.

## Model and fusion
Recover estimator list, hyperparameters, preprocessing and fusion weights from the verified Kerala implementation. Compare every base estimator and fusion model using identical spatial folds. Report failed fits and missing predictions; do not silently impute.

## Cascade and risk
Spatial co-occurrence and feature importance do not establish physical triggering. Treat directional relationships as hypotheses unless supported by chronology, mechanism and held-out predictive tests. Describe an aggregate score as an index unless calibrated against observed loss or impact data.
