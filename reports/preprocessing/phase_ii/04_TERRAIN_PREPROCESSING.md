> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../../feature_study/REPRODUCE.md).

# Terrain preprocessing

SRTM GL1 v003 was reprojected from 1 arc-second geographic source support to a 30 m EPSG:32643 intermediate. Elevation, Horn 3x3 slope, circular aspect components, 8-neighbour TPI and Riley TRI were computed before area-average aggregation to the frozen grid. SRTM product reference: [USGS SRTM 1 Arc-Second Global](https://www.usgs.gov/centers/eros/science/usgs-eros-archive-digital-elevation-shuttle-radar-topography-mission-srtm-1).

Target raster: `data/processed/predictors/phase_ii/terrain_250m.tif`; bands: elevation_m, slope_degree, aspect_sin, aspect_cos, tpi_3x3_m, tri_3x3_m. Native DEM/intermediate derivatives are retained under `data/interim/phase_ii/terrain` and `data/derived/phase_ii/terrain`. Aspect is undefined on flats; DEM voids remain NoData.
