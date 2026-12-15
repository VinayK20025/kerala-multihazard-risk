> **Source distribution note:** These experiment records describe the local study release. Generated inputs and result tables are not bundled; see the [reproduction guide](REPRODUCE.md).

# Study experiments

## E01 · Feature quality

Which inputs constrain comparison? Source gaps vary by hazard.

Count valid and missing centres for each feature against a 95% target. 498,448 complete inland centres. Drought availability restricts joint comparisons. Missingness is spatially structured.

NB04,13 · data/processed/feature_store\phase_iii\MASTER_FEATURE_QUALITY.csv

## E02 · Redundancy

Do indicators repeat information? Relief and slope covary.

Stratified Spearman, binned MI, VIF, PCA and average linkage at 0.80, 0.90 and 0.95. Maximum absolute rank correlation 0.913. A shared terrain budget limits duplicated influence. Residual dependence remains between process groups.

NB14 · data\derived\phase_iii\feature_diagnostics\summary.csv

## E03 · Reconstruction

Are blocked errors small enough to transfer? IDW may reduce inland error.

Mask 300 one-km blocks, compare inverse squared distance over eight points to nearest in subbasin. Also hold out complete years. Elevation RMSE 40.9 and 36.1 m for nearest and IDW. No fill adopted. Held-out blocks do not reproduce the source masks.

NB04 · data\derived\phase_iii\imputation\validation.csv

## E04 · Normalisation

Do tails affect ranks? Outliers affect linear scaling.

Compare rank, minmax against P2–98 process WLC. Median top-decile Jaccard 0.689, minimum 0.323. Clipping changes where extreme contrasts matter. These are relative sensitivity contrasts.

NB15–16,32 · results/14_sensitivity/ablation.csv

## E05 · Membership

Do response shapes matter? Convex curves emphasise extremes.

Compare sigmoid, gentle, j against P2–98 process WLC. Median top-decile Jaccard 0.782, minimum 0.407. The response choice changes compensation. These are relative sensitivity contrasts.

NB15–16,32 · results/14_sensitivity/ablation.csv

## E06 · Weighting

Do budgets change selection? Contrast budgets favour heterogeneous indicators.

Compare entropy, critic, equal, hybrid against P2–98 process WLC. Median top-decile Jaccard 0.717, minimum 0.332. Weight selection can shift screening priorities. These are relative sensitivity contrasts.

NB15–16,32 · results/14_sensitivity/ablation.csv

## E07 · Individual screening

Which hazards clear the gate? Coastal erosion lacks process evidence.

Require complete inputs per process. Take the median of five methods. 5 eligible hazards. Screening is possible for five pathways. No probability calibration.

NB17–22 · results/05_individual_hazards/hazards.csv

## E08 · Agreement

Are high scores method invariant? Fuzzy and linear overlays differ.

Compare six methods including supplementary TOPSIS using rank and set overlap. Jaccard range 0.158–0.945. Inspect spatial disagreement before prioritising. Methods share data.

NB17–22 · results/05_individual_hazards/method_agreement.csv

## E09 · Aggregation

Does compensation change membership? Mean and maximum select different cells.

Four summaries at P80, P90 and P95 on fixed common domains. Mean versus maximum Jaccard 0.259. Extremes differ from concurrence. Quantile ties can increase area.

NB23 · results/06_multi_hazard/aggregation.csv

## E10 · Richness and diversity

How common are multiple high indicators? High mean and richness differ.

Count hazards at or above their common-domain P90 and calculate normalised Shannon entropy. 30,784 centres exceed two or more cutoffs. Richness measures count and entropy measures evenness. Even weak scores can be evenly distributed.

NB24 · results/06_multi_hazard\composite.parquet

## E11 · Pairwise overlap

Which high scores overlap? Some hazards share gradients.

Pairwise P90 intersections divided by unions and symmetric lift on joint support. 10 pairs, maximum lift 3.26. Spatial association varies by pair. No evidence of causation.

