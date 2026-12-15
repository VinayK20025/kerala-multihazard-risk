"""Independent arithmetic, support, linkage and file checks on reviewer outputs."""

import re

import pymupdf as pdf

from .base import (
    DOM,
    GATES,
    MASTER,
    OUT,
    PRIOR,
    REPORT,
    C,
    aligned,
    np,
    pd,
    read,
    require,
    res,
    sha,
)


def table(name):
    return pd.read_csv(OUT / (name + ".csv"))


def check_coast(g):
    df = read(OUT / "coastal_cells.parquet")
    scores = aligned(
        g, res(6) / "composite.parquet", ["inland_mean", "coast_mean"]
    ).dropna()
    require(
        np.array_equal(df.cell_id, scores.cell_id) and len(df) == 4344,
        "Coastal common support",
    )
    summary = table("coastal_matched")
    require(
        len(summary)
        == 5 * len(C["thresholds"]) * (1 + len(C["exposure_population_weights"])),
        "Incomplete coastal trials",
    )
    for key in ["susceptibility", "priority"]:
        row = summary[
            (summary.q == 0.9)
            & (summary.method == "published_mean")
            & (summary.metric == key)
            & (summary.population_weight.fillna(0.5) == 0.5)
        ].iloc[0]
        x = scores.inland_mean.reset_index(drop=True)
        y = scores.coast_mean.reset_index(drop=True)
        if key == "priority":
            e = df[["persons", "built_km2"]].rank(pct=True).mean(axis=1)
            x = x.rank(pct=True) * e
            y = y.rank(pct=True) * e
        a = x >= x.quantile(0.9)
        b = y >= y.quantile(0.9)
        require(
            np.array_equal(df[key + "_transition"], a.astype(int) + 2 * b)
            and np.allclose(x, df[key + "_without"])
            and np.allclose(y, df[key + "_with"])
            and (a & b).sum() == row.shared
            and np.isclose(x.corr(y, method="spearman"), row.spearman),
            "Coastal paired recalculation",
        )
        require(
            row.shared == {"susceptibility": 196, "priority": 297}[key]
            and row.base == row.alternative == 435,
            "Fixed release comparison changed",
        )
        districts = table("coastal_districts").query("metric==@key")
        require(
            np.isclose(districts.a.sum(), row.base_km2)
            and np.isclose(districts.b.sum(), row.alternative_km2)
            and districts.n.sum() == len(df),
            "Coastal district totals",
        )
    lift = table("symmetric_lift")
    require(
        len(lift) == 30
        and (
            (lift.n == lift.both + lift.only_a + lift.only_b + lift.neither)
            & (lift.n_a == lift.both + lift.only_a)
            & (lift.n_b == lift.both + lift.only_b)
        ).all(),
        "Incomplete 2x2 counts",
    )
    require(
        np.allclose(lift.lift, lift.both * lift.n / (lift.n_a * lift.n_b))
        and np.array_equal(lift.lift, lift.reverse_lift),
        "Symmetric lift",
    )
    records = (
        table("subbasin_cell_counts")
        .groupby(["a", "b"])[["n", "n_a", "n_b", "both"]]
        .sum()
        .sort_index()
    )
    global_p90 = lift.query("q==0.9").set_index(["a", "b"]).sort_index()
    require(
        records.equals(global_p90[records.columns]),
        "Subbasin counts must sum to the same pairs",
    )
    pairs = table("pair_coverage")
    require(
        len(pairs) == 15 and pairs.status.eq("included").sum() == 10,
        "Missing pair accounting",
    )
    require(
        len(table("table_4_hazards")) == 6
        and "wildfire" in set(table("table_4_hazards").hazard),
        "Wildfire missing",
    )
    require(
        (table("original_k12").reported_maximum == 1).sum() == 11, "K12 transcription"
    )
    legacy = table("original_metrics").set_index("hazard")
    require(
        len(legacy) == 6
        and legacy.loc["coastal_erosion", "fold0_auc"] == 0.960
        and legacy.loc["coastal_erosion", "five_fold_mean"] == 0.938,
        "Fold labels changed",
    )
    require(
        table("district_maxima_250m").n_cells.sum() == len(g),
        "District residual omitted",
    )
    temporal = table("climate_sensitivity")
    require(
        len(temporal) == 18
        and set(temporal.q) == set(C["thresholds"])
        and temporal.n.min() > 0,
        "Time-window comparison incomplete",
    )


