#!/usr/bin/env python3
"""Download and validate Kerala state and district boundaries from geoBoundaries.

Run from the repository root or any working directory:
    python scripts/preprocessing/prepare_boundaries.py

Original source GeoJSON and API metadata are retained under data/raw/boundaries.
Clipped, analysis-ready study boundary outputs go to data/processed/base_layers.
"""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import requests
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[2]
RAW_OUT = ROOT / "data" / "raw" / "boundaries"
PROCESSED_OUT = ROOT / "data" / "processed" / "base_layers"
API = "https://www.geoboundaries.org/api/current/gbOpen/IND/{level}/"
LOGGER = logging.getLogger("prepare_boundaries")
TIMEOUT = (30, 180)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_json(url: str) -> dict[str, Any]:
    response = requests.get(url, timeout=TIMEOUT, headers={"User-Agent": "Kerala-MHRA/1.0"})
    response.raise_for_status()
    return response.json()


def fetch_boundary(level: str) -> tuple[Path, dict[str, Any]]:
    metadata = fetch_json(API.format(level=level))
    if metadata.get("boundaryISO") != "IND" or metadata.get("boundaryType") != level:
        raise ValueError(f"Unexpected geoBoundaries API response for India {level}.")
    boundary_id = str(metadata.get("boundaryID", "unknown"))
    source_path = RAW_OUT / f"geoBoundaries_IND_{level}_{boundary_id}.geojson"
    metadata_path = RAW_OUT / f"geoBoundaries_IND_{level}_{boundary_id}_metadata.json"
    # Reuse the initial acquisition created before paths were version-stamped,
    # but only when its saved API metadata identifies the same boundary release.
    legacy_path = RAW_OUT / f"geoBoundaries_IND_{level}.geojson"
    legacy_metadata_path = RAW_OUT / f"geoBoundaries_IND_{level}_metadata.json"
    if not source_path.exists() and legacy_path.exists() and legacy_metadata_path.exists():
        old_meta = json.loads(legacy_metadata_path.read_text(encoding="utf-8"))
        if old_meta.get("boundaryID") == boundary_id:
            source_path = legacy_path
            metadata_path = legacy_metadata_path
    if not source_path.exists() or source_path.stat().st_size == 0:
        response = requests.get(metadata["gjDownloadURL"], timeout=TIMEOUT, stream=True,
                                headers={"User-Agent": "Kerala-MHRA/1.0"})
        response.raise_for_status()
        temporary = source_path.with_suffix(source_path.suffix + ".part")
        with temporary.open("wb") as stream:
            for chunk in response.iter_content(1024 * 1024):
                if chunk:
                    stream.write(chunk)
        if temporary.stat().st_size == 0:
            temporary.unlink(missing_ok=True)
            raise IOError(f"Empty boundary download for {level}.")
        temporary.replace(source_path)
    metadata_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return source_path, metadata


def validate_boundary_source(path: Path, level: str) -> gpd.GeoDataFrame:
    frame = gpd.read_file(path)
    if frame.empty or frame.crs is None:
        raise ValueError(f"Boundary {path.name} is empty or has no CRS.")
    if "shapeName" not in frame.columns or "shapeType" not in frame.columns:
        raise ValueError(f"Unexpected geoBoundaries schema in {path.name}: {frame.columns.tolist()}")
    if not frame.geometry.is_valid.all():
        frame["geometry"] = frame.geometry.make_valid()
    if not frame.geometry.geom_type.isin(["Polygon", "MultiPolygon"]).all():
        raise ValueError(f"Non-polygon geometry found in {path.name}.")
    if level == "ADM1" and "Kerala" not in frame.shapeName.tolist():
        raise ValueError("Kerala was not found in the ADM1 source by name.")
    return frame


