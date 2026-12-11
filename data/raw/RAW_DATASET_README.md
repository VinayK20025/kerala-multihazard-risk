# Raw dataset guide — Kerala multi-hazard risk project

This document describes the source and candidate-source files currently present in `data/raw/`. It is intended to help researchers identify the data, understand its likely role, preserve provenance, and decide what must be checked before processing or modelling.

## Inventory snapshot

The project inventory recorded **102 data files** under `data/raw/` on **11 December 2026**, with a combined size of approximately **10.75 GiB**. This README and the citation register were created after that inventory snapshot; `.gitkeep` and these documentation files are excluded from the data-file count. The inventory includes a mix of source products, Kerala-specific extracts and summaries, sidecar files, and documentary PDFs. Therefore, “raw” here means input retained at the start of this project’s processing workflow; it does not mean every file is an untouched, full-resolution provider download.

The binary inputs are excluded from Git because of their size and/or source terms. This README is intended to be tracked with the project; a fresh checkout may not include the listed data. File presence and sizes can change, so the machine-readable inventory is the snapshot authority.

## Folder contents by data family

| Data family | Files present | Likely use | Key qualifications |
|---|---|---|---|
| Administrative boundaries | geoBoundaries India ADM1 and ADM2 GeoJSON, each with a metadata JSON | State and district clipping, zonal summaries, map boundaries | The ADM1 and ADM2 products have different source lineages and represented years. The processed district layer is reconciled to the state boundary; see `docs/data_sources.md` and the boundary audit. |
| Elevation | Eleven `NxxExxx.tif` tiles | Terrain predictors after mosaicking and clipping | 1-arc-second EPSG:4326 rasters, but product identity and vertical units are not confirmed by embedded metadata. Do not assume the tiles are SRTM from their filenames or grid alone. |
| Land cover | ESA WorldCover 2021 v200 map and input-quality tiles; Dynamic World 2024 tiles | Land-cover classes, class probabilities, land-cover context | WorldCover has a coverage gap in the current Kerala clip. Dynamic World dates/compositing metadata are incomplete and its available tiles do not cover the full state. |
| Population and built-up | WorldPop 2024 population grid; GHSL population/built-up summaries for 2020, 2025 and 2030 | Exposure and settlement context | WorldPop values are modeled people per source cell, not population density. GHSL filenames/epochs and bands should be checked against the raster metadata. |
| Rainfall and climate | CHIRPS annual 2024/2025; IMD daily NetCDF; ERA5-Land 2018–2024; GPM IMERG 2018–2024; TerraClimate 2018–2024 | Rainfall antecedents, climate context, drought and heat indicators | Products have different spatial and temporal supports. Filename years do not by themselves establish the aggregation period or units. CHIRPS 2024–2025 is not a climatological baseline. |
| Water | JRC Global Surface Water long-term tile and annual water-month summaries for 2018–2021 | Persistent water and surface-water context | Surface-water occurrence is not an event-specific flood label. Confirm band definitions against the product legend. |
| Fire | MODIS active-fire annual summaries for 2018–2024 | Fire-detection context | Detection days and fire radiative power summaries do not represent unique, independently verified fire incidents. |
| Soil | HWSD2 map-unit BIL grid, sidecars and Access attribute database | Soil-property predictors | Global, generalized mapping-unit data at 30 arc-seconds; not field-scale observations. Preserve the map-unit key and component-share weighting. |
| Drought indicators | CDI, SPI-24, SRI-24 and SSMI-24 text grids; India drought area time series | Drought context and exploratory indicators | Indicator dates, units, construction method, severity thresholds, and table field meanings are incomplete. Do not infer classes or local Kerala event labels from filenames alone. |
| Event and reference documents | Thirteen flood, landslide, cyclone, river-basin, shoreline and other PDF documents | Source review and carefully qualified map-derived event evidence | A PDF is not automatically a GIS dataset. Only selected georeferenced maps have been digitized; scanned maps and reports remain documentary sources. |
| Infrastructure | OpenStreetMap southern-zone `.osm.pbf` extract | Candidate roads, rail, waterways, buildings and facilities | The date in the filename is only a date candidate; the PBF header did not verify it. Completeness varies spatially and by feature type. |
| Unidentified raster | `out.tif` | None until identified | Its relationship to a known product is unproven. Do not use it as a predictor until its provenance and metadata are established. |

