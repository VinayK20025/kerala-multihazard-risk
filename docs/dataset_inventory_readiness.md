# Dataset inventory and readiness report

Inventory generated: 2026-12-11T09:09:04+00:00
Raw files inventoried: 102
Machine-readable inventory: `outputs/audit/dataset_inventory.csv`

## Readiness findings

This inventory records source evidence, readiness and missing inputs. Generated products are validated separately in `outputs/audit/final_validation_report.json`.

| Dataset | Observed evidence | Readiness / required handling |
|---|---|---|
| Elevation | Eleven top-level one-arc-second, EPSG:4326, int16 GeoTIFFs; NoData -32768; tags do not identify a product. `SRTMGL1_11tiles/` is empty. | Tile audit found no byte-identical duplicates; compared shared pixel windows were identical. Notebook 02 has provisional terrain derivatives under a plausibility override; product attribution and vertical units remain unverified. |
| ESA WorldCover | N06E075, N09E075, N12E075 map tiles plus matching input-quality tiles. Map tags identify ESA WorldCover 2021 v200, EPSG:4326, 10 m and official classes. | Available tile footprint is 6 to 15 N and 75 to 78 E; The current Kerala clip has 99.3% valid pixel-center coverage by pixel count. Geodesic pixel-area coverage is 98.9%. Report class areas and district percentages with valid-data coverage. `out.tif` is not identified as a WorldCover tile from its grid or metadata. |
| Population | WorldPop `ind_pop_2024_UC_100m_R2024A_v1.tif`; 3 arc-second grid, EPSG:4326; description names an unconstrained WorldPop 2024 count product; nodata -99999. | Grid values are modeled population counts per cell, not density. Clip/mask without changing grid values; calculate density using cell area in an appropriate projected/equal-area CRS and document model uncertainty. |
| OSM | `southern-zone-261208.osm.pbf`; GDAL identifies point, line, multiline, multipolygon and relation layers; the dataset extent contains the Kerala boundary. | The date 2026-12-08 is inferred from filename only, not verified in the PBF header. Spatially filter and clip; completeness varies by feature type. |
| HWSD2 | `HWSD2.bil` with `.hdr`, `.prj` and `.stx` sidecars plus `HWSD2.mdb` are present in `data/raw/`; the ZIP archive itself is absent. The MDB schema was inspected using MDB Tools and cross-checked against the SQLite mirror. Map-unit codes link through `HWSD2_SMU_ID`; layer records cover D1-D7. | Clip the original 30 arc-second grid and join by `HWSD2_SMU_ID`; preserve mapping-unit support and component shares. Do not interpret the grid as field-scale geometry. |
| CHIRPS | Both rasters are EPSG:4326, 0.05 degrees; internal document names identify the annual directory and year. | Treat as annual totals in mm after verifying product citation and nodata encoding; 2025 is a single-year observation, not climatology. Compare years only after both are clipped with a common valid-data mask. |
| Dynamic World | Supplied 2024 tiles are EPSG:32643, 10 m, ten float32 bands; descriptions identify nine class probabilities plus a dominant class. Duplicate `(1)` tile is checked by SHA-256. | The 250 m class raster covers 43.3% of in-state cells (268676/620877); uncovered cells remain NoData. A nine-band 250 m probability raster is also prepared; it covers 37.6% of in-state cells (233314/620877), compared with 43.3% for the dominant class. The mean absolute deviation of probability sums from 1 is 0.000038. Acquisition dates, compositing rule and provider citation are absent from embedded tags. |
| Annual climate and fire rasters | TerraClimate 2018-2024 (5 km), ERA5-Land temperature (about 11.1 km), GPM IMERG summary (about 11.1 km), MODIS active-fire summary (1 km), and GHSL population/built-up epochs (100 m) have source band descriptions but limited provider/version metadata. | Preserve source support and year candidates. Do not equate MODIS detection days with unique fires, air temperature with satellite skin temperature, or coarse-cell resampling with finer observations. |
| JRC Global Surface Water | Long-term 1984-2021 metrics and 2018-2021 water-month count rasters are 30 m; a duplicate long-term tile is checked by SHA-256. | Retain water observation metrics separately from event-specific flood extent; water presence is not a flood label. Verify exact band meanings against the source product legend. |
| NetCDF environmental file | `imdweb_TE9lY035.nc` contains daily `rain(time,lat,lon)` values in mm/day on a 0.25-degree grid from 2020-01-01 through 2025-12-31. | Exported daily values and completeness-checked annual summaries retain dates and coordinates; the coarse source grid must not be interpreted as 250 m observations. |
| Drought | CDI/SPI-24/SRI-24/SSMI-24 files are three-column numeric coordinate-value grids with coordinate-like first two columns and no headers. The India area series has 282 dated rows and nine numeric columns without labels. | Coordinate grids can be retained as point observations after coordinate-order checks. Indicator construction and reference dates remain unverified, so no severity classes are assigned. Keep the area series as India-level context. |
| Flood PDFs | Flood 2018/2019 are WGS84 GeoPDFs with legend-matched vector fill paths; 2020 is open linework, 2013 is scanned, and the crowdsourced depth PDF has no point coordinates. | Separate map-derived 2018/2019 extents are available with no independent RMS error. Other maps remain reference-only. Do not equate map year with confirmed event date. |
| Landslide PDFs | 2018/2019 GeoPDFs show red location symbols; the NRSC/ISRO Atlas is a multi-page documentary report (February 2023). | Approximate map-marker centers were extracted for 2018/2019. They are not surveyed coordinates and must not be treated as a complete verified event inventory. |
| Hydrology | No standalone river network, catchment or drainage dataset is present. | River Basin Atlas PDF is not assumed to be a spatial layer; obtain a compatible vector/raster hydrology source before proximity or flow validation. |

