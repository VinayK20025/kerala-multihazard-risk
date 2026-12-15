from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import reproject

from .common import write_frame, write_json


def _output_profile(grid_profile: dict, dtype: str, nodata: int | float) -> dict:
    profile = grid_profile.copy()
    profile.update(dtype=dtype, count=1, nodata=nodata, compress="DEFLATE", tiled=True,
                   blockxsize=512, blockysize=512)
    return profile


def _prepare_worldpop(source: Path, out: Path, project_root: Path, grid_path: Path,
                      mask_path: Path, logger) -> dict:
    if out.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {out}")
    with rasterio.open(grid_path) as grid, rasterio.open(mask_path) as mask_ds:
        dst_crs, dst_transform = grid.crs, grid.transform
        width, height = grid.width, grid.height
        dst_profile = grid.profile.copy()
        domain_mask = mask_ds.read(1)
    domain, land = domain_mask != 255, domain_mask == 1
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.stem}.building.tif")
    tmp.unlink(missing_ok=True)
    try:
        with rasterio.open(source) as src:
            dest = np.full((height, width), -99999.0, dtype=np.float32)
            reproject(source=rasterio.band(src, 1), destination=dest,
                      src_transform=src.transform, src_crs=src.crs, src_nodata=src.nodata,
                      dst_transform=dst_transform, dst_crs=dst_crs, dst_nodata=-99999.0,
                      resampling=Resampling.sum, init_dest_nodata=True, num_threads=1)
        dest[~domain] = -99999.0
        with rasterio.open(tmp, "w", **_output_profile(dst_profile, "float32", -99999.0)) as dst:
            dst.write(dest, 1)
            dst.set_band_description(1, "WorldPop estimated persons per 250 m cell; summed from source cell counts")
            dst.update_tags(source="ind_pop_2024_UC_100m_R2024A_v1.tif", resampling="GDAL sum",
                            support="source-native 3 arc-second estimates; 250 m values do not imply 250 m source accuracy",
                            analysis_grid_resolution_m="250")
        tmp.replace(out)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    valid = dest[land & np.isfinite(dest) & (dest >= 0)]
    result = {"dataset_id": "worldpop_2024", "source_path": str(source.relative_to(project_root)),
              "output_path": str(out.relative_to(project_root)), "output_format": "GeoTIFF",
              "status": "processed_successfully", "resampling": "sum",
              "valid_land_cells": int(valid.size), "valid_fraction_of_land": float(valid.size / max(1, land.sum())),
              "sum_person_estimates": float(valid.sum(dtype=np.float64)) if valid.size else None,
              "minimum": float(valid.min()) if valid.size else None,
              "maximum": float(valid.max()) if valid.size else None,
              "mean": float(valid.mean()) if valid.size else None,
              "scientific_limit": "WorldPop modeled persons per native source cell; values are not observed counts and the 250 m grid does not improve native resolution."}
    logger.info("Prepared WorldPop 2024 counts at 250 m; valid land cells=%d", int(valid.size))
    return result


def _prepare_worldcover(sources: list[Path], out: Path, project_root: Path, grid_path: Path,
                        mask_path: Path, logger) -> dict:
    if out.exists():
        raise FileExistsError(f"Refusing to overwrite existing output: {out}")
    with rasterio.open(grid_path) as grid, rasterio.open(mask_path) as mask_ds:
        dst_crs, dst_transform = grid.crs, grid.transform
        width, height = grid.width, grid.height
        dst_profile = grid.profile.copy()
        domain_mask = mask_ds.read(1)
    domain, land = domain_mask != 255, domain_mask == 1
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.stem}.building.tif")
    tmp.unlink(missing_ok=True)
    mosaic = np.zeros((height, width), dtype=np.uint8)
    coverage_sources = []
    try:
        for src_path in sources:
            with rasterio.open(src_path) as src:
                warped = np.zeros((height, width), dtype=np.uint8)
                reproject(source=rasterio.band(src, 1), destination=warped,
                          src_transform=src.transform, src_crs=src.crs, src_nodata=src.nodata,
                          dst_transform=dst_transform, dst_crs=dst_crs, dst_nodata=0,
                          resampling=Resampling.mode, init_dest_nodata=True, num_threads=1)
            new = (warped != 0) & (mosaic == 0)
            mosaic[new] = warped[new]
            coverage_sources.append({"source_path": str(src_path.relative_to(project_root)),
                                     "valid_target_cells": int(np.count_nonzero(warped))})
        mosaic[~domain] = 0
        with rasterio.open(tmp, "w", **_output_profile(dst_profile, "uint8", 0)) as dst:
            dst.write(mosaic, 1)
            dst.set_band_description(1, "ESA WorldCover 2021 v200 dominant class; mode aggregated to 250 m")
            dst.update_tags(source_product="ESA WorldCover 2021 v200", source_resolution="10 m",
                            resampling="mode", legend="class codes in provider metadata", nodata="0",
                            analysis_grid_resolution_m="250")
        tmp.replace(out)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    valid_land = mosaic[land & (mosaic != 0)]
    class_counts = {str(int(k)): int(v) for k, v in zip(*np.unique(valid_land, return_counts=True))}
    result = {"dataset_id": "worldcover_2021", "source_path": json.dumps(coverage_sources),
              "output_path": str(out.relative_to(project_root)), "output_format": "GeoTIFF",
              "status": "processed_successfully" if valid_land.size else "processing_failed",
              "resampling": "mode", "valid_land_cells": int(valid_land.size),
              "valid_fraction_of_land": float(valid_land.size / max(1, land.sum())),
              "class_counts_on_valid_land": json.dumps(class_counts),
              "scientific_limit": ("Full target land-cell coverage was observed in this run; dominant-class mode only, no class-fraction stack generated."
                                   if valid_land.size == int(land.sum()) else
                                   "Uncovered target cells remain NoData; dominant-class mode only, no class-fraction stack generated.")}
    logger.info("Prepared ESA WorldCover dominant class at 250 m; land coverage=%.3f", valid_land.size / max(1, land.sum()))
    return result


