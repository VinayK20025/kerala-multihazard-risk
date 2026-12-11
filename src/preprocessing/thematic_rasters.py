"""Windowed, provenance-aware preparation of the available raster inputs."""
from __future__ import annotations

import csv
import json
import logging
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import geopandas as gpd
import numpy as np
import rasterio
import yaml
from pyproj import Geod
from rasterio.features import geometry_mask, rasterize
from rasterio.transform import Affine
from rasterio.windows import Window, transform as window_transform
from rasterio.warp import reproject, Resampling
from shapely.geometry import Point, box, mapping

LOGGER = logging.getLogger("thematic_rasters")
GEOD = Geod(ellps="WGS84")
WORLD_COVER_CLASSES = {
    10: "Tree cover", 20: "Shrubland", 30: "Grassland", 40: "Cropland",
    50: "Built-up", 60: "Bare/sparse vegetation", 70: "Snow and ice",
    80: "Permanent water bodies", 90: "Herbaceous wetland", 95: "Mangroves",
    100: "Moss and lichen",
}


def load_config(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


def load_study_area(root: Path, config: dict[str, Any]) -> tuple[Any, gpd.GeoDataFrame]:
    study = config["study_area"]
    state = gpd.read_file(root / study["state_boundary_file"], layer=study["state_boundary_layer"])
    districts = gpd.read_file(root / study["district_boundary_file"], layer=study["district_boundary_layer"])
    if state.empty or districts.empty or state.crs is None or districts.crs is None:
        raise ValueError("State or district boundary is empty or has no CRS; raster processing is stopped.")
    if len(state) != 1 or len(districts) != 14:
        raise ValueError(f"Expected 1 state and 14 districts; found {len(state)} and {len(districts)}.")
    if not state.geometry.is_valid.all() or not districts.geometry.is_valid.all():
        raise ValueError("Invalid boundary geometry found; repair and revalidate before raster processing.")
    return state.geometry.iloc[0], districts


def _aligned_extent(bounds: tuple[float, float, float, float], anchor_x: float,
                    anchor_y: float, dx: float, dy_abs: float) -> tuple[float, float, float, float]:
    minx, miny, maxx, maxy = bounds
    left = anchor_x + np.floor((minx - anchor_x) / dx) * dx
    right = anchor_x + np.ceil((maxx - anchor_x) / dx) * dx
    top = anchor_y + np.ceil((maxy - anchor_y) / dy_abs) * dy_abs
    bottom = anchor_y + np.floor((miny - anchor_y) / dy_abs) * dy_abs
    return float(left), float(bottom), float(right), float(top)


def _valid_values(data: np.ndarray, nodata: float | int | None,
                  extra_nodata: Iterable[float] = ()) -> np.ndarray:
    valid = np.isfinite(data) if np.issubdtype(data.dtype, np.floating) else np.ones(data.shape, dtype=bool)
    if nodata is not None:
        if isinstance(nodata, float) and np.isnan(nodata):
            valid &= ~np.isnan(data)
        else:
            valid &= data != nodata
    for value in extra_nodata:
        valid &= data != value
    return valid


def windowed_mosaic_clip(
    inputs: list[Path],
    boundary_geometry_wgs84: Any,
    output: Path,
    *,
    nodata: float | int,
    extra_source_nodata: tuple[float, ...] = (),
    categorical: bool = False,
    tags: dict[str, str] | None = None,
    block_size: int = 512,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Mosaic same-grid rasters and mask to a polygon using bounded windows.

    No input is reprojected or resampled. Sources must share a CRS, resolution,
    grid alignment and band data type. Missing source coverage remains NoData.
    """
    if output.exists() and not overwrite:
        raise FileExistsError(f"Output already exists; pass --overwrite to replace it: {output}")
    if not inputs:
        raise FileNotFoundError("No raster source files were selected.")
    output.parent.mkdir(parents=True, exist_ok=True)
    sources = [rasterio.open(path) for path in inputs]
    try:
        first = sources[0]
        if first.crs is None:
            raise ValueError(f"Source has no CRS: {inputs[0]}")
        if first.count < 1:
            raise ValueError(f"Source has no bands: {inputs[0]}")
        dx, dy = first.res[0], abs(first.res[1])
        for src, path in zip(sources[1:], inputs[1:]):
            if src.crs != first.crs or src.dtypes[0] != first.dtypes[0]:
                raise ValueError(f"Mosaic sources have inconsistent CRS or data type: {path}")
            if not np.isclose(src.res[0], dx, rtol=0, atol=1e-12) or not np.isclose(abs(src.res[1]), dy, rtol=0, atol=1e-12):
                raise ValueError(f"Mosaic sources have different resolution: {path}")
            if not np.isclose((src.transform.c - first.transform.c) / dx,
                              round((src.transform.c - first.transform.c) / dx), atol=1e-7):
                raise ValueError(f"Mosaic sources are not aligned to the same x grid: {path}")
            if not np.isclose((src.transform.f - first.transform.f) / dy,
                              round((src.transform.f - first.transform.f) / dy), atol=1e-7):
                raise ValueError(f"Mosaic sources are not aligned to the same y grid: {path}")
        boundary_in_source_crs = gpd.GeoSeries([boundary_geometry_wgs84], crs="EPSG:4326").to_crs(first.crs).iloc[0]
        bounds = _aligned_extent(boundary_in_source_crs.bounds, first.transform.c,
                                 first.transform.f, dx, dy)
        left, bottom, right, top = bounds
        width = int(round((right - left) / dx))
        height = int(round((top - bottom) / dy))
        if width <= 0 or height <= 0:
            raise ValueError(f"Invalid output dimensions for {output.name}: {width} x {height}")
        transform = Affine(dx, 0, left, 0, -dy, top)
        profile = {
            "driver": "GTiff", "width": width, "height": height, "count": 1,
            "dtype": first.dtypes[0], "crs": first.crs, "transform": transform,
            "nodata": nodata, "compress": "DEFLATE", "predictor": 2 if np.issubdtype(np.dtype(first.dtypes[0]), np.floating) else 1,
            "tiled": True, "blockxsize": 512, "blockysize": 512, "BIGTIFF": "IF_SAFER",
        }
        state_shape = mapping(boundary_in_source_crs)
        inside_pixels = valid_pixels = 0
        with rasterio.open(output, "w", **profile) as dst:
            for row_off in range(0, height, block_size):
                h = min(block_size, height - row_off)
                for col_off in range(0, width, block_size):
                    w = min(block_size, width - col_off)
                    win = Window(col_off, row_off, w, h)
                    block_transform = window_transform(win, transform)
                    block = np.full((h, w), nodata, dtype=np.dtype(first.dtypes[0]))
                    for src in sources:
                        block_bounds = rasterio.windows.bounds(win, transform)
                        sleft, sbottom, sright, stop = src.bounds
                        if sright <= block_bounds[0] or sleft >= block_bounds[2] or stop <= block_bounds[1] or sbottom >= block_bounds[3]:
                            continue
                        intersect_left = max(block_bounds[0], sleft)
                        intersect_right = min(block_bounds[2], sright)
                        intersect_bottom = max(block_bounds[1], sbottom)
                        intersect_top = min(block_bounds[3], stop)
                        dc = int(round((intersect_left - block_bounds[0]) / dx))
                        sc = int(round((intersect_left - sleft) / dx))
                        dr = int(round((block_bounds[3] - intersect_top) / dy))
                        sr = int(round((stop - intersect_top) / dy))
                        ow = min(w - dc, src.width - sc, int(round((intersect_right - intersect_left) / dx)))
                        oh = min(h - dr, src.height - sr, int(round((intersect_top - intersect_bottom) / dy)))
                        if ow <= 0 or oh <= 0:
                            continue
                        src_window = Window(sc, sr, ow, oh)
                        values = src.read(1, window=src_window)
                        existing = block[dr:dr + oh, dc:dc + ow]
                        source_valid = _valid_values(values, src.nodata, extra_source_nodata)
                        write_mask = source_valid & (existing == nodata)
                        existing[write_mask] = values[write_mask]
                    inside = geometry_mask([state_shape], out_shape=(h, w), transform=block_transform,
                                           invert=True, all_touched=False)
                    block[~inside] = nodata
                    inside_pixels += int(inside.sum())
                    valid_pixels += int((inside & _valid_values(block, nodata)).sum())
                    dst.write(block, 1, window=win)
            layer_tags = {
                "source_files": ";".join(path.name for path in inputs),
                "processing": "same-grid windowed mosaic; polygon mask; no resampling",
                "boundary_crs": "EPSG:4326",
                "boundary_mask_rule": "pixel center within state geometry; all_touched=false",
                "valid_pixels_inside_state": str(valid_pixels),
                "mask_pixels_in_state_bbox": str(inside_pixels),
                "coverage_fraction_by_pixel_count": str(valid_pixels / inside_pixels if inside_pixels else 0),
                "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "categorical": str(categorical).lower(),
            }
            if tags:
                layer_tags.update(tags)
            dst.update_tags(**layer_tags)
        return {
            "output": output.as_posix(), "dimensions": [width, height],
            "crs": first.crs.to_string(), "resolution": [dx, dy],
            "nodata": nodata, "inside_pixels_in_bbox": inside_pixels,
            "valid_pixels_inside_state": valid_pixels,
            "coverage_fraction_by_pixel_count": valid_pixels / inside_pixels if inside_pixels else 0,
            "source_files": [path.as_posix() for path in inputs],
        }
    finally:
        for src in sources:
            src.close()


def _cell_area_km2(transform: Affine, row: int) -> float:
    west = transform.c
    east = west + transform.a
    north = transform.f + row * transform.e
    south = north + transform.e
    area, _ = GEOD.polygon_area_perimeter([west, east, east, west], [north, north, south, south])
    return abs(area) / 1_000_000


def create_population_density(population_path: Path, output: Path, *,
                             nodata: float, overwrite: bool = False) -> dict[str, Any]:
    if output.exists() and not overwrite:
        raise FileExistsError(f"Output already exists; pass --overwrite: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    total = 0.0
    valid_count = 0
    with rasterio.open(population_path) as src:
        if src.crs is None or src.crs.to_epsg() != 4326:
            raise ValueError("Population area calculation currently requires an EPSG:4326 source grid.")
        profile = src.profile.copy()
        profile.update(driver="GTiff", dtype="float32", nodata=nodata, compress="DEFLATE",
                       predictor=3, tiled=True, blockxsize=512, blockysize=512, BIGTIFF="IF_SAFER")
        with rasterio.open(output, "w", **profile) as dst:
            for _, window in src.block_windows(1):
                values = src.read(1, window=window).astype(np.float32, copy=False)
                out = np.full(values.shape, nodata, dtype=np.float32)
                valid = _valid_values(values, src.nodata)
                for local_row in range(values.shape[0]):
                    row = int(window.row_off + local_row)
                    area = _cell_area_km2(src.transform, row)
                    row_valid = valid[local_row]
                    if area > 0:
                        out[local_row, row_valid] = values[local_row, row_valid] / area
                        total += float(values[local_row, row_valid].sum())
                        valid_count += int(row_valid.sum())
                dst.write(out, 1, window=window)
            dst.update_tags(
                source="WorldPop unconstrained 2024 R2024A v1",
                variable="estimated population per grid cell divided by WGS84 geodesic pixel area",
                units="persons per square kilometre",
                source_grid_population_counts_preserved="true",
                resampling="none",
                nodata_source=str(src.nodata),
                created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            )
        return {"output": output.as_posix(), "valid_source_cells": valid_count,
                "population_count_sum_before_density": total, "units": "persons/km2"}


def summarize_raster_by_zones(raster_path: Path, zones: gpd.GeoDataFrame,
                              zone_field: str, output_csv: Path,
                              *, value_kind: str) -> list[dict[str, Any]]:
    """Windowed pixel-center zonal summaries in a geographic native grid."""
    if zone_field not in zones.columns:
        raise KeyError(f"Zone identifier field not found: {zone_field}")
    if zones.crs is None:
        raise ValueError("Zone layer has no CRS.")
    rows: dict[str, dict[str, float]] = defaultdict(lambda: {"sum": 0.0, "weight": 0.0, "n": 0, "min": math_inf(), "max": -math_inf()})
    with rasterio.open(raster_path) as src:
        if src.crs is None or src.crs.to_epsg() != 4326:
            raise ValueError("Zonal summaries expect the original EPSG:4326 source grid.")
        projected = zones.to_crs(src.crs)
        shapes = [(mapping(g), i + 1) for i, g in enumerate(projected.geometry)]
        zone_names = {i + 1: str(name) for i, name in enumerate(projected[zone_field])}
        for _, window in src.block_windows(1):
            values = src.read(1, window=window)
            local_transform = window_transform(window, src.transform)
            zone_ids = rasterize(shapes, out_shape=values.shape, transform=local_transform,
                                 fill=0, dtype="uint16", all_touched=False)
            valid = _valid_values(values, src.nodata) & (zone_ids > 0)
            if not valid.any():
                continue
            for local_row in range(values.shape[0]):
                mask = valid[local_row]
                if not mask.any():
                    continue
                cell_area = _cell_area_km2(src.transform, int(window.row_off + local_row))
                ids = zone_ids[local_row, mask]
                vals = values[local_row, mask].astype(np.float64)
                for zone_id in np.unique(ids):
                    zone_mask = ids == zone_id
                    zvals = vals[zone_mask]
                    entry = rows[zone_names[int(zone_id)]]
                    entry["sum"] += float(zvals.sum()) if value_kind == "sum" else float((zvals * cell_area).sum())
                    entry["weight"] += float(zone_mask.sum()) if value_kind == "sum" else float(zone_mask.sum() * cell_area)
                    entry["n"] += int(zone_mask.sum())
                    entry["min"] = min(entry["min"], float(zvals.min()))
                    entry["max"] = max(entry["max"], float(zvals.max()))
    result = []
    for name in sorted(rows):
        stats = rows[name]
        result.append({
            zone_field: name, "valid_cell_count": int(stats["n"]),
            "population_count_sum": stats["sum"] if value_kind == "sum" else None,
            "area_weighted_mean": stats["sum"] / stats["weight"] if stats["weight"] else None,
            "min": stats["min"], "max": stats["max"],
            "value_kind": value_kind,
        })
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(result[0]) if result else [zone_field])
        writer.writeheader()
        writer.writerows(result)
    return result


def summarize_worldcover(worldcover_path: Path, districts: gpd.GeoDataFrame,
                         state_area_km2: float, out_dir: Path) -> dict[str, Any]:
    class_area: dict[int, float] = defaultdict(float)
    district_class_area: dict[tuple[str, int], float] = defaultdict(float)
    district_valid_area: dict[str, float] = defaultdict(float)
    with rasterio.open(worldcover_path) as src:
        projected = districts.to_crs(src.crs)
        shapes = [(mapping(g), i + 1) for i, g in enumerate(projected.geometry)]
        names = {i + 1: str(name) for i, name in enumerate(projected["district_name"])}
        for _, window in src.block_windows(1):
            values = src.read(1, window=window)
            local_transform = window_transform(window, src.transform)
            zone_ids = rasterize(shapes, out_shape=values.shape, transform=local_transform,
                                 fill=0, dtype="uint16", all_touched=False)
            valid = (values != src.nodata) & (values != 0) & (zone_ids > 0)
            if not valid.any():
                continue
            for local_row in range(values.shape[0]):
                row_valid = valid[local_row]
                if not row_valid.any():
                    continue
                area = _cell_area_km2(src.transform, int(window.row_off + local_row))
                classes = values[local_row, row_valid].astype(np.int32)
                ids = zone_ids[local_row, row_valid]
                unique, counts = np.unique(classes, return_counts=True)
                for code, count in zip(unique, counts):
                    class_area[int(code)] += float(count * area)
                combined = ids.astype(np.int64) * 1000 + classes
                unique_pairs, counts = np.unique(combined, return_counts=True)
                for key, count in zip(unique_pairs, counts):
                    zone_id, code = divmod(int(key), 1000)
                    value = float(count * area)
                    district_class_area[(names[zone_id], code)] += value
                    district_valid_area[names[zone_id]] += value
    total_valid_area = sum(class_area.values())
    out_dir.mkdir(parents=True, exist_ok=True)
    with (out_dir / "landcover_class_area.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        fields = ["class_code", "class_name", "area_km2", "percent_of_valid_coverage", "percent_of_kerala_total_area"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for code in sorted(class_area):
            writer.writerow({"class_code": code, "class_name": WORLD_COVER_CLASSES.get(code, "unlisted code"),
                             "area_km2": class_area[code],
                             "percent_of_valid_coverage": 100 * class_area[code] / total_valid_area if total_valid_area else None,
                             "percent_of_kerala_total_area": 100 * class_area[code] / state_area_km2 if state_area_km2 else None})
    with (out_dir / "landcover_district_statistics.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        fields = ["district_name", "class_code", "class_name", "area_km2", "percent_of_valid_district_coverage", "valid_coverage_km2"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for (district, code), area in sorted(district_class_area.items()):
            writer.writerow({"district_name": district, "class_code": code,
                             "class_name": WORLD_COVER_CLASSES.get(code, "unlisted code"),
                             "area_km2": area,
                             "percent_of_valid_district_coverage": 100 * area / district_valid_area[district] if district_valid_area[district] else None,
                             "valid_coverage_km2": district_valid_area[district]})
    return {"valid_landcover_km2": total_valid_area, "state_boundary_km2": state_area_km2,
            "valid_coverage_fraction_of_state": total_valid_area / state_area_km2 if state_area_km2 else 0,
            "class_codes_found": sorted(class_area)}


def summarize_population_by_landcover(population_path: Path, landcover_path: Path,
                                      output_csv: Path) -> dict[str, Any]:
    """Assign each population cell the nearest WorldCover class at its center."""
    rows = []
    with rasterio.open(population_path) as population, rasterio.open(landcover_path) as landcover:
        classes = np.zeros((population.height, population.width), dtype=np.uint8)
        reproject(source=rasterio.band(landcover, 1), destination=classes,
                  src_transform=landcover.transform, src_crs=landcover.crs,
                  src_nodata=landcover.nodata, dst_transform=population.transform,
                  dst_crs=population.crs, dst_nodata=0,
                  resampling=Resampling.nearest, warp_mem_limit=64, num_threads=2)
        counts = population.read(1)
        population_valid = _valid_values(counts, population.nodata) & np.isfinite(counts) & (counts >= 0)
        class_valid = np.isin(classes, list(WORLD_COVER_CLASSES))
        jointly_valid = population_valid & class_valid
        total_population = float(counts[population_valid].astype(np.float64).sum())
        covered_population = float(counts[jointly_valid].astype(np.float64).sum())
        covered_cells = int(jointly_valid.sum())
        for code in sorted(WORLD_COVER_CLASSES):
            mask = jointly_valid & (classes == code)
            if not mask.any():
                continue
            rows.append({"class_code": code, "class_name": WORLD_COVER_CLASSES[code],
                         "estimated_population_2024": float(counts[mask].astype(np.float64).sum()),
                         "population_grid_cells": int(mask.sum()),
                         "population_fraction_of_landcover_valid_cells": float(mask.sum()/covered_cells) if covered_cells else None,
                         "landcover_valid_population_coverage_fraction": covered_population/total_population if total_population else None,
                         "assignment_rule": "nearest WorldCover class at 2024 population-cell center"})
    output_csv.parent.mkdir(parents=True, exist_ok=True)
    with output_csv.open("w", newline="", encoding="utf-8-sig") as stream:
        fields = ["class_code", "class_name", "estimated_population_2024", "population_grid_cells",
                  "population_fraction_of_landcover_valid_cells", "landcover_valid_population_coverage_fraction",
                  "assignment_rule"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader(); writer.writerows(rows)
    return {"summary_file": output_csv.as_posix(), "class_count": len(rows),
            "valid_population_cells_with_landcover": covered_cells,
            "population_coverage_fraction": covered_population/total_population if total_population else None,
            "assignment_rule": "nearest WorldCover class at 2024 population-cell center; partial land-cover coverage excluded"}


def math_inf() -> float:
    return float("inf")


def process_drought_points(raw_dir: Path, state_geometry: Any,
                           output_dir: Path) -> list[dict[str, Any]]:
    import pandas as pd

    output_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for path in sorted(raw_dir.glob("*.txt")):
        if path.name.startswith("India_Drought_Area") or path.name == "Citation.txt":
            continue
        if not (path.name.startswith("CDI_") or path.name.startswith(("SPI_", "SRI_", "SSMI_"))):
            continue
        frame = pd.read_csv(path, sep=r"\s+", header=None, names=["latitude", "longitude", "indicator_value"],
                            na_values=["nan", "NaN", "NA"])
        frame = frame.replace([np.inf, -np.inf], np.nan)
        coordinate_valid = (frame.longitude.between(60, 110) & frame.latitude.between(-5, 40)
                            & frame.longitude.notna() & frame.latitude.notna())
        if not coordinate_valid.any():
            raise ValueError(f"Coordinate ordering does not fit the India grid extent in {path.name}.")
        spatial_rows = frame.loc[coordinate_valid].copy()
        points = gpd.GeoDataFrame(spatial_rows,
                                  geometry=[Point(xy) for xy in zip(spatial_rows.longitude, spatial_rows.latitude)],
                                  crs="EPSG:4326")
        state = gpd.GeoSeries([state_geometry], crs="EPSG:4326").iloc[0]
        kerala = points.loc[points.geometry.intersects(state)].copy()
        kerala["source_file"] = path.name
        kerala["observation_date"] = None
        if path.name.startswith("CDI_"):
            kerala["filename_date_candidate"] = path.stem.split("_")[-1]
        else:
            kerala["filename_date_candidate"] = None
        out = output_dir / f"{path.stem.lower()}_kerala_points.gpkg"
        kerala.to_file(out, layer="indicator_points", driver="GPKG")
        rows.append({"input_file": path.name, "output_file": out.as_posix(), "national_grid_rows": len(frame),
                     "kerala_grid_points": len(kerala), "value_missing_count_in_kerala": int(kerala.indicator_value.isna().sum()),
                     "rows_without_valid_coordinates": int((~coordinate_valid).sum()),
                     "crs": "EPSG:4326", "observation_date": "unknown",
                     "note": "Three-column coordinate grid preserved as points; indicator date/method and severity thresholds unverified."})

    series_path = raw_dir / "India_Drought_Area_Timeseries.txt"
    if series_path.exists():
        table = pd.read_csv(series_path, sep=r"\s+", header=None)
        if table.shape[1] != 9:
            raise ValueError(f"Expected nine numeric fields in {series_path.name}; found {table.shape[1]}.")
        table.columns = ["year", "month", "day"] + [f"unlabeled_value_{i}" for i in range(1, 7)]
        table.insert(0, "date_candidate", pd.to_datetime(table[["year", "month", "day"]], errors="coerce").dt.strftime("%Y-%m-%d"))
        out_series = output_dir / "india_drought_area_timeseries_unlabeled.csv"
        table.to_csv(out_series, index=False)
        rows.append({"input_file": series_path.name, "output_file": out_series.as_posix(),
                     "national_grid_rows": len(table), "kerala_grid_points": 0,
                     "value_missing_count_in_kerala": int(table.isna().sum().sum()),
                     "crs": None, "observation_date": "date_candidate parsed from leading year/month/day columns",
                     "note": "Retained as national/context series; numeric field meanings are absent from source."})
    return rows


def run(root: Path, config_path: Path, products: set[str], overwrite: bool = False) -> dict[str, Any]:
    config = load_config(config_path)
    state_geom, districts = load_study_area(root, config)
    raw_dir = root / config["paths"]["raw"]
    processed = root / config["paths"]["processed"]
    block_size = int(config["raster"].get("block_size", 512))
    manifest: list[dict[str, Any]] = []

    if "dem" in products:
        dem_sources = sorted(raw_dir.glob("N[0-9][0-9]E[0-9][0-9][0-9].tif"))
        boundary = gpd.GeoSeries([state_geom], crs="EPSG:4326").iloc[0]
        selected = []
        for path in dem_sources:
            with rasterio.open(path) as src:
                tile = gpd.GeoSeries([box(*src.bounds)], crs=src.crs).to_crs("EPSG:4326").iloc[0]
                if tile.intersects(boundary):
                    selected.append(path)
        dem_out = processed / "terrain_layers" / "dem_kerala.tif"
        info = windowed_mosaic_clip(selected, state_geom, dem_out, nodata=-32768,
                                    categorical=False, tags={
                                        "source_product": "unknown; no embedded product attribution found",
                                        "vertical_units": "unknown; terrain derivatives withheld pending provenance",
                                        "native_values_preserved": "true",
                                    }, block_size=block_size, overwrite=overwrite)
        manifest.append({"dataset": "elevation", **info,
                         "status": "clipped; source product and vertical units unverified; derivatives withheld"})

    if "worldcover" in products:
        inputs = sorted(raw_dir.glob("ESA_WorldCover_10m_2021_v200_*_Map.tif"))
        out = processed / "landcover_layers" / "landcover_esa_2021_kerala_partial.tif"
        info = windowed_mosaic_clip(inputs, state_geom, out, nodata=0, categorical=True,
                                    tags={"product": "ESA WorldCover 2021 v200", "official_legend_codes": json.dumps(WORLD_COVER_CLASSES),
                                          "coverage_status": "partial; input tile coverage checked against Kerala polygon",
                                          "resampling": "none; native categorical grid preserved"},
                                    block_size=block_size, overwrite=overwrite)
        equal_area_state_km2 = gpd.GeoSeries([state_geom], crs="EPSG:4326").to_crs("EPSG:6933").area.iloc[0] / 1_000_000
        summary = summarize_worldcover(out, districts, equal_area_state_km2,
                                        processed / "landcover_layers" / "statistics")
        manifest.append({"dataset": "landcover", **info, **summary,
                         "status": "partial coverage; class areas are valid-data only; district table reports coverage"})

    if "population" in products:
        source = raw_dir / "ind_pop_2024_UC_100m_R2024A_v1.tif"
        out = processed / "population_layers" / "population_2024_kerala.tif"
        info = windowed_mosaic_clip([source], state_geom, out, nodata=-99999,
                                    tags={"product": "WorldPop unconstrained 2024 R2024A v1",
                                          "value_semantics": "estimated people per source grid cell; not density",
                                          "population_method": "modeled gridded estimates; not observed counts at each cell",
                                          "resampling": "none; native values preserved"},
                                    block_size=block_size, overwrite=overwrite)
        density_path = processed / "population_layers" / "population_density_2024_kerala.tif"
        density = create_population_density(out, density_path, nodata=-99999, overwrite=overwrite)
        summary_path = processed / "population_layers" / "population_exposure_by_district.csv"
        zones = summarize_raster_by_zones(out, districts, "district_name", summary_path, value_kind="sum")
        landcover_path = processed / "landcover_layers" / "landcover_esa_2021_kerala_partial.tif"
        landcover_exposure = None
        if landcover_path.exists():
            landcover_exposure = summarize_population_by_landcover(
                out, landcover_path,
                processed / "population_layers" / "population_exposure_by_landcover_class.csv")
        manifest.append({"dataset": "population", **info,
                         "density_output": density_path.as_posix(), "population_count_sum": density["population_count_sum_before_density"],
                         "district_summary": summary_path.as_posix(), "district_count": len(zones),
                         "landcover_class_summary": landcover_exposure,
                         "status": "clipped; population grid values retained as estimated counts per cell; district pixel-center sums"})

    if "rainfall" in products:
        for year in (2024, 2025):
            source = raw_dir / f"chirps-v3.0.{year}.tif"
            out = processed / "rainfall_layers" / f"rainfall_{year}_annual_kerala.tif"
            info = windowed_mosaic_clip([source], state_geom, out, nodata=-9999,
                                        extra_source_nodata=(-9999,),
                                        tags={"product": "CHIRPS v3 annual", "period": str(year),
                                              "units": "mm per calendar year", "source_nodata_metadata": "undefined; -9999 sentinel detected and masked",
                                              "resampling": "none; native 0.05 degree grid preserved"},
                                        block_size=block_size, overwrite=overwrite)
            stats = summarize_raster_by_zones(out, districts, "district_name",
                                              processed / "rainfall_layers" / f"rainfall_{year}_district_statistics.csv",
                                              value_kind="area_weighted_mean")
            manifest.append({"dataset": f"rainfall_{year}", **info,
                             "district_summary": f"rainfall_{year}_district_statistics.csv", "district_count": len(stats),
                             "status": "annual total; single-year rainfall, not a climatological normal"})
        a = processed / "rainfall_layers" / "rainfall_2024_annual_kerala.tif"
        b = processed / "rainfall_layers" / "rainfall_2025_annual_kerala.tif"
        if a.exists() and b.exists():
            with rasterio.open(a) as r24, rasterio.open(b) as r25:
                if (r24.width, r24.height, r24.transform, r24.crs) != (r25.width, r25.height, r25.transform, r25.crs):
                    raise ValueError("CHIRPS yearly clips are not on the same native grid; difference was not generated.")
                diff_profile = r24.profile.copy()
                diff_profile.update(dtype="float32", nodata=-9999, compress="DEFLATE", predictor=3,
                                    tiled=True, blockxsize=512, blockysize=512)
                diff_path = processed / "rainfall_layers" / "rainfall_difference_2025_minus_2024_kerala.tif"
                if diff_path.exists() and not overwrite:
                    raise FileExistsError(f"Output already exists; pass --overwrite: {diff_path}")
                with rasterio.open(diff_path, "w", **diff_profile) as dst:
                    for _, window in r24.block_windows(1):
                        x, y = r24.read(1, window=window), r25.read(1, window=window)
                        valid = _valid_values(x, r24.nodata) & _valid_values(y, r25.nodata)
                        result = np.full(x.shape, -9999, dtype=np.float32)
                        result[valid] = y[valid] - x[valid]
                        dst.write(result, 1, window=window)
                    dst.update_tags(units="mm per annual total; 2025 minus 2024", sources="CHIRPS v3 annual 2024; CHIRPS v3 annual 2025",
                                    note="Comparable annual grid difference; not a long-term anomaly", created_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
                manifest.append({"dataset": "rainfall_difference", "output": diff_path.as_posix(),
                                 "status": "generated on common grid; annual difference is not a climatological anomaly"})

    if "drought" in products:
        drought_rows = process_drought_points(raw_dir, state_geom, processed / "drought_layers")
        manifest.extend({"dataset": "drought", **row, "status": row["note"]} for row in drought_rows)

    audit_dir = root / config["paths"]["audit"]
    audit_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = audit_dir / "raster_processing_manifest.json"
    prior = {}
    if manifest_path.exists():
        try:
            prior = json.loads(manifest_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            prior = {}
    replaced_datasets: set[str] = set()
    for product in products:
        if product == "dem":
            replaced_datasets.add("elevation")
        elif product == "worldcover":
            replaced_datasets.add("landcover")
        elif product == "population":
            replaced_datasets.add("population")
        elif product == "rainfall":
            replaced_datasets.update({"rainfall_2024", "rainfall_2025", "rainfall_difference"})
        elif product == "drought":
            replaced_datasets.add("drought")
    retained = [row for row in prior.get("datasets", []) if row.get("dataset") not in replaced_datasets]
    merged_manifest = retained + manifest
    all_products = sorted(set(prior.get("processed_products", [])) | products)
    manifest_path.write_text(json.dumps({"generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                         "config": config_path.relative_to(root).as_posix(),
                                         "processed_products": all_products, "datasets": merged_manifest},
                                        indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    return {"manifest": manifest_path, "datasets": merged_manifest}
