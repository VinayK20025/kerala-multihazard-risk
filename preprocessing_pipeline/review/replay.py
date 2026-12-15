"""Guarded analysis of supplied row-level evidence. Never infer negatives from blank map cells."""

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score, roc_curve

from .base import ASSETS, GATES, OUT, C, aligned, load, require, res, save, sha
from .diagnostics import percentile, rank_reference
from .legacy import RULES

# Minimum identifiable predictors used directly or by inheritance in the label rules.
# The archive owner must additionally list any derived inputs in rule_features.
MINIMUM_RULES = {
    "flood": {"slope", "elev"},
    "landslide": {"slope", "lulc", "ndvi", "ndvi_p10"},
    "coastal_flood": {"slope", "elev", "dist_coast"},
    "coastal_erosion": {"dist_coast", "ndwi"},
    "drought": {"ndvi", "ndvi_p10"},
    "wildfire": {"lulc"},
}


def verify_guard(meta, features, blocked):
    h = meta["hazard"]
    archived = {row[0]: set(row[3].split(" | ")) for row in RULES}
    require(
        h in archived
        and set(features["restored"]) - set(features["guarded"]) == archived[h],
        "Reported guard must match Table C4",
    )
    require(
        MINIMUM_RULES[h] <= blocked,
        "Guard must include known label and sampling predictors",
    )


def metric(y, x):
    y = np.asarray(y)
    x = np.asarray(x, float)
    require(
        set(y) == {0, 1} and np.isfinite(x).all() and len(x) == len(y),
        "Both observed classes and finite scores required",
    )
    return {
        "n": len(y),
        "positive": int(y.sum()),
        "negative": int(len(y) - y.sum()),
        "auc": roc_auc_score(y, x),
        "average_precision": average_precision_score(y, x),
    }


def operating_point(y, score):
    metric(y, score)
    fpr, tpr, t = roc_curve(y, score, drop_intermediate=False)
    finite = np.isfinite(t)
    return float(t[finite][np.argmax((tpr - fpr)[finite])])


def rates(y, x, t):
    y = np.asarray(y)
    pred = np.asarray(x) >= t
    return {"sensitivity": pred[y == 1].mean(), "specificity": (~pred[y == 0]).mean()}


def interval(y, x, blocks, base=None):
    """Paired block bootstrap, conditional on both classes surviving in a draw."""
    rng = np.random.default_rng(C["seed"])
    ids, groups = pd.factorize(blocks)
    n = len(groups)
    draws = []
    if n >= 2:
        for _ in range(C["bootstrap"]):
            w = np.bincount(rng.integers(n, size=n), minlength=n)[ids]
            if np.unique(y[w > 0]).size < 2:
                continue
            r = roc_auc_score(y, x, sample_weight=w)
            if base is not None:
                r -= roc_auc_score(y, base, sample_weight=w)
            draws.append(r)
    lo, hi = np.quantile(draws, [0.025, 0.975]) if len(draws) >= 2 else (np.nan, np.nan)
    return {"low": lo, "high": hi, "valid_draws": len(draws)}


def checked_keys(g, rows):
    required = ["cell_id", "event_id", "outcome"]
    require(
        set(required) <= set(rows) and rows[required].notna().all().all(),
        "Missing event, cell or outcome",
    )
    require(
        rows.outcome.isin([0, 1]).all()
        and rows.event_id.astype(str).str.strip().ne("").all(),
        "Missing or invalid binary outcomes",
    )
    require(rows.cell_id.isin(g.cell_id).all(), "Off-grid evidence")
    require("block" not in rows, "Use the frozen block assignment")
    out = rows.copy()
    out["block"] = out.cell_id.map(g.set_index("cell_id").spatial_block_id)
    return out


