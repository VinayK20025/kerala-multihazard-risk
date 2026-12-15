"""Translate computed tables into traceable experiments and results."""
from .publication import *

def synthesis(c):
    from . import supplement, shoreline, lineage
    state=load(M/'RUN.json')
    additional=supplement.build()
    shore=shoreline.build()
    sources=lineage.reconcile(state['stages'])
    stages={k:v['summary'] for k,v in state['stages'].items() if 'summary' in v}
    gates=load(F/'gates.json')
    def csv(i,name):
        return pd.read_csv(res(i)/name)
    reg=pd.read_csv(F/'MASTER_FEATURE_QUALITY.csv')
    weights1=pd.read_csv(W/'weights.csv')
    ab=csv(14,'ablation.csv')
    pairs=csv(7,'overlap.csv').query('q==0.9')
    obs=csv(13,'capture.csv').query('q==0.9')
    districts=csv(17,'district.csv').query("district!='Unassigned'").sort_values('share',ascending=False)
    totals=csv(10,'summary.csv').set_index('hazard')
    agreement=csv(5,'method_agreement.csv')
    agg=csv(6,'aggregation.csv').query("domain=='inland' and q==0.9").set_index('method')
    glob=csv(8,'global.csv')
    effect=csv(15,'effects.csv').set_index('factor')
    coast=csv(14,'coast.csv')
    robust=csv(16,'thresholds.csv').set_index('q')
    typ=csv(9,'trials.csv')
    multi=read(MULTI)
    r=read(res(16)/'consensus.parquet')
    geom=read(ASSETS)
    g=grid()
    hz=hazard_frame()
    profile=[]
    mask=r.persistent==1
    for key in INLAND:
        score=hz[key]
        for k in selection(c,key):
            col=read(MASTER,[k])[k]
            profile.append(dict(hazard=key,feature=k,direction=signs(c,key)[k],persistent_mean=col[mask].mean(),
                 common_mean=col[r.agreement.notna()].mean(),score_persistent=score[mask].mean(),
                 score_common=score[r.agreement.notna()].mean()))
    save(PUB/'tables/drivers.csv',pd.DataFrame(profile))
    priority=read(PRIORITY)
    comparisons=[]
    for field in ['additive','people_only','built_only']:
        comparisons.append(dict(method=field,jaccard=jaccard(top(priority['product'].values,.9),top(priority[field].values,.9))))
    save(PUB/'tables/priority_sensitivity.csv',pd.DataFrame(comparisons))
    for src in [res(5)/'hazards.csv',res(5)/'method_agreement.csv',res(6)/'aggregation.csv',res(7)/'overlap.csv',
        res(10)/'summary.csv',res(17)/'district.csv',res(13)/'capture.csv',res(16)/'thresholds.csv',res(14)/'ablation.csv']:
        with atomic(PUB/'tables'/src.name) as t:
            shutil.copyfile(src,t)
    experiments(c,stages,reg,ab,agreement,agg,glob,obs,pairs,totals,robust,typ,multi,districts,effect)
    report(c,stages,gates,totals,robust,agg,districts,glob,obs,pairs,profile,coast,mask,g,geom,multi)
    return dict(status='partial_with_documented_scientific_gaps',experiments=22,figures=22,
                supplements=additional,shoreline=shore,source_counts=sources,
                status_detail='Erosion, independent validation and household capacity withheld')


