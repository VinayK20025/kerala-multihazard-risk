#!/usr/bin/env python3
"""Validate generated preprocessing layers and write a catalogue and run log."""
from __future__ import annotations

import argparse
import csv
import importlib.metadata
import json
import logging
import platform
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any

import numpy as np
import rasterio
import yaml

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

LOGGER = logging.getLogger("preprocessing_validation")

RASTERS = [
    ("elevation", "data/processed/terrain_layers/dem_kerala.tif", "native int16 elevation; source product and vertical units unverified"),
    ("landcover", "data/processed/landcover_layers/landcover_esa_2021_kerala_partial.tif", "partial coverage; ESA 2021 v200 official class codes"),
    ("dynamic_world_class", "data/processed/landcover_layers/dynamic_world_2024_class_mode_250m.tif", "2024 filename candidate; dominant class mode aggregated to 250 m; source dates/compositing unverified; partial coverage"),
    ("dynamic_world_probabilities", "data/processed/landcover_layers/dynamic_world_2024_class_probabilities_250m.tif", "Nine class probabilities averaged onto 250 m grid; source dates/compositing unverified; partial coverage"),
    ("population_count", "data/processed/population_layers/population_2024_kerala.tif", "estimated people per source cell; WorldPop 2024"),
    ("population_density", "data/processed/population_layers/population_density_2024_kerala.tif", "persons/km2 from geodesic source-cell area"),
    ("rainfall_2024", "data/processed/rainfall_layers/rainfall_2024_annual_kerala.tif", "CHIRPS annual total; mm/year"),
    ("rainfall_2025", "data/processed/rainfall_layers/rainfall_2025_annual_kerala.tif", "CHIRPS annual total; mm/year"),
    ("rainfall_difference", "data/processed/rainfall_layers/rainfall_difference_2025_minus_2024_kerala.tif", "2025 minus 2024 annual totals; not climatological anomaly"),
    ("soil_mapunit_id", "data/processed/soil_layers/soil_mapunit_id_kerala.tif", "HWSD2 map-unit ID; 30 arc-seconds"),
    ("soil_texture", "data/processed/soil_layers/soil_texture_usda_kerala.tif", "HWSD2 USDA texture class code"),
    ("soil_drainage", "data/processed/soil_layers/soil_drainage_kerala.tif", "HWSD2 drainage domain code"),
    ("soil_root_depth", "data/processed/soil_layers/soil_root_depth_kerala.tif", "HWSD2 rootable-depth class"),
    ("soil_awc", "data/processed/soil_layers/soil_awc_kerala.tif", "available water capacity; mm/m"),
    ("soil_d1_sand", "data/processed/soil_layers/soil_d1_sand_kerala.tif", "0-20 cm sand; percent weight; SHARE-weighted"),
    ("soil_d1_silt", "data/processed/soil_layers/soil_d1_silt_kerala.tif", "0-20 cm silt; percent weight; SHARE-weighted"),
    ("soil_d1_clay", "data/processed/soil_layers/soil_d1_clay_kerala.tif", "0-20 cm clay; percent weight; SHARE-weighted"),
    ("soil_d1_org_carbon", "data/processed/soil_layers/soil_d1_organic_carbon_kerala.tif", "0-20 cm organic carbon; percent weight; SHARE-weighted"),
    ("soil_d1_ph", "data/processed/soil_layers/soil_d1_ph_water_kerala.tif", "0-20 cm pH in water; SHARE-weighted"),
    ("road_density", "data/processed/infrastructure_layers/road_density_kerala_1km.tif", "mapped OSM road km per km2; 1 km UTM grid"),
    ("major_road_distance", "data/processed/infrastructure_layers/major_road_distance_kerala_1km.tif", "Euclidean distance to mapped major roads; metres"),
    ("building_coverage", "data/processed/infrastructure_layers/building_coverage_kerala_1km.tif", "mapped building footprint area as percent of valid cell land area"),
    ("slope", "data/processed/feature_engineered/slope_deg.tif", "provisional terrain derivative; DEM product and vertical units unverified"),
    ("aspect", "data/processed/feature_engineered/aspect_deg.tif", "provisional terrain derivative; DEM product and vertical units unverified"),
    ("hillshade", "data/processed/feature_engineered/hillshade.tif", "provisional terrain derivative; DEM product and vertical units unverified"),
    ("flow_accumulation", "data/processed/feature_engineered/flow_accumulation_km2.tif", "provisional DEM-derived terrain feature; hydrologic interpretation unvalidated"),
    ("distance_to_dem_stream", "data/processed/feature_engineered/dist_stream_dem_m.tif", "provisional DEM-derived terrain feature; hydrologic interpretation unvalidated"),
    ("drainage_density", "data/processed/feature_engineered/drainage_density.tif", "provisional drainage feature; input lineage and hydrologic interpretation require review"),
]
VECTORS = [
    ("state_boundary", "data/processed/base_layers/kerala_state_boundary.gpkg", None, "administrative reference"),
    ("district_boundaries", "data/processed/base_layers/kerala_district_boundaries.gpkg", None, "14 districts; source-year mismatch documented"),
    ("soil_map_units", "data/processed/soil_layers/soil_map_units_kerala.gpkg", None, "grid-derived polygons; generalized 30 arc-second support"),
    ("osm_roads", "data/processed/infrastructure_layers/roads_kerala.gpkg", "roads", "OSM volunteered data; completeness varies"),
    ("osm_railways", "data/processed/infrastructure_layers/roads_kerala.gpkg", "railway_lines", "OSM volunteered data; completeness varies"),
    ("osm_waterways", "data/processed/infrastructure_layers/roads_kerala.gpkg", "waterway_lines", "OSM reference waterways only; not a verified hydrology network"),
    ("osm_buildings", "data/processed/infrastructure_layers/buildings_kerala.gpkg", "buildings", "tagged OSM footprints only"),
    ("osm_facilities", "data/processed/infrastructure_layers/critical_infrastructure_kerala.gpkg", None, "explicit OSM categories; see processing report"),
    ("flood_2018", "data/processed/flood_layers/flood_extent_2018_kerala.gpkg", None, "PDF-derived extent; map accuracy not independently validated"),
    ("flood_2019", "data/processed/flood_layers/flood_extent_2019_kerala.gpkg", None, "PDF-derived extent; map accuracy not independently validated"),
    ("landslide_2018", "data/processed/landslide_layers/landslide_inventory_2018_kerala.gpkg", None, "approximate PDF marker centers; not surveyed coordinates"),
    ("landslide_2019", "data/processed/landslide_layers/landslide_inventory_2019_kerala.gpkg", None, "approximate PDF marker centers; not surveyed coordinates"),
    ("drought_cdi", "data/processed/drought_layers/cdi_20261202_kerala_points.gpkg", None, "date is filename candidate; index method and units unknown"),
    ("drought_spi", "data/processed/drought_layers/spi_24month_kerala_points.gpkg", None, "reference date, index method and units unknown"),
    ("drought_sri", "data/processed/drought_layers/sri_24month_kerala_points.gpkg", None, "reference date, index method and units unknown"),
    ("drought_ssmi", "data/processed/drought_layers/ssmi_24month_kerala_points.gpkg", None, "reference date, index method and units unknown"),
]
TABLES = [
    ("landcover_class_area", "data/processed/landcover_layers/statistics/landcover_class_area.csv", "data/raw/ESA_WorldCover_10m_2021_v200_*_Map.tif", "valid-data-only equal-area class statistics"),
    ("landcover_district_statistics", "data/processed/landcover_layers/statistics/landcover_district_statistics.csv", "data/raw/ESA_WorldCover_10m_2021_v200_*_Map.tif", "district class areas normalized by valid land-cover coverage"),
    ("population_by_district", "data/processed/population_layers/population_exposure_by_district.csv", "data/raw/ind_pop_2024_UC_100m_R2024A_v1.tif", "pixel-center district assignment"),
    ("population_by_landcover_class", "data/processed/population_layers/population_exposure_by_landcover_class.csv", "WorldPop and ESA WorldCover clips", "class-at-population-cell-center; partial land-cover coverage"),
    ("rainfall_2024_by_district", "data/processed/rainfall_layers/rainfall_2024_district_statistics.csv", "data/raw/chirps-v3.0.2024.tif", "annual total; area-weighted district means"),
    ("rainfall_2025_by_district", "data/processed/rainfall_layers/rainfall_2025_district_statistics.csv", "data/raw/chirps-v3.0.2025.tif", "annual total; area-weighted district means"),
    ("soil_mapunit_attributes", "data/processed/soil_layers/soil_mapunit_attributes_kerala.csv", "data/raw/HWSD2.bil and data/raw/HWSD2.mdb", "joined attributes with component-share coverage fields"),
    ("road_length_by_district", "data/processed/infrastructure_layers/road_length_by_district.csv", "data/raw/southern-zone-261208.osm.pbf", "mapped OSM length by district and highway class"),
    ("flood_footprint_exposure", "data/processed/flood_layers/flood_footprint_exposure_2024_population.csv", "2024 WorldPop plus 2018/2019 map-derived flood footprints", "modeled 2024 population within historical map footprint; not event impacts"),
    ("flood_road_exposure", "data/processed/flood_layers/flood_footprint_road_exposure.csv", "1-km OSM road-density raster plus 2018/2019 map-derived flood footprints", "estimated road length from grid density and 100-m event-footprint sampling; no feature count"),
]
WITHHELD = [
    ("digital_hydrology", "no river network or catchment dataset in the available sources", "missing_input"),
    ("flood_2013", "scanned map has insufficient georeferencing control", "not_digitized_accuracy_insufficient"),
    ("flood_2020", "PDF inundation is open linework without defensible filled extent", "not_digitized_accuracy_insufficient"),
    ("crowdsourced_inundation_depth", "PDF has no exact point coordinates", "reference_only"),
    ("coordinate_accurate_landslide_inventory", "PDF markers are approximate and the atlas lacks usable coordinates", "missing_input"),
    ("drought_severity_classes", "indicator methods, units and thresholds are unavailable", "withheld_unverified_metadata"),
]
INPUT_SOURCES = {
    "elevation": "data/raw/N[0-9][0-9]E[0-9][0-9][0-9].tif",
    "landcover": "data/raw/ESA_WorldCover_10m_2021_v200_*_Map.tif",
    "population_count": "data/raw/ind_pop_2024_UC_100m_R2024A_v1.tif",
    "population_density": "data/raw/ind_pop_2024_UC_100m_R2024A_v1.tif",
    "rainfall_2024": "data/raw/chirps-v3.0.2024.tif",
    "rainfall_2025": "data/raw/chirps-v3.0.2025.tif",
    "rainfall_difference": "data/raw/chirps-v3.0.2024.tif; data/raw/chirps-v3.0.2025.tif",
    "soil_mapunit_id": "data/raw/HWSD2.bil; data/raw/HWSD2.hdr; data/raw/HWSD2.prj; data/raw/HWSD2.stx",
    "soil_texture": "data/raw/HWSD2.mdb; data/raw/HWSD2.bil",
    "soil_drainage": "data/raw/HWSD2.mdb; data/raw/HWSD2.bil",
    "soil_root_depth": "data/raw/HWSD2.mdb; data/raw/HWSD2.bil",
    "soil_awc": "data/raw/HWSD2.mdb; data/raw/HWSD2.bil",
    "soil_d1_sand": "data/raw/HWSD2.mdb; data/raw/HWSD2.bil",
    "soil_d1_silt": "data/raw/HWSD2.mdb; data/raw/HWSD2.bil",
    "soil_d1_clay": "data/raw/HWSD2.mdb; data/raw/HWSD2.bil",
    "soil_d1_org_carbon": "data/raw/HWSD2.mdb; data/raw/HWSD2.bil",
    "soil_d1_ph": "data/raw/HWSD2.mdb; data/raw/HWSD2.bil",
    "road_density": "data/raw/southern-zone-261208.osm.pbf",
    "major_road_distance": "data/raw/southern-zone-261208.osm.pbf",
    "building_coverage": "data/raw/southern-zone-261208.osm.pbf",
}


