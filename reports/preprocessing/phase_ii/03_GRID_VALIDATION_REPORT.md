> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../../feature_study/REPRODUCE.md).

# Reference grid validation

The analysis grid is 1198 x 2071 cells, 250 m, EPSG:32643, with 620,877 land cells. Extent: [475500.0, 907000.0, 775000.0, 1424750.0]. Boundary comparison in the existing validation record is verified; dimensions differ from manuscript-reported legacy values and were not forced to match. Stable cell IDs were preserved and checked for uniqueness.

Supplemental index: `data/processed/reference/phase_ii_grid_index_250m.parquet`. District names are joined where supplied by the existing district polygons; subdistrict, panchayat and basin IDs remain null because no verified join was prepared.
