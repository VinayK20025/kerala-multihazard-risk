> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../../feature_study/REPRODUCE.md).

# Hydrology feature report

Code 247 matches the zero accumulation footprint. Mask it. The conditioned surface uses morphological filling with lake, reservoir and edge seeds. Routed signed heights have negative values and remain diagnostic.

## Evidence from kerala-study-20261214T205459Z

```json
{
  "code247": 281198,
  "matches_zero_accumulation": true,
  "cut": 953,
  "nonincreasing": 0,
  "balance_mismatch": 663,
  "links": 183203,
  "outlets": 2424,
  "filled": 23079,
  "thresholds": [
    {
      "threshold": 25,
      "stream_cells": 21341,
      "negative_height": 7371,
      "river_within_500m": 0.4792370664668373
    },
    {
      "threshold": 100,
      "stream_cells": 11797,
      "negative_height": 7459,
      "river_within_500m": 0.7020833333333333
    },
    {
      "threshold": 400,
      "stream_cells": 6402,
      "negative_height": 6118,
      "river_within_500m": 0.8752610594266186
    }
  ],
  "features": 10,
  "coverage": {
    "cell_id": 1.0,
    "upstream_cells": 0.99663,
    "upstream_km2": 0.99663,
    "twi": 0.98869,
    "stream_power": 0.98869,
    "specific_area_m": 0.99663,
    "river_distance_m": 1.0,
    "stream_distance_m": 1.0,
    "water_distance_m": 1.0,
    "reservoir_distance_m": 1.0,
    "stream_density": 1.0
  }
}
```
