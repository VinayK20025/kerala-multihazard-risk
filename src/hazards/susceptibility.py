"""Spatially validated susceptibility modelling utilities (sampling, models, metrics, calibration, ensembles)."""
from __future__ import annotations

import warnings
from typing import Any, Callable

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.ensemble import ExtraTreesClassifier, RandomForestClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, balanced_accuracy_score, brier_score_loss, f1_score,
                             log_loss, precision_score, recall_score, roc_auc_score)
from sklearn.model_selection import GroupKFold, KFold, RandomizedSearchCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.svm import SVC

try:  # optional boosters; absence is reported rather than silently substituted
    from xgboost import XGBClassifier
except ImportError:  # pragma: no cover
    XGBClassifier = None
try:
    from lightgbm import LGBMClassifier
except ImportError:  # pragma: no cover
    LGBMClassifier = None
try:
    from catboost import CatBoostClassifier
except ImportError:  # pragma: no cover
    CatBoostClassifier = None


def block_ids(x: np.ndarray, y: np.ndarray, block_m: float) -> np.ndarray:
    """Integer id of the square spatial block containing each coordinate."""
    bx = np.floor((np.asarray(x) - np.min(x)) / block_m).astype(np.int64)
    by = np.floor((np.asarray(y) - np.min(y)) / block_m).astype(np.int64)
    return bx * 100_000 + by


def holdout_blocks(blocks: np.ndarray, y: np.ndarray, positive_share: float = 0.2, seed: int = 42) -> np.ndarray:
    """Boolean test mask: whole blocks are held out until they hold >= positive_share of positives and negatives."""
    rng = np.random.default_rng(seed)
    unique = rng.permutation(np.unique(blocks))
    pos_total, neg_total = (y == 1).sum(), (y == 0).sum()
    test = np.zeros(len(y), dtype=bool)
    for b in unique:
        test |= blocks == b
        if (test & (y == 1)).sum() >= positive_share * pos_total and (test & (y == 0)).sum() >= positive_share * neg_total:
            break
    return test


def model_zoo(seed: int = 42, pos_weight: float = 1.0, n_jobs: int = -1) -> dict[str, Any]:
    zoo: dict[str, Any] = {
        "Logistic Regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000, class_weight="balanced", C=1.0)),
        "Random Forest": RandomForestClassifier(n_estimators=300, min_samples_leaf=5, max_features="sqrt",
                                                class_weight="balanced_subsample", n_jobs=n_jobs, random_state=seed),
        "Extra Trees": ExtraTreesClassifier(n_estimators=300, min_samples_leaf=5, max_features="sqrt",
                                            class_weight="balanced_subsample", n_jobs=n_jobs, random_state=seed),
        "SVM (RBF)": make_pipeline(StandardScaler(), SVC(kernel="rbf", C=1.0, gamma="scale", probability=True,
                                                         class_weight="balanced", random_state=seed)),
    }
    if XGBClassifier is not None:
        zoo["XGBoost"] = XGBClassifier(n_estimators=300, max_depth=4, learning_rate=0.05, subsample=0.8,
                                       colsample_bytree=0.8, scale_pos_weight=pos_weight, eval_metric="logloss",
                                       tree_method="hist", n_jobs=n_jobs, random_state=seed, verbosity=0)
    if LGBMClassifier is not None:
        zoo["LightGBM"] = LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=15, subsample=0.8,
                                         subsample_freq=1, colsample_bytree=0.8, class_weight="balanced",
                                         n_jobs=n_jobs, random_state=seed, verbose=-1)
    if CatBoostClassifier is not None:
        zoo["CatBoost"] = CatBoostClassifier(iterations=300, depth=5, learning_rate=0.05, auto_class_weights="Balanced",
                                             random_seed=seed, verbose=0, thread_count=n_jobs)
    return zoo


def metrics(y: np.ndarray, p: np.ndarray, thr: float = 0.5) -> dict[str, float]:
    y = np.asarray(y)
    p = np.clip(np.asarray(p, dtype=float), 1e-6, 1 - 1e-6)
    pred = (p >= thr).astype(int)
    out = {"roc_auc": np.nan, "pr_auc": np.nan}
    if len(np.unique(y)) == 2:
        out["roc_auc"] = roc_auc_score(y, p)
        out["pr_auc"] = average_precision_score(y, p)
    out.update({
        "precision": precision_score(y, pred, zero_division=0), "recall": recall_score(y, pred, zero_division=0),
        "f1": f1_score(y, pred, zero_division=0), "balanced_accuracy": balanced_accuracy_score(y, pred),
        "brier": brier_score_loss(y, p), "log_loss": log_loss(y, p, labels=[0, 1]),
        "prevalence": float(y.mean()), "n": int(len(y)),
    })
    return out


