from __future__ import annotations

import csv
import json
import math
import os
import shutil
import subprocess
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

from .common import write_frame


RASTER_EXTENSIONS = {".tif", ".tiff", ".bil"}
VECTOR_EXTENSIONS = {".geojson", ".shp", ".mif", ".pmtiles", ".pbf", ".gpkg"}
TABLE_EXTENSIONS = {".csv", ".xlsx", ".txt", ".mdb"}


def _raster_audit(path: Path, sample_cap: int = 100_000) -> list[dict]:
    import rasterio

    rows = []
    with rasterio.open(path) as src:
        for band in range(1, src.count + 1):
            count = 0
            pixels = src.width * src.height
            total = 0.0
            total_sq = 0.0
            minimum = math.inf
            maximum = -math.inf
            sampled_parts = []
            rng = np.random.default_rng(42 + band)
            nodata = src.nodatavals[band - 1]
            for _, window in src.block_windows(band):
                array = src.read(band, window=window, masked=False)
                valid = np.isfinite(array)
                if nodata is not None:
                    if np.isnan(nodata):
                        valid &= ~np.isnan(array)
                    else:
                        valid &= array != nodata
                values = array[valid]
                if values.size == 0:
                    continue
                values64 = values.astype(np.float64, copy=False)
                count += int(values.size)
                total += float(values64.sum(dtype=np.float64))
                total_sq += float(np.square(values64).sum(dtype=np.float64))
                minimum = min(minimum, float(values64.min()))
                maximum = max(maximum, float(values64.max()))
                # Bound memory while retaining a deterministic sample for quantiles.
                take = min(512, values.size)
                if take < values.size:
                    indexes = rng.choice(values.size, size=take, replace=False)
                    sampled_parts.append(values[indexes].astype(np.float64, copy=False))
                else:
                    sampled_parts.append(values64)
            sample = np.concatenate(sampled_parts) if sampled_parts else np.array([], dtype=np.float64)
            if sample.size > sample_cap:
                sample = sample[np.linspace(0, sample.size - 1, sample_cap, dtype=np.int64)]
            mean = total / count if count else None
            variance = max(0.0, total_sq / count - mean * mean) if count else None
            quantiles = np.quantile(sample, [0.01, 0.25, 0.5, 0.75, 0.99]).tolist() if sample.size else [None] * 5
            unique_sample = np.unique(sample) if sample.size else np.array([])
            rows.append({
                "relative_path": path.as_posix(), "band": band,
                "crs": src.crs.to_string() if src.crs else "",
                "width": src.width, "height": src.height, "pixel_count": pixels,
                "pixel_size_x": src.res[0], "pixel_size_y": src.res[1],
                "bounds": json.dumps(list(src.bounds)), "transform": json.dumps(list(src.transform)[:6]),
                "dtype": src.dtypes[band - 1], "nodata": nodata,
                "scale": src.scales[band - 1], "offset": src.offsets[band - 1],
                "band_description": src.descriptions[band - 1] or "",
                "valid_count": count, "valid_fraction": count / pixels if pixels else None,
                "missing_count": pixels - count, "minimum": minimum if count else None,
                "maximum": maximum if count else None, "mean": mean,
                "standard_deviation": math.sqrt(variance) if variance is not None else None,
                "q01_sampled": quantiles[0], "q25_sampled": quantiles[1],
                "q50_sampled": quantiles[2], "q75_sampled": quantiles[3], "q99_sampled": quantiles[4],
                "unique_sampled_count": int(unique_sample.size),
                "statistics_method": "exact_windowed_min_max_mean_std; deterministic_sampled_quantiles",
                "quantile_sample_size": int(sample.size),
                "read_status": "readable",
            })
    return rows


