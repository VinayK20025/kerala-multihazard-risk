"""Trace each review point to its implemented analysis and the limits on its interpretation."""

from .base import OUT, PRIOR, REPORT, load, pd, require, save


def crosswalk():
    original = pd.read_csv(PRIOR / "REVIEWERS.csv")
    rows = []

    def add(key, kind, evidence, action, limit):
        reviewer, number = key.split(".")
        item = original[
            (original.reviewer_id == reviewer)
            & (original.comment_number == int(number))
        ]
        require(len(item) == 1, key)
        rows.append(
            {
                "comment": key,
                "page": item.source_page.item(),
                "concern": item.scientific_concern.item(),
                "disposition": kind,
                "evidence": evidence,
                "implementation": action,
                "remaining": limit,
            }
        )

    add(
        "R1.1",
        "Missing original evidence",
        "presence_diagnostics.csv paired_observation_changes.csv validation_gates.csv",
        "Count scored records, capture, percentile of the mean and mean percentile. Compute paired spatial contrasts.",
        "No independent binary evaluation or original paired AUC. Section 5.12 describes another experiment.",
    )
    add(
        "R1.2",
        "Missing original evidence",
        "map_sources.csv map_cells.parquet location_sensitivity.csv",
        "Extract annual KSDMA maps and separate NRSC from crowdsourced records. Check confirmed absence and time exclusions.",
        "Original August polygons and July 2024 Wayanad inventory unverified. A year on a map cannot establish an event date.",
    )
    add(
        "R1.3",
        "Redesigned",
        "rule_dependencies.csv training_transforms.csv paired_observation_changes.csv",
        "Identify dependencies in both classes. Remove slope, river distance and other features on identical blocks.",
        "No fitted proxy labels. The historical classifier would require archived folds and paired predictions.",
    )
    add(
        "R1.4",
        "Missing original evidence",
        "original_metrics.csv figures/R1.pdf validation_gates.csv",
        "Distinguish fold 0 from reported means. Separate fit, threshold selection and test samples in the replay code.",
        "The sample used for the old Youden threshold cannot be recovered from aggregate results.",
    )
    add(
        "R1.5",
        "Missing original evidence",
        "pair_coverage.csv symmetric_lift.csv subbasin_cell_counts.csv",
        "Compute both conditional proportions, one symmetric lift, all four contingency counts and exclusions.",
        "Original basin counts and reasons for three omitted ordered pairs unknown. Chronological comparisons require dated links.",
    )
    add(
        "R1.6",
        "Implemented",
        "coastal_matched.csv score_scaling.csv exposure_weights.csv",
        "Reproduce priority from susceptibility, population and built cover alone. Compare coastal inclusion on identical cells.",
        "No vulnerability or response-delay score. The comparison is conditional on coastal coverage.",
    )
    add(
        "R1.7",
        "Implemented",
        "figure_index.csv figures/R4.pdf scoring_provenance.csv",
        "Check captions against figures, identify inputs by hash and show both susceptibility and aggregate priority.",
        "Replace old figure references during editing. No expected-loss map is supported.",
    )
    add(
        "R1.8",
        "Implemented",
        "table_4_hazards.csv manuscript_checks.json",
        "Generate a six-row assessment table with wildfire and an explicit withheld erosion row.",
        "Replace the unresolved table reference on page 44. New upper-decile area cannot replace an old VIIRS label area.",
    )
    add(
        "R1.9",
        "Implemented",
        "district_maxima_250m.csv original_k12.csv",
        "Recount printed K12 maxima and separately recompute current 250 m cell maxima by district.",
        "Historical 5 km unit assignments were not recovered. No new 5 km grid was generated.",
    )
    add(
        "R1.10",
        "Author action",
        "manuscript_checks.json",
        "Locate the duplicated disclosure on page 52.",
        "Authors must supply the actual AI disclosure and reconcile the standalone form.",
    )
    add(
        "R2.1",
        "Study evidence",
        "coastal_matched.csv climate_sensitivity.csv",
        "Quantify how membership changes under fixed coverage, exposure, temporal support and aggregation choices.",
        "Authors must position the contribution against the literature.",
    )
    add(
        "R2.2",
        "Redesigned",
        "symmetric_lift.csv",
        "The analysis measures environmental co-occurrence and methodological persistence.",
        "Retitle the paper to match the estimand and remove physical triggering claims.",
    )
    add(
        "R2.3",
        "Redesigned",
        "rule_dependencies.csv scoring_provenance.csv",
        "Exclude satellite-derived training labels. Preserve observational sources separately.",
        "Observed agreement remains sensitive to mapping and recording bias.",
    )
    add(
        "R2.4",
        "Implemented",
        "matched_climate.parquet climate_sensitivity.csv",
        "Compare matched 2020–24 annual and monthly summaries with the original periods on fixed domains.",
        "Static terrain, land cover and population still have different vintages.",
    )
    add(
        "R2.5",
        "Missing original evidence",
        "mapped_scores.parquet presence_diagnostics.csv validation_gates.csv",
        "Report quantitative positive-location contrasts and enforce a verified survey contract for external AUC.",
        "The local data do not establish independent surveyed event and non-event locations.",
    )
    add(
        "R2.6",
        "Missing original evidence",
        "fold_score_changes.csv paired_observation_changes.csv",
        "Provide individual omissions, joint stress tests, five geographic partitions and paired block intervals.",
        "An original classifier AUC difference requires its row-level predictions.",
    )
    add(
        "R2.7",
        "Redesigned",
        "rule_dependencies.csv paired_observation_changes.csv",
        "Distinguish direct rule inputs from proximity predictors and test the effect of removing river distance.",
        "Quantile contrasts do not establish absence of measurement dependence.",
    )
    add(
        "R2.8",
        "Redesigned",
        "score_scaling.csv",
        "Use relative ranks and compare them with bounded score aggregation. No prevalence calibration is asserted.",
        "Observed population or event probabilities cannot be inferred from these rankings.",
    )
    add(
        "R2.9",
        "Redesigned",
        "method_contrasts.csv presence_diagnostics.csv",
        "Compare consensus with simple individual methods on the same recorded locations. Retire the unconverged classifier.",
        "A median is a sensitivity summary. It has no demonstrated universal performance advantage.",
    )
    add(
        "R2.10",
        "Redesigned",
        "validation_gates.csv symmetric_lift.csv",
        "Remove the feature-importance threshold. Replay paired downstream scores only with temporally ordered links.",
        "Even a positive held-out gain would not prove causation.",
    )
    add(
        "R2.11",
        "Implemented",
        "exposure_weights.csv scoring_provenance.csv",
        "Verify the full priority vector without any hospital, access or response-time term.",
        "Facility records remain counts of mapped assets only.",
    )
    add(
        "R2.12",
        "Implemented",
        "coastal_matched.csv coastal_cells.parquet coastal_districts.csv figures/R3.pdf",
        "Compare paired rankings, retained and displaced cells, population, land and district shares.",
        "Ranks apply only to the same eligible coastal cells.",
    )
    add(
        "R2.13",
        "Implemented",
        "climate_sensitivity.csv exposure_weights.csv fold_score_changes.csv",
        "Add climate, exposure-weight, aggregation and exclusion tests to the 1,000 scenario baseline.",
        "No sensitivity is claimed for removed cascade and vulnerability coefficients.",
    )
    add(
        "R2.14",
        "Implemented",
        "map_sources.csv scoring_provenance.csv",
        "Link evidence to the release, raw map digests, code snapshot, run parameters and verified inputs.",
        "Unknown native provenance remains explicit. Legacy source files cannot be recreated from paper tables.",
    )
    add(
        "R2.15",
        "Implemented",
        "original_metrics.csv symmetric_lift.csv",
        "Separate the printed fold and mean estimates and require lift equality when swapping the two inputs.",
        "New results do not retroactively validate the old tables.",
    )
    add(
        "R2.16",
        "Implemented",
        "figure_index.csv manuscript_checks.json",
        "State the actual code scope and record exact hashes for this analysis.",
        "Remove Bayesian cascade and expected annual loss statements from the submission.",
    )
    require(
        len(rows) == len(original) == len({r["comment"] for r in rows}) == 26,
        "Incomplete review map",
    )
    save(REPORT / "COMMENTS.csv", pd.DataFrame(rows))
    return rows


