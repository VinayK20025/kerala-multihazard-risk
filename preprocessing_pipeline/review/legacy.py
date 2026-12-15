"""Read the supplied paper as provenance for discrepancies, never as new observations."""

import re
from pathlib import Path

import pymupdf as pdf

from .base import OUT, M, pd, require, save, sha

RULES = [
    (
        "flood",
        "Sentinel-1 change and slope, GFD, JRC water seasonality and permanent-water exclusion",
        "Nonflood proximity, elevation and water exclusion",
        "dist_river",
        "slope | elev | inherited GFD slope mask",
        "No target constructed. Slope, relative elevation and distance to river tested separately.",
    ),
    (
        "landslide",
        "Optical vegetation loss, slope and built-cover exclusion",
        "No mapped scar, nearby positive and slope floor",
        "slope | lulc | ndvi | ndvi_p10",
        "slope | lulc | ndvi",
        "No scar target constructed. Terrain and relief excluded jointly and individually.",
    ),
    (
        "coastal_flood",
        "Flood rule plus shoreline distance and elevation",
        "Nonflood, coastal distance and elevation",
        "dist_coast | elev | dist_river",
        "inherited flood rules | slope | elev | dist_coast",
        "Separate connected terrain score. Compare four and five hazards on identical support.",
    ),
    (
        "coastal_erosion",
        "Optical water change, net erosion and coastal buffer",
        "Both erosion and accretion below tolerance inside buffer",
        "dist_coast | ndwi",
        "dist_coast | modified water index",
        "Index withheld. Historical transects only.",
    ),
    (
        "drought",
        "2016 vegetation condition based on multi-year extrema",
        "High vegetation condition in 2016 and 2012",
        "ndvi | ndvi_p10 | ndwi | ndbi",
        "ndvi time series",
        "Published deficit frequency and water balance replace proxy.",
    ),
    (
        "wildfire",
        "Proximity to VIIRS fire detections at class 7 or higher",
        "Burnable vegetation with no qualifying detection",
        "lulc",
        "lulc | fire detections",
        "Fuel omission tested. Fire inventories reserved as references.",
    ),
]
NAMES = [
    "flood",
    "landslide",
    "coastal_flood",
    "coastal_erosion",
    "drought",
    "wildfire",
]


def parse_legacy(e6, cv, k12):
    pattern = r"(Coastal flood|Coastal erosion|Flood|Landslide|Drought|Wildfire) (0\.\d+) (0\.\d+) (0\.\d+) (0\.\d+) (\d+) (\d+)"
    records = []
    for h, auc, t, sens, fpr, pos, p in re.findall(pattern, e6):
        label = h.lower().replace(" ", "_")
        # Reported mean and SD are distinct manuscript statistics, not recomputed estimates.
        m = re.search(
            r"(?<!coastal )\b"
            + re.escape(h)
            + r"\b.{0,100}?\b(0\.\d{3})\s*±\s*(0\.\d{3})",
            cv,
            flags=re.IGNORECASE,
        )
        require(m is not None, f"Cannot reconcile {h}")
        records.append(
            {
                "hazard": label,
                "fold0_auc": float(auc),
                "five_fold_mean": float(m[1]),
                "five_fold_sd": float(m[2]),
                "reported_threshold": float(t),
                "selection_sample": "not established",
                "reported_tpr": float(sens),
                "reported_fpr": float(fpr),
                "reported_positive_count": int(pos),
                "predictors": int(p),
                "status": "manuscript transcription only, no row-level replay",
            }
        )
    require(
        sorted(r["hazard"] for r in records) == sorted(NAMES), "Incomplete Table E6"
    )
    district = [
        {
            "district_as_printed": k,
            "reported_mean": float(a),
            "reported_maximum": float(b),
            "support": "Table K12 unit summary, printed precision, unverified aggregation",
        }
        for k, a, b in re.findall(
            r"([A-Za-z]+) (0\.\d{3}) ([01]\.\d{3})", k12.split("Appendix L")[0]
        )
    ]
    require(
        len(district) == len({r["district_as_printed"] for r in district}) == 14,
        "Incomplete Table K12",
    )
    return pd.DataFrame(records), pd.DataFrame(district)


def run(folder):
    source = pd.read_csv(M.parent / "RESEARCH_DOCUMENT_INPUTS.csv").set_index(
        "document_role"
    )

    def find(role):
        r = source.loc[role]
        for path in [folder / r.filename, folder / Path(r.filename).stem / r.filename]:
            if path.exists() and sha(path) == r.sha256:
                return path
        raise FileNotFoundError(
            f"Provide the recorded {role} PDF under --documents DIR"
        )

    with pdf.open(find("reviewer_report")) as doc:
        t = "\n".join(p.get_text() for p in doc)
        nums = list(map(int, re.findall(r"(?m)^(\d+)\. ", t)))
        require(
            nums == list(range(1, 11)) + list(range(1, 17)), "Review numbering changed"
        )
    with pdf.open(find("manuscript")) as doc:

        def p(n):
            return " ".join(doc[n - 1].get_text().split())

        # Sentence spanning pages 33 and 34 has an intervening figure caption.
        cv = (
            p(33).split("0.702 to 0.938.")[-1].split("wildfire,")[0]
            + " wildfire, "
            + p(34).split("fire conf")[-1]
        )
        fold, district = parse_legacy(p(59), cv, p(63))
        require(
            "10 of the 14" in p(42) and "Table ??" in p(44),
            "Manuscript version mismatch",
        )
        require("1.431" in p(38) and "1.425" in p(38), "Pair discrepancy missing")
        require(
            "INDOFLOODS" in p(25) and "Wayanad" in p(25), "Validation source changed"
        )
        require(
            "5.12 Cascade-Weight Sensitivity" in p(42),
            "Check the revised manuscript cross-reference",
        )
        save(OUT / "original_metrics.csv", fold)
        save(OUT / "original_k12.csv", district)
        save(
            OUT / "rule_dependencies.csv",
            pd.DataFrame(
                RULES,
                columns=[
                    "hazard",
                    "positive_dependencies",
                    "negative_dependencies",
                    "reported_exclusions",
                    "direct_or_inherited_inputs",
                    "current_action",
                ],
            ),
        )
        save(
            OUT / "manuscript_checks.json",
            {
                "documents": source.sha256.to_dict(),
                "table_k12_printed_ones": int((district.reported_maximum == 1).sum()),
                "section_5_11_claim": 10,
                "units_reported": 1714,
                "reference_error": "Section 5.12 is cascade sensitivity. Replace leakage reference with the paired tests.",
                "fold0_source": "Table E6 p.59",
                "mean_source": "Section 5.2 pp.33-34",
                "threshold_source": "unknown",
                "old_basin_lift": [1.431, 1.425],
                "old_pairs": 27,
                "possible_ordered_pairs": 30,
                "old_counts": "no paired raw units, cause of omitted pairs unverified",
                "old_fold_assignment": "Phase II fold_candidate is a proposed partition only",
                "ai_statement": "p.52 repeats competing-interest language. Requires authors and standalone form.",
                "table_reference": "Unresolved reference on p.44. The revised six-row table includes wildfire.",
            },
        )


if __name__ == "__main__":
    run(Path.home() / "Downloads")
