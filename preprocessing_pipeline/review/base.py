"""Output paths, checked reads and shared numerics. No edits to the study release."""

from pathlib import Path

import numpy as np
import pandas as pd

from ..research.core import (
    RAW,
    REF,
    D,
    F,
    G,
    M,
    atomic,
    load,
    proc,
    read,
    res,
    save,
    sha,
)

__all__ = [
    "ASSETS",
    "CONFIG",
    "DOM",
    "GATES",
    "INLAND",
    "MASTER",
    "OUT",
    "PRIOR",
    "RAW",
    "REF",
    "REPORT",
    "C",
    "D",
    "F",
    "G",
    "M",
    "aligned",
    "atomic",
    "compare",
    "hotspot",
    "load",
    "np",
    "pd",
    "proc",
    "read",
    "require",
    "res",
    "save",
    "sha",
]

REPORT = Path("reports/code_review")
OUT = Path("results/19_reviewer_evidence")
CONFIG = Path("config/reviewer_evidence.json")
C = load(CONFIG)
PRIOR = Path("reports/feature_study")
ASSETS = proc("exposure") / "assets.parquet"
DOM = proc("hazard_domains") / "domains.parquet"
MASTER = F / "MASTER_FEATURE_STORE_250M.parquet"
GATES = load(F / "gates.json") if (F / "gates.json").exists() else {}
INLAND = ["flood", "landslide", "drought", "wildfire"]


def require(flag, message):
    if not flag:
        raise ValueError(message)


def aligned(g, p, cols=None):
    df = read(p, None if cols is None else ["cell_id", *cols])
    require(df.cell_id.equals(g.cell_id), f"Grid mismatch in {p}")
    return df


def hotspot(x, q):
    x = np.asarray(x)
    require(
        np.isfinite(x).all() and len(x) > 0,
        "Select one complete domain before thresholding",
    )
    return x >= np.quantile(x, q)


def compare(x, y, q):
    x, y = np.asarray(x), np.asarray(y)
    require(
        x.shape == y.shape and x.ndim == 1, "Paired vectors have different dimensions"
    )
    a, b = hotspot(x, q), hotspot(y, q)
    union = int((a | b).sum())
    both = int((a & b).sum())
    return {
        "n": len(x),
        "q": q,
        "base": int(a.sum()),
        "alternative": int(b.sum()),
        "shared": both,
        "exited": int((a & ~b).sum()),
        "entered": int((b & ~a).sum()),
        "union": union,
        "retained": both / a.sum(),
        "jaccard": both / union,
        "spearman": pd.Series(x).corr(pd.Series(y), method="spearman"),
    }
