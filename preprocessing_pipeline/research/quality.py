"""Scientific gates, technical QA and the Phase III evidence catalogue."""
from .prepare import *
import subprocess
import pyarrow.parquet as pq

def qa(c):
    checks=[]
    def check(label,ok,evidence,otherwise='failed'):
        checks.append(dict(check=label,status='passed' if ok else otherwise,evidence=str(evidence)))
    state=load(M/'RUN.json')['stages']
    raw=check_raw()
    check('raw before and after',raw==state['audit']['summary']['raw']==524,raw)
    prior=load(M/'historical.json')
    check('historical preservation',all(sha(k)==h for k,h in prior.items()),len(prior))
    g=grid()
    dom=read(DOM)
    x=read(MASTER)
    check('grid identity',g.cell_id.equals(x.cell_id) and x.cell_id.nunique()==620877,len(x))
    check('land cover',np.allclose(x.filter(regex='^worldcover_fraction').sum(1),1,atol=1e-5),'11 fraction bands')
    check('mode classes',set(x.worldcover_2021_dominant_class.dropna())<=set([10,20,30,40,50,60,70,80,90,95,100]),'WorldCover')
    check('physical ranges',x.slope_degree.dropna().between(0,90).all() and (x.tc_pet.dropna()>0).all() and
          (x.rx7day>=x.rx1day).all() and x.fuel.between(0,1.00001).all(),'slope, PET, Rx, fuel')
    s=state['hydrology']['summary']
    check('native flow monotonicity',s['nonincreasing']==0,s['links'])
    check('complete network',s['cut']==0 and s['balance_mismatch']==0,s['cut'],'warning')
    check('shoreline rates',False,'dated geometry and position errors unavailable','deferred')
    check('observation independence',False,'coverage and co-dependencies prevent independent validation','deferred')
    check('rain calendar',state['climate']['summary']['complete_years']==690 and x.rx3day.notna().all(),'115 complete source cells')
    check('population conservation',abs(state['exposure']['summary']['relative_difference'])<.02,state['exposure']['summary']['relative_difference'])
    check('masked trials',state['imputation']['summary']['trials']>=6 and not read(F/'imputed.parquet').iloc[:,1:].any().any(),'no fills adopted')
    w=pd.read_csv(W/'weights.csv')
    check('normalised weight budgets',np.allclose(w.groupby(['hazard','method']).weight.sum(),1),'all fitted methods')
    rain=pd.read_csv(D/'climate/precipitation/domain.csv')
    mapped=read(F/'native_support.parquet').imd_id
    expected=rain.query('centres > 0 and valid_days == 2192')
    check('native support',set(mapped)==set(expected.source_grid_cell_id) and expected.centres.sum()==len(g)
          and sum(rain.valid_days==2192)==115,f'{mapped.nunique()} IMD pixels intersect centres, 115 complete in source window')
    for h,v in load(F/'gates.json').items():
        check(h+' coverage',v['fraction']>=c['coverage_target'],v['fraction'],'warning' if v['eligible'] else 'deferred')
        check(h+' gate',v['eligible']==bool(dom[h+'_valid'].any()),v['missing_groups'])
        if v['eligible']:
            check(h+' redundancy',len(pd.read_csv(A/h/'association.csv'))>0,v['features'])
    outputs={k:v for name,stage in state.items() if name in plan('qa') and name!='qa' for k,v in stage['outputs'].items()}
    check('output hashes',verify(outputs),len(outputs))
    for p in outputs:
        if p.endswith('.parquet'):
            pq.ParquetFile(p)
        if p.endswith('.tif'):
            with rio.open(p) as src:
                src.read(1,window=rio.windows.Window(0,0,10,10))
                if 'conditioned_native' not in p:
                    check(p,src.crs==c['grid']['crs'] and list(src.transform)[:6]==c['grid']['transform'] and src.shape==(2071,1198),'grid')
    result=subprocess.run([sys.executable,'-m','pytest','-q','tests/preprocessing_pipeline','tests/phase_iii'],
                          capture_output=True,text=True)
    save(R/'pytest.txt',result.stdout+result.stderr)
    check('automated tests',result.returncode==0,result.stdout.strip().splitlines()[-1] if result.stdout else result.stderr)
    save(M/'VALIDATION_RESULTS.csv',pd.DataFrame(checks))
    counts=pd.DataFrame(checks).status.value_counts().reindex(['passed','failed','warning','deferred'],fill_value=0).to_dict()
    save(M/'VALIDATION_SUMMARY.json',counts)
    if counts['failed']:
        raise RuntimeError([v for v in checks if v['status']=='failed'])
    return counts

