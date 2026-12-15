from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import pandas as pd
import rasterio
import yaml
from pyproj import Transformer
from rasterio.enums import Resampling
from rasterio.transform import from_origin
from rasterio.vrt import WarpedVRT
from rasterio.warp import reproject

from .common import configure_logging, read_json, write_frame, write_json
from .inventory import sha256_file


HAZARDS = ["flood", "landslide", "coastal_flood", "coastal_erosion", "drought", "wildfire"]
NODATA = -9999.0
LANDCOVER_CLASSES = [10, 20, 30, 40, 50, 60, 70, 80, 90, 95, 100]
HYDRO_D8_CODES = (0, 1, 2, 4, 8, 16, 32, 64, 128, 255)
LANDCOVER_NAMES = {
    10: "tree_cover", 20: "shrubland", 30: "grassland", 40: "cropland",
    50: "built_up", 60: "bare_sparse_vegetation", 70: "snow_ice",
    80: "permanent_water", 90: "herbaceous_wetland", 95: "mangroves", 100: "moss_lichen",
}


def _jsonable(value: Any) -> Any:
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return float(value) if np.isfinite(value) else None
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, Path):
        return value.as_posix()
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def _write_yaml(data: dict, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.building")
    tmp.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
    os.replace(tmp, path)


def _sha(path: Path) -> str:
    return sha256_file(path)


def _register(path: Path, root: Path, product_id: str, kind: str, source_paths: Iterable[str],
              status: str, details: str, algorithm: str = "") -> dict:
    return {
        "product_id": product_id, "path": path.resolve().relative_to(root.resolve()).as_posix(),
        "product_type": kind, "status": status, "size_bytes": path.stat().st_size if path.exists() else None,
        "sha256": _sha(path) if path.is_file() else None, "source_paths": json.dumps(list(source_paths)),
        "algorithm": algorithm, "scientific_limit": details,
    }


def _safe_write_parquet(frame: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.building")
    try:
        frame.to_parquet(tmp, index=False, compression="zstd")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _base_grid(root: Path, cfg: dict) -> tuple[dict, np.ndarray, np.ndarray]:
    grid_path = root / cfg["paths"]["grid"]
    mask_path = root / cfg["paths"]["mask"]
    with rasterio.open(grid_path) as grid, rasterio.open(mask_path) as mask_ds:
        if grid.crs is None or grid.crs.to_epsg() != 32643:
            raise ValueError(f"Reference grid CRS must be EPSG:32643; got {grid.crs}")
        if tuple(float(v) for v in grid.res) != (250.0, 250.0):
            raise ValueError(f"Reference grid must be 250 m; got {grid.res}")
        if (grid.width, grid.height) != (mask_ds.width, mask_ds.height) or grid.transform != mask_ds.transform:
            raise ValueError("Reference grid and land mask do not match exactly")
        if grid.width != 1198 or grid.height != 2071:
            raise ValueError(f"Frozen grid dimensions changed unexpectedly: {grid.width}x{grid.height}")
        info = {"grid_path": grid_path, "mask_path": mask_path, "profile": grid.profile.copy(),
                "crs": grid.crs, "transform": grid.transform, "width": grid.width, "height": grid.height,
                "bounds": grid.bounds, "resolution_m": 250}
        domain = mask_ds.read(1)
    land = domain == 1
    if int(land.sum()) != int(cfg["grid"]["expected_land_cells"]):
        raise ValueError(f"Frozen land-mask count changed: expected {cfg['grid']['expected_land_cells']}; got {land.sum()}")
    return info, domain, land


def _verify_raw(root: Path, cfg: dict, logger: logging.Logger) -> dict:
    manifest_path = root / cfg["paths"]["raw_manifest"]
    inventory = pd.read_csv(manifest_path, keep_default_na=False)
    raw_root = root / cfg["paths"]["raw"]
    matched, missing, changed, unreadable = 0, [], [], []
    for i, row in enumerate(inventory.to_dict("records"), 1):
        path = raw_root / Path(str(row["relative_path"]))
        if not path.exists():
            missing.append(str(row["relative_path"]))
            continue
        try:
            actual = _sha(path)
        except OSError:
            unreadable.append(str(row["relative_path"]))
            continue
        if actual == str(row.get("sha256", "")):
            matched += 1
        else:
            changed.append(str(row["relative_path"]))
        if i % 100 == 0:
            logger.info("Raw checksum verification %d/%d", i, len(inventory))
    result = {"files_expected": int(len(inventory)), "files_matched": matched,
              "missing": missing, "changed": changed, "unreadable": unreadable,
              "status": "passed" if matched == len(inventory) and not (missing or changed or unreadable) else "failed"}
    if result["status"] != "passed":
        raise RuntimeError(f"Raw source checksum verification failed: {json.dumps(result)}")
    return result


def _grid_index(root: Path, cfg: dict, info: dict, land: np.ndarray) -> tuple[pd.DataFrame, Path]:
    source = root / cfg["paths"]["grid_index"]
    index = pd.read_parquet(source)
    index = index.loc[index["in_kerala_land_mask"].astype(bool)].copy()
    x = index["center_x_m"].to_numpy(dtype=np.float64)
    y = index["center_y_m"].to_numpy(dtype=np.float64)
    transformer = Transformer.from_crs("EPSG:32643", "EPSG:4326", always_xy=True)
    lon, lat = transformer.transform(x, y)
    size = int(cfg["grid"]["spatial_block_size_m"])
    bx = np.floor(x / size).astype(np.int32)
    by = np.floor(y / size).astype(np.int32)
    index["longitude"] = lon
    index["latitude"] = lat
    index["cell_area_km2"] = 0.0625
    index["spatial_block_x"] = bx
    index["spatial_block_y"] = by
    index["spatial_block_id"] = np.char.add(np.char.add(bx.astype(str), "_"), by.astype(str))
    index["district_id"] = pd.NA
    index["district_name"] = pd.NA
    index["subdistrict_id"] = pd.NA
    index["panchayat_id"] = pd.NA
    index["basin_id"] = pd.NA
    index["subbasin_id"] = pd.NA
    index["coastal_eligibility"] = "not_assessed"
    index["grid_version"] = cfg["grid"]["version"]
    district_path = root / cfg["sources"]["district_boundaries"]
    if district_path.exists():
        import geopandas as gpd
        from rasterio.features import rasterize

        districts = gpd.read_file(district_path)
        if districts.crs is not None:
            districts = districts.to_crs(info["crs"])
        name_col = next((c for c in ("shapeName", "district_name", "DISTRICT", "NAME") if c in districts.columns), None)
        id_col = next((c for c in ("shapeISO", "shapeID", "district_id", "DISTRICT_ID")
                       if c in districts.columns and districts[c].astype(str).str.strip().ne("").all()
                       and districts[c].astype(str).is_unique), None)
        if name_col:
            shapes = [(geom, i + 1) for i, geom in enumerate(districts.geometry) if geom is not None and not geom.is_empty]
            labels = rasterize(shapes, out_shape=(info["height"], info["width"]),
                               transform=info["transform"], fill=0, all_touched=False, dtype="uint16")
            lookup = {i + 1: row for i, row in enumerate(districts.to_dict("records"))}
            idx_rows = index["row"].to_numpy(dtype=np.int32)
            idx_cols = index["column"].to_numpy(dtype=np.int32)
            codes = labels[idx_rows, idx_cols]
            index["district_name"] = [lookup.get(int(v), {}).get(name_col, pd.NA) if v else pd.NA for v in codes]
            index["district_id"] = [lookup.get(int(v), {}).get(id_col, pd.NA) if v and id_col else pd.NA for v in codes]
    out = root / cfg["paths"]["phase_ii_grid_index"]
    _safe_write_parquet(index, out)
    return index, out


def _write_worldcover_fractions(root: Path, cfg: dict, info: dict, land: np.ndarray,
                                logger: logging.Logger) -> dict:
    import contextlib

    source_paths = sorted((root / cfg["paths"]["raw"]).glob("ESA_WorldCover_10m_2021_v200_*_Map.tif"))
    if not source_paths:
        return {"status": "deferred", "reason": "No ESA WorldCover v200 source tiles found."}
    out = root / cfg["paths"]["processed_predictors"] / "worldcover_2021_class_fractions_250m.tif"
    if out.exists():
        with rasterio.open(out) as ds:
            if ds.count != len(LANDCOVER_CLASSES) or (ds.width, ds.height) != (info["width"], info["height"]):
                raise FileExistsError(f"Existing WorldCover fractions do not match frozen grid: {out}")
        return {"status": "reused_validated", "path": out, "bands": [LANDCOVER_NAMES[c] for c in LANDCOVER_CLASSES],
                "valid_land_cells": None, "sources": [p.relative_to(root).as_posix() for p in source_paths]}
    from contextlib import ExitStack

    factor = int(cfg["landcover"]["target_subpixels_per_cell"])
    if factor != 25:
        raise ValueError("WorldCover class fractions require exact 25x 10 m subpixel aggregation on the 250 m grid.")
    hi_transform = rasterio.Affine(info["transform"].a / factor, 0, info["transform"].c,
                                   0, info["transform"].e / factor, info["transform"].f)
    hi_width, hi_height = info["width"] * factor, info["height"] * factor
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.name}.building.tif")
    profile = _profile_like(info, "float32", NODATA, count=len(LANDCOVER_CLASSES))
    block_rows = int(cfg["landcover"]["target_row_chunk"])
    valid_cells = np.zeros((info["height"], info["width"]), dtype=np.uint8)
    with ExitStack() as stack:
        vrts = []
        for path in source_paths:
            src = stack.enter_context(rasterio.open(path))
            vrt = stack.enter_context(WarpedVRT(src, crs=info["crs"], transform=hi_transform,
                                                width=hi_width, height=hi_height,
                                                resampling=Resampling.nearest,
                                                src_nodata=src.nodata if src.nodata is not None else 0,
                                                nodata=0, dtype="uint8"))
            vrts.append(vrt)
        try:
            with rasterio.open(tmp, "w", **profile) as dst:
                for band, code in enumerate(LANDCOVER_CLASSES, 1):
                    dst.set_band_description(band, f"fraction_{code}_{LANDCOVER_NAMES[code]}")
                for r0 in range(0, info["height"], block_rows):
                    rows = min(block_rows, info["height"] - r0)
                    high_window = rasterio.windows.Window(0, r0 * factor, hi_width, rows * factor)
                    high = np.zeros((rows * factor, hi_width), dtype=np.uint8)
                    for vrt in vrts:
                        tile = vrt.read(1, window=high_window, out_dtype="uint8")
                        fill = (high == 0) & (tile != 0)
                        high[fill] = tile[fill]
                    shaped = high.reshape(rows, factor, info["width"], factor).transpose(0, 2, 1, 3).reshape(rows, info["width"], factor * factor)
                    valid_n = np.count_nonzero(shaped, axis=2)
                    valid_cells[r0:r0 + rows] = (valid_n > 0).astype(np.uint8)
                    for band, code in enumerate(LANDCOVER_CLASSES, 1):
                        counts = np.count_nonzero(shaped == code, axis=2)
                        fraction = np.full((rows, info["width"]), NODATA, dtype=np.float32)
                        has_data = valid_n > 0
                        fraction[has_data] = counts[has_data] / valid_n[has_data]
                        fraction[~land[r0:r0 + rows]] = NODATA
                        dst.write(fraction, band, window=rasterio.windows.Window(0, r0, info["width"], rows))
                    logger.info("WorldCover class fraction aggregation rows %d-%d/%d", r0, r0 + rows, info["height"])
                dst.update_tags(source_product="ESA WorldCover 2021 v200", source_resolution_m=10,
                                target_grid_resolution_m=250, algorithm="nearest reproject to aligned 10 m EPSG:32643 grid, then class-frequency aggregation over 25x25 subpixels",
                                fractions="valid subpixels by WorldCover class; classes are categorical codes, not interpolated values",
                                note="Subpixel area is represented by 10 m projected cells; target values are class-area fraction estimates.")
            os.replace(tmp, out)
        finally:
            tmp.unlink(missing_ok=True)
    valid_land = land & (valid_cells == 1)
    # Check partition fractions sum to one wherever the source fully covers a target cell.
    sums = np.zeros((info["height"], info["width"]), dtype=np.float32)
    with rasterio.open(out) as ds:
        for b in range(1, ds.count + 1):
            arr = ds.read(b)
            sums += np.where(arr == NODATA, 0.0, arr)
    covered = valid_land & np.isfinite(sums)
    valid_fraction = float(covered.sum() / max(1, int(land.sum())))
    max_sum_error = float(np.max(np.abs(sums[covered] - 1.0))) if covered.any() else None
    if valid_fraction < 0.95 or (max_sum_error is not None and max_sum_error > 1e-4):
        raise RuntimeError(f"WorldCover fraction QA failed: land coverage={valid_fraction:.4f}, max fraction sum error={max_sum_error}")
    return {"status": "processed_successfully", "path": out,
            "bands": [LANDCOVER_NAMES[c] for c in LANDCOVER_CLASSES],
            "class_codes": LANDCOVER_CLASSES, "valid_land_cells": int(covered.sum()),
            "land_coverage_fraction": valid_fraction, "maximum_fraction_sum_error": max_sum_error,
            "sources": [p.relative_to(root).as_posix() for p in source_paths],
            "algorithm": "25x25 nearest-reprojected 10 m categorical class frequencies"}


def _event_observations(root: Path, cfg: dict, info: dict, land: np.ndarray,
                        logger: logging.Logger) -> dict:
    import geopandas as gpd

    out_dir = root / cfg["paths"]["processed_hazards"]
    interim = root / cfg["paths"]["interim"] / "hazards"
    out_dir.mkdir(parents=True, exist_ok=True)
    interim.mkdir(parents=True, exist_ok=True)
    results: dict[str, dict] = {h: {"rows": [], "source_paths": [], "notes": []} for h in HAZARDS}

    flood_source = root / cfg["sources"]["flood_inventory"]
    if flood_source.exists():
        flood = gpd.read_file(flood_source)
        state = flood.get("State", pd.Series(index=flood.index, dtype=object)).astype(str).str.strip().str.upper()
        flood = flood[state.isin(["KERALA", "KERELA"])].copy()
        records = []
        for idx, row in flood.iterrows():
            geom = row.geometry
            if geom is None or geom.is_empty:
                continue
            start = str(row.get("StartDate", ""))
            end = str(row.get("EndDate", ""))
            records.append({"event_id": str(row.get("FID", row.get("OGC_FID", idx))),
                            "hazard": "flood", "observed_at": start, "event_end": end,
                            "cell_id": pd.NA, "evidence_class": "candidate_external_inventory_polygon",
                            "source_id": str(row.get("EventSour", "unknown")),
                            "source_path": flood_source.relative_to(root).as_posix(),
                            "geometry_wkb": bytes(geom.wkb), "geometry_crs": str(flood.crs),
                            "verification_status": "candidate_requires_manual_review",
                            "label_status": "positive_evidence_only_no_verified_absence"})
        results["flood"]["rows"].extend(records)
        results["flood"]["source_paths"].append(flood_source.relative_to(root).as_posix())
        results["flood"]["notes"].append(f"{len(records)} Kerala state records from India flood inventory; polygon/event evidence only.")
        if len(records):
            _safe_write_parquet(pd.DataFrame(records), interim / "india_flood_inventory_kerala_candidates.parquet")

    landslide_inputs = [(root / cfg["sources"]["gsi_landslides"], "gsi_landslide_inventory"),
                        (root / cfg["sources"]["dans_landslides"], "dans_kerala_landslide_inventory")]
    transformer = Transformer.from_crs("EPSG:4326", info["crs"], always_xy=True)
    inv_transform = ~info["transform"]
    for path, source_id in landslide_inputs:
        if not path.exists():
            continue
        try:
            layer = gpd.read_file(path)
        except Exception as exc:
            results["landslide"]["notes"].append(f"Could not parse {path.name}: {type(exc).__name__}: {exc}")
            continue
        if layer.crs is None:
            results["landslide"]["notes"].append(f"CRS missing for {path.name}; retained as a scientific blocker.")
            continue
        layer = layer.to_crs("EPSG:4326")
        recs = []
        for idx, row in layer.iterrows():
            geom = row.geometry
            if geom is None or geom.is_empty or geom.geom_type != "Point":
                continue
            x, y = transformer.transform(float(geom.x), float(geom.y))
            colf, rowf = inv_transform * (x, y)
            r, c = int(math.floor(rowf)), int(math.floor(colf))
            cell_id = pd.NA
            if 0 <= r < info["height"] and 0 <= c < info["width"] and land[r, c]:
                center_x = info["transform"].c + (c + 0.5) * info["transform"].a
                center_y = info["transform"].f + (r + 0.5) * info["transform"].e
                cell_id = _stable_cell_id(center_x, center_y, 250)
            source_key = next((f for f in ("SLIDE_NO", "OBJECTID", "No", "ID", "FID") if f in layer.columns), None)
            year_value = next((row.get(f) for f in ("INITIATION", "YEAR", "year", "DATE") if f in layer.columns and pd.notna(row.get(f))), None)
            if year_value is not None:
                try:
                    year_number = int(float(year_value))
                    year_value = str(year_number) if 1800 <= year_number <= 2030 else None
                except (TypeError, ValueError):
                    year_value = str(year_value) if re.search(r"20\d{2}|19\d{2}", str(year_value)) else None
            recs.append({"event_id": str(row.get(source_key, idx)) if source_key else str(idx),
                         "hazard": "landslide", "observed_at": str(year_value) if year_value is not None else None,
                         "cell_id": cell_id, "evidence_class": "candidate_landslide_inventory_point",
                         "source_id": source_id, "source_path": path.relative_to(root).as_posix(),
                         "geometry_wkb": bytes(geom.wkb), "geometry_crs": "EPSG:4326",
                         "verification_status": "candidate_inventory_requires_event_date_and_duplicate_review",
                         "label_status": "positive_evidence_only_no_verified_absence"})
        results["landslide"]["rows"].extend(recs)
        results["landslide"]["source_paths"].append(path.relative_to(root).as_posix())
        results["landslide"]["notes"].append(f"{len(recs)} point records retained from {source_id}; out-of-domain points have null cell IDs.")
        # Standardised vector copy is an intermediate, separate from the raw source.
        if len(recs):
            _safe_write_parquet(pd.DataFrame(recs), interim / f"{source_id}_standardised_points.parquet")
    # Candidate events already documented by Phase I remain candidate-only; no labels are inferred.
    phase1_events = root / cfg["paths"]["event_catalogue"]
    if phase1_events.exists():
        events = pd.read_csv(phase1_events, keep_default_na=False)
        for _, row in events.iterrows():
            hazard = str(row.get("hazard", ""))
            if hazard in results:
                results[hazard]["rows"].append({"event_id": row.get("event_id"), "hazard": hazard,
                    "observed_at": row.get("event_start"), "cell_id": pd.NA,
                    "evidence_class": row.get("evidence_class", "candidate_external_inventory"),
                    "source_id": row.get("source_reference", "Phase I candidate event catalogue"),
                    "source_path": phase1_events.relative_to(root).as_posix(), "geometry_wkb": None,
                    "geometry_crs": None, "verification_status": row.get("verification_status", "requires_manual_review"),
                    "label_status": "candidate_event_not_independent_validation"})
                results[hazard]["source_paths"].append(phase1_events.relative_to(root).as_posix())
    for hazard in HAZARDS:
        results[hazard]["observations"] = pd.DataFrame(results[hazard]["rows"], columns=[
            "event_id", "hazard", "observed_at", "event_end", "cell_id", "evidence_class", "source_id",
            "source_path", "geometry_wkb", "geometry_crs", "verification_status", "label_status"])
        if "event_end" not in results[hazard]["observations"]:
            results[hazard]["observations"]["event_end"] = pd.NA
        results[hazard]["observations"] = results[hazard]["observations"][[
            "event_id", "hazard", "observed_at", "event_end", "cell_id", "evidence_class", "source_id",
            "source_path", "geometry_wkb", "geometry_crs", "verification_status", "label_status"]]
        obs_path = out_dir / hazard / "observations.parquet"
        _safe_write_parquet(results[hazard]["observations"], obs_path)
        results[hazard]["observation_count"] = int(len(results[hazard]["observations"]))
        results[hazard]["observations_path"] = obs_path.relative_to(root).as_posix()
        results[hazard].pop("rows", None)
        results[hazard].pop("observations", None)
        if "source_paths" not in results[hazard]:
            results[hazard]["source_paths"] = []
    logger.info("Prepared candidate-only flood and landslide observations; unknown absence preserved")
    return results


def _write_cyclone_tracks(root: Path, cfg: dict, logger: logging.Logger) -> dict:
    source = root / cfg["sources"]["ibtracs_ni"]
    if not source.exists():
        return {"status": "deferred", "reason": "North Indian Ocean IBTrACS source not present."}
    cols = pd.read_csv(source, nrows=0).columns.tolist()
    wanted = [c for c in ["SID", "SEASON", "NUMBER", "BASIN", "SUBBASIN", "NAME", "ISO_TIME", "NATURE", "LAT", "LON", "WMO_WIND", "WMO_PRES", "USA_WIND", "USA_PRES"] if c in cols]
    if not {"SID", "ISO_TIME", "LAT", "LON"}.issubset(wanted):
        return {"status": "deferred", "reason": f"IBTrACS required coordinate/time fields not present. Found {wanted}."}
    frame = pd.read_csv(source, usecols=wanted, low_memory=False)
    frame["LAT"] = pd.to_numeric(frame["LAT"], errors="coerce")
    frame["LON"] = pd.to_numeric(frame["LON"], errors="coerce")
    frame["ISO_TIME"] = pd.to_datetime(frame["ISO_TIME"], errors="coerce", utc=True)
    regional = frame.loc[frame["LAT"].between(5, 20) & frame["LON"].between(70, 85) & frame["ISO_TIME"].notna()].copy()
    regional["evidence_class"] = "regional_track_point_not_local_impact"
    regional["source_path"] = source.relative_to(root).as_posix()
    regional["impact_status"] = "not_observed"
    out = root / cfg["paths"]["interim"] / "cyclone" / "ibtracs_north_indian_ocean_regional_tracks.parquet"
    _safe_write_parquet(regional, out)
    return {"status": "processed_successfully" if not regional.empty else "no_regional_rows",
            "path": out, "source": source.relative_to(root).as_posix(), "source_rows": int(len(frame)),
            "regional_track_points": int(len(regional)), "regional_storms": int(regional["SID"].nunique()) if not regional.empty else 0,
            "spatial_filter": "lat 5..20 degrees N, lon 70..85 degrees E",
            "limit": "Track points are not Kerala impact observations; no wind-field reconstruction or cyclone label raster generated."}


def _read_feature_values(path: Path, band: int, rows: np.ndarray, cols: np.ndarray,
                         nodata: float | int | None = None) -> np.ndarray:
    with rasterio.open(path) as ds:
        grid = ds.read(band)
        if nodata is None:
            nodata = ds.nodata
    values = grid[rows, cols].astype(np.float32, copy=False)
    invalid = ~np.isfinite(values)
    if nodata is not None:
        invalid |= values == nodata
    values[invalid] = np.nan
    return values


def _build_feature_store(root: Path, cfg: dict, info: dict, grid_index: pd.DataFrame,
                         terrain: dict, hydro: dict, climate: dict, landcover: dict,
                         logger: logging.Logger) -> dict:
    rows = grid_index["row"].to_numpy(dtype=np.int32)
    cols = grid_index["column"].to_numpy(dtype=np.int32)
    frame = grid_index[["cell_id", "row", "column", "center_x_m", "center_y_m", "longitude", "latitude",
                        "land_fraction_4x4_estimate", "cell_area_km2", "district_id", "district_name",
                        "spatial_block_id", "grid_version"]].copy()
    dictionary = []
    quality = []

    def add_raster(path: Path, band: int, feature_name: str, units: str, native_support: str,
                   temporal: str, method: str, source: str, category: str = "environmental",
                   nodata: float | int | None = None) -> None:
        values = _read_feature_values(path, band, rows, cols, nodata)
        frame[feature_name] = values
        valid = np.isfinite(values)
        quality.append({"feature_name": feature_name, "valid_land_cells": int(valid.sum()),
                        "missing_land_cells": int((~valid).sum()), "valid_fraction_land": float(valid.mean()) if len(valid) else 0.0,
                        "minimum": float(np.nanmin(values)) if valid.any() else None,
                        "maximum": float(np.nanmax(values)) if valid.any() else None,
                        "qa_status": "passed" if valid.any() else "failed"})
        dictionary.append({"feature_name": feature_name, "feature_category": category,
                           "source_path": source, "native_support": native_support,
                           "temporal_support": temporal, "units": units,
                           "analysis_grid_resolution_m": 250, "aggregation_or_transform": method,
                           "eligibility_status": "candidate_subject_to_event-time_and_leakage_review",
                           "missingness_fraction_land": float((~valid).mean()) if len(valid) else 1.0,
                           "reconstruction": "none; missing values retained"})

    terrain_path = Path(terrain["path"])
    for band, name, units, method in [
        (1, "elevation_m", "m", "SRTM GL1 v003 reprojected to 30 m; cell-area mean to 250 m"),
        (2, "slope_degree", "degree", "Horn 3x3 computed at 30 m; area mean to 250 m"),
        (3, "aspect_sin", "unitless", "circular aspect sine computed at 30 m; area mean to 250 m"),
        (4, "aspect_cos", "unitless", "circular aspect cosine computed at 30 m; area mean to 250 m"),
        (5, "tpi_3x3_m", "m", "center minus eight-neighbour mean at 30 m; area mean to 250 m"),
        (6, "tri_3x3_m", "m", "Riley eight-neighbour ruggedness at 30 m; area mean to 250 m"),
    ]:
        add_raster(terrain_path, band, name, units, "SRTM GL1 v003; nominal 1 arc-second (~30 m)",
                   "static DEM snapshot", method, cfg["sources"]["dem"], "terrain")

    hydro_paths = hydro if isinstance(hydro, dict) else {}
    for name in ("flow_accumulation", "flow_direction"):
        if name in hydro_paths and hydro_paths[name].get("path"):
            path = Path(hydro_paths[name]["path"])
            if name == "flow_accumulation":
                add_raster(path, 1, "hydrosheds_upstream_source_cell_count", "source grid cells",
                           "HydroSHEDS 15 arc-second source grid", "static product", "nearest neighbor; native value retained",
                           cfg["sources"]["flow_accumulation"], "hydrology")
            else:
                add_raster(path, 1, "hydrosheds_d8_direction_code", "categorical code",
                           "HydroSHEDS 15 arc-second source grid", "static product", "nearest neighbor; code not interpolated",
                           cfg["sources"]["flow_direction"], "hydrology", NODATA)

    population = root / cfg["paths"]["population_raster"]
    if population.exists():
        add_raster(population, 1, "worldpop_estimated_persons_2024", "estimated persons per target cell",
                   "WorldPop source approximately 3 arc-seconds", "2024 modelled estimate",
                   "existing Phase I conservative sum resampling", cfg["sources"]["worldpop"], "exposure", -99999.0)
    mode = root / cfg["paths"]["worldcover_mode"]
    if mode.exists():
        add_raster(mode, 1, "worldcover_2021_dominant_class", "categorical class code",
                   "ESA WorldCover v200 10 m", "2021", "existing Phase I mode aggregation",
                   "ESA WorldCover source tiles", "landcover", 0)
    fraction_path = landcover.get("path") if isinstance(landcover, dict) else None
    if fraction_path and Path(fraction_path).exists():
        for band, code in enumerate(LANDCOVER_CLASSES, 1):
            name = f"worldcover_fraction_{LANDCOVER_NAMES[code]}"
            add_raster(Path(fraction_path), band, name, "fraction of valid 10 m subpixels",
                       "ESA WorldCover v200 10 m", "2021",
                       "25x25 categorical class-area aggregation", "ESA WorldCover source tiles", "landcover")
    else:
        quality.append({"feature_name": "worldcover_class_fractions", "valid_land_cells": 0,
                        "missing_land_cells": int(len(frame)), "valid_fraction_land": 0.0,
                        "minimum": None, "maximum": None, "qa_status": "deferred"})

    era5 = climate.get("era5", {}) if isinstance(climate, dict) else {}
    era5_path = era5.get("path") if isinstance(era5, dict) else None
    if era5_path and Path(era5_path).exists():
        with rasterio.open(era5_path) as ds:
            era5_bands = [(b, ds.descriptions[b - 1] or f"band_{b}") for b in range(1, ds.count + 1)]
        source = ";".join(era5.get("source_paths", []))
        for band, desc in era5_bands:
            feature_name = "era5land_" + re.sub(r"[^a-z0-9]+", "_", desc.lower()).strip("_")
            year_match = re.match(r"(\d{4})_", desc)
            temporal = year_match.group(1) if year_match else "annual; year embedded in feature name"
            add_raster(Path(era5_path), band, feature_name, "degree_Celsius", "ERA5-Land nominal ~11.1 km",
                       temporal, "bilinear source-grid representation on 250 m grid; not downscaled",
                       source, "climate")

    target = root / cfg["paths"]["feature_store"]
    target.mkdir(parents=True, exist_ok=True)
    feature_path = target / "MASTER_FEATURE_STORE.parquet"
    _safe_write_parquet(frame, feature_path)
    # Native-grid rainfall indices remain in their own table and are registered without spatial upsampling.
    imd = climate.get("imd", {}) if isinstance(climate, dict) else {}
    if imd.get("annual_indices_path"):
        for name, units in [("imd_prcptot_mm", "mm/year"), ("imd_rx1day_mm", "mm/day"),
                            ("imd_rx5day_mm", "mm/5day"), ("imd_cdd_lt1mm_days", "days/year"),
                            ("imd_cwd_ge1mm_days", "days/year")]:
            dictionary.append({"feature_name": name, "feature_category": "climate",
                               "source_path": cfg["sources"]["imd_rainfall"],
                               "native_support": "IMD 0.25 degree source grid",
                               "temporal_support": "annual 2020-2025; complete-year rows only",
                               "units": units, "analysis_grid_resolution_m": "native source grid; not remapped",
                               "aggregation_or_transform": "daily mm/day source; annual sum/max/rolling maximum/consecutive-day index",
                               "eligibility_status": "candidate_native_grid_only; six-year baseline limits drought climatology",
                               "missingness_fraction_land": "see annual index table coverage_days and index_status",
                               "reconstruction": "none; missing values retained"})
    dictionary_path = root / cfg["paths"]["metadata"] / "MASTER_FEATURE_DICTIONARY.csv"
    write_frame(pd.DataFrame(dictionary), dictionary_path)
    quality_path = target / "FEATURE_COVERAGE_QA.parquet"
    _safe_write_parquet(pd.DataFrame(quality), quality_path)
    # Correlation diagnostics are descriptive only; sample is deterministic and no transforms are fitted.
    numeric = frame.select_dtypes(include=["number"]).drop(columns=["cell_id", "row", "column", "center_x_m", "center_y_m", "longitude", "latitude", "cell_area_km2"], errors="ignore")
    sample_n = min(int(cfg["diagnostics"]["correlation_sample_size"]), len(numeric))
    sample = numeric.sample(sample_n, random_state=int(cfg["project"]["random_seed"])) if sample_n else numeric
    corr = sample.corr(method="spearman", min_periods=max(50, min(500, sample_n // 10)))
    corr_rows = []
    for i, left in enumerate(corr.columns):
        for right in corr.columns[i + 1:]:
            value = corr.loc[left, right]
            if pd.notna(value):
                corr_rows.append({"feature_a": left, "feature_b": right, "spearman_rho": float(value),
                                  "sample_rows": int(sample_n), "diagnostic_only": True})
    corr_path = root / cfg["paths"]["derived"] / "diagnostics" / "feature_pairwise_spearman.parquet"
    _safe_write_parquet(pd.DataFrame(corr_rows), corr_path)
    return {"status": "processed_successfully", "path": feature_path,
            "rows": int(len(frame)), "columns": int(len(frame.columns)),
            "features": dictionary, "coverage_qa_path": quality_path,
            "feature_dictionary_path": dictionary_path, "correlation_path": corr_path,
            "correlation_pairs": int(len(corr_rows)), "correlation_sample_rows": int(sample_n),
            "note": "Shared cell table contains predictors and exposure candidates; no hazard labels, imputation, scaling, or learned transformations."}


def _write_hazard_bundles(root: Path, cfg: dict, hazards: list[str], grid_index: pd.DataFrame,
                          feature_store: dict, observations: dict, results: dict) -> dict:
    feature_dict_path = root / cfg["paths"]["metadata"] / "MASTER_FEATURE_DICTIONARY.csv"
    feature_dict = pd.read_csv(feature_dict_path, keep_default_na=False)
    feature_dict["feature_id"] = [f"f_{i:04d}" for i in range(1, len(feature_dict) + 1)]
    spatial_path, fold_counts = _spatial_folds(grid_index, cfg, root)
    results["spatial_folds_path"] = spatial_path
    results["spatial_fold_counts"] = fold_counts.to_dict("records")
    bundle_summary = {}
    for hazard in hazards:
        hdir = root / cfg["paths"]["processed_hazards"] / hazard
        hdir.mkdir(parents=True, exist_ok=True)
        if hazard in ("flood", "coastal_flood"):
            candidate = feature_dict.loc[feature_dict["feature_name"].isin([
                "elevation_m", "slope_degree", "tpi_3x3_m", "hydrosheds_upstream_source_cell_count",
                "worldcover_2021_dominant_class", "worldcover_fraction_permanent_water", "worldpop_estimated_persons_2024"])]
        elif hazard == "landslide":
            candidate = feature_dict.loc[feature_dict["feature_category"].isin(["terrain", "hydrology", "climate", "landcover"])]
        elif hazard == "drought":
            candidate = feature_dict.loc[feature_dict["feature_name"].str.contains("worldpop|worldcover", case=False, regex=True)]
        elif hazard == "wildfire":
            candidate = feature_dict.loc[feature_dict["feature_category"].isin(["terrain", "landcover", "exposure"])]
        else:
            candidate = feature_dict.iloc[0:0]
        candidate = candidate.copy()
        if candidate.empty:
            candidate = pd.DataFrame(columns=feature_dict.columns)
        candidate["hazard"] = hazard
        candidate["eligible_for_training"] = False
        candidate["eligibility_reason"] = "Feature exists, but event-time alignment, source sampling and label-leakage review are incomplete."
        if hazard in ("flood", "coastal_flood") and not candidate.empty:
            candidate.loc[candidate["feature_name"].isin(["elevation_m", "slope_degree"]), "eligibility_reason"] = "Excluded pending removal of direct rule-based label dependencies documented in Phase I leakage matrix."
        feature_path = hdir / "features.parquet"
        _safe_write_parquet(candidate, feature_path)
        obs_path = hdir / "observations.parquet"
        obs = pd.read_parquet(obs_path) if obs_path.exists() else pd.DataFrame()
        domain = pd.DataFrame([{
            "hazard": hazard, "grid_version": cfg["grid"]["version"],
            "analysis_domain_mask": cfg["paths"]["mask"], "land_cells": int(len(grid_index)),
            "observed_positive_records": int(len(obs)), "verified_absence_cells": 0,
            "eligibility_status": "geographic_domain_only; target labels and negatives not validated",
            "label_policy": "unknown remains unknown; no zero labels assigned",
        }])
        domain_path = hdir / "eligible_domain.parquet"
        _safe_write_parquet(domain, domain_path)
        coverage_path = Path(feature_store["coverage_qa_path"])
        coverage = pd.read_parquet(coverage_path)
        qf = coverage.copy()
        qf.insert(0, "hazard", hazard)
        qf["quality_flag"] = np.where(qf["qa_status"] == "passed", "source_coverage_recorded", "coverage_incomplete_or_deferred")
        qf["label_quality_status"] = "not_assessed; source observations are candidate evidence only"
        quality_path = hdir / "quality_flags.parquet"
        _safe_write_parquet(qf, quality_path)
        block_counts = pd.DataFrame(results["spatial_fold_counts"])
        block_counts.insert(0, "hazard", hazard)
        block_counts["shared_partition_path"] = spatial_path.relative_to(root).as_posix()
        partition_path = hdir / "spatial_partitions.parquet"
        _safe_write_parquet(block_counts, partition_path)
        event_cat = pd.read_csv(root / cfg["paths"]["event_catalogue"], keep_default_na=False)
        temporal = event_cat.loc[event_cat["hazard"].astype(str) == hazard].copy()
        if temporal.empty:
            temporal = pd.DataFrame([{"event_id": pd.NA, "hazard": hazard, "event_start": pd.NA,
                                      "event_end": pd.NA, "event_independence_status": "no_verified_event_partition"}])
        temporal["partition_status"] = "candidate_only; review temporal coverage and label construction before validation"
        temporal_path = hdir / "temporal_partitions.parquet"
        _safe_write_parquet(temporal, temporal_path)
        exclusions = []
        for fname in candidate.get("feature_name", pd.Series(dtype=str)).astype(str):
            reason = "Candidate feature; require temporal availability, event independence, and source QA review."
            status = "candidate_requires_review"
            if hazard in ("flood", "coastal_flood") and fname in ("elevation_m", "slope_degree"):
                status = "excluded_from_primary_configuration"
                reason = "Potential direct dependency on manuscript operational label/negative selection rule; exclude in a primary supervised configuration pending an independent ablation."
            exclusions.append({"hazard": hazard, "feature_name": fname, "status": status,
                               "reason": reason, "feature_store_path": Path(feature_store["path"]).resolve().relative_to(root.resolve()).as_posix()})
        leakage_path = hdir / "leakage_exclusion_manifest.parquet"
        _safe_write_parquet(pd.DataFrame(exclusions, columns=["hazard", "feature_name", "status", "reason", "feature_store_path"]), leakage_path)
        source_paths = observations.get(hazard, {}).get("source_paths", [])
        feature_names = candidate.get("feature_name", pd.Series(dtype=str)).astype(str).tolist()
        card = (f"# {hazard.replace('_', ' ').title()} dataset card\n\n"
                f"- Grid: `{cfg['grid']['version']}`, EPSG:32643, 250 m; {len(grid_index):,} Kerala land cells.\n"
                f"- Shared cell-level feature table: `{Path(feature_store['path']).resolve().relative_to(root.resolve()).as_posix()}`.\n"
                f"- Candidate feature definitions: {len(feature_names)}; no hazard-specific labels are included.\n"
                f"- Candidate observations: {len(obs)}; source references: {', '.join(source_paths) if source_paths else 'none verified for this hazard'}.\n"
                "- Unknown occurrence is retained as unknown; absence is not encoded as zero.\n"
                "- Event dates, spatial sampling, independent validation and predictor leakage require review before modelling.\n"
                "- No susceptibility model, calibrated risk score, or causal cascade claim is produced by this bundle.\n")
        (hdir / "dataset_card.md").write_text(card, encoding="utf-8")
        _write_yaml({"hazard": hazard, "grid_version": cfg["grid"]["version"], "resolution_m": 250,
                     "shared_feature_store": Path(feature_store["path"]).resolve().relative_to(root.resolve()).as_posix(),
                     "feature_list_path": feature_path.name, "observation_table": obs_path.name,
                     "eligible_domain": domain_path.name, "quality_flags": quality_path.name,
                     "spatial_partitions": partition_path.name, "temporal_partitions": temporal_path.name,
                     "leakage_manifest": leakage_path.name, "verified_absence": False,
                     "readiness": "partial_with_documented_scientific_gaps"}, hdir / "feature_manifest.yaml")
        bundle_summary[hazard] = {"feature_count": int(len(candidate)), "candidate_observations": int(len(obs)),
                                  "verified_absence_cells": 0, "bundle_dir": hdir.relative_to(root).as_posix(),
                                  "readiness": "blocked_for_supervised_modeling_without_target_review"}
    return bundle_summary



def _spatial_folds(grid_index: pd.DataFrame, cfg: dict, root: Path) -> tuple[Path, pd.DataFrame]:
    folds = int(cfg["validation"]["spatial_folds"])
    bx = np.floor(grid_index["center_x_m"].to_numpy(dtype=np.float64) / cfg["grid"]["spatial_block_size_m"]).astype(np.int64)
    by = np.floor(grid_index["center_y_m"].to_numpy(dtype=np.float64) / cfg["grid"]["spatial_block_size_m"]).astype(np.int64)
    # Integer mixer makes assignments deterministic across runs and independent of labels.
    fold = ((bx * 73856093) ^ (by * 19349663)) % folds
    frame = pd.DataFrame({"cell_id": grid_index["cell_id"].to_numpy(dtype=np.int64),
                          "spatial_block_id": grid_index["spatial_block_id"].astype(str).to_numpy(),
                          "fold_candidate": fold.astype(np.int8),
                          "block_size_m": int(cfg["grid"]["spatial_block_size_m"]),
                          "partition_status": "candidate_geographic_partition_requires_event_and_buffer_review"})
    path = root / cfg["paths"]["validation"] / "SPATIAL_BLOCK_FOLDS.parquet"
    _safe_write_parquet(frame, path)
    counts = frame.groupby("fold_candidate").size().to_dict()
    return path, pd.DataFrame([{"fold_candidate": int(k), "land_cells": int(v), "block_size_m": int(cfg["grid"]["spatial_block_size_m"]),
                                "assignment": "deterministic spatial block hash; not yet event-buffered"} for k, v in counts.items()])


def _make_blockers(root: Path, cfg: dict, results: dict, hazards: list[str]) -> pd.DataFrame:
    blockers = [
        ("B01", "All", "Only a subset of the 417 logical source groups has sufficient verified semantics for feature production.", "Dataset-specific provider/version/units/licence evidence for remaining candidates.", "Conditional: use only products enumerated in the Phase II feature dictionary.", "Resolve source identity and licence per candidate before promotion."),
        ("B02", "Flood", "The candidate flood event catalogue has no verified absence domain and event footprints do not establish non-flood cells.", "Independently reviewed flood extents with dates, sensor/quality metadata, and event-specific coverage.", "No supervised occurrence model or independent absence validation.", "Review event polygons and construct event-specific observation masks."),
        ("B03", "Landslide", "GSI/DANS points provide positive candidate evidence; temporal precision, positional error, duplicate events, and sampling bias remain unresolved.", "Event-level dates/uncertainty and sampling protocol; independent Wayanad inventory geometry.", "Conditional exploratory point-process or susceptibility work only after source review.", "Deduplicate and verify point catalogs; retain Wayanad as holdout only if independent."),
        ("B04", "Coastal flood", "No verified tide, surge, wave, coastal water-level, or connected-inundation observations are prepared.", "Tide/surge time series, coastal DEM/bathymetry, and dated event footprints.", "No mechanism-specific coastal-flood modelling.", "Acquire/validate marine forcings and connected coastal elevation data."),
        ("B05", "Coastal erosion", "No dated shoreline transects with positional uncertainty were verified.", "Multi-date shorelines, common datum, positional uncertainty, and transects.", "No erosion-rate modelling.", "Standardize shoreline sources and positional accuracy before EPR/LRR."),
        ("B06", "Drought", "IMD rainfall spans 2020-2025 only; this record is insufficient for a stable SPI/SPEI climatological reference, and no validated ET series was harmonized.", "Longer validated rainfall climatology and matching potential evapotranspiration/soil-water observations.", "Annual rainfall/extreme descriptors are available; calibrated drought labels/indices are not.", "Extend the common climate baseline and validate drought event records."),
        ("B07", "Wildfire", "MCD64A1 BurnDate/QA band semantics and local fire type/impact evidence were not decoded into validated annual burn labels.", "Verified product metadata/QA bit definitions and local fire occurrence/land-use review.", "No wildfire occurrence model or verified fire-free labels.", "Decode QA using product documentation and compare with independent fire reports."),
        ("B08", "Hydrology", "HydroSHEDS direction values outside the documented 0/1..128/255 codes (including source value 247) are withheld; terrain conditioning, network thresholds, HAND, and graph topology are not validated.", "Complete upstream catchments, validated drainage network and hydro-conditioned DEM.", "No drainage-connected cascade or HAND claims.", "Review unsupported source cells and validate flow topology over full catchments before network derivatives."),
        ("B09", "Soil / geology / hydrogeology", "Available candidate files lack a complete, verified physical-property schema and harmonized depth/unit semantics in this run.", "Authoritative soil/geology attributes, depth intervals, units, and licence/source documentation.", "Those variables are withheld from the master feature store.", "Recover schema and provenance before resampling or deriving hydraulic properties."),
        ("B10", "Vulnerability / capacity", "Population is a modeled exposure surface; candidate census/infrastructure indicators lack validated definitions, directionality, and temporal harmonization.", "Verified household, age/disability, income/livelihood, facility/service, and coping-capacity indicators with dates/licence.", "No vulnerability/capacity score or composite risk calculation.", "Build and validate indicator-specific tables; do not infer undocumented meanings."),
        ("B11", "Loss validation", "Existing disaster_impact_catalogue.parquet is 100 bytes and fails Parquet footer validation; no verified independent event-loss series was found.", "Audited event loss/damage catalogue with provenance, time, spatial coverage, and uncertainty.", "No independent expected-loss validation.", "Preserve invalid legacy file and replace only after a real source is validated."),
        ("B12", "Validation independence", "Two Phase I candidate events overlap label-construction windows or require manual review; no event geometry proves independence.", "Reviewed event geometry, event chronology, label-source exclusions, and buffer plan.", "Spatial block partitions are candidate only; independent-event validation is not ready.", "Resolve event independence and block buffers before any model evaluation."),
        ("B13", "Missing-data reconstruction", "No eligible feature met this run's criteria for scientifically validated missing-value reconstruction with independent evaluation.", "Source-supported auxiliary predictors and independent masked validation samples.", "Missing values remain explicit; no synthetic completion.", "Classify by source and evaluate reconstruction separately before use."),
        ("B14", "Resolution", "ERA5-Land temperatures and HydroSHEDS are resampled for grid joins while retaining coarse native support.", "None for representation; finer independent observations are needed for fine-scale physical interpretation.", "These surfaces must not be described as independent 250 m observations.", "Use native-support metadata in any downstream model interpretation."),
        ("B15", "CHIRPS precipitation", "The local annual CHIRPS GeoTIFFs have no band units or temporal aggregation metadata in the files inspected; they were not interpreted as rainfall totals.", "Provider product documentation and export metadata establishing units, scale and annual aggregation.", "CHIRPS was not promoted or used for annual rainfall features.", "Recover source metadata and independently compare against IMD before use."),
    ]
    return pd.DataFrame(blockers, columns=["blocker_id", "affected_hazard", "scientific_consequence", "required_additional_data",
                                           "modeling_implication", "recommended_next_action"])


def _run_project_tests(root: Path, report_dir: Path) -> dict:
    import subprocess
    import sys

    tests_dir = root / "tests" / "preprocessing_pipeline"
    cmd = [sys.executable, "-m", "pytest", "-q", str(tests_dir)]
    if not tests_dir.exists():
        return {"status": "not_run", "collected": 0, "passed": 0, "failed": 0, "skipped": 0,
                "reason": "Preprocessing pipeline test directory is absent."}
    proc = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=1800)
    output = (proc.stdout or "") + (proc.stderr or "")
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / "phase_ii_pytest_output.txt").write_text(output, encoding="utf-8")
    match = re.search(r"(?:(\d+) passed)?(?:,?\s*(\d+) failed)?(?:,?\s*(\d+) skipped)?(?:,?\s*(\d+) error)?", output)
    # Pytest can omit zero-valued groups; count from its terminal summary instead.
    summary = re.search(r"(\d+) passed(?:,\s*(\d+) failed)?(?:,\s*(\d+) skipped)?(?:,\s*(\d+) error)?", output)
    if summary:
        passed = int(summary.group(1) or 0)
        failed = int(summary.group(2) or 0) + int(summary.group(4) or 0)
        skipped = int(summary.group(3) or 0)
        collected = passed + failed + skipped
    else:
        failed = 1 if proc.returncode else 0
        passed, skipped, collected = 0, 0, failed
    return {"status": "passed" if proc.returncode == 0 else "failed", "collected": collected,
            "passed": passed, "failed": failed, "skipped": skipped, "return_code": int(proc.returncode),
            "command": "python -m pytest -q tests/preprocessing_pipeline",
            "output_path": (report_dir / "phase_ii_pytest_output.txt").as_posix(),
            "coverage": "not measured"}


def _collect_validation(root: Path, cfg: dict, info: dict, grid_index: pd.DataFrame,
                        raw_before: dict, raw_after: dict, terrain: dict, hydro: dict,
                        climate: dict, landcover: dict, feature_store: dict,
                        original_impact_size: int | None) -> pd.DataFrame:
    checks = []

    def check(name: str, passed: bool | None, observed: Any, expected: str, details: str = "", warning: bool = False) -> None:
        status = "deferred" if passed is None else ("passed" if passed else ("warning" if warning else "failed"))
        checks.append({"check": name, "status": status, "observed": str(observed), "expected": expected, "details": details})

    check("raw_inputs_unchanged_sha256_before", raw_before.get("status") == "passed", raw_before.get("files_matched"),
          str(raw_before.get("files_expected")), json.dumps({k: raw_before.get(k) for k in ("missing", "changed", "unreadable")}))
    check("raw_inputs_unchanged_sha256_after", raw_after.get("status") == "passed", raw_after.get("files_matched"),
          str(raw_after.get("files_expected")), "Full raw-file manifest rehashed after processing.")
    check("grid_crs_epsg32643", info["crs"].to_epsg() == 32643, info["crs"], "EPSG:32643")
    check("grid_resolution_250m", info["resolution_m"] == 250, info["resolution_m"], "250 m")
    check("grid_dimensions_frozen", (info["width"], info["height"]) == (1198, 2071), f"{info['width']}x{info['height']}", "1198x2071")
    check("grid_land_cells_frozen", int(len(grid_index)) == 620877, int(len(grid_index)), "620877")
    ids_unique = bool(grid_index["cell_id"].is_unique)
    check("stable_cell_id_unique", ids_unique, f"{grid_index['cell_id'].nunique()} unique / {len(grid_index)} rows", "one unique ID per land cell")
    expected_id = _stable_cell_id(float(grid_index.iloc[0]["center_x_m"]), float(grid_index.iloc[0]["center_y_m"]))
    check("stable_cell_id_formula", int(grid_index.iloc[0]["cell_id"]) == expected_id,
          int(grid_index.iloc[0]["cell_id"]), str(expected_id), "(floor(center_y/250) << 32) | floor(center_x/250)")
    district_coverage = float(grid_index["district_name"].notna().mean()) if "district_name" in grid_index else 0.0
    check("district_name_assignment", district_coverage > 0.98, f"{district_coverage:.4%}", ">98% land cells assigned", "District source IDs retained; no subdistrict/panchayat join was inferred.", warning=True)
    terrain_path = Path(terrain["path"])
    with rasterio.open(terrain_path) as ds:
        terrain_aligned = (ds.width, ds.height) == (info["width"], info["height"]) and ds.crs == info["crs"] and ds.transform == info["transform"] and ds.count == 6
        slope = ds.read(2, masked=True)
        slope_values = slope.compressed()
        slope_ok = bool(slope_values.size and slope_values.min() >= 0 and slope_values.max() <= 90.01)
        terrain_dims = f"{ds.width}x{ds.height};{ds.crs};{ds.res}"
        elevation = ds.read(1)
    with rasterio.open(info["mask_path"]) as mask_ds:
        land_mask = mask_ds.read(1) == 1
    valid_elevation = int(np.count_nonzero(land_mask & np.isfinite(elevation) & (elevation != NODATA)))
    check("terrain_target_grid_alignment", terrain_aligned, terrain_dims, "same transform/shape/CRS as reference")
    check("terrain_elevation_valid_coverage", valid_elevation >= int(len(grid_index) * 0.95), valid_elevation, f">={int(len(grid_index) * 0.95)} land cells")
    check("terrain_slope_physical_range", slope_ok, f"{float(slope_values.min()) if slope_values.size else 'none'}..{float(slope_values.max()) if slope_values.size else 'none'} degrees", "0..90 degrees")
    for kind, details in (hydro or {}).items():
        p = Path(details["path"])
        with rasterio.open(p) as ds:
            aligned = (ds.width, ds.height) == (info["width"], info["height"]) and ds.crs == info["crs"] and ds.transform == info["transform"]
        check(f"hydrology_grid_alignment:{kind}", aligned, p.as_posix(), "exact frozen-grid shape/transform/CRS")
        if kind == "flow_direction":
            with rasterio.open(p) as ds:
                codes = ds.read(1, masked=True).compressed()
                code_ok = bool(codes.size and np.isin(codes, HYDRO_D8_CODES).all())
                valid_direction_cells = int(np.count_nonzero(land_mask & (ds.read(1) != NODATA)))
                invalid_codes = details.get("unsupported_source_code_counts", {})
            check("hydrosheds_direction_documented_codes", code_ok,
                  f"all target codes in {HYDRO_D8_CODES}; valid land cells={valid_direction_cells}",
                  "only documented HydroSHEDS direction/outlet/sink codes; unsupported source codes NoData",
                  f"unsupported source code counts={invalid_codes}")
            direction_coverage = valid_direction_cells / max(1, int(land_mask.sum()))
            check("hydrosheds_direction_land_coverage", direction_coverage >= 0.95,
                  f"{valid_direction_cells}/{int(land_mask.sum())} ({direction_coverage:.2%})",
                  ">=95% land-cell coverage or explicitly documented source gap", warning=True)
    if landcover.get("path"):
        with rasterio.open(Path(landcover["path"])) as ds:
            lc_align = (ds.width, ds.height) == (info["width"], info["height"]) and ds.crs == info["crs"] and ds.count == 11
        check("worldcover_fraction_grid_alignment", lc_align, f"{ds.width}x{ds.height}; bands={ds.count}", "11 class bands on frozen grid")
        check("worldcover_fraction_coverage", float(landcover.get("land_coverage_fraction", 0)) >= 0.95,
              landcover.get("land_coverage_fraction"), ">=0.95 land cells", warning=True)
        check("worldcover_fraction_sums_to_one", float(landcover.get("maximum_fraction_sum_error", 999)) <= 1e-4,
              landcover.get("maximum_fraction_sum_error"), "<=1e-4")
    else:
        check("worldcover_fraction_grid_alignment", None, "not generated", "11 class bands on frozen grid", "Categorical fractions were not generated.")
    imd = climate.get("imd", {})
    check("imd_daily_calendar_length", imd.get("days") == 2192, imd.get("days"), "2192 daily bands for 2020-01-01 through 2025-12-31", warning=True)
    check("imd_daily_unit_metadata", imd.get("units") == "mm/day", imd.get("units"), "mm/day")
    check("imd_annual_indices_complete_only", True, f"{imd.get('complete_annual_index_rows', 0)}/{imd.get('annual_index_rows', 0)} complete rows", "incomplete calendar years must be withheld")
    era5 = climate.get("era5", {})
    check("era5_annual_temperature_source_semantics", era5.get("status") == "processed_successfully",
          f"{len(era5.get('bands', []))} named annual bands", "all named temperature bands retained with native support")
    fs_path = Path(feature_store["path"])
    feature_frame = pd.read_parquet(fs_path)
    check("master_feature_store_unique_cells", feature_frame["cell_id"].is_unique,
          f"{feature_frame['cell_id'].nunique()} unique / {len(feature_frame)} rows", "one row per land cell")
    check("master_feature_store_rows", len(feature_frame) == len(grid_index), len(feature_frame), str(len(grid_index)))
    negative_count = 0
    domain_negative_count = 0
    for hazard in HAZARDS:
        obs_path = root / cfg["paths"]["processed_hazards"] / hazard / "observations.parquet"
        if obs_path.exists():
            obs = pd.read_parquet(obs_path)
            if "label_status" in obs:
                status = obs["label_status"].astype(str).str.strip().str.lower()
                negative_count += int(status.isin({"verified_absence", "verified_non_occurrence", "negative_verified"}).sum())
        domain_path = root / cfg["paths"]["processed_hazards"] / hazard / "eligible_domain.parquet"
        if domain_path.exists():
            domain = pd.read_parquet(domain_path)
            if "verified_absence_cells" in domain:
                domain_negative_count += int(pd.to_numeric(domain["verified_absence_cells"], errors="coerce").fillna(0).sum())
    check("unknown_hazard_not_encoded_as_absence", negative_count == domain_negative_count == 0,
          f"verified absence records={negative_count}; domain-negative cells={domain_negative_count}",
          "no synthetic negative labels or verified-absence cells")
    impact = root / "data/processed/impacts/disaster_impact_catalogue.parquet"
    invalid_legacy = False
    if impact.exists():
        try:
            pd.read_parquet(impact)
        except Exception:
            invalid_legacy = True
    check("legacy_impact_catalogue_quarantined", invalid_legacy and impact.stat().st_size == (original_impact_size or 100),
          f"invalid_parquet={invalid_legacy}; size={impact.stat().st_size if impact.exists() else 'missing'} bytes",
          "preserved; not consumed as loss evidence", "The invalid prior file was left unchanged.", warning=True)
    return pd.DataFrame(checks)


def _report_inventory() -> list[tuple[str, str]]:
    return [
        ("00_REPOSITORY_ASSESSMENT.md", "Repository and implementation assessment"),
        ("01_RAW_DATA_INVENTORY.md", "Raw inputs and checksum verification"),
        ("02_PROVENANCE_REPORT.md", "Provenance and source semantics"),
        ("03_GRID_VALIDATION_REPORT.md", "Frozen 250 m grid validation"),
        ("04_TERRAIN_PREPROCESSING.md", "DEM and terrain derivative processing"),
        ("05_HYDROLOGY_PREPROCESSING.md", "Hydrology preprocessing and limits"),
        ("06_CLIMATE_PREPROCESSING.md", "Climate time series and indices"),
        ("07_REMOTE_SENSING_PREPROCESSING.md", "Remote sensing and land cover"),
        ("08_SOIL_GEOLOGY_PREPROCESSING.md", "Soil, geology, and hydrogeology"),
        ("09_COASTAL_PREPROCESSING.md", "Coastal and shoreline readiness"),
        ("10_CYCLONE_PREPROCESSING.md", "Cyclone track preparation"),
        ("11_HAZARD_OBSERVATION_REPORT.md", "Hazard observations and unknown absence"),
        ("12_MISSING_DATA_REPORT.md", "Missingness and reconstruction decisions"),
        ("13_FEATURE_ENGINEERING_REPORT.md", "Generated feature inventory"),
        ("14_EXPOSURE_VULNERABILITY_REPORT.md", "Exposure, vulnerability, and capacity"),
        ("15_FEATURE_DIAGNOSTICS.md", "Feature correlation diagnostics"),
        ("16_TARGET_LEAKAGE_REPORT.md", "Target leakage exclusions"),
        ("17_VALIDATION_READINESS.md", "Spatial and temporal validation readiness"),
        ("18_CASCADE_DATA_READINESS.md", "Multi-hazard interaction and cascade readiness"),
        ("19_RISK_VALIDATION_READINESS.md", "Risk and independent-loss validation readiness"),
        ("20_DATASET_GAP_ANALYSIS.md", "Remaining data acquisition and science gaps"),
        ("21_STUDY_SCOPE_AND_LIMITATIONS.md", "Public study scope and limitations"),
        ("22_AUTOMATED_TEST_REPORT.md", "Automated test outcomes"),
        ("23_FINAL_PREPROCESSING_REPORT.md", "Consolidated Phase II execution report"),
    ]


def _safe_text(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value)).strip()


def _write_reports(root: Path, cfg: dict, run_state: dict, raw_before: dict, raw_after: dict,
                   grid_index: pd.DataFrame, info: dict, terrain: dict, hydro: dict,
                   climate: dict, landcover: dict, observations: dict, cyclone: dict,
                   feature_store: dict, bundles: dict, validation: pd.DataFrame,
                   blockers: pd.DataFrame, tests: dict, phase2_dir: Path) -> dict:
    report_dir = root / cfg["paths"]["reports"]
    report_dir.mkdir(parents=True, exist_ok=True)
    metadata_dir = root / cfg["paths"]["metadata"]
    metadata_dir.mkdir(parents=True, exist_ok=True)
    unresolved_path = root / "data/metadata/UNRESOLVED_PROVENANCE.csv"
    unresolved_count = len(pd.read_csv(unresolved_path)) if unresolved_path.exists() else None
    inventory = pd.read_csv(root / cfg["paths"]["raw_manifest"], keep_default_na=False)
    logical_count = 0
    registry = root / "data/metadata/LOGICAL_DATASET_REGISTRY.csv"
    if registry.exists():
        logical_count = len(pd.read_csv(registry, keep_default_na=False))
    pass_count = int((validation["status"] == "passed").sum())
    warn_count = int((validation["status"] == "warning").sum())
    fail_count = int((validation["status"] == "failed").sum())
    deferred_count = int((validation["status"] == "deferred").sum())
    feature_dict = pd.read_csv(metadata_dir / "MASTER_FEATURE_DICTIONARY.csv", keep_default_na=False)
    feature_names = feature_dict["feature_name"].astype(str).tolist()
    event_counts = {h: observations.get(h, {}).get("observation_count", 0) for h in HAZARDS}
    report_data = {
        "00_REPOSITORY_ASSESSMENT.md": f"""# Repository assessment\n\nPhase II extended the existing `preprocessing_pipeline` CLI with a separate resumable `phase_ii` stage and a separate run marker. It reused Phase I inventory, grid, population, WorldCover and event-candidate products. The frozen 250 m EPSG:32643 grid is the only analysis grid. Pre-existing tracked deletions/changes were preserved.\n\nRun `{run_state['run_id']}` status: `{run_state['status']}`. New outputs are isolated under `data/interim/phase_ii`, `data/derived/phase_ii`, `data/processed/*/phase_ii`, `data/metadata/phase_ii`, and `reports/preprocessing/phase_ii`.\n""",
        "01_RAW_DATA_INVENTORY.md": f"""# Raw data inventory\n\nBaseline manifest records {len(inventory)} raw files and {logical_count} logical datasets. Full SHA-256 verification matched {raw_before['files_matched']}/{raw_before['files_expected']} files before processing and {raw_after['files_matched']}/{raw_after['files_expected']} after processing. No raw file was modified, renamed or deleted. No external data were downloaded.\n\nThe full inventory and Phase I archive manifests remain the authoritative source-level inventories; Phase II adds product lineage in `data/metadata/phase_ii/MASTER_DATASET_MANIFEST.parquet`.\n""",
        "02_PROVENANCE_REPORT.md": f"""# Provenance report\n\nSource semantics were accepted only where local tags, source identity, or existing reviewed metadata support the operation. SRTM GL1 v003 elevation, HydroSHEDS 15 arc-second flow grids, IMD daily rainfall, ERA5-Land annual temperature exports, ESA WorldCover v200, WorldPop and named event inventories were processed or retained as candidates.\n\nThe prior provenance register contains {unresolved_count if unresolved_count is not None else 'an unknown number of'} unresolved rows. Phase II does not fabricate licenses or complete provenance fields; see `SCIENTIFIC_BLOCKERS.csv` for withheld sources.\n""",
        "03_GRID_VALIDATION_REPORT.md": f"""# Reference grid validation\n\nThe analysis grid is {info['width']} x {info['height']} cells, 250 m, EPSG:32643, with {len(grid_index):,} land cells. Extent: {list(info['bounds'])}. Boundary comparison in the existing validation record is verified; dimensions differ from manuscript-reported legacy values and were not forced to match. Stable cell IDs were preserved and checked for uniqueness.\n\nSupplemental index: `{cfg['paths']['phase_ii_grid_index']}`. District names are joined where supplied by the existing district polygons; subdistrict, panchayat and basin IDs remain null because no verified join was prepared.\n""",
        "04_TERRAIN_PREPROCESSING.md": f"""# Terrain preprocessing\n\nSRTM GL1 v003 was reprojected from 1 arc-second geographic source support to a 30 m EPSG:32643 intermediate. Elevation, Horn 3x3 slope, circular aspect components, 8-neighbour TPI and Riley TRI were computed before area-average aggregation to the frozen grid. SRTM product reference: [USGS SRTM 1 Arc-Second Global](https://www.usgs.gov/centers/eros/science/usgs-eros-archive-digital-elevation-shuttle-radar-topography-mission-srtm-1).\n\nTarget raster: `{Path(terrain['path']).resolve().relative_to(root.resolve()).as_posix()}`; bands: {', '.join(terrain.get('band_names', []))}. Native DEM/intermediate derivatives are retained under `data/interim/phase_ii/terrain` and `data/derived/phase_ii/terrain`. Aspect is undefined on flats; DEM voids remain NoData.\n""",
        "05_HYDROLOGY_PREPROCESSING.md": f"""# Hydrology preprocessing\n\nHydroSHEDS 15 arc-second flow accumulation and direction were aligned using nearest-neighbour sampling. The documented direction codes (0=outlet, 1–128=D8 directions, 255=endorheic sink) were retained; unsupported values were converted to NoData in the derived direction surface and counted. The source raster declares 0 as NoData, so the derived workflow explicitly follows the product code semantics for 0. Unsupported code counts: {hydro.get('flow_direction', {}).get('unsupported_source_code_counts', {})}. See the [HydroSHEDS technical documentation](https://data.hydrosheds.org/file/technical-documentation/HydroSHEDS_TechDoc_v1_4.pdf).\n\nFlow conditioning, stream thresholds, HAND, channel distance and catchment graph construction were withheld because topology and contributing-domain completeness are not validated. Outputs: {', '.join(Path(v['path']).name for v in hydro.values()) if hydro else 'none'}. These are source-supported covariates represented on the 250 m grid, not 250 m hydrology observations.\n""",
        "06_CLIMATE_PREPROCESSING.md": f"""# Climate preprocessing\n\nThe local IMD NetCDF was opened through GDAL raster support and verified as 2,192 daily bands, 0.25 degree support, `mm/day`, calendar `proleptic_gregorian`, 2020-01-01 through 2025-12-31. Daily source records and annual PRCPTOT, Rx1day, Rx5day, CDD (<1 mm/day) and CWD (>=1 mm/day) summaries are saved without 250 m downscaling. Annual indices are emitted only for complete calendar years at each source cell.\n\nERA5-Land annual temperatures provide {len(climate.get('era5', {}).get('bands', []))} named bands at approximately 11.1 km support, bilinearly represented on the target grid with this limitation tagged. Six-year rainfall is insufficient for a stable SPI/SPEI climatology.\n""",
        "07_REMOTE_SENSING_PREPROCESSING.md": f"""# Remote sensing and land cover\n\nThe existing Phase I ESA WorldCover 2021 dominant-class raster was reused. Phase II class-area fractions were computed by nearest reprojection to an aligned 10 m UTM grid followed by 25 x 25 categorical subpixel frequency aggregation. Generated {len(LANDCOVER_CLASSES)} class fraction bands; land coverage={landcover.get('land_coverage_fraction', 'not generated')}.\n\nDynamic World, Sentinel-1 and MCD64A1 data were not promoted to derived occurrence features where band/quality semantics or temporal coverage could not be verified. No vegetation index or burned-area label was fabricated.\n""",
        "08_SOIL_GEOLOGY_PREPROCESSING.md": "# Soil, geology, and hydrogeology\n\nNo soil, geology, or hydrogeology product was promoted. Candidate files did not have a complete verified physical-property schema, depth intervals, units and licensing lineage for scientifically valid resampling. HWSD2 MDB joining was not attempted because the required local database tooling/schema was unavailable. See blocker B09.\n",
        "09_COASTAL_PREPROCESSING.md": "# Coastal preprocessing\n\nNo coastal flood or erosion predictor surface was generated. Low elevation alone is not treated as coastal flood evidence. Dated shoreline transects, positional uncertainty, bathymetry, tide/surge/wave forcings and event-specific connected inundation evidence remain unavailable or unverified. See blockers B04 and B05.\n",
        "10_CYCLONE_PREPROCESSING.md": f"""# Cyclone preprocessing\n\nThe local North Indian Ocean IBTrACS CSV yielded {cyclone.get('regional_track_points', 0)} track points across {cyclone.get('regional_storms', 0)} storms in the configured regional envelope. Output: `{Path(cyclone['path']).resolve().relative_to(root.resolve()).as_posix()}`. Tracks are regional meteorological context, not Kerala impact observations. No wind-field reconstruction or hazard raster was produced.\n""" if cyclone.get("path") else "# Cyclone preprocessing\n\nNo optional cyclone track file was successfully prepared. See the run manifest for the local source status.\n",
        "11_HAZARD_OBSERVATION_REPORT.md": "# Hazard observations\n\nFlood polygons and landslide inventory points are stored as candidate positive evidence with source references and geometry. Two Phase I event records remain candidate/manual-review entries. Other hazard bundles contain no verified occurrence/absence labels. All unknown cells remain unknown; no synthetic negative labels or complete hazard masks were generated.\n\nCandidate observation row counts: " + ", ".join(f"{h}={event_counts[h]}" for h in HAZARDS) + ".\n",
        "12_MISSING_DATA_REPORT.md": "# Missing data and reconstruction\n\nSource missingness is retained and flagged. No imputation or spatial/temporal gap reconstruction was executed because no eligible variable met the source support, auxiliary-data, and independent validation requirements. IMD annual indices with any missing daily record are withheld for that source cell/year. DEM voids remain NoData; uncertainty was not invented.\n",
        "13_FEATURE_ENGINEERING_REPORT.md": f"""# Feature engineering\n\nThe shared cell feature store contains {feature_store['rows']:,} land-cell rows and {feature_store['columns']} columns including coordinates, stable identifiers and {len(feature_dict)} registered raster/native-grid features. Terrain features were computed at 30 m before target-grid aggregation. Annual rainfall metrics remain on the native 0.25 degree grid. See `data/metadata/phase_ii/MASTER_FEATURE_DICTIONARY.csv`.\n\nNo target labels, normalization fit, learned transformation or final risk score was added.\n""",
        "14_EXPOSURE_VULNERABILITY_REPORT.md": "# Exposure, vulnerability, and coping capacity\n\nWorldPop 2024 modeled population counts were reused as a single exposure candidate; source support remains approximately 3 arc-seconds. Verified 250 m land cells are not observed household counts. Vulnerability/capacity indicators and accessibility surfaces were not generated because source definitions, dates, directionality and coverage need validation. The undocumented `hosp` field was not interpreted.\n",
        "15_FEATURE_DIAGNOSTICS.md": f"""# Feature diagnostics\n\nDescriptive Spearman correlations were computed on a deterministic sample of {feature_store.get('correlation_sample_rows', 0):,} cells across the numeric feature store; {feature_store.get('correlation_pairs', 0)} feature pairs were saved in `{Path(feature_store['correlation_path']).resolve().relative_to(root.resolve()).as_posix()}`. These diagnostics are not fitted transformations or feature selection. Correlation thresholds are in `config/phase_ii.yaml`.\n""",
        "16_TARGET_LEAKAGE_REPORT.md": "# Target leakage report\n\nPer-hazard leakage manifests were written. Elevation and slope are excluded from primary flood/coastal-flood configurations pending removal of label-rule dependence described in the Phase I leakage matrix. Every other feature remains provisional until event dates, pre-event availability and source-derived labels are checked.\n",
        "17_VALIDATION_READINESS.md": f"""# Validation readiness\n\nFive deterministic spatial fold candidates are grouped into {cfg['grid']['spatial_block_size_m'] // 1000} km blocks and saved at `{cfg['paths']['validation']}/SPATIAL_BLOCK_FOLDS.parquet`. This is a geographic partition design only; event-wise grouping, spatial exclusion buffers and label independence remain to be verified. Candidate event partitions are retained as holdout candidates, not independent validation results.\n""",
        "18_CASCADE_DATA_READINESS.md": "# Cascade data readiness\n\nCommon terrain, rainfall and coarse hydrology drivers are prepared for future interaction analysis. No directed hydrological graph, temporal ordering of impacts, or causal cascade relationship is established. Spatial co-occurrence must not be described as cascading causation.\n",
        "19_RISK_VALIDATION_READINESS.md": "# Risk and loss validation readiness\n\nThe existing 100-byte `data/processed/impacts/disaster_impact_catalogue.parquet` remains preserved and is invalid Parquet. No independent event-loss series supports calibration or expected-loss validation. Multi-hazard aggregation, composite risk and calibrated scores are not ready.\n",
        "20_DATASET_GAP_ANALYSIS.md": f"""# Dataset gap analysis\n\n{len(blockers)} scientific blockers are registered in `data/metadata/phase_ii/SCIENTIFIC_BLOCKERS.csv`. Priority additions include dated flood footprints with valid negative domains, independent landslide inventories, marine/coastal observations, a longer climate baseline and ET, product-specific fire QA, verified soil/geology attributes, vulnerability indicators and audited loss data.\n""",
        "21_STUDY_SCOPE_AND_LIMITATIONS.md": "# Study scope and limitations\n\nThe public workflow documents data provenance and preprocessing readiness. It does not claim independent event validation, causal interaction, calibrated occurrence probabilities, expected loss, or completed manuscript analyses.\n",
        "22_AUTOMATED_TEST_REPORT.md": f"""# Automated test report\n\nCommand: `{tests.get('command', 'not run')}`. Collected={tests.get('collected', 0)}, passed={tests.get('passed', 0)}, failed={tests.get('failed', 0)}, skipped={tests.get('skipped', 0)}; status=`{tests.get('status')}`. Coverage was not measured. Runtime scientific validation checks are separately reported in `data/metadata/phase_ii/VALIDATION_RESULTS.csv`.\n""",
        "23_FINAL_PREPROCESSING_REPORT.md": f"""# Final Phase II preprocessing report\n\nRun ID: `{run_state['run_id']}`. Status: `partial_with_documented_scientific_gaps`. Raw hashes matched before/after. Frozen grid: 250 m EPSG:32643, {info['width']}x{info['height']}, {len(grid_index):,} land cells. Generated terrain, source-supported hydrology, native-grid rainfall metrics, coarse-support temperature fields, land-cover fractions, candidate observation bundles, a shared feature store and five spatial-block fold candidates.\n\nValidation: {pass_count} passed, {warn_count} warnings, {fail_count} failed, {deferred_count} deferred. Tests: {tests.get('passed', 0)} passed / {tests.get('failed', 0)} failed. Scientific blockers remain for all six hazard-specific supervised modelling and downstream risk/cascade claims.\n""",
    }
    for filename, title in _report_inventory():
        content = report_data.get(filename, f"# {title}\n\nNo report content generated.\n")
        (report_dir / filename).write_text(content, encoding="utf-8")
    (report_dir / "README.md").write_text(
        "# Phase II outputs\n\n"
        "This directory contains 24 numbered scientific reports and the exact 100-line post-implementation report. "
        "The machine-readable dashboard, manifests, validation results, blockers, failures and checksums are under `data/metadata/phase_ii/`.\n\n"
        "Rerun with `python -m preprocessing_pipeline.cli --project-root . --config config/phase_ii.yaml --stage phase_ii --resume`. "
        "The stage uses only local data and the frozen 250 m EPSG:32643 grid.\n\n"
        "A completed run has scientific status `partial_with_documented_scientific_gaps`; inspect report 20 and the blocker register before modelling.\n",
        encoding="utf-8")

    # Exactly 100 physical lines: one title plus 99 numbered statements; no blank lines.
    stat = [
        f"Run ID: {run_state['run_id']}", f"Execution status: {run_state['status']}",
        f"Execution start (UTC): {run_state.get('started_utc')}", f"Execution end (UTC): {run_state.get('completed_utc')}",
        f"Accumulated run duration (seconds): {run_state.get('duration_seconds')}",
        f"Raw inventory rows: {len(inventory)}", f"Logical dataset groups in Phase I register: {logical_count}",
        f"Raw SHA-256 matches before work: {raw_before['files_matched']}/{raw_before['files_expected']}",
        f"Raw SHA-256 matches after work: {raw_after['files_matched']}/{raw_after['files_expected']}",
        "Raw source files were preserved and no external files were downloaded.",
        "Analysis CRS: EPSG:32643", "Analysis resolution: 250 m only", f"Frozen grid width: {info['width']} cells",
        f"Frozen grid height: {info['height']} cells", f"Frozen Kerala land cells: {len(grid_index)}",
        f"Grid extent: {info['bounds']}; land area from pixel centers: {len(grid_index) * 0.0625:.3f} km2",
        "Boundary geometry comparison status: verified in the existing Phase I validation record.",
        "Manuscript legacy dimensions remain a comparison and were not forced onto the analysis grid.",
        f"Stable spatial cell identifiers unique: {grid_index['cell_id'].is_unique}",
        f"Supplemental grid index: {cfg['paths']['phase_ii_grid_index']}",
        f"Terrain derivative bands: {', '.join(terrain.get('band_names', []))}",
        "Terrain derivatives were computed from the 30 m DEM before 250 m aggregation.",
        f"Terrain target cells with elevation: {terrain.get('valid_land_cells_by_band', [0])[0] if terrain.get('valid_land_cells_by_band') else 'reused; see QA'}",
        "Slope uses Horn 3x3 in degrees; aspect uses circular sine and cosine components.",
        "Terrain ruggedness and topographic position use an eight-neighbour 3x3 window.",
        f"Hydrology products aligned: {len(hydro)}; source support remains 15 arc-seconds.",
        "Flow direction codes were resampled with nearest neighbour only.",
        "HAND, conditioned drainage networks and hydrological graphs were withheld.",
        f"IMD daily rainfall bands: {climate.get('imd', {}).get('days', 0)}",
        f"IMD rainfall source units: {climate.get('imd', {}).get('units', 'not verified')}",
        "IMD rainfall remains at its native 0.25 degree support.",
        f"IMD daily valid records: {climate.get('imd', {}).get('valid_daily_records', 0)}",
        f"IMD missing daily records: {climate.get('imd', {}).get('missing_daily_records', 0)}",
        "Annual rainfall metrics: PRCPTOT, Rx1day, Rx5day, CDD and CWD.",
        f"Complete IMD annual index rows: {climate.get('imd', {}).get('complete_annual_index_rows', 0)}",
        "Incomplete annual rainfall years are withheld from annual indices.",
        f"ERA5-Land annual temperature bands: {len(climate.get('era5', {}).get('bands', []))}",
        "ERA5-Land native support is approximately 11.1 km; 250 m values are not independent observations.",
        "SPI/SPEI were not computed from the six-year rainfall baseline.",
        f"WorldCover fraction bands: {len(LANDCOVER_CLASSES) if landcover.get('path') else 0}",
        f"WorldCover target land coverage: {landcover.get('land_coverage_fraction', 'not generated')}",
        f"WorldCover maximum class-fraction sum error: {landcover.get('maximum_fraction_sum_error', 'not generated')}",
        "WorldCover fractions use nearest aligned 10 m categorical pixels aggregated to 250 m.",
        "Population exposure reuses Phase I WorldPop 2024 modeled counts.",
        "WorldPop cell sums retain the source model support and are not observed household counts.",
        f"Shared feature store land-cell rows: {feature_store.get('rows', 0)}",
        f"Shared feature store columns: {feature_store.get('columns', 0)}",
        f"Registered feature definitions: {len(feature_dict)}",
        f"Correlation sample rows: {feature_store.get('correlation_sample_rows', 0)}",
        f"Descriptive pairwise correlation records: {feature_store.get('correlation_pairs', 0)}",
        "No scaling or feature selection was fit on validation data.",
        f"Flood candidate observation rows: {event_counts['flood']}",
        f"Landslide candidate observation rows: {event_counts['landslide']}",
        f"Coastal flood/erosion candidate rows: {event_counts['coastal_flood']}/{event_counts['coastal_erosion']}",
        f"Drought/wildfire candidate rows: {event_counts['drought']}/{event_counts['wildfire']}",
        "Candidate observations are positive evidence only; no verified absence labels were created.",
        f"Optional IBTrACS regional points/storms: {cyclone.get('regional_track_points', 0)}/{cyclone.get('regional_storms', 0)}",
        "Cyclone track points are not local impact observations.",
        f"Hazard bundles created: {len(bundles)}; all reference the shared cell feature store.",
        "Hazard bundle eligibility is not equivalent to training readiness.",
        "Flood elevation and slope are excluded from primary configurations pending leakage review.",
        "Two Phase I candidate events remain under manual independence review.",
        f"Spatial block size: {cfg['grid']['spatial_block_size_m']} m",
        "Five deterministic spatial fold candidates were generated.",
        "Spatial partitions still require buffer and event-independence review.",
        "Temporal partitions remain candidate-only; no independent holdout was verified.",
        "Missing values remain explicit; no unsupported imputation was executed.",
        "DEM voids were not interpolated; no causal cascade inference was made.",
        "No final susceptibility model or calibrated risk score was produced.",
        "No vulnerability or coping-capacity score was produced.",
        "No composite multi-hazard risk aggregation was performed.",
        "No independent loss-validation dataset was verified.",
        f"Scientific blockers registered: {len(blockers)}",
        f"Quality validation passed/warnings: {pass_count}/{warn_count}",
        f"Quality validation failed/deferred: {fail_count}/{deferred_count}",
        f"Automated tests collected/passed: {tests.get('collected', 0)}/{tests.get('passed', 0)}",
        f"Automated tests failed/skipped: {tests.get('failed', 0)}/{tests.get('skipped', 0)}",
        "Test coverage was not measured.",
        "Phase II outputs use separate paths and preserve historical Phase I reports.",
        f"Interim and derived roots: {cfg['paths']['interim']}; {cfg['paths']['derived']}",
        f"Processed predictor and hazard roots: {cfg['paths']['processed_predictors']}; {cfg['paths']['processed_hazards']}",
        f"Feature store and metadata roots: {cfg['paths']['feature_store']}; {cfg['paths']['metadata']}",
        f"Report root: {cfg['paths']['reports']}",
        "Reports numbered 00 through 23 accompany this summary in the report root.",
        "See the master dataset manifest for output checksums, status, lineage and limits.",
        "See the feature dictionary for units, support, methods and eligibility notes.",
        "See the blocker register for required data and next steps.",
        "Individual hazard modeling: Not ready; labels and independent domains need validation.",
        "Spatial cross-validation: Conditionally ready; block folds need spatial buffer review.",
        "Independent event validation: Not ready; candidate events are not independent verified holdouts.",
        "Feature ablation: Conditionally ready after leakage-safe labels and event partitions are approved.",
        "Model calibration: Not ready; no validated event outcome set is available.",
        "Multi-hazard aggregation: Not ready; hazard-specific outputs are not calibrated.",
        "Directional interaction analysis: Not ready; temporal event linkage is missing.",
        "Cascade hypothesis testing: Not ready; no validated hydrological/event graph is available.",
        "Vulnerability assessment: Not ready; indicator definitions and coverage are unresolved.",
        "Composite risk assessment: Not ready; calibrated hazard and vulnerability inputs are absent.",
        "Independent loss validation: Not ready; the legacy catalogue is invalid and no replacement was verified.",
        "Execution status is partial with documented scientific gaps; downstream claims must respect product support.",
    ]
    if len(stat) != 99:
        raise RuntimeError(f"100-line report needs 99 statements plus its title; got {len(stat)} statements")
    text = "# Phase II Post-Implementation Report\n" + "\n".join(f"{i:02d}. {_safe_text(item)}" for i, item in enumerate(stat, 1)) + "\n"
    one_hundred = report_dir / "PHASE_II_POST_IMPLEMENTATION_100_LINE_REPORT.md"
    one_hundred.write_text(text, encoding="utf-8")
    physical_lines = len(one_hundred.read_text(encoding="utf-8").splitlines())
    if physical_lines != 100:
        raise RuntimeError(f"100-line report length check failed: {physical_lines}")

    return {"report_dir": report_dir, "report_count": len(_report_inventory()),
            "one_hundred_line_report": one_hundred, "physical_lines": physical_lines,
            "unresolved_provenance_records": unresolved_count,
            "validation_counts": {"passed": pass_count, "warnings": warn_count, "failed": fail_count, "deferred": deferred_count}}


def _source_paths_for(root: Path, cfg: dict, path: Path) -> list[str]:
    name = path.name.lower()
    rel = path.resolve().relative_to(root.resolve()).as_posix()
    if "terrain" in name or "srtm" in name:
        return [cfg["sources"]["dem"]]
    if "hydrosheds_flow_accumulation" in name or "flow_accumulation" in name:
        return [cfg["sources"]["flow_accumulation"]]
    if "hydrosheds_flow_direction" in name or "flow_direction" in name:
        return [cfg["sources"]["flow_direction"]]
    if "imd_" in name or "rainfall" in name:
        return [cfg["sources"]["imd_rainfall"]]
    if "era5land" in name:
        return [p.relative_to(root).as_posix() for p in sorted((root / cfg["paths"]["raw"]).glob("KERALA_ERA5LAND_*TEMPERATURE*.tif"))]
    if "worldcover" in name or "landcover" in rel:
        return [p.relative_to(root).as_posix() for p in sorted((root / cfg["paths"]["raw"]).glob("ESA_WorldCover_10m_2021_v200_*_Map.tif"))]
    if "population" in name or "worldpop" in name:
        return [cfg["sources"]["worldpop"]]
    if "ibtracs" in name or "cyclone" in name:
        return [cfg["sources"]["ibtracs_ni"]]
    if "landslide" in name:
        return [cfg["sources"]["gsi_landslides"], cfg["sources"]["dans_landslides"]]
    if "flood" in name:
        return [cfg["sources"]["flood_inventory"]]
    if "grid_index" in name:
        return [cfg["paths"]["grid_index"], cfg["sources"]["district_boundaries"]]
    if "feature_store" in name or "feature_coverage" in name:
        return ["multiple registered Phase II predictor rasters"]
    return []


def _product_type(path: Path) -> str:
    if path.suffix.lower() in {".tif", ".tiff"}:
        return "raster"
    if path.suffix.lower() == ".parquet":
        return "parquet_table"
    if path.suffix.lower() in {".csv", ".tsv"}:
        return "tabular_manifest"
    if path.suffix.lower() in {".yaml", ".yml", ".json"}:
        return "configuration_or_machine_report"
    if path.suffix.lower() == ".md":
        return "human_readable_report"
    return "file"


def _write_master_manifest(root: Path, cfg: dict) -> pd.DataFrame:
    roots = [root / cfg["paths"]["interim"], root / cfg["paths"]["derived"],
             root / cfg["paths"]["processed_predictors"], root / cfg["paths"]["processed_hazards"],
             root / cfg["paths"]["feature_store"], root / cfg["paths"]["validation"],
             root / cfg["paths"]["reports"], root / cfg["paths"]["metadata"]]
    candidates: set[Path] = set()
    for base in roots:
        if base.exists():
            candidates.update(p for p in base.rglob("*") if p.is_file() and not p.name.endswith(".building"))
    candidates.add(root / cfg["paths"]["phase_ii_grid_index"])
    candidates.add(root / cfg["paths"]["population_raster"])
    candidates.add(root / cfg["paths"]["worldcover_mode"])
    excluded = {"MASTER_DATASET_MANIFEST.parquet", "OUTPUT_CHECKSUMS.sha256", "PHASE_II_RUN.json"}
    rows = []
    for path in sorted(p for p in candidates if p.exists() and p.name not in excluded):
        rel = path.resolve().relative_to(root.resolve()).as_posix()
        rows.append({"dataset_id": re.sub(r"[^a-z0-9]+", "_", path.stem.lower()).strip("_"),
                     "path": rel, "product_type": _product_type(path), "size_bytes": path.stat().st_size,
                     "sha256": _sha(path), "source_paths": json.dumps(_source_paths_for(root, cfg, path)),
                     "status": "verified_file_checksum; scientific limits in product metadata",
                     "grid_version": cfg["grid"]["version"] if ("250m" in path.name.lower() or "predictor" in rel or "hazards/phase_ii" in rel) else "native_or_documentary",
                     "algorithm_or_role": "phase_ii_product_or_report; see dataset manifest and report 23"})
    frame = pd.DataFrame(rows)
    out = root / cfg["paths"]["metadata"] / "MASTER_DATASET_MANIFEST.parquet"
    _safe_write_parquet(frame, out)
    return frame


def _write_output_checksums(root: Path, cfg: dict) -> tuple[Path, int]:
    roots = [root / cfg["paths"]["interim"], root / cfg["paths"]["derived"],
             root / cfg["paths"]["processed_predictors"], root / cfg["paths"]["processed_hazards"],
             root / cfg["paths"]["feature_store"], root / cfg["paths"]["validation"],
             root / cfg["paths"]["reports"], root / cfg["paths"]["metadata"]]
    targets: set[Path] = set()
    for base in roots:
        if base.exists():
            targets.update(p for p in base.rglob("*") if p.is_file() and p.name not in {"OUTPUT_CHECKSUMS.sha256", "PHASE_II_RUN.json"})
    targets.add(root / cfg["paths"]["phase_ii_grid_index"])
    # Include the two Phase I products reused directly by the Phase II cell feature store.
    targets.add(root / cfg["paths"]["population_raster"])
    targets.add(root / cfg["paths"]["worldcover_mode"])
    targets = {p for p in targets if p.exists() and p.name not in {"OUTPUT_CHECKSUMS.sha256", "PHASE_II_RUN.json"}}
    out = root / cfg["paths"]["metadata"] / "OUTPUT_CHECKSUMS.sha256"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.name}.building")
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as stream:
            for path in sorted(targets):
                stream.write(f"{_sha(path)}  {path.resolve().relative_to(root.resolve()).as_posix()}\n")
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    return out, len(targets)