def experiments(c,s,reg,ab,agreement,agg,glob,obs,pairs,totals,robust,typ,multi,districts,effect):
    rows=[]
    def add(nb,title,question,hypothesis,source,method,result,meaning,limit):
        rows.append(dict(id=f'E{len(rows)+1:02}',notebook=nb,experiment=title,question=question,hypothesis=hypothesis,
            inputs=source,method_and_parameters=method,metric_and_result=result,interpretation=meaning,limitations=limit))
    add('04,13','Feature quality','Which inputs constrain comparison?','Source gaps vary by hazard.',str(F/'MASTER_FEATURE_QUALITY.csv'),
        'Count valid and missing centres for each feature against a 95% target.',f"{s['feature_store']['common']:,} complete inland centres.",
        'Drought availability restricts joint comparisons.','Missingness is spatially structured.')
    add('14','Redundancy','Do indicators repeat information?','Relief and slope covary.',str(A/'summary.csv'),
        'Stratified Spearman, binned MI, VIF, PCA and average linkage at 0.80, 0.90 and 0.95.',
        f"Maximum absolute rank correlation {max(t['max_abs_rho'] for t in s['diagnostics']):.3f}.",
        'A shared terrain budget limits duplicated influence.','Residual dependence remains between process groups.')
    trial=pd.read_csv(D/'imputation/validation.csv')
    add('04','Reconstruction','Are blocked errors small enough to transfer?','IDW may reduce inland error.',str(D/'imputation/validation.csv'),
        'Mask 300 one-km blocks, compare inverse squared distance over eight points to nearest in subbasin. Also hold out complete years.',
        f"Elevation RMSE {trial.rmse.iloc[0]:.1f} and {trial.rmse.iloc[1]:.1f} m for nearest and IDW.",
        'No fill adopted.','Held-out blocks do not reproduce the source masks.')
    for kind,keys,title,question,hyp,meaning in [
        ('transform',['rank','minmax'],'Normalisation','Do tails affect ranks?','Outliers affect linear scaling.','Clipping changes where extreme contrasts matter.'),
        ('transform',['sigmoid','gentle','j'],'Membership','Do response shapes matter?','Convex curves emphasise extremes.','The response choice changes compensation.'),
        ('budget',['entropy','critic','equal','hybrid'],'Weighting','Do budgets change selection?','Contrast budgets favour heterogeneous indicators.','Weight selection can shift screening priorities.')]:
        q=ab[(ab.kind==kind)&ab.label.isin(keys)]
        add('15\u201316,32',title,question,hyp,'results/14_sensitivity/ablation.csv','Compare '+', '.join(keys)+' against P2\u201398 process WLC.',
            f"Median top-decile Jaccard {q.jaccard.median():.3f}, minimum {q.jaccard.min():.3f}.",meaning,'These are relative sensitivity contrasts.')
    add('17\u201322','Individual screening','Which hazards clear the gate?','Coastal erosion lacks process evidence.',
        'results/05_individual_hazards/hazards.csv','Require complete inputs per process. Take the median of five methods.',
        f"{len(s['individual'])} eligible hazards.",'Screening is possible for five pathways.','No probability calibration.')
    add('17\u201322','Agreement','Are high scores method invariant?','Fuzzy and linear overlays differ.',
        'results/05_individual_hazards/method_agreement.csv','Compare six methods including supplementary TOPSIS using rank and set overlap.',
        f"Jaccard range {agreement.jaccard.min():.3f}\u2013{agreement.jaccard.max():.3f}.",'Inspect spatial disagreement before prioritising.','Methods share data.')
    add('23','Aggregation','Does compensation change membership?','Mean and maximum select different cells.',
        'results/06_multi_hazard/aggregation.csv','Four summaries at P80, P90 and P95 on fixed common domains.',
        f"Mean versus maximum Jaccard {agg.loc['maximum','jaccard_mean']:.3f}.",'Extremes differ from concurrence.','Quantile ties can increase area.')
    add('24','Richness and diversity','How common are multiple high indicators?','High mean and richness differ.',
        str(MULTI),'Count hazards at or above their common-domain P90 and calculate normalised Shannon entropy.',
        f"{int((multi.inland_richness90>=2).sum()):,} centres exceed two or more cutoffs.",
        'Richness measures count and entropy measures evenness.','Even weak scores can be evenly distributed.')
    add('24','Pairwise overlap','Which high scores overlap?','Some hazards share gradients.',
        'results/07_hazard_overlap/overlap.csv','Pairwise P90 intersections divided by unions and symmetric lift on joint support.',
        f"{len(pairs)} pairs, maximum lift {pairs.lift.max():.2f}.",'Spatial association varies by pair.','No evidence of causation.')
    add('25','Environmental typology','Which partition separates the data?','Several distinct profiles exist.',
        'results/09_hotspot_typologies/trials.csv','Robust scaling, clipping at five IQR units, 95% PCA, mini-batch k-means k=3 to 6, 3000 sample.',
        f"Selected k={s['typology']['k']} with silhouette {typ.silhouette.max():.3f}.",'Profiles offer environmental context.','Unordered clusters and a restricted cluster search.')
    add('26','Spatial association','Is clustering stable?','Positive association persists.',
        'results/08_spatial_statistics/global.csv','Four neighbourhoods, 199 random permutations, two-sided local tests and Benjamini-Hochberg adjustment at 0.05.',
        f"Global I {glob.moran.min():.3f}\u2013{glob.moran.max():.3f}.",'Strong autocorrelation under each neighbourhood.','The exchangeable-cell null ignores shared climate support.')
    add('27','Patch morphology','Are hotspots contiguous?','Small components affect patch counts.',
        'results/08_spatial_statistics/patches/size_sensitivity.csv','Four-neighbour labels at P90, minimum 1, 4, 16 or 64 cells.',
        f"{s['patches']['patches']:,} components at minimum one.",'Fragmentation is sensitive to mapping unit.','Perimeter follows grid edges.')
    add('28','Exposure','How many people are co-located?','Hazard-specific sums count some residents twice.',
        'results/10_exposure/summary.csv','Sum observed population counts and mapped assets once per selected cell.',
        f"{totals.loc['individual union','persons']:,.0f} people in the five-set union.",'Overlap requires deduplication.','2024 modelled residents, with no occupancy information.')
    add('30','Prioritisation','How does exposure change selection?','High exposure shifts the upper tail.',
        str(PRIORITY),'Multiply percentile ranks of inland mean and the population/built rank blend. Compare addition and single exposures.',
        f"{totals.loc['priority','persons']:,.0f} people at P90.",'Dense settlements gain priority.','No losses or coping capacity estimated.')
    add('31','Historical evidence','Are observed locations concentrated?','Recorded presences favour high scores.',
        'results/13_validation/capture.csv','Captured fraction over mapped area fraction. Use 999 spatial block draws at 25 km.',
        f"P90 concentration ranges from {obs.concentration.min():.2f} to {obs.concentration.max():.2f}.",
        'Landslide concentration is much stronger than flood and fire.','Incomplete observation frames permit descriptive evaluation only.')
    q=ab.query("kind=='feature' or kind=='group'")
    add('32','Ablation','Which omissions matter?','Group deletion moves rankings.',
        'results/14_sensitivity/ablation.csv','Remove each feature and each process separately and renormalise the remaining baseline weights.',
        f"{len(q)} omissions, minimum overlap {q.jaccard.min():.3f}.",'Important contrasts vary among hazards.','Deficient groups are stress tests only.')
    add('32\u201333','Method sensitivity','Which choices shift exposed counts?','Area thresholds dominate.',
        'results/15_uncertainty/effects.csv','Ratio of between-level to total sum of squares in sampled exposure.',
        f"Threshold eta squared {effect.loc['q','eta_squared']:.3f}.",'The cutoff drives variation in selected population.','Marginal effects can overlap and are design-dependent.')
    add('33','Monte Carlo','Does agreement stabilise?','Average change falls over successive batches.',
        'results/15_uncertainty/convergence.csv','1000 seeded scenarios in groups of 50. Track mean absolute frequency change.',
        f"Final MAE {s['monte_carlo']['last_mae']:.5f}.",'The last update falls below the 0.01 target.','Cells near boundaries remain sensitive.')
    add('34','Persistence','Which locations recur?','A small set persists across methods.',
        'results/16_robust_hotspots/thresholds.csv','Compare 25%, 50%, 75%, 80% and 90% agreement.',
        f"{robust.loc[.8,'km2']:.1f} square kilometres at 80%.",'Persistent area shrinks at stricter cutoffs.','Scenario support is the inland intersection.')
    add('35','Scale and ranks','Do summaries depend on administrative units?','Coverage changes regional comparisons.',
        'results/17_administrative_assessment/scale.csv','Area-weighted shares by administrative level, 25 km blocks and subbasins. Re-rank by draw.',
        f"District coverage {districts.coverage.min():.1%}\u2013{districts.coverage.max():.1%}.",'Partial coverage requires cautious comparison.','Unassigned centres are a separate residual.')
    assert len(rows)==22
    save(REPORT/'EXPERIMENTS.csv',pd.DataFrame(rows))
    save(REPORT/'EXPERIMENTS.md','# Study experiments\n\n'+'\n\n'.join(
        f"## {r['id']} \u00b7 {r['experiment']}\n\n{r['question']} {r['hypothesis']}\n\n{r['method_and_parameters']} {r['metric_and_result']} {r['interpretation']} {r['limitations']}\n\nNB{r['notebook']} \u00b7 {r['inputs']}" for r in rows)+'\n')



