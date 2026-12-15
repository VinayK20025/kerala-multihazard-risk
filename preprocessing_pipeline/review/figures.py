"""Semantically labelled reviewer figures with measured denominators and original sources."""

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pymupdf as pdf
from matplotlib.colors import ListedColormap
from matplotlib.lines import Line2D

from ..research.core import canvas
from .base import (
    OUT,
    REPORT,
    aligned,
    atomic,
    np,
    pd,
    read,
    require,
    res,
    save,
)

TEAL = "#00746f"
NAVY = "#16344c"
ORANGE = "#c6532b"
GREY = "#59717b"
NAMES = {
    "nrsc_2018": "NRSC 2018",
    "nrsc_2019": "NRSC 2019",
    "nrsc_2020": "NRSC 2020",
    "crowd_2018": "Crowd map 2018",
    "gsi_map_2018": "GSI map 2018",
    "ksdma_2019": "KSDMA 2019",
    "gfd_union": "GFD union",
    "dans_kerala_landslide_inventory": "DANS inventory",
    "gsi_landslide_inventory": "GSI inventory",
    "firms": "FIRMS",
    "mcd64": "MCD64",
}


def start(title, subtitle):
    fig = plt.figure(figsize=(11.8, 7.2))
    fig.text(0.055, 0.923, title, weight="bold", color=NAVY, fontsize=19)
    fig.text(0.055, 0.877, subtitle, fontsize=11, color=GREY)
    return fig


def finish(fig, key, note, table):
    fig.text(0.055, 0.06, note, fontsize=9.4, color=GREY, linespacing=1.5)
    fig.text(
        0.945,
        0.024,
        f"KERALA    /    REVIEW  {key}",
        fontsize=9,
        weight="bold",
        color=TEAL,
        ha="right",
    )
    for ext in ["png", "pdf"]:
        with atomic(OUT / "figures" / f"{key}.{ext}") as tmp:
            fig.savefig(tmp, dpi=300, facecolor="white")
    row = {
        "figure": key,
        "title": fig.texts[0].get_text(),
        "subtitle": fig.texts[1].get_text(),
        "caption": note.replace("\n", " "),
        "evidence": table,
    }
    plt.close(fig)
    return row


def chart(fig, rect):
    ax = fig.add_axes(rect)
    ax.spines[["left", "right", "top"]].set_visible(False)
    ax.spines["bottom"].set_color("#c6d1dc")
    ax.tick_params(length=0, pad=8, colors=NAVY)
    ax.grid(axis="x", color="#dbe4e6", lw=0.8)
    ax.set_axisbelow(True)
    return ax


def legacy():
    t = pd.read_csv(OUT / "original_metrics.csv")
    y = np.arange(len(t))
    fig = start(
        "Fold 0 and five-fold means are different statistics",
        "Original classification study   /   Transcribed from Table E6 and Section 5.2 of the supplied paper",
    )
    ax = chart(fig, [0.205, 0.245, 0.705, 0.555])
    ax.scatter(
        t.fold0_auc, y - 0.12, color=ORANGE, marker="D", s=46, label="Fold 0 only"
    )
    ax.errorbar(
        t.five_fold_mean,
        y + 0.12,
        xerr=t.five_fold_sd,
        fmt="o",
        color=TEAL,
        capsize=4,
        lw=2,
        label="Five-fold mean ± reported SD",
    )
    ax.set_yticks(y, t.hazard.str.replace("_", " ").str.capitalize())
    ax.invert_yaxis()
    ax.set_xlim(0.60, 1.0)
    ax.legend(loc="lower left", frameon=False, bbox_to_anchor=(0, 1.015), ncol=2)
    ax.set_xlabel("Reported ROC AUC", labelpad=9)
    return finish(
        fig,
        "R1",
        "The paper reports 0.960 for coastal erosion in fold 0 and 0.938 across five folds. Raw predictions are unavailable.\nThe current assessment does not use this classifier. No ROC curves were reconstructed from summary values.",
        "original_metrics.csv",
    )


def observed():
    t = (
        pd.read_csv(OUT / "presence_diagnostics.csv")
        .query("method=='consensus'")
        .copy()
    )
    t["name"] = t.source.map(NAMES)
    fig = start(
        "Recorded locations and local score ranks",
        "Mean percentile among mapped cells compared with land in the same 25 km block",
    )
    y = np.arange(len(t))
    ax = chart(fig, [0.214, 0.22, 0.657, 0.553])
    ax.axvline(0.5, ls="--", color=GREY, lw=1)
    for i, r in enumerate(t.itertuples()):
        color = {"flood": "#1975a6", "landslide": TEAL, "wildfire": ORANGE}[r.hazard]
        ax.plot([r.low, r.high], [i, i], color=color, lw=2.2)
        ax.scatter(r.within_block_percentile, i, c=color, s=41)
        ax.text(
            1.02,
            i,
            f"{r.mapped_cells:,}",
            va="center",
            color=NAVY,
            transform=ax.get_yaxis_transform(),
        )
    ax.set_yticks(y, t.name)
    ax.set_xlim(0.25, 0.95)
    ax.invert_yaxis()
    ax.set_xlabel("Area-weighted midrank within a block", labelpad=10)
    ax.text(1.02, 1.035, "Cells", weight="bold", color=NAVY, transform=ax.transAxes)
    ax.legend(
        handles=[
            Line2D([0], [0], color=c, lw=4, label=l)
            for c, l in [("#1975a6", "Flood"), (TEAL, "Landslide"), (ORANGE, "Fire")]
        ],
        ncol=3,
        loc="lower left",
        bbox_to_anchor=(0, 1.005),
        frameon=False,
    )
    return finish(
        fig,
        "R2",
        "Bars give the 2.5th to 97.5th percentiles under spatial block resampling. The dashed line marks a rank of 0.5.\nSources can overlap and have different observation footprints. Unmapped locations are background with unknown event status.",
        "presence_diagnostics.csv",
    )