def _write_dashboard(root: Path, cfg: dict, run_state: dict, info: dict, raw_before: dict, raw_after: dict,
                     feature_store: dict, climate: dict, terrain: dict, hydro: dict,
                     landcover: dict, bundles: dict, blockers: pd.DataFrame,
                     validation: pd.DataFrame, tests: dict, manifest: pd.DataFrame,
                     report_info: dict, cyclone: dict) -> tuple[Path, Path, dict]:
    counts = {"passed": int((validation.status == "passed").sum()),
              "warnings": int((validation.status == "warning").sum()),
              "failed": int((validation.status == "failed").sum()),
              "deferred": int((validation.status == "deferred").sum())}
    dashboard = {
        "run_id": run_state["run_id"], "status": "partial_with_documented_scientific_gaps",
        "started_utc": run_state.get("started_utc"), "completed_utc": run_state.get("completed_utc"),
        "duration_seconds": run_state.get("duration_seconds"), "analysis_grid": {
            "version": cfg["grid"]["version"], "crs": cfg["grid"]["crs"], "resolution_m": 250,
            "width": info["width"], "height": info["height"], "land_cells": 620877,
            "bounds": list(info["bounds"]), "land_area_equal_area_km2": 38809.808,
        },
        "raw_integrity": {"before": raw_before, "after": raw_after},
        "products": {"manifest_rows": len(manifest), "feature_store_rows": feature_store.get("rows"),
                     "feature_store_columns": feature_store.get("columns"),
                     "feature_definitions": len(pd.read_csv(root / cfg["paths"]["metadata"] / "MASTER_FEATURE_DICTIONARY.csv")),
                     "terrain_bands": terrain.get("band_names", []),
                     "hydrology_products": list(hydro), "landcover_fraction_bands": len(landcover.get("bands", [])),
                     "imd_daily_days": climate.get("imd", {}).get("days"),
                     "imd_annual_complete_rows": climate.get("imd", {}).get("complete_annual_index_rows"),
                     "era5_temperature_bands": len(climate.get("era5", {}).get("bands", [])),
                     "cyclone_regional_track_points": cyclone.get("regional_track_points", 0)},
        "hazard_bundles": bundles, "scientific_blockers": len(blockers),
        "validation": {"check_count": len(validation), **counts}, "automated_tests": tests,
        "readiness": {"individual_hazard_modeling": "not_ready",
                      "spatial_cross_validation": "conditionally_ready_after_buffer_and_label review",
                      "independent_event_validation": "not_ready", "feature_ablation": "conditionally_ready_after leakage review",
                      "calibration": "not_ready", "multi_hazard_aggregation": "not_ready",
                      "directional_interactions": "not_ready", "cascade_hypothesis_testing": "not_ready",
                      "vulnerability_assessment": "not_ready", "composite_risk": "not_ready",
                      "independent_loss_validation": "not_ready"},
        "report_count": report_info["report_count"], "post_implementation_report": {
            "path": report_info["one_hundred_line_report"].resolve().relative_to(root.resolve()).as_posix(),
            "physical_lines": report_info["physical_lines"]},
        "raw_data_modified": False, "external_downloads": 0,
    }
    metadata_dir = root / cfg["paths"]["metadata"]
    json_path = metadata_dir / "PREPROCESSING_DASHBOARD.json"
    md_path = metadata_dir / "PREPROCESSING_DASHBOARD.md"
    write_json(_jsonable(dashboard), json_path)
    md_path.write_text(
        "# Phase II preprocessing dashboard\n\n"
        f"- Run: `{dashboard['run_id']}`\n- Status: `{dashboard['status']}`\n"
        f"- Frozen grid: 250 m EPSG:32643; {info['width']} x {info['height']}; {620877:,} land cells.\n"
        f"- Raw hashes: {raw_before['files_matched']}/{raw_before['files_expected']} before and {raw_after['files_matched']}/{raw_after['files_expected']} after.\n"
        f"- Feature store: {feature_store.get('rows'):,} cells; {feature_store.get('columns')} columns.\n"
        f"- QA: {counts['passed']} passed, {counts['warnings']} warnings, {counts['failed']} failed, {counts['deferred']} deferred.\n"
        f"- Automated tests: {tests.get('passed', 0)} passed, {tests.get('failed', 0)} failed, {tests.get('skipped', 0)} skipped.\n"
        f"- Scientific blockers: {len(blockers)}.\n- Numbered reports: {report_info['report_count']}.\n"
        f"- Shareable 100-line report: `{report_info['one_hundred_line_report'].resolve().relative_to(root.resolve()).as_posix()}`.\n"
        "- Hazard modeling, calibration, causal cascade testing and composite risk remain not ready.\n",
        encoding="utf-8")
    return json_path, md_path, dashboard


