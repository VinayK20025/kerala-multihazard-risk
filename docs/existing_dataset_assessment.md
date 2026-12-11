# Kerala Multi-Hazard Dataset: Detailed Assessment

**Assessment snapshot:** 11 December 2026  
**Study area:** Kerala, India  
**Scope:** Raw source inventory, existing geospatial processing, notebook handoffs, data quality, and readiness for later model development.

## Executive summary

The repository contains a broad, multi-source geospatial dataset for Kerala. Its sources cover terrain, land cover, population, soils, rainfall and climate, surface water, mapped infrastructure, drought indicators, and selected flood and landslide event maps. The raw inventory records 102 files totaling 11.54 GB (10.75 GiB). Many sources have already been clipped, summarized, or converted to GIS-ready rasters, vectors, and tables.

The analysis framework uses a 250 m grid in EPSG:32643 with 620,877 pixel centers inside the selected Kerala state boundary. Notebook handoffs now include 37 native-resolution annual rasters, daily and annual IMD rainfall tables, Dynamic World class and probability rasters, a 620,877-row predictor matrix with 50 raster features, five spatial fold groups, and positive-only event candidate tables. Missing raster values remain NoData/null.

The data are suitable for exploratory mapping, exposure summaries, and preparation of hazard-specific modeling designs. They are **not yet sufficient for a defensible production susceptibility model or independent test score**. Flood and landslide evidence is map-derived, incompletely timed, and not independently surveyed. The repository has no verified negative/background observations; unrecorded locations must remain unknown. The spatial fold assignment is a reusable scaffold, not a validated train/test design.

The most important coverage constraint is land cover. The Dynamic World dominant-class raster has valid values in 268,676 of 620,877 in-state cells (43.3%); its nine probability bands share valid values in 233,314 cells (37.6%). The supplied WorldCover mosaic is much more complete, with 99.3% pixel-center coverage and 98.9% geodesic pixel-area coverage, but still has a western gap. Terrain derivatives exist in Notebook 02, but remain provisional because the DEM product and vertical units are unverified.

## Dataset snapshot

| Measure | Current value |
|---|---:|
| Raw files inventoried | 102 |
| Raw file volume | 11,541,179,856 bytes; 10.75 GiB |
| Main raw file types | 72 GeoTIFFs, 13 PDFs, 6 TXT files, 2 GeoJSON files, 2 JSON files, plus soil-grid sidecars, one NetCDF, and one OSM PBF |
| Analysis grid | 250 m, EPSG:32643; 1,120 × 1,992 cells |
| In-state grid cells | 620,877 |
| Prepared annual native-resolution layers | 37 |
| IMD daily records | 109,600 observations across 50 in-state grid-cell centers and 2,192 days |
| Predictor matrix | 620,877 rows × 50 raster features |
| Spatial folds | Five fixed groups over 145 blocks of 20 km (29 blocks per fold) |
| Positive-only mapped event records | 24,853 rows across four 2018/2019 flood and landslide source layers |
| Final preprocessing validation | Passed; 108 artifacts listed, 0 failures, 0 warnings/missing outputs |

Raw file totals and classifications come from `outputs/audit/dataset_inventory.csv` and `outputs/audit/dataset_metadata.json`. The validation count includes documented products that were deliberately not generated where the available sources were insufficient.

## Spatial framework

The selected state boundary is a single geoBoundaries India ADM1 polygon represented as 2011. The district layer contains 14 geoBoundaries ADM2 districts represented as 2021. The two boundary products have different source lineages and years. After clipping district geometries to the state, their union differs from the state geometry by about 0.407% of the state area. District-level comparisons therefore need to retain this boundary mismatch as a limitation.

The shared modeling grid is EPSG:32643, 250 m resolution, width 1,120, height 1,992, with origin coordinates x=485,000 m and y=1,415,000 m. A cell enters the state grid when its pixel center falls inside the ADM1 geometry. The 620,877 in-state rows in the fold and predictor tables use this same convention. Source rasters that do not originate on this grid remain at their native support in the annual layer collection; resampling them for display or modeling does not create finer-scale observations.

