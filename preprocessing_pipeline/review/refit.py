"""Conditional paired refits on supplied rows only. Never generate proxy targets or background negatives."""

import warnings

import numpy as np
from sklearn.ensemble import (
    ExtraTreesClassifier,
    GradientBoostingClassifier,
    HistGradientBoostingClassifier,
    RandomForestClassifier,
)
from sklearn.exceptions import ConvergenceWarning
from sklearn.linear_model import LogisticRegression
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC
from sklearn.tree import DecisionTreeClassifier
from threadpoolctl import threadpool_limits

from .base import C, require


def original_members(seed):
    """Table D5 settings for a conditional reconstruction. Library defaults fill unspecified settings."""
    from xgboost import XGBClassifier

    return {
        "rf": (
            0.20,
            RandomForestClassifier(
                n_estimators=300,
                min_samples_leaf=3,
                max_features="sqrt",
                random_state=seed,
                n_jobs=1,
            ),
        ),
        "extra": (
            0.15,
            ExtraTreesClassifier(
                n_estimators=300, min_samples_leaf=3, random_state=seed, n_jobs=1
            ),
        ),
        "hist": (
            0.15,
            HistGradientBoostingClassifier(
                max_iter=300, learning_rate=0.05, random_state=seed
            ),
        ),
        "xgb": (
            0.15,
            XGBClassifier(
                n_estimators=300,
                learning_rate=0.05,
                max_depth=6,
                subsample=0.7,
                colsample_bytree=0.7,
                random_state=seed,
                n_jobs=1,
            ),
        ),
        "gb": (
            0.10,
            GradientBoostingClassifier(
                n_estimators=150, learning_rate=0.05, subsample=0.7, random_state=seed
            ),
        ),
        "svc": (
            0.10,
            make_pipeline(
                StandardScaler(),
                SVC(
                    kernel="rbf", gamma=0.05, C=10, probability=True, random_state=seed
                ),
            ),
        ),
        "mlp": (
            0.10,
            make_pipeline(
                StandardScaler(),
                MLPClassifier(
                    hidden_layer_sizes=(64, 32), max_iter=500, random_state=seed
                ),
            ),
        ),
        "tree": (
            0.05,
            DecisionTreeClassifier(
                max_leaf_nodes=60, min_samples_leaf=5, random_state=seed
            ),
        ),
    }


def refit(t, meta, models):
    """Produce train-only paired scores from the supplied outer split and separate selection roster."""
    from .replay import split_checks

    mode = meta["mode"]
    split_checks(t, mode)
    features = meta["feature_sets"]
    require(set(features) == set(models), "Each model needs a declared feature set")
    if mode == "directional":
        require(
            set(features["downstream"]) < set(features["augmented"]),
            "Augmentation must preserve baseline features",
        )
    fields = sorted({key for names in features.values() for key in names})
    forbidden = {
        "outcome",
        "event_id",
        "block",
        "cell_id",
        "fold",
        "role",
        "link_id",
        "downstream_time",
        "upstream_time",
        "source_record",
        "observation",
        *models,
    }
    require(
        fields and not set(fields).intersection(forbidden) and set(fields) <= set(t),
        "Invalid refit features",
    )
    require(
        all(names and len(names) == len(set(names)) for names in features.values()),
        "Duplicate or empty feature list",
    )
    require(
        not set(models).intersection(t.columns),
        "Do not mix supplied scores with a refit",
    )
    require(np.isfinite(t[fields].to_numpy(dtype=float)).all(), "Incomplete predictors")
    require(
        t.groupby(["event_id", "cell_id"])[fields].nunique().eq(1).all().all(),
        "Predictors vary across rosters",
    )
    require(
        meta.get("unfitted_inputs") is True,
        "Supply original features, before learned scaling or imputation",
    )
    if mode == "legacy":
        require(
            meta.get("existing_archived_targets") is True,
            "Refit only the original, supplied internal labels",
        )
    out = t.copy()
    member_columns = []
    for fold, part in t.groupby("fold"):
        train = part.role == "fit"
        y = part.loc[train, "outcome"].values
        require(set(y) == {0, 1}, "Both classes required in each training set")
        seed = int(meta.get("seed", C["seed"]))
        for key in models:
            x = part[features[key]].to_numpy(dtype=float)
            learners = (
                original_members(seed)
                if mode == "legacy"
                else {
                    "linear": (
                        1.0,
                        make_pipeline(
                            StandardScaler(),
                            LogisticRegression(
                                solver="newton-cg", max_iter=2000, random_state=seed
                            ),
                        ),
                    )
                }
            )
            total = sum(w for w, _ in learners.values())
            require(np.isclose(total, 1.0), "Invalid aggregation weights")
            combined = np.zeros((~train).sum())
            for name, (weight, learner) in learners.items():
                with threadpool_limits(limits=1), warnings.catch_warnings():
                    warnings.simplefilter("error", ConvergenceWarning)
                    try:
                        learner.fit(x[train], y)
                    except ConvergenceWarning as exc:
                        raise ValueError(
                            f"Excluded experiment after nonconvergence of {name} in fold {fold}, {key}"
                        ) from exc
                    score = learner.predict_proba(x[~train])[:, 1]
                combined += weight * score
                if key == "guarded":
                    col = "member_" + name
                    require(col not in t, "Ambiguous member columns")
                    out.loc[part.index[~train], col] = score
                    if col not in member_columns:
                        member_columns.append(col)
            out.loc[part.index[~train], key] = combined
    return out, member_columns
