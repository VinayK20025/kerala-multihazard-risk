# Processed data guide

This directory is reserved for generated analysis-ready products. The GitHub source distribution does not include the local grid, masks, feature stores, hazard domains, validation inputs, or other processed files. Pipeline output paths are defined in the project configurations and documented in the [reproduction guide](../../reports/feature_study/REPRODUCE.md).

## Spatial reference and interpretation

The study uses a 250 m reporting grid in EPSG:32643. It is a common alignment framework; it does not make coarser climate, population, or other inputs 250 m observations. Keep native support, coverage, and time period with every derived variable.

Missing or unknown values are not zeros and are not evidence that a hazard did not occur. Population and infrastructure layers describe mapped or modelled exposure, not observed losses. The current coastal erosion score is withheld. The study does not produce calibrated event probabilities, expected losses, or causal cascade estimates.

## Local outputs

The main folders created by the workflow include reference grids, feature_store, hazard_domains, predictors, hazards, exposure, vulnerability, uncertainty_inputs, validation, and MCDA inputs. These are generated products and are deliberately ignored by Git. Use the stage manifests and checksums created during a complete local run to assess their provenance.

See the [data access guide](../../docs/DATA_ACCESS.md) for the local data layout and the [reproduction guide](../../reports/feature_study/REPRODUCE.md) for required inputs and commands.
