#!/usr/bin/env python3
"""Download starter datasets for the Kerala multi-hazard project.

Usage:
  pip install requests
  python scripts/download_kerala_datasets.py --out data/raw
  python scripts/download_kerala_datasets.py --list
  python scripts/download_kerala_datasets.py --only ibtracs,chirps
  FIRMS_MAP_KEY=... python scripts/download_kerala_datasets.py --only firms

Direct downloads are attempted where practical. Sources requiring account access,
manual tile selection, or permission are recorded in the manifest, not faked.
This script downloads source data; it does not create hazard labels or model-ready
5-km rasters. Verify source versions, CRS, temporal coverage and licences.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import time
from pathlib import Path

import requests

# Approximate Kerala bounding box in WGS84: west, south, east, north.
# Replace with the study boundary for final clipping and area calculations.
KERALA_BBOX = (74.85, 8.15, 77.45, 12.85)
TIMEOUT = (30, 180)
CHUNK_SIZE = 1024 * 1024

SOURCES = {
    "ibtracs": {
        "title": "NOAA IBTrACS v4r01 global best-track CSV",
        "url": "https://www.ncei.noaa.gov/data/international-best-track-archive/documents/ibtracs.ALL.list.v04r01.csv",
        "path": "cyclone/ibtracs_all_v04r01.csv",
        "method": "direct",
        "role": "cyclone_event_tracks",
        "access": "Direct download. Filter North Indian Ocean tracks and document selection.",
        "licence": "Check NOAA terms and cite IBTrACS documentation.",
    },
    "chirps": {
        "title": "CHIRPS v3 precipitation archive index",
        "url": "https://data.chc.ucsb.edu/products/CHIRPS-3.0/",
        "path": "climate/chirps_v3_directory.html",
        "method": "index",
        "role": "precipitation_predictor",
        "access": "Only the archive index is saved. Select required daily/monthly files and years; avoid downloading the entire global archive.",
        "licence": "Check CHC/CHIRPS terms and cite the exact version.",
    },
    "firms": {
        "title": "NASA FIRMS VIIRS active-fire detections",
        "url": "https://firms.modaps.eosdis.nasa.gov/",
        "path": "wildfire/firms_viirs_kerala_last10days.csv",
        "method": "firms",
        "role": "wildfire_active_fire",
        "access": "Requires NASA FIRMS MAP_KEY. Active-fire detections are not burned-area polygons.",
        "licence": "Follow NASA FIRMS attribution and data-use guidance.",
    },
    "era5": {
        "title": "Copernicus ERA5-Land hourly reanalysis",
        "url": "https://cds.climate.copernicus.eu/datasets/reanalysis-era5-land",
        "path": "",
        "method": "template",
        "role": "climate_predictor",
        "access": "Requires CDS account/API credentials and a selected variable/date/area request.",
        "licence": "Check Copernicus dataset licence and cite ERA5-Land.",
    },
    "srtm": {
        "title": "USGS SRTM 1 Arc-Second Global DEM",
        "url": "https://earthexplorer.usgs.gov/",
        "path": "",
        "method": "manual",
        "role": "terrain_predictor",
        "access": "Select Kerala-intersecting tiles in USGS EarthExplorer or an approved cloud catalogue.",
        "licence": "Check USGS product metadata and terms.",
    },
    "soilgrids": {
        "title": "ISRIC SoilGrids",
        "url": "https://soilgrids.org/",
        "path": "",
        "method": "manual",
        "role": "soil_predictor",
        "access": "Use current official WCS/WebDAV or download interface; service availability can change.",
        "licence": "CC BY 4.0; retain attribution and product metadata.",
    },
    "worldcover": {
        "title": "ESA WorldCover 2021",
        "url": "https://esa-worldcover.org/en/data-access",
        "path": "",
        "method": "manual",
        "role": "landcover_predictor",
        "access": "Download only Kerala-intersecting tiles from the official data access page.",
        "licence": "Check release-specific terms and cite ESA WorldCover.",
    },
    "hydrosheds": {
        "title": "HydroSHEDS hydrography",
        "url": "https://www.hydrosheds.org/products/hydrosheds",
        "path": "",
        "method": "manual",
        "role": "hydrology_predictor",
        "access": "Choose relevant resolution and river/catchment product from the official portal.",
        "licence": "Check HydroSHEDS terms and attribution.",
    },
    "nrsc_flood": {
        "title": "NRSC/Bhuvan flood hazard products",
        "url": "https://bhuvan-app1.nrsc.gov.in/disaster/usrtasks/flood_hz/flood_hz.php",
        "path": "",
        "method": "manual",
        "role": "flood_event_inventory",
        "access": "Obtain Kerala GIS layers and metadata. A web map/PDF is not automatically a GIS event inventory.",
        "licence": "Confirm NRSC access and redistribution conditions.",
    },
    "ksdma": {
        "title": "Kerala SDMA event-specific maps",
        "url": "https://sdma.kerala.gov.in/event-specific-maps/",
        "path": "",
        "method": "manual",
        "role": "event_inventory_reference",
        "access": "Event map PDFs are reference material; georeferencing/vectorisation needs documented methods and uncertainty.",
        "licence": "Confirm source and reuse conditions for each map.",
    },
    "nrsc_landslide": {
        "title": "NRSC/ISRO Landslide Atlas",
        "url": "https://www.nrsc.gov.in/nrscnew/resources_atlas_landslide.php",
        "path": "",
        "method": "manual",
        "role": "landslide_event_inventory",
        "access": "Request underlying GIS records where available; atlas pages alone are not a complete point/polygon inventory.",
        "licence": "Confirm NRSC access and redistribution conditions.",
    },
    "drought_monitor": {
        "title": "India Drought Monitor downloads",
        "url": "https://indiadroughtmonitor.in/data-download.html",
        "path": "",
        "method": "manual",
        "role": "drought_indicator",
        "access": "Select weekly grids and record product version and observation dates.",
        "licence": "Portal indicates CC BY 4.0 unless otherwise specified; verify per product.",
    },
    "nccr": {
        "title": "NCCR shoreline-change products",
        "url": "https://www.nccr.gov.in/",
        "path": "",
        "method": "permission",
        "role": "coastal_erosion_inventory",
        "access": "Some detailed products may be restricted. Obtain written permission before use or redistribution.",
        "licence": "Confirm permission and reuse conditions with NCCR.",
    },
}


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(url: str, destination: Path, overwrite: bool = False) -> tuple[str, str]:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and destination.stat().st_size and not overwrite:
        return "already_present", f"Kept existing file ({destination.stat().st_size} bytes)."
    temporary = destination.with_suffix(destination.suffix + ".part")
    try:
        with requests.get(
            url, stream=True, timeout=TIMEOUT,
            headers={"User-Agent": "Kerala-MultiHazard-Research/1.0"},
        ) as response:
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "").lower()
            if "text/html" in content_type and destination.suffix.lower() not in {".html", ".htm"}:
                return "manual_review", f"Server returned HTML, not a data file ({content_type})."
            with temporary.open("wb") as stream:
                for chunk in response.iter_content(CHUNK_SIZE):
                    if chunk:
                        stream.write(chunk)
        if not temporary.exists() or temporary.stat().st_size == 0:
            temporary.unlink(missing_ok=True)
            return "failed", "Empty response."
        temporary.replace(destination)
        return "downloaded", f"{destination.stat().st_size} bytes; sha256={file_sha256(destination)}"
    except Exception as exc:
        temporary.unlink(missing_ok=True)
        return "failed", str(exc)


def download_firms(outdir: Path) -> tuple[str, str, str]:
    key = os.getenv("FIRMS_MAP_KEY")
    if not key:
        return "needs_api_key", "Set FIRMS_MAP_KEY to your NASA FIRMS MAP_KEY.", ""
    west, south, east, north = KERALA_BBOX
    url = (
        f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{key}/"
        f"VIIRS_SNPP_NRT/{west},{south},{east},{north}/10"
    )
    destination = outdir / SOURCES["firms"]["path"]
    status, details = download(url, destination, overwrite=True)
    return status, details, str(destination)


def write_era5_template(outdir: Path) -> Path:
    destination = outdir / "_manual_requests" / "era5_land_request.py"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        '''# Configure CDS API credentials first: https://cds.climate.copernicus.eu/how-to-api
# Install: pip install cdsapi
# Verify current variable names and request schema in the CDS dataset form.

import cdsapi

client = cdsapi.Client()
client.retrieve(
    "reanalysis-era5-land",
    {
        "variable": [
            "2m_temperature",
            "total_precipitation",
            "volumetric_soil_water_layer_1",
            "runoff",
        ],
        "year": [str(y) for y in range(2018, 2025)],
        "month": [f"{m:02d}" for m in range(1, 13)],
        "day": [f"{d:02d}" for d in range(1, 32)],
        "time": ["00:00", "06:00", "12:00", "18:00"],
        "area": [12.85, 74.85, 8.15, 77.45],  # North, West, South, East
        "data_format": "netcdf",
        "download_format": "unarchived",
    },
    "era5_land_kerala.nc",
)
''',
        encoding="utf-8",
    )
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description="Kerala multi-hazard dataset downloader")
    parser.add_argument("--out", default="data/raw", help="Output directory (default: data/raw)")
    parser.add_argument("--only", help="Comma-separated dataset IDs, e.g. ibtracs,chirps,firms")
    parser.add_argument("--list", action="store_true", help="List datasets and access methods")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing direct downloads")
    args = parser.parse_args()

    if args.list:
        for key, source in SOURCES.items():
            print(f"{key:18} {source['method']:12} {source['title']}")
        return

    outdir = Path(args.out).expanduser().resolve()
    outdir.mkdir(parents=True, exist_ok=True)
    selected = [item.strip() for item in args.only.split(",")] if args.only else list(SOURCES)
    unknown = sorted(set(selected) - set(SOURCES))
    if unknown:
        parser.error("Unknown dataset IDs: " + ", ".join(unknown))

    rows = []
    for key in selected:
        source = SOURCES[key]
        status, details, location = "manual_action_required", source["access"], source["url"]
        if source["method"] == "direct":
            destination = outdir / source["path"]
            status, details = download(source["url"], destination, args.overwrite)
            location = str(destination)
        elif source["method"] == "index":
            destination = outdir / source["path"]
            status, details = download(source["url"], destination, args.overwrite)
            location = str(destination)
        elif source["method"] == "firms":
            status, details, location = download_firms(outdir)
        elif source["method"] == "template":
            template = write_era5_template(outdir)
            details += f" Request template written to {template}"

        print(f"[{key}] {status}: {details}")
        rows.append({
            "dataset_id": key,
            "title": source["title"],
            "role": source["role"],
            "status": status,
            "local_path_or_url": location,
            "details": details,
            "licence_access_notes": source["licence"],
            "downloaded_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        })

    manifest = outdir / "download_manifest.csv"
    with manifest.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nManifest written to: {manifest}")
    print("Inspect source metadata, dates, CRS and licences before analysis.")


if __name__ == "__main__":
    main()
