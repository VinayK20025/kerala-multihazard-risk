"""Analysis grid, raster alignment and GeoTIFF helpers shared by the notebooks."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import rasterio
from rasterio import features
from rasterio.transform import Affine, from_origin
from rasterio.warp import Resampling, reproject

NODATA = -9999.0


@dataclass(frozen=True)
class Grid:
    """Regular projected grid; rows run north to south."""

    crs: str
    res: float
    x0: float  # west edge
    y0: float  # north edge
    width: int
    height: int

    @property
    def transform(self) -> Affine:
        return from_origin(self.x0, self.y0, self.res, self.res)

    @property
    def shape(self) -> tuple[int, int]:
        return (self.height, self.width)

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        return (self.x0, self.y0 - self.height * self.res, self.x0 + self.width * self.res, self.y0)

    @property
    def extent(self) -> tuple[float, float, float, float]:
        """matplotlib imshow extent (left, right, bottom, top)."""
        left, bottom, right, top = self.bounds
        return (left, right, bottom, top)

    @property
    def cell_area_km2(self) -> float:
        return (self.res / 1000.0) ** 2

    def coarsen(self, factor: int) -> "Grid":
        return Grid(self.crs, self.res * factor, self.x0, self.y0,
                    int(np.ceil(self.width / factor)), int(np.ceil(self.height / factor)))

    def refine(self, factor: int) -> "Grid":
        return Grid(self.crs, self.res / factor, self.x0, self.y0, self.width * factor, self.height * factor)

    def xy(self, rows: np.ndarray, cols: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return (self.x0 + (np.asarray(cols) + 0.5) * self.res, self.y0 - (np.asarray(rows) + 0.5) * self.res)

    def rowcol(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        cols = np.floor((np.asarray(x) - self.x0) / self.res).astype(int)
        rows = np.floor((self.y0 - np.asarray(y)) / self.res).astype(int)
        return rows, cols

    def to_dict(self) -> dict[str, Any]:
        return {"crs": self.crs, "res_m": self.res, "x0": self.x0, "y0": self.y0,
                "width": self.width, "height": self.height}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Grid":
        return cls(d["crs"], float(d["res_m"]), float(d["x0"]), float(d["y0"]), int(d["width"]), int(d["height"]))


def build_grid(bounds: tuple[float, float, float, float], res: float, crs: str, snap: float = 1000.0) -> Grid:
    """Grid covering bounds, snapped outwards to a multiple of snap so coarser layers nest exactly."""
    minx, miny, maxx, maxy = bounds
    x0 = np.floor(minx / snap) * snap
    y0 = np.ceil(maxy / snap) * snap
    x1 = np.ceil(maxx / snap) * snap
    y1 = np.floor(miny / snap) * snap
    return Grid(crs, float(res), float(x0), float(y0), int(round((x1 - x0) / res)), int(round((y0 - y1) / res)))


def read_to_grid(path: str | Path, grid: Grid, resampling: Resampling = Resampling.bilinear, *,
                 band: int = 1, src_nodata: float | None = None, dtype: str = "float32",
                 scale: float | None = None) -> np.ndarray:
    """Warp one band onto grid; NoData becomes NaN (never zero)."""
    out = np.full(grid.shape, np.nan, dtype=dtype)
    with rasterio.open(path) as src:
        nodata = src_nodata if src_nodata is not None else src.nodata
        reproject(source=rasterio.band(src, band), destination=out, src_transform=src.transform,
                  src_crs=src.crs, src_nodata=nodata, dst_transform=grid.transform, dst_crs=grid.crs,
                  dst_nodata=np.nan, resampling=resampling, num_threads=4)
    if scale is not None:
        out *= scale
    return out


def rasterize_geometries(geoms, grid: Grid, values=1, *, all_touched: bool = False, fill=0, dtype="uint8") -> np.ndarray:
    geoms = list(geoms)
    vals = [values] * len(geoms) if np.isscalar(values) else list(values)
    shapes = [(g, v) for g, v in zip(geoms, vals) if g is not None and not g.is_empty]
    if not shapes:
        return np.full(grid.shape, fill, dtype=dtype)
    return features.rasterize(shapes, out_shape=grid.shape, transform=grid.transform, fill=fill,
                              all_touched=all_touched, dtype=dtype)


def write_raster(path: str | Path, array: np.ndarray, grid: Grid, *, description: str = "",
                 tags: dict[str, str] | None = None, nodata: float = NODATA, dtype: str | None = None) -> Path:
    """Write a single-band compressed GeoTIFF, converting NaN to nodata."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    arr = np.asarray(array)
    dtype = dtype or ("float32" if arr.dtype.kind == "f" else str(arr.dtype))
    data = np.where(np.isfinite(arr), arr, nodata).astype(dtype) if arr.dtype.kind == "f" else arr.astype(dtype)
    profile = dict(driver="GTiff", height=grid.height, width=grid.width, count=1, dtype=dtype,
                   crs=grid.crs, transform=grid.transform, nodata=nodata, compress="deflate", tiled=True,
                   blockxsize=256, blockysize=256)
    with rasterio.open(path, "w", **profile) as dst:
        dst.write(data, 1)
        dst.update_tags(**{k: str(v) for k, v in (tags or {}).items()})
        if description:
            dst.set_band_description(1, description)
    return path


def read_raster(path: str | Path) -> tuple[np.ndarray, dict[str, Any]]:
    """Read band 1 as float32 with NaN for NoData, plus tags."""
    with rasterio.open(path) as src:
        arr = src.read(1).astype("float32")
        if src.nodata is not None:
            arr[arr == np.float32(src.nodata)] = np.nan
        return arr, {"tags": src.tags(), "transform": src.transform, "crs": src.crs, "res": src.res}


def block_reduce(array: np.ndarray, factor: int, func: str = "mean") -> np.ndarray:
    """Nan-aware block aggregation by an integer factor (edges padded with NaN)."""
    h, w = array.shape
    ph, pw = (-h) % factor, (-w) % factor
    padded = np.pad(array.astype("float32"), ((0, ph), (0, pw)), constant_values=np.nan)
    blocks = padded.reshape(padded.shape[0] // factor, factor, padded.shape[1] // factor, factor)
    with np.errstate(all="ignore"):
        if func == "mean":
            return np.nanmean(blocks, axis=(1, 3))
        if func == "sum":
            counts = np.isfinite(blocks).sum(axis=(1, 3))
            return np.where(counts > 0, np.nansum(blocks, axis=(1, 3)), np.nan)
        if func == "max":
            return np.nanmax(blocks, axis=(1, 3))
    raise ValueError(func)