def _read_manifest(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _package_version(name: str) -> str:
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return "not-installed"


def _raster_record(path: Path, dataset: str, semantics: str) -> dict[str, Any]:
    row: dict[str, Any] = {
        "dataset": dataset, "input_file": INPUT_SOURCES.get(dataset, "see docs/data_sources.md"), "output_file": path.relative_to(ROOT).as_posix(),
        "status": "missing", "validation_result": "not_run", "warnings": semantics,
        "crs": None, "resolution": None, "dimensions": None, "nodata": None,
        "sample_min": None, "sample_max": None, "valid_sample_pixels": None,
    }
    if not path.exists():
        row["warnings"] = "Expected output is absent; inspect the corresponding processing manifest."
        return row
    try:
        with rasterio.open(path) as src:
            if not src.crs or src.width <= 0 or src.height <= 0 or src.count < 1:
                raise ValueError("Missing CRS, dimensions, or raster band")
            expected_crs = "EPSG:32643" if dataset in {"road_density", "major_road_distance", "building_coverage", "dynamic_world_class", "dynamic_world_probabilities", "slope", "aspect", "hillshade", "flow_accumulation", "distance_to_dem_stream", "drainage_density"} else "EPSG:4326"
            from pyproj import CRS
            if not CRS.from_user_input(src.crs).equals(CRS.from_user_input(expected_crs), ignore_axis_order=True):
                raise ValueError(f"Expected {expected_crs}; found {src.crs}")
            out_h, out_w = min(src.height, 1024), min(src.width, 1024)
            if dataset == "dynamic_world_probabilities":
                sample = src.read(list(range(1, src.count + 1)), out_shape=(src.count, out_h, out_w), masked=True)
            else:
                sample = src.read(1, out_shape=(out_h, out_w), masked=True)
            values = np.asarray(sample.compressed())
            finite = values[np.isfinite(values)] if np.issubdtype(values.dtype, np.floating) else values
            row.update({
                "status": "opened",
                "validation_result": "pass" if finite.size else "warning_no_valid_sample",
                "crs": src.crs.to_string(), "resolution": list(src.res),
                "dimensions": [src.width, src.height], "nodata": src.nodata,
                "sample_min": float(finite.min()) if finite.size else None,
                "sample_max": float(finite.max()) if finite.size else None,
                "valid_sample_pixels": int(finite.size),
                "warnings": semantics,
            })
            allowed_ranges = {
                "population_count": (0, None), "population_density": (0, None),
                "soil_d1_sand": (0, 100), "soil_d1_silt": (0, 100), "soil_d1_clay": (0, 100),
                "soil_d1_org_carbon": (0, 100), "soil_d1_ph": (0, 14),
                "major_road_distance": (0, None), "road_density": (0, None), "building_coverage": (0, 100),
            }
            if dataset in allowed_ranges and finite.size:
                low, high = allowed_ranges[dataset]
                if (low is not None and finite.min() < low) or (high is not None and finite.max() > high):
                    row["validation_result"] = "fail_value_range"
                    row["warnings"] += f"; sampled range is outside expected limits {allowed_ranges[dataset]}"
            if dataset == "landcover" and finite.size and not set(np.unique(finite).tolist()).issubset({10,20,30,40,50,60,70,80,90,95,100}):
                row["validation_result"] = "fail_unlisted_worldcover_class"
                row["warnings"] += "; sampled value not in ESA WorldCover legend"
            if dataset == "dynamic_world_class" and finite.size and not set(np.unique(finite).tolist()).issubset(set(range(9))):
                row["validation_result"] = "fail_unlisted_dynamic_world_class"
                row["warnings"] += "; sampled value not in Dynamic World class codes 0-8"
            if dataset == "dynamic_world_probabilities" and finite.size and (finite.min() < 0 or finite.max() > 1):
                row["validation_result"] = "fail_dynamic_world_probability_range"
                row["warnings"] += "; sampled probability is outside [0,1]"
            tags = src.tags()
            if dataset in {"dynamic_world_class", "dynamic_world_probabilities"}:
                valid_cells_key = "probability_valid_state_grid_cells" if dataset == "dynamic_world_probabilities" else "valid_state_grid_cells"
                coverage_key = "probability_valid_state_grid_coverage_fraction" if dataset == "dynamic_world_probabilities" else "valid_state_grid_coverage_fraction"
                row.update(state_grid_cells=tags.get("state_grid_cells"),
                           valid_state_grid_cells=tags.get(valid_cells_key),
                           valid_state_grid_coverage_fraction=tags.get(coverage_key),
                           source_files=tags.get("source_files"),
                           probability_sum_mean_abs_deviation_from_one=tags.get("probability_sum_mean_abs_deviation_from_one"))
            if tags.get("coverage_status", "").startswith("partial"):
                row["warnings"] += f"; coverage_fraction={tags.get('coverage_fraction_by_pixel_count', 'unknown')}"
            if src.nodata is None:
                row["validation_result"] = "warning_nodata_undefined"
        return row
    except Exception as exc:
        row.update(status="failed", validation_result="fail", warnings=f"{semantics}; {type(exc).__name__}: {exc}")
        return row


def _vector_records(path: Path, dataset: str, layer: str | None, semantics: str) -> list[dict[str, Any]]:
    vector_inputs = {
        "state_boundary": "data/raw/boundaries/geoBoundaries_IND_ADM1.geojson",
        "district_boundaries": "data/raw/boundaries/geoBoundaries_IND_ADM2.geojson",
        "soil_map_units": "data/raw/HWSD2.bil + sidecars; data/raw/HWSD2.mdb",
        "osm_roads": "data/raw/southern-zone-261208.osm.pbf",
        "osm_railways": "data/raw/southern-zone-261208.osm.pbf",
        "osm_waterways": "data/raw/southern-zone-261208.osm.pbf",
        "osm_buildings": "data/raw/southern-zone-261208.osm.pbf",
        "osm_facilities": "data/raw/southern-zone-261208.osm.pbf",
        "flood_2018": "data/raw/Flood_2018-1.pdf", "flood_2019": "data/raw/Flood_2019-1.pdf",
        "landslide_2018": "data/raw/Landslide-2018-1.pdf", "landslide_2019": "data/raw/Landslide-2019-1.pdf",
        "drought_cdi": "data/raw/CDI_20261202.txt", "drought_spi": "data/raw/SPI_24month.txt",
        "drought_sri": "data/raw/SRI_24month.txt", "drought_ssmi": "data/raw/SSMI_24month.txt",
    }
    base = {"dataset": dataset, "input_file": vector_inputs.get(dataset, "see docs/data_sources.md"), "output_file": path.relative_to(ROOT).as_posix(),
            "warnings": semantics, "crs": None, "resolution": None, "dimensions": None, "nodata": None,
            "sample_min": None, "sample_max": None, "valid_sample_pixels": None}
    if not path.exists():
        return [{**base, "layer": layer, "status": "missing", "validation_result": "not_run",
                 "feature_count": 0, "invalid_geometries": None, "empty_geometries": None}]
    try:
        import pyogrio
        import shapely

        available = pyogrio.list_layers(path)
        layer_names = [str(item[0]) for item in available]
        selected = [layer] if layer else layer_names
        results = []
        for layer_name in selected:
            if layer_name not in layer_names:
                results.append({**base, "layer": layer_name, "status": "missing_layer",
                                "validation_result": "fail", "feature_count": 0,
                                "invalid_geometries": None, "empty_geometries": None})
                continue
            info = pyogrio.read_info(path, layer=layer_name)
            total = int(info.get("features") or 0)
            invalid_count = empty_count = 0
            batch_size = 20000
            for offset in range(0, total, batch_size):
                frame = pyogrio.read_dataframe(path, layer=layer_name, skip_features=offset,
                                               max_features=min(batch_size, total-offset),
                                               columns=[], use_arrow=True)
                geometries = frame.geometry.array
                empty_count += int(shapely.is_empty(geometries).sum())
                valid = shapely.is_valid(geometries)
                invalid_count += int((~valid & ~shapely.is_empty(geometries)).sum())
            result = {**base, "dataset": dataset if len(selected) == 1 else f"{dataset}:{layer_name}",
                      "layer": layer_name, "status": "opened", "feature_count": total,
                      "invalid_geometries": invalid_count, "empty_geometries": empty_count,
                      "crs": str(info.get("crs")), "geometry_type": str(info.get("geometry_type")),
                      "bounds": info.get("total_bounds"),
                      "validation_result": "pass" if total and invalid_count == 0 and empty_count == 0 else "warning_empty_or_invalid"}
            if not info.get("crs"):
                result["validation_result"] = "fail_missing_crs"
            results.append(result)
        return results
    except Exception as exc:
        return [{**base, "layer": layer, "status": "failed", "validation_result": "fail",
                 "feature_count": None, "invalid_geometries": None, "empty_geometries": None,
                 "warnings": f"{semantics}; {type(exc).__name__}: {exc}"}]


def _table_record(dataset: str, relative: str, input_file: str, semantics: str) -> dict[str, Any]:
    path = ROOT / relative
    row = {"dataset": dataset, "input_file": input_file, "output_file": relative,
           "status": "missing", "validation_result": "not_run", "warnings": semantics,
           "crs": None, "resolution": None, "dimensions": None, "nodata": None,
           "sample_min": None, "sample_max": None, "valid_sample_pixels": None}
    if not path.exists():
        row["warnings"] = f"Expected table is absent; {semantics}"
        return row
    try:
        import pandas as pd
        frame = pd.read_csv(path, encoding="utf-8-sig")
        row.update(status="opened", validation_result="pass" if len(frame) else "warning_empty_table",
                   row_count=len(frame), columns=frame.columns.tolist(), warnings=semantics)
    except Exception as exc:
        row.update(status="failed", validation_result="fail", warnings=f"{semantics}; {type(exc).__name__}: {exc}")
    return row


def _parquet_record(dataset: str, relative: str, semantics: str) -> dict[str, Any]:
    import pandas as pd
    import pyarrow.parquet as pq

    path = ROOT / relative
    row: dict[str, Any] = {
        "dataset": dataset, "input_file": "see data/processed/preprocessing_log.json",
        "output_file": relative, "status": "missing", "validation_result": "not_run",
        "warnings": semantics, "row_count": 0, "columns": [],
    }
    if not path.exists():
        row["warnings"] = f"Expected Parquet is absent; {semantics}"
        return row
    try:
        parquet = pq.ParquetFile(path)
        row_count = parquet.metadata.num_rows
        columns = parquet.schema_arrow.names
        row.update(status="opened", validation_result="pass", row_count=row_count, columns=columns)
        if dataset == "imd_daily_rainfall":
            frame = pd.read_parquet(path, columns=["date", "rain_mm_day", "valid_observation"])
            dates = pd.to_datetime(frame["date"], errors="coerce")
            finite = np.isfinite(frame["rain_mm_day"].to_numpy(dtype="float64", na_value=np.nan))
            consistent = np.array_equal(finite, frame["valid_observation"].to_numpy(dtype=bool))
            row.update(start_date=str(dates.min().date()), end_date=str(dates.max().date()),
                       valid_observations=int(finite.sum()), missing_observations=int((~finite).sum()))
            if dates.isna().any() or not consistent or dates.min().strftime("%Y-%m-%d") != "2020-01-01" or dates.max().strftime("%Y-%m-%d") != "2025-12-31":
                row.update(validation_result="fail_date_or_missingness_policy", status="failed")
        elif dataset == "imd_annual_rainfall":
            frame = pd.read_parquet(path, columns=["year", "valid_days", "missing_days", "complete_year", "annual_precipitation_observed_mm"])
            valid_completeness = frame["complete_year"].eq(frame["missing_days"].eq(0))
            invalid_totals = (~frame["complete_year"] & frame["annual_precipitation_observed_mm"].notna()).any()
            row.update(cell_years=len(frame), complete_cell_years=int(frame["complete_year"].sum()),
                       incomplete_cell_years=int((~frame["complete_year"]).sum()))
            if not valid_completeness.all() or invalid_totals:
                row.update(validation_result="fail_incomplete_year_policy", status="failed")
        elif dataset == "spatial_folds":
            frame = pd.read_parquet(path, columns=["cell_id", "spatial_block_id", "spatial_fold_5"])
            fold_values = sorted(frame["spatial_fold_5"].unique().tolist())
            block_counts = frame.groupby("spatial_block_id", observed=True)["spatial_fold_5"].nunique()
            row.update(fold_values=fold_values, unique_blocks=int(frame["spatial_block_id"].nunique()),
                       unique_cells=int(frame["cell_id"].nunique()))
            if fold_values != list(range(5)) or frame["cell_id"].duplicated().any() or (block_counts > 1).any():
                row.update(validation_result="fail_spatial_group_integrity", status="failed")
        elif dataset == "event_candidate_cells":
            frame = pd.read_parquet(path, columns=["hazard", "cell_id", "candidate_presence", "source_feature_index"])
            hazards = sorted(frame["hazard"].dropna().unique().tolist())
            row.update(hazards=hazards, unique_candidate_cells=int(frame["cell_id"].nunique()),
                       candidate_rows=int(len(frame)))
            if frame.empty or not frame["candidate_presence"].eq(1).all() or frame["source_feature_index"].isna().any():
                row.update(validation_result="fail_positive_only_candidate_policy", status="failed")
        elif dataset == "predictor_matrix":
            wanted = ["cell_id", "spatial_fold_5", "flood_positive_candidate", "landslide_positive_candidate"]
            frame = pd.read_parquet(path, columns=wanted)
            flood = set(frame["flood_positive_candidate"].dropna().unique().tolist())
            landslide = set(frame["landslide_positive_candidate"].dropna().unique().tolist())
            probability_features = [name for name in columns if name.startswith("mean_probability_")]
            row.update(unique_cells=int(frame["cell_id"].nunique()),
                       flood_positive_cells=int(frame["flood_positive_candidate"].notna().sum()),
                       landslide_positive_cells=int(frame["landslide_positive_candidate"].notna().sum()),
                       fold_values=sorted(frame["spatial_fold_5"].unique().tolist()),
                       dynamic_world_probability_feature_count=len(probability_features))
            if (frame["cell_id"].duplicated().any() or flood - {1, 1.0} or landslide - {1, 1.0}
                    or not frame["spatial_fold_5"].isin(range(5)).all() or len(probability_features) != 9):
                row.update(validation_result="fail_matrix_or_null_label_policy", status="failed")
        return row
    except Exception as exc:
        row.update(status="failed", validation_result="fail", warnings=f"{semantics}; {type(exc).__name__}: {exc}")
        return row


def _annual_raster_records() -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    root = ROOT / "data" / "processed" / "annual_layers"
    for path in sorted(root.rglob("*.tif")):
        relative = path.relative_to(ROOT).as_posix()
        row: dict[str, Any] = {
            "dataset": f"annual:{path.stem}", "input_file": "see GeoTIFF source_file tag",
            "output_file": relative, "status": "missing", "validation_result": "not_run",
            "warnings": "Native-resolution annual layer; source year/provider semantics require review",
        }
        try:
            with rasterio.open(path) as src:
                sample_values = []
                sample_height, sample_width = min(src.height, 256), min(src.width, 256)
                row_offsets = sorted({0, max(0, (src.height - sample_height) // 2), max(0, src.height - sample_height)})
                col_offsets = sorted({0, max(0, (src.width - sample_width) // 2), max(0, src.width - sample_width)})
                for row_off in row_offsets:
                    for col_off in col_offsets:
                        sample = src.read(1, window=((row_off, row_off + sample_height),
                                                     (col_off, col_off + sample_width)), masked=True)
                        sample_values.append(np.asarray(sample.compressed()))
                values = np.concatenate(sample_values) if sample_values else np.array([])
                row.update(status="opened", validation_result="pass" if src.crs and src.count and values.size else "warning_no_valid_sample",
                           crs=src.crs.to_string() if src.crs else None, resolution=list(src.res),
                           dimensions=[src.width, src.height], band_count=src.count,
                           band_descriptions=list(src.descriptions), nodata=src.nodata,
                           valid_sample_pixels=int(values.size), source_file=src.tags().get("source_file"))
                if not src.crs or not src.count or not values.size:
                    row["validation_result"] = "fail" if not src.crs or not src.count else "warning_no_valid_sample"
                    if not src.crs or not src.count:
                        row["status"] = "failed"
        except Exception as exc:
            row.update(status="failed", validation_result="fail", warnings=f"{type(exc).__name__}: {exc}")
        records.append(row)
    return records


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    keys = sorted({key for row in rows for key in row})
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=keys, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({key: json.dumps(value, ensure_ascii=False, default=str) if isinstance(value, (dict, list, tuple)) else value
                             for key, value in row.items()})


def run() -> dict[str, Any]:
    audit = ROOT / "outputs" / "audit"
    audit.mkdir(parents=True, exist_ok=True)
    config = yaml.safe_load((ROOT / "config" / "kerala_config.yaml").read_text(encoding="utf-8"))
    results: list[dict[str, Any]] = []
    for dataset, relative, semantics in RASTERS:
        results.append(_raster_record(ROOT / relative, dataset, semantics))
    results.extend(_annual_raster_records())
    for dataset, relative, layer, semantics in VECTORS:
        results.extend(_vector_records(ROOT / relative, dataset, layer, semantics))
    for dataset, relative, input_file, semantics in TABLES:
        results.append(_table_record(dataset, relative, input_file, semantics))
    for dataset, relative, semantics in [
        ("imd_daily_rainfall", "data/processed/rainfall_layers/imd_daily_rainfall_2020_2025_kerala.parquet",
         "Daily IMD observations; retain NaN as missing and verify date span and valid_observation consistency"),
        ("imd_annual_rainfall", "data/processed/rainfall_layers/imd_annual_rainfall_summary_2020_2025_kerala.parquet",
         "Annual totals only for complete cell-years; incomplete totals remain null"),
        ("spatial_folds", "data/processed/model_inputs/kerala_spatial_folds_250m.parquet",
         "In-state cell fold scaffold; every 20 km spatial block must stay in one fold"),
        ("event_candidate_cells", "data/processed/model_inputs/event_candidate_cells_250m.parquet",
         "Positive-only map-derived candidates; unknown cells are not negative labels"),
        ("predictor_matrix", "data/processed/model_inputs/kerala_predictor_matrix_250m.parquet",
         "All-cell aligned 250 m predictor handoff; candidate columns use 1/null, never 1/0"),
    ]:
        results.append(_parquet_record(dataset, relative, semantics))
    fold_result = next((row for row in results if row.get("dataset") == "spatial_folds"), None)
    matrix_result = next((row for row in results if row.get("dataset") == "predictor_matrix"), None)
    if fold_result and matrix_result and fold_result.get("row_count") != matrix_result.get("row_count"):
        matrix_result.update(status="failed", validation_result="fail_matrix_fold_row_count_mismatch",
                             warnings="Predictor matrix and spatial-fold row counts do not match")
    for dataset, note, status in WITHHELD:
        results.append({"dataset": dataset, "input_file": "", "output_file": "", "status": status,
                        "validation_result": "not_generated", "warnings": note})

    boundary_validation = _read_manifest(audit / "boundary_validation.json")
    soil_report = _read_manifest(audit / "soil_processing_report.json")
    osm_report = _read_manifest(audit / "osm_processing_report.json")
    raster_manifest = _read_manifest(audit / "raster_processing_manifest.json")
    event_manifest = _read_manifest(audit / "event_map_processing.json")
    bad = [row for row in results if str(row.get("validation_result", "")).startswith("fail")]
    warnings = [row for row in results if "warning" in str(row.get("validation_result", "")) or row.get("status") in {"missing", "missing_layer"}]
    report = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "analysis_crs": config["project"]["analysis_crs"], "area_crs": config["project"]["area_crs"],
        "software_environment": {"python": platform.python_version(),
                                  "packages": {name: _package_version(name) for name in
                                               ["numpy", "pandas", "geopandas", "shapely", "rasterio", "pyogrio", "pyproj", "PyMuPDF", "pypdf", "PyYAML", "pyarrow", "netCDF4"]},
                                  "gdal": rasterio.__gdal_version__},
        "overall_status": "failed" if bad else ("completed_with_warnings" if warnings else "passed"),
        "artifact_count": len(results), "failed_count": len(bad), "warning_or_missing_count": len(warnings),
        "boundary_validation": boundary_validation,
        "soil_processing": soil_report,
        "osm_processing": osm_report,
        "raster_processing": raster_manifest,
        "event_map_processing": event_manifest,
        "artifacts": results,
        "withheld_products": [{"dataset": name, "reason": note, "status": status} for name, note, status in WITHHELD],
    }
    json_path = audit / "final_validation_report.json"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    md_path = audit / "final_validation_report.md"
    md_lines = ["# Final preprocessing validation", "", f"Generated: {report['generated_utc']}",
                f"Overall status: **{report['overall_status']}**", "",
                f"Artifacts checked: {len(results)}; failed: {len(bad)}; warnings or missing outputs: {len(warnings)}.", "",
                "| Dataset | Status | Validation | CRS | Resolution / geometry | Feature count / dimensions | Warnings |",
                "|---|---|---|---|---|---|---|"]
    for row in results:
        detail = row.get("resolution") or row.get("geometry_type") or ""
        count = row.get("feature_count") or row.get("dimensions") or ""
        md_lines.append(f"| {row.get('dataset')} | {row.get('status')} | {row.get('validation_result')} | {row.get('crs') or ''} | {detail} | {count} | {row.get('warnings', '')} |")
    md_lines += ["", "## Interpretation limits", "",
                 "The report validates file readability, declared spatial metadata and available geometry checks. Raster sample ranges are bounded validation samples; class coverage and pixel counts use the product processing manifest where available.",
                 "Missing or withheld layers are documented in the artifact list rather than treated as successful outputs.", ""]
    md_path.write_text("\n".join(md_lines), encoding="utf-8")
    _write_csv(audit / "layer_catalogue.csv", results)
    _write_csv(audit / "processing_log.csv", results)
    print(f"Validation: {report['overall_status']}")
    print(f"Artifacts: {len(results)}; failed: {len(bad)}; warnings/missing: {len(warnings)}")
    print(f"Report: {json_path.relative_to(ROOT)}")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verbose", action="store_true")
    parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run()


if __name__ == "__main__":
    main()
