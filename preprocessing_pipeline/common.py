from __future__ import annotations

import json
import logging
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def configure_logging(log_path: Path, level: str = "INFO") -> logging.Logger:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("kerala_preprocessing")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.handlers.clear()
    fmt = logging.Formatter("%(asctime)sZ %(levelname)s %(message)s", "%Y-%m-%dT%H:%M:%S")
    fmt.converter = time.gmtime
    stream = logging.StreamHandler()
    stream.setFormatter(fmt)
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(fmt)
    logger.addHandler(stream)
    logger.addHandler(file_handler)
    return logger


def _atomic_path(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".part", dir=path.parent)
    os.close(fd)
    return Path(name)


def write_frame(frame: pd.DataFrame, csv_path: Path, parquet_path: Path | None = None) -> None:
    tmp = _atomic_path(csv_path)
    try:
        frame.to_csv(tmp, index=False, encoding="utf-8", lineterminator="\n")
        os.replace(tmp, csv_path)
    finally:
        tmp.unlink(missing_ok=True)
    if parquet_path is not None:
        tmp = _atomic_path(parquet_path)
        try:
            frame.to_parquet(tmp, index=False, compression="zstd")
            os.replace(tmp, parquet_path)
        finally:
            tmp.unlink(missing_ok=True)


def write_json(data: Any, path: Path) -> None:
    tmp = _atomic_path(path)
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def read_json(path: Path, default: Any = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text(encoding="utf-8"))


def relpath(path: Path, root: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def safe_status(value: Any) -> str:
    allowed = {
        "verified", "partially_verified", "unknown", "requires_manual_review",
        "unavailable", "processing_failed", "not_applicable", "processed_successfully",
        "documentation_only", "supporting_metadata", "preserved_as_archive",
        "duplicate_content", "alternative_dataset", "outside_study_area",
        "outside_required_period", "insufficient_metadata", "unsupported_format",
        "corrupt_or_unreadable", "restricted_by_licence", "deferred_for_future_research",
    }
    return value if value in allowed else "unknown"


def stage_marker(metadata_dir: Path) -> Path:
    return metadata_dir / "PREPROCESSING_RUN.json"