def report():
    def table(name):
        return pd.read_csv(OUT / (name + ".csv"))

    metrics = table("presence_diagnostics")
    obs = metrics[metrics.method == "consensus"].set_index("source")
    comparisons = metrics.pivot(
        index="source", columns="method", values="within_block_percentile"
    )
    delta = comparisons.drop(columns="consensus").rsub(comparisons.consensus, axis=0)
    save(OUT / "method_contrasts.csv", delta.reset_index())
    rows = crosswalk()
    lift = (
        table("symmetric_lift")
        .query("a=='landslide' and b=='wildfire' and q==0.9")
        .iloc[0]
    )
    temporal = table("climate_sensitivity").query("q==0.9").set_index("hazard")
    coast = table("coastal_matched").query("method=='published_mean' and q==0.9")
    s = coast[coast.metric == "susceptibility"].iloc[0]
    p = coast[coast.population_weight == 0.5].iloc[0]
    oc = table("original_metrics").query("hazard=='coastal_erosion'").iloc[0]
    paired = (
        table("paired_observation_changes")
        .query("fold=='pooled' and source=='nrsc_2018'")
        .set_index("removed")
    )
    legacy = load(OUT / "manuscript_checks.json")
    scales = table("score_scaling").query("q==0.9").iloc[0]
    dec = table("validation_gates")
    doc = f"""# Kerala multi-hazard study · reviewer evidence

The 250 m study asks where high relative susceptibility persists and how much the answer changes with the chosen data and methods. This supplement audits all 26 review points. It preserves the original study release. The evidence supports relative screening. It cannot certify the original machine-learning, loss or cascade claims.

[Four figures](REVIEW_FIGURES.pdf) · [Comment register](COMMENTS.csv) · [Analysis files](../../results/19_reviewer_evidence/) · [Methods and reproduction](METHODS.md) · [Source checksums](MANIFEST.csv)

## Coastal flooding changes the places selected

Using the same {int(s.n):,} cells throughout, {int(s.shared)} of {int(s.base)} upper-decile susceptibility cells remained selected after including coastal terrain potential ({s.retained:.1%}). Rank correlation was {s.spearman:.3f}. Modelled residents in those sets changed from {s.base_people:,.0f} to {s.alternative_people:,.0f}. Recomputing the exposure-weighted priority ranks on that same footprint retained {int(p.shared)} of {int(p.base)} cells ({p.retained:.1%}). The [matched comparison](../../results/19_reviewer_evidence/coastal_matched.csv) also tests other aggregation rules, exposure weights and cutoffs. Comparisons between the statewide and coastal domains would confound geography with hazard inclusion.

Within the inland domain, replacing the mean of bounded scores with a mean of hazard percentiles retained {scales.retained:.1%} of the original upper decile. The four scores are comparable as relative indices only. Changing the climate variables to a shared 2020–24 window retained {temporal.loc["inland", "retained"]:.1%} of process-weighted inland hotspots and {temporal.loc["priority", "retained"]:.1%} of priority cells. The short window is a stress test. It cannot replace the drought climatology.

## Historical evidence differs across sources

These are unique scored cells. The first percentile locates the average recorded score in the eligible area distribution. The next averages the individual percentiles. The final column compares each record with land in its own 25 km block. Intervals use block resampling. Coverage and selection mechanisms vary.

| Source | Scored cells | P90 capture | Percentile of mean | Mean percentile | Local mean and 95% interval |
|---|---:|---:|---:|---:|---:|
"""
    for key, v in obs.iterrows():
        doc += f"| {key} | {int(v.mapped_cells):,} | {v.capture:.1%} | {v.percentile_of_mean:.1%} | {v.mean_percentile:.1%} | {v.within_block_percentile:.1%} ({v.low:.1%}–{v.high:.1%}) |\n"
    doc += f"""
The annual flood map attributed to NRSC and the SEOC crowd map for 2018 give substantially different results. Neither confirms the exact August polygon source used in the original submission. INDOFLOODS is named in that paper. The local district reports cannot establish its actual inundation boundaries. The July 2024 Wayanad entry is a narrative record without verified geometry. No absence is inferred from blank map areas.

The consensus exceeded the single process score for {int((delta.process > 0).sum())} of {len(delta)} reference sources on local mean percentile. Sources can share observations. The count is descriptive and provides no basis for selecting a winning method.

## Paired geographic tests

For each held-out spatial block, scaling limits came from the other four partitions. The following differences compare the full process score with one reduced score on the same NRSC 2018 cells. Positive values favour the full score. The [complete paired results](../../results/19_reviewer_evidence/paired_observation_changes.csv) include separate folds and pooled results.

| Removed from flood screening | Change in mean local percentile, points | 95% paired interval |
|---|---:|---:|
"""
    for k, v in paired.iterrows():
        doc += f"| {v.features.replace('|', ', ')} | {100 * v.delta_full_minus_without:+.2f} | {100 * v.low:+.2f} to {100 * v.high:+.2f} |\n"
    doc += f"""
This comparison measures sensitivity to the scoring ingredients. The old label and hard-negative rules have been separated in the [dependency table](../../results/19_reviewer_evidence/rule_dependencies.csv). Restoring variables in an eight-model classifier is a different experiment. No supervised scores have been inferred from ranks.

## Corrected outputs and original discrepancies

- The upper-decile landslide and wildfire masks share {int(lift.both):,} of {int(lift.n):,} comparable cells. The marginal counts are {int(lift.n_a):,} and {int(lift.n_b):,}. Lift is {lift.lift:.4f} in both directions. All ten eligible unordered pairs are represented. Five other pairs require the unavailable erosion score. These cell counts cannot explain the original 27 ordered basin pairs or recover the two inconsistent basin lifts.
- Table E6 reports a fold-0 coastal erosion AUC of {oc.fold0_auc:.3f}. Section 5.2 gives {oc.five_fold_mean:.3f} ± {oc.five_fold_sd:.3f} across five folds. Figure R1 displays the two summaries separately. The original threshold-selection sample remains unknown.
- The printed Table K12 has {legacy["table_k12_printed_ones"]} maxima of 1.000 at the published precision. Section 5.11 says {legacy["section_5_11_claim"]}. The new district table uses only 250 m cells. It does not infer a 5 km maximum.
- The [replacement Table 4](../../results/19_reviewer_evidence/table_4_hazards.csv) includes wildfire, records relative threshold areas and leaves erosion unscored. Figure R4 presents the actual aggregate priority calculation. The original training-mask and cascade diagrams are obsolete. Use the study atlas figures 2, 9 and 11 for the workflow, individual maps and joint summaries.
- The code computes susceptibility, exposure, spatial overlap and uncertainty across methodological choices. It contains no implemented Bayesian triggering model or expected annual loss estimator. The old code-availability statement, unresolved references, declarations and manuscript title require author revision.

## Evidence required for predictive claims

"""
    for v in dec.itertuples():
        doc += f"- **{v.mode.capitalize()}** · {v.status}. {v.reason}"
        if v.status == "evaluated":
            doc += (
                f" [Metrics](../../results/19_reviewer_evidence/{v.mode}_metrics.csv)"
            )
        doc += "\n"
    doc += """
## Comment-by-comment assessment

The register assesses the original project and supplied paper. Optional comparisons above are separate experiments. The review numbers follow the supplied PDF.

| Comment | Disposition | What the code does | Remaining limitation | Evidence |
|---|---|---|---|---|
"""
    for r in rows:
        links = " · ".join(
            f"[{i}](../../results/19_reviewer_evidence/{p})"
            for i, p in enumerate(r["evidence"].split(), 1)
        )
        doc += f"| {r['comment']} | {r['disposition']} | {r['implementation']} | {r['remaining']} | {links} |\n"
    save(REPORT / "REVIEW_FINDINGS.md", doc)
