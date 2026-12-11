#!/usr/bin/env python3
"""Summarize current modeled population and mapped OSM assets in map extents."""
from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any

import geopandas as gpd
import numpy as np
import pyogrio
import rasterio
import shapely
from affine import Affine
from rasterio.features import geometry_mask
from rasterio.windows import Window, from_bounds
from rasterio.mask import mask
from shapely import make_valid
from shapely.geometry import mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _read_flood(path: Path, layer: str) -> Any:
    frame = gpd.read_file(path, layer=layer)
    if frame.empty or frame.crs is None:
        raise ValueError(f"Flood extent is empty or has no CRS: {path}")
    geometry = make_valid(frame.geometry.union_all())
    if geometry.is_empty or geometry.area <= 0:
        raise ValueError(f"Flood extent has no polygon area: {path}")
    return geometry, frame.crs


def _population_count(path: Path, geometry: Any, geometry_crs: Any) -> dict[str, Any]:
    with rasterio.open(path) as src:
        geom = gpd.GeoSeries([geometry], crs=geometry_crs).to_crs(src.crs).iloc[0]
        data, _ = mask(src, [mapping(geom)], crop=True, filled=False, indexes=1,
                       all_touched=False)
        values = np.asarray(data.compressed(), dtype=np.float64)
        valid = np.isfinite(values)
        if src.nodata is not None:
            valid &= values != src.nodata
        valid &= values >= 0
        selected = values[valid]
        return {"population_grid_cell_count": int(selected.size),
                "estimated_population_2024": float(selected.sum()) if selected.size else 0.0,
                "population_crs": src.crs.to_string(), "population_resolution": list(src.res)}


def _grid_event_sample(src: rasterio.DatasetReader, geometry: Any, geometry_crs: Any,
                       sample_m: int = 100) -> tuple[np.ma.MaskedArray, np.ndarray, float]:
    """Return raster values and sampled event fractions over a clipped window."""
    event = gpd.GeoSeries([geometry], crs=geometry_crs).to_crs(src.crs).iloc[0]
    window = from_bounds(*event.bounds, transform=src.transform).round_offsets().round_lengths()
    window = window.intersection(Window(0, 0, src.width, src.height))
    if window.width <= 0 or window.height <= 0:
        return np.ma.masked_all((0, 0)), np.zeros((0, 0)), 0.0
    data = src.read(1, window=window, masked=True)
    rows, cols = data.shape
    factor_x = max(1, int(round(abs(src.transform.a) / sample_m)))
    factor_y = max(1, int(round(abs(src.transform.e) / sample_m)))
    transform = src.window_transform(window) * Affine.scale(1 / factor_x, 1 / factor_y)
    hit = geometry_mask([mapping(event)], out_shape=(rows * factor_y, cols * factor_x),
                        transform=transform, invert=True, all_touched=False)
    fraction = hit.reshape(rows, factor_y, cols, factor_x).mean(axis=(1, 3))
    pixel_area = abs(src.transform.a * src.transform.e)
    return data, fraction, pixel_area


def _road_exposure(path: Path, geometry: Any, geometry_crs: Any) -> list[dict[str, Any]]:
    """Estimate mapped road length from the 1-km road-density raster."""
    with rasterio.open(path) as src:
        data, fraction, pixel_area = _grid_event_sample(src, geometry, geometry_crs)
        if not data.size:
            estimated_km = 0.0
        else:
            density = np.asarray(data.filled(np.nan), dtype=np.float64)
            valid = np.isfinite(density) & (density >= 0) & (fraction > 0)
            event_area_km2 = pixel_area * fraction[valid] / 1_000_000
            estimated_km = float(np.sum(density[valid] * event_area_km2))
    return [{"highway_class": "all_classes_combined_grid_estimate",
             "road_length_km_inside_map_extent": estimated_km,
             "road_length_method": "1-km OSM road-density raster weighted by 100-m event-footprint sampling"}]


def _building_area(path: Path, geometry: Any, geometry_crs: Any) -> dict[str, Any]:
    """Estimate mapped footprint area using the 1-km coverage raster.

    The event footprint fraction is sampled at 100-m subcells within each
    1-km raster cell; the OSM coverage input itself remains a 1-km estimate.
    """
    with rasterio.open(path) as src:
        data, fraction, pixel_area = _grid_event_sample(src, geometry, geometry_crs)
        if not data.size:
            return {"building_grid_cells_with_estimated_footprint": 0,
                    "estimated_mapped_building_footprint_km2_inside_map_extent": 0.0}
        coverage = np.asarray(data.filled(np.nan), dtype=np.float64)
        valid = np.isfinite(coverage) & (coverage >= 0) & (fraction > 0)
        estimated_area = float(np.sum(coverage[valid] / 100.0 * pixel_area * fraction[valid]))
        return {"building_grid_cells_with_estimated_footprint": int(valid.sum()),
                "estimated_mapped_building_footprint_km2_inside_map_extent": estimated_area / 1_000_000,
                "building_coverage_grid_resolution_m": [abs(src.transform.a), abs(src.transform.e)],
                "building_event_fraction_sampling_m": 100}


