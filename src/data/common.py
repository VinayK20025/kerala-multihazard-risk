"""Project paths, boundary loading and feature-stack access shared by all notebooks."""
from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from src.preprocessing.grid import Grid, read_raster

WORK_CRS = "EPSG:32643"
DISTRICT_ORDER = ["Kasaragod", "Kannur", "Wayanad", "Kozhikode", "Malappuram", "Palakkad", "Thrissur", "Ernakulam",
                  "Idukki", "Kottayam", "Alappuzha", "Pathanamthitta", "Kollam", "Thiruvananthapuram"]


def find_root(start: Path | None = None) -> Path:
    here = Path(start or Path.cwd()).resolve()
    for p in (here, *here.parents):
        if (p / "config" / "kerala_config.yaml").is_file():
            return p
    raise FileNotFoundError("Kerala project root not found above " + str(here))


def paths(root: Path) -> dict[str, Path]:
    return {
        "state": root / "data/processed/base_layers/kerala_state_boundary.gpkg",
        "districts": root / "data/processed/base_layers/kerala_district_boundaries.gpkg",
        "features": root / "data/processed/feature_engineered",
        "interim": root / "data/interim/preprocessing",
        "results": root / "results",
        "models": root / "models",
        "tables": root / "outputs/tables",
        "figures": root / "outputs/figures",
        "maps": root / "outputs/maps",
        "metrics": root / "outputs/metrics",
        "reports": root / "outputs/reports",
    }


def load_boundaries(root: Path, crs: str = WORK_CRS) -> tuple[gpd.GeoDataFrame, gpd.GeoDataFrame]:
    p = paths(root)
    state = gpd.read_file(p["state"], layer="kerala_state").to_crs(crs)
    districts = gpd.read_file(p["districts"], layer="kerala_districts").to_crs(crs)
    return state, districts


def load_grid(root: Path) -> Grid:
    return Grid.from_dict(json.loads((paths(root)["interim"] / "analysis_grid.json").read_text()))


def feature_register(root: Path) -> pd.DataFrame:
    return pd.read_csv(root / "outputs/tables/stage2_preprocessing/feature_register.csv")


def load_features(root: Path, names: list[str]) -> dict[str, np.ndarray]:
    reg = feature_register(root).set_index("feature")
    return {n: read_raster(root / reg.loc[n, "path"])[0] for n in names}


def district_id_raster(root: Path) -> tuple[np.ndarray, list[str]]:
    """Return district index raster (1..14, 0 = outside) and names in index order."""
    arr, _ = read_raster(paths(root)["features"] / "district_id.tif")
    names = json.loads((paths(root)["interim"] / "district_index.json").read_text())
    return np.nan_to_num(arr, nan=0).astype(int), names


def ensure_dirs(root: Path, *rel: str) -> None:
    for r in rel:
        (root / r).mkdir(parents=True, exist_ok=True)