def coast():
    summary = pd.read_csv(OUT / "coastal_matched.csv")
    summary = summary[
        (summary.q == 0.9) & (summary.population_weight.fillna(0.5) == 0.5)
    ]
    order = ["published_mean", "within_support_rank", "maximum", "geometric", "ordered"]
    y = np.arange(len(order))
    fig = start(
        "Adding coastal inundation changes hotspot membership",
        "The same 4,344 cells support both assessments. Both apply a 90th percentile cutoff within that footprint.",
    )
    ax = chart(fig, [0.234, 0.23, 0.665, 0.55])
    for delta, metric, color in [
        (-0.175, "susceptibility", TEAL),
        (0.175, "priority", ORANGE),
    ]:
        v = summary[summary.metric == metric].set_index("method").loc[order].retained
        ax.barh(
            y + delta, 100 * v, height=0.305, color=color, label=metric.capitalize()
        )
        for i, k in enumerate(v):
            ax.text(k * 100 + 1, i + delta, f"{k:.1%}", va="center", color=NAVY)
    ax.set_yticks(
        y,
        [
            "Mean of scores",
            "Mean of ranks",
            "Maximum",
            "Geometric mean",
            "Ordered mean",
        ],
    )
    ax.set_xlim(0, 110)
    ax.set_xticks(np.arange(0, 101, 20))
    ax.set_xlabel("Share of original upper-decile cells retained (%)", labelpad=10)
    ax.invert_yaxis()
    ax.legend(loc="lower left", frameon=False, ncol=2, bbox_to_anchor=(0, 1.005))
    return finish(
        fig,
        "R3",
        "Four inland scores form the comparison baseline. The fifth score represents coastal terrain connectivity.\nPriority uses susceptibility rank multiplied by the equal blend of population and built-cover ranks. All ranks are refitted locally.",
        "coastal_matched.csv",
    )


def priority(g):
    fig = start(
        "Relative susceptibility and exposure priority",
        "Inland comparison   /   250 m grid   /   UTM zone 43N   /   Grey land lacks joint coverage",
    )
    x = aligned(g, res(6) / "composite.parquet", ["inland_mean"]).inland_mean
    priority = aligned(g, res(12) / "priority.parquet", ["product", "exposure"])
    z = priority["product"]
    for i, (title, v) in enumerate(
        [
            ("Susceptibility rank", x.where(z.notna()).rank(pct=True)),
            ("Population and built ranks", priority.exposure),
            ("Relative priority", z),
            ("Priority upper decile", (z >= z.quantile(0.9)).where(z.notna())),
        ]
    ):
        ax = fig.add_axes([0.047 + 0.231 * i, 0.21, 0.211, 0.58])
        ax.set_title(title, fontsize=11, color=NAVY, pad=7)
        ax.imshow(
            canvas(g, 1), cmap=ListedColormap(["#d5dadd"]), interpolation="nearest"
        )
        cmap = "viridis" if i < 3 else ListedColormap(["#f2eddb", ORANGE])
        im = ax.imshow(
            canvas(g, v.astype(float)),
            vmin=0,
            vmax=1,
            cmap=cmap,
            interpolation="nearest",
        )
        ax.set_axis_off()
        ax.annotate(
            "N",
            (1080, 330),
            xytext=(1080, 100),
            ha="center",
            fontsize=8,
            color=NAVY,
            arrowprops={"arrowstyle": "<-", "color": NAVY},
        )
        ax.plot([45, 445], [1960, 1960], lw=1.5, color=NAVY)
        ax.text(245, 1930, "100 km", color=NAVY, ha="center", fontsize=8)
        bar = fig.colorbar(
            im,
            cax=fig.add_axes([0.077 + 0.231 * i, 0.19, 0.15, 0.013]),
            orientation="horizontal",
        )
        bar.ax.tick_params(labelsize=8, length=0)
        if i == 3:
            bar.set_ticks([0.25, 0.75], labels=["Other", "Selected"])
    return finish(
        fig,
        "R4",
        "The priority index multiplies susceptibility rank by the mean of population and built-cover ranks.\nThe assessment excludes hospital accessibility, vulnerability and cascade factors. Relative priority does not estimate loss.",
        "results/12_potential_risk/priority.parquet",
    )


def run(g):
    plt.rcParams.update(
        {"font.family": "DejaVu Sans", "axes.labelcolor": NAVY, "pdf.fonttype": 42}
    )
    rows = [legacy(), observed(), coast(), priority(g)]
    save(OUT / "figure_index.csv", pd.DataFrame(rows))
    book = pdf.open()
    for r in rows:
        with pdf.open(OUT / "figures" / (r["figure"] + ".pdf")) as page:
            require(
                r["title"][:20] in page[0].get_text(), "Caption does not match figure"
            )
            book.insert_pdf(page)
    book.set_toc([[1, r["title"], i + 1] for i, r in enumerate(rows)])
    with atomic(REPORT / "REVIEW_FIGURES.pdf") as tmp:
        book.save(tmp, garbage=4, deflate=True)
    book.close()


if __name__ == "__main__":
    from .base import G

    run(read(G))