TITLES=["00_PHASE_III_REPOSITORY_ASSESSMENT.md","01_DATASET_RECONCILIATION.md","02_PROVENANCE_AUDIT.md","03_SPATIAL_FRAMEWORK_VALIDATION.md","04_TEMPORAL_DATA_AUDIT.md","05_MISSING_DATA_ANALYSIS.md","06_IMPUTATION_METHOD_EVALUATION.md","07_TERRAIN_FEATURE_REPORT.md","08_HYDROLOGY_FEATURE_REPORT.md","09_PRECIPITATION_FEATURE_REPORT.md","10_ATMOSPHERIC_FEATURE_REPORT.md","11_DROUGHT_FEATURE_REPORT.md","12_VEGETATION_FEATURE_REPORT.md","13_LANDCOVER_FEATURE_REPORT.md","14_SOIL_GEOLOGY_REPORT.md","15_FLOOD_FEATURE_READINESS.md","16_LANDSLIDE_FEATURE_READINESS.md","17_COASTAL_FLOOD_READINESS.md","18_COASTAL_EROSION_READINESS.md","19_WILDFIRE_FEATURE_READINESS.md","20_CYCLONE_FEATURE_REPORT.md","21_EXPOSURE_DATA_REPORT.md","22_VULNERABILITY_DATA_REPORT.md","23_NORMALISATION_REPORT.md","24_FUZZY_MEMBERSHIP_REPORT.md","25_FEATURE_REDUNDANCY_REPORT.md","26_MCDA_INPUT_READINESS.md","27_UNSUPERVISED_INPUT_READINESS.md","28_SPATIAL_WEIGHTS_REPORT.md","29_INDEPENDENT_EVALUATION_READINESS.md","30_UNCERTAINTY_INPUT_REPORT.md","31_MASTER_FEATURE_STORE_REPORT.md","32_SCIENTIFIC_BLOCKER_REGISTER.md","33_AUTOMATED_TEST_REPORT.md","34_FINAL_SCIENTIFIC_READINESS_REPORT.md","35_PHASE_III_COMPLETE_PREPROCESSING_REPORT.md"]


def diagnostics_plots():
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    g=grid()
    a=read(MASTER)
    dom=read(DOM)
    reg=pd.read_csv(F/'MASTER_FEATURE_QUALITY.csv')
    def export(name):
        plt.tight_layout()
        with atomic(R/'diagnostics'/(name+'.png')) as t:
            plt.savefig(t,dpi=180,bbox_inches='tight')
        plt.close()
    for title,values in [('Dataset coverage',a.notna().mean(axis=1)),('Missing features',a.isna().sum(axis=1)),
        ('Masking experiment',read(D/'imputation/experiment.parquet').held_out),
        ('Elevation in metres',a.elevation_m),('Upstream grid cells, log1p',np.log1p(a.upstream_cells)),
        ('Available rain days',np.where(a.rx5day.notna(),2192,np.nan)),('Connected coastal terrain',a.connected_10km),
        ('Available hazard bundles',dom.filter(regex='_valid$').sum(axis=1)),
        ('Known population support',a.worldpop_estimated_persons_2024.notna()),
        ('Process completeness',dom.filter(regex='_coverage$').mean(axis=1))]:
        fig,ax=plt.subplots(figsize=(4,6))
        im=ax.imshow(canvas(g,values),interpolation='nearest')
        ax.axis('off')
        ax.set_title(title)
        fig.colorbar(im,ax=ax,shrink=.6)
        export(title)
    reg.native_support.value_counts().plot.barh(figsize=(9,6),title='Feature counts by native support')
    export('Native resolution')
    a.slope_degree.hist(bins=60)
    plt.xlabel('Slope in degrees')
    export('Feature distribution')
    keys=load(F/'gates.json')['flood']['features']
    plt.imshow(a[keys].corr('spearman'),vmin=-1,vmax=1,cmap='RdBu_r')
    plt.yticks(range(len(keys)),keys)
    plt.xticks(range(len(keys)),keys,rotation=90)
    plt.colorbar()
    export('Flood feature correlations')
    for h in load(F/'gates.json'):
        if (A/h/'pca.csv').exists():
            plt.plot(pd.read_csv(A/h/'pca.csv').explained.cumsum(),label=h)
    plt.ylabel('Cumulative explained variance')
    plt.legend()
    export('PCA')