def _vector_audit(path: Path, raw_root: Path, chunk_size: int = 50_000, full_limit: int = 250_000) -> list[dict]:
    import pyogrio
    import shapely

    layers = pyogrio.list_layers(path)
    layer_names = [str(x[0]) for x in layers] if len(layers) else [None]
    rows = []
    for layer in layer_names:
        info = pyogrio.read_info(path, layer=layer)
        feature_count = int(info.get("features", -1))
        audit_limit = feature_count if 0 <= feature_count <= full_limit else min(full_limit, max(0, feature_count))
        invalid = empty = missing_geometry = processed = 0
        sample_attrs = {}
        read_error = ""
        offset = 0
        while offset < audit_limit:
            take = min(chunk_size, audit_limit - offset)
            try:
                frame = pyogrio.read_dataframe(path, layer=layer, skip_features=offset, max_features=take)
            except Exception as exc:
                read_error = f"{type(exc).__name__}: {exc}"
                break
            processed += len(frame)
            if "geometry" in frame:
                geoms = frame.geometry
                empty += int(geoms.is_empty.sum())
                missing_geometry += int(geoms.isna().sum())
                present = geoms[geoms.notna() & ~geoms.is_empty]
                invalid += int((~present.is_valid).sum())
            if not sample_attrs:
                for col in frame.columns:
                    if col != "geometry":
                        sample_attrs[col] = str(frame[col].dtype)
            offset += take
            if len(frame) == 0:
                break
        mode = f"partial_after_{processed}_features" if read_error else (
            "full" if feature_count >= 0 and feature_count <= full_limit else f"first_{processed}_features"
        )
        bounds = info.get("total_bounds")
        rows.append({
            "relative_path": path.relative_to(raw_root).as_posix(), "layer": layer or "",
            "geometry_type": str(info.get("geometry_type", "")), "feature_count": feature_count,
            "crs": str(info.get("crs", "") or ""),
            "bounds": json.dumps(bounds.tolist() if hasattr(bounds, "tolist") else bounds),
            "fields": json.dumps(info.get("fields", []).tolist() if hasattr(info.get("fields", []), "tolist") else list(info.get("fields", []))),
            "field_types": json.dumps(info.get("dtypes", []).tolist() if hasattr(info.get("dtypes", []), "tolist") else list(info.get("dtypes", []))),
            "sampled_attribute_dtypes": json.dumps(sample_attrs, ensure_ascii=False),
            "features_checked": processed, "geometry_audit_mode": mode,
            "invalid_geometry_count_checked": invalid, "empty_geometry_count_checked": empty,
            "missing_geometry_count_checked": missing_geometry,
            "read_status": "requires_manual_review" if read_error else "readable" if processed or feature_count == 0 else "partially_verified",
            "notes": f"Partial layer read stopped after {processed} features: {read_error}" if read_error else "",
        })
    return rows


def _deferred_vector_audit(path: Path, raw_root: Path, reason: str) -> list[dict]:
    return [{
        "relative_path": path.relative_to(raw_root).as_posix(), "layer": "",
        "geometry_type": "", "feature_count": None, "crs": "", "bounds": "{}",
        "fields": "[]", "field_types": "[]", "sampled_attribute_dtypes": "{}",
        "features_checked": 0, "geometry_audit_mode": "deferred",
        "invalid_geometry_count_checked": None, "empty_geometry_count_checked": None,
        "missing_geometry_count_checked": None, "read_status": "requires_manual_review",
        "notes": reason,
    }]


def _detect_csv_delimiter(path: Path) -> str:
    try:
        with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as stream:
            sample = stream.read(64_000)
        return csv.Sniffer().sniff(sample, delimiters=",\t;|").delimiter
    except Exception:
        return ","