## File inventory

The following inventory records the files found in the snapshot. Year ranges below expand to one file per year unless an exact filename is shown. Sidecar files are listed because they are part of the corresponding dataset.

### Boundaries

Directory: `data/raw/boundaries/`

- `geoBoundaries_IND_ADM1.geojson`
- `geoBoundaries_IND_ADM1_metadata.json`
- `geoBoundaries_IND_ADM2.geojson`
- `geoBoundaries_IND_ADM2_metadata.json`

### Elevation tiles

- `N08E076.tif`, `N08E077.tif`
- `N09E076.tif`, `N09E077.tif`
- `N10E075.tif`, `N10E076.tif`, `N10E077.tif`
- `N11E075.tif`, `N11E076.tif`
- `N12E074.tif`, `N12E075.tif`

The tiles are adjacent geographic-grid inputs. The overlap audit found no byte-identical duplicate tiles and identical values in the shared pixel windows it compared. This does not identify the elevation product or establish vertical units.

### Land cover

**ESA WorldCover 10 m 2021 v200** — one map and one input-quality file for each tile:

- `ESA_WorldCover_10m_2021_v200_N06E075_Map.tif`
- `ESA_WorldCover_10m_2021_v200_N06E075_InputQuality.tif`
- `ESA_WorldCover_10m_2021_v200_N09E075_Map.tif`
- `ESA_WorldCover_10m_2021_v200_N09E075_InputQuality.tif`
- `ESA_WorldCover_10m_2021_v200_N12E075_Map.tif`
- `ESA_WorldCover_10m_2021_v200_N12E075_InputQuality.tif`

The source tiles cover 6–15°N and 75–78°E. In the current Kerala clip, valid pixel-center coverage is 99.3% by pixel count and 98.9% by geodesic pixel area. Report class totals with the valid-data coverage; the remaining area is NoData, not a land-cover class.

**Dynamic World 2024 candidate tiles** — the current snapshot has twelve GeoTIFFs:

- `KERALA_DYNAMIC_WORLD_2024-0000000000-0000000000.tif`
- `KERALA_DYNAMIC_WORLD_2024-0000000000-0000010496.tif`
- `KERALA_DYNAMIC_WORLD_2024-0000000000-0000010496 (1).tif`
- `KERALA_DYNAMIC_WORLD_2024-0000000000-0000020992.tif`
- `KERALA_DYNAMIC_WORLD_2024-0000010496-0000000000.tif`
- `KERALA_DYNAMIC_WORLD_2024-0000010496-0000020992.tif`
- `KERALA_DYNAMIC_WORLD_2024-0000020992-0000000000.tif`
- `KERALA_DYNAMIC_WORLD_2024-0000031488-0000000000.tif`
- `KERALA_DYNAMIC_WORLD_2024-0000031488-0000010496.tif`
- `KERALA_DYNAMIC_WORLD_2024-0000041984-0000000000.tif`
- `KERALA_DYNAMIC_WORLD_2024-0000041984-0000010496.tif`
- `KERALA_DYNAMIC_WORLD_2024-0000041984-0000020992.tif`

Raster metadata identifies ten bands: nine class-probability bands and a dominant-class band. The two files ending in `0000010496 (1).tif` and `0000010496.tif` were verified byte-identical by SHA-256 in the current snapshot. Keep the original inventory record; deduplicate only in a documented processing step. Available coverage is partial: the prepared dominant-class raster covers 43.3% of in-state 250 m cells, while the probability raster covers 37.6%. Uncovered cells remain NoData.

### Population, built-up and infrastructure

- `ind_pop_2024_UC_100m_R2024A_v1.tif` — WorldPop 2024 unconstrained population-count estimate, approximately 3 arc-seconds (about 100 m at the equator), EPSG:4326. Values are estimated people per source cell, not density.
- `KERALA_GHSL_POPULATION_BUILTUP_2020.tif`
- `KERALA_GHSL_POPULATION_BUILTUP_2025.tif`
- `KERALA_GHSL_POPULATION_BUILTUP_2030.tif` — candidate GHSL epoch summaries. Check band descriptions and source/product version before interpreting population or built-up values.
- `southern-zone-261208.osm.pbf` — regional OpenStreetMap extract. The date `2026-12-08` is inferred from the filename and is not independently verified in the PBF header.

### Rainfall and climate

