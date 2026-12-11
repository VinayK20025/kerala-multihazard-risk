"""Spatial autocorrelation on regular grids (Moran's I, LISA, Getis-Ord Gi*)."""
from __future__ import annotations

import numpy as np
from esda import G_Local, Moran, Moran_Local
from libpysal.weights import lat2W, w_subset


def _grid_weights(arr: np.ndarray):
    h, w = arr.shape
    ids = np.flatnonzero(np.isfinite(arr).ravel())
    full = lat2W(h, w, rook=False)  # Queen contiguity
    sub = w_subset(full, ids.tolist(), silence_warnings=True)
    sub.transform = "r"
    order = np.array(sub.id_order)
    return sub, order


def moran_global(arr: np.ndarray, permutations: int = 499, seed: int = 42) -> dict[str, float]:
    w, ids = _grid_weights(arr)
    values = arr.ravel()[ids]
    np.random.seed(seed)
    m = Moran(values, w, permutations=permutations)
    return {"morans_i": float(m.I), "expected_i": float(m.EI), "p_sim": float(m.p_sim), "z_sim": float(m.z_sim),
            "n_cells": int(len(values))}


def lisa_grid(arr: np.ndarray, permutations: int = 499, alpha: float = 0.05, seed: int = 42) -> np.ndarray:
    """Cluster map: 1 HH, 2 LH, 3 LL, 4 HL for significant cells; 0 not significant; NaN outside data."""
    w, ids = _grid_weights(arr)
    values = arr.ravel()[ids]
    np.random.seed(seed)
    lm = Moran_Local(values, w, permutations=permutations, seed=seed)
    out = np.full(arr.size, np.nan, dtype="float32")
    quad = np.where(lm.p_sim < alpha, lm.q, 0)
    out[ids] = quad
    return out.reshape(arr.shape)


def gi_star_grid(arr: np.ndarray, permutations: int = 499, alpha: float = 0.05, seed: int = 42) -> tuple[np.ndarray, np.ndarray]:
    """Getis-Ord Gi* z-scores and a hotspot class (+1 hot, -1 cold, 0 not significant) using a self-inclusive Queen kernel."""
    h, w = arr.shape
    ids = np.flatnonzero(np.isfinite(arr).ravel())
    full = lat2W(h, w, rook=False)
    sub = w_subset(full, ids.tolist(), silence_warnings=True)
    sub.transform = "b"
    values = arr.ravel()[ids]
    np.random.seed(seed)
    g = G_Local(values, sub, transform="B", star=True, permutations=permutations, seed=seed)
    z = np.full(arr.size, np.nan, dtype="float32")
    cls = np.full(arr.size, np.nan, dtype="float32")
    z[ids] = g.Zs
    cls[ids] = np.where(g.p_sim < alpha, np.sign(g.Zs), 0)
    return z.reshape(arr.shape), cls.reshape(arr.shape)
