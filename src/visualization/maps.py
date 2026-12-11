"""Cartographic helpers: consistent map layout with north arrow, scale bar, CRS and source notes."""
from __future__ import annotations

from pathlib import Path
from typing import Sequence

import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import BoundaryNorm, ListedColormap

DPI = 180
RISK_COLOURS = ["#2c7bb6", "#abd9e9", "#ffffbf", "#fdae61", "#d7191c"]
CLASS_NAMES = ["Very low", "Low", "Moderate", "High", "Very high"]


def setup_style() -> None:
    plt.rcParams.update({
        "figure.dpi": 100, "savefig.dpi": DPI, "font.size": 9, "axes.titlesize": 11,
        "axes.titleweight": "bold", "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": False, "figure.facecolor": "white", "savefig.bbox": "tight",
    })


def clear_figure_titles(fig) -> None:
    """Remove figure and subplot titles before a figure is saved or displayed."""
    for ax in fig.axes:
        for loc in ("left", "center", "right"):
            ax.set_title("", loc=loc)
    suptitle = getattr(fig, "_suptitle", None)
    if suptitle is not None:
        suptitle.set_text("")


def save_fig(fig, path: str | Path, *, svg: bool = False) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    clear_figure_titles(fig)
    fig.savefig(path, dpi=DPI, bbox_inches="tight", facecolor="white")
    if svg:
        fig.savefig(path.with_suffix(".svg"), bbox_inches="tight")
    try:
        from IPython import get_ipython
        from IPython.display import display
        if get_ipython() is not None:
            display(fig)
    except ImportError:
        pass
    plt.close(fig)
    return path


def _north_arrow(ax, x=0.93, y=0.93):
    ax.annotate("", xy=(x, y), xytext=(x, y - 0.07), xycoords="axes fraction",
                arrowprops=dict(arrowstyle="-|>", color="black", lw=1.5))
    ax.text(x, y + 0.01, "N", transform=ax.transAxes, ha="center", va="bottom", fontweight="bold", fontsize=10)


def _scale_bar(ax, length_km=50, x=0.05, y=0.04):
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    sx = x0 + (x1 - x0) * x
    sy = y0 + (y1 - y0) * y
    ax.plot([sx, sx + length_km * 1000], [sy, sy], color="black", lw=3, solid_capstyle="butt")
    ax.text(sx + length_km * 500, sy + (y1 - y0) * 0.012, f"{length_km} km", ha="center", va="bottom", fontsize=8)


def decorate(ax, *, title: str, subtitle: str = "", source: str = "", crs: str = "EPSG:32643",
             note: str = "", scale_km: int = 50, north: bool = True) -> None:
    ax.set_title(title, loc="left", pad=16 if subtitle else 6)
    if subtitle:
        ax.text(0, 1.015, subtitle, transform=ax.transAxes, fontsize=8, color="#444444", va="bottom")
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_xlabel("")
    ax.set_ylabel("")
    for side in ("left", "bottom"):
        ax.spines[side].set_visible(False)
    if north:
        _north_arrow(ax)
    _scale_bar(ax, scale_km)
    foot = f"CRS: {crs}"
    if source:
        foot += f"  |  Source: {source}"
    ax.text(0, -0.015, foot, transform=ax.transAxes, fontsize=7, color="#555555", va="top")
    if note:
        ax.text(0, -0.045, note, transform=ax.transAxes, fontsize=7, color="#555555", va="top")


def overlay_boundaries(ax, state=None, districts=None) -> None:
    if districts is not None:
        districts.boundary.plot(ax=ax, color="#555555", linewidth=0.35, zorder=5)
    if state is not None:
        state.boundary.plot(ax=ax, color="black", linewidth=0.9, zorder=6)