def prepare_verified_raster_candidates(project_root: Path, config: dict, inventory: pd.DataFrame, logger) -> dict:
    raw = project_root / config["paths"]["raw"]
    processed = project_root / config["paths"]["processed"]
    metadata = project_root / config["paths"]["metadata"]
    reference = processed / "reference"
    grid_path = reference / "analysis_grid_250m.tif"
    mask_path = reference / "kerala_land_mask_250m.tif"
    prepared = []

    worldpop = raw / "ind_pop_2024_UC_100m_R2024A_v1.tif"
    if worldpop.exists():
        try:
            prepared.append(_prepare_worldpop(worldpop, processed / "exposure" / "population_count_2024_250m.tif",
                                              project_root, grid_path, mask_path, logger))
        except Exception as exc:
            logger.exception("WorldPop preparation failed; continuing with independent candidate products")
            prepared.append({"dataset_id": "worldpop_2024", "source_path": "data/raw/ind_pop_2024_UC_100m_R2024A_v1.tif",
                             "output_path": "", "output_format": "GeoTIFF", "status": "processing_failed",
                             "resampling": "sum", "scientific_limit": f"{type(exc).__name__}: {exc}"})

    worldcover_paths = sorted(raw.glob("ESA_WorldCover_10m_2021_v200_*_Map.tif"))
    if worldcover_paths:
        try:
            prepared.append(_prepare_worldcover(worldcover_paths, processed / "landcover" / "worldcover_2021_mode_250m.tif",
                                                project_root, grid_path, mask_path, logger))
        except Exception as exc:
            logger.exception("WorldCover preparation failed; continuing with independent candidate products")
            prepared.append({"dataset_id": "worldcover_2021", "source_path": json.dumps([str(p.relative_to(project_root)) for p in worldcover_paths]),
                             "output_path": "", "output_format": "GeoTIFF", "status": "processing_failed",
                             "resampling": "mode", "scientific_limit": f"{type(exc).__name__}: {exc}"})

    manifest = pd.DataFrame(prepared, columns=["dataset_id", "source_path", "output_path", "output_format", "status",
                                               "resampling", "valid_land_cells", "valid_fraction_of_land",
                                               "sum_person_estimates", "minimum", "maximum", "mean",
                                               "class_counts_on_valid_land", "scientific_limit"])
    write_frame(manifest, metadata / "PREPARED_RASTER_PRODUCTS.csv")
    write_json({"analysis_grid": "data/processed/reference/analysis_grid_250m.tif",
                "prepared_products": prepared,
                "products_not_generated": {
                    "terrain_derivatives": "DEM attribution/vertical units are unresolved; raw NxxExxx.tif tiles were not treated as a verified terrain source.",
                    "climate_common_period_stack": "Temporal periods, units, and aggregation semantics differ; native sources retained.",
                    "hazard_label_rasters": "Requires validated event semantics and final reviewed label rules; no labels manufactured.",
                    "worldcover_class_fractions": "Only dominant-class mode was prepared; class fractions require a separate validated one-hot aggregation workflow.",
                }}, metadata / "RASTER_PREPARATION_STATUS.json")
    return {"prepared_raster_products": len(prepared), "products": prepared}
