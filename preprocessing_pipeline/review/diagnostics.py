"""Label-free geographic diagnostics. Unrecorded locations are background, never negatives."""

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

from ..research.core import configuration
from ..research.prepare import hierarchy, signs
from .base import (
    ASSETS,
    DOM,
    GATES,
    MASTER,
    OUT,
    C,
    aligned,
    compare,
    proc,
    read,
    require,
    res,
    save,
)


def folds(g):
    b = g.spatial_block_id
    require(b.notna().all(), "Missing block IDs")
    xy = g[["center_x_m", "center_y_m"]].to_numpy()
    idx = np.empty(len(b), np.int16)
    for k, (_, test) in enumerate(GroupKFold(n_splits=C["folds"]).split(xy, groups=b)):
        idx[test] = k
    cells = pd.DataFrame({"cell_id": g.cell_id, "block": b, "fold": idx})
    spans = g.groupby("spatial_block_id")[["center_x_m", "center_y_m"]]
    require(
        (spans.max() - spans.min()).values.max() < C["block_km"] * 1000,
        "Unexpected block span",
    )
    require(cells.groupby("block").fold.nunique().max() == 1, "Fold leakage")
    return cells


def observations(g):
    info = pd.read_csv(OUT / "map_sources.csv")
    links = read(OUT / "map_cells.parquet")
    require(
        links.cell_id.isin(g.cell_id).all() and not links.duplicated().any(),
        "Invalid map keys",
    )
    val = proc("validation")
    for row in info.itertuples():
        mask = g.cell_id.isin(links.loc[links.source == row.source, "cell_id"]).values
        yield row.source, row.hazard, mask, None
    ls = read(val / "landslide.parquet")
    for src, part in ls[ls.valid_geometry].groupby("source_id"):
        yield src, "landslide", g.cell_id.isin(part.cell_id).values, None
    flood = aligned(g, val / "gfd_coverage.parquet").drop(columns="cell_id").values
    yield "gfd_union", "flood", (flood == 1).any(axis=1), (flood >= 0).any(axis=1)
    for key, file in [("mcd64", "burns"), ("firms", "active_fire")]:
        events = read(val / (file + ".parquet"))
        if key == "firms":
            events = events[events.screen]
        yield key, "wildfire", g.cell_id.isin(events.cell_id).values, None


def rank_reference(x, area):
    """Return area distribution, tie-aware midpoint ranks and their unique score values."""
    order = np.argsort(x)
    sorted_x = x[order]
    starts = np.r_[0, np.flatnonzero(np.diff(sorted_x)) + 1]
    mass = np.add.reduceat(area[order], starts)
    require((mass >= 0).all() and mass.sum() > 0, "Invalid area support")
    lower = (mass.cumsum() - mass) / mass.sum()
    return sorted_x[starts], lower + 0.5 * mass / mass.sum(), np.r_[lower, 1.0]


def percentile(ref, scores):
    values, mids, edges = ref
    i = values.searchsorted(scores)
    equal = values[np.minimum(i, len(values) - 1)] == scores
    return np.where(equal, mids[np.minimum(i, len(values) - 1)], edges[i])


def block_ranks(x, blocks, area):
    """Reference score against a draw from the same spatial block, including mapped cells."""
    out = np.full(len(x), np.nan)
    for ix in pd.Series(blocks).groupby(blocks).indices.values():
        out[ix] = percentile(rank_reference(x[ix], area[ix]), x[ix])
    return out


def bootstrap(delta, blocks):
    grouped = (
        pd.DataFrame({"value": delta, "block": blocks})
        .groupby("block")
        .value.agg(["sum", "size"])
    )
    if len(grouped) < 2:
        return np.nan, np.nan
    rng = np.random.default_rng(C["seed"])
    draw = rng.integers(len(grouped), size=(C["bootstrap"], len(grouped)))
    dist = grouped["sum"].values[draw].sum(1) / grouped["size"].values[draw].sum(1)
    return tuple(np.quantile(dist, [0.025, 0.975]))


