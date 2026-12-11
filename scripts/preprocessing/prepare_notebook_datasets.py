#!/usr/bin/env python3
"""Prepare notebook-ready annual layers and spatial modelling inputs.

This step supplements the existing boundary, DEM, soil, OSM, WorldCover,
WorldPop, CHIRPS and drought workflows. It does not create hazard negatives
or fit models. Raw files are read-only inputs.
"""
from __future__ import annotations

import argparse
import csv
from contextlib import ExitStack
import hashlib
import json
import logging
import math
import re
import sys
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import rasterio
from rasterio.enums import Resampling
from rasterio.features import geometry_mask, rasterize
from rasterio.transform import from_origin
from rasterio.windows import Window, transform as window_transform
from shapely.geometry import Point, mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LOGGER = logging.getLogger("notebook_dataset_prep")
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
INTERIM = ROOT / "data" / "interim" / "notebook_datasets"
NATIVE_OUT = PROCESSED / "annual_layers"
MODEL_OUT = PROCESSED / "model_inputs"
LANDCOVER_OUT = PROCESSED / "landcover_layers"
BOUNDARY = PROCESSED / "base_layers" / "kerala_state_boundary.gpkg"
GRID_JSON = ROOT / "data" / "interim" / "preprocessing" / "analysis_grid.json"

TERRACLIMATE_BANDS = {
    "annual_precipitation_mm": "mm/year",
    "mean_tmax_C": "degrees C",
    "mean_tmin_C": "degrees C",
    "annual_actual_et_mm": "mm/year",
    "annual_potential_et_mm": "mm/year",
    "annual_water_deficit_mm": "mm/year",
    "mean_soil_water_mm": "mm",
    "mean_pdsi": "unitless; source metadata required",
    "mean_vpd_kPa": "kPa",
    "mean_wind_speed_ms": "m/s",
    "mean_air_temperature_C": "degrees C",
    "mean_dewpoint_temperature_C": "degrees C",
    "mean_skin_temperature_C": "degrees C",
    "air_temperature_2m_mean_C": "degrees C",
    "dewpoint_temperature_2m_mean_C": "degrees C",
    "skin_temperature_mean_C": "degrees C",
    "mean_precipitation_rate_mm_hr": "mm/hour",
    "mean_random_error_mm_hr": "mm/hour",
    "fire_detection_days": "days/year candidate",
    "maximum_fire_radiative_power_MW": "MW",
    "water_month_count": "months/year candidate",
    "population_count_per_cell": "persons/cell (modeled estimate)",
    "built_surface_m2": "m2/cell",
    "nonresidential_built_surface_m2": "m2/cell",
    "occurrence": "percent of valid observations classified as water",
    "change_abs": "product-specific class/value; see source documentation",
    "change_norm": "product-specific class/value; see source documentation",
    "seasonality": "months/year or source class; verify product legend",
    "recurrence": "percent; source-defined recurrence metric",
    "transition": "source-defined transition class code",
    "max_extent": "binary class (0/1)",
}
NATIVE_PRODUCTS = {
    "KERALA_TERRACLIMATE_*.tif": ("terraclimate", "modeled annual climate and water-balance variables; source band descriptions", "native 5 km grid; filename year candidate"),
    "KERALA_ERA5LAND_TEMPERATURE_*.tif": ("era5_land", "annual temperature fields; source band descriptions", "native approximately 11.1 km grid; filename year candidate"),
    "KERALA_ERA5LAND_ANNUAL_TEMPERATURE_*.tif": ("era5_land_explicit_annual", "annual temperature fields; source band descriptions", "native approximately 11.1 km grid; filename year candidate"),
    "KERALA_GPM_IMERG_*.tif": ("gpm_imerg", "precipitation-rate and random-error fields; source band descriptions", "native approximately 11.1 km grid; filename year candidate"),
    "KERALA_MODIS_ACTIVE_FIRE_*.tif": ("modis_active_fire", "fire detection days and maximum fire radiative power; source band descriptions", "native 1 km annual summary; filename year candidate"),
    "KERALA_JRC_WATER_MONTH_COUNT_*.tif": ("jrc_surface_water", "annual number of months classified as water; source band description", "native 30 m; filename year candidate"),
    "KERALA_JRC_GSW_LONG_TERM_*.tif": ("jrc_gsw_long_term", "JRC long-term surface-water metrics; source band descriptions", "native 30 m; 1984-2021 filename candidate"),
    "KERALA_GHSL_POPULATION_BUILTUP_*.tif": ("ghsl_population_builtup", "population and built-surface estimates; source band descriptions", "native grid; projection and resolution retained"),
}


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_state_geometry() -> tuple[Any, str]:
    if not BOUNDARY.exists():
        raise FileNotFoundError(f"Prepared Kerala state boundary is missing: {BOUNDARY}")
    state = gpd.read_file(BOUNDARY)
    if state.empty:
        raise ValueError(f"No state polygon found in {BOUNDARY}")
    if state.crs is None:
        raise ValueError(f"State boundary has no CRS: {BOUNDARY}")
    crs = "EPSG:32643"
    state = state.to_crs(crs)
    geom = state.geometry.union_all()
    if geom.is_empty or not geom.is_valid:
        raise ValueError("Prepared Kerala geometry is empty or invalid")
    return geom, crs


def _output_profile(src: rasterio.DatasetReader, *, dtype: str = "float32") -> dict[str, Any]:
    profile = src.profile.copy()
    profile.update(
        driver="GTiff", dtype=dtype, nodata=np.nan if dtype.startswith("float") else 255,
        compress="DEFLATE", tiled=True, BIGTIFF="IF_SAFER",
    )
    if profile["width"] >= 16 and profile["height"] >= 16:
        profile.update(blockxsize=256, blockysize=256)
    return profile


def _stat_add(stats: list[dict[str, Any]], data: np.ndarray) -> None:
    for band, values in enumerate(data, 1):
        finite = values[np.isfinite(values)]
        row = stats[band - 1]
        row["valid_pixels"] += int(finite.size)
        if finite.size:
            row["min"] = float(finite.min()) if row["min"] is None else min(row["min"], float(finite.min()))
            row["max"] = float(finite.max()) if row["max"] is None else max(row["max"], float(finite.max()))
            row["sum"] += float(finite.astype("float64").sum())


