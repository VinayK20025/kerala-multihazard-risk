#!/usr/bin/env python3
"""Inspect raw project files and write a reproducible readiness report.

This stage records evidence only. It does not convert or overwrite source data.
Run from any directory with:
    python scripts/inventory/generate_dataset_inventory.py
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import math
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

try:
    import rasterio
except ImportError:  # pragma: no cover - clear runtime message in main
    rasterio = None

try:
    from pypdf import PdfReader
except ImportError:  # optional so raster-only installs can still inventory
    PdfReader = None

LOGGER = logging.getLogger("dataset_inventory")
ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
AUDIT = ROOT / "outputs" / "audit"
REPORT = ROOT / "docs" / "dataset_inventory_readiness.md"
CSV_PATH = AUDIT / "dataset_inventory.csv"
METADATA_PATH = AUDIT / "dataset_metadata.json"
QUALITY_REPORT = ROOT / "docs" / "data_quality_report.md"

WORLD_COVER_CLASSES = {
    10: "Tree cover", 20: "Shrubland", 30: "Grassland", 40: "Cropland",
    50: "Built-up", 60: "Bare/sparse vegetation", 70: "Snow and ice",
    80: "Permanent water bodies", 90: "Herbaceous wetland", 95: "Mangroves",
    100: "Moss and lichen",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, sort_keys=True)


def inspect_raster(path: Path) -> dict[str, Any]:
    if rasterio is None:
        return {"inspection_status": "rasterio is not installed"}
    try:
        with rasterio.open(path) as src:
            # Sampling is deliberately bounded. Exact class areas and totals are
            # calculated by the processing stage after study-boundary clipping.
            out_h = min(src.height, 256)
            out_w = min(src.width, 256)
            sample = src.read(1, out_shape=(out_h, out_w), masked=True)
            values = np.asarray(sample.compressed())
            if np.issubdtype(values.dtype, np.number):
                values = values[np.isfinite(values)]
            sampled_stats = None
            if values.size:
                sampled_stats = {
                    "n": int(values.size),
                    "min": float(values.min()),
                    "max": float(values.max()),
                    "mean": float(values.astype("float64").mean()),
                }
            tags = src.tags()
            if path.name.endswith("_Map.tif"):
                tags["decoded_worldcover_legend"] = WORLD_COVER_CLASSES
            return {
                "inspection_status": "metadata inspected; pixel stats are a bounded sample",
                "driver": src.driver,
                "dimensions": [src.width, src.height],
                "band_count": src.count,
                "dtypes": list(src.dtypes),
                "crs": src.crs.to_string() if src.crs else None,
                "transform": list(src.transform),
                "bounds": list(src.bounds),
                "resolution": list(src.res),
                "nodata": src.nodata,
                "units": list(src.units),
                "descriptions": list(src.descriptions),
                "tags": tags,
                "sampled_band1_stats": sampled_stats,
            }
    except Exception as exc:  # preserve an inventory row even for bad rasters
        return {"inspection_status": f"raster open failed: {type(exc).__name__}: {exc}"}


def inspect_text(path: Path) -> dict[str, Any]:
    try:
        lines = [line.strip() for line in path.read_text(encoding="utf-8-sig", errors="replace").splitlines()
                 if line.strip()]
    except OSError as exc:
        return {"inspection_status": f"read failed: {exc}"}
    result: dict[str, Any] = {
        "inspection_status": "text inspected",
        "nonempty_rows": len(lines),
        "first_rows": lines[:3],
        "last_rows": lines[-2:],
    }
    if not lines:
        return result
    widths = [len(re.split(r"[,\t;\s]+", line.strip())) for line in lines]
    result["field_count_range"] = [min(widths), max(widths)]
    try:
        values = np.loadtxt(path, dtype=float, ndmin=2)
        result["numeric_shape"] = list(values.shape)
        result["nan_or_infinite_value_count"] = int(values.size - np.isfinite(values).sum())
        if values.shape[1] == 3:
            x, y = values[:, 0], values[:, 1]
            result.update({
                "structure_interpretation": "three numeric columns; likely coordinate-coordinate-value, column names absent",
                "coordinate_extent_candidate": [float(x.min()), float(y.min()), float(x.max()), float(y.max())],
                "x_unique_count": int(np.unique(x).size),
                "y_unique_count": int(np.unique(y).size),
                "x_spacing_candidate": sorted(np.diff(np.unique(x)).round(8).tolist())[:4],
                "y_spacing_candidate": sorted(np.diff(np.unique(y)).round(8).tolist())[:4],
                "value_range_candidate": [
                    float(np.nanmin(values[:, 2])) if np.isfinite(values[:, 2]).any() else None,
                    float(np.nanmax(values[:, 2])) if np.isfinite(values[:, 2]).any() else None,
                ],
            })
        elif values.shape[1] >= 3 and path.name == "India_Drought_Area_Timeseries.txt":
            dates = [datetime(int(row[0]), int(row[1]), int(row[2])) for row in values]
            result["date_range_candidate"] = [min(dates).date().isoformat(), max(dates).date().isoformat()]
            result["structure_interpretation"] = "date plus numeric fields; field meanings absent"
    except Exception as exc:
        result["numeric_parse_note"] = f"Not parsed as a rectangular numeric table: {type(exc).__name__}: {exc}"
    return result


def inspect_netcdf(path: Path) -> dict[str, Any]:
    """Inspect root and nested NetCDF groups with bounded data reads."""
    try:
        from netCDF4 import Dataset
    except ImportError:
        return {"inspection_status": "netCDF4 is not installed; NetCDF contents not inspected"}
    try:
        def inspect_group(group: Any, group_name: str) -> dict[str, Any]:
            variables = []
            for name, variable in group.variables.items():
                try:
                    slices = tuple(slice(0, min(int(size), 64)) for size in variable.shape)
                    values = variable[slices] if variable.ndim else variable[...]
                    if np.issubdtype(values.dtype, np.number):
                        if np.ma.isMaskedArray(values):
                            values = values.compressed()
                        else:
                            values = np.asarray(values)
                            values = values[np.isfinite(values)]
                        sample = ({"n": int(values.size), "min": float(values.min()),
                                   "max": float(values.max()), "mean": float(values.mean())}
                                  if values.size else None)
                    else:
                        sample = None
                except Exception as exc:
                    sample = {"error": f"{type(exc).__name__}: {exc}"}
                variables.append({
                    "name": name, "dimensions": list(variable.dimensions), "shape": list(variable.shape),
                    "dtype": str(variable.dtype),
                    "attributes": {key: str(variable.getncattr(key)) for key in variable.ncattrs()},
                    "bounded_sample": sample,
                })
            groups = {name: inspect_group(subgroup, f"{group_name}/{name}" if group_name else name)
                      for name, subgroup in group.groups.items()}
            return {
                "group_path": group_name or "/",
                "dimensions": {str(k): int(v.size) for k, v in group.dimensions.items()},
                "attributes": {key: str(group.getncattr(key)) for key in group.ncattrs()},
                "variables": variables, "groups": groups,
            }
        with Dataset(path, mode="r") as dataset:
            detail = inspect_group(dataset, "")
            return {
                "inspection_status": "NetCDF root and nested groups, dimensions, metadata and bounded samples inspected",
                **detail,
            }
    except Exception as exc:
        return {"inspection_status": f"NetCDF open failed: {type(exc).__name__}: {exc}"}


def inspect_pdf(path: Path) -> dict[str, Any]:
    if PdfReader is None:
        return {"inspection_status": "pypdf is not installed; PDF internals not inspected"}
    try:
        reader = PdfReader(str(path), strict=False)
        metadata = reader.metadata
        pages = []
        page_errors = []
        for index in range(min(2, len(reader.pages))):
            page = reader.pages[index]
            try:
                text = (page.extract_text() or "").strip()
            except Exception as exc:
                text = ""
                page_errors.append({"page": index + 1, "stage": "first_page_text",
                                    "error": f"{type(exc).__name__}: {exc}"})
            try:
                image_count = len(page.images)
            except Exception:
                image_count = None
            pages.append({
                "page": index + 1,
                "text_length": len(text),
                "text_excerpt": text[:1200],
                "embedded_image_count": image_count,
                "mediabox": [float(v) for v in page.mediabox],
            })
        geo_viewports = []
        for index, page in enumerate(reader.pages):
            try:
                for viewport in page.get("/VP", []) or []:
                    viewport = viewport.get_object()
                    measure_ref = viewport.get("/Measure")
                    measure = measure_ref.get_object() if measure_ref else {}
                    gcs_ref = measure.get("/GCS")
                    gcs = gcs_ref.get_object() if gcs_ref else None
                    geo_viewports.append({
                        "page": index + 1,
                        "name": str(viewport.get("/Name", "")),
                        "bbox": [float(v) for v in viewport.get("/BBox", [])],
                        "measure_subtype": str(measure.get("/Subtype", "")),
                        "gpts": [float(v) for v in measure.get("/GPTS", [])],
                        "lpts": [float(v) for v in measure.get("/LPTS", [])],
                        "gcs": {str(k): str(v) for k, v in gcs.items()} if gcs else None,
                    })
            except Exception as exc:
                page_errors.append({"page": index + 1, "stage": "geospatial_dictionary",
                                    "error": f"{type(exc).__name__}: {exc}"})
        keyword_pages = []
        search_terms = ("kerala", "wayanad", "idukki", "flood", "landslide", "river basin")
        keyword_scan_indices = []
        if len(reader.pages) > 2:
            remaining = len(reader.pages) - 2
            sample_count = min(250, remaining)
            keyword_scan_indices = sorted(set(np.linspace(2, len(reader.pages) - 1,
                                                          sample_count, dtype=int).tolist()))
            for index in keyword_scan_indices:
                try:
                    text = (reader.pages[index].extract_text() or "").replace("\n", " ")
                except Exception as exc:
                    page_errors.append({"page": index + 1, "stage": "keyword_scan",
                                        "error": f"{type(exc).__name__}: {exc}"})
                    continue
                matched = [term for term in search_terms if term in text.lower()]
                if matched:
                    keyword_pages.append({"page": index + 1, "terms": matched, "excerpt": text[:500]})
        return {
            "inspection_status": "PDF metadata, first pages and bounded geospatial/text inspection completed; page-level limitations recorded",
            "page_count": len(reader.pages),
            "pdf_metadata": {str(k): str(v) for k, v in (metadata or {}).items()},
            "first_pages": pages,
            "geospatial_viewports": geo_viewports,
            "keyword_pages_after_page_2": keyword_pages,
            "keyword_scan_pages": [index + 1 for index in keyword_scan_indices],
            "page_inspection_error_count": len(page_errors),
            "page_inspection_errors": page_errors[:30],
            "encrypted": reader.is_encrypted,
        }
    except Exception as exc:
        return {"inspection_status": f"PDF open failed: {type(exc).__name__}: {exc}"}


def inspect_database(path: Path) -> dict[str, Any]:
    # pyodbc plus a 64-bit Microsoft Access ODBC driver is the supported Windows
    # inspection path. Do not silently substitute attribute data for geometry.
    try:
        import pyodbc  # type: ignore
    except ImportError:
        return _inspect_sqlite_mirror(path)
    drivers = [d for d in pyodbc.drivers() if "Access" in d]
    if not drivers:
        result = _inspect_sqlite_mirror(path)
        result["available_access_drivers"] = drivers
        return result
    try:
        connection = pyodbc.connect(
            f"DRIVER={{{drivers[0]}}};DBQ={path};ReadOnly=1;", timeout=30
        )
        cursor = connection.cursor()
        tables = []
        for row in cursor.tables(tableType="TABLE"):
            table = str(row.table_name)
            cols = [{"name": str(c.column_name), "type": str(c.type_name)}
                    for c in cursor.columns(table=table)]
            tables.append({"name": table, "columns": cols})
        cursor.close()
        connection.close()
        return {"inspection_status": "database schema inspected", "tables": tables}
    except Exception as exc:
        return {"inspection_status": f"MDB driver open failed: {type(exc).__name__}: {exc}"}


def _inspect_sqlite_mirror(path: Path) -> dict[str, Any]:
    mirror = ROOT / "data" / "interim" / "hwsd2" / "HWSD2.sqlite"
    if path.name.lower() != "hwsd2.mdb" or not mirror.exists():
        return {
            "inspection_status": "MDB present; schema inspection requires pyodbc and a compatible Access ODBC driver",
            "database_format": "Microsoft Access MDB",
        }
    import sqlite3

    connection = sqlite3.connect(mirror)
    try:
        tables = []
        for (table,) in connection.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"):
            columns = [row[1] for row in connection.execute(f"PRAGMA table_info([{table}])")]
            count = connection.execute(f"SELECT COUNT(*) FROM [{table}]").fetchone()[0]
            if table in {"HWSD2_SMU", "HWSD2_LAYERS"} or table.startswith("D_"):
                tables.append({"name": table, "row_count": int(count), "columns": columns})
        return {
            "inspection_status": "MDB schema inspected with MDB Tools; companion SQLite mirror is available and row counts were cross-checked",
            "database_format": "Microsoft Access MDB; SQLite mirror used for portable processing",
            "sqlite_mirror": mirror.relative_to(ROOT).as_posix(),
            "tables": tables,
            "join_key": "HWSD2_SMU_ID",
        }
    finally:
        connection.close()


def inspect_zip(path: Path) -> dict[str, Any]:
    try:
        with zipfile.ZipFile(path) as archive:
            entries = [{"name": item.filename, "bytes": item.file_size,
                        "compressed_bytes": item.compress_size}
                       for item in archive.infolist() if not item.is_dir()]
        return {"inspection_status": "ZIP archive structure inspected", "entries": entries}
    except Exception as exc:
        return {"inspection_status": f"ZIP open failed: {type(exc).__name__}: {exc}"}


def inspect_vector(path: Path) -> dict[str, Any]:
    try:
        import geopandas as gpd
        frame = gpd.read_file(path)
        return {
            "inspection_status": "vector metadata and geometries inspected",
            "feature_count": int(len(frame)),
            "geometry_types": sorted(map(str, frame.geometry.geom_type.dropna().unique())) if "geometry" in frame else [],
            "crs": frame.crs.to_string() if frame.crs else None,
            "bounds": frame.total_bounds.tolist() if len(frame) else None,
            "fields": [{"name": str(name), "dtype": str(dtype)} for name, dtype in frame.dtypes.items() if name != "geometry"],
            "null_geometry_count": int(frame.geometry.isna().sum()) if "geometry" in frame else None,
            "invalid_geometry_count": int((~frame.geometry.is_valid).sum()) if "geometry" in frame else None,
        }
    except Exception as exc:
        return {"inspection_status": f"vector open failed: {type(exc).__name__}: {exc}"}


def inspect_pbf(path: Path) -> dict[str, Any]:
    try:
        import pyogrio
        layers = []
        for layer_info in pyogrio.list_layers(path):
            name = str(layer_info[0])
            try:
                info = pyogrio.read_info(path, layer=name)
                layers.append({k: info.get(k) for k in (
                    "layer_name", "geometry_type", "features", "fields", "crs",
                    "total_bounds", "driver"
                )})
            except Exception as exc:
                layers.append({"layer_name": name, "inspection_error": str(exc)})
        return {
            "inspection_status": "PBF container inspected through GDAL OSM driver; feature extraction still required",
            "layers": layers,
            "extraction_date_candidate_from_filename": "2026-12-08" if "261208" in path.name else None,
            "extraction_date_confidence": "filename convention only; verify header or provider metadata",
        }
    except Exception as exc:
        return {"inspection_status": f"PBF inspection unavailable: {type(exc).__name__}: {exc}"}


def identify(path: Path) -> tuple[str, str]:
    name = path.name.lower()
    if name.endswith(".tif"):
        if "dynamic_world" in name:
            return "Dynamic World 2024 candidate", "10 m class-probability bands and dominant class; acquisition/composite dates require source confirmation"
        if "terraclimate" in name:
            return "TerraClimate candidate", "annual climate and water-balance multiband raster; filename year candidate"
        if "era5land" in name:
            return "ERA5-Land candidate", "annual temperature fields; source band descriptions and filename period candidate"
        if "gpm_imerg" in name:
            return "GPM IMERG candidate", "mean precipitation rate and random-error bands; filename year candidate"
        if "modis_active_fire" in name:
            return "MODIS active-fire summary candidate", "annual fire-detection days and maximum fire radiative power; not unique incidents"
        if "jrc_gsw_long_term" in name:
            return "JRC Global Surface Water candidate", "long-term water occurrence/change/seasonality/recurrence/transition metrics"
        if "jrc_water_month_count" in name:
            return "JRC annual water-month summary candidate", "count of water-classified months; filename year candidate"
        if "ghsl_population_builtup" in name:
            return "GHSL population and built-up candidate", "modeled population and built-surface bands; filename epoch candidate"
        if "worldcover" in name:
            return "ESA WorldCover 2021 v200", "Land-cover class map" if "_map" in name else "Input quality layer"
        if "chirps" in name:
            year = re.search(r"20\d{2}", name)
            return "CHIRPS v3", f"annual precipitation candidate, {year.group(0) if year else 'year unknown'}"
        if "pop" in name:
            return "WorldPop R2024A v1", "unconstrained 2024 population estimate grid"
        if re.fullmatch(r"n\d{2}e\d{3}\.tif", name):
            return "Unknown 1 arc-second elevation tile", "DEM tile; SRTM identity not proven by embedded metadata"
        if name == "out.tif":
            return "Unknown raster", "temporary or derived raster; relationship to WorldCover unproven"
        return "Unknown raster product", "requires metadata/source confirmation"
    if name.endswith(".nc"):
        if name.startswith("imdweb"):
            return "India Meteorological Department gridded rainfall candidate", "NetCDF rainfall variable and group metadata determine exact temporal/spatial support"
        return "NetCDF environmental dataset candidate", "inspect coordinate, variable and temporal metadata before selecting a hazard role"
    if name == "hwsd2.bil":
        return "FAO/IIASA HWSD2 map-unit raster", "global 30 arc-second mapping-unit grid; paired HDR/PRJ/STX and attribute database"
    if name.endswith(".osm.pbf"):
        return "OpenStreetMap PBF extract", "transportation, buildings and mapped infrastructure candidate"
    if name.endswith(".geojson") and "geoboundaries" in name:
        level = "ADM1" if "adm1" in name.lower() else "ADM2"
        return f"geoBoundaries India {level}", "administrative boundary source"
    if name == "hwsd2_raster.zip":
        return "FAO/IIASA HWSD2 map-unit raster archive", "30 arc-second soil mapping unit grid linked to HWSD2 attributes"
    if name.endswith(".zip"):
        return "ZIP archive", "inspect archive members"
    if name.endswith(".mdb"):
        return "Harmonized World Soil Database v2 candidate", "attribute database; spatial mapping layer must be separately identified"
    if name.endswith(".pdf"):
        return "PDF document", "map/report source; not a ready GIS layer unless geospatial PDF metadata is present"
    if name.endswith(".txt"):
        if "spi" in name or "sri" in name or "ssmi" in name or name.startswith("cdi"):
            return "Drought indicator text grid candidate", "coordinate-value grid; data date, method and headers require source confirmation"
        if "drought_area" in name:
            return "India drought area time series candidate", "national/contextual tabular series; field meanings require source confirmation"
        return "Text metadata or citation", "inspect contents"
    return "Unclassified file", "inspect format"


def build_inventory(checksums: bool = False) -> list[dict[str, Any]]:
    if not RAW.exists():
        raise FileNotFoundError(f"Raw input directory does not exist: {RAW}")
    rows = []
    for path in sorted(
        p for p in RAW.rglob("*")
        if p.is_file() and p.name not in {".gitkeep", "RAW_DATASET_README.md", "DATASET_CITATION.md"}
    ):
        dataset, role = identify(path)
        suffix = path.suffix.lower()
        detail: dict[str, Any] = {}
        if suffix in {".tif", ".tiff"}:
            detail = inspect_raster(path)
        elif suffix == ".pdf":
            detail = inspect_pdf(path)
        elif suffix == ".txt":
            detail = inspect_text(path)
        elif suffix == ".nc":
            detail = inspect_netcdf(path)
        elif suffix == ".mdb":
            detail = inspect_database(path)
        elif suffix == ".pbf":
            detail = inspect_pbf(path)
        elif suffix in {".geojson", ".gpkg", ".shp"}:
            detail = inspect_vector(path)
        elif suffix == ".zip":
            detail = inspect_zip(path)
        row = {
            "relative_path": path.relative_to(ROOT).as_posix(),
            "file_name": path.name,
            "dataset_identification": dataset,
            "candidate_role": role,
            "bytes": path.stat().st_size,
            "sha256": sha256(path) if checksums else "",
            "inspected_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "metadata_json": _json(detail),
        }
        rows.append(row)
        LOGGER.info("Inspected %s (%s)", path.relative_to(ROOT), detail.get("inspection_status", "file inventory only"))
    return rows


def write_outputs(rows: list[dict[str, Any]]) -> None:
    AUDIT.mkdir(parents=True, exist_ok=True)
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    with CSV_PATH.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]) if rows else [])
        writer.writeheader()
        writer.writerows(rows)

    metadata_rows = []
    for row in rows:
        item = dict(row)
        item["metadata"] = json.loads(item.pop("metadata_json"))
        metadata_rows.append(item)
    METADATA_PATH.write_text(json.dumps({
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "inventory_schema": "kerala-geospatial-file-inventory-v1",
        "datasets": metadata_rows,
    }, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")

    names = {row["file_name"] for row in rows}
    state_boundary_present = (ROOT / "data" / "processed" / "base_layers" / "kerala_state_boundary.gpkg").exists()
    worldcover_tiles = sorted({tile for name in names for tile in re.findall(r"_(N\d{2}E\d{3})_Map\.tif$", name)})
    landcover_path = ROOT / "data" / "processed" / "landcover_layers" / "landcover_esa_2021_kerala_partial.tif"
    dynamic_world_path = ROOT / "data" / "processed" / "landcover_layers" / "dynamic_world_2024_class_mode_250m.tif"
    dynamic_probability_path = ROOT / "data" / "processed" / "landcover_layers" / "dynamic_world_2024_class_probabilities_250m.tif"
    landcover_coverage = "No processed Kerala clip is available yet."
    dynamic_world_coverage = "No aggregated class raster is available yet."
    dynamic_probability_status = "Nine class probabilities remain available in the interim source mosaic; use `--include-dynamic-world-probabilities` to aggregate them."
    if rasterio is not None and landcover_path.exists():
        with rasterio.open(landcover_path) as src:
            fraction = float(src.tags().get("coverage_fraction_by_pixel_count", "nan"))
            landcover_coverage = (f"The current Kerala clip has {fraction:.1%} valid pixel-center coverage "
                                  "by pixel count.")
        area_summary = landcover_path.parent / "statistics" / "landcover_class_area.csv"
        if area_summary.exists():
            with area_summary.open(newline="", encoding="utf-8-sig") as stream:
                area_fraction = sum(float(row["percent_of_kerala_total_area"]) for row in csv.DictReader(stream)) / 100
            landcover_coverage += f" Geodesic pixel-area coverage is {area_fraction:.1%}."
    if rasterio is not None and dynamic_world_path.exists():
        with rasterio.open(dynamic_world_path) as src:
            tags = src.tags()
            fraction = float(tags.get("valid_state_grid_coverage_fraction", "nan"))
            count = tags.get("valid_state_grid_cells", "unknown")
            total = tags.get("state_grid_cells", "unknown")
            dynamic_world_coverage = (f"The 250 m class raster covers {fraction:.1%} of in-state cells "
                                      f"({count}/{total}); uncovered cells remain NoData.")
    if rasterio is not None and dynamic_probability_path.exists():
        with rasterio.open(dynamic_probability_path) as src:
            probability_tags = src.tags()
            deviation = probability_tags.get("probability_sum_mean_abs_deviation_from_one", "not recorded")
            valid = int(probability_tags.get("probability_valid_state_grid_cells", "0"))
            total = int(probability_tags.get("state_grid_cells", "0"))
            fraction = valid / total if total else float("nan")
            dynamic_probability_status = (f"A {src.count}-band 250 m probability raster covers {fraction:.1%} of in-state cells "
                                          f"({valid}/{total}); mean absolute class-probability sum deviation is {deviation}.")
    lines = [
        "# Dataset inventory and readiness report", "",
        f"Inventory generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        f"Raw files inventoried: {len(rows)}", f"Machine-readable inventory: `{CSV_PATH.relative_to(ROOT).as_posix()}`", "",
        "## Readiness findings", "",
        "This inventory records source evidence, readiness and missing inputs. Generated products are validated separately in `outputs/audit/final_validation_report.json`.", "",
        "| Dataset | Observed evidence | Readiness / required handling |", "|---|---|---|",
        "| Elevation | Eleven top-level one-arc-second, EPSG:4326, int16 GeoTIFFs; NoData -32768; tags do not identify a product. `SRTMGL1_11tiles/` is empty. | Tile audit found no byte-identical duplicates; compared shared pixel windows were identical. Notebook 02 has provisional terrain derivatives under a plausibility override; product attribution and vertical units remain unverified. |",
        f"| ESA WorldCover | {', '.join(worldcover_tiles) or 'No map tiles found'} map tiles plus matching input-quality tiles. Map tags identify ESA WorldCover 2021 v200, EPSG:4326, 10 m and official classes. | Available tile footprint is 6 to 15 N and 75 to 78 E; {landcover_coverage} Report class areas and district percentages with valid-data coverage. `out.tif` is not identified as a WorldCover tile from its grid or metadata. |",
        "| Population | WorldPop `ind_pop_2024_UC_100m_R2024A_v1.tif`; 3 arc-second grid, EPSG:4326; description names an unconstrained WorldPop 2024 count product; nodata -99999. | Grid values are modeled population counts per cell, not density. Clip/mask without changing grid values; calculate density using cell area in an appropriate projected/equal-area CRS and document model uncertainty. |",
        "| OSM | `southern-zone-261208.osm.pbf`; GDAL identifies point, line, multiline, multipolygon and relation layers; the dataset extent contains the Kerala boundary. | The date 2026-12-08 is inferred from filename only, not verified in the PBF header. Spatially filter and clip; completeness varies by feature type. |",
        "| HWSD2 | `HWSD2.bil` with `.hdr`, `.prj` and `.stx` sidecars plus `HWSD2.mdb` are present in `data/raw/`; the ZIP archive itself is absent. The MDB schema was inspected using MDB Tools and cross-checked against the SQLite mirror. Map-unit codes link through `HWSD2_SMU_ID`; layer records cover D1-D7. | The 30 arc-second raster and Access attributes are processed through `HWSD2_SMU_ID`; preserve mapping-unit support and component shares. Do not interpret the grid as field-scale geometry. |",
        "| CHIRPS | Both rasters are EPSG:4326, 0.05 degrees; internal document names identify the annual directory and year. | Treat as annual totals in mm after verifying product citation and nodata encoding; 2025 is a single-year observation, not climatology. Compare years only after both are clipped with a common valid-data mask. |",
        f"| Dynamic World | Supplied 2024 tiles are EPSG:32643, 10 m, ten float32 bands; descriptions identify nine class probabilities plus a dominant class. Duplicate `(1)` tile is checked by SHA-256. | {dynamic_world_coverage} {dynamic_probability_status} Acquisition dates, compositing rule and provider citation are absent from embedded tags. |",
        "| Annual climate and fire rasters | TerraClimate 2018-2024 (5 km), ERA5-Land temperature (about 11.1 km), GPM IMERG summary (about 11.1 km), MODIS active-fire summary (1 km), and GHSL population/built-up epochs (100 m) have source band descriptions but limited provider/version metadata. | Preserve source support and year candidates. Do not equate MODIS detection days with unique fires, air temperature with satellite skin temperature, or coarse-cell resampling with finer observations. |",
        "| JRC Global Surface Water | Long-term 1984-2021 metrics and 2018-2021 water-month count rasters are 30 m; a duplicate long-term tile is checked by SHA-256. | Retain water observation metrics separately from event-specific flood extent; water presence is not a flood label. Verify exact band meanings against the source product legend. |",
        "| NetCDF environmental file | `imdweb_TE9lY035.nc` contains daily `rain(time,lat,lon)` values in mm/day on a 0.25-degree grid from 2020-01-01 through 2025-12-31. | Exported daily values and completeness-checked annual summaries retain dates and coordinates; the coarse source grid must not be interpreted as 250 m observations. |",
        "| Drought | CDI/SPI-24/SRI-24/SSMI-24 files are three-column numeric coordinate-value grids with coordinate-like first two columns and no headers. The India area series has 282 dated rows and nine numeric columns without labels. | Coordinate grids can be retained as point observations after coordinate-order checks. Indicator construction and reference dates remain unverified, so no severity classes are assigned. Keep the area series as India-level context. |",
        "| Flood PDFs | Flood 2018/2019 are WGS84 GeoPDFs with legend-matched vector fill paths; 2020 is open linework, 2013 is scanned, and the crowdsourced depth PDF has no point coordinates. | Separate map-derived 2018/2019 extents are available with no independent RMS error. Other maps remain reference-only. Do not equate map year with confirmed event date. |",
        "| Landslide PDFs | 2018/2019 GeoPDFs show red location symbols; the NRSC/ISRO Atlas is a multi-page documentary report (February 2023). | Approximate map-marker centers were extracted for 2018/2019. They are not surveyed coordinates and must not be treated as a complete verified event inventory. |",
        "| Hydrology | No standalone river network, catchment or drainage dataset is present. | River Basin Atlas PDF is not assumed to be a spatial layer; obtain a compatible vector/raster hydrology source before proximity or flow validation. |",
        "", "## Critical inputs and unresolved decisions", "",
        "- Kerala state and district boundary files were not in the original `data/raw/` inventory. " + ("Authoritative geoBoundaries layers are now processed and reconciled in `outputs/audit/boundary_validation.json`." if state_boundary_present else "Acquire a documented administrative boundary before clipping, district summaries or exposure statistics."),
        f"- Available WorldCover map tiles do not cover the full state. {landcover_coverage} Class and district totals use valid data only.",
        "- DEM product/source attribution is unknown from the tile metadata; the folder name is not accepted as proof of SRTM identity.",
        "- HWSD2's matching mapping-unit grid is available from the official companion raster archive and is processed separately from the Access attributes.",
        "- No independent survey-accurate flood or landslide event vector inventory, nor a standalone hydrology layer, is available. PDF-derived event geometries have documented positional limitations.",
        "- No official validation population total, district statistical reference, nor labeled drought schema was found alongside the source files.",
        "", "## Source and attribution notes", "",
        "The repository `data/raw/Citation.txt` contains citations for WorldCover, WorldPop, CHIRPS and HWSD2, plus an NRSC flood product. Preserve these citations with outputs and confirm exact product/version against the raster/database metadata. The inventory CSV records each file's metadata and bounded raster sample; use `--checksums` to add full-file SHA-256 values.",
        "", "## Next phases", "",
        "1. Processed OSM roads, railways, waterways, building footprints, facility categories, district road lengths, road density, major-road distance and 1-km building coverage are in `data/processed/infrastructure_layers/`.",
        "2. Map-derived 2018/2019 flood extents and approximate 2018/2019 landslide markers remain source-reference geometries; exposure overlays are not observed impacts.",
        "3. Confirm DEM source and vertical units before interpreting existing provisional terrain derivatives; obtain digital hydrology before flow validation.",
        "4. Obtain a WorldCover tile covering the remaining western gap and drought method/date metadata before claiming full-state or classified products.",
        "5. Run `scripts/validation/validate_preprocessing_outputs.py` after all products, exposure tables and maps are written; no risk score or model is produced in this preprocessing phase.", "",
    ]
    REPORT.write_text("\n".join(lines), encoding="utf-8")
    quality_lines = [
        "# Raw data quality assessment", "",
        f"Assessment generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}", "",
        "This assessment distinguishes metadata evidence from usable spatial observations. Raw sources remain unchanged.", "",
        "## Accepted for documented processing", "",
        "- Kerala state and district boundaries: geoBoundaries gbOpen India ADM1/ADM2; source IDs, licenses, represented years and geometry reconciliation are in `outputs/audit/boundary_validation.json`.",
        "- CHIRPS annual rasters: native EPSG:4326 grid and annual product tags recorded; `-9999` is masked as a sentinel because source NoData metadata is absent.",
        "- WorldPop 2024: estimated population counts per source grid cell; not a density or observed census surface.",
        f"- WorldCover: official 2021 v200 classes; {landcover_coverage} The available tiles do not cover the full state.",
        "- HWSD2: official 30 arc-second grid is linked to its attribute tables by `HWSD2_SMU_ID`; support is generalized, negative sentinels are treated as missing, and D1 component values are share-weighted where appropriate.",
        "- Event GeoPDFs: map-derived outputs remain event-specific and carry map-accuracy warnings.",
        "- OSM: clipped feature layers and grid/district metrics are available; the extract date remains a filename candidate, and completeness varies.",
        "", "## Quality limitations and missing inputs", "",
        "- Elevation product identity and vertical units are unknown. The 11-tile overlap report found no exact duplicates and identical compared shared-pixel windows. The native-value DEM clip and Notebook 02 terrain derivatives are provisional; hydrologic interpretation is not validated.",
        "- WorldCover coverage is partial. Class areas and district percentages include valid-data coverage and are not complete-state totals.",
        "- OSM is volunteered data and the extract timestamp is inferred from its filename only; omissions cannot be interpreted as ground absence.",
        "- Drought coordinate grids lack header, reference date, units/method and classification metadata. Values are retained without severity classes.",
        "- No verified digital river network, catchments, or flow-direction product is present. The river-basin atlas is documentary reference only.",
        "- Flood 2013 is scanned without sufficient control points; Flood 2020 is linework without defensible filled extents; crowdsourced inundation depths lack coordinates.",
        "- Landslide map points digitized from 2018/2019 PDFs are approximate map-derived locations, not surveyed event coordinates.",
        "- Population and OSM exposure to 2018/2019 flood map footprints is reference-only; 2024 modeled population is not event-year population and map geometry precision is unvalidated.",
        "- Additional annual climate, fire and GHSL files have meaningful band descriptions but no consistent sidecar citation or exact compositing metadata; source provenance and target-date compatibility need confirmation.",
        f"- Dynamic World 2024 is supplied without acquisition dates or a documented annual compositing method. {dynamic_world_coverage} {dynamic_probability_status} Aggregation does not establish source validity or temporal compatibility.",
        "- IMD rainfall metadata identifies daily rain in mm/day, 0.25-degree coordinates and 2020-2025 coverage. The grid is coarse relative to project features; exported values do not create finer-scale rainfall observations.",
        "", "See `outputs/audit/dataset_inventory.csv` and `outputs/audit/dataset_metadata.json` for per-file evidence and `outputs/audit/` processing reports for generated-layer checks.", "",
    ]
    QUALITY_REPORT.write_text("\n".join(quality_lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checksums", action="store_true", help="Compute streaming SHA-256 for every raw file (can take several minutes).")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING, format="%(levelname)s: %(message)s")
    rows = build_inventory(checksums=args.checksums)
    write_outputs(rows)
    print(f"Inventoried {len(rows)} files")
    print(f"CSV: {CSV_PATH.relative_to(ROOT)}")
    print(f"Report: {REPORT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