def reference_metrics(g, h, src, pos, frame, block, area):
    scores = aligned(g, res(5) / h / "scores.parquet", C["method_order"]).drop(
        columns="cell_id"
    )
    valid = scores.notna().all(1).values
    eligible = valid if frame is None else valid & frame
    observed = eligible & pos
    require(observed.any(), f"No mapped evidence for {src}")
    rows = []
    selected = pos[eligible]
    blocks = block[eligible]
    land = area[eligible]
    mapped = g.loc[observed, ["cell_id", "spatial_block_id"]].copy()
    mapped["source"] = src
    mapped["hazard"] = h
    for method in C["method_order"]:
        x = scores[method].values[eligible].astype(float)
        ranks = rank_reference(x, land)
        pct = percentile(ranks, x[selected])
        mean = x[selected].mean()
        threshold = np.quantile(x, C["percentile"])
        high = x >= threshold
        share = land[high].sum() / land.sum()
        within = block_ranks(x, blocks, land)[selected]
        low, upper = bootstrap(within, blocks[selected])
        rows.append(
            {
                "hazard": h,
                "source": src,
                "method": method,
                "raw_mapped_cells": int(pos.sum()),
                "eligible_cells": len(x),
                "mapped_cells": int(selected.sum()),
                "blocks": len(np.unique(blocks[selected])),
                "mean_score": mean,
                "percentile_of_mean": float(percentile(ranks, mean)),
                "mean_percentile": pct.mean(),
                "median_percentile": np.median(pct),
                "within_block_percentile": within.mean(),
                "low": low,
                "high": upper,
                "cutoff": threshold,
                "captured": int(high[selected].sum()),
                "capture": high[selected].mean(),
                "area_fraction": share,
                "concentration": high[selected].mean() / share,
                "verified_negatives": 0,
                "independent_event_test": False,
            }
        )
        if method == "consensus":
            mapped["consensus"] = x[selected]
            mapped["domain_percentile"] = pct
            mapped["block_percentile"] = within
            mapped["above_p90"] = high[selected]
    return rows, mapped


def omit_sets(h, features):
    omissions = [(k, [k]) for k in features]
    combined = C["excluded_variables"][h]
    require(set(combined) <= set(features), "Unknown feature in stress design")
    if len(combined) > 1:
        omissions.append(("joint", combined))
    return omissions


def fit_scale(training, testing, directions, qs):
    """Train on four geographic partitions without any observations or test quantiles."""
    lo, hi = np.quantile(training, qs, axis=0)
    constant = hi <= lo
    lo = np.where(constant, training.min(0), lo)
    hi = np.where(constant, training.max(0), hi)
    require((hi > lo).all(), "Constant training column")
    y = np.clip((testing - lo) / (hi - lo), 0.0, 1.0)
    return np.where(directions > 0, y, 1 - y), lo, hi


def process(x, groups, keep):
    # Reallocate equally to surviving processes, then equally to inputs within each process.
    present = groups[keep]
    require(len(present) > 0, "No surviving process")
    group_names = np.unique(present)
    w = np.array(
        [1.0 / (np.sum(present == group) * len(group_names)) for group in present]
    )
    return np.einsum("ij,j->i", x[:, keep], w)


