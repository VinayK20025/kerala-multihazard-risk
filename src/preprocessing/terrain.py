"""Terrain derivatives and a documented D8 hydrological workflow (Priority-Flood + steepest descent)."""
from __future__ import annotations

import heapq

import numpy as np
from scipy import ndimage

_NEIGH = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]


def _shifted(dem: np.ndarray) -> list[np.ndarray]:
    """z1..z9 in row-major 3x3 order (z5 is the centre); edges replicated."""
    p = np.pad(dem, 1, mode="edge")
    h, w = dem.shape
    return [p[r:r + h, c:c + w] for r in range(3) for c in range(3)]


def horn_gradients(dem: np.ndarray, res: float) -> tuple[np.ndarray, np.ndarray]:
    """Horn (1981) east and north gradients (m/m); north is up the array."""
    z1, z2, z3, z4, _, z6, z7, z8, z9 = _shifted(dem)
    dzdx = ((z3 + 2 * z6 + z9) - (z1 + 2 * z4 + z7)) / (8 * res)
    dzdy = ((z1 + 2 * z2 + z3) - (z7 + 2 * z8 + z9)) / (8 * res)
    return dzdx, dzdy


def slope_aspect(dem: np.ndarray, res: float) -> dict[str, np.ndarray]:
    dzdx, dzdy = horn_gradients(dem, res)
    slope = np.degrees(np.arctan(np.hypot(dzdx, dzdy)))
    flat = np.hypot(dzdx, dzdy) < 1e-6
    # compass bearing of the downslope direction, clockwise from north
    aspect = np.degrees(np.arctan2(-dzdx, -dzdy)) % 360.0
    aspect = np.where(flat, np.nan, aspect)
    rad = np.radians(aspect)
    return {"slope_deg": slope, "aspect_deg": aspect,
            "northness": np.where(flat, 0.0, np.cos(rad)), "eastness": np.where(flat, 0.0, np.sin(rad))}


def curvatures(dem: np.ndarray, res: float) -> dict[str, np.ndarray]:
    """Zevenbergen-Thorne profile and plan curvature (1/m); positive profile = convex, positive plan = divergent."""
    z1, z2, z3, z4, z5, z6, z7, z8, z9 = _shifted(dem)
    d = ((z4 + z6) / 2 - z5) / res ** 2
    e = ((z2 + z8) / 2 - z5) / res ** 2
    f = (-z1 + z3 + z7 - z9) / (4 * res ** 2)
    g = (-z4 + z6) / (2 * res)
    h = (z2 - z8) / (2 * res)
    denom = g ** 2 + h ** 2
    with np.errstate(all="ignore"):
        profile = np.where(denom > 1e-12, 2 * (d * g ** 2 + e * h ** 2 + f * g * h) / denom, 0.0)
        plan = np.where(denom > 1e-12, -2 * (d * h ** 2 + e * g ** 2 - f * g * h) / denom, 0.0)
    return {"profile_curvature": -profile, "plan_curvature": plan}


def tri_riley(dem: np.ndarray) -> np.ndarray:
    """Riley et al. (1999) Terrain Ruggedness Index in elevation units."""
    zs = _shifted(dem)
    centre = zs[4]
    return np.sqrt(sum((z - centre) ** 2 for i, z in enumerate(zs) if i != 4))


def nan_mean_filter(array: np.ndarray, size: int) -> np.ndarray:
    valid = np.isfinite(array).astype("float32")
    total = ndimage.uniform_filter(np.nan_to_num(array, nan=0.0), size=size, mode="nearest")
    count = ndimage.uniform_filter(valid, size=size, mode="nearest")
    with np.errstate(all="ignore"):
        return np.where(count > 0, total / count, np.nan)


def tpi(dem: np.ndarray, size: int) -> np.ndarray:
    """Elevation minus the mean of a size x size neighbourhood."""
    return dem - nan_mean_filter(dem, size)