- `chirps-v3.0.2024.tif`, `chirps-v3.0.2025.tif` — CHIRPS v3 annual precipitation candidates, 0.05° EPSG:4326. The files are annual totals; two years are not a climate normal or long-term trend.
- `imdweb_TE9lY035.nc` — IMD gridded rainfall NetCDF. The inspected variable is `rain(time, lat, lon)`, in mm/day, on a 0.25° grid from 2020-01-01 through 2025-12-31. Retain the source grid and timestamps; do not describe it as a 250 m product.
- `KERALA_ERA5LAND_TEMPERATURE_2018.tif` through `KERALA_ERA5LAND_TEMPERATURE_2024.tif` — seven annual temperature candidates.
- `KERALA_ERA5LAND_ANNUAL_TEMPERATURE_2024.tif`
- `KERALA_ERA5LAND_ANNUAL_TEMPERATURE_2024 (1).tif` — both 2024 annual files were verified byte-identical by SHA-256 in the current snapshot.
- `KERALA_GPM_IMERG_2018.tif` through `KERALA_GPM_IMERG_2024.tif` — seven annual candidate summaries. Source band descriptions indicate mean precipitation-rate and random-error bands; inspect units, scale factors and temporal aggregation before use.
- `KERALA_TERRACLIMATE_2018.tif` through `KERALA_TERRACLIMATE_2024.tif` — seven annual multiband climate/water-balance candidates. Preserve the bands separately and check the band metadata.

The Kerala-prefixed climate rasters are already regional products or summaries, rather than necessarily original global source files. See `docs/dataset_inventory_readiness.md` for the observed grid support and current processing status.

### Water and fire

- `KERALA_JRC_GSW_LONG_TERM_1984_2021-0000000000-0000000000.tif`
- `KERALA_JRC_GSW_LONG_TERM_1984_2021-0000000000-0000000000 (1).tif` — long-term 1984–2021 candidate; the two files were verified byte-identical by SHA-256 in the current snapshot.
- `KERALA_JRC_WATER_MONTH_COUNT_2018.tif`
- `KERALA_JRC_WATER_MONTH_COUNT_2019.tif`
- `KERALA_JRC_WATER_MONTH_COUNT_2020.tif`
- `KERALA_JRC_WATER_MONTH_COUNT_2021.tif` — annual water-classified month-count candidates.
- `KERALA_MODIS_ACTIVE_FIRE_2018.tif` through `KERALA_MODIS_ACTIVE_FIRE_2024.tif` — annual active-fire summary candidates. Do not treat detections or detection days as a count of unique fire events.

### Soil

Keep the BIL raster and its four companion files together:

- `HWSD2.bil`
- `HWSD2.hdr`
- `HWSD2.prj`
- `HWSD2.stx`
- `HWSD2.mdb`

The raster is a global 30-arc-second mapping-unit grid. Join raster map-unit identifiers to the attribute database using `HWSD2_SMU_ID`; retain component shares when deriving soil attributes. The source describes generalized mapping units, not site measurements. The original source ZIP is not present in this folder.

### Drought files

- `CDI_20261202.txt` — Combined Drought Index candidate; date `2026-12-02` is inferred from the filename.
- `SPI_24month.txt` — Standardized Precipitation Index candidate, 24-month label.
- `SRI_24month.txt` — Standardized Runoff Index candidate, 24-month label.
- `SSMI_24month.txt` — Standardized Soil Moisture Index candidate, 24-month label.
- `India_Drought_Area_Timeseries.txt` — national/contextual time series; the inspected file has dated rows but unlabeled numeric fields.

The four indicator text files have no column headers and contain coordinate-like fields plus values. The observation dates, coordinate order, units, method and severity thresholds are not fully established. Preserve original values and do not assign locally validated drought labels from these files alone. Attribution text points to the Water and Climate Lab at IIT Gandhinagar / India Drought Monitor; verify source documentation and terms before reuse.

### Citation notes

- `Citation.txt` — source citation notes for drought, WorldCover, NRSC flood, WorldPop, CHIRPS and HWSD2 materials.

### Flood, landslide, cyclone, coastal and reference PDFs

The following thirteen PDFs are documentary or map sources, not ready-made vector layers:

- `CROWD_INUNDATION.pdf`
- `Flood-Inundation-Map_2020.pdf`
- `Flood_2018-1.pdf`
- `Flood_2019-1.pdf`
- `FLOOD_INUNDATION2013.pdf`
- `Historical Hurricane Tracks.pdf`
- `Landslide-2018-1.pdf`
- `Landslide-2019-1.pdf`
- `LandslideAtlas_new_2023.pdf`
- `Landslides_Atlas_of_India_Updated_25Aug2023.pdf`
- `RiverBasinAtlas_Full.pdf`
- `Shoreline_Change_Atlas_Vol-III.pdf`
- `Vol-3-Full.pdf`

The project’s current extraction review found georeferenced flood vector map content for 2018/2019, open linework for the 2020 map, a scanned 2013 map, and a crowdsourced inundation/depth document without point coordinates. The 2018/2019 landslide PDFs provide approximate map-marker locations, not surveyed positions or complete verified event inventories. The atlas and basin/shoreline PDFs remain reference documents unless a map is digitized with documented controls and positional uncertainty. Check source credits and reuse terms in each document.

### Other file

- `out.tif` — unidentified raster. Its relationship to the WorldCover files or another source is unproven; do not assign a thematic meaning based on its filename.

## Provenance, licensing and handling

1. **Preserve source files.** Treat files in `data/raw/` as read-only inputs. Write normalized, clipped or transformed data to `data/interim/` and `data/processed/`, and record each transformation.
2. **Inspect metadata before interpreting values.** Check CRS, transform, extent, resolution, data type, nodata value, band descriptions, units, scale/offset, time axis, and provider version. Do not infer a fact only from a filename.
3. **Record lineage.** Store provider/product/version, access or download date, source URL or citation, license, checksum, preprocessing operation and output path. Use `outputs/audit/dataset_inventory.csv` as the current local manifest; rerun the inventory after adding or replacing inputs.
4. **Review source terms.** OSM is subject to ODbL and requires attribution. WorldPop, WorldCover, CHIRPS and HWSD2 citations are recorded in `Citation.txt`; review the provider terms for all products and map documents before publication or redistribution. Do not assume that possession of a PDF grants redistribution rights.
5. **Do not treat NoData as absence.** Incomplete land-cover or Dynamic World coverage, missing observations, and unobserved areas must stay distinct from zero or hazard-free values.
6. **Keep predictors separate from event evidence.** Surface water, active-fire detections, atlas maps, and PDF-derived markers are not automatically event labels. Document label accuracy, completeness, date uncertainty and negative-sampling rules before model fitting.

## Recommended workflow

1. Regenerate the inventory and inspect source metadata:

   ```powershell
   python scripts/inventory/generate_dataset_inventory.py
   python scripts/inventory/generate_dataset_inventory.py --checksums
   ```

2. Review [the source register](../../docs/data_sources.md), [dataset readiness report](../../docs/dataset_inventory_readiness.md), and [data quality report](../../docs/data_quality_report.md).
3. Run only the relevant project preprocessing scripts. Preserve native temporal/spatial support where possible and document any reprojection, resampling, aggregation, clipping or digitization.
4. Validate outputs and coverage before constructing a training table. Current event evidence and several candidate sources do not support assuming complete labels or reliable negatives.

## Known gaps and open questions

- Elevation product attribution and vertical units remain unverified; terrain derivatives should be treated as provisional.
- WorldCover has a small western Kerala coverage gap; Dynamic World coverage is substantially incomplete.
- The raw folder has no standalone, validated river network or catchment dataset. `RiverBasinAtlas_Full.pdf` is not a hydrology vector layer.
- Flood and landslide event evidence is map-derived and positionally uncertain; no independent survey-accurate event inventory is present.
- Drought indicator dates, methods and schemas are incomplete; the national drought area series is not a Kerala district time series.
- Raster source terms, exact product versions, aggregation windows and band units require review for some Kerala-prefixed climate/fire/water datasets.
- `out.tif` has not been identified and should remain excluded from modelling until its source is established.

For detailed processing decisions and product-specific limitations, see [`DATASET_CITATION.md`](DATASET_CITATION.md), [`docs/data_sources.md`](../../docs/data_sources.md), [`docs/dataset_inventory_readiness.md`](../../docs/dataset_inventory_readiness.md), [`docs/existing_dataset_assessment.md`](../../docs/existing_dataset_assessment.md), and [`docs/processing_workflow.md`](../../docs/processing_workflow.md).