NB24 · results/07_hazard_overlap/overlap.csv

## E12 · Environmental typology

Which partition separates the data? Several distinct profiles exist.

Robust scaling, clipping at five IQR units, 95% PCA, mini-batch k-means k=3 to 6, 3000 sample. Selected k=4 with silhouette 0.376. Profiles offer environmental context. Unordered clusters and a restricted cluster search.

NB25 · results/09_hotspot_typologies/trials.csv

## E13 · Spatial association

Is clustering stable? Positive association persists.

Four neighbourhoods, 199 random permutations, two-sided local tests and Benjamini-Hochberg adjustment at 0.05. Global I 0.947–0.962. Strong autocorrelation under each neighbourhood. The exchangeable-cell null ignores shared climate support.

NB26 · results/08_spatial_statistics/global.csv

## E14 · Patch morphology

Are hotspots contiguous? Small components affect patch counts.

Four-neighbour labels at P90, minimum 1, 4, 16 or 64 cells. 3,764 components at minimum one. Fragmentation is sensitive to mapping unit. Perimeter follows grid edges.

NB27 · results/08_spatial_statistics/patches/size_sensitivity.csv

## E15 · Exposure

How many people are co-located? Hazard-specific sums count some residents twice.

Sum observed population counts and mapped assets once per selected cell. 12,819,462 people in the five-set union. Overlap requires deduplication. 2024 modelled residents, with no occupancy information.

NB28 · results/10_exposure/summary.csv

## E16 · Prioritisation

How does exposure change selection? High exposure shifts the upper tail.

Multiply percentile ranks of inland mean and the population/built rank blend. Compare addition and single exposures. 6,523,574 people at P90. Dense settlements gain priority. No losses or coping capacity estimated.

NB30 · results/12_potential_risk\priority.parquet

## E17 · Historical evidence

Are observed locations concentrated? Recorded presences favour high scores.

Captured fraction over mapped area fraction. Use 999 spatial block draws at 25 km. P90 concentration ranges from 0.50 to 4.42. Landslide concentration is much stronger than flood and fire. Incomplete observation frames permit descriptive evaluation only.

NB31 · results/13_validation/capture.csv

## E18 · Ablation

Which omissions matter? Group deletion moves rankings.

Remove each feature and each process separately and renormalise the remaining baseline weights. 41 omissions, minimum overlap 0.135. Important contrasts vary among hazards. Deficient groups are stress tests only.

NB32 · results/14_sensitivity/ablation.csv

## E19 · Method sensitivity

Which choices shift exposed counts? Area thresholds dominate.

Ratio of between-level to total sum of squares in sampled exposure. Threshold eta squared 0.713. The cutoff drives variation in selected population. Marginal effects can overlap and are design-dependent.

NB32–33 · results/15_uncertainty/effects.csv

## E20 · Monte Carlo

Does agreement stabilise? Average change falls over successive batches.

1000 seeded scenarios in groups of 50. Track mean absolute frequency change. Final MAE 0.00144. The last update falls below the 0.01 target. Cells near boundaries remain sensitive.

NB33 · results/15_uncertainty/convergence.csv

## E21 · Persistence

Which locations recur? A small set persists across methods.

Compare 25%, 50%, 75%, 80% and 90% agreement. 290.2 square kilometres at 80%. Persistent area shrinks at stricter cutoffs. Scenario support is the inland intersection.

NB34 · results/16_robust_hotspots/thresholds.csv

## E22 · Scale and ranks

Do summaries depend on administrative units? Coverage changes regional comparisons.

Area-weighted shares by administrative level, 25 km blocks and subbasins. Re-rank by draw. District coverage 43.2%–98.0%. Partial coverage requires cautious comparison. Unassigned centres are a separate residual.

NB35 · results/17_administrative_assessment/scale.csv