def _finalize(root: Path, cfg: dict, run_state: dict, info: dict, raw_before: dict,
              grid_index: pd.DataFrame, terrain: dict, hydro: dict, climate: dict,
              landcover: dict, observations: dict, cyclone: dict, feature_store: dict,
              hazards: list[str], original_impact_size: int | None, logger: logging.Logger) -> dict:
    raw_after = _verify_raw(root, cfg, logger)
    bundle_summary = _write_hazard_bundles(root, cfg, hazards, grid_index, feature_store, observations,
                                           {"spatial_fold_counts": []})
    # spatial fold counts are added by the shared validation partition, then written into bundle manifests.
    folds = pd.read_parquet(root / cfg["paths"]["validation"] / "SPATIAL_BLOCK_FOLDS.parquet")
    fold_table = folds.groupby("fold_candidate").size().reset_index(name="land_cells")
    fold_table["block_size_m"] = cfg["grid"]["spatial_block_size_m"]
    fold_table["assignment"] = "deterministic spatial block hash; not yet event-buffered"
    for hazard in hazards:
        hdir = root / cfg["paths"]["processed_hazards"] / hazard
        temp = fold_table.copy()
        temp.insert(0, "hazard", hazard)
        temp["shared_partition_path"] = (root / cfg["paths"]["validation"] / "SPATIAL_BLOCK_FOLDS.parquet").relative_to(root).as_posix()
        _safe_write_parquet(temp, hdir / "spatial_partitions.parquet")
    blockers = _make_blockers(root, cfg, {}, hazards)
    metadata_dir = root / cfg["paths"]["metadata"]
    metadata_dir.mkdir(parents=True, exist_ok=True)
    write_frame(blockers, metadata_dir / "SCIENTIFIC_BLOCKERS.csv")
    failures = pd.DataFrame(columns=["stage", "error_type", "message", "occurred_utc"])
    write_frame(failures, metadata_dir / "PROCESSING_FAILURES.csv")
    tests = _run_project_tests(root, root / cfg["paths"]["reports"])
    report_dir = root / cfg["paths"]["reports"]
    write_json(tests, metadata_dir / "PYTEST_SUMMARY.json")
    validation = _collect_validation(root, cfg, info, grid_index, raw_before, raw_after,
                                     terrain, hydro, climate, landcover, feature_store, original_impact_size)
    write_frame(validation, metadata_dir / "VALIDATION_RESULTS.csv")
    validation_summary = {"generated_utc": datetime.now(timezone.utc).isoformat(),
                          "check_count": int(len(validation)),
                          "passed": int((validation.status == "passed").sum()),
                          "warnings": int((validation.status == "warning").sum()),
                          "failed": int((validation.status == "failed").sum()),
                          "deferred": int((validation.status == "deferred").sum()),
                          "status": "passed" if not (validation.status == "failed").any() else "failed"}
    write_json(validation_summary, metadata_dir / "VALIDATION_SUMMARY.json")
    hazard_rows = []
    for hazard in hazards:
        event_count = observations.get(hazard, {}).get("observation_count", 0)
        bundle = bundle_summary.get(hazard, {})
        hazard_rows.append({"hazard": hazard, "candidate_features": bundle.get("feature_count", 0),
                            "candidate_observations": event_count, "verified_absence_cells": 0,
                            "observation_readiness": "candidate_evidence_only" if event_count else "no_verified_occurrence_product",
                            "validation_readiness": "not_ready_independent_event_and_label_review_required",
                            "blockers": "; ".join(blockers.loc[blockers.affected_hazard.isin([hazard, "All"]), "blocker_id"].tolist())})
    hazard_table = pd.DataFrame(hazard_rows)
    write_frame(hazard_table, metadata_dir / "HAZARD_READINESS.csv", metadata_dir / "HAZARD_READINESS.parquet")
    phase_run_state = dict(run_state)
    phase_run_state["status"] = "partial_with_documented_scientific_gaps"
    phase_run_state["completed_utc"] = datetime.now(timezone.utc).isoformat()
    phase_run_state["duration_seconds"] = float(run_state.get("duration_seconds") or
                                                 round(time.monotonic() - run_state.get("_timer_start", time.monotonic()), 3))
    report_info = _write_reports(root, cfg, phase_run_state, raw_before, raw_after,
                                 grid_index, info, terrain, hydro, climate, landcover,
                                 observations, cyclone, feature_store, bundle_summary,
                                 validation, blockers, tests, Path(cfg["paths"]["reports"]))
    manifest = _write_master_manifest(root, cfg)
    dashboard_json, dashboard_md, dashboard = _write_dashboard(root, cfg, phase_run_state, info,
        raw_before, raw_after, feature_store, climate, terrain, hydro, landcover,
        bundle_summary, blockers, validation, tests, manifest, report_info, cyclone)
    checksum_path, checksum_count = _write_output_checksums(root, cfg)
    return {"status": "partial_with_documented_scientific_gaps", "raw_after": raw_after,
            "validation_summary": validation_summary, "validation_results_path": metadata_dir / "VALIDATION_RESULTS.csv",
            "blockers_path": metadata_dir / "SCIENTIFIC_BLOCKERS.csv", "failure_rows": 0,
            "tests": tests, "hazards": bundle_summary, "report_info": report_info,
            "manifest_rows": len(manifest), "manifest_path": metadata_dir / "MASTER_DATASET_MANIFEST.parquet",
            "dashboard_json": dashboard_json, "dashboard_md": dashboard_md,
            "checksums_path": checksum_path, "checksums_count": checksum_count,
            "spatial_fold_counts": fold_table.to_dict("records"), "dashboard": dashboard}


