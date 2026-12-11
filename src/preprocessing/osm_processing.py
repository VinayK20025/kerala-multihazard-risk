"""Extract clipped OSM transport, buildings and infrastructure from a PBF."""
from __future__ import annotations

import csv
from functools import lru_cache
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pyogrio
import rasterio
import shapely
import yaml
from pyproj import CRS
from rasterio.features import geometry_mask, rasterize
from rasterio.transform import from_origin
from rasterio.enums import MergeAlg
from scipy import ndimage
from shapely import make_valid
from shapely.geometry import box, mapping
from shapely.strtree import STRtree

LOGGER = logging.getLogger("osm_processing")
RETAINED_TAGS = {
    "access", "aeroway", "amenity", "barrier", "bridge", "building", "emergency",
    "harbour", "healthcare", "highway", "lanes", "landuse", "man_made", "name",
    "office", "oneway", "place", "power", "railway", "ref", "service", "shop",
    "surface", "tourism", "tunnel", "waterway",
}
FACILITY_TAGS = {"aeroway", "amenity", "building", "emergency", "harbour", "healthcare",
                 "landuse", "man_made", "office", "power", "railway", "shop", "tourism"}


@lru_cache(maxsize=16)
def _tag_regex(tag_keys: tuple[str, ...]) -> re.Pattern[str]:
    keys = "|".join(re.escape(key) for key in sorted(tag_keys, key=len, reverse=True))
    return re.compile(r'"(' + keys + r')"\s*=>\s*"((?:[^"\\]|\\.)*)"')


def _unescape(value: str) -> str:
    return value.replace('\\"', '"').replace('\\\\', '\\')


def parse_other_tags(value: Any, tag_keys: tuple[str, ...] | None = None) -> dict[str, str]:
    if not isinstance(value, str) or not value:
        return {}
    keys = tag_keys or tuple(sorted(RETAINED_TAGS))
    regex = _tag_regex(tuple(keys))
    return {key: _unescape(val) for key, val in regex.findall(value)}