## Raw source inventory

The raw folder is mixed in both scale and completeness. The largest holdings include multiple Dynamic World tiles, the global HWSD2 map-unit grid, the WorldPop raster, the regional OSM PBF, and ESA WorldCover tiles. The inventory also contains 13 PDFs, of which only a subset can support spatial extraction.

| Source family | Raw evidence and observed support | Main use and limits |
|---|---|---|
| Administrative boundaries | India ADM1 and ADM2 GeoJSONs with metadata; Kerala is one ADM1 feature and 14 ADM2 districts. | Study-area mask and district reporting. Boundary year/source mismatch is documented; external boundary accuracy is not independently assessed. |
| Elevation | Eleven one-arc-second EPSG:4326 integer GeoTIFF tiles, with -32768 NoData. Shared-pixel windows checked by the tile-overlap audit were identical; no byte-identical duplicate tiles were found. | Native-value DEM and provisional terrain features. Embedded metadata does not prove a specific DEM product, and vertical units are unknown. |
| ESA WorldCover | Three 10 m 2021 v200 class tiles and three corresponding InputQuality tiles. | Main land-cover classes and exposure summaries. The InputQuality products are ancillary and are not merged into class values. A western portion of the state is outside the available map tiles. |
| Dynamic World | Eleven unique supplied 10 m EPSG:32643 tile files with nine probability bands and a dominant-class band; one extra same-named tile was verified byte-identical by SHA-256 and omitted from the mosaic. | Fine-scale land-cover candidate features. Acquisition dates, provider citation, and annual compositing method are absent from embedded tags; spatial coverage is partial. |
| Population | WorldPop R2024A v1 unconstrained count raster at approximately 3 arc-seconds, EPSG:4326. | Estimated 2024 persons per source cell. These are modeled counts, not density or census observations. |
| Rainfall and climate | CHIRPS v3 annual rasters for 2024 and 2025; a nested NetCDF IMD daily rainfall series for 2020–2025; annual TerraClimate, ERA5-Land temperature, GPM IMERG, MODIS active-fire, GHSL and JRC water summaries. | Covers several temporal windows and spatial supports. Most annual source years are filename candidates; exact provider/release, aggregation, and target-date compatibility need confirmation. Two CHIRPS years do not define climatology. |
| Soil | `HWSD2.bil` plus `.hdr`, `.prj` and `.stx` sidecars, and `HWSD2.mdb` are present in the current raw inventory. The ZIP archive named in older manifests is absent from the current raw folder. | Generalized global soil mapping units and attribute tables at 30 arc-seconds. Soil processing now accepts either the raw grid/sidecars or the companion ZIP if available. |
| Infrastructure | Southern-zone OSM PBF; filename suggests 2026-12-08, but the PBF header did not expose a verified timestamp. | Roads, waterways, rail, buildings, and facilities. Volunteered data completeness varies; omissions are not evidence of ground absence. |
| Drought | Four headerless coordinate-value text grids (CDI, SPI-24, SRI-24, SSMI-24) and one India-level drought-area series. | Candidate point values and national context only. Methods, units, thresholds, and consistent observation dates are not sufficiently documented for severity labels. |
| Hazard and reference PDFs | Flood and landslide maps for 2018/2019; flood maps for 2013/2020; a crowdsourced depth map; landslide and river-basin atlases; historical hurricane and shoreline documents. | 2018/2019 maps support limited geometry extraction. Other PDFs are reference-only when georeferencing, coordinate, or event detail is insufficient. |
| Unclassified files | Five files are classified as unclassified, including `out.tif`; its relationship to the identified land-cover products is unproven. | Do not merge or assign semantics until the file identity and provenance are established. |

The machine-readable inventory contains per-file size, candidate role, metadata, spatial extent where available, and bounded sample statistics. The source citations and license notes are summarized in [Data sources and provenance](data_sources.md).

## Existing processed data

### Administrative, terrain, and land-cover layers

