# Raw data guide

This folder is the local landing area for provider source files and source documents. Raw data are not included in the GitHub repository. The folder is ignored by Git except for this guide and the citation guidance.

The current study release analysed 524 local files grouped into 417 logical source records. Those counts describe that release, not the contents of a fresh clone. The matching file-level inventory, SHA-256 values, source versions, and all input files are not included here. The tracked [external source register](../external_sources.csv) is a partial acquisition starting point, not a complete or frozen raw-data inventory.

## Handling source files

- Download each source from an authorized provider and retain the original file unchanged.
- Preserve all related files for multi-file formats such as shapefiles, BIL rasters, and database packages.
- Keep the downloaded directory structure expected by the project configuration. Do not rename files without updating the configuration and provenance records.
- Record provider, exact product and version, URL or DOI, access date, license, native support, CRS, file size, checksum, and processing decisions.
- Do not infer a product from a filename alone. Verify metadata, units, dates, and coverage.
- Do not commit raw data, personal files, credentials, or restricted maps. Check provider terms before sharing derivatives.

A full run requires more than this raw folder. It also needs the file inventory, frozen reference grid, and Phase II products described in the [data access guide](../../docs/DATA_ACCESS.md) and [reproduction guide](../../reports/feature_study/REPRODUCE.md).