def _ensure_valid(gdf: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    if gdf.crs is None:
        raise ValueError("An OSM layer has no CRS.")
    if not gdf.crs.equals(CRS.from_epsg(4326)):
        gdf = gdf.to_crs("EPSG:4326")
    gdf = gdf.loc[gdf.geometry.notna() & ~gdf.geometry.is_empty].copy()
    bad = ~gdf.geometry.is_valid
    if bad.any():
        gdf.loc[bad, "geometry"] = gdf.loc[bad].geometry.make_valid()
    return gdf


def _clip(gdf: gpd.GeoDataFrame, state: Any) -> gpd.GeoDataFrame:
    if gdf.empty:
        return gdf
    frame = _ensure_valid(gdf)
    geoms = np.asarray(frame.geometry.to_numpy(), dtype=object)
    # The state polygon has many boundary vertices and is reused for every
    # feature. Prepare it once, then keep it as the first predicate argument so
    # GEOS can use its prepared geometry index for these bulk queries.
    shapely.prepare(state)
    covered = shapely.covers(state, geoms)
    intersects = shapely.intersects(state, geoms)
    keep = covered | intersects
    result = frame.loc[keep].copy()
    clipped_geometries = geoms[keep].copy()
    partial = ~covered[keep]
    if partial.any():
        clipped_geometries[partial] = shapely.intersection(clipped_geometries[partial], state)
    result = result.set_geometry(gpd.GeoSeries(clipped_geometries, index=result.index, crs=frame.crs))
    result = result.loc[result.geometry.notna() & ~result.geometry.is_empty]
    return result.reset_index(drop=True)


def _load_layer(pbf: Path, layer: str, bbox: tuple[float, float, float, float],
                columns: list[str], where: str) -> gpd.GeoDataFrame:
    LOGGER.info("Reading OSM %s layer inside study-area bounding box", layer)
    frame = pyogrio.read_dataframe(pbf, layer=layer, bbox=bbox, columns=columns,
                                   where=where, use_arrow=True)
    LOGGER.info("Read %s OSM %s features before polygon clipping", len(frame), layer)
    return frame


def _expanded_tags(frame: gpd.GeoDataFrame, tag_keys: set[str] = RETAINED_TAGS) -> gpd.GeoDataFrame:
    if "other_tags" not in frame.columns:
        frame["other_tags"] = None
    keys = tuple(sorted(tag_keys))
    parsed = [parse_other_tags(raw, keys) if isinstance(raw, str) and raw else {}
              for raw in frame["other_tags"]]
    tags = __import__("pandas").DataFrame.from_records(parsed, index=frame.index)
    if tags.empty:
        return frame
    common = [key for key in tags.columns if key in frame.columns]
    for key in common:
        frame[key] = frame[key].where(frame[key].notna(), tags[key])
    additional = tags.drop(columns=common, errors="ignore")
    return __import__("pandas").concat([frame, additional], axis=1).copy()


def _set_group(frame: gpd.GeoDataFrame, field: str, values: set[str], label: str) -> gpd.GeoDataFrame:
    if field not in frame:
        return frame.iloc[0:0].copy()
    mask = frame[field].astype("string").str.lower().isin(values)
    return frame.loc[mask].copy()


def _write_layer(frame: gpd.GeoDataFrame, path: Path, layer: str,
                 output_crs: str, *, append: bool = False) -> None:
    if frame.empty:
        # Keep a consistent schema for empty feature groups in the audit.
        LOGGER.warning("No features were found for OSM layer %s", layer)
        return
    transformed = frame.to_crs(output_crs)
    transformed["source"] = "OpenStreetMap contributors"
    transformed["source_extract"] = "southern-zone-261208.osm.pbf"
    transformed["extract_date_candidate"] = "2026-12-08; filename convention only"
    transformed.to_file(path, layer=layer, driver="GPKG", mode="a" if append else "w")


def _road_metrics(roads: gpd.GeoDataFrame, districts: gpd.GeoDataFrame,
                  state: Any, processed: Path, resolution_m: int,
                  analysis_crs: str, *, overwrite: bool) -> dict[str, Any]:
    roads_m = roads.to_crs(analysis_crs)
    districts_m = districts.to_crs(analysis_crs)
    area_state = gpd.GeoSeries([state], crs="EPSG:4326").to_crs(analysis_crs).iloc[0]
    metrics_path = processed / "infrastructure_layers" / "road_length_by_district.csv"
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metric_rows = []
    road_index = roads_m.sindex
    for _, district in districts_m.iterrows():
        candidate_idx = road_index.query(district.geometry, predicate="intersects")
        candidates = roads_m.iloc[candidate_idx]
        if not candidates.empty:
            clipped = candidates.geometry.intersection(district.geometry)
            lengths_km = clipped.length / 1000
            data = candidates[["district_name"]].copy() if "district_name" in candidates else candidates[["highway"]].copy()
            highway_values = candidates["highway"].fillna("unknown").astype(str)
            grouped = {}
            for highway, length in zip(highway_values, lengths_km):
                grouped[highway] = grouped.get(highway, 0.0) + float(length)
        else:
            grouped = {}
        area_km2 = district.geometry.area / 1_000_000
        for highway, length in sorted(grouped.items()):
            metric_rows.append({"district_name": district["district_name"], "highway_class": highway,
                                "road_length_km": length, "district_area_km2": area_km2,
                                "road_length_km_per_km2": length / area_km2 if area_km2 else None,
                                "measurement_crs": analysis_crs})
    with metrics_path.open("w", newline="", encoding="utf-8-sig") as stream:
        fields = ["district_name", "highway_class", "road_length_km", "district_area_km2",
                  "road_length_km_per_km2", "measurement_crs"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(metric_rows)

    # Allocate each OSM line's actual length among the 1-km cells it crosses.
    # Cell/polygon intersections use the projected line, avoiding line-presence
    # counts being mislabeled as road density.
    density_path = processed / "infrastructure_layers" / "road_density_kerala_1km.tif"
    if density_path.exists() and not overwrite:
        raise FileExistsError(f"Output exists; pass --overwrite: {density_path}")
    minx, miny, maxx, maxy = area_state.bounds
    left = np.floor(minx / resolution_m) * resolution_m
    top = np.ceil(maxy / resolution_m) * resolution_m
    right = np.ceil(maxx / resolution_m) * resolution_m
    bottom = np.floor(miny / resolution_m) * resolution_m
    width, height = int(round((right - left) / resolution_m)), int(round((top - bottom) / resolution_m))
    transform = from_origin(left, top, resolution_m, resolution_m)
    road_km = np.zeros((height, width), dtype=np.float64)
    # Build the analysis-cell index once and intersect road geometries in
    # vectorized batches. This avoids rebuilding hundreds of thousands of cell
    # polygons for every OSM way.
    inside = geometry_mask([mapping(area_state)], out_shape=(height, width), transform=transform,
                           invert=True, all_touched=False)
    state_area_km2 = np.zeros((height, width), dtype=np.float32)
    state_area_km2[inside] = 1.0
    interior = ndimage.binary_erosion(inside, structure=np.ones((3, 3), dtype=bool), border_value=0)
    edge_rows, edge_cols = np.where(inside & ~interior)
    for r, c in zip(edge_rows, edge_cols):
        cell_top = top - r * resolution_m
        cell_left = left + c * resolution_m
        cell = box(cell_left, cell_top - resolution_m, cell_left + resolution_m, cell_top)
        state_area_km2[r, c] = cell.intersection(area_state).area / 1_000_000
    cell_positions = np.argwhere(inside)
    cell_geometries = np.asarray([
        box(left + c * resolution_m, top - (r + 1) * resolution_m,
            left + (c + 1) * resolution_m, top - r * resolution_m)
        for r, c in cell_positions
    ], dtype=object)
    cell_flat_indices = np.ravel_multi_index((cell_positions[:, 0], cell_positions[:, 1]), (height, width))
    cell_tree = STRtree(cell_geometries)
    road_geometries = np.asarray(roads_m.geometry.to_numpy(), dtype=object)
    for start in range(0, len(road_geometries), 10000):
        batch = road_geometries[start:start + 10000]
        nonempty = ~shapely.is_empty(batch)
        batch = batch[nonempty]
        if not len(batch):
            continue
        pairs = cell_tree.query(batch, predicate="intersects")
        if pairs.size == 0:
            continue
        segments = shapely.intersection(batch[pairs[0]], cell_geometries[pairs[1]])
        lengths_km = shapely.length(segments) / 1000.0
        np.add.at(road_km.ravel(), cell_flat_indices[pairs[1]], lengths_km)
    density = np.full((height, width), -9999, dtype=np.float32)
    valid = inside & (state_area_km2 > 0)
    density[valid] = road_km[valid] / state_area_km2[valid]
    profile = {"driver": "GTiff", "width": width, "height": height, "count": 1,
               "dtype": "float32", "crs": analysis_crs, "transform": transform,
               "nodata": -9999, "compress": "DEFLATE", "predictor": 3,
               "tiled": True, "blockxsize": 256, "blockysize": 256}
    with rasterio.open(density_path, "w", **profile) as dst:
        dst.write(density, 1)
        dst.update_tags(units="km of mapped OSM road per km2 of Kerala land area",
                        resolution_m=str(resolution_m), measurement="intersection length allocated to grid cell",
                        source="OpenStreetMap contributors; coverage/completeness varies")

    major = roads_m.loc[roads_m.highway.astype("string").str.lower().isin(
        {"motorway", "motorway_link", "trunk", "trunk_link", "primary", "primary_link", "secondary", "secondary_link"})]
    major_path = processed / "infrastructure_layers" / "major_road_distance_kerala_1km.tif"
    if major_path.exists() and not overwrite:
        raise FileExistsError(f"Output exists; pass --overwrite: {major_path}")
    features = [(mapping(g), 1) for g in major.geometry if g is not None and not g.is_empty]
    road_mask = rasterize(features, out_shape=(height, width), transform=transform,
                          fill=0, dtype="uint8", all_touched=True)
    distances = ndimage.distance_transform_edt(road_mask == 0, sampling=(resolution_m, resolution_m)).astype(np.float32)
    distances[~inside] = -9999
    with rasterio.open(major_path, "w", **profile) as dst:
        dst.write(distances, 1)
        dst.update_tags(units="metres", definition="Euclidean distance to mapped OSM motorway/trunk/primary/secondary roads; not travel time")
    return {"district_summary_csv": metrics_path.as_posix(), "district_records": len(metric_rows),
            "road_density_raster": density_path.as_posix(), "major_road_distance_raster": major_path.as_posix(),
            "major_road_feature_count": len(major)}


def process_building_coverage(root: Path, config_path: Path, *, overwrite: bool = False) -> dict[str, Any]:
    """Allocate mapped building-footprint area to the 1-km road-density grid."""
    with config_path.open(encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    processed = root / config["paths"]["processed"]
    roads_grid_path = processed / "infrastructure_layers" / "road_density_kerala_1km.tif"
    buildings_path = processed / "infrastructure_layers" / "buildings_kerala.gpkg"
    output = processed / "infrastructure_layers" / "building_coverage_kerala_1km.tif"
    if not roads_grid_path.exists() or not buildings_path.exists():
        raise FileNotFoundError("Run the OSM road and building extraction before building coverage.")
    if output.exists() and not overwrite:
        raise FileExistsError(f"Output exists; pass --overwrite: {output}")
    state_gdf = gpd.read_file(root / config["study_area"]["state_boundary_file"],
                              layer=config["study_area"]["state_boundary_layer"])
    state = state_gdf.to_crs(config["project"]["analysis_crs"]).geometry.iloc[0]
    buildings = gpd.read_file(buildings_path, layer="buildings").to_crs(config["project"]["analysis_crs"])
    buildings = buildings.loc[buildings.geometry.notna() & ~buildings.geometry.is_empty].copy()
    with rasterio.open(roads_grid_path) as grid:
        height, width = grid.height, grid.width
        transform, crs = grid.transform, grid.crs
        resolution = int(round(grid.transform.a))
        left, top = grid.transform.c, grid.transform.f
        inside = geometry_mask([mapping(state)], out_shape=(height, width), transform=transform,
                               invert=True, all_touched=False)
        state_area_km2 = np.zeros((height, width), dtype=np.float64)
        state_area_km2[inside] = (resolution * resolution) / 1_000_000
        interior = ndimage.binary_erosion(inside, structure=np.ones((3, 3), dtype=bool), border_value=0)
        for r, c in zip(*np.where(inside & ~interior)):
            cell = box(left + c * resolution, top - (r + 1) * resolution,
                       left + (c + 1) * resolution, top - r * resolution)
            state_area_km2[r, c] = cell.intersection(state).area / 1_000_000
        cell_positions = np.argwhere(inside)
        cell_geometries = np.asarray([
            box(left + c * resolution, top - (r + 1) * resolution,
                left + (c + 1) * resolution, top - r * resolution)
            for r, c in cell_positions
        ], dtype=object)
        cell_flat_indices = np.ravel_multi_index((cell_positions[:, 0], cell_positions[:, 1]), (height, width))
        area = np.zeros((height, width), dtype=np.float64)
        if len(buildings) and len(cell_geometries):
            tree = STRtree(cell_geometries)
            geometries = np.asarray(buildings.geometry.to_numpy(), dtype=object)
            for start in range(0, len(geometries), 2000):
                batch = geometries[start:start + 2000]
                nonempty = ~shapely.is_empty(batch)
                batch = batch[nonempty]
                if not len(batch):
                    continue
                pairs = tree.query(batch, predicate="intersects")
                if pairs.size:
                    pieces = shapely.intersection(batch[pairs[0]], cell_geometries[pairs[1]])
                    square_metres = shapely.area(pieces)
                    np.add.at(area.ravel(), cell_flat_indices[pairs[1]], square_metres)
    valid = inside & (state_area_km2 > 0)
    density = np.full((height, width), -9999, dtype=np.float32)
    density[valid] = (area[valid] / (state_area_km2[valid] * 1_000_000) * 100).astype(np.float32)
    profile = {"driver": "GTiff", "width": width, "height": height, "count": 1,
               "dtype": "float32", "crs": crs, "transform": transform,
               "nodata": -9999, "compress": "DEFLATE", "predictor": 3,
               "tiled": True, "blockxsize": 256, "blockysize": 256}
    with rasterio.open(output, "w", **profile) as dst:
        dst.write(density, 1)
        dst.update_tags(units="percent mapped building footprint area per valid Kerala grid-cell land area",
                        resolution_m=str(resolution), measurement="intersection footprint area allocated to grid cell",
                        source="OpenStreetMap contributors; coverage/completeness varies",
                        caveat="Overlapping OSM footprints, if present, contribute summed footprint area.")
    report = {"output": output.relative_to(root).as_posix(), "building_features": int(len(buildings)),
              "analysis_crs": str(crs), "resolution_m": resolution, "valid_grid_cells": int(valid.sum()),
              "maximum_coverage_percent": float(density[valid].max()) if valid.any() else None,
              "note": "Mapped footprint coverage only; OSM omissions do not indicate absence of buildings."}
    audit_path = root / config["paths"]["audit"] / "building_coverage_report.json"
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return report


def process_osm(root: Path, config_path: Path, *, overwrite: bool = False) -> dict[str, Any]:
    with config_path.open(encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    state_path = root / config["study_area"]["state_boundary_file"]
    district_path = root / config["study_area"]["district_boundary_file"]
    state_gdf = gpd.read_file(state_path, layer=config["study_area"]["state_boundary_layer"])
    districts = gpd.read_file(district_path, layer=config["study_area"]["district_boundary_layer"])
    if state_gdf.crs is None or districts.crs is None or len(state_gdf) != 1 or len(districts) != 14:
        raise ValueError("Study boundaries are missing or invalid; OSM extraction stopped.")
    state = state_gdf.geometry.iloc[0]
    bbox = tuple(state.bounds)
    pbf = root / config["vector"]["osm"]["source_file"]
    if not pbf.exists():
        raise FileNotFoundError(pbf)
    processed = root / config["paths"]["processed"]
    out_dir = processed / "infrastructure_layers"
    out_dir.mkdir(parents=True, exist_ok=True)
    roads_path = out_dir / "roads_kerala.gpkg"
    buildings_path = out_dir / "buildings_kerala.gpkg"
    facilities_path = out_dir / "critical_infrastructure_kerala.gpkg"
    for output in (roads_path, buildings_path, facilities_path):
        if output.exists():
            if not overwrite:
                raise FileExistsError(f"Output exists; pass --overwrite: {output}")
            output.unlink()

    line_cols = ["osm_id", "name", "highway", "ref", "railway", "waterway", "other_tags"]
    lines = _load_layer(pbf, "lines", bbox, line_cols,
                        "highway IS NOT NULL OR railway IS NOT NULL OR waterway IS NOT NULL")
    LOGGER.info("Expanding bridge/tunnel tags for %s line features", len(lines))
    lines = _expanded_tags(lines, {"bridge", "tunnel"})
    LOGGER.info("Applying state containment and clipping boundary-crossing line features")
    lines = _clip(lines, state)
    roads = lines.loc[lines.highway.notna()].copy()
    rails = lines.loc[lines.railway.notna()].copy()
    waterways = lines.loc[lines.waterway.notna()].copy()
    for frame in (roads, rails, waterways):
        frame["osm_type"] = "way"
    roads["road_group"] = np.select(
        [roads.highway.isin(["motorway", "motorway_link", "trunk", "trunk_link"]),
         roads.highway.isin(["primary", "primary_link"]), roads.highway.isin(["secondary", "secondary_link"]),
         roads.highway.isin(["tertiary", "tertiary_link"]), roads.highway.isin(["residential", "living_street"]),
         roads.highway.eq("unclassified"), roads.highway.eq("service"), roads.highway.eq("track")],
        ["motorway_or_trunk", "primary", "secondary", "tertiary", "residential", "unclassified", "service", "track"],
        default="other_osm_highway")
    roads_path.parent.mkdir(parents=True, exist_ok=True)
    _write_layer(roads, roads_path, "roads", config["vector"]["osm"]["output_crs"])
    if not rails.empty:
        _write_layer(rails, roads_path, "railway_lines", config["vector"]["osm"]["output_crs"], append=True)
    if not waterways.empty:
        _write_layer(waterways, roads_path, "waterway_lines", config["vector"]["osm"]["output_crs"], append=True)

    poly_cols = ["osm_id", "osm_way_id", "name", "type", "building", "amenity", "aeroway",
                 "office", "shop", "tourism", "man_made", "landuse", "other_tags"]
    polygon_tag_filter = " OR ".join(
        ["building IS NOT NULL", "amenity IS NOT NULL", "aeroway IS NOT NULL",
         "office IS NOT NULL", "shop IS NOT NULL", "tourism IS NOT NULL",
         "man_made IS NOT NULL", "landuse IS NOT NULL"]
        + [f"other_tags LIKE '%\"{key}\"%'" for key in sorted(FACILITY_TAGS)]
    )
    polygons = _load_layer(pbf, "multipolygons", bbox, poly_cols,
                           polygon_tag_filter)
    LOGGER.info("Expanding facility tags for %s polygon features", len(polygons))
    polygons = _expanded_tags(polygons, FACILITY_TAGS)
    polygons = _clip(polygons, state)
    polygons["osm_type"] = "way_or_relation"
    if "building" in polygons:
        polygons["building_group"] = np.select(
            [polygons.building.astype("string").str.lower().isin({"house", "detached", "semidetached_house", "terrace", "apartments", "residential", "bungalow", "dormitory", "houseboat"}),
             polygons.building.astype("string").str.lower().isin({"commercial", "retail", "office"}),
             polygons.building.astype("string").str.lower().isin({"industrial", "warehouse", "factory"}),
             polygons.building.astype("string").str.lower().isin({"civic", "public", "government", "school", "hospital", "university"})],
            ["residential_tagged", "commercial_tagged", "industrial_tagged", "public_or_institutional_tagged"],
            default="other_or_unspecified")
    buildings = polygons.loc[polygons.building.notna()].copy() if "building" in polygons else polygons.iloc[0:0].copy()
    _write_layer(buildings, buildings_path, "buildings", config["vector"]["osm"]["output_crs"])

    point_cols = ["osm_id", "name", "barrier", "highway", "man_made", "place", "other_tags"]
    point_tag_filter = " OR ".join(
        ["barrier IS NOT NULL", "highway IS NOT NULL", "man_made IS NOT NULL", "place IS NOT NULL"]
        + [f"other_tags LIKE '%\"{key}\"%'" for key in sorted(FACILITY_TAGS)]
    )
    points = _load_layer(pbf, "points", bbox, point_cols, point_tag_filter)
    LOGGER.info("Expanding facility tags for %s point features", len(points))
    points = _expanded_tags(points, FACILITY_TAGS | {"barrier", "highway", "place"})
    points = _clip(points, state)
    points["osm_type"] = "node"
    all_infrastructure = gpd.GeoDataFrame(
        __import__("pandas").concat([polygons, points], ignore_index=True, sort=False),
        geometry="geometry", crs="EPSG:4326")

    def tag_values(frame: gpd.GeoDataFrame, key: str) -> Any:
        if key not in frame:
            return __import__("pandas").Series([None] * len(frame), index=frame.index, dtype="string")
        return frame[key].astype("string").str.lower()

    amenity = tag_values(all_infrastructure, "amenity")
    healthcare = tag_values(all_infrastructure, "healthcare")
    railway_tag = tag_values(all_infrastructure, "railway")
    aeroway = tag_values(all_infrastructure, "aeroway")
    power = tag_values(all_infrastructure, "power")
    office = tag_values(all_infrastructure, "office")
    emergency = tag_values(all_infrastructure, "emergency")
    facility_groups = {
        "hospitals": (amenity.isin({"hospital"}) | healthcare.isin({"hospital"})),
        "schools": (amenity.isin({"school", "college", "university", "kindergarten"})
                    | tag_values(all_infrastructure, "building").isin({"school", "college", "university"})),
        "public_facilities": (amenity.isin({"police", "fire_station", "government", "courthouse", "townhall", "clinic"})
                              | emergency.notna() | office.isin({"government"})),
        "railway_stations": railway_tag.isin({"station", "halt", "tram_stop", "subway_entrance"}),
        "airports": aeroway.isin({"aerodrome", "terminal", "helipad"}),
        "ports": (tag_values(all_infrastructure, "landuse").eq("port")
                  | tag_values(all_infrastructure, "man_made").isin({"pier", "breakwater"})
                  | tag_values(all_infrastructure, "harbour").eq("yes")),
        "power_infrastructure": power.isin({"plant", "substation", "generator", "transformer", "tower", "pole"}),
    }
    category_counts = {}
    append = False
    for layer_name, mask in facility_groups.items():
        group = all_infrastructure.loc[mask.fillna(False)].copy()
        category_counts[layer_name] = len(group)
        if not group.empty:
            _write_layer(group, facilities_path, layer_name, config["vector"]["osm"]["output_crs"], append=append)
            append = True

    metrics = _road_metrics(roads, districts, state, processed,
                            int(config["vector"]["osm"]["road_density_resolution_m"]),
                            config["project"]["analysis_crs"], overwrite=overwrite)
    audit = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "input_file": pbf.relative_to(root).as_posix(),
        "input_bounds": [70.004872, 5.943921, 95.55906, 19.922681],
        "input_bounds_source": "GDAL OSM driver dataset extent",
        "extraction_date_candidate": "2026-12-08; inferred from filename only",
        "source_crs": "EPSG:4326",
        "analysis_crs": config["project"]["analysis_crs"],
        "boundary_file": config["study_area"]["state_boundary_file"],
        "roads": {"features": len(roads), "path": roads_path.relative_to(root).as_posix(),
                  "highway_values": roads.highway.fillna("unknown").value_counts().to_dict()},
        "railway_lines": {"features": len(rails)},
        "osm_waterway_lines": {"features": len(waterways), "role": "volunteered reference features only; not a verified hydrology network"},
        "building_footprints": {"features": len(buildings), "path": buildings_path.relative_to(root).as_posix(),
                                "building_tag_groups": buildings.building_group.value_counts().to_dict() if "building_group" in buildings else {}},
        "infrastructure_feature_counts": category_counts,
        "road_metrics": metrics,
        "limitations": [
            "OSM is volunteered geographic information; missing features are not evidence of ground absence.",
            "The PBF filename suggests an extraction date, but the file header did not expose a verified timestamp.",
            "Coverage metadata indicates a regional southern-zone extract that contains the full Kerala boundary extent; feature completeness and licensing attribution remain per OSM ODbL requirements.",
            "Building semantic groups use explicit OSM building tags; generic building=yes features remain unclassified.",
            "Major-road distance is Euclidean distance, not routed travel time or network accessibility.",
        ],
    }
    audit_path = root / config["paths"]["audit"] / "osm_processing_report.json"
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text(json.dumps(audit, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    return audit