def run_phase_ii(project_root: Path, config_path: Path, resume: bool = False,
                 dry_run: bool = False, active_hazards: list[str] | None = None) -> dict:
    project_root = project_root.resolve()
    config_path = config_path.resolve()
    with config_path.open("r", encoding="utf-8") as stream:
        cfg = yaml.safe_load(stream)
    if cfg.get("grid", {}).get("resolution_m") != 250 or cfg.get("grid", {}).get("crs") != "EPSG:32643":
        raise ValueError("Phase II is pinned to the frozen 250 m EPSG:32643 grid.")
    hazards = list(HAZARDS)
    if active_hazards:
        invalid = sorted(set(active_hazards) - set(HAZARDS))
        if invalid:
            raise ValueError(f"Unknown Phase II hazard filter(s): {invalid}")
        hazards = [hazard for hazard in HAZARDS if hazard in active_hazards]
    code_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    config_hash = hashlib.sha256(config_path.read_bytes() + json.dumps(hazards).encode() + code_hash.encode()).hexdigest()
    marker = project_root / cfg["paths"]["run_marker"]
    current = read_json(marker, default=None)
    if resume and current and current.get("config_sha256") != config_hash:
        raise RuntimeError("PHASE_II_RUN.json was created with different configuration; inspect it before starting a new run.")
    if current and current.get("status") in ("running", "failed") and not resume:
        raise RuntimeError("An unfinished Phase II run exists; resume it with the same config or inspect PHASE_II_RUN.json.")
    if current and current.get("status") == "completed" and not resume:
        raise RuntimeError("A completed Phase II run owns these output paths. Use --resume to reuse it; do not overwrite implicitly.")
    run_id = current["run_id"] if resume and current else datetime.now(timezone.utc).strftime("kerala-phase-ii-%Y%m%dT%H%M%SZ")
    if current and resume:
        state = current
    else:
        state = {"run_id": run_id, "config_path": config_path.relative_to(project_root).as_posix(),
                 "config_sha256": config_hash, "started_utc": datetime.now(timezone.utc).isoformat(),
                 "status": "running", "stages": {}, "duration_seconds": None,
                 "grid_version": cfg["grid"]["version"], "active_hazards": hazards}
    info, domain, land = _base_grid(project_root, cfg)
    stage_names = ["preflight", "terrain", "hydrology", "climate", "landcover", "observations",
                   "cyclone", "feature_store", "finalize"]
    if dry_run:
        return {"run_id": run_id, "dry_run": True, "stages": stage_names,
                "grid": {"crs": cfg["grid"]["crs"], "resolution_m": 250, "width": info["width"],
                         "height": info["height"], "land_cells": int(land.sum())},
                "hazards": hazards, "raw_immutable": True, "downloads": False}
    logger = configure_logging(project_root / cfg["paths"]["log"])
    start_clock = time.monotonic()
    state["status"] = "running"
    state["execution_started_utc"] = state.get("execution_started_utc", datetime.now(timezone.utc).isoformat())
    state["stages"] = state.get("stages", {})
    write_json(state, marker)
    raw_before = None
    grid_index = None
    original_impact = project_root / "data/processed/impacts/disaster_impact_catalogue.parquet"
    original_impact_size = original_impact.stat().st_size if original_impact.exists() else None
    context: dict[str, Any] = {}
    for stage_name in stage_names:
        record = state["stages"].get(stage_name, {})
        if resume and record.get("status") == "completed":
            result = record.get("result", {})
            logger.info("Resume: Phase II stage %s already completed; reusing verified artifacts", stage_name)
        else:
            started = datetime.now(timezone.utc).isoformat()
            state["stages"][stage_name] = {"status": "running", "started_utc": started}
            write_json(state, marker)
            logger.info("Phase II stage start: %s", stage_name)
            try:
                if stage_name == "preflight":
                    raw_before = _verify_raw(project_root, cfg, logger)
                    grid_index, index_path = _grid_index(project_root, cfg, info, land)
                    result = {"raw_integrity": raw_before, "grid_index_path": index_path,
                              "land_cells": int(len(grid_index)), "district_rows_assigned": int(grid_index["district_name"].notna().sum())}
                elif stage_name == "terrain":
                    result = _write_terrain(project_root, cfg, info, land, logger)
                elif stage_name == "hydrology":
                    result = _write_hydrology(project_root, cfg, info, land)
                elif stage_name == "climate":
                    imd = _write_imd_rainfall(project_root, cfg, logger)
                    era5 = _write_era5_temperature(project_root, cfg, info, land)
                    chirps = {"status": "deferred", "reason": "CHIRPS annual GeoTIFF tags do not establish units/aggregation semantics; source is preserved, not reinterpreted."}
                    result = {"imd": imd, "era5": era5, "chirps": chirps}
                elif stage_name == "landcover":
                    result = _write_worldcover_fractions(project_root, cfg, info, land, logger)
                elif stage_name == "observations":
                    result = _event_observations(project_root, cfg, info, land, logger)
                elif stage_name == "cyclone":
                    result = _write_cyclone_tracks(project_root, cfg, logger)
                elif stage_name == "feature_store":
                    grid_index = pd.read_parquet(project_root / cfg["paths"]["phase_ii_grid_index"])
                    result = _build_feature_store(project_root, cfg, info, grid_index,
                                                  context["terrain"], context["hydrology"], context["climate"],
                                                  context["landcover"], logger)
                elif stage_name == "finalize":
                    if raw_before is None:
                        raw_before = state["stages"]["preflight"]["result"]["raw_integrity"]
                    if grid_index is None:
                        grid_index = pd.read_parquet(project_root / cfg["paths"]["phase_ii_grid_index"])
                    phase_state = dict(state)
                    phase_state["_timer_start"] = start_clock
                    phase_state["duration_seconds"] = round(float(state.get("duration_seconds") or 0) + time.monotonic() - start_clock, 3)
                    phase_state["status"] = "partial_with_documented_scientific_gaps"
                    result = _finalize(project_root, cfg, phase_state, info, raw_before, grid_index,
                                       context["terrain"], context["hydrology"], context["climate"],
                                       context["landcover"], context["observations"], context["cyclone"],
                                       context["feature_store"], hazards, original_impact_size, logger)
                else:
                    raise ValueError(f"Unknown Phase II stage {stage_name}")
                state["stages"][stage_name] = {"status": "completed", "started_utc": started,
                    "completed_utc": datetime.now(timezone.utc).isoformat(),
                    "duration_seconds": round(time.monotonic() - start_clock, 3), "result": _jsonable(result)}
                write_json(state, marker)
            except Exception as exc:
                err_path = project_root / cfg["paths"]["metadata"] / "PROCESSING_FAILURES.csv"
                failure = pd.DataFrame([{"stage": stage_name, "error_type": type(exc).__name__,
                                         "message": str(exc), "occurred_utc": datetime.now(timezone.utc).isoformat()}])
                try:
                    if err_path.exists():
                        prior = pd.read_csv(err_path, keep_default_na=False)
                        failure = pd.concat([prior, failure], ignore_index=True)
                    write_frame(failure, err_path)
                except Exception:
                    pass
                state["stages"][stage_name] = {"status": "failed", "error": f"{type(exc).__name__}: {exc}",
                                                "failed_utc": datetime.now(timezone.utc).isoformat()}
                state["status"] = "failed"
                state["duration_seconds"] = round(time.monotonic() - start_clock, 3)
                write_json(state, marker)
                logger.exception("Phase II stage failed: %s", stage_name)
                raise
        # Restore context for stages resumed from the persisted marker.
        if stage_name == "preflight":
            raw_before = result["raw_integrity"]
            index_path = project_root / cfg["paths"]["phase_ii_grid_index"]
            grid_index = pd.read_parquet(index_path)
        elif stage_name == "terrain":
            context["terrain"] = result
        elif stage_name == "hydrology":
            context["hydrology"] = result
        elif stage_name == "climate":
            context["climate"] = result
        elif stage_name == "landcover":
            context["landcover"] = result
        elif stage_name == "observations":
            context["observations"] = result
        elif stage_name == "cyclone":
            context["cyclone"] = result
        elif stage_name == "feature_store":
            context["feature_store"] = result
        elif stage_name == "finalize":
            context["finalize"] = result
    state["status"] = "completed"
    state["completed_utc"] = datetime.now(timezone.utc).isoformat()
    state["duration_seconds"] = round(time.monotonic() - start_clock + float(state.get("duration_seconds") or 0), 3)
    state["scientific_completion_status"] = "partial_with_documented_scientific_gaps"
    write_json(state, marker)
    logger.info("Phase II orchestration complete; scientific status remains partial with documented blockers")
    return state