The boundary workflow writes the Kerala state and district GeoPackages. The native-value DEM clip covers the state according to the tile processing manifest. Notebook 02 also provides `slope_deg`, `aspect_deg`, hillshade, curvature, terrain-position, terrain-ruggedness, wetness, flow-accumulation, and stream-distance features. These outputs were produced under a plausibility override and should be treated as **provisional** until the DEM source and units are verified. OSM waterways are reference features, not a validated hydrology network; no standalone verified catchment or river dataset is available.

The 10 m ESA WorldCover mosaic preserves official class codes and NoData in the western gap. Its class-area and district statistics are normalized over observed valid pixels, not inferred over missing areas. Dynamic World outputs include the source VRT, a 250 m dominant-class raster, and a 250 m nine-band mean-probability raster. The probabilities are averaged from the supplied 10 m support; the dominant class is mode-aggregated.

### Population and soil

WorldPop clips preserve source-grid count semantics and include a derived density raster based on cell area. The processed count raster has about 4,524,500 valid cells out of 4,615,607 cells in its state-bounding crop (98.0%); the raster sum is approximately 37.07 million modeled persons. This is not an official Kerala population total and should not be used as one without an independent benchmark.

HWSD2 has 18 map-unit codes in Kerala and all 18 match database attributes. There are 46,150 valid map-unit pixels and 90 raster-cell-derived polygons. One present map-unit code, 7001, has no usable soil-property values. D1 texture, sand, silt, clay, organic carbon and pH attributes are component-share weighted for the top 0–20 cm layer; other categorical and continuous attributes retain their source semantics. Polygons follow grid cells and are not field-survey boundaries.

### Weather, annual climate and surface water

CHIRPS annual totals are available for 2024 and 2025 on the native 0.05-degree EPSG:4326 grid. The 2025-minus-2024 product is a two-year difference, not a climatological anomaly. The raw NetCDF’s `/rain` group contains daily `rain(time,lat,lon)` values in mm/day on a 0.25-degree coordinate grid from 2020-01-01 through 2025-12-31. The Kerala export covers 50 grid-cell centers, all 2,192 dates, and 109,600 valid records. The annual table contains 300 complete cell-years, with no incomplete year totals.

The 37 preserved native-resolution annual rasters comprise:

- 7 TerraClimate layers for 2018–2024;
- 7 ERA5-Land temperature layers for 2018–2024 plus 1 separately named annual-temperature candidate;
- 7 GPM IMERG summaries and 7 MODIS active-fire summaries for 2018–2024;
- 4 JRC water-month rasters for 2018–2021 and 1 long-term JRC layer for 1984–2021;
- 3 GHSL population/built-up epoch layers for 2020, 2025, and 2030.

These annual layers retain source grids, descriptions, masks and candidate year references. MODIS detection days are not unique fire counts; air temperature is not a heatwave label; JRC water presence is not an event flood footprint; and projected GHSL epochs depend on the exact release semantics.

### Infrastructure and exposure

Processed OSM outputs include 493,589 road features, 2,223 railway lines, 107,484 mapped waterway lines, 2,580,124 building footprints, and categorized facility layers. Facility counts include 5,511 hospitals, 48,700 schools, 12,668 public facilities, 228 railway stations, 103 airports, 128 ports, and 18,753 power-infrastructure features. Derived products include road length by district, 1 km road density, major-road distance, 1 km building coverage, and flood-footprint exposure summaries.

These are mapped features and modeled overlays, not verified infrastructure inventories or observed disaster impacts. Major-road distance is Euclidean, not travel time. Building and road exposure inside historical flood footprints are grid-based estimates; 2024 population is not event-year population.

### Hazard and event evidence

The 2018 and 2019 GeoPDF flood maps were georeferenced from embedded PDF map controls and digitized by legend-matched vector fill paths. Their mapped areas are approximately 906.5 km² for 2018 and 636.3 km² for 2019 in an equal-area calculation. Neither map has independently reported RMS error, and the map edges are regional references rather than survey-validated event boundaries.

