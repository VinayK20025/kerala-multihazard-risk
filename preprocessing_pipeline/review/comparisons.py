"""Paired comparisons on fixed footprints. All weights and thresholds are diagnostic."""

from itertools import combinations

from .base import (
    ASSETS,
    GATES,
    INLAND,
    OUT,
    C,
    F,
    aligned,
    compare,
    hotspot,
    np,
    pd,
    require,
    res,
    save,
)


def priority(x, persons, built, weight=0.5):
    """Refit both rank distributions on exactly the same finite comparison support."""
    data = pd.DataFrame({"s": x, "people": persons, "built": built})
    require(
        np.isfinite(data.values).all() and 0 <= weight <= 1,
        "Missing priority input or invalid exposure budget",
    )
    ranks = data.rank(pct=True, method="average")
    return (ranks.s * (weight * ranks.people + (1 - weight) * ranks.built)).to_numpy()


def counts(a, b):
    require(
        a.dtype == bool and b.dtype == bool and a.shape == b.shape,
        "Paired boolean masks required",
    )
    n = len(a)
    x, y = int(a.sum()), int(b.sum())
    z = int((a & b).sum())
    require(x * y > 0, "Undefined lift")
    return {
        "n": n,
        "n_a": x,
        "n_b": y,
        "both": z,
        "only_a": x - z,
        "only_b": y - z,
        "neither": n - x - y + z,
        "p_a_given_b": z / y,
        "p_b_given_a": z / x,
        "lift": n * z / (x * y),
        "jaccard": z / (x + y - z),
    }


def overlaps(g, h):
    rows = []
    reference = pd.read_csv(res(7) / "overlap.csv")
    for a, b in combinations(h.columns, 2):
        df = h[[a, b]].dropna()
        for q in C["thresholds"]:
            u, v = [hotspot(df[k], q) for k in (a, b)]
            m = counts(u, v)
            rev = counts(v, u)
            ref = reference[
                (reference.a == a) & (reference.b == b) & (reference.q == q)
            ]
            require(
                len(ref) == 1
                and m["lift"] == rev["lift"]
                and all(
                    np.isclose(m[k], ref[k].iloc[0])
                    for k in ("n", "n_a", "n_b", "both", "jaccard", "lift")
                ),
                "Overlap must reproduce the archived counts",
            )
            rows.append(dict(a=a, b=b, q=q, reverse_lift=rev["lift"], **m))
    save(OUT / "symmetric_lift.csv", pd.DataFrame(rows))
    # Keep the unit a 250 m cell. Five mapped subbasins do not support a reliable tail analysis of basin means.
    from .base import REF

    basins = aligned(g, REF / "phase_iii_admin.parquet", ["subbasin_id"]).subbasin_id
    scoped = []
    for a, b in combinations(GATES, 2):
        if a not in h or b not in h:
            scoped.append(
                {
                    "a": a,
                    "b": b,
                    "status": "withheld",
                    "reason": "No eligible erosion index",
                }
            )
            continue
        x = h[[a, b]].dropna()
        scoped.append(
            {
                "a": a,
                "b": b,
                "status": "included",
                "n": len(x),
                "reason": "common observed support",
            }
        )
    save(OUT / "pair_coverage.csv", pd.DataFrame(scoped))
    regions = []
    for a, b in combinations(h.columns, 2):
        sub = h[[a, b]].dropna()
        u, v = [hotspot(sub[k], C["percentile"]) for k in (a, b)]
        ids = basins.loc[sub.index].astype("string").fillna("Unassigned")
        for label, idx in ids.groupby(ids).indices.items():
            aa, bb = u[idx], v[idx]
            row = (
                counts(aa, bb)
                if aa.any() and bb.any()
                else {
                    "n": len(idx),
                    "n_a": aa.sum(),
                    "n_b": bb.sum(),
                    "both": 0,
                    "lift": np.nan,
                    "reason": "zero marginal",
                }
            )
            regions.append(dict(subbasin=label, a=a, b=b, **row))
    save(OUT / "subbasin_cell_counts.csv", pd.DataFrame(regions))


def district_shares(df, left, right, q):
    a, b = hotspot(left, q), hotspot(right, q)
    grouped = (
        pd.DataFrame(
            {
                "district": df.district_name.fillna("Unassigned"),
                "area": df.land_km2,
                "a": df.land_km2 * a,
                "b": df.land_km2 * b,
                "n": 1,
            }
        )
        .groupby("district")
        .sum()
    )
    for k in ["a", "b"]:
        grouped[k + "_share"] = grouped[k] / grouped.area
        grouped[k + "_rank"] = (
            grouped[k + "_share"]
            .where(grouped.index != "Unassigned")
            .rank(ascending=False)
        )
    grouped["rank_change"] = grouped.b_rank - grouped.a_rank
    return grouped.reset_index()