## Critical inputs and unresolved decisions

- Kerala state and district boundary files were not in the original `data/raw/` inventory. Authoritative geoBoundaries layers are now processed and reconciled in `outputs/audit/boundary_validation.json`.
- Available WorldCover map tiles do not cover the full state. The current Kerala clip has 99.3% valid pixel-center coverage by pixel count. Geodesic pixel-area coverage is 98.9%. Class and district totals use valid data only.
- DEM product/source attribution is unknown from the tile metadata; the folder name is not accepted as proof of SRTM identity.
- HWSD2's matching mapping-unit grid is available from the official companion raster archive and is processed separately from the Access attributes.
- No independent survey-accurate flood or landslide event vector inventory, nor a standalone hydrology layer, is available. PDF-derived event geometries have documented positional limitations.
- No official validation population total, district statistical reference, nor labeled drought schema was found alongside the source files.

## Source and attribution notes

The repository `data/raw/Citation.txt` contains citations for WorldCover, WorldPop, CHIRPS and HWSD2, plus an NRSC flood product. Preserve these citations with outputs and confirm exact product/version against the raster/database metadata. The inventory CSV records each file's metadata and bounded raster sample; use `--checksums` to add full-file SHA-256 values.

## Next phases

1. Processed OSM roads, railways, waterways, building footprints, facility categories, district road lengths, road density, major-road distance and 1-km building coverage are in `data/processed/infrastructure_layers/`.
2. Map-derived 2018/2019 flood extents and approximate 2018/2019 landslide markers remain source-reference geometries; exposure overlays are not observed impacts.
3. Confirm DEM source and vertical units before interpreting existing provisional terrain derivatives; obtain digital hydrology before flow validation.
4. Obtain a WorldCover tile covering the remaining western gap and drought method/date metadata before claiming full-state or classified products.
5. Run `scripts/validation/validate_preprocessing_outputs.py` after all products, exposure tables and maps are written; no risk score or model is produced in this preprocessing phase.