def prepare() -> dict[str, Any]:
    RAW_OUT.mkdir(parents=True, exist_ok=True)
    PROCESSED_OUT.mkdir(parents=True, exist_ok=True)
    source_files: dict[str, Path] = {}
    source_meta: dict[str, dict[str, Any]] = {}
    for level in ("ADM1", "ADM2"):
        path, meta = fetch_boundary(level)
        source_files[level] = path
        source_meta[level] = meta

    adm1 = validate_boundary_source(source_files["ADM1"], "ADM1")
    adm2 = validate_boundary_source(source_files["ADM2"], "ADM2")
    state_source = adm1.loc[adm1.shapeName.eq("Kerala")].copy()
    if len(state_source) != 1:
        raise ValueError(f"Expected exactly one Kerala ADM1 feature; found {len(state_source)}.")
    state_geom_wgs84 = state_source.to_crs("EPSG:4326").geometry.iloc[0]

    # ADM2 exports currently have standardized fields but no state-parent field.
    # Select districts by area overlap with the Kerala ADM1 parent, never by a
    # hand-written list of assumed district names.
    area_state = state_source.to_crs("EPSG:6933").geometry.iloc[0]
    adm2_area = adm2.to_crs("EPSG:6933")
    overlap = adm2_area.geometry.intersection(area_state).area / adm2_area.geometry.area
    district_rows = adm2.loc[overlap > 0.5].copy()
    if len(district_rows) != 14:
        candidates = adm2.loc[overlap > 0.01, "shapeName"].tolist()
        raise ValueError(f"Expected 14 Kerala districts by >50% area overlap; found {len(district_rows)}. Candidates: {candidates}")
    district_rows = district_rows.to_crs("EPSG:4326")
    district_rows["geometry"] = district_rows.geometry.intersection(state_geom_wgs84)
    district_rows = district_rows.loc[~district_rows.geometry.is_empty].copy()
    district_rows["district_name"] = district_rows.shapeName.astype(str)
    district_rows["boundary_level"] = "ADM2"
    district_rows["boundary_year"] = str(source_meta["ADM2"].get("boundaryYearRepresented", "unknown"))
    district_rows["source_id"] = district_rows.shapeID.astype(str)

    state = state_source.to_crs("EPSG:4326").copy()
    state["state_name"] = "Kerala"
    state["boundary_level"] = "ADM1"
    state["boundary_year"] = str(source_meta["ADM1"].get("boundaryYearRepresented", "unknown"))
    state["source_id"] = state.shapeID.astype(str)

    districts_equal_area = district_rows.to_crs("EPSG:6933")
    districts_equal_area["area_km2"] = districts_equal_area.geometry.area / 1_000_000
    district_union = unary_union(districts_equal_area.geometry.tolist())
    state_area = state.to_crs("EPSG:6933").geometry.iloc[0].area
    gap_overlap_area = district_union.symmetric_difference(area_state).area
    difference_fraction = gap_overlap_area / state_area

    state_path = PROCESSED_OUT / "kerala_state_boundary.gpkg"
    districts_path = PROCESSED_OUT / "kerala_district_boundaries.gpkg"
    state.to_file(state_path, layer="kerala_state", driver="GPKG")
    districts_equal_area.to_crs("EPSG:4326").to_file(districts_path, layer="kerala_districts", driver="GPKG")

    manifest = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "provider": "geoBoundaries gbOpen current API",
        "api": API.replace("{level}", "ADM1/ and ADM2/"),
        "boundaryID": {level: source_meta[level].get("boundaryID") for level in source_meta},
        "boundaryYearRepresented": {level: source_meta[level].get("boundaryYearRepresented") for level in source_meta},
        "boundarySource": {level: source_meta[level].get("boundarySource") for level in source_meta},
        "boundaryLicense": {level: source_meta[level].get("boundaryLicense") for level in source_meta},
        "sourceDataUpdateDate": {level: source_meta[level].get("sourceDataUpdateDate") for level in source_meta},
        "source_files": {
            level: {
                "path": path.relative_to(ROOT).as_posix(),
                "download_url": source_meta[level].get("gjDownloadURL"),
                "sha256": sha256(path),
            }
            for level, path in source_files.items()
        },
        "study_area": "Kerala, India",
        "state_feature_count": len(state),
        "district_feature_count": len(district_rows),
        "district_names": sorted(district_rows.district_name.tolist()),
        "source_crs": "EPSG:4326",
        "area_calculation_crs": "EPSG:6933",
        "district_union_symmetric_difference_fraction_of_state": difference_fraction,
        "outputs": [state_path.relative_to(ROOT).as_posix(), districts_path.relative_to(ROOT).as_posix()],
        "notes": [
            "geoBoundaries India ADM1 and ADM2 use different upstream sources and represented years; district geometries were intersected with the ADM1 Kerala polygon.",
            "The original India-wide GeoJSON and API metadata were retained under data/raw/boundaries.",
            "The source boundary is an administrative reference dataset; external boundaries and disputed areas remain subject to source limitations.",
        ],
    }
    manifest_path = ROOT / "outputs" / "audit" / "boundary_validation.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    LOGGER.info("District/state symmetric difference is %.4f%% of state area", difference_fraction * 100)
    print(f"State boundary: {state_path.relative_to(ROOT)}")
    print(f"Districts: {districts_path.relative_to(ROOT)} ({len(district_rows)} features)")
    print(f"Boundary audit: {manifest_path.relative_to(ROOT)}")
    return manifest


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    prepare()


if __name__ == "__main__":
    main()
