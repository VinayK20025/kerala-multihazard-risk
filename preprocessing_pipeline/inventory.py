from __future__ import annotations

import hashlib
import json
import mimetypes
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .common import relpath, write_frame, write_json


FORMAT_BY_EXT = {
    ".tif": "GeoTIFF raster", ".tiff": "GeoTIFF raster", ".bil": "BIL raster",
    ".hdr": "raster header sidecar", ".geojson": "GeoJSON vector", ".shp": "ESRI Shapefile",
    ".dbf": "shapefile attribute sidecar", ".shx": "shapefile index sidecar",
    ".prj": "projection sidecar", ".cpg": "encoding sidecar", ".sbn": "spatial index sidecar",
    ".sbx": "spatial index sidecar", ".mif": "MapInfo vector", ".mid": "MapInfo attributes",
    ".pmtiles": "PMTiles archive", ".pbf": "OSM PBF", ".csv": "CSV table", ".xlsx": "Excel workbook",
    ".nc": "NetCDF", ".zip": "ZIP archive", ".pdf": "PDF document", ".txt": "text document/table",
    ".json": "JSON metadata", ".xml": "XML metadata", ".mdb": "Microsoft Access database",
    ".md": "Markdown documentation", ".bib": "BibTeX bibliography", ".parquet": "Parquet table",
}
SIDECAR_EXTENSIONS = {".shp", ".dbf", ".shx", ".prj", ".cpg", ".sbn", ".sbx", ".xml", ".mif", ".mid", ".bil", ".hdr", ".stx"}


