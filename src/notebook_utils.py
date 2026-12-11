"""Shared path discovery, bounded data inventory and notebook output helpers."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

DATA_EXTENSIONS = {
    ".tif", ".tiff", ".img", ".vrt", ".shp", ".gpkg", ".geojson", ".json",
    ".csv", ".tsv", ".xlsx", ".xls", ".txt", ".pdf", ".nc", ".netcdf", ".pbf", ".zip", ".mdb",
}
HASH_LIMIT_BYTES = 64 * 1024 * 1024


def discover_project_root(start: str | Path | None = None) -> Path:
    """Find the repository from the notebook cwd without assuming where Jupyter starts."""
    current = Path(start or Path.cwd()).expanduser().resolve()
    candidates = (current, *current.parents)
    for candidate in candidates:
        if ((candidate / "config" / "kerala_config.yaml").is_file()
                and (candidate / "data" / "raw").is_dir()
                and (candidate / "src").is_dir()):
            return candidate
    raise FileNotFoundError(
        f"Could not find the Kerala project root above {current}. "
        "Open the notebook from inside the repository or one of its subfolders."
    )


def _sha256_if_small(path: Path) -> str | None:
    if path.stat().st_size > HASH_LIMIT_BYTES:
        return None
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_file(path: Path, root: Path) -> dict[str, Any]:
    """Inspect file metadata without loading large raster or vector datasets into memory."""
    path = path.resolve()
    stat = path.stat()
    suffix = path.suffix.lower()
    row: dict[str, Any] = {
        "relative_path": path.relative_to(root.resolve()).as_posix(),
        "file_name": path.name,
        "format": suffix.lstrip(".") or "unknown",
        "bytes": int(stat.st_size),
        "sha256_if_at_most_64mb": _sha256_if_small(path),
        "inspection_status": "metadata inspected",
        "metadata_json": "{}",
    }
    metadata: dict[str, Any] = {}
    try:
        if suffix in {".tif", ".tiff", ".img", ".vrt"}:
            import rasterio

            with rasterio.open(path) as src:
                metadata = {
                    "width": src.width, "height": src.height, "band_count": src.count,
                    "crs": src.crs.to_string() if src.crs else None,
                    "resolution": list(src.res), "bounds": list(src.bounds),
                    "nodata": src.nodata, "dtypes": list(src.dtypes), "tags": src.tags(),
                }
        elif suffix in {".gpkg", ".shp", ".geojson"}:
            import pyogrio

            layers = pyogrio.list_layers(path)
            layer_info = []
            for item in layers:
                name = str(item[0])
                info = pyogrio.read_info(path, layer=name)
                layer_info.append({
                    "layer": name, "geometry_type": info.get("geometry_type"),
                    "feature_count": info.get("features"), "crs": str(info.get("crs")),
                    "fields": info.get("fields", []).tolist() if hasattr(info.get("fields", []), "tolist") else list(info.get("fields", [])),
                    "bounds": info.get("total_bounds"),
                })
            metadata = {"layers": layer_info}
        elif suffix == ".pdf":
            import pymupdf

            with pymupdf.open(path) as document:
                metadata = {"page_count": document.page_count, "metadata": document.metadata or {}}
        elif suffix in {".csv", ".tsv"}:
            import pandas as pd

            delimiter = "\t" if suffix == ".tsv" else ","
            sample = pd.read_csv(path, sep=delimiter, nrows=5, encoding_errors="replace")
            metadata = {"columns": [str(column) for column in sample.columns], "sample_rows": int(len(sample))}
        elif suffix == ".txt":
            with path.open("r", encoding="utf-8", errors="replace") as stream:
                sample = [line.rstrip("\r\n")[:500] for _, line in zip(range(5), stream)]
            metadata = {"first_lines": sample}
        elif suffix in {".json", ".yaml", ".yml"}:
            metadata = {"text_preview": path.read_text(encoding="utf-8", errors="replace")[:1500]}
        elif suffix in {".nc", ".netcdf"}:
            import xarray as xr

            with xr.open_dataset(path, decode_times=False) as dataset:
                metadata = {"dimensions": {key: int(value) for key, value in dataset.sizes.items()},
                            "variables": list(dataset.data_vars), "attributes": dict(dataset.attrs)}
        elif suffix in {".xlsx", ".xls"}:
            import pandas as pd

            metadata = {"sheets": pd.ExcelFile(path).sheet_names}
        else:
            metadata = {"note": "file inventoried; format-specific inspection not implemented"}
    except Exception as exc:
        row["inspection_status"] = f"metadata inspection failed: {type(exc).__name__}: {exc}"
        metadata = {"error": f"{type(exc).__name__}: {exc}"}
    row["metadata_json"] = json.dumps(metadata, ensure_ascii=False, default=str)
    return row


def scan_project_data(root: str | Path) -> list[dict[str, Any]]:
    """Inventory supported files under raw, interim and processed without changing inputs."""
    root = Path(root).resolve()
    rows = []
    for section in ("raw", "interim", "processed"):
        base = root / "data" / section
        if not base.exists():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in DATA_EXTENSIONS:
                continue
            if any(part in {".ipynb_checkpoints", "__pycache__"} for part in path.parts):
                continue
            rows.append(inspect_file(path, root))
    return rows


def write_inventory(root: str | Path, rows: list[dict[str, Any]], *, excel: bool = True) -> dict[str, str]:
    """Write portable inventory outputs; Excel remains optional if its engine is absent."""
    import pandas as pd

    root = Path(root).resolve()
    output = root / "outputs" / "tables" / "data_inventory"
    output.mkdir(parents=True, exist_ok=True)
    frame = pd.DataFrame(rows)
    csv_path = output / "data_inventory.csv"
    frame.to_csv(csv_path, index=False, encoding="utf-8-sig")
    result = {"csv": csv_path.relative_to(root).as_posix()}
    if excel:
        xlsx_path = output / "data_inventory.xlsx"
        try:
            frame.to_excel(xlsx_path, index=False, engine="openpyxl")
            result["xlsx"] = xlsx_path.relative_to(root).as_posix()
        except ImportError:
            result["xlsx"] = "not written: install openpyxl to export Excel"
    return result


def write_json(path: str | Path, payload: Any) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    return path
