# Data access, storage, and provenance

## What is and is not distributed

GitHub contains the source code, configurations, notebooks, documentation, and a partial provider register. It does not contain the 524 raw files, the complete file-level inventory, the earlier grid and Phase II products, the Phase III feature tables, or the generated maps and tables from the local study release. Some sources are large or carry provider-specific access and redistribution conditions. The code license does not change those conditions.

The project-level register is data/external_sources.csv. Its entries are not a complete download recipe: some versions, dates, licenses, and local input records remain unresolved. Check each provider record before acquiring or using a source. Do not assume the release's source bundle can be reconstructed from provider links alone.

## Local directory convention

- data/raw/: provider downloads and source documents, retained unchanged. Never overwrite an original with a processed version.
- data/interim/: temporary extraction and harmonisation products.
- data/derived/: generated feature products and diagnostics.
- data/processed/: grid, masks, feature stores, and analysis-ready products.
- data/metadata/: file inventories, checksums, lineage, run records, and validation evidence.
- outputs/ and results/: generated figures, tables, maps, and release products.

Data and output files are ignored by Git except the small documentation files explicitly allowed in .gitignore. Keep data local or publish it through a separately licensed, versioned data repository with a manifest.

## Acquiring and recording data

1. Check the provider link, exact product version, temporal range, spatial coverage, format, licence, access conditions, and required attribution in data/external_sources.csv and the provider record.
2. Acquire data through the provider's approved distribution method. Keep the provider download unmodified under data/raw/ and preserve sidecar files for formats such as shapefiles and BIL rasters.
3. Record the exact relative filename, provider, product/version, access date, native spatial and temporal support, CRS, licence, processing status, file size, and SHA-256 checksum. The current release's checksummed inventory is not included in this repository.
4. Preserve source-specific attribution and terms with every output. Do not redistribute restricted atlases, maps, or database files without permission.
5. Compare the local inputs with the configuration paths and required prior products before running the pipeline. The research workflow checks the raw files against data/metadata/MASTER_FILE_INVENTORY.csv and expects frozen reference-grid and Phase II products. A new inventory is necessary but does not by itself recreate those baseline products.

## Known access constraints

The release includes source types with different access conditions, including agency event maps, NASA FIRMS data, geospatial soil databases, and OpenStreetMap extracts. NASA FIRMS requires an API key for some download routes. The reviewer and manuscript PDFs referenced in local evidence records are not redistributed here and are not required to run the core feature-study stages. Do not put personal download folders, credentials, or editor correspondence in tracked configuration.


The Phase II configuration requires the frozen 250 m reference grid and mask before it can even produce a dry-run plan. The generic config/preprocessing.yaml workflow is an earlier preparation configuration whose expected grid dimensions differ from the frozen Phase II grid. Do not treat it as a replacement for the missing baseline. The source release does not currently contain a clean procedure and input bundle that recreates that exact baseline from scratch.
For run order and the limits on exact reproduction from this source-only checkout, see the [reproduction guide](../reports/feature_study/REPRODUCE.md).