def _facility_counts(path: Path, geometry: Any, geometry_crs: Any) -> dict[str, int]:
    if not path.exists():
        return {}
    result = {}
    for (layer, _) in pyogrio.list_layers(path):
        info = pyogrio.read_info(path, layer=layer)
        event = gpd.GeoSeries([geometry], crs=geometry_crs).to_crs(info.get("crs")).iloc[0]
        features = pyogrio.read_dataframe(path, layer=layer, bbox=tuple(event.bounds),
                                          columns=["osm_id"], use_arrow=True)
        if not features.empty:
            shapely.prepare(event)
            result[str(layer)] = int(shapely.intersects(event, features.geometry.array).sum())
        else:
            result[str(layer)] = 0
    return result


def run() -> dict[str, Any]:
    audit = ROOT / "outputs/audit"
    audit.mkdir(parents=True, exist_ok=True)
    flood_dir = ROOT / "data/processed/flood_layers"
    population = ROOT / "data/processed/population_layers/population_2024_kerala.tif"
    roads = ROOT / "data/processed/infrastructure_layers/road_density_kerala_1km.tif"
    building_coverage = ROOT / "data/processed/infrastructure_layers/building_coverage_kerala_1km.tif"
    facilities = ROOT / "data/processed/infrastructure_layers/critical_infrastructure_kerala.gpkg"
    if not population.exists() or not roads.exists() or not building_coverage.exists():
        raise FileNotFoundError("Run population and OSM preprocessing before deriving flood-footprint exposure.")
    summary_rows, road_rows, records = [], [], []
    for year in (2018, 2019):
        path = flood_dir / f"flood_extent_{year}_kerala.gpkg"
        layer = f"flood_extent_{year}"
        if not path.exists():
            records.append({"event_map_year": year, "status": "unavailable_extent"})
            continue
        geometry, geometry_crs = _read_flood(path, layer)
        overlay_crs = "EPSG:32643"
        overlay_geometry = (gpd.GeoSeries([geometry], crs=geometry_crs).to_crs(overlay_crs)
                            .geometry.iloc[0].simplify(25, preserve_topology=True))
        overlay_geometry = make_valid(overlay_geometry)
        print(f"Summarizing {year} exposure against the 25 m generalized map footprint...")
        population_stats = _population_count(population, overlay_geometry, overlay_crs)
        road_stats = _road_exposure(roads, overlay_geometry, overlay_crs)
        building_stats = _building_area(building_coverage, overlay_geometry, overlay_crs)
        facility_stats = _facility_counts(facilities, overlay_geometry, overlay_crs)
        area_km2 = float(gpd.GeoSeries([geometry], crs=geometry_crs).to_crs("EPSG:6933").area.iloc[0] / 1_000_000)
        summary = {"event_map_year": year, "event_date": "unknown; map year label only",
                   "map_extent_area_km2": area_km2, **population_stats, **building_stats,
                   "exposure_overlay_generalization_m": 25,
                   "critical_facility_counts_json": json.dumps(facility_stats, sort_keys=True),
                   "source_extent": path.relative_to(ROOT).as_posix(),
                   "interpretation": "2024 modeled population and estimated mapped OSM assets in a map-derived event footprint; not observed event impacts",
                   "positional_warning": "Flood source map has no independent RMS accuracy; facility intersections use a 25 m topology-preserving geometry simplification. Road length and building area use 1-km grids weighted by 100-m event-footprint sampling."}
        summary_rows.append(summary)
        for item in road_stats:
            road_rows.append({"event_map_year": year, **item,
                              "warning": "Mapped road length is estimated from a 1-km OSM density grid, not a feature-level count; not confirmed event damage."})
        records.append({"event_map_year": year, **summary,
                        "road_exposure_rows": len(road_stats),
                        "critical_facility_counts": facility_stats})
    with (ROOT / "data/processed/flood_layers/flood_footprint_exposure_2024_population.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(summary_rows[0]) if summary_rows else ["event_map_year", "status"])
        writer.writeheader(); writer.writerows(summary_rows)
    with (ROOT / "data/processed/flood_layers/flood_footprint_road_exposure.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(road_rows[0]) if road_rows else ["event_map_year", "highway_class"])
        writer.writeheader(); writer.writerows(road_rows)
    report = {"generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "records": records,
              "limitations": ["Population reference year is 2024, not the flood event year.",
                              "Estimated population in mapped flood footprint is exposure, not observed affected people or impacts.",
                              "Flood footprint geometry is map-derived with no independent positional error estimate; facility intersections use a 25 m topology-preserving simplification.",
                              "Mapped road length and building area are estimates from 1-km grids weighted by 100-m event-footprint sampling; no road feature count is inferred.",
                              "Mapped building footprint area inside flood extents is estimated from a 1-km raster, with the flood footprint sampled at 100 m; it is not an exact polygon sum.",
                              "OSM coverage and classification completeness vary.",
                              "Landslide exposure buffers were not created because source marker positional uncertainty is unquantified and no buffer distance was specified."]}
    (audit / "flood_footprint_exposure_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Flood footprint exposure records: {len(summary_rows)}")
    print(f"Report: outputs/audit/flood_footprint_exposure_report.json")
    return report


def main() -> None:
    argparse.ArgumentParser(description=__doc__).parse_args()
    run()


if __name__ == "__main__":
    main()
