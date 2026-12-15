> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../feature_study/REPRODUCE.md).

# Cascade-data readiness

The repository contains candidate rivers, basins, watersheds, flow-direction/accumulation rasters, and cyclone/event tracks. These sources require CRS, topology, temporal, completeness, and lineage checks before graph construction. Spatial overlap or candidate flow connectivity will not be described as physical triggering.

Hydrological nodes/edges and event interaction candidates are not emitted where validated flow direction, catchment IDs, and temporally matched occurrence data are absent. Review comment requests for held-out directional-model comparisons remain future modelling work.
