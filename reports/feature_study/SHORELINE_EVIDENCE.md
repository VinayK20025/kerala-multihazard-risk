> **Source distribution note:** This local shoreline diagnostic uses source atlases and generated geometry that are not bundled. The erosion score remains withheld; see the [data access guide](../../docs/DATA_ACCESS.md).

# Kerala shoreline change at two observation periods

**Local historical diagnostic. Coastal erosion susceptibility is withheld.**

The early screening recorded no verified transects. A subsequent inspection of geospatial PDF viewports recovered paired high-tide lines on 22 of 55 Kerala sheets. Of 758 accepted crossings, 259 have a recent point in one of 245 land cells. Only 209 of these cells fall in the 838-cell erosion domain defined independently from mapped shoreline segments. The grid retains nulls elsewhere. These measurements do not enter any score, independent evaluation or statewide change estimate.

## What was recovered

The local SAC and CWC atlas (local-only input: data/raw/Shoreline_Change_Atlas_Vol-III.pdf) describes the imagery, extraction and accuracy on PDF pages 15–17. The source is marked for official use. Keep the recovered geometry local and verify permissions before distributing it. The shared summary omits source geometry.

| Evidence | Decision |
|---|---|
| 55 Kerala map sheets on pages 58–112 | The processor accepted 34 embedded main frames with WGS 84 control points. |
| 22 frames with paired vector strokes | The blue line denotes 2004–06 and the green line 2014–16. Both legend entries must agree with the dates on each accepted sheet. |
| 96 early and 56 later scene entries on pages 121–124 | A rate is reported for 491 transects with unique dates. A further 213 have date-based ranges. The remaining 54 have no rate because identifiers do not agree or an epoch is missing. |
| 4,449 baseline samples | 758 passed curvature, orientation, intersection and location checks. The median of the larger of the two offsets to the independent geometry used for screening was 24.7 m. The OSM shoreline has unknown epoch and positional error. This offset is a location check only. |
| 122 displacements larger than the map sensitivity allowance | 50 point landward and 72 seaward. These counts describe the selected transects. They provide no estimate of the share of the Kerala coast eroding. |

The companion older volume (local-only input: data/raw/Vol-3-Full.pdf) supplies historical context. No additional epoch was accepted without a verified coordinate transform. The generated page audit at data/derived/phase_iii/shoreline/atlas_pages.csv inventories both documents. No sheet summary was converted to a synthetic line.

## Measurement protocol

1. Clip the two sets of stroke centrelines to the main map frame, preserving disconnected paths. Interpolate longitude and latitude bilinearly from the four embedded controls and project to EPSG:32643. Source linework may include backwaters, creeks or other non-marine edges. Never sum unfiltered lengths to estimate coastline extent.
2. Use the earlier line as the reference baseline. Place stations 125 m from the start of each merged path and every 250 m thereafter, leaving room for a 60 m half-window on both sides. Reject a chord shorter than 60 m. Cast a perpendicular transect 200 m in both directions. Require a consistent landward side from the state polygon at both 250 m and 500 m.
3. Require a single intersection with each epoch and an early crossing within 0.1 m of the station. Both positions must lie within 200 m of an OSM shoreline. This can exclude large changes or complicated inlet geometry. It does not ensure every retained crossing is open coast.
4. Sign net shoreline movement (NSM) positively seaward. With two positions the shoreline change envelope (SCE) equals absolute movement. The endpoint rate (EPR) divides NSM by elapsed days converted to years using 365.2425 days per year. For mixed scenes, retain the smallest and largest values across candidate date pairs. No dates were corrected by guessing sheet identifiers. Two epochs do not support regression trend uncertainty or weighted regression.
5. Link only the latest intersection to its containing 250 m land cell. Aggregate multiple observations by median and retain counts. The linked slope, mangrove fraction, storm history and river distance describe the reporting cell. River distance does not establish a river mouth. Local sediment, wave energy, protection effectiveness and site geomorphology remain unresolved.

The computation follows the measurement concepts in the [USGS DSAS guide](https://www.usgs.gov/publications/digital-shoreline-analysis-system-dsas-version-51-user-guide). The Python implementation is independent of the DSAS software.

## Uncertainty and interpretation

The atlas describes nominal 5–5.8 m imagery, image registration to about one pixel, 6.25 m map planimetry at 1:25,000 and 3.125 m vertex simplification tolerance. The sensitivity allowance combines two 6.25 m terms, one 5.8 m pixel and the diagonal of an estimated PDF vertex step of 0.24 points scaled to each frame. This additive perturbation is about 25 m. It may double-count source effects and cannot account for all georeferencing errors, tidal conditions or seasonal displacement. It is neither a confidence interval nor a detection limit. The envelope of perturbed endpoint rates is retained for inspection. Apparent small movements cannot be interpreted as stability.

## Reproduction and evidence

Settings in config/shoreline_evidence.json and implementation in preprocessing_pipeline/research/shoreline.py generate local files under data/derived/phase_iii/shoreline/ and data/processed/hazards/phase_iii/coastal_erosion/. These geometries, tables, and final readiness metadata are generated outputs and are excluded from Git. The current [reproduction guide](REPRODUCE.md) describes the required local inputs and run order.