def independent(g, rows, meta):
    require(
        meta.get("outcomes") == "surveyed_occurrence_and_nonoccurrence"
        and meta.get("coverage_documented") is True
        and meta.get("independence_reviewed") is True,
        "Survey frame, independent evidence and explicit non-occurrences required",
    )
    require(
        meta.get("target_used_in_score") is False
        and meta.get("shared_measurements") is False,
        "Check for shared data and score dependence",
    )
    h = meta["hazard"]
    require(GATES[h]["eligible"], "Hazard score unavailable")
    t = checked_keys(g, rows)
    require(not t.duplicated(["cell_id", "event_id"]).any(), "Duplicate event and cell")
    require(
        t.observation.isin(["confirmed_present", "confirmed_absent"]).all()
        and (t.observation.eq("confirmed_present") == t.outcome.eq(1)).all(),
        "Unverified inventory negatives",
    )
    require(
        t.source_record.notna().all()
        and t.source_record.astype(str).str.strip().ne("").all(),
        "Missing observation lineage",
    )
    require(
        t.event_date.astype(str).str.fullmatch(r"\d{4}-\d{2}-\d{2}").all(),
        "Full event dates required",
    )
    dates = pd.to_datetime(t.event_date, format="%Y-%m-%d", errors="raise")
    last = pd.Timestamp(meta["last_predictor_date"])
    require(
        last >= pd.Timestamp("2025-12-31")
        if h in ("flood", "landslide")
        else last >= pd.Timestamp("2024-12-31"),
        "Declared predictor date precedes the recorded study window",
    )
    require((dates > last).all(), "Post-event features or period overlap")
    for period in C["event_exclusions"].get(h, []):
        require(
            not t.event_date.astype(str).str.startswith(period).any(),
            "Excluded development event",
        )
    require(t.groupby("event_id").event_date.nunique().eq(1).all(), "Conflicting dates")
    require(
        set(t.event_id.astype(str)).isdisjoint(map(str, meta["development_event_ids"])),
        "Event leakage",
    )
    s = (
        aligned(g, res(5) / h / "scores.parquet", ["consensus"])
        .set_index("cell_id")
        .consensus
    )
    area = aligned(g, ASSETS, ["land_km2"]).set_index("cell_id").land_km2
    valid = s.notna()
    ref = rank_reference(s[valid].values, area[valid].values)
    t["score"] = t.cell_id.map(s)
    require(
        t.score.notna().all(),
        "Out-of-domain observation. Resolve coverage before evaluation.",
    )
    output = []
    for event, q in t.groupby("event_id"):
        y, x = q.outcome.to_numpy(), q.score.to_numpy()
        r = metric(y, x)
        output.append(
            dict(
                hazard=h,
                event_id=event,
                **r,
                **interval(y, x, q.block),
                positive_score_mean=x[y == 1].mean(),
                percentile_of_mean=float(percentile(ref, x[y == 1].mean())),
                mean_percentile=percentile(ref, x[y == 1]).mean(),
                blocks=q.block.nunique(),
            )
        )
    return pd.DataFrame(output)


def split_checks(t, mode):
    keys = ["event_id", "cell_id"]
    require(t["role"].isin(["fit", "selection", "test"]).all(), "Invalid fold role")
    require(not t.duplicated(["fold", *keys]).any(), "Duplicated fold sample")
    require(
        t.groupby(keys).outcome.nunique().eq(1).all(), "Outcome changed across folds"
    )
    require(set(t.fold) == set(range(C["folds"])), "Supply all spatial folds")
    test = t[t.role == "test"]
    require(
        not test.duplicated(keys).any() and len(test) == len(t.drop_duplicates(keys)),
        "Each sample must have exactly one out-of-fold prediction",
    )
    require(
        test.groupby("block").fold.nunique().eq(1).all(),
        "A test block spans multiple folds",
    )
    for fold, part in t.groupby("fold"):
        require(
            set(part.role) == {"fit", "selection", "test"},
            "Provide separate fit, threshold selection and test samples",
        )
        require(
            part.groupby("block").role.nunique().eq(1).all(),
            "Spatial leakage between roles",
        )
        require(len(part) == len(test), "Incomplete sample roster in a fold")
        if mode == "directional":
            require(
                part.groupby("event_id").role.nunique().eq(1).all(),
                "Shared event between partitions",
            )