The 2018 and 2019 landslide PDF markers were converted to approximate map-symbol centers: the validated inventories contain 61 and 172 points, respectively. They are not surveyed coordinates or complete event inventories. The 2013 flood map is scanned without sufficient control points; the 2020 flood PDF contains open linework rather than a defensible filled extent; and the crowdsourced depth PDF does not supply point coordinates.

The prepared 250 m event candidate table has 24,853 source-referenced rows across these four map-derived layers. The predictor matrix marks 17,449 unique flood candidate cells and 230 unique landslide candidate cells as positive evidence. Counts are rasterized candidates, not verified incidents or complete event totals. No negatives are created.

Notebook 04's separate event-map colocation diagnostic samples only markers that fall in its valid analysis mask. It records 1 of 60 valid 2018 markers (1.7%) and 5 of 170 valid 2019 markers (2.9%) inside the corresponding rasterized flood extents; the flood extents cover 4.9% and 4.0% of valid cells, respectively. These are descriptive map-overlap statistics, based on approximate markers and `all_touched` rasterization, not evidence for or against triggering or causality. The table is `outputs/tables/stage4_spatial_fusion/event_level_flood_landslide_colocation.csv`.

## Coverage, missingness, and scale

| Layer | Valid support in current preparation | Interpretation |
|---|---|---|
| State grid | 620,877 in-state cell centers at 250 m | Common row support for the fold and predictor tables. |
| ESA WorldCover 2021 | 99.3% of in-state pixel centers; 98.9% of geodesic pixel area | High but incomplete coverage; the western gap remains NoData. |
| Dynamic World dominant class | 268,676 / 620,877 cells (43.3%) | Missing in 352,201 cells; absence of source coverage is not a background class. |
| Dynamic World probabilities | 233,314 / 620,877 cells (37.6%), identical valid counts in each of the nine bands | Missing in 387,563 cells. Coverage is narrower than the dominant-class raster and should be tracked separately. |
| WorldPop | 4,524,500 / 4,615,607 valid pixels in the raster’s state-bounding crop (98.0%) | Counts are estimated per cell; not a measured census surface. |
| IMD daily rainfall | 109,600 / 109,600 valid cell-days; 300 / 300 annual cell-years complete | Complete for the selected 50 Kerala cell centers and this file’s 2020–2025 interval, not a fine-scale rainfall surface. |
| HWSD2 | 46,150 valid map-unit pixels; 18/18 map-unit codes matched | One local mapping unit lacks soil-property values; native resolution is about 1 km. |
| Elevation | 41,540,292 pixels in the clipped DEM processing manifest | Coverage does not resolve product identity or vertical-unit uncertainty. |

The predictor matrix includes a per-feature missingness file. Dynamic World is the largest missingness source: 56.7% of matrix rows lack the dominant class and 62.4% lack each probability band. Rainfall and soil features also have smaller source gaps. Missing values are preserved as NaN/null rather than filled with zero. Annual climate and fire products remain in their native-resolution folders, separate from the 250 m stack, to avoid disguising coarse support as fine observation.

## Modeling and test readiness

The predictor matrix has 620,877 rows and 50 raster features, plus cell IDs, row/column and projected coordinates, district IDs where available, 20 km spatial-block IDs, five fold assignments, split-role candidates, and two event-candidate columns. It combines existing 250 m feature-engineered rasters with the Dynamic World class and nine probabilities. The `feature_missingness_250m.csv` table reports valid/missing cell counts for each predictor; `feature_dictionary.csv` records the feature paths, bands, units, source/support notes and intended use.

The five spatial folds each contain 29 whole 20 km blocks. Fold 0 is marked as a **test candidate** and folds 1–4 as **training/CV candidates**, but the assignment is only a spatial grouping scaffold. It has not been balanced against event labels, reporting/accessibility bias, spatial autocorrelation range, or hazard-specific predictor availability.