def _table_audit(path: Path) -> dict:
    ext = path.suffix.lower()
    row = {"relative_path": path.as_posix(), "file_format": ext.lstrip("."), "row_count": None,
           "column_count": None, "columns": "[]", "sample_dtypes": "{}", "missing_counts": "{}",
           "duplicate_rows_sampled": None, "sheet_names": "[]", "read_status": "requires_manual_review", "notes": ""}
    if ext == ".csv":
        sep = _detect_csv_delimiter(path)
        header = pd.read_csv(path, sep=sep, nrows=0, encoding="utf-8-sig", encoding_errors="replace")
        row["columns"] = json.dumps(list(header.columns), ensure_ascii=False)
        row["column_count"] = len(header.columns)
        missing = dict.fromkeys(map(str, header.columns), 0)
        total_rows = 0
        sample_dtypes = {}
        duplicate_sample = None
        for chunk_index, chunk in enumerate(pd.read_csv(path, sep=sep, chunksize=100_000,
                                                        encoding="utf-8-sig", encoding_errors="replace",
                                                        low_memory=False)):
            total_rows += len(chunk)
            for col in chunk.columns:
                missing[str(col)] += int(chunk[col].isna().sum())
                sample_dtypes.setdefault(str(col), str(chunk[col].dtype))
            if chunk_index == 0:
                duplicate_sample = int(chunk.duplicated().sum())
        row.update(row_count=total_rows, sample_dtypes=json.dumps(sample_dtypes, ensure_ascii=False),
                   missing_counts=json.dumps(missing, ensure_ascii=False), duplicate_rows_sampled=duplicate_sample,
                   read_status="readable", notes=f"delimiter={repr(sep)}; duplicate count is first-chunk only")
    elif ext == ".xlsx":
        from openpyxl import load_workbook
        book = load_workbook(path, read_only=True, data_only=True)
        sheets = []
        for ws in book.worksheets:
            sheets.append({"name": ws.title, "max_row_reported": ws.max_row, "max_column_reported": ws.max_column})
        row["sheet_names"] = json.dumps(sheets, ensure_ascii=False)
        row["read_status"] = "readable"
        row["notes"] = "Worksheet dimensions are workbook-reported; merged cells and formulas require review."
        if book.worksheets:
            ws = book.worksheets[0]
            first = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())
            row["columns"] = json.dumps([str(v) if v is not None else "" for v in first], ensure_ascii=False)
            row["column_count"] = len(first)
            row["row_count"] = ws.max_row
        book.close()
    elif ext == ".txt":
        with path.open("r", encoding="utf-8-sig", errors="replace") as stream:
            lines = [stream.readline().rstrip("\r\n") for _ in range(10)]
        with path.open("r", encoding="utf-8-sig", errors="replace") as stream:
            row["row_count"] = sum(1 for _ in stream)
        row["column_count"] = len(lines[0].split()) if lines and lines[0] else 0
        row["columns"] = json.dumps(lines[:3], ensure_ascii=False)
        row["read_status"] = "readable"
        row["notes"] = "Header/schema inferred only from first lines; no field names assigned."
    elif ext == ".mdb":
        exe = shutil.which("mdb-tables")
        if exe:
            proc = subprocess.run([exe, "-1", str(path)], capture_output=True, text=True, timeout=120)
            row["columns"] = json.dumps(proc.stdout.splitlines(), ensure_ascii=False)
            row["read_status"] = "readable" if proc.returncode == 0 else "processing_failed"
            row["notes"] = proc.stderr[:1000]
        else:
            row["read_status"] = "unsupported_format"
            row["notes"] = "mdbtools is not installed; Access tables were not opened."
    return row


def _netcdf_audit(path: Path) -> dict:
    import xarray as xr
    record = {"relative_path": path.as_posix(), "dimensions": "{}", "variables": "[]", "coordinates": "[]",
              "global_attributes": "{}", "time_start": "", "time_end": "", "calendar": "",
              "spatial_bounds": "{}", "read_status": "requires_manual_review", "error": ""}
    try:
        with xr.open_dataset(path, decode_times=True, chunks=None) as ds:
            dims = {k: int(v) for k, v in ds.sizes.items()}
            vars_data = []
            for name, var in ds.data_vars.items():
                vars_data.append({"name": name, "dims": list(var.dims), "dtype": str(var.dtype),
                                  "units": var.attrs.get("units"), "long_name": var.attrs.get("long_name")})
            attrs = {k: str(v)[:500] for k, v in ds.attrs.items()}
            record.update(dimensions=json.dumps(dims), variables=json.dumps(vars_data, ensure_ascii=False),
                          coordinates=json.dumps(list(ds.coords)), global_attributes=json.dumps(attrs, ensure_ascii=False),
                          read_status="readable")
            for coord in ds.coords:
                low = coord.lower()
                if low in {"time", "valid_time", "date"}:
                    values = ds[coord].values
                    if values.size:
                        record["time_start"] = str(values.min())
                        record["time_end"] = str(values.max())
                        record["calendar"] = str(ds[coord].encoding.get("calendar", ds[coord].attrs.get("calendar", "")))
                if low in {"lat", "latitude", "lon", "longitude", "x", "y"} and ds[coord].size:
                    values = np.asarray(ds[coord].values)
                    if np.issubdtype(values.dtype, np.number):
                        record.setdefault("_spatial", {})[coord] = [float(np.nanmin(values)), float(np.nanmax(values))]
            record["spatial_bounds"] = json.dumps(record.pop("_spatial", {}))
    except Exception as exc:
        record["read_status"] = "processing_failed"
        record["error"] = f"{type(exc).__name__}: {exc}"
    return record