def check_records(g):
    info = table("map_sources")
    mapped = read(OUT / "map_cells.parquet")
    require(
        len(info) == 6
        and info.boundary_fraction.ge(0.95).all()
        and not info.independent.any(),
        "Reference-map controls",
    )
    for record in info.itertuples():
        cells = mapped.loc[mapped.source == record.source, "cell_id"]
        require(
            sha(record.path) == record.sha256
            and cells.nunique() == len(cells) == record.mapped_cells
            and cells.isin(g.cell_id).all(),
            "Map source or membership changed",
        )
    scored = read(OUT / "mapped_scores.parquet")
    presence = table("presence_diagnostics")
    require(
        len(presence) == 11 * len(C["method_order"])
        and not presence.independent_event_test.any()
        and presence.verified_negatives.eq(0).all(),
        "Invalid observation claim",
    )
    consensus = presence.query("method=='consensus'")
    require(
        len(consensus) == 11 and not scored.duplicated(["source", "cell_id"]).any(),
        "Duplicate observations",
    )
    scores = {
        h: aligned(g, res(5) / h / "scores.parquet", ["consensus"])
        .set_index("cell_id")
        .consensus
        for h in consensus.hazard.unique()
    }
    for record in consensus.itertuples():
        cells = scored[scored.source == record.source]
        require(
            len(cells) == record.mapped_cells
            and np.allclose(scores[record.hazard].loc[cells.cell_id], cells.consensus)
            and np.isclose(record.mean_score, cells.consensus.mean())
            and cells.above_p90.sum() == record.captured
            and np.isclose(
                record.within_block_percentile, cells.block_percentile.mean()
            ),
            "Mapped result mismatch",
        )
        if record.source in set(info.source):
            original = mapped.loc[mapped.source == record.source, "cell_id"]
            valid = scores[record.hazard].loc[original].dropna()
            require(
                set(valid.index) == set(cells.cell_id), "Reference coverage mismatch"
            )
    shifts = table("location_sensitivity")
    primary = shifts[(shifts.dc == 0) & (shifts.dr == 0)].set_index("source")
    require(
        len(shifts) == 30
        and np.allclose(
            primary.capture, consensus.set_index("source").loc[primary.index, "capture"]
        ),
        "Zero-shift map check",
    )
    gates = table("validation_gates")
    for r in gates.itertuples():
        require(
            (OUT / (r.mode + "_metrics.csv")).is_file() == (r.status == "evaluated"),
            "Stale or missing optional evidence. Archive prior bundle results before changing inputs.",
        )
        if r.mode != "independent":
            require(
                (OUT / (r.mode + "_oof.parquet")).is_file()
                == (r.status == "evaluated"),
                "OOF evidence mismatch",
            )


def check_folds(g):
    fold = aligned(g, OUT / "geographic_folds.parquet")
    require(
        fold.groupby("block").fold.nunique().max() == 1
        and set(fold.fold) == set(range(5))
        and np.array_equal(g.spatial_block_id, fold.block),
        "Nonexclusive test blocks",
    )
    domains = aligned(g, DOM)
    scales = table("training_transforms")
    differences = table("fold_score_changes")
    fields = sorted(set(scales.feature))
    m = aligned(g, MASTER, fields)
    for h, scope in GATES.items():
        if not scope["eligible"]:
            continue
        v = read(OUT / "crossfit" / f"{h}.parquet")
        mask = domains[h + "_valid"]
        require(
            np.array_equal(v.cell_id, g.cell_id[mask])
            and np.array_equal(v.fold, fold.fold[mask]),
            "Cross-fit cell identity or fold changed",
        )
        require(
            set(v.columns)
            == {
                "cell_id",
                "block",
                "fold",
                "full",
                *["without_" + f for f in scope["features"]],
                *(["without_joint"] if len(C["excluded_variables"][h]) > 1 else []),
            },
            "Missing ablations",
        )
        for k in range(5):
            train = mask & (fold.fold != k)
            records = scales[(scales.hazard == h) & (scales.fold == k)].set_index(
                "feature"
            )
            require(
                len(records) == len(scope["features"])
                and records.train_cells.eq(train.sum()).all(),
                "Training roster",
            )
            for f in scope["features"]:
                x = m.loc[train, f].to_numpy(dtype=float)
                lo, hi = np.quantile(x, [0.02, 0.98])
                if hi <= lo:
                    lo, hi = x.min(), x.max()
                require(
                    np.allclose(
                        [lo, hi], records.loc[f, ["lo", "hi"]].values.astype(float)
                    ),
                    f"{h} fold {k} training limits",
                )
            sub = v[v.fold == k]
            a = sub.full >= sub.full.quantile(0.9)
            trials = differences[(differences.hazard == h) & (differences.fold == k)]
            require(len(trials) == len(v.columns) - 4, "Missing geographic comparisons")
            for r in trials.itertuples():
                y = sub["without_" + r.removed]
                b = y >= y.quantile(0.9)
                require(
                    len(sub) == r.n
                    and (a & b).sum() == r.shared
                    and np.isclose((a & b).sum() / (a | b).sum(), r.jaccard),
                    "Ablation calculation",
                )
    changes = table("paired_observation_changes")
    require(
        len(changes) > 0 and changes.groupby(["source", "removed"]).size().eq(6).all(),
        "Paired blocks missing",
    )
    for (_, label), part in changes.groupby(["source", "removed"]):
        members = part[part.fold != "pooled"]
        pool = part[part.fold == "pooled"].iloc[0]
        require(
            members.cells.sum() == pool.cells
            and np.isclose(
                (members.delta_full_minus_without * members.cells).sum() / pool.cells,
                pool.delta_full_minus_without,
            )
            and np.isclose(pool.full - pool.without, pool.delta_full_minus_without),
            f"Paired omission mismatch {label}",
        )


def check_report():
    comments = pd.read_csv(REPORT / "COMMENTS.csv")
    original = pd.read_csv(PRIOR / "REVIEWERS.csv")
    require(
        set(comments.comment)
        == set(original.reviewer_id + "." + original.comment_number.astype(str))
        and len(comments) == 26,
        "Reviewer traceability",
    )
    for item in comments.evidence:
        require(
            all((OUT / path).exists() for path in item.split()),
            "Missing reviewer evidence",
        )
    with pdf.open(REPORT / "REVIEW_FIGURES.pdf") as doc:
        require(len(doc) == 4, "Supplementary figure count")
        for page, item in zip(doc, table("figure_index").itertuples(), strict=True):
            require(
                item.title[:20] in page.get_text()
                and (OUT / "figures" / f"{item.figure}.png").is_file(),
                "Figure or caption mismatch",
            )
    for p in REPORT.glob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)", p.read_text(encoding="utf-8")):
            if not link.startswith(("https://", "http://", "#")):
                require(
                    (p.parent / link.split("#")[0]).exists(),
                    f"Broken review link {link}",
                )


def run(g):
    check_coast(g)
    check_records(g)
    check_folds(g)
    check_report()