def coastal(g, s, h, assets):
    common = s[["inland_mean", "coast_mean"]].notna().all(1)
    require(common.equals(h.notna().all(1)), "Mismatched extension mask")
    df = g.loc[common, ["cell_id", "district_name"]].copy()
    for k in ("persons", "built_km2", "land_km2"):
        df[k] = assets.loc[common, k]
    require(
        df.persons.notna().all() and df.built_km2.notna().all(),
        "Missing coastal exposure support",
    )
    subset = h.loc[common]
    ranks = subset.rank(method="average", pct=True)
    rows = []
    districts = []
    for method in (
        "published_mean",
        "within_support_rank",
        "maximum",
        "geometric",
        "ordered",
    ):

        def variant(keys, method=method):
            x = subset[keys].values
            if method == "published_mean":
                return x.mean(axis=1)
            if method == "within_support_rank":
                return ranks[keys].mean(1).to_numpy()
            if method == "maximum":
                return x.max(axis=1)
            if method == "ordered":
                return (x.mean(1) + x.max(1)) / 2
            return x.prod(1) ** (1 / len(keys))

        left = variant(INLAND)
        right = variant(INLAND + ["coastal_flood"])
        if method == "published_mean":
            require(
                np.allclose(left, s.loc[common, "inland_mean"])
                and np.allclose(right, s.loc[common, "coast_mean"]),
                "Released mean changed",
            )
            left = s.loc[common, "inland_mean"].to_numpy()
            right = s.loc[common, "coast_mean"].to_numpy()
        for weight in [None, *C["exposure_population_weights"]]:
            label = "susceptibility" if weight is None else "priority"
            x, y = [
                v if weight is None else priority(v, df.persons, df.built_km2, weight)
                for v in (left, right)
            ]
            for q in C["thresholds"]:
                u, v = hotspot(x, q), hotspot(y, q)
                rows.append(
                    dict(
                        method=method,
                        metric=label,
                        population_weight=weight,
                        **compare(x, y, q),
                        base_people=df.persons[u].astype(float).sum(),
                        alternative_people=df.persons[v].astype(float).sum(),
                        base_km2=df.land_km2[u].sum(),
                        alternative_km2=df.land_km2[v].sum(),
                    )
                )
                if (
                    method == "published_mean"
                    and weight in [None, 0.5]
                    and q == C["percentile"]
                ):
                    df[label + "_without"] = x
                    df[label + "_with"] = y
                    df[label + "_transition"] = u.astype(int) + 2 * v
                    districts.append(district_shares(df, x, y, q).assign(metric=label))
    save(OUT / "coastal_matched.csv", pd.DataFrame(rows))
    save(OUT / "coastal_cells.parquet", df)
    save(OUT / "coastal_districts.csv", pd.concat(districts, ignore_index=True))


def run(g):
    h = pd.DataFrame(
        {
            key: aligned(g, res(5) / key / "scores.parquet", ["consensus"]).consensus
            for key, gate in GATES.items()
            if gate["eligible"]
        }
    )
    require(
        set(h) == set(INLAND + ["coastal_flood"]),
        "Update the declared hazard set before rerunning",
    )
    s = aligned(g, res(6) / "composite.parquet", ["inland_mean", "coast_mean"])
    a = aligned(g, ASSETS)
    overlaps(g, h)
    coastal(g, s, h, a)
    p = aligned(g, res(12) / "priority.parquet", ["product"])
    valid = s.inland_mean.notna() & a.persons.notna() & a.built_km2.notna()
    require(valid.equals(p["product"].notna()), "Inconsistent support for exposure")
    baseline = p.loc[valid, "product"].to_numpy()
    x = s.inland_mean[valid]
    rows = []
    for w in C["exposure_population_weights"]:
        y = priority(x, a.persons[valid], a.built_km2[valid], w)
        if w == 0.5:
            require(
                np.allclose(y, baseline, atol=1e-7),
                "Priority cannot be reproduced without hospital variables",
            )
        for q in C["thresholds"]:
            rows.append(
                dict(
                    population_weight=w,
                    people=a.persons[valid].to_numpy(dtype=float)[hotspot(y, q)].sum(),
                    **compare(baseline, y, q),
                )
            )
    save(OUT / "exposure_weights.csv", pd.DataFrame(rows))
    ranks = h.loc[valid, INLAND].rank(method="average", pct=True)
    alt = ranks.mean(1)
    save(
        OUT / "score_scaling.csv",
        pd.DataFrame([compare(x, alt, q) for q in C["thresholds"]]),
    )
    frame = pd.DataFrame(
        {
            "district": g.district_name.fillna("Unassigned"),
            "score": s.inland_mean,
            "priority": p["product"],
        }
    )
    table = frame.groupby("district").agg(
        n_cells=("score", "size"),
        score_cells=("score", "count"),
        score_max=("score", "max"),
        priority_cells=("priority", "count"),
        priority_max=("priority", "max"),
    )
    save(OUT / "district_maxima_250m.csv", table.reset_index())
    fields = pd.read_csv(F / "MASTER_FEATURE_DICTIONARY.csv").set_index("feature_name")
    features = []
    support = []
    groups = pd.read_csv(res(5) / "hazards.csv").set_index("hazard")
    observed = pd.read_csv(res(10) / "summary.csv").set_index("hazard")
    for k, gate in GATES.items():
        enabled = gate["eligible"]
        support.append(
            {
                "hazard": k,
                "applicable": gate["applicable"],
                "scored": gate["valid"],
                "threshold": groups.loc[k, "p90"] if enabled else np.nan,
                "upper_decile_cells": observed.loc[k, "cells"] if enabled else np.nan,
                "land_km2": observed.loc[k, "land_km2"] if enabled else np.nan,
                "people": observed.loc[k, "persons"] if enabled else np.nan,
                "assessment": "relative score" if enabled else "withheld",
            }
        )
        for f in gate["features"]:
            features.append(
                dict(hazard=k, feature=f, used=enabled, **fields.loc[f].to_dict())
            )
    save(OUT / "table_4_hazards.csv", pd.DataFrame(support))
    save(OUT / "scoring_provenance.csv", pd.DataFrame(features))


if __name__ == "__main__":
    from .base import G, read

    run(read(G))
