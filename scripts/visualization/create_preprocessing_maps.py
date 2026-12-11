#!/usr/bin/env python3
"""Create source-aware overview maps of available Kerala thematic layers."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
import sys
from typing import Any

import geopandas as gpd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
import numpy as np
import pyogrio
import rasterio
import shapely
from rasterio.features import geometry_mask
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.warp import calculate_default_transform, reproject
from shapely.geometry import mapping

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from src.visualization.maps import clear_figure_titles

OUT = ROOT / "outputs" / "maps" / "preprocessing"
MAP_CRS = "EPSG:32643"
CLASS_LABELS = {
    10: ("Tree cover", "#006400"), 20: ("Shrubland", "#ffbb22"), 30: ("Grassland", "#ffff4c"),
    40: ("Cropland", "#f096ff"), 50: ("Built-up", "#fa0000"), 60: ("Bare/sparse", "#b4b4b4"),
    70: ("Snow/ice", "#f0f0f0"), 80: ("Permanent water", "#0064c8"), 90: ("Herbaceous wetland", "#0096a0"),
    95: ("Mangroves", "#00cf75"), 100: ("Moss/lichen", "#fae6a0"),
}


def save_figure(fig: plt.Figure, path: Path) -> None:
    clear_figure_titles(fig)
    fig.savefig(path, dpi=220, facecolor="white")
    plt.close(fig)


def load_admin() -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    state = gpd.read_file(ROOT / "data/processed/base_layers/kerala_state_boundary.gpkg", layer="kerala_state").to_crs(MAP_CRS)
    districts = gpd.read_file(ROOT / "data/processed/base_layers/kerala_district_boundaries.gpkg", layer="kerala_districts").to_crs(MAP_CRS)
    return state, districts


def add_base(ax: Any, state: gpd.GeoDataFrame, districts: gpd.GeoDataFrame) -> tuple[float, float, float, float]:
    # Keep the neutral state fill below thematic rasters and vectors.
    state.plot(ax=ax, facecolor="#f7f5ef", edgecolor="#222222", linewidth=1.1, zorder=1)
    districts.boundary.plot(ax=ax, color="#777777", linewidth=0.35, zorder=6)
    minx, miny, maxx, maxy = state.total_bounds
    padx, pady = (maxx-minx)*0.07, (maxy-miny)*0.05
    ax.set_xlim(minx-padx, maxx+padx)
    ax.set_ylim(miny-pady, maxy+pady)
    ax.set_aspect("equal")
    ax.set_axis_off()
    return minx-padx, miny-pady, maxx+padx, maxy+pady


def add_north_scale(ax: Any) -> None:
    xlim, ylim = ax.get_xlim(), ax.get_ylim()
    width, height = xlim[1]-xlim[0], ylim[1]-ylim[0]
    x0, y0 = xlim[0] + width*0.06, ylim[0] + height*0.06
    length = min(25000.0, width*0.22)
    ax.plot([x0, x0+length], [y0, y0], color="black", linewidth=3, solid_capstyle="butt", zorder=10)
    ax.plot([x0, x0+length/2], [y0, y0], color="white", linewidth=1, solid_capstyle="butt", zorder=11)
    ax.text(x0+length/2, y0+height*0.012, f"{length/1000:g} km", ha="center", va="bottom", fontsize=8,
            bbox={"facecolor":"white","edgecolor":"none","alpha":0.75,"pad":1}, zorder=12)
    ax.annotate("N", xy=(0.94, 0.92), xytext=(0.94, 0.83), xycoords="axes fraction", textcoords="axes fraction",
                ha="center", va="bottom", fontsize=10, fontweight="bold",
                arrowprops={"arrowstyle":"-|>","lw":1.3,"color":"black"}, zorder=20)


def mask_raster_to_state(data: np.ndarray, extent: tuple[float, float, float, float],
                         state: gpd.GeoDataFrame) -> np.ma.MaskedArray:
    """Hide display pixels outside Kerala after raster reprojection."""
    left, right, bottom, top = extent
    transform = from_bounds(left, bottom, right, top, data.shape[1], data.shape[0])
    geometry = state.geometry.union_all()
    inside = geometry_mask([mapping(geometry)], out_shape=data.shape, transform=transform,
                           invert=True, all_touched=False)
    return np.ma.array(data, mask=~inside)


def raster_display(path: Path, resolution_m: float = 5000,
                   resampling_method: Resampling | None = None) -> tuple[np.ndarray, tuple[float, float, float, float], float | None]:
    with rasterio.open(path) as src:
        transform, width, height = calculate_default_transform(
            src.crs, MAP_CRS, src.width, src.height, *src.bounds, resolution=resolution_m)
        dtype = "float32" if src.dtypes[0].startswith("float") else src.dtypes[0]
        nodata = src.nodata
        destination = np.full((height, width), nodata if nodata is not None else 0, dtype=dtype)
        resampling = resampling_method or (
            Resampling.nearest if src.dtypes[0] in {"uint8", "uint16", "int16", "int32"} else Resampling.bilinear)
        reproject(source=rasterio.band(src, 1), destination=destination,
                  src_transform=src.transform, src_crs=src.crs, src_nodata=nodata,
                  dst_transform=transform, dst_crs=MAP_CRS, dst_nodata=nodata,
                  resampling=resampling, warp_mem_limit=64, num_threads=2)
        extent = (transform.c, transform.c + width*transform.a,
                  transform.f + height*transform.e, transform.f)
        return destination, extent, nodata


def single_raster_map(state: gpd.GeoDataFrame, districts: gpd.GeoDataFrame, filename: str,
                      title: str, subtitle: str, raster_rel: str, *, cmap: str = "viridis",
                      label: str, categorical: bool = False, log1p: bool = False,
                      vmin: float | None = None, vmax: float | None = None,
                      resolution_m: float = 5000,
                      resampling_method: Resampling | None = None) -> dict[str, str]:
    path = ROOT / raster_rel
    data, extent, nodata = raster_display(path, resolution_m, resampling_method)
    data = mask_raster_to_state(data, extent, state)
    mask = np.ma.getmaskarray(data) | ((data == nodata) if nodata is not None else ~np.isfinite(data))
    values = np.ma.array(data, mask=mask)
    if log1p:
        values = np.ma.log(1 + np.ma.maximum(values, 0))
    fig, ax = plt.subplots(figsize=(8.8, 9.5), dpi=220)
    add_base(ax, state, districts)
    image = ax.imshow(values, extent=extent, origin="upper", cmap=cmap, vmin=vmin, vmax=vmax,
                      interpolation="nearest", zorder=2)
    state.boundary.plot(ax=ax, color="#1d1d1d", linewidth=1.1, zorder=6)
    add_north_scale(ax)
    fig.suptitle(title, x=0.08, y=0.965, ha="left", fontsize=17, fontweight="bold")
    fig.text(0.08, 0.935, subtitle, ha="left", fontsize=9, color="#444444")
    colorbar = fig.colorbar(image, ax=ax, fraction=0.046, pad=0.03, shrink=0.7)
    colorbar.set_label(label, fontsize=9)
    fig.text(0.08, 0.045, f"Source: {subtitle.split(' | ')[0]}    •    Map CRS: EPSG:32643    •    Administrative boundary: geoBoundaries",
             fontsize=7.5, color="#444444")
    fig.text(0.08, 0.027, "Map is an overview of source data; it is not a hazard or risk prediction.", fontsize=7.5, color="#555555")
    fig.subplots_adjust(left=0.06, right=0.86, top=0.90, bottom=0.10)
    OUT.mkdir(parents=True, exist_ok=True)
    output = OUT / filename
    save_figure(fig, output)
    return {"map": output.relative_to(ROOT).as_posix(), "source": raster_rel, "crs": MAP_CRS, "title": title}


def landcover_map(state: gpd.GeoDataFrame, districts: gpd.GeoDataFrame) -> dict[str, str]:
    rel = "data/processed/landcover_layers/landcover_esa_2021_kerala_partial.tif"
    with rasterio.open(ROOT / rel) as src:
        coverage = float(src.tags().get("coverage_fraction_by_pixel_count", "nan"))
    data, extent, nodata = raster_display(ROOT / rel, 3000)
    data = mask_raster_to_state(data, extent, state)
    codes = list(CLASS_LABELS)
    cmap = ListedColormap([CLASS_LABELS[code][1] for code in codes])
    cmap.set_bad(alpha=0)
    norm = BoundaryNorm([0.5] + [code+0.5 for code in codes], cmap.N)
    masked = np.ma.array(data, mask=np.ma.getmaskarray(data) | (data == nodata) | ~np.isin(data, codes))
    fig, ax = plt.subplots(figsize=(11.5, 9.5), dpi=220)
    add_base(ax, state, districts)
    ax.imshow(masked, extent=extent, origin="upper", cmap=cmap, norm=norm, interpolation="nearest", zorder=2)
    state.boundary.plot(ax=ax, color="#1d1d1d", linewidth=1.1, zorder=6)
    add_north_scale(ax)
    fig.suptitle("ESA WorldCover land cover, 2021", x=0.08, y=0.965, ha="left", fontsize=17, fontweight="bold")
    fig.text(0.08, 0.935, f"Valid coverage: {coverage:.1%} of in-state pixel centers; missing source tiles remain NoData.", fontsize=9, color="#444444")
    handles = [Patch(facecolor=CLASS_LABELS[c][1], edgecolor="none", label=f"{c}  {CLASS_LABELS[c][0]}") for c in codes]
    ax.legend(handles=handles, loc="center left", bbox_to_anchor=(1.01, 0.5), fontsize=6.4, frameon=True, framealpha=0.93, ncol=1,
              title="Official ESA class code", title_fontsize=7)
    fig.text(0.08, 0.045, "Source: ESA WorldCover 2021 v200 | Map CRS: EPSG:32643 | missing source tiles remain blank.", fontsize=7.5, color="#444444")
    fig.text(0.08, 0.027, "Class area and district statistics are valid-data totals, not full-state estimates.", fontsize=7.5, color="#555555")
    fig.subplots_adjust(left=0.06, right=0.95, top=0.90, bottom=0.10)
    OUT.mkdir(parents=True, exist_ok=True)
    output = OUT / "landcover_esa_2021_partial.png"
    save_figure(fig, output)
    return {"map": output.relative_to(ROOT).as_posix(), "source": rel, "crs": MAP_CRS, "title": "ESA WorldCover land cover, 2021"}


def vector_map(state: gpd.GeoDataFrame, districts: gpd.GeoDataFrame, filename: str,
               title: str, subtitle: str, layers: list[tuple[str, str, dict[str, Any]]]) -> dict[str, str]:
    fig, ax = plt.subplots(figsize=(8.8, 9.5), dpi=220)
    add_base(ax, state, districts)
    legend_handles = []
    for path, layer, style in layers:
        gdf = pyogrio.read_dataframe(ROOT / path, layer=layer, use_arrow=True)
        if gdf.crs is not None:
            gdf = gdf.to_crs(MAP_CRS)
        if gdf.empty:
            continue
        if style.get("where"):
            pass
        color = style.get("color", "#d73027")
        alpha = style.get("alpha", 0.85)
        gdf.plot(ax=ax, zorder=style.get("zorder", 3), color=color,
                 edgecolor=style.get("edgecolor", "none"), linewidth=style.get("linewidth", 0.35),
                 markersize=style.get("markersize", 10), alpha=alpha)
        geom_types = set(gdf.geom_type)
        label = style.get("label", layer)
        if geom_types & {"Point", "MultiPoint"}:
            legend_handles.append(Line2D([], [], linestyle="none", marker="o", color=color,
                                         markersize=6, alpha=alpha, label=label))
        elif geom_types & {"LineString", "MultiLineString", "LinearRing"}:
            legend_handles.append(Line2D([], [], color=color, linewidth=1.5, alpha=alpha, label=label))
        else:
            legend_handles.append(Patch(facecolor=color, edgecolor=style.get("edgecolor", "none"),
                                        alpha=alpha, label=label))
    state.boundary.plot(ax=ax, color="#1d1d1d", linewidth=1.1, zorder=8)
    add_north_scale(ax)
    fig.suptitle(title, x=0.08, y=0.965, ha="left", fontsize=17, fontweight="bold")
    fig.text(0.08, 0.935, subtitle, ha="left", fontsize=9, color="#444444")
    if legend_handles:
        ax.legend(handles=legend_handles, loc="lower right", fontsize=7, frameon=True, framealpha=0.93)
    fig.text(0.08, 0.045, "Map CRS: EPSG:32643    •    Administrative boundary: geoBoundaries    •    Source features are reference data.", fontsize=7.5, color="#444444")
    fig.text(0.08, 0.027, "Mapped absence does not establish real-world absence; event positions are map-derived where indicated.", fontsize=7.5, color="#555555")
    fig.subplots_adjust(left=0.06, right=0.95, top=0.90, bottom=0.10)
    OUT.mkdir(parents=True, exist_ok=True)
    output = OUT / filename
    save_figure(fig, output)
    return {"map": output.relative_to(ROOT).as_posix(), "source": ";".join(f"{a}:{b}" for a,b,_ in layers), "crs": MAP_CRS, "title": title}


def flood_exposure_maps(state: gpd.GeoDataFrame, districts: gpd.GeoDataFrame, year: int) -> list[dict[str, str]]:
    """Map modeled population and mapped OSM assets against a PDF-derived extent."""
    extent_path = ROOT / f"data/processed/flood_layers/flood_extent_{year}_kerala.gpkg"
    if not extent_path.exists():
        return []
    extent = gpd.read_file(extent_path, layer=f"flood_extent_{year}").to_crs(MAP_CRS)
    results: list[dict[str, str]] = []

    population_rel = "data/processed/population_layers/population_2024_kerala.tif"
    population, raster_extent, nodata = raster_display(ROOT / population_rel, 3000, Resampling.sum)
    population = mask_raster_to_state(population, raster_extent, state)
    population = np.ma.array(population, mask=np.ma.getmaskarray(population) |
                             ((population == nodata) if nodata is not None else ~np.isfinite(population)))
    population = np.ma.log(1 + np.ma.maximum(population, 0))
    fig, ax = plt.subplots(figsize=(8.8, 9.5), dpi=220)
    add_base(ax, state, districts)
    image = ax.imshow(population, extent=raster_extent, origin="upper", cmap="magma", interpolation="nearest", zorder=2)
    extent.plot(ax=ax, facecolor="#2b83ba", edgecolor="#045a8d", linewidth=0.5, alpha=0.4, zorder=7)
    state.boundary.plot(ax=ax, color="#1d1d1d", linewidth=1.1, zorder=8)
    add_north_scale(ax)
    fig.suptitle(f"Modeled population within mapped flood extent, {year}", x=0.08, y=0.965,
                 ha="left", fontsize=16, fontweight="bold")
    fig.text(0.08, 0.935, "WorldPop 2024 modeled persons per native cell; flood footprint digitized from the source PDF map.",
             ha="left", fontsize=8.5, color="#444444")
    colorbar = fig.colorbar(image, ax=ax, fraction=0.046, pad=0.03, shrink=0.7)
    colorbar.set_label("log1p modeled persons per approximately 3-km display cell", fontsize=8.5)
    ax.legend(handles=[Patch(facecolor="#2b83ba", edgecolor="#045a8d", alpha=0.4,
                             label=f"Map-derived flood extent, {year}")],
              loc="lower right", fontsize=7, frameon=True)
    fig.text(0.08, 0.045, "Map CRS: EPSG:32643 | geoBoundaries administration | population reference year is 2024.", fontsize=7.3, color="#444444")
    fig.text(0.08, 0.027, "Map-derived flood position has no independent RMS accuracy; overlay indicates potential exposure, not observed impacts.", fontsize=7.1, color="#555555")
    fig.subplots_adjust(left=0.06, right=0.86, top=0.90, bottom=0.10)
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"population_flood_extent_{year}_exposure.png"
    save_figure(fig, path)
    results.append({"map": path.relative_to(ROOT).as_posix(), "source": f"{population_rel};{extent_path.relative_to(ROOT).as_posix()}",
                    "crs": MAP_CRS, "title": f"Modeled population within mapped flood extent, {year}"})

    road_density_rel = "data/processed/infrastructure_layers/road_density_kerala_1km.tif"
    facilities_path = ROOT / "data/processed/infrastructure_layers/critical_infrastructure_kerala.gpkg"
    if not (ROOT / road_density_rel).exists():
        return results
    road_density, raster_extent, nodata = raster_display(ROOT / road_density_rel, 2000)
    road_density = mask_raster_to_state(road_density, raster_extent, state)
    road_density = np.ma.array(road_density, mask=np.ma.getmaskarray(road_density) |
                               ((road_density == nodata) if nodata is not None else ~np.isfinite(road_density)))
    projected_parts = shapely.make_valid(extent.geometry.array)
    event = shapely.union_all(projected_parts).simplify(25, preserve_topology=True)
    shapely.prepare(event)
    bbox = tuple(event.bounds)
    fig, ax = plt.subplots(figsize=(8.8, 9.5), dpi=220)
    add_base(ax, state, districts)
    image = ax.imshow(road_density, extent=raster_extent, origin="upper", cmap="inferno",
                      interpolation="nearest", zorder=2)
    legend_handles = []
    if facilities_path.exists():
        available = {str(item[0]) for item in pyogrio.list_layers(facilities_path)}
        for layer, color in [("hospitals", "#762a83"), ("schools", "#2166ac"), ("public_facilities", "#1b7837")]:
            if layer not in available:
                continue
            features = pyogrio.read_dataframe(facilities_path, layer=layer, bbox=bbox, use_arrow=True)
            if not features.empty:
                features = features.loc[shapely.intersects(event, features.geometry.array)]
                if not features.empty:
                    features.plot(ax=ax, color=color, markersize=12, alpha=0.9, zorder=7)
                    legend_handles.append(Line2D([], [], linestyle="none", marker="o", color=color,
                                                 markersize=6, label=f"OSM {layer.replace('_', ' ')}"))
    extent.boundary.plot(ax=ax, color="#045a8d", linewidth=1.0, zorder=8)
    legend_handles.append(Line2D([], [], color="#045a8d", linewidth=1.5,
                                 label=f"Map-derived flood extent, {year}"))
    state.boundary.plot(ax=ax, color="#1d1d1d", linewidth=1.1, zorder=9)
    add_north_scale(ax)
    fig.suptitle(f"Mapped road density and facilities in flood-map area, {year}", x=0.08, y=0.965,
                 ha="left", fontsize=16, fontweight="bold")
    fig.text(0.08, 0.935, "Background shows 1-km OSM road density; facility markers are clipped to the map-derived event footprint.",
             ha="left", fontsize=8.5, color="#444444")
    colorbar = fig.colorbar(image, ax=ax, fraction=0.046, pad=0.03, shrink=0.7)
    colorbar.set_label("km of mapped roads per km2", fontsize=8.5)
    ax.legend(handles=legend_handles, loc="lower right", fontsize=6.5, frameon=True)
    fig.text(0.08, 0.045, "Map CRS: EPSG:32643 | OSM completeness varies; mapped road density is not ground-truth coverage.", fontsize=7.3, color="#444444")
    fig.text(0.08, 0.027, "Flood position has no independent RMS accuracy; intersections are potential exposure, not confirmed damage.", fontsize=7.1, color="#555555")
    fig.subplots_adjust(left=0.06, right=0.86, top=0.90, bottom=0.10)
    path = OUT / f"road_density_facilities_flood_extent_{year}.png"
    save_figure(fig, path)
    results.append({"map": path.relative_to(ROOT).as_posix(), "source": f"{road_density_rel};{facilities_path.relative_to(ROOT).as_posix()};{extent_path.relative_to(ROOT).as_posix()}",
                    "crs": MAP_CRS, "title": f"Mapped road density and facilities in flood-map area, {year}"})
    return results


def main() -> None:
    state, districts = load_admin()
    manifest = []
    manifest.append(single_raster_map(state, districts, "elevation_provisional.png", "Provisional elevation grid",
        "N08E076–N12E075 source tiles | product identity and vertical units unverified",
        "data/processed/terrain_layers/dem_kerala.tif", cmap="terrain", label="Source raster value (unit unverified)", resolution_m=2000))
    manifest.append(landcover_map(state, districts))
    manifest.append(single_raster_map(state, districts, "population_count_2024.png", "Estimated population distribution, 2024",
        "WorldPop R2024A v1 | estimated people per source cell, visualized as log1p counts",
        "data/processed/population_layers/population_2024_kerala.tif", cmap="magma",
        label="log1p modeled persons per approximately 2-km display cell", log1p=True,
        resolution_m=2000, resampling_method=Resampling.sum))
    manifest.append(single_raster_map(state, districts, "road_density_osm.png", "Mapped road density",
        "OpenStreetMap contributors | mapped road length per square kilometre | 1 km UTM grid",
        "data/processed/infrastructure_layers/road_density_kerala_1km.tif", cmap="inferno", label="km of mapped roads / km²", resolution_m=1000))
    manifest.append(single_raster_map(state, districts, "rainfall_2024_annual.png", "CHIRPS annual rainfall, 2024",
        "CHIRPS v3 annual total | single-year total is not climatology",
        "data/processed/rainfall_layers/rainfall_2024_annual_kerala.tif", cmap="GnBu", label="mm per year", resolution_m=5000))
    manifest.append(single_raster_map(state, districts, "rainfall_2025_annual.png", "CHIRPS annual rainfall, 2025",
        "CHIRPS v3 annual total | single-year total is not climatology",
        "data/processed/rainfall_layers/rainfall_2025_annual_kerala.tif", cmap="GnBu", label="mm per year", resolution_m=5000))

    roads = ROOT / "data/processed/infrastructure_layers/roads_kerala.gpkg"
    if roads.exists():
        major = pyogrio.read_dataframe(roads, layer="roads", columns=["highway"],
            where="highway IN ('motorway','motorway_link','trunk','trunk_link','primary','primary_link','secondary','secondary_link')",
            use_arrow=True)
        if not major.empty:
            major = major.to_crs(MAP_CRS).simplify(100, preserve_topology=True)
            fig, ax = plt.subplots(figsize=(8.8, 9.5), dpi=220)
            add_base(ax, state, districts)
            major.plot(ax=ax, color="#be2a2a", linewidth=0.35, zorder=4, label="Mapped major roads")
            state.boundary.plot(ax=ax, color="#1d1d1d", linewidth=1.1, zorder=8)
            add_north_scale(ax)
            fig.suptitle("Mapped major road network", x=0.08, y=0.965, ha="left", fontsize=17, fontweight="bold")
            fig.text(0.08, 0.935, f"OpenStreetMap contributors | {len(major):,} tagged major-road features", fontsize=9, color="#444444")
            ax.legend(loc="lower right", fontsize=7)
            fig.text(0.08, 0.045, "Map CRS: EPSG:32643    •    Source: OpenStreetMap contributors (ODbL).", fontsize=7.5, color="#444444")
            fig.text(0.08, 0.027, "OSM completeness varies; distance and density are not travel-time measures.", fontsize=7.5, color="#555555")
            fig.subplots_adjust(left=0.06, right=0.95, top=0.90, bottom=0.10)
            OUT.mkdir(parents=True, exist_ok=True)
            path = OUT / "major_road_network_osm.png"
            save_figure(fig, path)
            manifest.append({"map": path.relative_to(ROOT).as_posix(), "source": "roads_kerala.gpkg:roads", "crs": MAP_CRS, "title": "Mapped major road network"})

    buildings = ROOT / "data/processed/infrastructure_layers/building_coverage_kerala_1km.tif"
    if buildings.exists():
        manifest.append(single_raster_map(state, districts, "building_coverage_osm.png", "Mapped building footprint coverage",
            "OpenStreetMap contributors | 1-km grid coverage from tagged footprint polygons",
            "data/processed/infrastructure_layers/building_coverage_kerala_1km.tif", cmap="cividis",
            label="Percent mapped footprint area per grid cell", vmin=0, vmax=25, resolution_m=2000))
    facilities = ROOT / "data/processed/infrastructure_layers/critical_infrastructure_kerala.gpkg"
    if facilities.exists():
        available = {str(item[0]) for item in pyogrio.list_layers(facilities)}
        layers = [(facilities.relative_to(ROOT).as_posix(), name,
                   {"color":color,"markersize":13,"alpha":0.9,"label":label,"zorder":7})
                  for name,color,label in [("hospitals","#b2182b","Hospitals"),("schools","#2166ac","Schools"),
                                           ("public_facilities","#762a83","Public/emergency facilities")]
                  if name in available]
        if layers:
            manifest.append(vector_map(state, districts, "critical_infrastructure_osm.png", "Mapped critical infrastructure",
                "OSM categories use explicit hospital, school and public/emergency tags", layers))

    for year in (2018, 2019):
        path = ROOT / f"data/processed/flood_layers/flood_extent_{year}_kerala.gpkg"
        if path.exists():
            manifest.append(vector_map(state, districts, f"flood_extent_{year}_reference.png", f"Flood inundation map reference, {year}",
                "KSEOC / Kerala SDMA map; NRSC source stated in legend; no independent RMS accuracy supplied",
                [(path.relative_to(ROOT).as_posix(), f"flood_extent_{year}", {"color":"#2b83ba","alpha":0.45,"edgecolor":"#045a8d","linewidth":0.5,"label":f"Map-derived inundation {year}"})]))
    for year in (2018, 2019):
        path = ROOT / f"data/processed/landslide_layers/landslide_inventory_{year}_kerala.gpkg"
        if path.exists():
            manifest.append(vector_map(state, districts, f"landslide_locations_{year}_reference.png", f"Landslide locations shown on map, {year}",
                "GSI / KSEOC map | approximate GeoPDF marker centers; not surveyed coordinates",
                [(path.relative_to(ROOT).as_posix(), f"landslide_locations_{year}", {"color":"#762a83","markersize":14,"alpha":0.9,"label":"Approximate map marker"})]))
    for year in (2018, 2019):
        manifest.extend(flood_exposure_maps(state, districts, year))

    audit_path = ROOT / "outputs/audit/map_manifest.json"
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text(json.dumps({"generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                      "cartographic_crs": MAP_CRS, "maps": manifest,
                                      "not_generated": ["slope and derivatives: DEM provenance/units unresolved",
                                                        "hydrology and flow indicators: no verified river/catchment source",
                                                        "drought spatial maps: source files have no Kerala-specific georeferenced observations"]},
                                     indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Created {len(manifest)} overview maps in {OUT.relative_to(ROOT)}")
    print(f"Map catalogue: {audit_path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