| Hazard | Current label evidence | Readiness |
|---|---|---|
| Flood | 2018/2019 map-derived polygon candidates, year-only timing, no independent map accuracy and no verified negatives. | Not ready for supervised training or an independent test metric. |
| Landslide | Approximate 2018/2019 PDF marker centers; no surveyed coordinates, full event timing, or verified negatives. | Not ready for supervised training or an independent test metric. |
| Drought | Coordinate-value grids and India-level series without sufficient reference-date, units, method and threshold metadata. | Not ready for calibrated prediction or severity classification. |
| Other hazards | No suitable observed event labels were identified for cyclone, coastal erosion, heatwave, wildfire or cascades. | Exploratory covariate mapping only until defensible targets are assembled. |

Do not treat unrecorded cells as hazard-free. Before model fitting, define event and observation periods; establish event-level ground truth and a documented background/negative sampling design; screen predictors for date mismatch and leakage; review block gaps and fold balance; and reserve an independent, target-aware spatial holdout. The preparation workflow does not fit a production model or report predictive skill.

## Principal limitations and recommended follow-up

1. **Resolve source identity and dates.** Confirm the DEM product and vertical units; document exact releases and observation/compositing periods for Dynamic World and annual climate/fire layers; retain provider citations alongside generated products.
2. **Improve land-cover coverage.** Obtain source coverage for the western WorldCover gap and inspect whether additional Dynamic World tiles or a validated alternative can fill the much larger probability-layer gap.
3. **Strengthen event truth.** Obtain surveyed flood extents/levels and coordinate-accurate landslide records with event dates and independent accuracy assessment. Keep map-derived geometries as reference candidates.
4. **Build a defensible test design.** Define the hazard-specific observation domain and negative/background sampling protocol, then check spatial leakage, class balance, reporting bias and temporal holdout suitability before training.
5. **Add hydrology and reference checks.** Obtain a compatible digital river/catchment source; validate terrain-flow products against it. Compare modeled population and district summaries with independent official benchmarks.
6. **Clarify drought metadata.** Recover units, methods, reference periods, field names and thresholds before assigning drought severity or training labels.
7. **Reconcile current soil files and older manifests.** The current raw inventory has the extracted BIL and sidecars but not the ZIP archive named in an older soil-processing manifest. The soil processor has been updated to support either input layout; preserve an explicit checksum/source note when the soil outputs are rebuilt.
8. **Preserve licensing and reproducibility.** Retain the source inventory, file hashes, product versions, CRS, resampling, NoData rules and source citations. Check terms before redistributing source or derived datasets.

## Reproducibility and associated artifacts

The main preparation entry point is `scripts/preprocessing/prepare_notebook_datasets.py`. After boundary and source-specific preparation, a typical rebuild using existing annual layers is:

```powershell
python scripts/preprocessing/prepare_notebook_datasets.py --skip-native --include-dynamic-world-probabilities --overwrite --verbose
python scripts/validation/validate_preprocessing_outputs.py --verbose
```

The first command rewrites the notebook handoffs and Dynamic World class/probability rasters; `--overwrite` replaces only generated outputs. The second writes the final validation report and layer catalogue. Annual source rasters remain under `data/processed/annual_layers/`; the readiness JSON, source mosaic and run log are under `data/interim/notebook_datasets/`; rainfall tables are under `data/processed/rainfall_layers/`; and fold, event, predictor and missingness tables are under `data/processed/model_inputs/`.

Supporting references:

- [Raw dataset inventory and readiness](dataset_inventory_readiness.md)
- [Raw data quality report](data_quality_report.md)
- [Data sources, citations and licenses](data_sources.md)
- [Data dictionary](data_dictionary.md)
- [Processing workflow](processing_workflow.md)
- `outputs/audit/dataset_inventory.csv` and `outputs/audit/dataset_metadata.json`
- `outputs/audit/final_validation_report.md` and `outputs/audit/layer_catalogue.csv`
- `outputs/tables/stage4_spatial_fusion/event_level_flood_landslide_colocation.csv`
- `data/interim/notebook_datasets/dataset_readiness.json`
