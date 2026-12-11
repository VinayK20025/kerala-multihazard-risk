"""Join the native HWSD v2 soil-unit grid to its attribute database."""
from __future__ import annotations

import csv
import json
import logging
import sqlite3
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import yaml
from pyproj import CRS
from rasterio.features import shapes
from rasterio.mask import mask
from shapely.geometry import mapping, shape

LOGGER = logging.getLogger("soil_processing")
NODATA_ID = 65535


def _extract_raster(raw_dir: Path, interim_dir: Path) -> Path:
    """Use the raw BIL grid when present, otherwise extract the companion archive to interim storage."""
    raster = interim_dir / "HWSD2.bil"
    required = {"HWSD2.bil", "HWSD2.hdr", "HWSD2.prj", "HWSD2.stx"}
    interim_dir.mkdir(parents=True, exist_ok=True)
    if all((raw_dir / name).is_file() for name in required):
        return raw_dir / "HWSD2.bil"
    zip_path = raw_dir / "HWSD2_RASTER.zip"
    if not zip_path.is_file():
        missing = sorted(name for name in required if not (raw_dir / name).is_file())
        raise FileNotFoundError(f"HWSD2 needs its BIL sidecars in data/raw or the companion archive; missing {missing} and {zip_path.name}")
    with zipfile.ZipFile(zip_path) as archive:
        present = {Path(name).name for name in archive.namelist()}
        if not required.issubset(present):
            raise ValueError(f"HWSD raster archive is missing {sorted(required - present)}")
        for name in required:
            target = interim_dir / name
            if not target.exists() or target.stat().st_size != archive.getinfo(name).file_size:
                with archive.open(name) as source, target.open("wb") as destination:
                    while chunk := source.read(8 * 1024 * 1024):
                        destination.write(chunk)
    return raster


def _load_attributes(database: Path) -> tuple[pd.DataFrame, dict[str, Any], int]:
    connection = sqlite3.connect(database)
    try:
        smu = pd.read_sql_query(
            "SELECT HWSD2_SMU_ID, SHARE, WRB4, WRB2, FAO90, TEXTURE_USDA, DRAINAGE, ROOT_DEPTH, AWC "
            "FROM HWSD2_SMU", connection)
        layers = pd.read_sql_query(
            "SELECT HWSD2_SMU_ID, SEQUENCE, SHARE, TOPDEP, BOTDEP, SAND, SILT, CLAY, "
            "ORG_CARBON, PH_WATER FROM HWSD2_LAYERS WHERE LAYER = 'D1'", connection)
        texture_domain = pd.read_sql_query("SELECT CODE, VALUE FROM D_TEXTURE_USDA", connection)
        drainage_domain = pd.read_sql_query("SELECT SYMBOL, CODE, VALUE FROM D_DRAINAGE", connection)
        depth_domain = pd.read_sql_query("SELECT * FROM D_ROOT_DEPTH", connection)
        smu_metadata = pd.read_sql_query("SELECT FIELD, UNIT, DESCRIPTION, DOMAIN FROM HWSD2_SMU_METADATA", connection)
        layer_metadata = pd.read_sql_query("SELECT FIELD, UNIT, DESCRIPTION, DOMAIN FROM HWSD2_LAYERS_METADATA", connection)
    finally:
        connection.close()

    numeric = ["SAND", "SILT", "CLAY", "ORG_CARBON", "PH_WATER"]
    for column in numeric:
        layers[column] = pd.to_numeric(layers[column], errors="coerce")
        # HWSD2 encodes missing/not-applicable soil attributes with negative
        # values (the sentinel varies, e.g. -9, -7, -1).
        layers.loc[layers[column] < 0, column] = np.nan
    layers["SHARE"] = pd.to_numeric(layers["SHARE"], errors="coerce")
    groups = layers["HWSD2_SMU_ID"]
    share = layers["SHARE"].fillna(0).clip(lower=0)
    aggregates: dict[str, Any] = {
        "D1_component_share_sum_pct": share.groupby(groups, sort=False).sum(),
        "D1_TOPDEP_cm": pd.Series(0, index=share.groupby(groups, sort=False).sum().index),
        "D1_BOTDEP_cm": pd.Series(20, index=share.groupby(groups, sort=False).sum().index),
    }
    for column in numeric:
        valid = layers[column].notna() & (share > 0)
        valid_share = share.where(valid, 0)
        weight_sum = valid_share.groupby(groups, sort=False).sum()
        numerator = (layers[column].fillna(0) * valid_share).groupby(groups, sort=False).sum()
        key = f"D1_{column.lower()}"
        aggregates[key] = numerator.div(weight_sum.where(weight_sum > 0))
        aggregates[f"D1_{column.lower()}_share_covered_pct"] = weight_sum
    weighted = pd.DataFrame(aggregates).rename_axis("HWSD2_SMU_ID").reset_index()
    attributes = smu.merge(weighted, how="left", on="HWSD2_SMU_ID", validate="one_to_one")
    attributes["HWSD2_SMU_ID"] = pd.to_numeric(attributes["HWSD2_SMU_ID"], errors="coerce").astype("Int64")

    # Domain tables document source codes. Drainage values in HWSD2_SMU use the
    # domain's text code (E, MW, P, ...), whose numeric class code is SYMBOL.
    drainage_map: dict[str, int] = {}
    for _, row in drainage_domain.iterrows():
        try:
            drainage_map[str(row["CODE"]).strip()] = int(row["SYMBOL"])
        except (TypeError, ValueError):
            continue
    attributes["DRAINAGE_CODE"] = attributes["DRAINAGE"].map(drainage_map).astype("Float64")
    attributes["TEXTURE_USDA"] = pd.to_numeric(attributes["TEXTURE_USDA"], errors="coerce")
    attributes["ROOT_DEPTH"] = pd.to_numeric(attributes["ROOT_DEPTH"], errors="coerce")
    attributes["AWC_mm_per_m"] = pd.to_numeric(attributes["AWC"], errors="coerce")
    for column in ("TEXTURE_USDA", "ROOT_DEPTH", "AWC_mm_per_m"):
        attributes.loc[attributes[column] < 0, column] = np.nan
    no_soil_attributes = (attributes["TEXTURE_USDA"].isna()
                          & attributes["D1_sand"].isna() & attributes["D1_silt"].isna()
                          & attributes["D1_clay"].isna() & attributes["D1_org_carbon"].isna()
                          & attributes["D1_ph_water"].isna())
    attributes.loc[no_soil_attributes, ["DRAINAGE_CODE", "ROOT_DEPTH", "AWC_mm_per_m"]] = np.nan
    attributes = attributes.rename(columns={"AWC": "AWC_source_record_mm_per_m"})

    domains = {
        "soil_texture_usda": texture_domain.to_dict(orient="records"),
        "soil_drainage": drainage_domain.to_dict(orient="records"),
        "soil_root_depth": depth_domain.to_dict(orient="records"),
        "smu_attribute_definitions": smu_metadata.to_dict(orient="records"),
        "layer_attribute_definitions": layer_metadata.to_dict(orient="records"),
    }
    return attributes, domains, len(layers)


