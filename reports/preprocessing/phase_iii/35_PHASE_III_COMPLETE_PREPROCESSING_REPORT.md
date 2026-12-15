> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../../feature_study/REPRODUCE.md).

# Phase iii complete preprocessing report

The preprocessing run supports relative screening. The coastal erosion gate remains closed. Review missing support before any regional comparison.

## Evidence from kerala-study-20261214T205459Z

```json
{
  "status": "partial_with_documented_scientific_gaps",
  "run": "kerala-study-20261214T205459Z",
  "raw_before": 524,
  "raw_after": 524,
  "feature_store": {
    "columns": 167,
    "registered": 150,
    "common": 498448,
    "extension": 4344
  },
  "gates": {
    "flood": {
      "eligible": true,
      "features": [
        "slope_degree",
        "relative_1000m",
        "river_distance_m",
        "upstream_cells",
        "rx5day",
        "worldcover_fraction_built_up"
      ],
      "applicable": 607583,
      "valid": 606114,
      "fraction": 0.997582223334096,
      "missing_groups": [],
      "complete_by_group": {
        "storage": 606119,
        "drainage": 607578,
        "forcing": 607583,
        "runoff": 607583
      }
    },
    "landslide": {
      "eligible": true,
      "features": [
        "slope_degree",
        "relief_500m",
        "rx3day",
        "road_distance_m"
      ],
      "applicable": 607583,
      "valid": 606899,
      "fraction": 0.9988742278832686,
      "missing_groups": [],
      "complete_by_group": {
        "instability": 606899,
        "wetting": 607583,
        "disturbance": 607583
      }
    },
    "coastal_flood": {
      "eligible": true,
      "features": [
        "elevation_m",
        "slope_degree",
        "coast_distance_m",
        "spill_m"
      ],
      "applicable": 20108,
      "valid": 20108,
      "fraction": 1.0,
      "missing_groups": [],
      "complete_by_group": {
        "terrain": 20108,
        "marine_access": 20108
      }
    },
    "coastal_erosion": {
      "eligible": false,
      "features": [
        "slope_degree"
      ],
      "applicable": 838,
      "valid": 0,
      "fraction": 0.0,
      "missing_groups": [
        "shoreline_change",
        "wave_or_sediment"
      ],
      "complete_by_group": {
        "morphology": 837,
        "shoreline_change": 0,
        "wave_or_sediment": 0
      }
    },
    "drought": {
      "eligible": true,
      "features": [
        "spei12_frequency",
        "p_pet",
        "tc_vpd"
      ],
      "applicable": 607583,
      "valid": 504958,
      "fraction": 0.8310930358486001,
      "missing_groups": [],
      "complete_by_group": {
        "persistent_deficit": 506113,
        "supply": 605897,
        "demand": 605897
      }
    },
    "wildfire": {
      "eligible": true,
      "features": [
        "fuel",
        "tc_vpd",
        "tc_deficit",
        "tc_tmax",
        "tc_wind",
        "slope_degree",
        "road_distance_m"
      ],
      "applicable": 598276,
      "valid": 596594,
      "fraction": 0.9971885885444176,
      "missing_groups": [],
      "complete_by_group": {
        "fuel": 598276,
        "drying": 596595,
        "weather": 596595,
        "spread": 598275,
        "access": 598276
      }
    }
  },
  "readiness": {
    "flood": "conditional screening",
    "landslide": "conditional screening",
    "coastal_flood": "conditional screening",
    "coastal_erosion": "withheld",
    "drought": "conditional screening",
    "wildfire": "conditional screening",
    "MCDA": "eligible within complete domains",
    "entropy": "eligible within complete domains",
    "CRITIC": "eligible within complete domains",
    "membership": "eligible within complete domains",
    "clustering": "eligible within complete domains",
    "spatial": "eligible within complete domains",
    "population": "eligible within complete domains",
    "Monte Carlo": "eligible within complete domains",
    "vulnerability": "withheld",
    "historical": "descriptive only"
  },
  "coverage": {
    "before": 3348338,
    "after": 3348338,
    "eligible": 19,
    "context": 131
  },
  "exposure": {
    "source_centres": 37054719.895772465,
    "sum_resampling": 37055064.0,
    "relative_difference": 9.28638048014463e-06,
    "observed": 616201,
    "missing": 4676,
    "school": {
      "unique": 15894,
      "linked": 15885
    },
    "hospital": {
      "unique": 681,
      "linked": 653
    },
    "road": 137857.95645246631,
    "rail": 2210.514929597225,
    "administrative_links": {
      "subdistrict_id": 620280,
      "panchayat_id": 620280,
      "subbasin_id": 618712
    },
    "access_coverage": {
      "motorized_minutes": 0.9894101408169412,
      "walking_minutes": 0.9894101408169412
    }
  },
  "spatial": [
    {
      "neighbourhood": "rook",
      "edges": 2474370,
      "isolates": 7,
      "mean": 3.9852821090167616,
      "max": 4
    },
    {
      "neighbourhood": "queen",
      "edges": 4945208,
      "isolates": 0,
      "mean": 7.964875490636632,
      "max": 8
    },
    {
      "neighbourhood": "band500",
      "edges": 7411106,
      "isolates": 0,
      "mean": 11.936512384900713,
      "max": 12
    },
    {
      "neighbourhood": "knn8",
      "edges": 4967016,
      "isolates": 0,
      "mean": 8.0,
      "max": 8
    }
  ],
  "observations": {
    "flood": {
      "rows": 165,
      "geometry": 164,
      "dates": 165,
      "matched_cells": 0,
      "duplicates": 0
    },
    "landslide": {
      "rows": 7891,
      "geometry": 7890,
      "dates": 1,
      "matched_cells": 7871,
      "duplicates": 491
    }
  },
  "imputation": {
    "trials": 9,
    "adopted": 0
  },
  "normalisation": {
    "pairs": 24,
    "representations": 30
  },
  "membership": {
    "products": 96
  },
  "tests": "22 passed in 15.28s",
  "qa": {
    "passed": 32,
    "failed": 0,
    "warning": 2,
    "deferred": 3
  },
  "processing_seconds": 704.547,
  "storage_bytes": 762683672,
  "outputs": [
    "data/interim/phase_iii",
    "data/derived/phase_iii",
    "data/processed",
    "data/metadata/phase_iii"
  ]
}
```