def process_native_stack(path: Path, geom: Any, *, overwrite: bool) -> dict[str, Any]:
    product = next((value for pattern, value in NATIVE_PRODUCTS.items() if path.match(pattern)), None)
    if product is None:
        raise ValueError(f"No processing specification for {path.name}")
    folder, description, support = product
    year = re.search(r"20\d{2}", path.stem)
    period = re.search(r"(?:19|20)\d{2}_(?:19|20)\d{2}", path.stem)
    suffix = f"_{period.group(0)}" if period else (f"_{year.group(0)}" if year else "")
    output = NATIVE_OUT / folder / f"{folder}{suffix}_kerala.tif"
    if output.exists() and not overwrite:
        raise FileExistsError(f"Output exists; pass --overwrite to replace it: {output.relative_to(ROOT)}")
    output.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    with rasterio.open(path) as src:
        if src.crs is None:
            raise ValueError(f"Source has no CRS: {path.name}")
        if not src.descriptions or not any(src.descriptions):
            raise ValueError(f"Source bands lack descriptions; do not infer their meaning: {path.name}")
        profile = _output_profile(src, dtype="float32")
        # Rasterize once for each source grid, rather than repeatedly burning
        # the detailed state coastline for every 256 x 256 output window.
        state_mask = geometry_mask(
            [mapping(geom)], out_shape=(src.height, src.width), transform=src.transform,
            invert=True, all_touched=False,
        )
        stats = [{"valid_pixels": 0, "min": None, "max": None, "sum": 0.0} for _ in range(src.count)]
        total_pixels = 0
        with rasterio.open(output, "w", **profile) as dst:
            for _, window in src.block_windows(1):
                values = src.read(window=window).astype("float32", copy=False)
                row0, row1 = int(window.row_off), int(window.row_off + window.height)
                col0, col1 = int(window.col_off), int(window.col_off + window.width)
                mask = state_mask[row0:row1, col0:col1]
                values[:, ~mask] = np.nan
                values[~np.isfinite(values)] = np.nan
                _stat_add(stats, values)
                total_pixels += int(mask.sum())
                dst.write(values, window=window)
            dst.descriptions = tuple(src.descriptions)
            for index in range(1, src.count + 1):
                description_text = src.descriptions[index - 1] or f"band_{index}"
                dst.set_band_description(index, description_text)
                units = TERRACLIMATE_BANDS.get(description_text, "unspecified in source metadata")
                dst.update_tags(index, units=units, source_band_description=description_text)
            dst.update_tags(
                source_file=path.relative_to(ROOT).as_posix(),
                source_sha256=sha256(path),
                source_tags=json.dumps(src.tags(), ensure_ascii=False, sort_keys=True),
                temporal_reference=(year.group(0) if year else "filename year candidate"),
                spatial_support=support,
                processing="state-boundary mask; source CRS, resolution, transform and valid source values preserved",
                mask_rule="pixel center inside Kerala state boundary; NaN outside source validity or boundary",
                source_provenance="band meanings follow embedded descriptions; provider/version/date require source citation or sidecar metadata",
            )
    for row in stats:
        row["mean"] = row["sum"] / row["valid_pixels"] if row["valid_pixels"] else None
        row.pop("sum", None)
    with rasterio.open(output) as out:
        output_crs = out.crs.to_string()
        output_resolution = list(out.res)
        output_descriptions = out.descriptions
    return {
        "input": path.relative_to(ROOT).as_posix(), "output": output.relative_to(ROOT).as_posix(),
        "operation": "windowed Kerala boundary mask; native support retained",
        "crs": output_crs, "resolution": output_resolution,
        "support": support,
        "temporal_reference": period.group(0) if period else (year.group(0) if year else "filename year candidate"),
        "bands": [{"band": i + 1, "name": name, "units": TERRACLIMATE_BANDS.get(name, "unspecified in source metadata"), **stats[i]}
                  for i, name in enumerate(output_descriptions)],
        "valid_boundary_pixels": total_pixels, "output_bytes": output.stat().st_size,
        "duration_seconds": round(time.perf_counter() - started, 3), "status": "processed",
    }


def _unique_dynamic_world_tiles() -> tuple[list[Path], list[dict[str, str]]]:
    tiles = sorted(RAW.glob("KERALA_DYNAMIC_WORLD_2024-*.tif"))
    by_normalized: dict[str, list[Path]] = defaultdict(list)
    for path in tiles:
        normalized = re.sub(r" \(\d+\)(?=\.tif$)", "", path.name, flags=re.I)
        by_normalized[normalized].append(path)
    chosen: list[Path] = []
    duplicates: list[dict[str, str]] = []
    for normalized, group in sorted(by_normalized.items()):
        if len(group) == 1:
            chosen.append(group[0])
            continue
        hashes = [(path, sha256(path)) for path in group]
        if len({value for _, value in hashes}) != 1:
            raise ValueError(f"Same-named Dynamic World tile variants differ; review manually: {[p.name for p, _ in hashes]}")
        chosen.append(group[0])
        for path, digest in hashes[1:]:
            duplicates.append({"duplicate": path.relative_to(ROOT).as_posix(),
                               "identical_to": group[0].relative_to(ROOT).as_posix(), "sha256": digest})
    return chosen, duplicates


def build_dynamic_world_vrt(tiles: list[Path], vrt_path: Path) -> None:
    with rasterio.open(tiles[0]) as first:
        crs_wkt = first.crs.to_wkt()
        count = first.count
        descriptions = first.descriptions
        xres, yres = first.res
        dtype = first.dtypes[0]
    bounds = []
    for path in tiles:
        with rasterio.open(path) as src:
            if src.count != count or src.crs.to_wkt() != crs_wkt or src.res != (xres, yres) or src.dtypes[0] != dtype:
                raise ValueError(f"Dynamic World tile grid/schema mismatch: {path.name}")
            bounds.append((src.bounds, src.width, src.height))
    left = min(item[0].left for item in bounds)
    top = max(item[0].top for item in bounds)
    right = max(item[0].right for item in bounds)
    bottom = min(item[0].bottom for item in bounds)
    width = int(round((right - left) / xres))
    height = int(round((top - bottom) / yres))
    root = ET.Element("VRTDataset", rasterXSize=str(width), rasterYSize=str(height))
    ET.SubElement(root, "SRS").text = crs_wkt
    ET.SubElement(root, "GeoTransform").text = f"{left}, {xres}, 0, {top}, 0, {-yres}"
    for band in range(1, count + 1):
        vrt_band = ET.SubElement(root, "VRTRasterBand", dataType="Float32", band=str(band))
        ET.SubElement(vrt_band, "NoDataValue").text = "nan"
        if descriptions and descriptions[band - 1]:
            ET.SubElement(vrt_band, "Description").text = descriptions[band - 1]
        for path, (tile_bounds, tile_width, tile_height) in zip(tiles, bounds):
            xoff = int(round((tile_bounds.left - left) / xres))
            yoff = int(round((top - tile_bounds.top) / yres))
            simple = ET.SubElement(vrt_band, "SimpleSource")
            ET.SubElement(simple, "SourceFilename", relativeToVRT="0").text = str(path.resolve())
            ET.SubElement(simple, "SourceBand").text = str(band)
            ET.SubElement(simple, "SourceProperties", RasterXSize=str(tile_width), RasterYSize=str(tile_height),
                          DataType="Float32", BlockXSize="256", BlockYSize="256")
            ET.SubElement(simple, "SrcRect", xOff="0", yOff="0", xSize=str(tile_width), ySize=str(tile_height))
            ET.SubElement(simple, "DstRect", xOff=str(xoff), yOff=str(yoff), xSize=str(tile_width), ySize=str(tile_height))
            ET.SubElement(simple, "NODATA").text = "nan"
    vrt_path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(vrt_path, encoding="UTF-8", xml_declaration=True)


