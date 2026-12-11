"""Model evaluation figures shared by the modelling and validation notebooks."""
from __future__ import annotations

from typing import Mapping

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from sklearn.metrics import ConfusionMatrixDisplay, auc, precision_recall_curve, roc_curve

from src.hazards.susceptibility import reliability_table

PALETTE = sns.color_palette("tab10", 12)


def roc_pr(y: np.ndarray, probs: Mapping[str, np.ndarray], title: str):
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.3))
    for i, (name, p) in enumerate(probs.items()):
        fpr, tpr, _ = roc_curve(y, p)
        pr, rc, _ = precision_recall_curve(y, p)
        axes[0].plot(fpr, tpr, color=PALETTE[i], label=f"{name} (AUC {auc(fpr, tpr):.2f})", lw=1.6)
        axes[1].plot(rc, pr, color=PALETTE[i], label=name, lw=1.6)
    axes[0].plot([0, 1], [0, 1], "k--", lw=0.8)
    axes[0].set_xlabel("False positive rate"); axes[0].set_ylabel("True positive rate"); axes[0].set_title("ROC", loc="left")
    axes[0].legend(fontsize=7, loc="lower right")
    axes[1].axhline(float(np.mean(y)), color="k", ls="--", lw=0.8, label=f"prevalence {np.mean(y):.2f}")
    axes[1].set_xlabel("Recall"); axes[1].set_ylabel("Precision"); axes[1].set_title("Precision-recall", loc="left")
    axes[1].legend(fontsize=7, loc="upper right")
    fig.suptitle(title, x=0.01, ha="left", fontweight="bold")
    return fig


def calibration_plot(y: np.ndarray, probs: Mapping[str, np.ndarray], title: str, bins: int = 8):
    fig, ax = plt.subplots(figsize=(6.2, 5.6))
    ax.plot([0, 1], [0, 1], "k--", lw=0.8, label="perfect")
    for i, (name, p) in enumerate(probs.items()):
        t = reliability_table(y, np.asarray(p), bins)
        ax.plot(t.mean_predicted, t.observed_fraction, "o-", color=PALETTE[i], label=name, lw=1.4, ms=4)
    ax.set_xlabel("Mean predicted score"); ax.set_ylabel("Observed positive fraction (sample)")
    ax.set_title(title, loc="left"); ax.legend(fontsize=7)
    return fig


def confusion_grid(y: np.ndarray, probs: Mapping[str, np.ndarray], thresholds: Mapping[str, float], title: str, ncols: int = 4):
    n = len(probs)
    nrows = int(np.ceil(n / ncols))
    fig, axes = plt.subplots(nrows, ncols, figsize=(3.4 * ncols, 3.2 * nrows))
    axes = np.atleast_1d(axes).ravel()
    for ax, (name, p) in zip(axes, probs.items()):
        pred = (np.asarray(p) >= thresholds[name]).astype(int)
        ConfusionMatrixDisplay.from_predictions(y, pred, ax=ax, colorbar=False, cmap="Blues", display_labels=["bg", "event"])
        ax.set_title(f"{name}\nthr={thresholds[name]:.2f}", fontsize=8)
    for ax in axes[n:]:
        ax.axis("off")
    fig.suptitle(title, x=0.01, ha="left", fontweight="bold")
    fig.tight_layout()
    return fig


def metric_bars(table: pd.DataFrame, metrics_cols: list[str], title: str):
    t = table.set_index("model")[metrics_cols]
    fig, ax = plt.subplots(figsize=(1.6 * len(metrics_cols) + 4, 0.5 * len(t) + 2))
    sns.heatmap(t, annot=True, fmt=".3f", cmap="YlGnBu", ax=ax, cbar=False)
    ax.set_ylabel(""); ax.set_title(title, loc="left")
    return fig
