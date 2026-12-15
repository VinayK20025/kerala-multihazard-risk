> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../feature_study/REPRODUCE.md).

# Format-specific quality assessment

Raster minimum/maximum/mean/standard deviation and valid/missing pixel counts are computed window by window. Quantiles and sampled unique values are deterministic approximations. Vector geometry checks cover the full layer when it has at most 250,000 features; larger layers receive a bounded sample and are marked accordingly. CSV row counts and missingness are streamed; duplicate-row counts use the first chunk only.

## Assessment tables

See `data/metadata/RASTER_METADATA.csv`, `VECTOR_METADATA.csv`, `TABULAR_METADATA.csv`, `NETCDF_METADATA.csv`, `DOCUMENT_CATALOGUE.csv`, and `OTHER_FORMAT_AUDIT.csv`.

## Status counts

| format_family | status_counts |
| --- | --- |
| raster | {"readable": 1316} |
| vector | {"readable": 59, "requires_manual_review": 3, "partially_verified": 1} |
| tabular | {"readable": 81, "unsupported_format": 1} |
| netcdf | {"readable": 2} |
| documents | {"readable": 25} |
| other | {"not_assessed": 94, "corrupt_or_unreadable": 33, "readable": 3} |

A parser success establishes readability and metadata availability, not scientific validity. CRS, units, dates, source terms, coverage, and observation meaning remain separate review fields.