def process_imd_daily_rainfall(geom: Any, *, overwrite: bool) -> dict[str, Any]:
    """Export daily IMD rainfall as long Parquet and preserve missing days."""
    import xarray as xr

    source = RAW / "imdweb_TE9lY035.nc"
    if not source.exists():
        return {"status": "not_available", "reason": "IMD NetCDF source is absent"}
    output = PROCESSED / "rainfall_layers" / "imd_daily_rainfall_2020_2025_kerala.parquet"
    annual_output = PROCESSED / "rainfall_layers" / "imd_annual_rainfall_summary_2020_2025_kerala.parquet"
    if (output.exists() or annual_output.exists()) and not overwrite:
        raise FileExistsError("IMD rainfall Parquet outputs exist; pass --overwrite to replace them")
    output.parent.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    state_wgs84 = gpd.GeoSeries([geom], crs="EPSG:32643").to_crs("EPSG:4326").iloc[0]
    with xr.open_dataset(source, group="rain", decode_times=True) as ds:
        if "rain" not in ds.data_vars or not {"lat", "lon", "time"}.issubset(ds.variables):
            raise ValueError("IMD NetCDF /rain group does not have the expected rain, lat, lon and time variables")
        units = str(ds["rain"].attrs.get("units", "unspecified"))
        if units != "mm/day":
            LOGGER.warning("IMD rainfall units are %r; preserve as supplied and do not aggregate to mm/year", units)
        time_values = pd.to_datetime(ds["time"].values, utc=True).tz_localize(None)
        if time_values.has_duplicates or not time_values.is_monotonic_increasing:
            raise ValueError("IMD rainfall dates are duplicated or not sorted")
        lat = np.asarray(ds["lat"].values, dtype="float64")
        lon = np.asarray(ds["lon"].values, dtype="float64")
        inside_points = []
        for iy, y in enumerate(lat):
            for ix, x in enumerate(lon):
                if state_wgs84.covers(Point(float(x), float(y))):
                    inside_points.append((iy, ix, float(y), float(x)))
        if not inside_points:
            raise ValueError("No IMD grid-cell centers fall inside Kerala")
        variable = ds["rain"]
        values = np.asarray(variable.values, dtype="float32")
        if values.shape != (len(time_values), len(lat), len(lon)):
            raise ValueError(f"Unexpected IMD rainfall array shape: {values.shape}")
        records = []
        for iy, ix, y, x in inside_points:
            cell_values = values[:, iy, ix]
            records.append(pd.DataFrame({
                "date": time_values.strftime("%Y-%m-%d"),
                "grid_cell_id": iy * len(lon) + ix,
                "latitude": y, "longitude": x,
                "rain_mm_day": cell_values,
                "valid_observation": np.isfinite(cell_values),
                "source_file": source.relative_to(ROOT).as_posix(),
            }))
        table = pd.concat(records, ignore_index=True)
        table.to_parquet(output, index=False, compression="zstd")
    # Annual totals are emitted as observed sums with completeness metadata;
    # incomplete years are never scaled or filled.
    table["date"] = pd.to_datetime(table["date"])
    table["year"] = table["date"].dt.year.astype("int16")
    annual = table.groupby(["year", "grid_cell_id", "latitude", "longitude"], observed=True).agg(
        date_rows=("date", "size"),
        valid_days=("valid_observation", "sum"),
        annual_precipitation_observed_mm=("rain_mm_day", "sum"),
        mean_daily_precipitation_mm=("rain_mm_day", "mean"),
        maximum_daily_precipitation_mm=("rain_mm_day", "max"),
    ).reset_index()
    expected_days = annual["year"].map(lambda year: 366 if pd.Timestamp(int(year), 12, 31).day_of_year == 366 else 365)
    annual["missing_days"] = expected_days - annual["valid_days"]
    annual["complete_year"] = annual["missing_days"].eq(0)
    annual["annual_precipitation_observed_mm"] = annual["annual_precipitation_observed_mm"].where(annual["complete_year"])
    annual["source_file"] = source.relative_to(ROOT).as_posix()
    annual.to_parquet(annual_output, index=False, compression="zstd")
    valid_n = int(table["valid_observation"].sum())
    values_valid = table.loc[table["valid_observation"], "rain_mm_day"]
    report = {
        "input": source.relative_to(ROOT).as_posix(),
        "outputs": [output.relative_to(ROOT).as_posix(), annual_output.relative_to(ROOT).as_posix()],
        "variable": "rain", "units": "mm/day", "title": "IMD gridded data",
        "source_attribute": "https://imdpune.gov.in/", "group": "/rain",
        "start_date": str(table["date"].min().date()), "end_date": str(table["date"].max().date()),
        "time_step": "daily", "coordinate_crs": "EPSG:4326 candidate from CF latitude/longitude coordinates",
        "grid_spacing_degrees": {"latitude": float(np.median(np.abs(np.diff(lat)))), "longitude": float(np.median(np.abs(np.diff(lon))))},
        "kerala_grid_cell_centers": len(inside_points), "time_rows": len(time_values), "long_table_rows": len(table),
        "valid_observations": valid_n, "missing_observations": int(len(table) - valid_n),
        "valid_value_min_mm_day": float(values_valid.min()) if valid_n else None,
        "valid_value_max_mm_day": float(values_valid.max()) if valid_n else None,
        "annual_complete_cell_years": int(annual["complete_year"].sum()),
        "annual_incomplete_cell_years": int((~annual["complete_year"]).sum()),
        "missing_value_policy": "NoData retained as NaN; never replaced with zero; annual totals withheld for incomplete cell-years",
        "spatial_selection": "0.25-degree cell centers covered by Kerala state boundary; coastal edge cells may be omitted",
        "source_sha256": sha256(source), "duration_seconds": round(time.perf_counter() - started, 3),
        "status": "processed",
    }
    return report


def describe_existing_native_outputs() -> list[dict[str, Any]]:
    """Rebuild processing records from already prepared output metadata."""
    records = []
    for path in sorted(NATIVE_OUT.rglob("*.tif")):
        with rasterio.open(path) as src:
            tags = src.tags()
            source = tags.get("source_file")
            if not source or not src.descriptions:
                continue
            bands = []
            for index, name in enumerate(src.descriptions, 1):
                band_tags = src.tags(index)
                bands.append({
                    "band": index, "name": name or f"band_{index}",
                    "units": band_tags.get("units", "unspecified"),
                    "valid_pixels": None, "min": None, "max": None, "mean": None,
                })
            records.append({
                "input": source, "output": path.relative_to(ROOT).as_posix(),
                "operation": tags.get("processing", "native support retained"),
                "crs": src.crs.to_string() if src.crs else None, "resolution": list(src.res),
                "support": tags.get("spatial_support", "see source metadata"),
                "temporal_reference": tags.get("temporal_reference", "see source metadata"),
                "bands": bands, "valid_boundary_pixels": None,
                "output_bytes": path.stat().st_size, "duration_seconds": None,
                "status": "reused_existing_output",
            })
    return records


def describe_existing_dynamic_world_output() -> dict[str, Any]:
    class_path = LANDCOVER_OUT / "dynamic_world_2024_class_mode_250m.tif"
    probability_path = LANDCOVER_OUT / "dynamic_world_2024_class_probabilities_250m.tif"
    if not class_path.exists():
        return {"status": "skipped_by_argument"}
    with rasterio.open(class_path) as src:
        tags = src.tags()
    try:
        source_files = json.loads(tags.get("source_files", "[]"))
        duplicates = json.loads(tags.get("duplicate_files_omitted", "[]"))
    except json.JSONDecodeError:
        source_files, duplicates = [], []
    outputs = [class_path.relative_to(ROOT).as_posix()]
    probabilities_aggregated = False
    if probability_path.exists():
        with rasterio.open(probability_path) as probability_src:
            probability_tags = probability_src.tags()
            probabilities_aggregated = (probability_src.count == 9
                                        and "valid_state_grid_cells" in probability_tags
                                        and "probability_valid_state_grid_cells" in probability_tags
                                        and "processing" in probability_tags)
        if probabilities_aggregated:
            outputs.append(probability_path.relative_to(ROOT).as_posix())
    return {
        "inputs": source_files, "duplicate_files": duplicates, "outputs": outputs,
        "operation": tags.get("processing", "existing Dynamic World class aggregation"),
        "valid_state_grid_cells": int(tags.get("valid_state_grid_cells", 0)),
        "state_grid_cells": int(tags.get("state_grid_cells", 0)),
        "valid_state_grid_coverage_fraction": float(tags.get("valid_state_grid_coverage_fraction", 0)),
        "probability_valid_state_grid_cells": int(probability_tags.get("probability_valid_state_grid_cells", 0)) if probabilities_aggregated else None,
        "probability_valid_state_grid_coverage_fraction": float(probability_tags.get("probability_valid_state_grid_coverage_fraction", 0)) if probabilities_aggregated else None,
        "mean_absolute_probability_sum_deviation_from_one": float(probability_tags["probability_sum_mean_abs_deviation_from_one"]) if probabilities_aggregated else None,
        "status": "reused_existing_output", "probabilities_aggregated": probabilities_aggregated,
        "caveat": tags.get("temporal_reference", "Acquisition dates and compositing rule require confirmation"),
    }


