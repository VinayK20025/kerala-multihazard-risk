# Raw data quality assessment

Assessment generated: 2026-12-11T09:09:04+00:00

This assessment distinguishes metadata evidence from usable spatial observations. Raw sources remain unchanged.

## Accepted for documented processing

- Kerala state and district boundaries: geoBoundaries gbOpen India ADM1/ADM2; source IDs, licenses, represented years and geometry reconciliation are in `outputs/audit/boundary_validation.json`.
- CHIRPS annual rasters: native EPSG:4326 grid and annual product tags recorded; `-9999` is masked as a sentinel because source NoData metadata is absent.
- WorldPop 2024: estimated population counts per source grid cell; not a density or observed census surface.
- WorldCover: official 2021 v200 classes; The current Kerala clip has 99.3% valid pixel-center coverage by pixel count. Geodesic pixel-area coverage is 98.9%. The available tiles do not cover the full state.
- HWSD2: official 30 arc-second grid is linked to its attribute tables by `HWSD2_SMU_ID`; support is generalized, negative sentinels are treated as missing, and D1 component values are share-weighted where appropriate.
- Event GeoPDFs: map-derived outputs remain event-specific and carry map-accuracy warnings.
- OSM: clipped feature layers and grid/district metrics are available; the extract date remains a filename candidate, and completeness varies.

## Quality limitations and missing inputs

- Elevation product identity and vertical units are unknown. The 11-tile overlap report found no exact duplicates and identical compared shared-pixel windows. The native-value DEM clip and Notebook 02 terrain derivatives are provisional; hydrologic interpretation is not validated.
- WorldCover coverage is partial. Class areas and district percentages include valid-data coverage and are not complete-state totals.
- OSM is volunteered data and the extract timestamp is inferred from its filename only; omissions cannot be interpreted as ground absence.
- Drought coordinate grids lack header, reference date, units/method and classification metadata. Values are retained without severity classes.
- No verified digital river network, catchments, or flow-direction product is present. The river-basin atlas is documentary reference only.
- Flood 2013 is scanned without sufficient control points; Flood 2020 is linework without defensible filled extents; crowdsourced inundation depths lack coordinates.
- Landslide map points digitized from 2018/2019 PDFs are approximate map-derived locations, not surveyed event coordinates.
- Population and OSM exposure to 2018/2019 flood map footprints is reference-only; 2024 modeled population is not event-year population and map geometry precision is unvalidated.
- Additional annual climate, fire and GHSL files have meaningful band descriptions but no consistent sidecar citation or exact compositing metadata; source provenance and target-date compatibility need confirmation.
- Dynamic World 2024 is supplied without acquisition dates or a documented annual compositing method. The 250 m class raster covers 43.3% of in-state cells (268676/620877); the nine probability bands cover 37.6% (233314/620877). Remaining cells are NoData. Mean absolute deviation of the nine probability sums from 1 is 0.000038. Aggregation does not establish source validity or temporal compatibility.
- IMD rainfall metadata identifies daily rain in mm/day, 0.25-degree coordinates and 2020-2025 coverage. The grid is coarse relative to project features; exported values do not create finer-scale rainfall observations.

See `outputs/audit/dataset_inventory.csv` and `outputs/audit/dataset_metadata.json` for per-file evidence and `outputs/audit/` processing reports for generated-layer checks.
