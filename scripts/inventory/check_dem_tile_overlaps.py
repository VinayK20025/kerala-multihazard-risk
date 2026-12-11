#!/usr/bin/env python3
"""Check DEM tile identity, shared raster cells and the legacy folder contents."""
from __future__ import annotations

import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import re

import numpy as np
import rasterio

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
AUDIT = ROOT / "outputs" / "audit"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> None:
    paths = sorted(path for path in RAW.glob("N[0-9][0-9]E[0-9][0-9][0-9].tif") if path.is_file())
    records = []
    hashes: dict[str, list[str]] = {}
    with rasterio.Env():
        for path in paths:
            with rasterio.open(path) as src:
                checksum = sha256(path)
                hashes.setdefault(checksum, []).append(path.name)
                records.append({
                    "file_name": path.name, "sha256": checksum,
                    "width": src.width, "height": src.height, "dtype": src.dtypes[0],
                    "crs": src.crs.to_string() if src.crs else None,
                    "resolution_x": src.res[0], "resolution_y": src.res[1],
                    "nodata": src.nodata, "bounds": list(src.bounds),
                    "tags": src.tags(),
                })
    exact_duplicate_groups = [group for group in hashes.values() if len(group) > 1]
    pairs = []
    for i, a in enumerate(paths):
        with rasterio.open(a) as left:
            for b in paths[i + 1:]:
                with rasterio.open(b) as right:
                    if left.crs != right.crs or not np.allclose(left.res, right.res, rtol=0, atol=1e-12):
                        continue
                    minx = max(left.bounds.left, right.bounds.left)
                    maxx = min(left.bounds.right, right.bounds.right)
                    miny = max(left.bounds.bottom, right.bounds.bottom)
                    maxy = min(left.bounds.top, right.bounds.top)
                    if minx >= maxx or miny >= maxy:
                        continue
                    # Restrict the comparison to cells whose centers lie in the
                    # shared footprint; adjacent edge pixels are often duplicated.
                    dx, dy = left.res[0], abs(left.res[1])
                    first_col = max(0, int(np.ceil(max((minx-left.transform.c)/dx,
                                                       (minx-right.transform.c)/dx) - 0.5)))
                    last_col = min(left.width, int(np.floor(min((maxx-left.transform.c)/dx,
                                                               (maxx-right.transform.c)/dx) - 0.5)) + 1)
                    first_row = max(0, int(np.ceil(max((left.transform.f-maxy)/dy,
                                                       (right.transform.f-maxy)/dy) - 0.5)))
                    last_row = min(left.height, int(np.floor(min((left.transform.f-miny)/dy,
                                                                 (right.transform.f-miny)/dy) - 0.5)) + 1)
                    width, height = max(0, last_col-first_col), max(0, last_row-first_row)
                    equal = None
                    shared_pixels = 0
                    alignment_matches = np.allclose(
                        [left.transform.c % dx, left.transform.f % dy],
                        [right.transform.c % dx, right.transform.f % dy], atol=1e-8)
                    if width and height and alignment_matches:
                        # The common pixel coordinates are calculated separately
                        # for each tile; row/column index offsets can differ.
                        lcol = int(round((minx + dx/2 - left.transform.c) / dx))
                        rcol = int(round((minx + dx/2 - right.transform.c) / dx))
                        lrow = int(round((left.transform.f - (maxy - dy/2)) / dy))
                        rrow = int(round((right.transform.f - (maxy - dy/2)) / dy))
                        common_width = min(width, left.width-lcol, right.width-rcol)
                        common_height = min(height, left.height-lrow, right.height-rrow)
                        if common_width > 0 and common_height > 0:
                            x = left.read(1, window=((lrow, lrow+common_height), (lcol, lcol+common_width)))
                            y = right.read(1, window=((rrow, rrow+common_height), (rcol, rcol+common_width)))
                            shared_pixels = int(x.size)
                            equal = bool(np.array_equal(x, y))
                    pairs.append({"tile_a": a.name, "tile_b": b.name,
                                  "shared_footprint": [minx, miny, maxx, maxy],
                                  "shared_pixels_compared": shared_pixels,
                                  "shared_pixel_values_identical": equal,
                                  "grid_alignment_matches": bool(alignment_matches)})

    legacy = RAW / "SRTMGL1_11tiles"
    legacy_files = [path.relative_to(ROOT).as_posix() for path in legacy.rglob("*") if path.is_file()] if legacy.exists() else []
    AUDIT.mkdir(parents=True, exist_ok=True)
    with (AUDIT / "dem_tile_inventory.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        fields = ["file_name", "sha256", "width", "height", "dtype", "crs", "resolution_x", "resolution_y", "nodata", "bounds", "tags"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in records:
            writer.writerow({**row, "bounds": json.dumps(row["bounds"]), "tags": json.dumps(row["tags"], ensure_ascii=False)})
    with (AUDIT / "dem_tile_overlap.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        fields = ["tile_a", "tile_b", "shared_footprint", "shared_pixels_compared", "shared_pixel_values_identical", "grid_alignment_matches"]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in pairs:
            writer.writerow({**row, "shared_footprint": json.dumps(row["shared_footprint"])})
    report = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tile_count": len(records), "exact_duplicate_hash_groups": exact_duplicate_groups,
        "pairwise_shared_footprints": pairs, "legacy_srtm_folder_files": legacy_files,
        "source_product_identified": False,
        "notes": [
            "Matching file hashes test exact byte-for-byte duplicates; pairwise checks compare pixels whose centers fall within shared tile footprints.",
            "No embedded product metadata proves SRTM identity, even when tile names follow a geographic convention.",
        ],
    }
    (AUDIT / "dem_tile_overlap_report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"DEM tiles inspected: {len(records)}; exact duplicate groups: {len(exact_duplicate_groups)}; overlap pairs: {len(pairs)}")
    print(f"Report: outputs/audit/dem_tile_overlap_report.json")


if __name__ == "__main__":
    main()