def contrast(h, g, data, ok, partition, observations_h, area):
    cfg = configuration()
    keys = GATES[h]["features"]
    require(keys == list(signs(cfg, h)), "Unexpected feature order")
    direction = np.array(list(signs(cfg, h).values()))
    groups = np.array([k for k, z in hierarchy(cfg, h).items() for _ in z])
    feats = data.loc[ok, keys].to_numpy(dtype=float)
    require(np.isfinite(feats).all(), "Nonfinite model input")
    block = g.spatial_block_id.to_numpy()[ok]
    fold = partition.fold.to_numpy()[ok]
    frame = partition.loc[ok].reset_index(drop=True)
    contrasts = []
    transforms = []
    for k in range(C["folds"]):
        test = fold == k
        require(not np.intersect1d(block[test], block[~test]).size, "Shared blocks")
        x, lo, hi = fit_scale(
            feats[~test], feats[test], direction, cfg["normalisation"]
        )
        for feature, l, r in zip(keys, lo, hi):
            transforms.append(
                {
                    "hazard": h,
                    "fold": k,
                    "feature": feature,
                    "train_cells": (~test).sum(),
                    "lo": l,
                    "hi": r,
                }
            )
        base = process(x, groups, np.ones(len(keys), bool))
        frame.loc[test, "full"] = base
        for label, omitted in omit_sets(h, keys):
            reduced = process(x, groups, ~np.isin(keys, omitted))
            frame.loc[test, "without_" + label] = reduced
            contrasts.append(
                dict(
                    hazard=h,
                    fold=k,
                    removed=label,
                    features="|".join(omitted),
                    **compare(base, reduced, C["percentile"]),
                )
            )
    require(frame.notna().all().all(), "Unscored geographic holdout cells")
    save(OUT / "crossfit" / f"{h}.parquet", frame)
    paired = []
    for src, pos, coverage in observations_h:
        usable = np.ones(ok.sum(), bool) if coverage is None else coverage[ok]
        positive = pos[ok][usable]
        weights = area[ok][usable]
        sub = frame[usable]
        groups_sub = block[usable]
        full = block_ranks(sub.full.values, groups_sub, weights)[positive]
        which = fold[usable][positive]
        for label, omitted in omit_sets(h, keys):
            without = block_ranks(sub["without_" + label].values, groups_sub, weights)[
                positive
            ]
            for k in [*range(C["folds"]), "pooled"]:
                subset = np.ones(len(full), bool) if k == "pooled" else which == k
                delta = (full - without)[subset]
                b = groups_sub[positive][subset]
                low, high = bootstrap(delta, b)
                paired.append(
                    {
                        "hazard": h,
                        "source": src,
                        "fold": k,
                        "removed": label,
                        "features": "|".join(omitted),
                        "cells": len(delta),
                        "positive_blocks": len(np.unique(b)),
                        "full": full[subset].mean() if len(b) else np.nan,
                        "without": without[subset].mean() if len(b) else np.nan,
                        "delta_full_minus_without": delta.mean() if len(b) else np.nan,
                        "low": low,
                        "high": high,
                    }
                )
    return contrasts, transforms, paired


def run(g):
    partition = folds(g)
    save(OUT / "geographic_folds.parquet", partition)
    area = aligned(g, ASSETS, ["land_km2"]).land_km2.values.astype(float)
    obs = list(observations(g))
    blocks = g.spatial_block_id.values
    all_rows = []
    positives = []
    for src, h, pos, frame in obs:
        print("Reference diagnostics", src, flush=True)
        result, cells = reference_metrics(g, h, src, pos, frame, blocks, area)
        all_rows.extend(result)
        positives.append(cells)
    save(OUT / "presence_diagnostics.csv", pd.DataFrame(all_rows))
    save(OUT / "mapped_scores.parquet", pd.concat(positives, ignore_index=True))
    coverage = aligned(g, DOM)
    features = sorted(
        {k for h, v in GATES.items() if v["eligible"] for k in v["features"]}
    )
    data = aligned(g, MASTER, features)
    output = [[], [], []]
    for h, v in GATES.items():
        if not v["eligible"]:
            continue
        print("Geographic contrasts", h, flush=True)
        rows = contrast(
            h,
            g,
            data,
            coverage[h + "_valid"].to_numpy(),
            partition,
            [(k, m, d) for k, hazard, m, d in obs if hazard == h],
            area,
        )
        for group, records in zip(output, rows):
            group.extend(records)
    for name, rows in zip(
        ["fold_score_changes", "training_transforms", "paired_observation_changes"],
        output,
    ):
        save(OUT / (name + ".csv"), pd.DataFrame(rows))


if __name__ == "__main__":
    from .base import G

    run(read(G))
