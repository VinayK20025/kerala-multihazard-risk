> **Source distribution note:** Reported values summarize the local release identified in RELEASE.json. The raw data and generated figure/table files are not included in this GitHub source distribution; see the [reproduction guide](REPRODUCE.md).

# Where environmental susceptibility and exposure coincide in Kerala

**Feature-based assessment · 250 m reporting grid · partial with documented scientific gaps**

## Main findings

Across 31,134 km² with complete inland support, 4,647 cells covering 290.2 km² reached the hotspot threshold in at least 800 of 1,000 methodological scenarios. They contained an estimated **111,657 people**, 34 mapped school records, 4 hospital records and 505 km of mapped roads. Palakkad and Idukki accounted for 61.2% of this area. These are screening results for the observed domain.

The top decile of mean inland susceptibility contained 1,944,569 people. Adding population and built exposure changed the locations selected. The upper decile of the resulting relative priority index contained 6,523,574 people, 4,905 school records and 231 hospital records. Higher population in this selection partly follows from the construction of the index. Neither tally estimates harm or expected loss.

The hotspot persistence figure is generated at results/18_publication/figures/fig21.png during a complete local release. Figure files are excluded from this source distribution.

## Study design

The study asks whether combinations of environmental conditions recur across plausible choices of indicators, transformations and weights. Historical inventories are uneven, so the primary scores follow physical hypotheses and no event classifier is fitted. The fixed EPSG:32643 grid contains 620,877 land centres. Of these, 498,448 (80.3%) support the comparison across inland flooding, landslide, drought and wildfire. Only 4,344 also support the coastal extension. Area uses projected corners transformed into EPSG:6933 and fractional state coverage. The restricted inland support contains an estimated 26,334,276 people with available counts.

