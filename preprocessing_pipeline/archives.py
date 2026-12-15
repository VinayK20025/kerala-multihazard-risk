from __future__ import annotations

import hashlib
import json
import stat
import zipfile
import zlib
from collections import defaultdict
from pathlib import Path, PurePosixPath, PureWindowsPath

import pandas as pd

from .common import write_frame


def _unsafe_member(name: str, info: zipfile.ZipInfo) -> list[str]:
    flags = []
    posix = PurePosixPath(name)
    windows = PureWindowsPath(name)
    if posix.is_absolute() or windows.is_absolute() or windows.drive:
        flags.append("absolute_or_drive_path")
    if ".." in posix.parts or ".." in windows.parts:
        flags.append("parent_traversal")
    mode = (info.external_attr >> 16) & 0xFFFF
    if stat.S_ISLNK(mode):
        flags.append("symbolic_link")
    if info.flag_bits & 0x1:
        flags.append("encrypted")
    return flags


def inspect_archives(raw_root: Path, metadata_dir: Path, inventory: pd.DataFrame, logger) -> pd.DataFrame:
    archives = sorted(raw_root.rglob("*.zip"), key=lambda p: p.as_posix().casefold())
    raw_hash_by_size: dict[int, set[str]] = defaultdict(set)
    for row in inventory.to_dict("records"):
        if row.get("sha256") and row.get("file_size_bytes", 0) >= 0:
            raw_hash_by_size[int(row["file_size_bytes"])].add(str(row["sha256"]))
    manifest_rows: list[dict] = []
    summary_rows: list[dict] = []
    member_hash_locations: dict[str, list[str]] = defaultdict(list)
    member_count_total = 0
    for archive_index, archive in enumerate(archives, start=1):
        archive_rel = archive.relative_to(raw_root).as_posix()
        logger.info("Inspecting archive %d/%d: %s", archive_index, len(archives), archive_rel)
        try:
            with zipfile.ZipFile(archive) as zf:
                infos = zf.infolist()
                total_size = sum(i.file_size for i in infos if not i.is_dir())
                unsafe_count = 0
                encrypted_count = 0
                crc_failures = []
                archive_hashes = []
                for member_index, info in enumerate(infos, start=1):
                    member_count_total += 1
                    flags = _unsafe_member(info.filename, info)
                    unsafe_count += int(any(flag in flags for flag in ("absolute_or_drive_path", "parent_traversal", "symbolic_link")))
                    encrypted_count += int("encrypted" in flags)
                    digest = ""
                    integrity = "directory" if info.is_dir() else "not_checked"
                    error = ""
                    if not info.is_dir() and "encrypted" not in flags:
                        h = hashlib.sha256()
                        crc = 0
                        bytes_read = 0
                        try:
                            with zf.open(info, "r") as stream:
                                while chunk := stream.read(4 * 1024 * 1024):
                                    h.update(chunk)
                                    crc = zlib.crc32(chunk, crc)
                                    bytes_read += len(chunk)
                            digest = h.hexdigest()
                            integrity = "verified" if (bytes_read == info.file_size and (crc & 0xFFFFFFFF) == info.CRC) else "crc_or_size_mismatch"
                            if integrity != "verified":
                                crc_failures.append(info.filename)
                            member_hash_locations[digest].append(f"{archive_rel}!{info.filename}")
                            if digest in raw_hash_by_size.get(info.file_size, set()):
                                archive_hashes.append(f"{archive_rel}!{info.filename}")
                        except Exception as exc:  # corrupt, unsupported compression, or stream error
                            integrity = "processing_failed"
                            error = f"{type(exc).__name__}: {exc}"
                    elif "encrypted" in flags:
                        integrity = "unavailable_encrypted"
                    ratio = (info.file_size / max(1, info.compress_size)) if not info.is_dir() else 0.0
                    manifest_rows.append({
                        "archive_path": archive_rel, "member_path": info.filename,
                        "member_extension": Path(info.filename).suffix.lower(),
                        "is_directory": info.is_dir(), "file_size_bytes": info.file_size,
                        "compressed_size_bytes": info.compress_size, "compression_ratio": round(ratio, 4),
                        "modified_time": "%04d-%02d-%02dT%02d:%02d:%02d" % info.date_time,
                        "crc32_expected": f"{info.CRC:08x}", "sha256_member": digest,
                        "integrity_status": integrity, "unsafe_flags": json.dumps(flags),
                        "processing_error": error,
                    })
                    if member_index % 20000 == 0:
                        logger.info("  %s: inspected %d/%d members", archive.name, member_index, len(infos))
                status = "verified" if not crc_failures and not unsafe_count and not encrypted_count else "partially_verified"
                summary_rows.append({
                    "archive_path": archive_rel, "archive_size_bytes": archive.stat().st_size,
                    "member_count": len(infos), "uncompressed_size_bytes": total_size,
                    "unsafe_member_count": unsafe_count, "encrypted_member_count": encrypted_count,
                    "crc_or_size_failure_count": len(crc_failures),
                    "members_matching_raw_file_by_sha256": json.dumps(sorted(set(archive_hashes)), ensure_ascii=False),
                    "archive_status": status, "error": "",
                })
        except Exception as exc:
            summary_rows.append({
                "archive_path": archive_rel, "archive_size_bytes": archive.stat().st_size,
                "member_count": 0, "uncompressed_size_bytes": 0, "unsafe_member_count": 0,
                "encrypted_member_count": 0, "crc_or_size_failure_count": 0,
                "members_matching_raw_file_by_sha256": "[]", "archive_status": "processing_failed",
                "error": f"{type(exc).__name__}: {exc}",
            })
    member_duplicate_rows = []
    for checksum, locations in sorted(member_hash_locations.items()):
        if len(locations) > 1:
            member_duplicate_rows.append({
                "duplicate_group_id": "archive_dup_" + checksum[:16], "duplicate_type": "archive_member_sha256",
                "sha256": checksum, "member_count": len(locations),
                "members": json.dumps(sorted(locations), ensure_ascii=False), "recommendation_status": "review_only_no_deletion",
            })
    members = pd.DataFrame(manifest_rows)
    summaries = pd.DataFrame(summary_rows)
    write_frame(members, metadata_dir / "ARCHIVE_CONTENTS_MANIFEST.csv")
    write_frame(summaries, metadata_dir / "ARCHIVE_SUMMARY.csv")
    if member_duplicate_rows:
        write_frame(pd.DataFrame(member_duplicate_rows), metadata_dir / "DUPLICATE_ARCHIVE_MEMBERS.csv")
    else:
        write_frame(pd.DataFrame(columns=["duplicate_group_id", "duplicate_type", "sha256", "member_count", "members", "recommendation_status"]), metadata_dir / "DUPLICATE_ARCHIVE_MEMBERS.csv")
    # Attach archive membership conservatively: exact normalized member path, then unique basename.
    if not members.empty and (metadata_dir / "MASTER_FILE_INVENTORY.csv").exists():
        file_frame = pd.read_csv(metadata_dir / "MASTER_FILE_INVENTORY.csv", keep_default_na=False)
        by_rel = {p.casefold(): p for p in file_frame["relative_path"].tolist()}
        by_name: dict[str, list[str]] = defaultdict(list)
        for path in file_frame["relative_path"].tolist():
            by_name[Path(path).name.casefold()].append(path)
        memberships = defaultdict(list)
        for row in members[~members["is_directory"]].to_dict("records"):
            member = str(row["member_path"]).replace("\\", "/")
            exact = member if member.casefold() in by_rel else None
            if exact:
                memberships[exact].append(f"{row['archive_path']}!{member}")
            elif len(by_name.get(Path(member).name.casefold(), [])) == 1:
                memberships[by_name[Path(member).name.casefold()][0]].append(f"{row['archive_path']}!{member}")
        file_frame["archive_membership"] = file_frame["relative_path"].map(
            lambda p: json.dumps(memberships.get(p, []), ensure_ascii=False)
        )
        write_frame(file_frame, metadata_dir / "MASTER_FILE_INVENTORY.csv", metadata_dir / "MASTER_FILE_INVENTORY.parquet")
    logger.info("Archive inspection complete: %d archives, %d members", len(archives), member_count_total)
    return summaries