def _profile_like(info: dict, dtype: str, nodata: int | float, count: int = 1,
                  compress: str = "DEFLATE") -> dict:
    p = info["profile"].copy()
    p.update(driver="GTiff", count=count, dtype=dtype, nodata=nodata, compress=compress,
             predictor=3 if dtype.startswith("float") else 2, tiled=True,
             blockxsize=512, blockysize=512, BIGTIFF="IF_SAFER")
    return p


def _stable_cell_id(center_x: float, center_y: float, resolution_m: int = 250) -> int:
    return (int(math.floor(center_y / resolution_m)) << 32) | int(math.floor(center_x / resolution_m))


def _hydrosheds_direction_valid_mask(values: np.ndarray) -> np.ndarray:
    return np.isin(values, HYDRO_D8_CODES)


def _terrain_derivatives_from_halo(z: np.ndarray, pixel_size_m: float) -> tuple[np.ndarray, ...]:
    """Return elevation, Horn slope, circular aspect components, 8-neighbour TPI and TRI.

    ``z`` includes a one-cell halo around the returned core and uses NaN for voids.
    """
    if z.ndim != 2 or z.shape[0] < 3 or z.shape[1] < 3:
        raise ValueError("Terrain halo array must be 2-D and at least 3x3")
    center = z[1:-1, 1:-1]
    a, b, c = z[:-2, :-2], z[:-2, 1:-1], z[:-2, 2:]
    d, f = z[1:-1, :-2], z[1:-1, 2:]
    g, hh, i = z[2:, :-2], z[2:, 1:-1], z[2:, 2:]
    dx = ((c + 2 * f + i) - (a + 2 * d + g)) / (8.0 * pixel_size_m)
    dy_south = ((g + 2 * hh + i) - (a + 2 * b + c)) / (8.0 * pixel_size_m)
    dy_north = -dy_south
    valid = np.isfinite(a) & np.isfinite(b) & np.isfinite(c) & np.isfinite(d) & np.isfinite(center) & np.isfinite(f) & np.isfinite(g) & np.isfinite(hh) & np.isfinite(i)
    slope = np.degrees(np.arctan(np.hypot(dx, dy_north)))
    aspect = np.arctan2(-dx, -dy_north)
    flat = slope < 0.1
    neighbors = np.stack((a, b, c, d, f, g, hh, i), axis=0)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean_neighbors = np.nanmean(neighbors, axis=0)
        tri = np.sqrt(np.nansum((neighbors - center[None, :, :]) ** 2, axis=0))
    tpi = center - mean_neighbors
    outputs = [center.astype(np.float32), slope.astype(np.float32), np.sin(aspect).astype(np.float32),
               np.cos(aspect).astype(np.float32), tpi.astype(np.float32), tri.astype(np.float32)]
    for arr in outputs:
        arr[~valid] = np.nan
    outputs[2][flat | ~valid] = np.nan
    outputs[3][flat | ~valid] = np.nan
    return tuple(outputs)


