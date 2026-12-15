> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../../feature_study/REPRODUCE.md).

# Spatial framework validation

Stable centre identifiers and the original affine transform take precedence over the legacy 1192 by 2065 footprint. Fractional coverage uses 16 subpoints.

## Evidence from kerala-study-20261214T205459Z

```json
{
  "raw": 524,
  "bytes": 17615853762,
  "groups": 417,
  "zip": 79,
  "prior_verified": 113,
  "prior_reports": 43,
  "phase2": "kerala-phase-ii-20261214T195012Z",
  "invalid_parquet": [
    [
      "data/processed/impacts/disaster_impact_catalogue.parquet",
      "Parquet magic bytes not found in footer. Either the file is corrupted or this is not a parquet file."
    ]
  ],
  "free": 73667039232,
  "ram": 25439199232,
  "cpu": 16,
  "python": "3.13.5",
  "categories": {
    "deferred": 283,
    "evaluation": 60,
    "supplementary": 51,
    "documentation": 49,
    "invalid": 33,
    "duplicate": 18,
    "primary": 18,
    "exposure": 7,
    "vulnerability": 5
  },
  "grid": {
    "bounds": [
      475500.0,
      907000.0,
      775000.0,
      1424750.0
    ],
    "land": 620877,
    "area_km2": 38809.80822316363,
    "buffer": 859820,
    "width": 1198,
    "height": 2071,
    "crs": "EPSG:32643",
    "cells": 620877,
    "transform": [
      250,
      0,
      475500,
      0,
      -250,
      1424750
    ]
  }
}
```
