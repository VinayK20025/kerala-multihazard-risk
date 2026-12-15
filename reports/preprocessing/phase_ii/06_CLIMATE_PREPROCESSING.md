> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../../feature_study/REPRODUCE.md).

# Climate preprocessing

The local IMD NetCDF was opened through GDAL raster support and verified as 2,192 daily bands, 0.25 degree support, `mm/day`, calendar `proleptic_gregorian`, 2020-01-01 through 2025-12-31. Daily source records and annual PRCPTOT, Rx1day, Rx5day, CDD (<1 mm/day) and CWD (>=1 mm/day) summaries are saved without 250 m downscaling. Annual indices are emitted only for complete calendar years at each source cell.

ERA5-Land annual temperatures provide 21 named bands at approximately 11.1 km support, bilinearly represented on the target grid with this limitation tagged. Six-year rainfall is insufficient for a stable SPI/SPEI climatology.