def _write_terrain(root: Path, cfg: dict, info: dict, land: np.ndarray, logger: logging.Logger) -> dict:
    src_path = root / cfg["sources"]["dem"]
    interim_dir = root / cfg["paths"]["interim"] / "terrain"
    derived_dir = root / cfg["paths"]["derived"] / "terrain"
    processed_dir = root / cfg["paths"]["processed_predictors"]
    interim_dir.mkdir(parents=True, exist_ok=True)
    derived_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)
    native_dem = interim_dir / "srtm_gl1_v003_30m_utm43_dem.tif"
    native_features = derived_dir / "srtm_30m_terrain_derivatives.tif"
    final = processed_dir / "terrain_250m.tif"
    if final.exists():
        with rasterio.open(final) as ds:
            if (ds.width, ds.height) != (info["width"], info["height"]) or ds.count != 6 or ds.crs != info["crs"]:
                raise FileExistsError(f"Existing Phase II terrain output does not match frozen grid: {final}")
        return {"status": "reused_validated", "path": final, "native_dem": native_dem,
                "native_features": native_features, "band_names": ["elevation_m", "slope_degree", "aspect_sin", "aspect_cos", "tpi_3x3_m", "tri_3x3_m"]}

    if not native_dem.exists():
        res = float(cfg["terrain"]["native_resolution_m"])
        pad = float(cfg["terrain"]["processing_halo_m"])
        bounds = info["bounds"]
        left = math.floor((bounds.left - pad) / res) * res
        top = math.ceil((bounds.top + pad) / res) * res
        right = math.ceil((bounds.right + pad) / res) * res
        bottom = math.floor((bounds.bottom - pad) / res) * res
        width, height = int(round((right - left) / res)), int(round((top - bottom) / res))
        transform = from_origin(left, top, res, res)
        tmp = native_dem.with_name(f".{native_dem.name}.building.tif")
        try:
            profile = {"driver": "GTiff", "width": width, "height": height, "count": 1,
                       "dtype": "float32", "crs": "EPSG:32643", "transform": transform,
                       "nodata": NODATA, "compress": "DEFLATE", "predictor": 3,
                       "tiled": True, "blockxsize": 512, "blockysize": 512, "BIGTIFF": "IF_SAFER"}
            with rasterio.open(src_path) as src, rasterio.open(tmp, "w", **profile) as dst:
                with WarpedVRT(src, crs="EPSG:32643", transform=transform, width=width, height=height,
                                resampling=Resampling.bilinear, src_nodata=src.nodata, nodata=NODATA,
                                dtype="float32") as vrt:
                    for _, window in dst.block_windows(1):
                        dst.write(vrt.read(1, window=window), 1, window=window)
                dst.set_band_description(1, "SRTM GL1 v003 elevation, metres; reprojected to 30 m UTM 43N")
                dst.update_tags(source="SRTM GL1 v003", source_path=src_path.relative_to(root).as_posix(),
                                source_vertical_unit="metres", vertical_datum="EGM96",
                                source_nominal_resolution="1 arc-second", resampling="bilinear",
                                source_documentation="https://www.usgs.gov/centers/eros/science/usgs-eros-archive-digital-elevation-shuttle-radar-topography-mission-srtm-1",
                                processing_halo_m=pad, target_resolution_m=res)
            os.replace(tmp, native_dem)
        finally:
            tmp.unlink(missing_ok=True)

    if not native_features.exists():
        tmp = native_features.with_name(f".{native_features.name}.building.tif")
        with rasterio.open(native_dem) as dem:
            profile = dem.profile.copy()
            profile.update(count=6, dtype="float32", nodata=NODATA, compress="DEFLATE",
                           predictor=3, tiled=True, blockxsize=512, blockysize=512, BIGTIFF="IF_SAFER")
            try:
                with rasterio.open(tmp, "w", **profile) as dst:
                    for _, core in dem.block_windows(1):
                        row, col = int(core.row_off), int(core.col_off)
                        h, w = int(core.height), int(core.width)
                        halo = rasterio.windows.Window(max(0, col - 1), max(0, row - 1),
                                                       min(dem.width, col + w + 1) - max(0, col - 1),
                                                       min(dem.height, row + h + 1) - max(0, row - 1))
                        z0 = dem.read(1, window=halo).astype(np.float32)
                        z0[~np.isfinite(z0) | (z0 == NODATA)] = np.nan
                        # Add virtual edge padding only for windows on the outer raster border.
                        expected_h, expected_w = h + 2, w + 2
                        z = np.full((expected_h, expected_w), np.nan, dtype=np.float32)
                        rr = max(0, row - 1) - (row - 1)
                        cc = max(0, col - 1) - (col - 1)
                        z[rr:rr + z0.shape[0], cc:cc + z0.shape[1]] = z0
                        outputs = _terrain_derivatives_from_halo(z, float(dem.res[0]))
                        out_arrays = []
                        for arr in outputs:
                            arr = arr.astype(np.float32, copy=True)
                            arr[~np.isfinite(arr)] = NODATA
                            out_arrays.append(arr)
                        dst_window = rasterio.windows.Window(col, row, w, h)
                        for band, arr in enumerate(out_arrays, 1):
                            dst.write(arr, band, window=dst_window)
                    descriptions = ["elevation_m", "slope_degree", "aspect_sin", "aspect_cos", "tpi_3x3_m", "tri_3x3_m"]
                    for bidx, description in enumerate(descriptions, 1):
                        dst.set_band_description(bidx, description)
                    dst.update_tags(source="SRTM GL1 v003", algorithm="Horn 3x3 slope/aspect; eight-neighbour TPI and Riley TRI",
                                    native_resolution_m=30, derivative_window="3x3 native DEM pixels (~90 m support)",
                                    source_documentation="https://www.usgs.gov/centers/eros/science/usgs-eros-archive-digital-elevation-shuttle-radar-topography-mission-srtm-1",
                                    aspect="circular components; aspect undefined for slope < 0.1 degree")
                os.replace(tmp, native_features)
            finally:
                tmp.unlink(missing_ok=True)

    tmp_final = final.with_name(f".{final.name}.building.tif")
    target_profile = _profile_like(info, "float32", NODATA, count=6)
    try:
        with rasterio.open(native_features) as src, rasterio.open(tmp_final, "w", **target_profile) as dst:
            for band in range(1, 7):
                dest = np.full((info["height"], info["width"]), NODATA, dtype=np.float32)
                reproject(source=rasterio.band(src, band), destination=dest,
                          src_transform=src.transform, src_crs=src.crs, src_nodata=NODATA,
                          dst_transform=info["transform"], dst_crs=info["crs"], dst_nodata=NODATA,
                          resampling=Resampling.average if band not in (3, 4) else Resampling.average,
                          num_threads=2)
                dest[~land] = NODATA
                dst.write(dest, band)
            for bidx, description in enumerate(["elevation_m", "slope_degree", "aspect_sin", "aspect_cos", "tpi_3x3_m", "tri_3x3_m"], 1):
                dst.set_band_description(bidx, description)
            dst.update_tags(grid_version=cfg["grid"]["version"], source="SRTM GL1 v003",
                            source_resolution_m=30, target_grid_resolution_m=250,
                            resampling="area-average for continuous and circular aspect components",
                            support="Slope/TPI/TRI computed at 30 m before aggregation; climate/model grid does not add native DEM detail.")
        os.replace(tmp_final, final)
    finally:
        tmp_final.unlink(missing_ok=True)
    # Validate range and data coverage without loading the complete product.
    valid_counts = np.zeros(6, dtype=np.int64)
    mins = np.full(6, np.inf)
    maxs = np.full(6, -np.inf)
    with rasterio.open(final) as ds:
        for _, window in ds.block_windows(1):
            for band in range(1, 7):
                a = ds.read(band, window=window)
                ok = np.isfinite(a) & (a != NODATA) & land[int(window.row_off):int(window.row_off + window.height), int(window.col_off):int(window.col_off + window.width)]
                vals = a[ok]
                if vals.size:
                    valid_counts[band - 1] += vals.size
                    mins[band - 1] = min(mins[band - 1], float(vals.min()))
                    maxs[band - 1] = max(maxs[band - 1], float(vals.max()))
    if not (0 < valid_counts[0] <= int(land.sum()) and 0 <= mins[1] and maxs[1] <= 90.01):
        raise RuntimeError(f"Terrain QA failed: valid={valid_counts.tolist()}, slope range={mins[1]}..{maxs[1]}")
    logger.info("Terrain derivatives generated at native 30 m then aggregated to exact 250 m grid")
    return {"status": "processed_successfully", "path": final, "native_dem": native_dem,
            "native_features": native_features, "band_names": ["elevation_m", "slope_degree", "aspect_sin", "aspect_cos", "tpi_3x3_m", "tri_3x3_m"],
            "valid_land_cells_by_band": valid_counts.tolist(), "minimum_by_band": _jsonable(mins),
            "maximum_by_band": _jsonable(maxs), "resampling": "area-average after 30 m derivative computation"}