def replay(g, rows, meta, output=None):
    """Evaluate supplied scores or fit on the supplied roster. Never generate training labels."""
    from .refit import refit

    t = checked_keys(g, rows)
    mode = meta["mode"]
    require(
        meta.get("train_only_preprocessing") is True,
        "Provide train-only transformation evidence",
    )
    require(
        meta.get("selection_excluded_from_fit") is True,
        "Threshold selection must be separate",
    )
    if mode == "directional":
        require(
            meta.get("linkage_reviewed") is True
            and meta.get("outcomes") == "surveyed_occurrence_and_nonoccurrence",
            "Unreviewed upstream and downstream link",
        )
        up = pd.to_datetime(t.upstream_time, utc=True)
        end = pd.to_datetime(t.downstream_time, utc=True)
        require(
            (up < end).all() and t.link_id.notna().all(),
            "Upstream evidence must precede the target",
        )
        require(
            t.groupby(["event_id", "cell_id"])[
                ["upstream_time", "downstream_time", "link_id"]
            ]
            .nunique()
            .eq(1)
            .all()
            .all(),
            "Chronology or linkage changed between folds",
        )
        require(
            meta.get("same_downstream_covariates") is True
            and meta.get("outcomes_independently_reviewed") is True,
            "Downstream models or observation support are incomparable",
        )
        models = ["downstream", "augmented"]
    else:
        require(mode == "legacy", "Unknown validation design")
        features = meta["feature_sets"]
        models = ["guarded", "restored", "direct_guard"]
        require(
            len(set(features["restored"])) == len(features["restored"]) == 33,
            "Original predictor set required",
        )
        blocked = set(meta["rule_features"])
        require(
            blocked and blocked <= set(features["restored"]),
            "Identify label and sampling predictors",
        )
        require(
            set(features["direct_guard"]) == set(features["restored"]) - blocked,
            "Guard must remove direct rule inputs",
        )
        require(
            set(features["guarded"]) < set(features["restored"]),
            "Invalid reported guard",
        )
        verify_guard(meta, features, blocked)
        require(
            meta.get("identical_samples_and_settings") is True,
            "Paired settings required",
        )
        members = meta.get("converged_members", [])
        require(
            isinstance(members, list)
            and len(members) == len(set(members))
            and not set(members).intersection(
                models + ["outcome", "fold", "block", "role", "event_id", "cell_id"]
            ),
            "Ambiguous member names",
        )
        if not meta.get("refit"):
            models += members
    split_checks(t, mode)
    if meta.get("refit"):
        t, members = refit(t, meta, models)
        models += members
    require(set(models) <= set(t), "Missing paired scores")
    scores = t[t.role != "fit"]
    require(np.isfinite(scores[models].to_numpy(dtype=float)).all(), "Missing scores")
    out = []
    tests = []
    for fold, part in t.groupby("fold"):
        validation = part[part.role == "selection"]
        test = part[part.role == "test"].copy()
        y = test.outcome.values
        base = metric(y, test[models[0]])["auc"]
        for k in models:
            x = test[k].values
            threshold = operating_point(validation.outcome, validation[k])
            test[k + "_decision"] = x >= threshold
            record = metric(y, x)
            out.append(
                dict(
                    fold=fold,
                    variant=k,
                    **record,
                    delta_auc=record["auc"] - base,
                    threshold=threshold,
                    threshold_selection_n=len(validation),
                    **rates(y, x, threshold),
                )
            )
        tests.append(test)
    test = pd.concat(tests)
    if output is not None:
        save(
            output,
            test[
                [
                    "event_id",
                    "cell_id",
                    "fold",
                    "block",
                    "outcome",
                    *models,
                    *(k + "_decision" for k in models),
                ]
            ],
        )
    y = test.outcome.values
    base = test[models[0]].values
    for k in models:
        x = test[k].values
        record = metric(y, x)
        out.append(
            dict(
                fold="pooled",
                variant=k,
                **record,
                delta_auc=record["auc"] - roc_auc_score(y, base),
                **rates(y, test[k + "_decision"], 0.5),
                **{
                    "delta_" + name: v
                    for name, v in interval(y, x, test.block, base).items()
                },
            )
        )
    df = pd.DataFrame(out)
    per_fold = df[df.fold != "pooled"]
    summaries = per_fold.groupby("variant", sort=False).agg(
        fold_mean_auc=("auc", "mean"),
        fold_sd_auc=("auc", "std"),
        fold_mean_delta=("delta_auc", "mean"),
    )
    return df.join(summaries, on="variant")


def run(g, directory):
    """Absence of evidence is an explicit result, never permission to substitute a proxy."""
    if directory is not None:
        require(
            directory.is_dir()
            and any(
                (directory / (name + ".json")).is_file()
                for name in ("independent", "legacy", "directional")
            ),
            "Bundle has no recognised manifest",
        )
    status = []
    for mode, reason in [
        (
            "independent",
            "No independently surveyed event and non-event data with time and coverage evidence",
        ),
        (
            "legacy",
            "Missing original scores, fold rosters, predictors and independent threshold selection rows",
        ),
        (
            "directional",
            "No dated, physically linked upstream and downstream test observations",
        ),
    ]:
        file = directory / (mode + ".json") if directory else None
        if file is not None:
            require(
                file.is_file() == file.with_suffix(".csv").is_file(),
                "Provide both JSON and CSV for each analysis",
            )
        if file is None or not file.exists():
            status.append({"mode": mode, "status": "withheld", "reason": reason})
            continue
        digest = sha(file)
        meta = load(file)
        rows = directory / (mode + ".csv")
        require(
            meta["mode"] == mode and sha(rows) == meta["sha256"],
            "Evidence hash or mode mismatch",
        )
        require(
            all(
                isinstance(meta.get(k), str) and meta[k].strip()
                for k in ["source", "sampling", "version", "reviewer"]
            ),
            "Missing provenance",
        )
        data = pd.read_csv(
            rows, dtype={"event_id": str, "link_id": str, "source_record": str}
        )
        require(meta.get("hazard") in GATES, "Declare the hazard under assessment")
        require(
            isinstance(meta.get("refit", False), bool)
            and not (mode == "independent" and meta.get("refit")),
            "Refits apply only to legacy or directional comparisons",
        )
        result = (
            independent(g, data, meta)
            if mode == "independent"
            else replay(g, data, meta, OUT / (mode + "_oof.parquet"))
        )
        require(
            sha(file) == digest and sha(rows) == meta["sha256"],
            "Bundle changed during analysis",
        )
        result["hazard"] = meta["hazard"]
        result["fit_source"] = (
            "paired refit" if meta.get("refit") else "archived inputs"
        )
        save(OUT / (mode + "_metrics.csv"), result)
        status.append(
            {
                "mode": mode,
                "status": "evaluated",
                "reason": meta["source"],
                "manifest_sha256": sha(file),
                "source_sha256": sha(rows),
                "records": len(data),
            }
        )
    save(OUT / "validation_gates.csv", pd.DataFrame(status))
    return status