def fill_and_route(dem: np.ndarray) -> dict[str, np.ndarray]:
    """Priority-Flood depression filling with epsilon gradient, D8 direction and flow accumulation.

    NaN cells are treated as outlets (sea or outside Kerala), so inflow from beyond the boundary is ignored.
    Returns filled elevation, flow accumulation in cells (including the cell itself) and the D8 receiver index.
    """
    h, w = dem.shape
    pw = w + 2
    padded = np.full((h + 2, pw), np.nan, dtype="float32")
    padded[1:-1, 1:-1] = dem
    flat = padded.ravel().copy()
    valid = np.isfinite(flat)
    n = flat.size
    offsets = [dr * pw + dc for dr, dc in _NEIGH]

    idx_valid = np.flatnonzero(valid)
    valid_l = valid.tolist()
    elev_l = flat.tolist()
    closed = bytearray(n)
    parent_l = [-1] * n
    heap: list[tuple[float, int]] = []
    for i in idx_valid.tolist():
        if any(not valid_l[i + o] for o in offsets):  # coastline / boundary cell drains out of the domain
            closed[i] = 1
            heapq.heappush(heap, (elev_l[i], i))
    inf32 = np.float32(np.inf)
    while heap:
        elev, c = heapq.heappop(heap)
        for o in offsets:
            nb = c + o
            if valid_l[nb] and not closed[nb]:
                closed[nb] = 1
                parent_l[nb] = c
                if elev_l[nb] <= elev:
                    elev_l[nb] = float(np.nextafter(np.float32(elev), inf32))
                heapq.heappush(heap, (elev_l[nb], nb))
    flat = np.asarray(elev_l, dtype="float32")
    parent = np.asarray(parent_l, dtype=np.int64)

    # D8 steepest descent on the filled surface; flats fall back to the Priority-Flood parent
    filled = flat.reshape(h + 2, pw)
    best_drop = np.zeros((h, w), dtype="float32")
    receiver = np.full((h, w), -1, dtype=np.int64)
    rows, cols = np.indices((h, w))
    centre = filled[1:-1, 1:-1]
    for dr, dc in _NEIGH:
        nb = filled[1 + dr:1 + dr + h, 1 + dc:1 + dc + w]
        dist = np.hypot(dr, dc)
        with np.errstate(invalid="ignore"):
            drop = (centre - nb) / dist
        better = np.isfinite(drop) & (drop > best_drop)
        best_drop = np.where(better, drop, best_drop)
        receiver = np.where(better, (rows + 1 + dr) * pw + (cols + 1 + dc), receiver)
    receiver = receiver.ravel()
    padded_idx = ((rows + 1) * pw + (cols + 1)).ravel()
    parent_flat = parent[padded_idx]
    receiver = np.where(receiver >= 0, receiver, parent_flat)

    acc = np.zeros(n, dtype="float64")
    acc[idx_valid] = 1.0
    recv_full = np.full(n, -1, dtype=np.int64)
    recv_full[padded_idx] = receiver
    # strictly decreasing filled elevation along every flow path, so a descending sort is topological
    cells = idx_valid[np.argsort(-flat[idx_valid], kind="stable")]
    recv_l = recv_full.tolist()
    acc_l = acc.tolist()
    for c in cells.tolist():
        r = recv_l[c]
        if r >= 0:
            acc_l[r] += acc_l[c]
    acc = np.asarray(acc_l)
    acc2 = acc.reshape(h + 2, pw)[1:-1, 1:-1].astype("float32")
    acc2[~np.isfinite(dem)] = np.nan
    out_filled = filled[1:-1, 1:-1].copy()
    out_filled[~np.isfinite(dem)] = np.nan
    return {"filled": out_filled, "flow_accumulation_cells": acc2}


def twi(flow_acc_cells: np.ndarray, slope_deg: np.ndarray, res: float, min_slope_deg: float = 0.1) -> np.ndarray:
    """ln(specific catchment area / tan(slope)) with a floor on slope to avoid division by zero."""
    sca = flow_acc_cells * res  # m^2 upslope area per metre of contour: cells * res^2 / res
    tan_b = np.tan(np.radians(np.maximum(slope_deg, min_slope_deg)))
    with np.errstate(all="ignore"):
        return np.log(sca / tan_b)
