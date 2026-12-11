"""End-to-end comparative modelling study: tuning, spatial CV, calibration, ensembles and blocked hold-out test."""
from __future__ import annotations

import time
import warnings
from typing import Any

import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.metrics import precision_recall_curve

from src.hazards.susceptibility import (Calibrator, calibrate_oof, cv_predictions, metrics, model_zoo, soft_vote, tune,
                                        validation_weights)

SPACES = {
    "Random Forest": {"n_estimators": [200, 300, 500], "max_depth": [None, 8, 12, 20], "min_samples_leaf": [2, 5, 10, 20],
                      "max_features": ["sqrt", 0.3, 0.5]},
    "XGBoost": {"max_depth": [3, 4, 6], "learning_rate": [0.03, 0.05, 0.1], "n_estimators": [200, 300, 500],
                "subsample": [0.7, 0.8, 1.0], "colsample_bytree": [0.6, 0.8, 1.0], "min_child_weight": [1, 5, 10]},
}
ENSEMBLE_MEMBERS = ["Random Forest", "XGBoost", "LightGBM", "CatBoost"]


def best_f1_threshold(y: np.ndarray, p: np.ndarray) -> float:
    prec, rec, thr = precision_recall_curve(y, p)
    f1 = 2 * prec[:-1] * rec[:-1] / np.maximum(prec[:-1] + rec[:-1], 1e-12)
    return float(thr[int(np.nanargmax(f1))]) if len(thr) else 0.5


def run_study(X: pd.DataFrame, y: np.ndarray, groups: np.ndarray, test: np.ndarray, *, seed: int = 42, n_splits: int = 5,
              tune_models: tuple[str, ...] = ("Random Forest", "XGBoost"), n_iter: int = 6, log=print) -> dict[str, Any]:
    tr = ~test
    Xtr, ytr, gtr = X.loc[tr].reset_index(drop=True), y[tr], groups[tr]
    Xte, yte = X.loc[test].reset_index(drop=True), y[test]
    pos_weight = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))
    zoo = model_zoo(seed, pos_weight)

    tuning, tuned = {}, {}
    for name in tune_models:
        if name in zoo and name in SPACES:
            t0 = time.time()
            best, res = tune(zoo[name], SPACES[name], Xtr, ytr, gtr, n_iter=n_iter, n_splits=n_splits, seed=seed)
            zoo[name] = clone(best)
            tuning[name] = res
            tuned[name] = best.get_params()
            log(f"tuned {name} in {time.time() - t0:.0f}s (best spatial-CV PR-AUC {res.mean_test_score.max():.3f})")

    rows_s, rows_r, folds, oof_s, oof_r = [], [], [], {}, {}
    for name, model in zoo.items():
        t0 = time.time()
        oof_s[name], f = cv_predictions(model, Xtr, ytr, gtr, n_splits, seed)
        runtime = time.time() - t0
        oof_r[name], _ = cv_predictions(model, Xtr, ytr, None, n_splits, seed)
        rows_s.append({"model": name, "runtime_s": runtime, **metrics(ytr, oof_s[name])})
        rows_r.append({"model": name, **metrics(ytr, oof_r[name])})
        folds += [{"model": name, **row} for row in f]
        log(f"{name}: spatial ROC-AUC {rows_s[-1]['roc_auc']:.3f}, PR-AUC {rows_s[-1]['pr_auc']:.3f} | random ROC-AUC {rows_r[-1]['roc_auc']:.3f} ({runtime:.0f}s)")
    cv_spatial = pd.DataFrame(rows_s)
    cv_random = pd.DataFrame(rows_r)

    calib_rows, calibrated_oof, calib_method = [], {}, {}
    for name in zoo:
        best = None
        for method in ("sigmoid", "isotonic"):
            c = calibrate_oof(oof_s[name], ytr, gtr, method, n_splits)
            m = metrics(ytr, c)
            calib_rows.append({"model": name, "method": method, "brier": m["brier"], "log_loss": m["log_loss"], "roc_auc": m["roc_auc"]})
            if best is None or m["brier"] < best[1]:
                best = (method, m["brier"], c)
        calib_method[name], calibrated_oof[name] = best[0], best[2]
        calib_rows.append({"model": name, "method": "none", **{k: metrics(ytr, oof_s[name])[k] for k in ("brier", "log_loss", "roc_auc")}})
    calib_table = pd.DataFrame(calib_rows)

    members = [m for m in ENSEMBLE_MEMBERS if m in zoo]
    weights = validation_weights(cv_spatial, members, "pr_auc")
    ens_oof = {"Soft voting (equal)": soft_vote({m: calibrated_oof[m] for m in members}),
               "Soft voting (validation-weighted)": soft_vote({m: calibrated_oof[m] for m in members}, weights)}
    ens_rows = [{"model": k, "runtime_s": np.nan, **metrics(ytr, v)} for k, v in ens_oof.items()]
    cv_spatial_all = pd.concat([cv_spatial.assign(calibrated=False),
                                pd.DataFrame([{"model": f"{n} (calibrated)", "runtime_s": np.nan, **metrics(ytr, calibrated_oof[n])} for n in members]).assign(calibrated=True),
                                pd.DataFrame(ens_rows).assign(calibrated=True)], ignore_index=True)

    # hold-out blocks are touched only here
    fitted, test_raw, calibrators = {}, {}, {}
    for name, model in zoo.items():
        m = clone(model)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            m.fit(Xtr, ytr)
        fitted[name] = m
        test_raw[name] = m.predict_proba(Xte)[:, 1]
        calibrators[name] = Calibrator(calib_method[name]).fit(oof_s[name], ytr)
    test_cal = {n: calibrators[n].predict(test_raw[n]) for n in zoo}
    test_ens = {k: soft_vote({m: test_cal[m] for m in members}, w)
                for k, w in (("Soft voting (equal)", None), ("Soft voting (validation-weighted)", weights))}
    thresholds = {n: best_f1_threshold(ytr, calibrated_oof[n]) for n in members}
    thresholds.update({k: best_f1_threshold(ytr, v) for k, v in ens_oof.items()})
    test_rows = []
    for name in zoo:
        thr = best_f1_threshold(ytr, oof_s[name])
        test_rows.append({"model": name, "calibrated": False, "threshold": thr, **metrics(yte, test_raw[name], thr)})
    for name in members:
        test_rows.append({"model": f"{name} (calibrated)", "calibrated": True, "threshold": thresholds[name], **metrics(yte, test_cal[name], thresholds[name])})
    for k, v in test_ens.items():
        test_rows.append({"model": k, "calibrated": True, "threshold": thresholds[k], **metrics(yte, v, thresholds[k])})
    test_table = pd.DataFrame(test_rows)
    return {"zoo": zoo, "fitted_train": fitted, "tuning": tuning, "tuned_params": tuned, "cv_spatial": cv_spatial, "cv_random": cv_random,
            "cv_folds": pd.DataFrame(folds), "cv_all": cv_spatial_all, "calibration": calib_table, "calib_method": calib_method,
            "calibrators": calibrators, "weights": weights, "members": members, "oof_raw": oof_s, "oof_random": oof_r, "oof_cal": calibrated_oof,
            "oof_ens": ens_oof, "y_train": ytr, "g_train": gtr, "X_train": Xtr, "X_test": Xte, "y_test": yte, "test_raw": test_raw,
            "test_cal": test_cal, "test_ens": test_ens, "test_table": test_table, "thresholds": thresholds}
