> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../../feature_study/REPRODUCE.md).

# Hydrology preprocessing

HydroSHEDS 15 arc-second flow accumulation and direction were aligned using nearest-neighbour sampling. The documented direction codes (0=outlet, 1–128=D8 directions, 255=endorheic sink) were retained; unsupported values were converted to NoData in the derived direction surface and counted. The source raster declares 0 as NoData, so the derived workflow explicitly follows the product code semantics for 0. Unsupported code counts: {'247': 281198}. See the [HydroSHEDS technical documentation](https://data.hydrosheds.org/file/technical-documentation/HydroSHEDS_TechDoc_v1_4.pdf).

Flow conditioning, stream thresholds, HAND, channel distance and catchment graph construction were withheld because topology and contributing-domain completeness are not validated. Outputs: hydrosheds_flow_accumulation_15arcsec_nearest_250m.tif, hydrosheds_flow_direction_15arcsec_nearest_250m.tif. These are source-supported covariates represented on the 250 m grid, not 250 m hydrology observations.