def sha256_file(path: Path, chunk_size: int = 4 * 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def detect_format(path: Path) -> tuple[str, str]:
    ext = path.suffix.lower()
    try:
        with path.open("rb") as stream:
            magic = stream.read(16)
    except OSError:
        return FORMAT_BY_EXT.get(ext, "unknown"), "unreadable"
    if magic.startswith(b"PK\x03\x04"):
        return "ZIP archive", "zip_magic"
    if magic.startswith(b"%PDF-"):
        return "PDF document", "pdf_magic"
    if magic[:4] == b"CDF\x01" or magic[:4] == b"CDF\x02" or magic.startswith(b"\x89HDF\r\n\x1a\n"):
        return "NetCDF/HDF dataset", "netcdf_or_hdf_magic"
    if magic[4:8] == b"ftyp":
        return "PMTiles or tiled archive", "container_magic"
    if ext in {".tif", ".tiff"}:
        if magic[:4] in (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"):
            return "GeoTIFF or TIFF raster", "tiff_magic"
        return "TIFF extension; signature not confirmed", "extension_only"
    if ext in {".json", ".geojson"}:
        return FORMAT_BY_EXT.get(ext, "JSON"), "text_signature"
    return FORMAT_BY_EXT.get(ext, mimetypes.guess_type(path.name)[0] or "unknown"), "extension_or_mime"


def _normalised_stem(stem: str) -> str:
    value = re.sub(r"\s*\(\d+\)$", "", stem.strip(), flags=re.I)
    value = re.sub(r"[-_](?:19|20)\d{2}(?:[-_]\d{2,8})*$", "", value, flags=re.I)
    value = re.sub(r"[-_]\d{8}[-_]\d{8}$", "", value, flags=re.I)
    value = re.sub(r"[-_]\d{10,}[-_]\d{10,}$", "", value, flags=re.I)
    value = re.sub(r"[-_]N\d{2}E\d{3}$", "", value, flags=re.I)
    value = re.sub(r"[-_]lat\d+p\d+_lon\d+p\d+$", "", value, flags=re.I)
    return value.casefold()


def scan_raw(raw_root: Path, metadata_dir: Path, logger) -> tuple[pd.DataFrame, pd.DataFrame]:
    raw_root = raw_root.resolve()
    paths = sorted((p for p in raw_root.rglob("*") if p.is_file()), key=lambda p: p.as_posix().casefold())
    logger.info("Inventory scan: %d files under %s", len(paths), raw_root)
    records: list[dict] = []
    group_members: dict[str, list[str]] = defaultdict(list)
    raw_checksums: dict[str, str] = {}
    for index, path in enumerate(paths, start=1):
        relative = relpath(path, raw_root)
        try:
            checksum = sha256_file(path)
            read_status = "readable"
            error = ""
        except OSError as exc:
            checksum = ""
            read_status = "corrupt_or_unreadable"
            error = str(exc)
        fmt, signature = detect_format(path)
        ext = path.suffix.lower() or "[no extension]"
        stem = path.stem
        norm_stem = _normalised_stem(stem)
        parent = path.parent.relative_to(raw_root).as_posix()
        grouping_method = "filename_series_heuristic" if norm_stem != stem.casefold() else "single_file"
        if ext in SIDECAR_EXTENSIONS:
            grouping_method = "same_directory_and_stem"
        group_key = f"{parent.casefold()}::{norm_stem}"
        dataset_id = "ds_" + hashlib.sha256(group_key.encode("utf-8")).hexdigest()[:16]
        file_id = "file_" + hashlib.sha256((relative.casefold() + "\0" + checksum).encode("utf-8")).hexdigest()[:20]
        try:
            stat = path.stat()
            modified = datetime.fromtimestamp(stat.st_mtime, timezone.utc).isoformat(timespec="seconds")
            size = stat.st_size
        except OSError:
            modified, size = "", -1
        record = {
            "file_id": file_id, "relative_path": relative, "filename": path.name,
            "extension": ext, "detected_format": fmt, "format_detection_method": signature,
            "file_size_bytes": size, "modified_time_utc": modified, "sha256": checksum,
            "parent_directory": parent or ".", "dataset_id": dataset_id,
            "grouping_method": grouping_method, "archive_membership": "[]",
            "supporting_file_relationship": "[]", "readability_status": read_status,
            "processing_status": "not_assessed", "processing_error": error,
        }
        records.append(record)
        group_members[dataset_id].append(relative)
        if checksum:
            raw_checksums[relative] = checksum
        if index % 50 == 0:
            logger.info("Hashed %d/%d raw files", index, len(paths))
    frame = pd.DataFrame(records)

    # Link known sidecar families. Similar year/tile names are grouped heuristically above;
    # sidecar relationships are explicit only when a base file with the same stem exists.
    path_map = {r["relative_path"].casefold(): r for r in records}
    sidecar_map: dict[str, list[str]] = defaultdict(list)
    for record in records:
        if record["extension"] in SIDECAR_EXTENSIONS:
            base = str(Path(record["relative_path"]).with_suffix(""))
            candidates = [base + ext for ext in (".shp", ".mif", ".bil")]
            for candidate in candidates:
                if candidate.casefold() in path_map and path_map[candidate.casefold()]["file_id"] != record["file_id"]:
                    sidecar_map[record["relative_path"]].append(candidate)
    if sidecar_map:
        frame["supporting_file_relationship"] = frame["relative_path"].map(
            lambda x: json.dumps(sidecar_map.get(x, []), ensure_ascii=False)
        )

    duplicate_groups: dict[str, str] = {}
    for checksum, count in frame[frame["sha256"] != ""].groupby("sha256").size().items():
        if count > 1:
            duplicate_groups[checksum] = "dup_" + checksum[:16]
    frame["exact_duplicate_group_id"] = frame["sha256"].map(duplicate_groups).astype("string").fillna("")
    memberships = defaultdict(list)
    for record in records:
        memberships[record["filename"].casefold()].append(record["relative_path"])

    registry_records = []
    for dataset_id, group in frame.groupby("dataset_id", sort=True):
        files = group["relative_path"].tolist()
        registry_records.append({
            "dataset_id": dataset_id,
            "dataset_name_candidate": _normalised_stem(Path(files[0]).stem),
            "logical_dataset_grouping": group["grouping_method"].iloc[0],
            "physical_file_count": len(files),
            "file_paths": json.dumps(files, ensure_ascii=False),
            "formats": json.dumps(sorted(set(group["detected_format"])), ensure_ascii=False),
            "total_size_bytes": int(group["file_size_bytes"].clip(lower=0).sum()),
            "exact_duplicate_present": bool((group["exact_duplicate_group_id"] != "").any()),
            "provenance_status": "unknown",
            "scientific_role": "requires_manual_review",
            "disposition": "requires_manual_review",
            "disposition_reason": "Automated inventory only; scientific identity and usability require evidence review.",
        })
    registry = pd.DataFrame(registry_records)
    inventory_dir = metadata_dir
    write_frame(frame, inventory_dir / "MASTER_FILE_INVENTORY.csv", inventory_dir / "MASTER_FILE_INVENTORY.parquet")
    write_frame(registry, inventory_dir / "LOGICAL_DATASET_REGISTRY.csv")
    duplicate_rows = []
    for checksum, group in frame[frame["sha256"].isin(duplicate_groups)].groupby("sha256", sort=True):
        paths_in_group = sorted(group["relative_path"].tolist())
        duplicate_rows.append({
            "duplicate_group_id": duplicate_groups[checksum], "duplicate_type": "exact_sha256",
            "sha256": checksum, "file_count": len(paths_in_group),
            "file_paths": json.dumps(paths_in_group, ensure_ascii=False),
            "recommended_canonical_candidate": paths_in_group[0],
            "recommendation_status": "review_only_no_deletion",
        })
    write_frame(pd.DataFrame(duplicate_rows, columns=[
        "duplicate_group_id", "duplicate_type", "sha256", "file_count", "file_paths",
        "recommended_canonical_candidate", "recommendation_status",
    ]), inventory_dir / "DUPLICATE_DATASET_REPORT.csv")
    write_json({"inventory_created_utc": datetime.now(timezone.utc).isoformat(),
                "raw_root": str(raw_root), "file_count": len(frame),
                "total_size_bytes": int(frame["file_size_bytes"].clip(lower=0).sum()),
                "sha256_success_count": int((frame["sha256"] != "").sum()),
                "sha256_error_count": int((frame["sha256"] == "").sum()),
                "dataset_grouping_note": "Same-stem sidecars and conservative filename-series patterns are grouped; all other source identity remains unverified."},
               inventory_dir / "inventory_run_summary.json")
    return frame, registry
