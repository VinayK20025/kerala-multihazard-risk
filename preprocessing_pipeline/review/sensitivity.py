"""Time-window, location and inventory dependence checks for the revised study."""

from itertools import combinations

import numpy as np
import pandas as pd

from ..research.core import configuration
from ..research.prepare import hierarchy, signs
from .base import (
    ASSETS,
    DOM,
    INLAND,
    MASTER,
    OUT,
    C,
    D,
    F,
    aligned,
    compare,
    read,
    require,
    res,
    save,
)
from .comparisons import priority
from .diagnostics import fit_scale, percentile, process, rank_reference


def shifts(g):
    links = read(OUT / "map_cells.parquet")
    info = pd.read_csv(OUT / "map_sources.csv")
    reference = g.set_index("cell_id")
    lookup = pd.MultiIndex.from_arrays([g.row, g.column])
    land = aligned(g, ASSETS, ["land_km2"]).land_km2.values
    rows = []
    pairs = []
    for h, group in info.groupby("hazard"):
        score = aligned(
            g, res(5) / h / "scores.parquet", ["consensus"]
        ).consensus.values
        ok = np.isfinite(score)
        ranks = rank_reference(score[ok], land[ok])
        pts = {}
        for src in group.source:
            points = reference.loc[links.loc[links.source == src, "cell_id"]]
            pts[src] = set(points.index)
            step, rem = divmod(
                C["candidate_shift_m"], configuration()["grid"]["transform"][0]
            )
            require(rem == 0, "Shift must preserve the grid")
            for dx, dy in [(0, 0), (step, 0), (-step, 0), (0, step), (0, -step)]:
                idx = lookup.get_indexer(
                    pd.MultiIndex.from_arrays([points.row + dy, points.column + dx])
                )
                keep = idx[(idx >= 0) & ok[idx]]
                x = score[keep]
                rows.append(
                    {
                        "source": src,
                        "dr": dy,
                        "dc": dx,
                        "mapped": len(points),
                        "eligible": len(x),
                        "mean_percentile": percentile(ranks, x).mean(),
                        "capture": (x >= np.nanquantile(score, 0.9)).mean(),
                    }
                )
        for a, b in combinations(pts, 2):
            A, B = pts[a], pts[b]
            pairs.append(
                {
                    "hazard": h,
                    "a": a,
                    "b": b,
                    "n_a": len(A),
                    "n_b": len(B),
                    "shared": len(A & B),
                    "jaccard": len(A & B) / len(A | B),
                }
            )
    save(OUT / "location_sensitivity.csv", pd.DataFrame(rows))
    save(OUT / "map_overlap.csv", pd.DataFrame(pairs))


def climate(g):
    cfg = configuration()
    a, b = C["matched_climate_years"]
    src = aligned(g, F / "native_support.parquet")
    updates = {}
    for product, key, fields in [
        ("precipitation", "imd_id", ["rx3day", "rx5day"]),
        (
            "atmosphere",
            "tc_id",
            ["p_pet", "tc_vpd", "tc_deficit", "tc_tmax", "tc_wind"],
        ),
    ]:
        raw = read(D / "climate" / product / "annual.parquet")
        annual = raw[raw.year.between(a, b)]
        require(not annual.duplicated([key, "year"]).any(), "Ambiguous annual samples")
        by = annual.groupby(key)[fields]
        averages = by.mean().where(by.count() == b - a + 1)
        for f in fields:
            updates[f] = src[key].map(averages[f])
    monthly = read(D / "drought/monthly.parquet")
    x = monthly.loc[monthly.year.between(a, b)].copy()
    require(
        not x.duplicated(["source_id", "year", "month"]).any(),
        "Ambiguous drought samples",
    )
    x["hit"] = (
        (x.spei12 <= C["reference_drought_threshold"])
        .where(x.spei12.notna())
        .astype(float)
    )
    group = x.groupby("source_id").hit
    frequency = group.mean().where(group.count() == 12 * (b - a + 1))
    updates["spei12_frequency"] = src.atlas_id.map(frequency)
    save(
        OUT / "matched_climate.parquet", pd.DataFrame({"cell_id": g.cell_id, **updates})
    )
    m = aligned(g, MASTER, sorted({k for h in INLAND for k in signs(cfg, h)}))
    dom = aligned(g, DOM)
    assets = aligned(g, ASSETS)
    joined = {}
    records = []
    for h in INLAND:
        keys = list(signs(cfg, h))
        direction = np.array(list(signs(cfg, h).values()))
        groups = np.array(
            [group for group, items in hierarchy(cfg, h).items() for _ in items]
        )
        new = m[keys].copy()
        for k in keys:
            if k in updates:
                new[k] = updates[k]
        ok = dom[h + "_valid"] & new.notna().all(1)
        require(ok.sum() > 0, "No common climate support")
        old = m.loc[ok, keys].to_numpy(dtype=float)

        # Both sets refit the identical rank-independent process model on their shared footprint.
        def fit(x, direction=direction, groups=groups, keys=keys):
            z, _, _ = fit_scale(x, x, direction, cfg["normalisation"])
            return process(z, groups, np.ones(len(keys), bool))

        x, y = fit(old), fit(new.loc[ok].to_numpy(dtype=float))
        for q in C["thresholds"]:
            records.append(dict(hazard=h, **compare(x, y, q)))
        joined[h] = pd.DataFrame({"baseline": x, "matched": y}, index=m.index[ok])
    common = pd.concat(joined, axis=1).dropna()
    x, y = [
        common.xs(k, axis=1, level=1).mean(1).to_numpy()
        for k in ("baseline", "matched")
    ]
    for q in C["thresholds"]:
        records.append(dict(hazard="inland", **compare(x, y, q)))
    sub = assets.loc[common.index]
    ok = sub.persons.notna() & sub.built_km2.notna()
    p, r = [priority(s[ok], sub.persons[ok], sub.built_km2[ok]) for s in (x, y)]
    for q in C["thresholds"]:
        records.append(dict(hazard="priority", **compare(p, r, q)))
    save(OUT / "climate_sensitivity.csv", pd.DataFrame(records))


def run(g):
    shifts(g)
    climate(g)


if __name__ == "__main__":
    from .base import G

    run(read(G))