def cv_predictions(model, X: pd.DataFrame, y: np.ndarray, groups: np.ndarray | None, n_splits: int = 5,
                   seed: int = 42) -> tuple[np.ndarray, list[dict[str, float]]]:
    """Out-of-fold probabilities. groups=None gives a random split (used only to quantify spatial leakage)."""
    splitter = GroupKFold(n_splits=n_splits) if groups is not None else KFold(n_splits=n_splits, shuffle=True, random_state=seed)
    oof = np.full(len(y), np.nan)
    folds = []
    split_iter = splitter.split(X, y, groups) if groups is not None else splitter.split(X, y)
    for k, (tr, te) in enumerate(split_iter):
        m = clone(model)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            m.fit(X.iloc[tr], y[tr])
        oof[te] = m.predict_proba(X.iloc[te])[:, 1]
        if len(np.unique(y[te])) == 2:
            folds.append({"fold": k, **metrics(y[te], oof[te])})
    return oof, folds


class Calibrator:
    """Platt (sigmoid) or isotonic calibration on held-out predictions."""

    def __init__(self, method: str = "sigmoid"):
        self.method = method

    def fit(self, p: np.ndarray, y: np.ndarray) -> "Calibrator":
        p = np.clip(p, 1e-6, 1 - 1e-6)
        if self.method == "isotonic":
            self.m_ = IsotonicRegression(out_of_bounds="clip", y_min=1e-6, y_max=1 - 1e-6).fit(p, y)
        else:
            self.m_ = LogisticRegression(C=1e6, max_iter=1000).fit(np.log(p / (1 - p)).reshape(-1, 1), y)
        return self

    def predict(self, p: np.ndarray) -> np.ndarray:
        p = np.clip(p, 1e-6, 1 - 1e-6)
        if self.method == "isotonic":
            return self.m_.predict(p)
        return self.m_.predict_proba(np.log(p / (1 - p)).reshape(-1, 1))[:, 1]


def calibrate_oof(oof: np.ndarray, y: np.ndarray, groups: np.ndarray, method: str, n_splits: int = 5) -> np.ndarray:
    """Cross-fitted calibration so calibrated OOF scores never use their own labels."""
    out = np.full(len(y), np.nan)
    for tr, te in GroupKFold(n_splits=n_splits).split(oof, y, groups):
        if len(np.unique(y[tr])) < 2:
            out[te] = oof[te]
            continue
        out[te] = Calibrator(method).fit(oof[tr], y[tr]).predict(oof[te])
    return out


def soft_vote(probs: dict[str, np.ndarray], weights: dict[str, float] | None = None) -> np.ndarray:
    names = list(probs)
    w = np.array([1.0 if weights is None else weights[n] for n in names], dtype=float)
    w = w / w.sum()
    return np.sum([wi * probs[n] for wi, n in zip(w, names)], axis=0)


def validation_weights(cv_table: pd.DataFrame, names: list[str], metric: str = "pr_auc") -> dict[str, float]:
    """Non-negative weights from cross-validated skill above chance (prevalence for PR-AUC, 0.5 for ROC-AUC)."""
    base = cv_table.set_index("model")
    skill = {n: max(float(base.loc[n, metric]) - (float(base.loc[n, "prevalence"]) if metric == "pr_auc" else 0.5), 1e-3)
             for n in names}
    return skill


def tune(model, space: dict[str, list], X: pd.DataFrame, y: np.ndarray, groups: np.ndarray, *, n_iter: int = 8,
         n_splits: int = 5, seed: int = 42, scoring: str = "average_precision") -> tuple[Any, pd.DataFrame]:
    search = RandomizedSearchCV(model, space, n_iter=n_iter, cv=GroupKFold(n_splits=n_splits), scoring=scoring,
                                random_state=seed, n_jobs=1, refit=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        search.fit(X, y, groups=groups)
    res = pd.DataFrame(search.cv_results_)
    return search.best_estimator_, res


def reliability_table(y: np.ndarray, p: np.ndarray, bins: int = 10) -> pd.DataFrame:
    edges = np.quantile(p, np.linspace(0, 1, bins + 1))
    edges[0], edges[-1] = -np.inf, np.inf
    idx = np.clip(np.digitize(p, np.unique(edges)[1:-1]), 0, None)
    df = pd.DataFrame({"bin": idx, "p": p, "y": y}).groupby("bin").agg(mean_predicted=("p", "mean"),
                                                                       observed_fraction=("y", "mean"), n=("y", "size"))
    return df.reset_index()


def sample_cells(valid: np.ndarray, rng: np.random.Generator, n: int) -> tuple[np.ndarray, np.ndarray]:
    rows, cols = np.nonzero(valid)
    if len(rows) > n:
        pick = rng.choice(len(rows), n, replace=False)
        rows, cols = rows[pick], cols[pick]
    return rows, cols