def reports(c):
    run=load(M/'RUN.json')
    s={k:v['summary'] for k,v in run['stages'].items() if 'summary' in v}
    gates=load(F/'gates.json')
    updates=[
        'Use local source and method records. Unresolved products stay outside scoring.',
        'Flood footprints support screening only. No absence requirement for MCDA.',
        'Separate year-only records and duplicate locations. Descriptive point assessment.',
        'Connected low-terrain potential only. Tide, wave, surge and datum remain missing.',
        'Withheld. Need multi-date shorelines and errors plus sediment or forcing data.',
        'Use published SPEI and recent water balance within joint coverage. No short-series SPI.',
        'Screen MCD64 and FIRMS separately. Wildfire attribution remains unresolved.',
        'Native links audited. Incomplete upstream topology prevents validated HAND.',
        'HWSD topsoil and mapped formation retained as context. No class scores.',
        'Exposure included. Service provision and household vulnerability unresolved.',
        'Loss validation outside scope. Damaged legacy file preserved.',
        'Observations reserved. Detection mechanisms preclude an independence claim.',
        'Masking comparisons performed. No fill transferred to structural gaps.',
        'Retain source IDs and compare support-balanced weights.',
        'CHIRPS annual semantics unresolved. IMD and named TerraClimate bands retained.']
    block=pd.read_csv(M.parent/'phase_ii/SCIENTIFIC_BLOCKERS.csv')
    block['revised_disposition']=updates
    save(M/'SCIENTIFIC_BLOCKERS.csv',block)
    readiness={h:('conditional screening' if v['eligible'] else 'withheld') for h,v in gates.items()}
    readiness.update({k:'eligible within complete domains' for k in ['MCDA','entropy','CRITIC','membership','clustering','spatial','population','Monte Carlo']})
    readiness.update(vulnerability='withheld',historical='descriptive only')
    save(M/'readiness.json',readiness)
    diagnostics_plots()
    sources=['audit','audit','audit','audit','climate','missingness','imputation','terrain','hydrology','climate','climate','drought',
             'vegetation','vegetation','soil','flood','landslide','coastal_flood','coastal_erosion','wildfire','cyclone','exposure','exposure',
             'normalisation','membership','diagnostics','mcda_inputs','mcda_inputs','spatial_weights','validation','feature_store','feature_store',
             'audit','qa','qa','qa']
    notes=[
        'The immutable register and current Git status record historical changes. The legacy impact Parquet is unreadable.',
        'File hashes link physical files to logical groups. Empty exports and redundant records remain in the audit.',
        'Unknown licences, versions and acquisition dates stay unresolved. Review metadata before redistribution.',
        'Stable centre identifiers and the original affine transform take precedence over the legacy 1192 by 2065 footprint. Fractional coverage uses 16 subpoints.',
        'Recent annual atmosphere and daily rainfall summaries differ in time support from historical drought and static terrain. Interpret as a spatial screening comparison.',
        'Structural, undefined, missing source and edge values remain unavailable. District and domain breakdowns accompany the master table.',
        'IDW and nearest neighbours use blocked withholding in the same subbasin. Year holds assess interpolation. Neither validates filling structural masks.',
        'Native 30 m centre bins preserve extremes. Curvature uses finite differences. Reporting-scale neighbourhoods exclude windows below half support.',
        'Code 247 matches the zero accumulation footprint. Mask it. The conditioned surface uses morphological filling with lake, reservoir and edge seeds. Routed signed heights have negative values and remain diagnostic.',
        'Wet days start at 1 mm. Calendar-year windows exclude December carryover. Thresholds pool 2020-2025 wet days, a short descriptive reference. No missing day occurs on an IMD cell linked to a Kerala centre.',
        'Named TerraClimate bands supply annual deficit, PET, wind and VPD. Annual summaries cannot establish daily humidity or fire-weather sequences.',
        'The archive checksum matches Zenodo 20368514. Use supplied SPEI at 1, 4 and 12 months. Frequency requires 360 valid months from 1981 through 2010. The later period is a contrast from the same product.',
        'Categorical fractions indicate potential fuels. Dynamic World probabilities and Sentinel-1 radar provide no verified cloud-screened optical reflectance series for spectral indices.',
        'Within-cell diversity uses Shannon entropy. Edge density counts changes across majority-tree neighbours. Cropland is separate from wildland fuel.',
        'Use dominant HWSD2 component at 0-20 cm. Retain class semantics. The GSI lineament layer includes ridges and sparse features, so it remains contextual. No hydraulic conversion assumed.',
        'Local storage, channels, forcing and imperviousness describe inland inundation potential. The screening index cannot route an event.',
        'Slope and relief, wetting and mapped road proximity describe terrain susceptibility. Uncertain geology and class effects limit interpretation.',
        'Potential coastal inundation requires a four-neighbour path to shoreline-adjacent land with barriers at most 10 m within 10 km. No water depth or surge estimate.',
        'The atlas lacks a verified dated vector sequence with errors. Segment IDs describe a single geometry only. Do not rank erosion.',
        'Potential fuel, drying, weather, slope and access are long-run proxies. Agricultural burning and ignition sources remain ambiguous.',
        'One vote per storm within 100 km. Sampling is at 1 km along segments with temporal gaps split. Agency winds and pressures are track attributes.',
        'WorldPop estimates use extensive aggregation. Source centres provide an independent boundary sensitivity check. Schools and hospitals count unique mapped records. Network length uses exact grid crossings.',
        'Travel times describe access. The source definitions do not justify a household vulnerability or service capacity score.',
        'Fit within complete eligible domains. The robust transformation clips P2-P98 and falls back to the full range for tied quantiles. Signs depend on mechanism.',
        'Linear, sigmoid and convex curves operate on relative oriented values. Their parameters are experimental choices.',
        'Stratify by native cells and cap contributions. Cluster absolute rank correlations at three thresholds. PCA is diagnostic.',
        'Process budgets divide equally between groups. Entropy measures contrast and CRITIC discounts correlation. Expert methods lack elicitation.',
        'Use complete scaled rows for environmental clustering. The selected matrix keeps one variable per main mechanism.',
        'Binary CSR matrices follow the frozen cell order. Subset before row standardisation. Geometric distance and k-nearest neighbours can span barriers.',
        'Observation dates, geometries and duplicate groups are audited. Unknown survey frames and shared terrain dependencies restrict comparisons to plausibility.',
        'Scenarios vary method choices. Measurement errors without estimates are unknown. Agreement measures methodological stability.',
        'The primary key is cell_id. Linked temporal tables preserve native source cells and prevent false spatial replication.',
        'All fifteen Phase II blockers have revised dispositions. See SCIENTIFIC_BLOCKERS.csv.',
        'Tests exercise numerical functions, rollback, output hashes, spatial identity, domains and sparse weights. See pytest.txt.',
        'Readiness is specific to the stated mechanism and shared data domain. Independent validation remains unavailable.',
        'The preprocessing run supports relative screening. The coastal erosion gate remains closed. Review missing support before any regional comparison.']
    status='partial_with_documented_scientific_gaps'
    items=[]
    for i,(name,stage,note) in enumerate(zip(TITLES,sources,notes,strict=True)):
        evidence=gates.get(stage,s.get(stage))
        if i==32:
            evidence=updates
        if i==34:
            evidence=readiness
        if i==35:
            evidence=dict(status=status,run=run['id'],raw_before=s['audit']['raw'],raw_after=check_count(s),
                feature_store=s['feature_store'],gates=gates,readiness=readiness,coverage=s['missingness'],
                exposure=s['exposure'],spatial=s['spatial_weights'],observations=s['validation'],
                imputation=s['imputation'],normalisation=s['normalisation'],membership=s['membership'],
                tests=(R/'pytest.txt').read_text().splitlines()[-1],qa=s['qa'],
                processing_seconds=sum(v.get('seconds',0) for v in run['stages'].values()),
                storage_bytes=sum(f['bytes'] for v in run['stages'].values() for f in v.get('outputs',{}).values()),
                outputs=['data/interim/phase_iii','data/derived/phase_iii','data/processed','data/metadata/phase_iii'])
        title=name[3:-3].replace('_',' ').capitalize()
        item=dict(report=name,stage=stage,interpretation=note,evidence=evidence)
        save(R/name,f'# {title}\n\n{note}\n\n## Evidence from {run["id"]}\n\n```json\n'+json.dumps(evidence,indent=2)+'\n```\n')
        items.append(item)
    save(R/'summaries.json',items)
    save(R/'summaries.csv',pd.DataFrame(items))
    save(M/'PREPROCESSING_DASHBOARD.json',evidence)
    return dict(status=status,reports=len(items),ready=sum(v['eligible'] for v in gates.values()))

def check_count(s):
    checks=pd.read_csv(M/'VALIDATION_RESULTS.csv')
    return int(checks.loc[checks.check=='raw before and after','evidence'].iloc[0])