def process_dynamic_world(geom: Any, grid: dict[str, Any], *, overwrite: bool,
                          include_probabilities: bool = False) -> dict[str, Any]:
    tiles, duplicates = _unique_dynamic_world_tiles()
    if not tiles:
        return {"status": "not_available", "reason": "No Dynamic World GeoTIFF tiles found"}
    probability_path = LANDCOVER_OUT / "dynamic_world_2024_class_probabilities_250m.tif"
    class_path = LANDCOVER_OUT / "dynamic_world_2024_class_mode_250m.tif"
    requested_outputs = [class_path] + ([probability_path] if include_probabilities else [])
    if any(path.exists() for path in requested_outputs) and not overwrite:
        raise FileExistsError("Dynamic World outputs exist; pass --overwrite to replace them")
    # A previous interrupted run can leave an empty destination TIFF behind.
    # Remove only this known generated zero-byte file before restarting.
    if probability_path.exists() and probability_path.stat().st_size == 0:
        probability_path.unlink()
    width, height = int(grid["width"]), int(grid["height"])
    res = float(grid["res_m"])
    transform = from_origin(float(grid["x0"]), float(grid["y0"]), res, res)
    crs = grid["crs"]
    in_state = geometry_mask([mapping(geom)], out_shape=(height, width), transform=transform, invert=True, all_touched=False)
    vrt_path = INTERIM / "dynamic_world_2024_mosaic.vrt"
    build_dynamic_world_vrt(tiles, vrt_path)
    probability_path.parent.mkdir(parents=True, exist_ok=True)
    probability_profile = {
        "driver": "GTiff", "width": width, "height": height, "count": 9,
        "crs": crs, "transform": transform, "dtype": "float32", "nodata": np.nan,
        "compress": "DEFLATE", "predictor": 3, "tiled": True, "blockxsize": 256, "blockysize": 256,
        "BIGTIFF": "IF_SAFER",
    }
    class_profile = {
        "driver": "GTiff", "width": width, "height": height, "count": 1,
        "crs": crs, "transform": transform, "dtype": "uint8", "nodata": 255,
        "compress": "DEFLATE", "predictor": 2, "tiled": True, "blockxsize": 256, "blockysize": 256,
        "BIGTIFF": "IF_SAFER",
    }
    names = ("water", "trees", "grass", "flooded_vegetation", "crops", "shrub_and_scrub", "built", "bare", "snow_and_ice")
    started = time.perf_counter()
    valid_cells = 0
    in_state_cells = int(in_state.sum())
    probability_valid_cells = 0
    probability_sum_abs_error = 0.0
    probability_sum_cells = 0
    with ExitStack() as stack:
        source = stack.enter_context(rasterio.open(vrt_path))
        class_dst = stack.enter_context(rasterio.open(class_path, "w", **class_profile))
        probability_dst = stack.enter_context(rasterio.open(probability_path, "w", **probability_profile)) if include_probabilities else None
        if probability_dst is not None:
            for index, name in enumerate(names, 1):
                probability_dst.set_band_description(index, f"mean_probability_{name}")
                probability_dst.update_tags(index, units="probability (0-1)", source_class=name)
        class_dst.set_band_description(1, "modal_dominant_landcover_class")
        class_dst.update_tags(1, units="class code; Dynamic World 0-8", classes=json.dumps(dict(enumerate(names))))
        # Source pixels are 10 m, target pixels are 250 m, and both grids
        # share a 10 m origin alignment. Read each target tile's exact 25x25
        # source support and aggregate it in bounded chunks (no warped VRT).
        source_res = float(source.res[0])
        source_col0 = int(round((float(grid["x0"]) - source.transform.c) / source_res))
        source_row0 = int(round((source.transform.f - float(grid["y0"])) / source_res))
        source_factor = int(round(res / source_res))
        if not math.isclose(res / source_res, source_factor):
            raise ValueError("250 m grid is not an integer multiple of the Dynamic World 10 m source grid")
        for row_off in range(0, height, 64):
            for col_off in range(0, width, 64):
                out_h = min(64, height - row_off)
                out_w = min(64, width - col_off)
                target_window = Window(col_off, row_off, out_w, out_h)
                row0, row1 = int(row_off), int(row_off + out_h)
                col0, col1 = int(col_off), int(col_off + out_w)
                valid_state = in_state[row0:row1, col0:col1]
                if not valid_state.any():
                    class_dst.write(np.full((out_h, out_w), 255, dtype="uint8"), 1, window=target_window)
                    if probability_dst is not None:
                        probability_dst.write(np.full((9, out_h, out_w), np.nan, dtype="float32"), window=target_window)
                    continue
                source_window = Window(
                    source_col0 + col_off * source_factor,
                    source_row0 + row_off * source_factor,
                    out_w * source_factor, out_h * source_factor,
                )
                if probability_dst is not None:
                    probs = source.read(
                        indexes=list(range(1, 10)), window=source_window,
                        out_shape=(9, out_h, out_w), boundless=True, fill_value=np.nan,
                        resampling=Resampling.average,
                    ).astype("float32", copy=False)
                    probs[:, ~valid_state] = np.nan
                    probs[~np.isfinite(probs)] = np.nan
                    all_probabilities_valid = np.all(np.isfinite(probs), axis=0)
                    probability_valid_cells += int(all_probabilities_valid.sum())
                    sums = np.nansum(probs, axis=0)
                    check = all_probabilities_valid & np.isfinite(sums)
                    if check.any():
                        probability_sum_abs_error += float(np.abs(sums[check] - 1.0).sum())
                        probability_sum_cells += int(check.sum())
                    probability_dst.write(probs, window=target_window)
                classes = source.read(
                    10, window=source_window, out_shape=(out_h, out_w),
                    boundless=True, fill_value=np.nan, resampling=Resampling.mode,
                )
                class_valid = valid_state & np.isfinite(classes) & (classes >= 0) & (classes <= 8)
                valid_cells += int(class_valid.sum())
                out_class = np.full(classes.shape, 255, dtype="uint8")
                out_class[class_valid] = np.rint(classes[class_valid]).astype("uint8")
                class_dst.write(out_class, 1, window=target_window)
            if ((row_off // 64) % 8) == 0:
                LOGGER.info("Dynamic World aggregation progress: %d / %d rows", min(row_off + 64, height), height)
        tags = {
            "source_files": json.dumps([p.relative_to(ROOT).as_posix() for p in tiles]),
            "duplicate_files_omitted": json.dumps(duplicates),
            "source_crs": "EPSG:32643", "source_resolution_m": "10",
            "processing": "mosaic by virtual raster; mode resampling of dominant class to common 250 m analysis grid" + ("; class probabilities averaged" if include_probabilities else "; probabilities remain available in the source mosaic"),
            "grid_alignment": "data/interim/preprocessing/analysis_grid.json",
            "boundary_mask": "Kerala state; pixel center inside boundary",
            "class_codes": json.dumps(dict(enumerate(names))),
            "temporal_reference": "2024 filename candidate; acquisition/composite dates not embedded",
            "source_provenance": "band names supplied in GeoTIFF metadata; provider and annual compositing method not embedded",
            "valid_state_grid_cells": str(valid_cells),
            "state_grid_cells": str(in_state_cells),
            "valid_state_grid_coverage_fraction": str(valid_cells / in_state_cells if in_state_cells else "unavailable"),
            "missing_data_policy": "NoData retained; uncovered source cells are not classified as background",
        }
        if probability_dst is not None:
            probability_dst.update_tags(
                **tags,
                probability_valid_state_grid_cells=str(probability_valid_cells),
                probability_valid_state_grid_coverage_fraction=str(probability_valid_cells / in_state_cells if in_state_cells else "unavailable"),
                probability_sum_mean_abs_deviation_from_one=str(probability_sum_abs_error / probability_sum_cells if probability_sum_cells else "unavailable"),
            )
        class_dst.update_tags(**tags)
    if valid_cells == 0:
        raise ValueError("Dynamic World has no valid data inside Kerala on the analysis grid")
    return {
        "inputs": [p.relative_to(ROOT).as_posix() for p in tiles],
        "duplicate_files": duplicates,
        "outputs": [class_path.relative_to(ROOT).as_posix()] + ([probability_path.relative_to(ROOT).as_posix()] if include_probabilities else []),
        "operation": "dominant class mode aggregated to aligned 250 m grid" + ("; class probabilities averaged" if include_probabilities else "; all nine source probabilities retained in the interim virtual mosaic"),
        "valid_state_grid_cells": valid_cells,
        "state_grid_cells": in_state_cells,
        "valid_state_grid_coverage_fraction": valid_cells / in_state_cells if in_state_cells else None,
        "probability_valid_state_grid_cells": probability_valid_cells if include_probabilities else None,
        "probability_valid_state_grid_coverage_fraction": probability_valid_cells / in_state_cells if include_probabilities and in_state_cells else None,
        "mean_absolute_probability_sum_deviation_from_one": probability_sum_abs_error / probability_sum_cells if probability_sum_cells else None,
        "duration_seconds": round(time.perf_counter() - started, 3),
        "status": "processed",
        "probabilities_aggregated": include_probabilities,
        "caveat": "Filename indicates 2024; acquisition dates, annual compositing rule and provider are absent from embedded metadata.",
    }


def build_spatial_folds(grid: dict[str, Any], geom: Any, *, overwrite: bool) -> dict[str, Any]:
    output = MODEL_OUT / "kerala_spatial_folds_250m.parquet"
    if output.exists() and not overwrite:
        raise FileExistsError(f"Output exists; pass --overwrite: {output.relative_to(ROOT)}")
    MODEL_OUT.mkdir(parents=True, exist_ok=True)
    width, height = int(grid["width"]), int(grid["height"])
    resolution = float(grid["res_m"])
    x0, y0 = float(grid["x0"]), float(grid["y0"])
    transform = from_origin(x0, y0, resolution, resolution)
    inside = geometry_mask([mapping(geom)], out_shape=(height, width), transform=transform, invert=True, all_touched=False)
    rows, cols = np.nonzero(inside)
    xs = x0 + (cols + 0.5) * resolution
    ys = y0 - (rows + 0.5) * resolution
    block_size_m = 20_000.0
    block_col = np.floor((xs - x0) / block_size_m).astype("int32")
    block_row = np.floor((y0 - ys) / block_size_m).astype("int32")
    blocks = np.char.add(np.char.add("E", np.char.zfill(block_col.astype(str), 2)),
                         np.char.add("_N", np.char.zfill(block_row.astype(str), 2)))
    unique_blocks = np.unique(blocks)
    seed = 20261211
    rng = np.random.default_rng(seed)
    shuffled = unique_blocks.copy()
    rng.shuffle(shuffled)
    assignment = {str(block): i % 5 for i, block in enumerate(shuffled)}
    folds = np.fromiter((assignment[str(block)] for block in blocks), dtype="uint8", count=len(blocks))
    cell_ids = rows.astype("int64") * width + cols.astype("int64")
    district_path = PROCESSED / "feature_engineered" / "district_id.tif"
    district_ids = np.full(len(rows), -1, dtype="int16")
    if district_path.exists():
        with rasterio.open(district_path) as ds:
            if ds.width == width and ds.height == height and ds.crs.to_string() == grid["crs"]:
                district = ds.read(1)
                district_ids = district[rows, cols].astype("int16", copy=False)
    frame = pd.DataFrame({
        "cell_id": cell_ids, "row": rows.astype("int32"), "col": cols.astype("int32"),
        "x_utm_m": xs.astype("float32"), "y_utm_m": ys.astype("float32"),
        "district_id": district_ids, "spatial_block_id": blocks,
        "spatial_fold_5": folds,
        "split_role_candidate": np.where(folds == 0, "spatial_test_candidate", "spatial_train_cv_candidate"),
    })
    frame.to_parquet(output, index=False, compression="zstd")
    fold_counts = frame.groupby("spatial_fold_5", observed=True).agg(cells=("cell_id", "size"), blocks=("spatial_block_id", "nunique")).reset_index().to_dict("records")
    return {
        "output": output.relative_to(ROOT).as_posix(), "row_count": len(frame),
        "crs": grid["crs"], "resolution_m": resolution, "block_size_m": block_size_m,
        "fold_count": 5, "seed": seed, "fold_counts": fold_counts,
        "assignment_rule": "all cells in a 20 km analysis-grid block share one deterministic fold; blocks shuffled with fixed seed",
        "interpretation": "Spatial group IDs only. They are not train/test labels and fold balance must be assessed after verified targets and negative/background sampling exist.",
        "status": "prepared",
    }


def candidate_rows(path: Path, geom: Any, grid: dict[str, Any], fold_map: dict[int, tuple[int, str]]) -> list[dict[str, Any]]:
    frame = gpd.read_file(path)
    if frame.empty or frame.crs is None:
        return []
    frame = frame.to_crs(grid["crs"])
    width, height = int(grid["width"]), int(grid["height"])
    transform = from_origin(float(grid["x0"]), float(grid["y0"]), float(grid["res_m"]), float(grid["res_m"]))
    geometries = []
    for source_index, geometry in enumerate(frame.geometry):
        if geometry is None or geometry.is_empty:
            continue
        if not geometry.is_valid:
            repair = getattr(geometry, "make_valid", None)
            geometry = repair() if repair is not None else geometry.buffer(0)
        if not geometry.is_empty:
            geometries.append((geometry, source_index + 1))
    if not geometries:
        return []
    mask = rasterize(geometries, out_shape=(height, width), transform=transform, fill=0, all_touched=False, dtype="int32")
    rows, cols = np.where(mask > 0)
    year_match = re.search(r"20\d{2}", path.stem)
    year = int(year_match.group(0)) if year_match else None
    hazard = "flood" if "flood" in path.name.lower() else "landslide"
    source_count = len(frame)
    result = []
    for row, col in zip(rows.tolist(), cols.tolist()):
        cell_id = row * width + col
        if cell_id not in fold_map:
            continue
        fold, block = fold_map.get(cell_id, (-1, ""))
        result.append({
            "hazard": hazard, "event_year_candidate": year, "cell_id": cell_id,
            "candidate_presence": 1, "candidate_label_kind": "map-derived positive candidate",
            "source_feature_index": int(mask[row, col] - 1),
            "source_file": path.relative_to(ROOT).as_posix(), "source_feature_count": source_count,
            "spatial_block_id": block, "spatial_fold_5": fold,
            "event_date": None,
            "interpretation": "Unrecorded cells are unknown; this positive-only map-derived candidate is not a verified training label.",
        })
    return result


def build_candidate_table(geom: Any, grid: dict[str, Any], folds_path: Path, *, overwrite: bool) -> dict[str, Any]:
    output = MODEL_OUT / "event_candidate_cells_250m.parquet"
    if output.exists() and not overwrite:
        raise FileExistsError(f"Output exists; pass --overwrite: {output.relative_to(ROOT)}")
    if not folds_path.exists():
        return {"status": "not_available", "reason": "Spatial fold table must be generated first"}
    folds = pd.read_parquet(folds_path).set_index("cell_id")
    fold_map = {int(cell): (int(row.spatial_fold_5), str(row.spatial_block_id)) for cell, row in folds.iterrows()}
    sources = sorted((PROCESSED / "flood_layers").glob("flood_extent_20*_kerala.gpkg")) + sorted((PROCESSED / "landslide_layers").glob("landslide_inventory_20*_kerala.gpkg"))
    rows = [candidate for path in sources for candidate in candidate_rows(path, geom, grid, fold_map)]
    if rows:
        frame = pd.DataFrame(rows).drop_duplicates(["hazard", "event_year_candidate", "cell_id", "source_file"])
        frame.to_parquet(output, index=False, compression="zstd")
        counts = frame.groupby(["hazard", "event_year_candidate"], dropna=False).size().reset_index(name="candidate_cells").to_dict("records")
    else:
        frame = pd.DataFrame(columns=["hazard", "event_year_candidate", "cell_id", "candidate_presence", "source_file"])
        frame.to_parquet(output, index=False, compression="zstd")
        counts = []
    return {
        "output": output.relative_to(ROOT).as_posix(), "row_count": len(frame),
        "source_files": [path.relative_to(ROOT).as_posix() for path in sources],
        "candidate_cell_counts": counts,
        "label_policy": "positive-only candidate cells rasterized at 250 m using pixel-center rule; no negative labels generated",
        "status": "prepared" if rows else "not_available",
    }


def build_predictor_matrix(geom: Any, grid: dict[str, Any], folds_path: Path,
                          candidates_path: Path, *, overwrite: bool) -> dict[str, Any]:
    """Stack prepared 250 m feature rasters and group metadata into Parquet."""
    output = MODEL_OUT / "kerala_predictor_matrix_250m.parquet"
    if output.exists() and not overwrite:
        raise FileExistsError(f"Output exists; pass --overwrite: {output.relative_to(ROOT)}")
    if not folds_path.exists():
        return {"status": "not_available", "reason": "Spatial fold table must be generated first"}
    width, height = int(grid["width"]), int(grid["height"])
    res = float(grid["res_m"])
    x0, y0 = float(grid["x0"]), float(grid["y0"])
    transform = from_origin(x0, y0, res, res)
    feature_paths = []
    excluded = {"state_mask", "district_id", "hillshade"}
    for path in sorted((PROCESSED / "feature_engineered").glob("*.tif")):
        if path.stem in excluded or path.stem.endswith("_valid_mask"):
            continue
        feature_paths.append(path)
    dynamic_class = LANDCOVER_OUT / "dynamic_world_2024_class_mode_250m.tif"
    if dynamic_class.exists() and not any(path.stem == "dynamic_world_class" for path in feature_paths):
        feature_paths.append(dynamic_class)
    dynamic_probabilities = LANDCOVER_OUT / "dynamic_world_2024_class_probabilities_250m.tif"
    if dynamic_probabilities.exists():
        with rasterio.open(dynamic_probabilities) as probability_src:
            probability_tags = probability_src.tags()
            probability_ready = (probability_src.count == 9 and bool(probability_src.descriptions)
                                 and "valid_state_grid_cells" in probability_tags
                                 and "processing" in probability_tags)
        if probability_ready:
            feature_paths.append(dynamic_probabilities)
    if not feature_paths:
        return {"status": "not_available", "reason": "No aligned 250 m feature rasters are available"}
    grid_features: list[tuple[Path, list[str]]] = []
    with ExitStack() as stack:
        sources = []
        for path in feature_paths:
            src = stack.enter_context(rasterio.open(path))
            if src.crs is None or src.crs.to_string() != grid["crs"]:
                raise ValueError(f"Feature CRS does not match the common grid: {path.name}")
            if (src.width, src.height) != (width, height) or not np.allclose(tuple(src.transform), tuple(transform), rtol=0, atol=1e-7):
                raise ValueError(f"Feature grid does not match the common 250 m grid: {path.name}")
            descriptions = [description or (path.stem if src.count == 1 else f"{path.stem}_band_{band}")
                            for band, description in enumerate(src.descriptions, 1)]
            sources.append((path, src, descriptions))
        names = [name for _, _, descriptions in sources for name in descriptions]
        if len(set(names)) != len(names):
            duplicates = sorted({name for name in names if names.count(name) > 1})
            raise ValueError(f"Duplicate feature names in the 250 m predictor matrix: {duplicates}")
        folds = pd.read_parquet(folds_path)
        cell_count = width * height
        fold_grid = np.full(cell_count, 255, dtype="uint8")
        district_grid = np.full(cell_count, -1, dtype="int16")
        fold_grid[folds["cell_id"].to_numpy(dtype="int64")] = folds["spatial_fold_5"].to_numpy(dtype="uint8")
        district_grid[folds["cell_id"].to_numpy(dtype="int64")] = folds["district_id"].to_numpy(dtype="int16")
        fold_grid = fold_grid.reshape(height, width)
        district_grid = district_grid.reshape(height, width)
        flood_positive = np.full(cell_count, np.nan, dtype="float32")
        landslide_positive = np.full(cell_count, np.nan, dtype="float32")
        if candidates_path.exists():
            candidate_frame = pd.read_parquet(candidates_path, columns=["hazard", "cell_id", "candidate_presence"])
            for hazard, target in (("flood", flood_positive), ("landslide", landslide_positive)):
                cell_ids = candidate_frame.loc[candidate_frame["hazard"].eq(hazard), "cell_id"].unique()
                target[cell_ids.astype("int64")] = 1.0
        flood_positive = flood_positive.reshape(height, width)
        landslide_positive = landslide_positive.reshape(height, width)
        in_state = geometry_mask([mapping(geom)], out_shape=(height, width), transform=transform,
                                 invert=True, all_touched=False)
        output.parent.mkdir(parents=True, exist_ok=True)
        started = time.perf_counter()
        writer = None
        output_schema = None
        row_count = 0
        feature_valid_counts = {name: 0 for name in names}
        try:
            for row_off in range(0, height, 256):
                for col_off in range(0, width, 256):
                    window = Window(col_off, row_off, min(256, width - col_off), min(256, height - row_off))
                    r0, r1 = int(row_off), int(row_off + window.height)
                    c0, c1 = int(col_off), int(col_off + window.width)
                    mask = in_state[r0:r1, c0:c1]
                    local_rows, local_cols = np.nonzero(mask)
                    if not len(local_rows):
                        continue
                    absolute_rows = local_rows + r0
                    absolute_cols = local_cols + c0
                    cell_ids = absolute_rows.astype("int64") * width + absolute_cols
                    frame: dict[str, Any] = {
                        "cell_id": cell_ids,
                        "row": absolute_rows.astype("int32"),
                        "col": absolute_cols.astype("int32"),
                        "x_utm_m": (x0 + (absolute_cols + 0.5) * res).astype("float32"),
                        "y_utm_m": (y0 - (absolute_rows + 0.5) * res).astype("float32"),
                        "district_id": district_grid[r0:r1, c0:c1][local_rows, local_cols],
                        "spatial_fold_5": fold_grid[r0:r1, c0:c1][local_rows, local_cols],
                        "flood_positive_candidate": flood_positive[r0:r1, c0:c1][local_rows, local_cols],
                        "landslide_positive_candidate": landslide_positive[r0:r1, c0:c1][local_rows, local_cols],
                    }
                    fc = np.floor((frame["x_utm_m"] - x0) / 20_000.0).astype("int32")
                    fr = np.floor((y0 - frame["y_utm_m"]) / 20_000.0).astype("int32")
                    frame["spatial_block_id"] = np.char.add(
                        np.char.add("E", np.char.zfill(fc.astype(str), 2)),
                        np.char.add("_N", np.char.zfill(fr.astype(str), 2)),
                    )
                    frame["split_role_candidate"] = np.where(frame["spatial_fold_5"] == 0,
                                                              "spatial_test_candidate", "spatial_train_cv_candidate")
                    for path, src, descriptions in sources:
                        values = src.read(window=window, masked=True)
                        for band, name in enumerate(descriptions):
                            arr = values[band].astype("float32").filled(np.nan)
                            frame[name] = arr[local_rows, local_cols]
                            feature_valid_counts[name] += int(np.isfinite(frame[name]).sum())
                    chunk = pd.DataFrame(frame)
                    table = pa.Table.from_pandas(chunk, preserve_index=False)
                    if writer is None:
                        output_schema = table.schema
                        writer = pq.ParquetWriter(output, output_schema, compression="zstd")
                    else:
                        table = table.cast(output_schema, safe=False)
                    writer.write_table(table, row_group_size=len(chunk))
                    row_count += len(chunk)
        finally:
            if writer is not None:
                writer.close()
    missingness_path = MODEL_OUT / "feature_missingness_250m.csv"
    pd.DataFrame([
        {"feature": name, "valid_cells": count, "missing_cells": row_count - count,
         "missing_pct": 100.0 * (row_count - count) / row_count if row_count else None,
         "interpretation": "Missing feature value; not replaced with zero"}
        for name, count in feature_valid_counts.items()
    ]).to_csv(missingness_path, index=False, encoding="utf-8-sig")
    return {
        "output": output.relative_to(ROOT).as_posix(), "row_count": row_count,
        "feature_missingness": missingness_path.relative_to(ROOT).as_posix(),
        "feature_count": len(names), "feature_names": names,
        "candidate_label_columns": ["flood_positive_candidate", "landslide_positive_candidate"],
        "candidate_label_policy": "1 only where mapped positive evidence exists; null elsewhere, never 0",
        "grid": {"crs": grid["crs"], "resolution_m": res, "width": width, "height": height},
        "spatial_group": "20 km blocks; five fixed folds; fold 0 is a holdout candidate, folds 1-4 are training/CV candidates",
        "status": "prepared",
        "duration_seconds": round(time.perf_counter() - started, 3),
        "limitations": ["Select hazard- and event-time-compatible predictors before fitting.",
                        "Spatial folds require target balance, gap and leakage review before use as a test design.",
                        "Null candidate labels indicate unknown, not event absence."],
    }


def write_feature_dictionary(products: list[dict[str, Any]]) -> Path:
    rows: list[dict[str, Any]] = []
    described_paths: set[str] = set()
    for product in products:
        described_paths.add(product["output"])
        for band in product.get("bands", []):
            rows.append({
                "feature": band["name"], "path": product["output"], "band": band["band"],
                "units": band.get("units", "unspecified"), "source": product["input"],
                "valid_cells": band.get("valid_pixels"), "minimum": band.get("min"),
                "maximum": band.get("max"), "mean": band.get("mean"),
                "spatial_support": product.get("support", "native source support"),
                "temporal_support": product.get("temporal_reference", "filename year candidate"),
                "model_use": "candidate predictor; confirm source, temporal match and leakage before fitting",
            })
    for path in sorted(PROCESSED.rglob("*.tif")):
        relative = path.relative_to(ROOT).as_posix()
        if relative in described_paths:
            continue
        try:
            with rasterio.open(path) as src:
                tags = src.tags()
                for index in range(1, src.count + 1):
                    band_tags = src.tags(index)
                    name = src.descriptions[index - 1] or (path.stem if src.count == 1 else f"{path.stem}_band_{index}")
                    rows.append({
                        "feature": name, "path": relative, "band": index,
                        "units": band_tags.get("units", tags.get("units", "unspecified; consult source metadata")),
                        "source": tags.get("source_file", "see outputs/audit processing manifests"),
                        "valid_cells": None, "minimum": None, "maximum": None, "mean": None,
                        "spatial_support": f"{src.res[0]:g} x {abs(src.res[1]):g} map units; {src.crs}",
                        "temporal_support": tags.get("temporal_reference", "see source and processing metadata"),
                        "model_use": "candidate predictor/exposure/reference layer; verify temporal alignment, NoData and scientific meaning before fitting",
                    })
        except Exception as exc:
            LOGGER.warning("Feature dictionary could not inspect %s: %s", relative, exc)
    dynamic_path = LANDCOVER_OUT / "dynamic_world_2024_class_probabilities_250m.tif"
    dynamic_class_path = LANDCOVER_OUT / "dynamic_world_2024_class_mode_250m.tif"
    if dynamic_path.exists():
        described_paths.add(dynamic_path.relative_to(ROOT).as_posix())
        described_paths.add(dynamic_class_path.relative_to(ROOT).as_posix())
        with rasterio.open(dynamic_path) as src:
            for band, name in enumerate(src.descriptions, 1):
                rows.append({"feature": name, "path": dynamic_path.relative_to(ROOT).as_posix(), "band": band,
                             "units": "probability (0-1)", "source": "KERALA_DYNAMIC_WORLD_2024 tiles",
                             "valid_cells": None, "minimum": None, "maximum": None, "mean": None,
                             "spatial_support": "250 m aggregated from 10 m pixels", "temporal_support": "2024 filename candidate",
                             "model_use": "candidate land-cover predictor; source provenance and target-date fit required"})
        if dynamic_class_path.exists():
            rows.append({"feature": "modal_dominant_landcover_class", "path": dynamic_class_path.relative_to(ROOT).as_posix(),
                         "band": 1, "units": "Dynamic World class code 0-8", "source": "KERALA_DYNAMIC_WORLD_2024 tiles",
                         "valid_cells": None, "minimum": 0, "maximum": 8, "mean": None,
                         "spatial_support": "250 m mode aggregated from 10 m pixels", "temporal_support": "2024 filename candidate",
                         "model_use": "categorical predictor; source provenance and target-date fit required"})
    output = MODEL_OUT / "feature_dictionary.csv"
    output.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_csv(output, index=False, encoding="utf-8-sig")
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--overwrite", action="store_true", help="Replace outputs created by this script; raw inputs are never changed")
    parser.add_argument("--skip-dynamic-world", action="store_true", help="Skip the larger 10 m Dynamic World mosaic and 250 m aggregation")
    parser.add_argument("--skip-native", action="store_true", help="Reuse already prepared annual native-support rasters")
    parser.add_argument("--include-dynamic-world-probabilities", action="store_true",
                        help="Also aggregate all nine 10 m probability bands to 250 m; substantially increases runtime and I/O")
    parser.add_argument("--verbose", action="store_true", help="Enable detailed progress logging")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(message)s")
    if not GRID_JSON.exists():
        raise FileNotFoundError(f"Analysis grid definition is missing: {GRID_JSON}")
    grid = json.loads(GRID_JSON.read_text(encoding="utf-8"))
    geom, _ = load_state_geometry()
    INTERIM.mkdir(parents=True, exist_ok=True)
    if args.skip_native:
        records = describe_existing_native_outputs()
        LOGGER.info("Reusing %d prepared annual layers", len(records))
    else:
        records = []
        processed_inputs: set[Path] = set()
        for pattern in NATIVE_PRODUCTS:
            candidates = sorted(RAW.glob(pattern))
            # Ignore a (1), (2), ... download only after verifying it is byte-identical.
            unique_by_name: dict[str, Path] = {}
            for path in candidates:
                canonical = re.sub(r" \(\d+\)(?=\.tif$)", "", path.name, flags=re.I)
                previous = unique_by_name.get(canonical)
                if previous is not None:
                    if sha256(previous) != sha256(path):
                        raise ValueError(f"Duplicate-name rasters differ; review before processing: {previous.name}; {path.name}")
                    continue
                unique_by_name[canonical] = path
            for path in unique_by_name.values():
                if path in processed_inputs:
                    continue
                processed_inputs.add(path)
                LOGGER.info("Preparing %s", path.name)
                row = process_native_stack(path, geom, overwrite=args.overwrite)
                records.append(row)
    if not args.skip_dynamic_world:
        LOGGER.info("Aggregating Dynamic World tiles onto the 250 m analysis grid")
        dynamic = process_dynamic_world(geom, grid, overwrite=args.overwrite,
                                       include_probabilities=args.include_dynamic_world_probabilities)
    else:
        dynamic = describe_existing_dynamic_world_output()
    LOGGER.info("Preparing the daily IMD rainfall series")
    imd_rainfall = process_imd_daily_rainfall(geom, overwrite=args.overwrite)
    folds = build_spatial_folds(grid, geom, overwrite=args.overwrite)
    folds_path = ROOT / folds["output"]
    candidates = build_candidate_table(geom, grid, folds_path, overwrite=args.overwrite)
    matrix = build_predictor_matrix(geom, grid, folds_path, ROOT / candidates["output"], overwrite=args.overwrite)
    dictionary = write_feature_dictionary(records)
    if imd_rainfall.get("status") == "processed":
        dictionary_frame = pd.read_csv(dictionary)
        dictionary_frame = pd.concat([dictionary_frame, pd.DataFrame([
            {"feature": "imd_rain_mm_day", "path": imd_rainfall["outputs"][0], "band": None,
             "units": "mm/day", "source": imd_rainfall["input"], "valid_cells": imd_rainfall["valid_observations"],
             "minimum": imd_rainfall["valid_value_min_mm_day"], "maximum": imd_rainfall["valid_value_max_mm_day"],
             "mean": None, "spatial_support": "0.25 degree; Kerala grid-cell centers", "temporal_support": "daily, 2020-01-01 to 2025-12-31",
             "model_use": "daily rainfall candidate; inspect annual completeness and align to target dates"},
            {"feature": "imd_annual_precipitation_observed_mm", "path": imd_rainfall["outputs"][1], "band": None,
             "units": "mm/year only when complete_year is true", "source": imd_rainfall["input"],
             "valid_cells": imd_rainfall["annual_complete_cell_years"], "minimum": None, "maximum": None, "mean": None,
             "spatial_support": "0.25 degree; Kerala grid-cell centers", "temporal_support": "annual, 2020-2025; cell-year completeness flag included",
             "model_use": "candidate rainfall summary; incomplete annual totals are null"},
        ])], ignore_index=True)
        dictionary_frame.to_csv(dictionary, index=False, encoding="utf-8-sig")
    log_path = INTERIM / "preprocessing_log.csv"
    log_rows = list(records)
    if dynamic.get("status") in {"processed", "reused_existing_output"}:
        log_rows.append({"input": ";".join(dynamic["inputs"]), "output": ";".join(dynamic["outputs"]),
                         "operation": dynamic["operation"], "crs": grid["crs"], "resolution": [grid["res_m"], grid["res_m"]],
                         "valid_boundary_pixels": dynamic["valid_state_grid_cells"],
                         "output_bytes": sum((ROOT / value).stat().st_size for value in dynamic["outputs"]),
                         "duration_seconds": dynamic.get("duration_seconds"), "status": dynamic["status"]})
    if imd_rainfall.get("status") == "processed":
        log_rows.append({"input": imd_rainfall["input"], "output": ";".join(imd_rainfall["outputs"]),
                         "operation": "export /rain group to daily Parquet and completeness-checked annual summaries",
                         "crs": imd_rainfall["coordinate_crs"], "resolution": imd_rainfall["grid_spacing_degrees"],
                         "valid_boundary_pixels": imd_rainfall["kerala_grid_cell_centers"],
                         "output_bytes": sum((ROOT / value).stat().st_size for value in imd_rainfall["outputs"]),
                         "duration_seconds": imd_rainfall["duration_seconds"], "status": imd_rainfall["status"]})
    log_rows.extend([
        {"input": ";".join(candidates.get("source_files", [])), "output": candidates.get("output"),
         "operation": candidates.get("label_policy"), "status": candidates.get("status")},
        {"input": "prepared Kerala state boundary", "output": folds.get("output"),
         "operation": folds.get("assignment_rule"), "status": folds.get("status")},
        {"input": "prepared 250 m feature rasters", "output": matrix.get("output"),
         "operation": "windowed feature stack with positive-only candidate columns and spatial groups", "status": matrix.get("status")},
    ])
    with log_path.open("w", newline="", encoding="utf-8-sig") as stream:
        fields = ["input", "output", "operation", "crs", "resolution", "valid_boundary_pixels", "output_bytes", "duration_seconds", "status"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in log_rows:
            writer.writerow({key: json.dumps(row.get(key), ensure_ascii=False) if isinstance(row.get(key), (list, dict)) else row.get(key) for key in fields})
    readiness = {
        "generated_utc": now_utc(),
        "project_root": ROOT.as_posix(),
        "existing_preprocessing": "Boundary, terrain, soil, WorldCover, WorldPop, CHIRPS, drought candidates, OSM and 2018/2019 map-derived event layers are documented in the existing manifests and notebooks.",
        "annual_native_products": records,
        "dynamic_world_2024": dynamic,
        "imd_daily_rainfall": imd_rainfall,
        "spatial_folds": folds,
        "event_candidates": candidates,
        "predictor_matrix": matrix,
        "feature_dictionary": dictionary.relative_to(ROOT).as_posix(),
        "preprocessing_log": log_path.relative_to(ROOT).as_posix(),
        "model_readiness": {
            "flood": "Not ready for supervised training: map-derived 2018/2019 candidate extents have year-only timing, no independent map accuracy and no verified negatives.",
            "landslide": "Not ready for supervised training: approximate PDF marker locations are not surveyed coordinates, events are not fully dated and no verified negatives are supplied.",
            "drought": "Not ready for prediction: drought indicator reference date, units/method and consistent time series are not documented.",
            "other_hazards": "No suitable observed event labels were identified for cyclone, coastal erosion, heatwave, wildfire or cascades in the supplied raw repository.",
            "split_design": "Five fixed spatial folds over 20 km blocks are provided for future group-based validation. Fold assignment does not establish label validity or replace a target-aware spatial holdout design.",
        },
        "limitations": [
            "Annual source filenames are candidate temporal labels; native band descriptions do not establish provider or exact observation period.",
            "Climate products retain their 5 km or approximately 11.1 km native support. Do not interpret upscaled/resampled copies as new spatial information.",
            "Dynamic World is aggregated to the project's 250 m grid; acquisition dates and compositing method are absent from embedded metadata.",
            "Blank or NaN cells remain missing; zeros in active-fire detection layers are preserved as valid observations where present.",
            "No unrecorded cell has been converted to a hazard-free label.",
        ],
    }
    assessment_path = INTERIM / "dataset_readiness.json"
    assessment_path.write_text(json.dumps(readiness, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    LOGGER.info("Prepared %d annual source layers; Dynamic World status: %s", len(records), dynamic.get("status"))
    LOGGER.info("Spatial folds: %s", folds["output"])
    LOGGER.info("Positive event candidates: %s", candidates.get("row_count", 0))
    LOGGER.info("Assessment: %s", assessment_path.relative_to(ROOT))


if __name__ == "__main__":
    main()