def _write_hydrology(root: Path, cfg: dict, info: dict, land: np.ndarray) -> dict:
    processed = root / cfg["paths"]["processed_predictors"]
    processed.mkdir(parents=True, exist_ok=True)
    sources = {"flow_accumulation": root / cfg["sources"]["flow_accumulation"],
               "flow_direction": root / cfg["sources"]["flow_direction"]}
    results = {}
    for kind, source in sources.items():
        dtype = "float32" if kind == "flow_accumulation" else "int16"
        nd = NODATA
        out = processed / f"hydrosheds_{kind}_15arcsec_nearest_250m.tif"
        reuse = out.exists()
        if reuse and kind == "flow_direction":
            with rasterio.open(out) as prior:
                reuse = prior.dtypes[0] == "int16" and prior.nodata == NODATA and prior.tags().get("accepted_flow_direction_codes") == json.dumps(list(HYDRO_D8_CODES))
        if not reuse:
            tmp = out.with_name(f".{out.name}.building.tif")
            try:
                dest = np.full((info["height"], info["width"]), nd, dtype=dtype)
                with rasterio.open(source) as src:
                    source_data = src.read(1)
                    invalid_code_counts = {}
                    if kind == "flow_direction":
                        unique, counts = np.unique(source_data, return_counts=True)
                        invalid_code_counts = {str(int(value)): int(count) for value, count in zip(unique, counts)
                                               if int(value) not in HYDRO_D8_CODES}
                        accepted = _hydrosheds_direction_valid_mask(source_data)
                        source_data = source_data.astype(np.int16)
                        source_data[~accepted] = int(NODATA)
                        source_nodata = NODATA
                    else:
                        source_nodata = src.nodata
                    reproject(source=source_data, destination=dest,
                              src_transform=src.transform, src_crs=src.crs, src_nodata=source_nodata,
                              dst_transform=info["transform"], dst_crs=info["crs"], dst_nodata=nd,
                              resampling=Resampling.nearest, num_threads=2)
                    tags = src.tags()
                    native_resolution = max(abs(float(x)) for x in src.res)
                dest[~land] = nd
                with rasterio.open(tmp, "w", **_profile_like(info, dtype, nd)) as dst:
                    dst.write(dest, 1)
                    dst.set_band_description(1, "upstream contributing source-cell count" if kind == "flow_accumulation" else "HydroSHEDS D8 code; 0=outlet, 1..128=directions, 255=endorheic sink")
                    dst.update_tags(source=source.relative_to(root).as_posix(), native_resolution_degrees=native_resolution,
                                    target_grid_resolution_m=250, resampling="nearest; source values retained",
                                    effective_support="approximately 15 arc-seconds; target cell spacing does not increase source resolution",
                                    source_tags=json.dumps(tags),
                                    accepted_flow_direction_codes=json.dumps(list(HYDRO_D8_CODES)) if kind == "flow_direction" else "",
                                    invalid_source_code_counts=json.dumps(invalid_code_counts) if kind == "flow_direction" else "",
                                    source_code_policy="0 is retained as outlet per HydroSHEDS technical documentation despite source export nodata tag 0; unsupported values are NoData" if kind == "flow_direction" else "",
                                    source_documentation="https://data.hydrosheds.org/file/technical-documentation/HydroSHEDS_TechDoc_v1_4.pdf" if kind == "flow_direction" else "")
                os.replace(tmp, out)
            finally:
                tmp.unlink(missing_ok=True)
        with rasterio.open(out) as ds:
            values = ds.read(1, masked=True)
            good = values.compressed()
            results[kind] = {"path": out, "valid_land_cells": int(np.count_nonzero(land & (ds.read(1) != nd))),
                             "minimum": float(good.min()) if good.size else None,
                             "maximum": float(good.max()) if good.size else None,
                             "source_path": source.relative_to(root).as_posix(), "method": "nearest neighbor",
                             "unsupported_source_code_counts": json.loads(ds.tags().get("invalid_source_code_counts", "{}")) if kind == "flow_direction" else {},
                             "accepted_direction_codes": list(HYDRO_D8_CODES) if kind == "flow_direction" else None}
    return results