def _write_raster(path: Path, values: np.ndarray, reference: rasterio.DatasetReader,
                  transform: Any,
                  nodata: int | float, dtype: str, tags: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    profile = reference.profile.copy()
    profile.update(driver="GTiff", width=values.shape[1], height=values.shape[0], count=1,
                   dtype=dtype, nodata=nodata, transform=transform,
                   compress="DEFLATE", tiled=True,
                   blockxsize=256, blockysize=256, BIGTIFF="IF_SAFER")
    with rasterio.open(path, "w", **profile) as destination:
        destination.write(values.astype(dtype, copy=False), 1)
        destination.update_tags(**tags)


def process_soil(root: Path, config_path: Path, *, overwrite: bool = False) -> dict[str, Any]:
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    raw_dir = root / config["paths"]["raw"]
    interim_dir = root / config["paths"]["interim"] / "hwsd2"
    processed = root / config["paths"]["processed"] / "soil_layers"
    audit_dir = root / config["paths"]["audit"]
    processed.mkdir(parents=True, exist_ok=True)
    audit_dir.mkdir(parents=True, exist_ok=True)
    outputs = [
        processed / "soil_mapunit_id_kerala.tif",
        processed / "soil_map_units_kerala.gpkg",
        processed / "soil_mapunit_attributes_kerala.csv",
        processed / "soil_texture_usda_kerala.tif",
        processed / "soil_drainage_kerala.tif",
        processed / "soil_root_depth_kerala.tif",
        processed / "soil_awc_kerala.tif",
        processed / "soil_d1_sand_kerala.tif",
        processed / "soil_d1_silt_kerala.tif",
        processed / "soil_d1_clay_kerala.tif",
        processed / "soil_d1_organic_carbon_kerala.tif",
        processed / "soil_d1_ph_water_kerala.tif",
    ]
    existing = [path for path in outputs if path.exists()]
    if existing and not overwrite:
        raise FileExistsError(f"Soil outputs already exist; pass --overwrite: {existing[0]}")
    for path in existing:
        path.unlink()

    state_info = config["study_area"]
    state = gpd.read_file(root / state_info["state_boundary_file"], layer=state_info["state_boundary_layer"])
    if state.crs is None or len(state) != 1:
        raise ValueError("A single valid Kerala state boundary is required for HWSD clipping.")
    geometry = state.to_crs("EPSG:4326").geometry.iloc[0]
    raster_path = _extract_raster(raw_dir, interim_dir)
    attributes, domains, d1_component_record_count = _load_attributes(
        raw_dir.parent / "interim" / "hwsd2" / "HWSD2.sqlite")
    no_soil_attributes = (attributes["TEXTURE_USDA"].isna()
                          & attributes["D1_sand"].isna() & attributes["D1_silt"].isna()
                          & attributes["D1_clay"].isna() & attributes["D1_org_carbon"].isna()
                          & attributes["D1_ph_water"].isna())

    with rasterio.open(raster_path) as source:
        if (source.crs is None or not CRS.from_user_input(source.crs).equals(CRS.from_epsg(4326), ignore_axis_order=True)
                or not np.allclose(source.res, (1 / 120, 1 / 120), rtol=0, atol=1e-10)):
            raise ValueError(f"Unexpected HWSD2 grid metadata: CRS={source.crs}, resolution={source.res}")
        cropped, transform = mask(source, [mapping(geometry)], crop=True, filled=True,
                                  nodata=NODATA_ID, all_touched=False, indexes=1)
        if cropped.ndim != 2:
            raise ValueError(f"Expected a single-band soil-unit raster; found array shape {cropped.shape}")
        cropped = cropped.astype(np.uint16, copy=False)
        valid = (cropped != NODATA_ID) & (cropped != 0)
        present_ids = np.unique(cropped[valid]).astype(np.int64)
        if present_ids.size == 0:
            raise ValueError("No HWSD map-unit cells intersect the Kerala boundary.")
        attribute_ids = set(attributes["HWSD2_SMU_ID"].dropna().astype(int))
        matched_ids = sorted(attribute_ids.intersection(present_ids.tolist()))
        unmatched_ids = sorted(set(present_ids.tolist()) - attribute_ids)

        mapunit_path = processed / "soil_mapunit_id_kerala.tif"
        _write_raster(mapunit_path, cropped, source, transform, NODATA_ID, "uint16", {
            "product": "FAO/IIASA Harmonized World Soil Database v2.0",
            "variable": "HWSD2_SMU_ID map-unit identifier",
            "native_resolution": "30 arc-seconds (0.0083333333 degrees)",
            "source_crs": "EPSG:4326",
            "nodata": str(NODATA_ID),
            "clip_rule": "pixel-center inclusion within geoBoundaries Kerala state polygon",
            "source_raster": raster_path.relative_to(root).as_posix(),
        })

        attribute_by_id = attributes.set_index("HWSD2_SMU_ID")
        numeric_specs = [
            ("TEXTURE_USDA", "soil_texture_usda_kerala.tif", -9999, "int16", "official USDA texture domain code"),
            ("DRAINAGE_CODE", "soil_drainage_kerala.tif", -9999, "int16", "official HWSD drainage domain code"),
            ("ROOT_DEPTH", "soil_root_depth_kerala.tif", -9999, "int16", "HWSD rootable-soil-depth class code"),
            ("AWC_mm_per_m", "soil_awc_kerala.tif", -9999.0, "float32", "available water capacity; mm per m"),
            ("D1_sand", "soil_d1_sand_kerala.tif", -9999.0, "float32", "D1 0-20 cm sand; percent weight"),
            ("D1_silt", "soil_d1_silt_kerala.tif", -9999.0, "float32", "D1 0-20 cm silt; percent weight"),
            ("D1_clay", "soil_d1_clay_kerala.tif", -9999.0, "float32", "D1 0-20 cm clay; percent weight"),
            ("D1_org_carbon", "soil_d1_organic_carbon_kerala.tif", -9999.0, "float32", "D1 0-20 cm organic carbon; percent weight"),
            ("D1_ph_water", "soil_d1_ph_water_kerala.tif", -9999.0, "float32", "D1 0-20 cm pH in water"),
        ]
        for field, filename, nodata, dtype, description in numeric_specs:
            fill = nodata
            data = np.full(cropped.shape, fill, dtype=np.dtype(dtype))
            lut: dict[int, float] = {}
            for smu_id in matched_ids:
                value = attribute_by_id.loc[smu_id, field]
                if pd.notna(value):
                    lut[smu_id] = float(value)
            for smu_id, value in lut.items():
                data[cropped == smu_id] = value
            _write_raster(processed / filename, data, source, transform, nodata, dtype, {
                "product": "FAO/IIASA Harmonized World Soil Database v2.0",
                "variable": field,
                "units_or_semantics": description,
                "native_resolution": "30 arc-seconds",
                "aggregation": "SMU-level attribute" if field in {"TEXTURE_USDA", "DRAINAGE_CODE", "ROOT_DEPTH", "AWC_mm_per_m"} else "D1 soil components weighted by SHARE; valid component shares renormalized per variable",
                "nodata": str(nodata),
            })

        # Polygonize only valid map-unit cells and attach the source attributes.
        polygon_rows = []
        for geom, code in shapes(cropped, mask=valid, transform=transform, connectivity=4):
            smu_id = int(code)
            if smu_id not in attribute_ids:
                continue
            polygon_rows.append({"HWSD2_SMU_ID": smu_id, "geometry": shape(geom)})
        polygons = gpd.GeoDataFrame(polygon_rows, geometry="geometry", crs="EPSG:4326")
        if not polygons.empty:
            joined = polygons.merge(attributes, on="HWSD2_SMU_ID", how="left", validate="many_to_one")
            joined["source"] = "FAO/IIASA HWSD v2.0"
            joined["polygon_basis"] = "contiguous native 30 arc-second soil-unit grid cells"
            joined.to_file(processed / "soil_map_units_kerala.gpkg", layer="soil_map_units", driver="GPKG")

    selected_attributes = attributes.loc[attributes.HWSD2_SMU_ID.isin(matched_ids)].copy()
    selected_attributes.to_csv(processed / "soil_mapunit_attributes_kerala.csv", index=False,
                                encoding="utf-8-sig", na_rep="")
    domains_path = processed / "soil_attribute_domains.json"
    domains_path.write_text(json.dumps(domains, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    report = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "product": "FAO/IIASA Harmonized World Soil Database v2.0",
        "inputs": [raster_path.relative_to(root).as_posix(), "data/interim/hwsd2/HWSD2.sqlite", "data/raw/HWSD2.mdb"],
        "database_link_key": "HWSD2_SMU_ID",
        "grid": {"crs": "EPSG:4326", "resolution_arc_seconds": 30, "nodata": NODATA_ID,
                 "clipping": "pixel-center inclusion within Kerala state polygon"},
        "database_counts": {"smu_records": int(len(attributes)), "d1_component_records": d1_component_record_count},
        "kerala_map_unit_codes": int(len(present_ids)),
        "matched_map_unit_codes": int(len(matched_ids)),
        "unmatched_map_unit_codes": unmatched_ids,
        "map_unit_codes_without_soil_property_values": sorted(
            set(attributes.loc[no_soil_attributes, "HWSD2_SMU_ID"].dropna().astype(int))
            .intersection(present_ids.tolist())),
        "valid_map_unit_pixels": int(valid.sum()),
        "polygon_features": len(polygon_rows),
        "outputs": [p.relative_to(root).as_posix() for p in outputs] + [domains_path.relative_to(root).as_posix()],
        "attribute_semantics": {
            "TEXTURE_USDA": "topsoil texture code from HWSD2_SMU, with D_TEXTURE_USDA domain",
            "DRAINAGE": "reference soil drainage class from HWSD2_SMU",
            "ROOT_DEPTH": "rootable-soil-depth class from HWSD2_SMU",
            "AWC": "available water capacity in mm/m from HWSD2_SMU",
            "AWC_source_record_mm_per_m": "raw database value preserved; use cleaned AWC_mm_per_m raster and column for analysis",
            "D1 fields": "0-20 cm layer values aggregated over component records using SHARE weights; all negative HWSD2 sentinels are treated as missing; missing component values are excluded and coverage shares recorded per field",
        },
        "limitations": [
            "HWSD2 is a generalized global soil map at approximately 1 km support, not field-scale soil observations.",
            "Polygon edges follow the raster cell grid and do not imply survey-accurate soil boundaries.",
            "Soil component attributes are share-weighted within mapping units; spatial variability within each unit is not resolved.",
        ],
    }
    report_path = audit_dir / "soil_processing_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    return report
