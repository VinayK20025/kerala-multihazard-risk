> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../../feature_study/REPRODUCE.md).

# Remote sensing and land cover

The existing Phase I ESA WorldCover 2021 dominant-class raster was reused. Phase II class-area fractions were computed by nearest reprojection to an aligned 10 m UTM grid followed by 25 x 25 categorical subpixel frequency aggregation. Generated 11 class fraction bands; land coverage=1.0.

Dynamic World, Sentinel-1 and MCD64A1 data were not promoted to derived occurrence features where band/quality semantics or temporal coverage could not be verified. No vegetation index or burned-area label was fabricated.
