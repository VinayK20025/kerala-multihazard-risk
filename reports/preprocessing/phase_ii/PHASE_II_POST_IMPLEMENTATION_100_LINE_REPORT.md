> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../../feature_study/REPRODUCE.md).

# Phase II Post-Implementation Report
01. Run ID: kerala-phase-ii-20261214T195012Z
02. Execution status: partial_with_documented_scientific_gaps
03. Execution start (UTC): 2026-12-14T19:50:12.040086+00:00
04. Execution end (UTC): 2026-12-14T20:09:26.620310+00:00
05. Accumulated run duration (seconds): 617.944
06. Raw inventory rows: 524
07. Logical dataset groups in Phase I register: 417
08. Raw SHA-256 matches before work: 524/524
09. Raw SHA-256 matches after work: 524/524
10. Raw source files were preserved and no external files were downloaded.
11. Analysis CRS: EPSG:32643
12. Analysis resolution: 250 m only
13. Frozen grid width: 1198 cells
14. Frozen grid height: 2071 cells
15. Frozen Kerala land cells: 620877
16. Grid extent: BoundingBox(left=475500.0, bottom=907000.0, right=775000.0, top=1424750.0); land area from pixel centers: 38804.812 km2
17. Boundary geometry comparison status: verified in the existing Phase I validation record.
18. Manuscript legacy dimensions remain a comparison and were not forced onto the analysis grid.
19. Stable spatial cell identifiers unique: True
20. Supplemental grid index: data/processed/reference/phase_ii_grid_index_250m.parquet
21. Terrain derivative bands: elevation_m, slope_degree, aspect_sin, aspect_cos, tpi_3x3_m, tri_3x3_m
22. Terrain derivatives were computed from the 30 m DEM before 250 m aggregation.
23. Terrain target cells with elevation: 620874
24. Slope uses Horn 3x3 in degrees; aspect uses circular sine and cosine components.
25. Terrain ruggedness and topographic position use an eight-neighbour 3x3 window.
26. Hydrology products aligned: 2; source support remains 15 arc-seconds.
27. Flow direction codes were resampled with nearest neighbour only.
28. HAND, conditioned drainage networks and hydrological graphs were withheld.
29. IMD daily rainfall bands: 2192
30. IMD rainfall source units: mm/day
31. IMD rainfall remains at its native 0.25 degree support.
32. IMD daily valid records: 252080
33. IMD missing daily records: 471280
34. Annual rainfall metrics: PRCPTOT, Rx1day, Rx5day, CDD and CWD.
35. Complete IMD annual index rows: 690
36. Incomplete annual rainfall years are withheld from annual indices.
37. ERA5-Land annual temperature bands: 21
38. ERA5-Land native support is approximately 11.1 km; 250 m values are not independent observations.
39. SPI/SPEI were not computed from the six-year rainfall baseline.
40. WorldCover fraction bands: 11
41. WorldCover target land coverage: 1.0
42. WorldCover maximum class-fraction sum error: 1.1920928955078125e-07
43. WorldCover fractions use nearest aligned 10 m categorical pixels aggregated to 250 m.
44. Population exposure reuses Phase I WorldPop 2024 modeled counts.
45. WorldPop cell sums retain the source model support and are not observed household counts.
46. Shared feature store land-cell rows: 620877
47. Shared feature store columns: 55
48. Registered feature definitions: 47
49. Correlation sample rows: 10000
50. Descriptive pairwise correlation records: 820
51. No scaling or feature selection was fit on validation data.
52. Flood candidate observation rows: 165
53. Landslide candidate observation rows: 7891
54. Coastal flood/erosion candidate rows: 0/0
55. Drought/wildfire candidate rows: 0/0
56. Candidate observations are positive evidence only; no verified absence labels were created.
57. Optional IBTrACS regional points/storms: 12204/702
58. Cyclone track points are not local impact observations.
59. Hazard bundles created: 6; all reference the shared cell feature store.
60. Hazard bundle eligibility is not equivalent to training readiness.
61. Flood elevation and slope are excluded from primary configurations pending leakage review.
62. Two Phase I candidate events remain under manual independence review.
63. Spatial block size: 25000 m
64. Five deterministic spatial fold candidates were generated.
65. Spatial partitions still require buffer and event-independence review.
66. Temporal partitions remain candidate-only; no independent holdout was verified.
67. Missing values remain explicit; no unsupported imputation was executed.
68. DEM voids were not interpolated; no causal cascade inference was made.
69. No final susceptibility model or calibrated risk score was produced.
70. No vulnerability or coping-capacity score was produced.
71. No composite multi-hazard risk aggregation was performed.
72. No independent loss-validation dataset was verified.
73. Scientific blockers registered: 15
74. Quality validation passed/warnings: 27/0
75. Quality validation failed/deferred: 0/0
76. Automated tests collected/passed: 12/12
77. Automated tests failed/skipped: 0/0
78. Test coverage was not measured.
79. Phase II outputs use separate paths and preserve historical Phase I reports.
80. Interim and derived roots: data/interim/phase_ii; data/derived/phase_ii
81. Processed predictor and hazard roots: data/processed/predictors/phase_ii; data/processed/hazards/phase_ii
82. Feature store and metadata roots: data/processed/feature_store/phase_ii; data/metadata/phase_ii
83. Report root: reports/preprocessing/phase_ii
84. Reports numbered 00 through 23 accompany this summary in the report root.
85. See the master dataset manifest for output checksums, status, lineage and limits.
86. See the feature dictionary for units, support, methods and eligibility notes.
87. See the blocker register for required data and next steps.
88. Individual hazard modeling: Not ready; labels and independent domains need validation.
89. Spatial cross-validation: Conditionally ready; block folds need spatial buffer review.
90. Independent event validation: Not ready; candidate events are not independent verified holdouts.
91. Feature ablation: Conditionally ready after leakage-safe labels and event partitions are approved.
92. Model calibration: Not ready; no validated event outcome set is available.
93. Multi-hazard aggregation: Not ready; hazard-specific outputs are not calibrated.
94. Directional interaction analysis: Not ready; temporal event linkage is missing.
95. Cascade hypothesis testing: Not ready; no validated hydrological/event graph is available.
96. Vulnerability assessment: Not ready; indicator definitions and coverage are unresolved.
97. Composite risk assessment: Not ready; calibrated hazard and vulnerability inputs are absent.
98. Independent loss validation: Not ready; the legacy catalogue is invalid and no replacement was verified.
99. Execution status is partial with documented scientific gaps; downstream claims must respect product support.