The local drought archive has [published release metadata](https://zenodo.org/records/20368514) matching its checksum. Requiring 360 observed finite monthly values in 1981–2010 restricts the 12-month drought indicator to 82.7% of all reporting centres. Some western source cells are unavailable. Recent precipitation and atmospheric summaries use 2020–25 and 2018–24 respectively. Their separate reference periods support a cross-sectional comparison only.

## Six process pathways

| Pathway | Applicable centres | Scored | Coverage | Estimated people in upper decile |
|---|---:|---:|---:|---:|
| flood | 607,583 | 606,114 | 99.8% | 7,707,964 |
| landslide | 607,583 | 606,899 | 99.9% | 805,199 |
| coastal flood | 20,108 | 20,108 | 100.0% | 152,854 |
| coastal erosion | 838 | 0 | 0.0% | Withheld |
| drought | 607,583 | 504,958 | 83.1% | 2,628,856 |
| wildfire | 598,276 | 596,594 | 99.7% | 2,620,634 |

Inland flooding combines local storage, channel proximity, upstream support, five-day rain and built cover. The landslide assessment represents instability, wetting and road disturbance. It lacks validated material strength and fine-scale geology. Drought combines prolonged deficit frequency, precipitation relative to evaporative demand and atmospheric dryness. The wildfire index describes potential fuel, drying, weather, slope and access conditions. Its coverage includes plantations.

Coastal inundation represents topographic potential. Changing the distance and barrier assumptions moved the eligible set from 1,760 to 78,278 cells. The coastal extension’s high-score set contained 80,900 people. The union of the five individual high-score sets contained 12,819,462 people after counting each centre once.

The [shoreline audit](SHORELINE_EVIDENCE.md) recovered 758 two-period transects from 22 of 55 Kerala atlas sheets. Only 209 of the 838 mapped coastal cells have a linked observation. Tidal conditions and local errors remain uncertain. Patchy observations and missing wave or sediment evidence prevent a defensible erosion ranking. These measurements have no influence on the scores or historical comparisons.

The individual assessment figure is generated at results/18_publication/figures/fig09.png during a complete local release. Figure files are excluded from this source distribution.

## Why these locations recur

The table compares mean process scores within persistent cells and within all comparable cells. Shared gradients, including elevation-related climate and slope, can affect several scores. These associations do not demonstrate triggering or a causal cascade.

| Hazard | Persistent cells | All comparable cells |
|---|---:|---:|
| flood | 0.376 | 0.357 |
| landslide | 0.730 | 0.486 |
| drought | 0.687 | 0.537 |
| wildfire | 0.667 | 0.565 |

Mean slope averaged 23.400 degrees in persistent cells and 11.152 across comparable cells. Vapour pressure deficit averaged 1.051 kPa in persistent cells and 0.929 across comparable cells. Mean annual five-day maximum averaged 361.578 mm in persistent cells and 311.563 across comparable cells. Deficit frequency averaged 0.379 fraction in persistent cells and 0.312 across comparable cells.

## Spatial structure and sensitivity

The highest pairwise P90 lift was 3.26 for landslide and wildfire, based on 595,984 common centres. Global Moran’s I ranged from 0.947 to 0.962. Across the four neighbourhood definitions the number of positive Gi* hotspots after adjustment ranged from 20,501 to 113,594. The shared climate support makes the exchangeable-cell null optimistic. Use these results to describe spatial structure. The environmental clustering selected 4 profiles. Their physical medians are written to results/09_hotspot_typologies/profiles.csv during a complete local release.

Switching from the mean to the maximum changed the upper decile substantially, with Jaccard overlap 0.259. Ordered averaging yielded 0.371. The agreement threshold also matters. Raising it from 75% to 90% reduced selected land from 435.7 to 71.0 km². From draw 950 to 1,000, mean absolute change in cell frequency was 0.00144. Methodological agreement provides no estimate of occurrence probability.

## District comparisons

Rows are ordered by persistent area. Rank intervals describe the 5th to 95th percentiles across scenario rankings by hotspot share. Coverage is the share of fractional land assessed within each district. Low coverage can materially affect the ordering.

| District | Coverage | Baseline hotspot share | Persistent km² | People in persistent cells | Rank interval |
|---|---:|---:|---:|---:|---:|
| Palakkad | 95.2% | 13.0% | 112.3 | 59,373 | 1.0–8.0 |
| Idukki | 98.0% | 10.2% | 65.4 | 19,073 | 4.0–10.0 |
| Kottayam | 92.1% | 16.0% | 29.9 | 10,466 | 1.0–11.0 |
| Ernakulam | 65.5% | 18.3% | 29.0 | 4,687 | 1.0–9.0 |
| Kollam | 93.8% | 9.1% | 15.4 | 7,845 | 2.0–12.0 |
| Thiruvananthapuram | 92.4% | 6.0% | 12.5 | 2,395 | 4.0–12.0 |
| Kozhikode | 45.7% | 25.2% | 10.2 | 1,954 | 1.0–6.0 |
| Pathanamthitta | 97.8% | 7.4% | 10.2 | 3,043 | 2.0–11.0 |
| Malappuram | 77.8% | 5.2% | 4.1 | 1,284 | 4.0–12.0 |
| Thrissur | 76.1% | 10.3% | 0.9 | 1,396 | 3.0–13.0 |
| Kasaragod | 76.6% | 7.1% | 0.0 | 0 | 1.0–13.0 |
| Kannur | 49.2% | 9.6% | 0.0 | 0 | 2.0–12.5 |
| Wayanad | 93.6% | 0.7% | 0.0 | 0 | 11.0–14.0 |
| Alappuzha | 43.2% | 0.0% | 0.0 | 0 | 11.0–14.0 |

A further 2,529 grid centres lack the Phase II district assignment. They remain in the statewide analysis when otherwise eligible. The generated administrative table at results/17_administrative_assessment/scale.csv also compares subdistrict, panchayat, block, and subbasin support.

## Historical plausibility

| Source | P90 capture | Concentration | 95% spatial block interval |
|---|---:|---:|---:|
| dans_kerala_landslide_inventory | 44.2% | 4.42 | 3.44–6.30 |
| gsi_landslide_inventory | 38.1% | 3.81 | 2.90–5.14 |
| GFD union, slope dependent | 5.0% | 0.50 | 0.19–1.32 |
| MCD64 | 5.1% | 0.51 | 0.07–1.16 |
| FIRMS high confidence | 9.1% | 0.91 | 0.50–1.60 |

Landslide inventories show disproportionate concentration. The flood diagnostic and both fire comparisons do not give clear support for enrichment at this cutoff. The satellite flood product has a terrain filter and its local export lacks band names. The flood comparison is conditional on the catalogue band order. Burned areas and active detections may include agricultural burning. Survey coverage, duplicate sites, temporal mismatch and shared sources preclude independent performance claims. No event-free locations were manufactured.

## Interpretation and boundaries

The analysis identifies candidate zones for further investigation. The strongest evidence concerns spatial concurrence and sensitivity to method. Field verification is particularly important for flood and wildfire. A broader study would need dated coastlines with positional errors, complete drainage topology, independent event coverage, matched weather periods, and defensible household and service data. Counts use modelled population and mapped assets. Their dates and completeness vary. Neither vulnerability nor loss is estimated.

See [methods and sources](METHODS.md), [22 experiments](EXPERIMENTS.md), the generated figure captions at results/18_publication/captions.csv and [reproduction instructions](REPRODUCE.md).