def raster_map(array: np.ndarray, grid, *, title: str, out_path: str | Path, cbar_label: str = "",
               cmap: str = "viridis", vmin: float | None = None, vmax: float | None = None,
               state=None, districts=None, subtitle: str = "", source: str = "", note: str = "",
               figsize: Sequence[float] = (7, 8.5), scale_km: int = 50, norm=None, ax=None,
               nodata_colour: str = "#f2f0eb") -> Path | None:
    """Single-panel continuous raster map. If ax is supplied the panel is drawn there and nothing is saved."""
    setup_style()
    own = ax is None
    if own:
        fig, ax = plt.subplots(figsize=figsize)
    cm = plt.get_cmap(cmap).copy()
    cm.set_bad(nodata_colour, alpha=1.0)
    data = np.ma.masked_invalid(array)
    im = ax.imshow(data, extent=grid.extent, cmap=cm, vmin=vmin, vmax=vmax, norm=norm, interpolation="nearest", zorder=1)
    overlay_boundaries(ax, state, districts)
    ax.set_xlim(grid.extent[0], grid.extent[1])
    ax.set_ylim(grid.extent[2], grid.extent[3])
    ax.set_aspect("equal")
    decorate(ax, title=title, subtitle=subtitle, source=source, crs=grid.crs, note=note, scale_km=scale_km)
    cb = ax.figure.colorbar(im, ax=ax, shrink=0.65, pad=0.02)
    cb.set_label(cbar_label)
    if own:
        return save_fig(fig, out_path)
    return None


def class_map(classes: np.ndarray, grid, *, title: str, out_path: str | Path, labels: Sequence[str] = CLASS_NAMES,
              colours: Sequence[str] = RISK_COLOURS, state=None, districts=None, subtitle: str = "",
              source: str = "", note: str = "", figsize: Sequence[float] = (7, 8.5), ax=None,
              legend_title: str = "Class") -> Path | None:
    """Ordered categorical map; classes are integers 1..n, NaN or 0 means not mapped."""
    setup_style()
    own = ax is None
    if own:
        fig, ax = plt.subplots(figsize=figsize)
    n = len(labels)
    cm = ListedColormap(list(colours))
    cm.set_bad("#f2f0eb")
    arr = np.where((classes >= 1) & np.isfinite(classes), classes, np.nan)
    ax.imshow(np.ma.masked_invalid(arr), extent=grid.extent, cmap=cm, norm=BoundaryNorm(np.arange(0.5, n + 1.5), n),
              interpolation="nearest", zorder=1)
    overlay_boundaries(ax, state, districts)
    ax.set_xlim(grid.extent[0], grid.extent[1])
    ax.set_ylim(grid.extent[2], grid.extent[3])
    ax.set_aspect("equal")
    decorate(ax, title=title, subtitle=subtitle, source=source, crs=grid.crs, note=note)
    handles = [plt.Rectangle((0, 0), 1, 1, fc=c, ec="#444444", lw=0.4) for c in colours]
    handles.append(plt.Rectangle((0, 0), 1, 1, fc="#f2f0eb", ec="#444444", lw=0.4))
    ax.legend(handles, list(labels) + ["Not mapped"], title=legend_title, loc="lower right", fontsize=7,
              title_fontsize=8, frameon=True, framealpha=0.9)
    if own:
        return save_fig(fig, out_path)
    return None


def panel_grid(n: int, ncols: int = 3, cell=(4.2, 5.2)):
    nrows = int(np.ceil(n / ncols))
    fig, axes = plt.subplots(nrows, ncols, figsize=(cell[0] * ncols, cell[1] * nrows))
    axes = np.atleast_1d(axes).ravel()
    for ax in axes[n:]:
        ax.axis("off")
    return fig, axes[:n]


def quantile_classes(values: np.ndarray, n: int = 5) -> tuple[np.ndarray, np.ndarray]:
    """Equal-count classes 1..n of finite values; returns class array and the interior break values."""
    finite = values[np.isfinite(values)]
    breaks = np.quantile(finite, np.linspace(0, 1, n + 1)[1:-1])
    classes = np.full(values.shape, np.nan, dtype="float32")
    ok = np.isfinite(values)
    classes[ok] = np.digitize(values[ok], breaks) + 1
    return classes, breaks