def _pdf_audit(path: Path) -> dict:
    import pymupdf
    result = {"relative_path": path.as_posix(), "page_count": None, "title": "", "author": "",
              "creation_date": "", "text_characters": 0, "pages_with_text": 0, "read_status": "requires_manual_review", "error": ""}
    try:
        doc = pymupdf.open(path)
        result["page_count"] = len(doc)
        result["title"] = doc.metadata.get("title", "") or ""
        result["author"] = doc.metadata.get("author", "") or ""
        result["creation_date"] = doc.metadata.get("creationDate", "") or ""
        chars = pages = 0
        for page in doc:
            text = page.get_text("text")
            chars += len(text)
            pages += bool(text.strip())
        result["text_characters"] = chars
        result["pages_with_text"] = int(pages)
        result["read_status"] = "readable"
        doc.close()
    except Exception as exc:
        result["read_status"] = "processing_failed"
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result


def audit_files(raw_root: Path, inventory: pd.DataFrame, metadata_dir: Path, logger) -> dict[str, pd.DataFrame]:
    raster_rows, vector_rows, table_rows, nc_rows, pdf_rows, other_rows = [], [], [], [], [], []
    records = inventory.to_dict("records")
    checkpoint_path = metadata_dir / ".quality_progress.jsonl"
    completed: dict[str, dict] = {}
    completed_by_sha: dict[str, dict] = {}
    if checkpoint_path.exists():
        with checkpoint_path.open("r", encoding="utf-8") as checkpoint:
            for line in checkpoint:
                try:
                    item = json.loads(line)
                    if item.get("schema") == 1:
                        completed[item["relative_path"]] = item
                        if item.get("sha256") and item.get("rows"):
                            completed_by_sha.setdefault(item["sha256"], item)
                except (json.JSONDecodeError, KeyError):
                    # Ignore a truncated final record after an interrupted process.
                    continue
        logger.info("Resuming format audit from %d completed source files", len(completed))

    family_rows = {
        "raster": raster_rows, "vector": vector_rows, "table": table_rows,
        "netcdf": nc_rows, "pdf": pdf_rows, "other": other_rows,
    }
    processed_since_flush = 0
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    checkpoint = checkpoint_path.open("a", encoding="utf-8", newline="\n")
    for index, record in enumerate(records, start=1):
        path = raw_root / Path(record["relative_path"])
        prior = completed.get(record["relative_path"])
        is_empty = int(record.get("file_size_bytes", 0) or 0) == 0
        if prior and prior.get("sha256") == record.get("sha256") and not is_empty:
            family_rows.get(prior.get("family"), other_rows).extend(prior.get("rows", []))
            continue
        duplicate = completed_by_sha.get(record.get("sha256", "")) if not is_empty else None
        if duplicate and duplicate.get("relative_path") != record["relative_path"]:
            family = duplicate.get("family", "other")
            rows = []
            for source_row in duplicate.get("rows", []):
                row = dict(source_row)
                row["duplicate_content_audit_source"] = duplicate["relative_path"]
                if "relative_path" in row:
                    row["relative_path"] = record["relative_path"]
                rows.append(row)
            family_rows.get(family, other_rows).extend(rows)
            checkpoint.write(json.dumps({"schema": 1, "relative_path": record["relative_path"],
                                         "sha256": record.get("sha256", ""), "family": family,
                                         "rows": rows}, ensure_ascii=False, default=str) + "\n")
            processed_since_flush += 1
            if processed_since_flush >= 5:
                checkpoint.flush()
                os.fsync(checkpoint.fileno())
                processed_since_flush = 0
            continue
        ext = path.suffix.lower()
        family = "other"
        rows: list[dict] = []
        try:
            if is_empty:
                rows.append({"relative_path": record["relative_path"], "format": ext,
                             "read_status": "corrupt_or_unreadable", "notes": "Zero-byte source file; no dataset content is available for format-specific QA."})
            elif ext in RASTER_EXTENSIONS:
                family = "raster"
                if path.stat().st_size >= 100 * 1024 * 1024:
                    logger.info("Auditing large raster (%0.2f GiB): %s", path.stat().st_size / (1024**3), record["relative_path"])
                for row in _raster_audit(path):
                    row["relative_path"] = record["relative_path"]
                    rows.append(row)
            elif ext in VECTOR_EXTENSIONS:
                family = "vector"
                size = int(record.get("file_size_bytes", path.stat().st_size))
                if ext == ".pbf":
                    rows = _deferred_vector_audit(path, raw_root, "Large OSM PBF retained for a dedicated spatial-database import; full geometry/attribute audit was deferred.")
                elif ext == ".pmtiles" and size >= 100 * 1024 * 1024:
                    rows = _deferred_vector_audit(path, raw_root, f"Tiled vector exceeds the {100} MB inline-audit limit; inspect using a tile-aware workflow.")
                else:
                    if size >= 100 * 1024 * 1024:
                        logger.info("Auditing large vector (%0.2f MiB): %s", size / (1024**2), record["relative_path"])
                    rows = _vector_audit(path, raw_root)
            elif ext in TABLE_EXTENSIONS:
                family = "table"
                row = _table_audit(path)
                row["relative_path"] = record["relative_path"]
                rows.append(row)
            elif ext == ".nc":
                family = "netcdf"
                row = _netcdf_audit(path)
                row["relative_path"] = record["relative_path"]
                rows.append(row)
            elif ext == ".pdf":
                family = "pdf"
                row = _pdf_audit(path)
                row["relative_path"] = record["relative_path"]
                rows.append(row)
            elif ext in {".json", ".geojson"}:
                family = "other"
                try:
                    with path.open("r", encoding="utf-8-sig") as stream:
                        json.load(stream)
                    status, note = "readable", "Valid JSON syntax."
                except Exception as exc:
                    status, note = "processing_failed", f"{type(exc).__name__}: {exc}"
                rows.append({"relative_path": record["relative_path"], "format": ext,
                             "read_status": status, "notes": note})
            else:
                family = "other"
                rows.append({"relative_path": record["relative_path"], "format": ext,
                             "read_status": "not_assessed", "notes": "Format-specific parser not applied."})
        except Exception as exc:
            logger.exception("Quality audit failed for %s", record["relative_path"])
            family = "other"
            rows = [{"relative_path": record["relative_path"], "format": ext,
                     "read_status": "processing_failed", "notes": f"{type(exc).__name__}: {exc}"}]
        family_rows[family].extend(rows)
        checkpoint.write(json.dumps({"schema": 1, "relative_path": record["relative_path"],
                                     "sha256": record.get("sha256", ""), "family": family,
                                     "rows": rows}, ensure_ascii=False, default=str) + "\n")
        processed_since_flush += 1
        if processed_since_flush >= 5:
            checkpoint.flush()
            os.fsync(checkpoint.fileno())
            processed_since_flush = 0
        if index % 10 == 0 or index == len(records):
            logger.info("Format audit attempted %d/%d files", index, len(records))
    checkpoint.flush()
    checkpoint.close()
    tables = {
        "RASTER_METADATA.csv": pd.DataFrame(raster_rows),
        "VECTOR_METADATA.csv": pd.DataFrame(vector_rows),
        "TABULAR_METADATA.csv": pd.DataFrame(table_rows),
        "NETCDF_METADATA.csv": pd.DataFrame(nc_rows),
        "DOCUMENT_CATALOGUE.csv": pd.DataFrame(pdf_rows),
        "OTHER_FORMAT_AUDIT.csv": pd.DataFrame(other_rows),
    }
    for name, frame in tables.items():
        write_frame(frame, metadata_dir / name)
    checkpoint_path.unlink(missing_ok=True)
    summary = {
        "raster_band_records": len(raster_rows), "vector_layer_records": len(vector_rows),
        "tabular_files": len(table_rows), "netcdf_files": len(nc_rows), "pdf_documents": len(pdf_rows),
        "other_files": len(other_rows),
        "failed_files": int(sum(1 for row in other_rows if row.get("read_status") == "processing_failed")),
    }
    return {**{k.removesuffix(".csv").lower(): v for k, v in tables.items()}, "summary": pd.DataFrame([summary])}
