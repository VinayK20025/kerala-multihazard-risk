from __future__ import annotations

import json
import math
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import rasterize
from rasterio.transform import from_origin
from shapely import make_valid
from shapely.ops import unary_union

from .common import write_frame, write_json


def _read_layer(path: Path, layer: str | None = None) -> gpd.GeoDataFrame:
    frame = gpd.read_file(path, layer=layer)
    if frame.crs is None:
        raise ValueError(f"Missing CRS: {path}")
    return frame


def _normal_name(value: object) -> str:
    return " ".join(str(value or "").casefold().replace("&", "and").split())


def stable_cell_ids(rows: np.ndarray, cols: np.ndarray, left: float, top: float, resolution: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return globally anchored UTM row/column and stable signed-int64 cell IDs."""
    x_center = left + (np.asarray(cols, dtype=np.float64) + 0.5) * resolution
    y_center = top - (np.asarray(rows, dtype=np.float64) + 0.5) * resolution
    global_col = np.floor(x_center / resolution).astype(np.int64)
    global_row = np.floor(y_center / resolution).astype(np.int64)
    cell_id = (global_row << np.int64(32)) | global_col
    return cell_id, global_row, global_col


def _write_geopackage(frame: gpd.GeoDataFrame, path: Path, layer: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite existing processed layer: {path}")
    tmp = path.with_name(path.stem + ".tmp.gpkg")
    if tmp.exists():
        tmp.unlink()
    frame.to_file(tmp, layer=layer, driver="GPKG", engine="pyogrio")
    tmp.replace(path)


def create_reference_and_grid(project_root: Path, config: dict, logger) -> dict:
    raw = project_root / config["paths"]["raw"]
    processed = project_root / config["paths"]["processed"]
    metadata = project_root / config["paths"]["metadata"]
    qc_dir = project_root / config["paths"]["qc"]
    output = processed / "reference"
    output.mkdir(parents=True, exist_ok=True)
    metadata.mkdir(parents=True, exist_ok=True)
    qc_dir.mkdir(parents=True, exist_ok=True)

    # Use the project-selected boundary as the working boundary and compare it with raw geoBoundaries.
    # The raw provider files remain untouched; invalid geometries are repaired only in this derived copy.
    boundary_path = processed / "base_layers" / "kerala_state_boundary.gpkg"
    districts_path = processed / "base_layers" / "kerala_district_boundaries.gpkg"
    raw_adm1_path = raw / "boundaries" / "geoBoundaries_IND_ADM1.geojson"
    if not boundary_path.exists() or not districts_path.exists():
        raise FileNotFoundError("Expected project-selected state/district boundary candidates are missing.")
    state = _read_layer(boundary_path, "kerala_state")
    districts = _read_layer(districts_path, "kerala_districts")
    raw_adm1 = _read_layer(raw_adm1_path)
    raw_kerala = raw_adm1[raw_adm1["shapeName"].astype(str).str.casefold() == "kerala"]
    if raw_kerala.empty:
        raise ValueError("Raw ADM1 source contains no feature named Kerala.")

    state_geom_wgs = unary_union([make_valid(g) for g in state.geometry if g is not None])
    raw_geom_wgs = unary_union([make_valid(g) for g in raw_kerala.geometry if g is not None])
    state_projected = gpd.GeoSeries([state_geom_wgs], crs=state.crs).to_crs(config["spatial"]["analysis_crs"])[0]
    raw_projected = gpd.GeoSeries([raw_geom_wgs], crs=raw_adm1.crs).to_crs(config["spatial"]["analysis_crs"])[0]
    equal_area = config["project"]["area_crs"] if "area_crs" in config["project"] else "EPSG:6933"
    state_6933 = gpd.GeoSeries([state_geom_wgs], crs=state.crs).to_crs(equal_area)[0]
    raw_6933 = gpd.GeoSeries([raw_geom_wgs], crs=raw_adm1.crs).to_crs(equal_area)[0]
    symmetric_difference_km2 = state_6933.symmetric_difference(raw_6933).area / 1_000_000
    projected_bounds = list(state_projected.bounds)
    area_km2 = state_6933.area / 1_000_000
    district_count = len(districts)
    district_names_col = "district_name" if "district_name" in districts.columns else "shapeName"

    if not state_geom_wgs.is_valid:
        state_geom_wgs = make_valid(state_geom_wgs)
    state_clean = gpd.GeoDataFrame({"boundary_id": ["kerala_state"], "source_candidate": [str(boundary_path.relative_to(project_root))],
                                   "validation_status": ["partially_verified" if symmetric_difference_km2 > 1 else "verified"]},
                                  geometry=[state_geom_wgs], crs=state.crs)
    district_clean = districts.copy()
    district_clean["geometry"] = district_clean.geometry.map(lambda g: make_valid(g) if g is not None and not g.is_valid else g)
    _write_geopackage(state_clean, output / "kerala_boundary.gpkg", "kerala_boundary")
    _write_geopackage(district_clean, output / "administrative_boundaries.gpkg", "administrative_boundaries")

    # Exact-name crosswalk only; unmatched names are retained as unresolved rather than fuzzy-matched.
    crosswalk = []
    for _, row in district_clean.iterrows():
        district_name = row.get(district_names_col, "")
        candidate = raw / "lgd_districts.geojson"
        matched_name = ""
        match_status = "not_available"
        if candidate.exists():
            try:
                lgd = _read_layer(candidate)
                name_col = next((c for c in lgd.columns if c.casefold() in {"district", "district_name", "name", "dtname"}), None)
                if name_col:
                    matches = lgd[lgd[name_col].map(_normal_name) == _normal_name(district_name)]
                    if len(matches) == 1:
                        matched_name, match_status = str(matches.iloc[0][name_col]), "exact_name_candidate_requires_id_review"
                    else:
                        match_status = "unmatched_or_ambiguous"
            except Exception as exc:
                match_status = f"lookup_failed:{type(exc).__name__}"
        crosswalk.append({"project_district_name": str(district_name),
                          "project_boundary_id": str(row.get("shapeISO", row.get("shapeID", ""))),
                          "lgd_district_name_candidate": matched_name, "match_status": match_status})
    write_frame(pd.DataFrame(crosswalk), output / "administrative_crosswalk.csv")

    resolution = int(config["spatial"]["resolution_m"])
    buffer_m = int(config["spatial"]["processing_buffer_m"])
    minx, miny, maxx, maxy = projected_bounds
    left = math.floor((minx - buffer_m) / resolution) * resolution
    bottom = math.floor((miny - buffer_m) / resolution) * resolution
    right = math.ceil((maxx + buffer_m) / resolution) * resolution
    top = math.ceil((maxy + buffer_m) / resolution) * resolution
    width = int(round((right - left) / resolution))
    height = int(round((top - bottom) / resolution))
    transform = from_origin(left, top, resolution, resolution)
    shape = (height, width)
    state_proj = gpd.GeoSeries([state_geom_wgs], crs=state.crs).to_crs(config["spatial"]["analysis_crs"])[0]
    buffered = state_proj.buffer(buffer_m)
    land_mask = rasterize([(state_proj, 1)], out_shape=shape, transform=transform,
                          fill=0, all_touched=False, dtype="uint8")
    buffer_mask = rasterize([(buffered, 1)], out_shape=shape, transform=transform,
                            fill=0, all_touched=False, dtype="uint8")
    # Supersampled fractional coverage is retained for area-weighted edge-cell summaries.
    high_res_transform = from_origin(left, top, resolution / 4, resolution / 4)
    coverage_hi = rasterize([(state_proj, 1)], out_shape=(height * 4, width * 4),
                            transform=high_res_transform, fill=0, all_touched=False, dtype="uint8")
    land_fraction = coverage_hi.reshape(height, 4, width, 4).mean(axis=(1, 3), dtype=np.float32)
    del coverage_hi

    rows, cols = np.nonzero(buffer_mask)
    x_center = left + (cols.astype(np.float64) + 0.5) * resolution
    y_center = top - (rows.astype(np.float64) + 0.5) * resolution
    cell_id, global_row, global_col = stable_cell_ids(rows, cols, left, top, resolution)
    land_values = land_mask[rows, cols].astype(bool)
    fraction_values = land_fraction[rows, cols]
    grid_index = pd.DataFrame({
        "cell_id": cell_id, "row": rows.astype(np.int32), "column": cols.astype(np.int32),
        "global_row": global_row, "global_column": global_col,
        "center_x_m": x_center, "center_y_m": y_center,
        "in_kerala_land_mask": land_values, "land_fraction_4x4_estimate": fraction_values,
        "cell_area_m2": float(resolution * resolution),
    })
    write_frame(grid_index, output / "grid_index_250m.csv", output / "grid_index_250m.parquet")

    id_grid = np.full(shape, -1, dtype=np.int64)
    id_grid[rows, cols] = cell_id
    transform_profile = {"driver": "GTiff", "width": width, "height": height, "count": 1,
                         "crs": config["spatial"]["analysis_crs"], "transform": transform,
                         "compress": "DEFLATE", "tiled": True, "blockxsize": 512, "blockysize": 512}
    grid_raster = output / "analysis_grid_250m.tif"
    if grid_raster.exists():
        raise FileExistsError(f"Refusing to overwrite existing grid: {grid_raster}")
    with rasterio.open(grid_raster, "w", dtype="int64", nodata=-1, **transform_profile) as dst:
        dst.write(id_grid, 1)
        dst.set_band_description(1, "stable 250 m cell identifier; -1 outside the 10 km processing buffer")
        dst.update_tags(resolution_m=resolution, analysis_crs=config["spatial"]["analysis_crs"],
                        id_rule="(global_row << 32) | global_column", state_boundary=str(boundary_path.relative_to(project_root)))
    mask_raster = output / "kerala_land_mask_250m.tif"
    if mask_raster.exists():
        raise FileExistsError(f"Refusing to overwrite existing mask: {mask_raster}")
    mask = np.full(shape, 255, dtype=np.uint8)
    mask[buffer_mask == 1] = 0
    mask[land_mask == 1] = 1
    with rasterio.open(mask_raster, "w", dtype="uint8", nodata=255, **transform_profile) as dst:
        dst.write(mask, 1)
        dst.set_band_description(1, "1=Kerala land pixel center; 0=within processing buffer outside Kerala; 255=outside buffer")

    expected = {"width": config["spatial"].get("expected_width"), "height": config["spatial"].get("expected_height"),
                "land_cells": config["spatial"].get("expected_land_cells")}
    actual_land_cells = int(land_mask.sum())
    grid_checks = {
        "expected_width_match": width == expected["width"],
        "expected_height_match": height == expected["height"],
        "expected_land_cell_count_match": actual_land_cells == expected["land_cells"],
    }
    grid_definition = {
        "crs": config["spatial"]["analysis_crs"], "area_crs": equal_area, "resolution_m": resolution,
        "processing_buffer_m": buffer_m, "bounds_projected_m": [left, bottom, right, top],
        "width": width, "height": height, "transform": list(transform)[:6],
        "land_mask_rule": "pixel center within validated state boundary; fractional coverage estimated on a 4x4 subgrid",
        "buffer_mask_rule": "pixel center within 10 km buffer around state boundary",
        "stable_cell_id_rule": "(floor(center_y/resolution) << 32) | floor(center_x/resolution) in the projected CRS",
        "land_cell_count": actual_land_cells, "buffer_cell_count": int(buffer_mask.sum()),
        "land_area_from_pixel_centers_km2": actual_land_cells * resolution * resolution / 1_000_000,
        "land_area_equal_area_km2": area_km2, "expected_manuscript_grid": expected,
        "grid_checks": grid_checks,
        "grid_status": "verified" if all(grid_checks.values()) else "partially_verified",
    }
    write_json(grid_definition, output / "grid_definition_250m.json")
    validation = {
        "source_boundary_candidate": str(boundary_path.relative_to(project_root)),
        "raw_comparison_source": str(raw_adm1_path.relative_to(project_root)),
        "state_name_matches": len(raw_kerala), "projected_crs": config["spatial"]["analysis_crs"],
        "projected_bounds_m": projected_bounds, "state_area_equal_area_km2": area_km2,
        "symmetric_difference_to_raw_adm1_km2": symmetric_difference_km2,
        "district_feature_count": district_count,
        "district_name_field": district_names_col,
        "boundary_validation_status": "verified" if symmetric_difference_km2 < 1 and district_count == 14 else "partially_verified",
        "grid": grid_definition,
    }
    write_json(validation, metadata / "BOUNDARY_AND_GRID_VALIDATION.json")
    _make_grid_figure(land_mask, transform, state_proj, qc_dir / "analysis_grid_250m_preview.png")
    logger.info("Created 250 m grid %dx%d; land cells=%d; buffered cells=%d", width, height, actual_land_cells, len(grid_index))
    return {"state_area_km2": area_km2, "state_symdiff_km2": symmetric_difference_km2,
            "grid_width": width, "grid_height": height, "land_cells": actual_land_cells,
            "buffer_cells": len(grid_index), "grid_status": grid_definition["grid_status"]}


def _make_grid_figure(land_mask: np.ndarray, transform, state_geometry, output: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    height, width = land_mask.shape
    left = transform.c
    top = transform.f
    right = left + width * transform.a
    bottom = top + height * transform.e
    fig, ax = plt.subplots(figsize=(7, 9), constrained_layout=True)
    ax.imshow(land_mask, origin="upper", extent=(left, right, bottom, top), cmap="Greys", interpolation="nearest")
    if state_geometry.geom_type == "Polygon":
        geoms = [state_geometry]
    else:
        geoms = list(state_geometry.geoms)
    for geom in geoms:
        x, y = geom.exterior.xy
        ax.plot(x, y, color="#c0392b", linewidth=0.7)
    ax.set_title("Kerala 250 m land mask\nEPSG:32643; cell centers inside state boundary")
    ax.set_xlabel("Easting (m)")
    ax.set_ylabel("Northing (m)")
    fig.savefig(output, dpi=180)
    plt.close(fig)