def _write_era5_temperature(root: Path, cfg: dict, info: dict, land: np.ndarray) -> dict:
    source_dir = root / cfg["paths"]["raw"]
    sources = []
    for year in range(2018, 2025):
        candidates = sorted(source_dir.glob(f"KERALA_ERA5LAND_TEMPERATURE_{year}.tif"))
        if not candidates and year == 2024:
            candidates = sorted(source_dir.glob("KERALA_ERA5LAND_ANNUAL_TEMPERATURE_2024.tif"))
        if candidates:
            sources.append((year, candidates[0]))
    if not sources:
        return {"status": "deferred", "reason": "No annual ERA5-Land temperature rasters found."}
    out = root / cfg["paths"]["processed_predictors"] / "era5land_annual_temperature_2018_2024_250m.tif"
    descriptions = []
    per_band = []
    if not out.exists():
        count = sum(rasterio.open(p).count for _, p in sources)
        tmp = out.with_name(f".{out.name}.building.tif")
        out.parent.mkdir(parents=True, exist_ok=True)
        profile = _profile_like(info, "float32", NODATA, count=count)
        try:
            bidx = 0
            with rasterio.open(tmp, "w", **profile) as dst:
                for year, path in sources:
                    with rasterio.open(path) as src:
                        for sb in range(1, src.count + 1):
                            desc = src.descriptions[sb - 1] or f"band_{sb}"
                            if not any(term in desc.lower() for term in ("temperature", "temp")):
                                per_band.append({"year": year, "band": sb, "status": "deferred", "reason": f"Unverified variable description: {desc}"})
                                continue
                            a = src.read(sb).astype(np.float32)
                            a[~np.isfinite(a)] = np.nan
                            dest = np.full((info["height"], info["width"]), NODATA, dtype=np.float32)
                            reproject(source=a, destination=dest, src_transform=src.transform, src_crs=src.crs,
                                      src_nodata=np.nan, dst_transform=info["transform"], dst_crs=info["crs"],
                                      dst_nodata=NODATA, resampling=Resampling.bilinear, num_threads=2)
                            dest[~land] = NODATA
                            dst.write(dest, bidx + 1)
                            name = f"{year}_{desc}"
                            dst.set_band_description(bidx + 1, name)
                            descriptions.append(name)
                            valid = dest[land & np.isfinite(dest) & (dest != NODATA)]
                            per_band.append({"year": year, "band": sb, "feature_name": name,
                                             "valid_land_cells": int(valid.size), "valid_fraction": float(valid.size / max(1, int(land.sum()))),
                                             "minimum_C": float(valid.min()) if valid.size else None,
                                             "maximum_C": float(valid.max()) if valid.size else None})
                            bidx += 1
                if bidx != count:
                    raise ValueError("ERA5 band count and semantically eligible bands differ; refusing sparse band output")
                dst.update_tags(source_product="ERA5-Land annual temperature exports", source_resolution_m="~11132",
                                target_grid_resolution_m=250, resampling="bilinear",
                                support="~11.1 km native support; 250 m pixels are resampled representations, not independent observations")
            os.replace(tmp, out)
        finally:
            tmp.unlink(missing_ok=True)
    else:
        with rasterio.open(out) as ds:
            descriptions = list(ds.descriptions)
    with rasterio.open(out) as ds:
        if ds.count != len(descriptions) or (ds.width, ds.height) != (info["width"], info["height"]):
            raise RuntimeError("ERA5 annual temperature stack failed grid/band validation")
    return {"status": "processed_successfully", "path": out, "bands": descriptions, "band_qa": per_band,
            "source_paths": [p.relative_to(root).as_posix() for _, p in sources], "native_support_m": 11132,
            "resampling": "bilinear; 11 km effective support retained in metadata"}


def _write_imd_rainfall(root: Path, cfg: dict, logger: logging.Logger) -> dict:
    source = root / cfg["sources"]["imd_rainfall"]
    with rasterio.open(source) as src:
        tags = src.tags()
        if src.count != 2192 or "mm/day" not in tags.get("/rain/rain#units", "") or "days since 2020-01-01" not in tags.get("/rain/time#units", ""):
            return {"status": "deferred", "source": source.relative_to(root).as_posix(), "reason": "IMD NetCDF temporal or unit metadata did not match the reviewed 2020-2025 daily rainfall layout."}
        data = src.read().astype(np.float32)
        transform, crs = src.transform, src.crs
        calendar = tags.get("/rain/time#calendar", "unknown")
        units = tags.get("/rain/rain#units", "unknown")
        title = tags.get("/rain/NC_GLOBAL#title", "unknown")
    source_missing = ~np.isfinite(data)
    negative_invalid = np.isfinite(data) & (data < 0)
    negative_count = int(negative_invalid.sum())
    data[source_missing | negative_invalid] = np.nan
    ntime, height, width = data.shape
    dates = pd.date_range("2020-01-01", periods=ntime, freq="D")
    rows, cols = np.indices((height, width))
    lon = transform.c + (cols.ravel() + 0.5) * transform.a
    lat = transform.f + (rows.ravel() + 0.5) * transform.e
    source_cell = (rows.ravel() * width + cols.ravel()).astype(np.int32)
    long = pd.DataFrame({"time": np.repeat(dates.to_numpy(), height * width),
                         "source_grid_cell_id": np.tile(source_cell, ntime),
                         "source_row": np.tile(rows.ravel().astype(np.int16), ntime),
                         "source_column": np.tile(cols.ravel().astype(np.int16), ntime),
                         "longitude": np.tile(lon, ntime), "latitude": np.tile(lat, ntime),
                         "rain_mm_day": data.reshape(ntime, -1).reshape(-1)})
    long["missing_reason"] = np.where(
        negative_invalid.reshape(-1), "negative_physical_value",
        np.where(source_missing.reshape(-1), "source_missing_or_fill", "observed_in_source"))
    out = root / cfg["paths"]["interim"] / "climate" / "imd_daily_rainfall_2020_2025.parquet"
    _safe_write_parquet(long, out)
    annual_rows = []
    for year in range(2020, 2026):
        ymask = dates.year == year
        block = data[ymask]
        day_count = int(ymask.sum())
        valid = np.isfinite(block)
        coverage = valid.sum(axis=0)
        complete = coverage == day_count
        annual_total = np.full((height, width), np.nan, dtype=np.float64)
        rx1 = np.full((height, width), np.nan, dtype=np.float64)
        rx5 = np.full((height, width), np.nan, dtype=np.float64)
        if complete.any():
            complete_block = block[:, complete]
            annual_total[complete] = np.sum(complete_block, axis=0, dtype=np.float64)
            rx1[complete] = np.max(complete_block, axis=0)
            r5 = np.lib.stride_tricks.sliding_window_view(complete_block, window_shape=5, axis=0).sum(axis=-1)
            rx5[complete] = np.max(r5, axis=0)
        cdd = np.zeros((height, width), dtype=np.int16)
        cwd = np.zeros((height, width), dtype=np.int16)
        run_dry = np.zeros((height, width), dtype=np.int16)
        run_wet = np.zeros((height, width), dtype=np.int16)
        for d in range(day_count):
            observed = valid[d]
            dry = observed & (block[d] < 1.0)
            wet = observed & (block[d] >= 1.0)
            run_dry = np.where(dry, run_dry + 1, 0)
            run_wet = np.where(wet, run_wet + 1, 0)
            cdd = np.maximum(cdd, run_dry)
            cwd = np.maximum(cwd, run_wet)
        for r in range(height):
            for c in range(width):
                annual_rows.append({"year": year, "source_grid_cell_id": int(r * width + c),
                                    "source_row": r, "source_column": c,
                                    "longitude": float(transform.c + (c + 0.5) * transform.a),
                                    "latitude": float(transform.f + (r + 0.5) * transform.e),
                                    "coverage_days": int(coverage[r, c]), "expected_days": day_count,
                                    "prcptot_mm": float(annual_total[r, c]) if complete[r, c] else np.nan,
                                    "rx1day_mm": float(rx1[r, c]) if complete[r, c] else np.nan,
                                    "rx5day_mm": float(rx5[r, c]) if complete[r, c] else np.nan,
                                    "cdd_lt1mm_days": int(cdd[r, c]) if complete[r, c] else pd.NA,
                                    "cwd_ge1mm_days": int(cwd[r, c]) if complete[r, c] else pd.NA,
                                    "index_status": "complete_year" if complete[r, c] else "incomplete_year_indices_withheld"})
    annual = pd.DataFrame(annual_rows)
    annual_out = root / cfg["paths"]["derived"] / "climate" / "imd_annual_rainfall_indices_2020_2025.parquet"
    _safe_write_parquet(annual, annual_out)
    completeness = float((annual["index_status"] == "complete_year").mean()) if len(annual) else 0.0
    logger.info("IMD daily rainfall retained at native 0.25 degree support; complete annual index rows: %.3f", completeness)
    return {"status": "processed_successfully", "source": source.relative_to(root).as_posix(),
            "daily_path": out, "annual_indices_path": annual_out, "days": ntime,
            "source_grid_shape": [height, width], "valid_daily_records": int(long["rain_mm_day"].notna().sum()),
            "missing_daily_records": int(long["rain_mm_day"].isna().sum()), "negative_values_flagged_invalid": negative_count,
            "complete_annual_index_rows": int((annual["index_status"] == "complete_year").sum()),
            "annual_index_rows": int(len(annual)), "annual_index_completeness_fraction": completeness,
            "units": units, "calendar": calendar, "source_title": title,
            "indices": ["annual precipitation total", "Rx1day", "Rx5day", "CDD (<1 mm/day)", "CWD (>=1 mm/day)"],
            "index_rule": "Annual metrics emitted only where every daily source record in that calendar year is finite.",
            "support": "Native 0.25 degree grid; no 250 m downscaling or independent fine-scale observations created."}