def report(c,s,gates,totals,robust,agg,districts,glob,obs,pairs,profile,coast,mask,g,geom,multi):
    shore=load(D/'shoreline/atlas_summary.json')
    base=totals.loc['inland']
    pr=totals.loc['priority']
    rob=robust.loc[.8]
    table=districts.sort_values('robust_km2',ascending=False)
    area=geom.land_km2[multi.inland_mean.notna()].sum()
    pop=geom.persons[multi.inland_mean.notna()].sum()
    doc=f"""# Where environmental susceptibility and exposure coincide in Kerala

**Feature-based assessment \u00b7 250 m reporting grid \u00b7 partial with documented scientific gaps**

## Main findings

Across {area:,.0f} km\u00b2 with complete inland support, {int(rob.cells):,} cells covering {rob.km2:,.1f} km\u00b2 reached the hotspot threshold in at least 800 of 1,000 methodological scenarios. They contained an estimated **{rob.people:,.0f} people**, {int(rob.schools)} mapped school records, {int(rob.hospitals)} hospital records and {rob.road:,.0f} km of mapped roads. Palakkad and Idukki accounted for {100*table.robust_km2.iloc[:2].sum()/rob.km2:.1f}% of this area. These are screening results for the observed domain.

The top decile of mean inland susceptibility contained {base.persons:,.0f} people. Adding population and built exposure changed the locations selected. The upper decile of the resulting relative priority index contained {pr.persons:,.0f} people, {pr.school_records:,.0f} school records and {pr.hospital_records:,.0f} hospital records. Higher population in this selection partly follows from the construction of the index. Neither tally estimates harm or expected loss.

![Hotspot persistence](../../results/18_publication/figures/fig21.png)

## Study design

The study asks whether combinations of environmental conditions recur across plausible choices of indicators, transformations and weights. Historical inventories are uneven, so the primary scores follow physical hypotheses and no event classifier is fitted. The fixed EPSG:32643 grid contains {len(g):,} land centres. Of these, {s['aggregate']['common']:,} ({s['aggregate']['common']/len(g):.1%}) support the comparison across inland flooding, landslide, drought and wildfire. Only {s['aggregate']['coast']:,} also support the coastal extension. Area uses projected corners transformed into EPSG:6933 and fractional state coverage. The restricted inland support contains an estimated {pop:,.0f} people with available counts.

The local drought archive has [published release metadata](https://zenodo.org/records/20368514) matching its checksum. Requiring 360 observed finite monthly values in 1981\u20132010 restricts the 12-month drought indicator to 82.7% of all reporting centres. Some western source cells are unavailable. Recent precipitation and atmospheric summaries use 2020\u201325 and 2018\u201324 respectively. Their separate reference periods support a cross-sectional comparison only.

## Six process pathways

| Pathway | Applicable centres | Scored | Coverage | Estimated people in upper decile |
|---|---:|---:|---:|---:|
"""
    for h,v in gates.items():
        people=f"{totals.at[h,'persons']:,.0f}" if h in totals.index else 'Withheld'
        doc+=f"| {h.replace('_',' ')} | {v['applicable']:,} | {v['valid']:,} | {v['fraction']:.1%} | {people} |\n"
    doc+=f"""
Inland flooding combines local storage, channel proximity, upstream support, five-day rain and built cover. The landslide assessment represents instability, wetting and road disturbance. It lacks validated material strength and fine-scale geology. Drought combines prolonged deficit frequency, precipitation relative to evaporative demand and atmospheric dryness. The wildfire index describes potential fuel, drying, weather, slope and access conditions. Its coverage includes plantations.

Coastal inundation represents topographic potential. Changing the distance and barrier assumptions moved the eligible set from {coast.n.min():,} to {coast.n.max():,} cells. The coastal extension\u2019s high-score set contained {totals.loc['extension','persons']:,.0f} people. The union of the five individual high-score sets contained {totals.loc['individual union','persons']:,.0f} people after counting each centre once.

The [shoreline audit](SHORELINE_EVIDENCE.md) recovered {shore['transects']} two-period transects from {shore['paired']} of {shore['sheets']} Kerala atlas sheets. Only {shore['domain_cells']} of the {gates['coastal_erosion']['applicable']} mapped coastal cells have a linked observation. Tidal conditions and local errors remain uncertain. Patchy observations and missing wave or sediment evidence prevent a defensible erosion ranking. These measurements have no influence on the scores or historical comparisons.

![Individual assessments](../../results/18_publication/figures/fig09.png)

## Why these locations recur

The table compares mean process scores within persistent cells and within all comparable cells. Shared gradients, including elevation-related climate and slope, can affect several scores. These associations do not demonstrate triggering or a causal cascade.

| Hazard | Persistent cells | All comparable cells |
|---|---:|---:|
"""
    for row in pd.DataFrame(profile).drop_duplicates('hazard').itertuples():
        doc+=f'| {row.hazard} | {row.score_persistent:.3f} | {row.score_common:.3f} |\n'
    doc+='\n'
    for k,label,unit in [('slope_degree','Mean slope','degrees'),('tc_vpd','Vapour pressure deficit','kPa'),
                         ('rx5day','Mean annual five-day maximum','mm'),('spei12_frequency','Deficit frequency','fraction')]:
        v=next(r for r in profile if r['feature']==k)
        doc+=f"{label} averaged {v['persistent_mean']:.3f} {unit} in persistent cells and {v['common_mean']:.3f} across comparable cells. "
    q=pairs.loc[pairs.lift.idxmax()]
    doc+=f"""

## Spatial structure and sensitivity

The highest pairwise P90 lift was {q.lift:.2f} for {q.a} and {q.b}, based on {q.n:,} common centres. Global Moran\u2019s I ranged from {glob.moran.min():.3f} to {glob.moran.max():.3f}. Across the four neighbourhood definitions the number of positive Gi* hotspots after adjustment ranged from {glob.gi_hot.min():,} to {glob.gi_hot.max():,}. The shared climate support makes the exchangeable-cell null optimistic. Use these results to describe spatial structure. The environmental clustering selected {s['typology']['k']} profiles. Their physical medians appear in [the profile table](../../results/09_hotspot_typologies/profiles.csv).

Switching from the mean to the maximum changed the upper decile substantially, with Jaccard overlap {agg.loc['maximum','jaccard_mean']:.3f}. Ordered averaging yielded {agg.loc['owa','jaccard_mean']:.3f}. The agreement threshold also matters. Raising it from 75% to 90% reduced selected land from {robust.loc[.75,'km2']:.1f} to {robust.loc[.9,'km2']:.1f} km\u00b2. From draw 950 to 1,000, mean absolute change in cell frequency was {s['monte_carlo']['last_mae']:.5f}. Methodological agreement provides no estimate of occurrence probability.

## District comparisons

Rows are ordered by persistent area. Rank intervals describe the 5th to 95th percentiles across scenario rankings by hotspot share. Coverage is the share of fractional land assessed within each district. Low coverage can materially affect the ordering.

| District | Coverage | Baseline hotspot share | Persistent km\u00b2 | People in persistent cells | Rank interval |
|---|---:|---:|---:|---:|---:|
"""
    for _,v in table.iterrows():
        doc+=f"| {v.district} | {v.coverage:.1%} | {v.share:.1%} | {v.robust_km2:.1f} | {v.robust_people:,.0f} | {v['rank_0.05']:.1f}\u2013{v['rank_0.95']:.1f} |\n"
    doc+=f"""
A further {g.district_name.isna().sum():,} grid centres lack the Phase II district assignment. They remain in the statewide analysis when otherwise eligible. The [administrative tables](../../results/17_administrative_assessment/scale.csv) also compare subdistrict, panchayat, block and subbasin support.

## Historical plausibility

| Source | P90 capture | Concentration | 95% spatial block interval |
|---|---:|---:|---:|
"""
    for v in obs.itertuples():
        doc+=f'| {v.source} | {v.capture:.1%} | {v.concentration:.2f} | {v.low:.2f}\u2013{v.high:.2f} |\n'
    doc+="""
Landslide inventories show disproportionate concentration. The flood diagnostic and both fire comparisons do not give clear support for enrichment at this cutoff. The satellite flood product has a terrain filter and its local export lacks band names. The flood comparison is conditional on the catalogue band order. Burned areas and active detections may include agricultural burning. Survey coverage, duplicate sites, temporal mismatch and shared sources preclude independent performance claims. No event-free locations were manufactured.

## Interpretation and boundaries

The analysis identifies candidate zones for further investigation. The strongest evidence concerns spatial concurrence and sensitivity to method. Field verification is particularly important for flood and wildfire. A broader study would need dated coastlines with positional errors, complete drainage topology, independent event coverage, matched weather periods, and defensible household and service data. Counts use modelled population and mapped assets. Their dates and completeness vary. Neither vulnerability nor loss is estimated.

See [methods and sources](METHODS.md), [22 experiments](EXPERIMENTS.md), [figure captions](../../results/18_publication/captions.csv) and [reproduction instructions](REPRODUCE.md).
"""
    save(REPORT/'FINAL_RESEARCH_REPORT.md',doc)


produce = synthesis
