"""Independent end-to-end release audit. Fail closed on any inconsistent result."""
from .publication import *
from .quality import TITLES
from .notebooks import create
import nbformat, pymupdf as pdf
import pyarrow.parquet as pq
from PIL import Image
import re
from importlib.metadata import version

def verify_supplements():
    import geopandas as gp
    c=load('config/shoreline_evidence.json')
    root=D/'shoreline'
    s=load(root/'atlas_summary.json')
    dates=pd.read_csv(root/'atlas_dates.csv')
    assert dates.groupby('epoch').size().to_dict()=={'old':96,'recent':56}
    assert not dates.duplicated(['epoch','entry']).any()
    assert sha(s['source'])==s['sha256']
    sheets=pd.read_csv(root/'atlas_sheets.csv')
    assert sheets.sheet.nunique()==len(sheets)==55
    lines=gp.read_parquet(root/'atlas_positions.parquet')
    tr=gp.read_parquet(root/'atlas_transects.parquet')
    assert len(tr)==tr.transect_id.nunique()==s['transects']
    assert lines.crs.to_epsg()==tr.crs.to_epsg()==32643 and lines.segment_id.is_unique
    assert tr.baseline_id.isin(lines.loc[lines.epoch=='old','segment_id']).all()
    assert tr.geometry.is_valid.all() and not tr.geometry.duplicated().any()
    assert np.allclose(tr.geometry.length,2*c['transect_half_width_m'])
    assert tr.osm_offset_m.le(c['osm_max_distance_m']).all()
    assert np.allclose(tr.sce_m,abs(tr.nsm_m),atol=.1)
    bearing=np.radians(tr.sea_bearing_deg)
    assert np.allclose(tr.nsm_m,(tr.recent_x-tr.old_x)*np.sin(bearing)+(tr.recent_y-tr.old_y)*np.cos(bearing),atol=.1)
    for row in tr[tr.epr_m_year.notna()].itertuples():
        days=(pd.Timestamp(row.dates_recent)-pd.Timestamp(row.dates_old)).days
        assert days>0 and np.isclose(row.epr_m_year,row.nsm_m*365.2425/days)
    assert tr.epr_m_year.count()+s['date_bounded']+s['no_match']==len(tr)
    q=tr.dropna(subset=['epr_date_min'])
    assert (q.epr_stress_min<=q.epr_date_min).all() and (q.epr_stress_max>=q.epr_date_max).all()
    measured=read(proc('hazards')/'coastal_erosion/observed_change.parquet').set_index('cell_id')
    assert measured['count'].sum()==tr.reporting_cell.count()==s['linked']
    assert measured['count'].count()==tr.reporting_cell.nunique()==s['cells']
    assert np.allclose(measured.nsm_m,tr.groupby('reporting_cell').nsm_m.median().reindex(measured.index),equal_nan=True)
    assert not measured.loc[measured['count'].isna()].notna().any().any()
    assert not load(M/'FINAL_READINESS.json')['coastal_erosion']['eligible']
    assert len(pd.read_csv(M/'FINAL_SCIENTIFIC_BLOCKERS.csv'))==15
    links=pd.read_csv(M/'SOURCE_TO_PRODUCT.csv')
    for a,b in links[['representative_output','derived_sha256']].drop_duplicates().values:
        assert sha(a)==b
    assert len(pd.read_csv(M/'FINAL_DATASET_DISPOSITIONS.csv'))==417
    assert len(pd.read_csv(D/'hydrology/surface_water.csv'))==6
    pairs=read(res(7)/'pairwise_P90.parquet')
    for row in pd.read_csv(res(7)/'overlap.csv').query('q==0.9').itertuples():
        x=pairs[row.a+'__'+row.b].dropna()
        assert len(x)==row.n and (x==3).sum()==row.both and x.isin([0,1,2,3]).all()
    return s

def verify_science(c,stages):
    g=grid()
    d=read(DOM)
    a=read(ASSETS)
    m=read(MULTI)
    h=hazard_frame()
    reg=pd.read_csv(F/'MASTER_FEATURE_QUALITY.csv')
    meta=['feature_name','units','source_path','aggregation_or_transform','directionality','native_support','temporal_support','imputation']
    assert reg[meta].notna().all().all() and reg.feature_name.is_unique
    assert len(pd.read_csv(M/'DATASET_PROVENANCE.csv').dataset_id.unique())==417
    assert len(pd.read_csv(M/'SCIENTIFIC_BLOCKERS.csv'))==15
    assert len(g)==g.cell_id.nunique()==620877 and g.district_name.nunique()==14
    assert pd.read_csv(REPORT/'EXPERIMENTS.csv').id.tolist()==[f'E{i:02}' for i in range(1,23)]
    assert all((R/file).is_file() for file in TITLES)
    assert len(load(R/'summaries.json'))==len(pd.read_csv(R/'summaries.csv'))==36
    assert 'failed' not in pd.read_csv(M/'VALIDATION_RESULTS.csv').status.values
    assert 'passed' in (R/'pytest.txt').read_text() and 'failed' not in (R/'pytest.txt').read_text()
    assert len(h.columns)==5 and not path('coastal_erosion').exists()
    assert not d.coastal_erosion_valid.any()
    w=pd.read_csv(W/'weights.csv')
    mask=d.common.values
    for hazard in h:
        active=d[hazard+'_valid']
        assert np.array_equal(h[hazard].notna(),active)
        assert not (active & (d[hazard+'_unknown']|~d[hazard+'_applicable'])).any()
        v=read(path(hazard)).loc[active]
        y=v[['process','entropy','critic','fuzzy','geometric']].to_numpy()
        assert np.isfinite(y).all() and y.min()>=0 and y.max()<=1.00001
        assert np.allclose(v.consensus,np.median(y,axis=1))
        assert np.allclose(v.disagreement,y.std(axis=1),atol=1e-6)
        for k in c['weights']:
            budget=w.query('method==@k and hazard==@hazard').set_index('feature').weight
            x=read(N/hazard/'robust.parquet')
            assert np.array_equal(x.cell_id,g.cell_id[active])
            assert np.allclose(v[k],x[budget.index].values@budget.values,atol=1e-6)
        trial=pd.read_csv(res(14)/'ablation.csv')
        q=trial[trial.hazard==hazard]
        assert set(q[q.kind=='feature'].label)==set(selection(c,hazard))
        assert set(q[q.kind=='group'].label)==set(hierarchy(c,hazard))
    assert np.array_equal(mask,h[INLAND].notna().all(1))
    assert np.array_equal(d.extension,h.notna().all(1))
    assert np.allclose(m.inland_mean,h[INLAND].mean(1,skipna=False),equal_nan=True)
    assert np.allclose(m.coast_mean,h.mean(1,skipna=False),equal_nan=True)
    pairs=pd.read_csv(res(7)/'overlap.csv')
    for row in pairs.itertuples():
        assert abs(row.lift-row.both*row.n/(row.n_a*row.n_b))<1e-8
    assert len(pairs)==30 and set(pairs.q)==set(c['thresholds'])
    assert len(pd.read_csv(res(8)/'global.csv'))==4
    sims=pd.read_csv(res(15)/'scenarios.csv')
    assert len(sims)==c['scenarios'] and sims.scenario.is_unique
    assert stages['monte_carlo']['summary']['converged']
    vote=read(res(15)/'uncertainty.parquet')
    assert np.array_equal(vote.agreement.notna(),mask)
    count=np.zeros(mask.sum(),int)
    sum_x=np.zeros(mask.sum())
    for start in range(0,len(sims),c['batch']):
        rows=np.load(I/f'temporal/draws_{start}.npz')['scores']
        assert rows.shape==(c['batch'],mask.sum())
        for j,x in enumerate(rows):
            assert np.isfinite(x).all()
            count+=x>=np.quantile(x,np.float64(sims.q[start+j]))
            sum_x+=x
    assert np.allclose(sum_x/len(sims),vote['mean'][mask],atol=1e-6)
    assert np.allclose(count/len(sims),vote.agreement[mask],atol=1e-6)
    hit=vote.agreement>=.8
    t=pd.read_csv(res(16)/'thresholds.csv').set_index('q').loc[.8]
    assert hit.sum()==t.cells and np.isclose(a.land_km2[hit].sum(),t.km2)
    assert np.isclose(a.persons[hit].sum(),t.people)
    district=pd.read_csv(res(17)/'district.csv')
    assert len(district.query("district!='Unassigned'"))==14
    assert np.isclose(district.robust_km2.sum(),t.km2)
    assert np.isclose(district.population.sum(),a.persons.sum())
    assert len(pd.read_csv(res(13)/'capture.csv'))==30
    assert len(read(proc('validation')/'landslide.parquet'))==7891
    assert len(read(proc('validation')/'flood.parquet'))==165
    assert not read(F/'imputed.parquet').iloc[:,1:].any().any()
    return dict(registered=len(reg),scored=int((reg.analysis_role=='scoring').sum()),cells=len(g),common=int(mask.sum()),
        coastal=int(d.extension.sum()),persistent=int(t.cells),km2=t.km2,people=t.people,scenarios=len(sims))

def inspect_outputs(stages):
    hashes={}
    tracked={}
    for name in plan('research'):
        step=stages[name]
        assert step['status']=='executed'
        for file,v in step['outputs'].items():
            assert Path(file).stat().st_size==v['bytes'] and sha(file)==v['sha256'],file
            hashes[file]=v['sha256']
            tracked[file]=name
    g=grid()
    idx=pd.Index(g.cell_id)
    checked=0
    rasters=0
    for file in hashes:
        if file.endswith('.parquet'):
            p=pq.ParquetFile(file)
            if 'cell_id' in p.schema.names and 'validation/' not in file:
                x=read(file,['cell_id']).cell_id
                assert x.is_unique and x.isin(idx).all(),file
                if len(x)==len(idx):
                    assert np.array_equal(x,idx),file
                checked+=1
        if file.endswith('.tif') and 'conditioned_native' not in file:
            with rio.open(file) as src:
                assert src.shape==(2071,1198) and src.crs=='EPSG:32643' and list(src.transform)[:6]==[250,0,475500,0,-250,1424750]
                outside=np.isnan(canvas(g,1))
                for i in src.indexes:
                    a=src.read(i)
                    assert np.isfinite(a).all() and (a[outside]==src.nodata).all(),(file,i)
                rasters+=1
        if file.endswith('.json'):
            load(file)
    return hashes,tracked,dict(cell_tables=checked,rasters=rasters,stage_files=len(hashes))

def inspect_notebooks():
    audit=load(REPORT/'notebooks.json')
    catalogue=load('config/research_catalogue.json')['notebooks']
    assert len(audit)==len(catalogue)==36
    cells=0
    for entry in catalogue:
        ident=entry['id']
        r=audit[ident]
        p=Path('notebooks')/entry['directory']/entry['file']
        assert p.as_posix()==r['path'] and r['sha256']==sha(p) and verify(r['exports'])
        assert len(r['exports'])==3
        evidence=load(PUB/'supplementary'/('NB'+ident)/'evidence.json')
        assert sha(evidence['source'])==evidence['source_sha256']
        assert evidence['signature']==load(M/'RUN.json')['stages'][r['stage']]['signature']
        doc=nbformat.read(p,4)
        nbformat.validate(doc)
        code=[cell for cell in doc.cells if cell.cell_type=='code']
        assert len(code)>=5 and all(cell.execution_count for cell in code)
        output=[o for cell in code for o in cell.outputs]
        assert not any(o.output_type=='error' for o in output)
        assert any('image/png' in o.get('data',{}) for o in output)
        cells+=len(code)
    return dict(notebooks=len(audit),executed_code_cells=cells,seconds=sum(v['seconds'] for v in audit.values()))

def figure_book():
    book=pdf.open()
    toc=[]
    for row in pd.read_csv(PUB/'captions.csv').itertuples():
        p=FIG/f'fig{row.figure:02}.pdf'
        with Image.open(p.with_suffix('.png')) as im:
            assert im.width>=2500
            im.verify()
        with pdf.open(p) as doc:
            assert len(doc)==1 and row.title[:12] in doc[0].get_text(),p
            book.insert_pdf(doc)
            toc.append([1,row.title,row.figure])
    assert len(book)==22
    book.set_toc(toc)
    with atomic(PUB/'KERALA_FIGURE_ATLAS.pdf') as t:
        book.save(t,garbage=3,deflate=True)
    book.close()


def scorecard():
    catalogue=load('config/research_catalogue.json')
    paths=[M/'REPOSITORY_AUDIT.json',REPORT/'RELEASE.json',M/'GRID.json',M/'FINAL_DATASET_DISPOSITIONS.csv',
        F/'MASTER_FEATURE_DICTIONARY.csv',F/'hazard_missing.csv',F/'MASTER_FEATURE_MISSINGNESS.csv',
        D/'imputation/validation.csv',A/'summary.csv',REPORT/'notebooks.json',REPORT/'notebooks.json',M/'FINAL_READINESS.json',
        res(5)/'hazards.csv',W/'weights.csv',res(5)/'method_agreement.csv',DOM,res(6)/'aggregation.csv',
        res(7)/'overlap.csv',res(6)/'aggregation.csv',res(8)/'global.csv',proc('spatial_weights')/'neighbours.csv',
        M/'PREPROCESSING_DASHBOARD.json',res(10)/'summary.csv',proc('validation')/'observation_roles.csv',
        res(13)/'capture.csv',res(14)/'ablation.csv',REPORT/'METHODS.md',res(15)/'convergence.csv',res(16)/'consensus.parquet',
        res(17)/'district.csv',PUB/'captions.csv',R/'pytest.txt',M/'MASTER_RESEARCH_OUTPUT_MANIFEST.csv',
        M/'FINAL_SCIENTIFIC_BLOCKERS.csv',REPORT/'REPRODUCE.md']
    notes={6:'SPEI coverage exception documented',8:'blocked trials, no imputation adopted',
        12:'five gates open, erosion withheld',13:'five eligible pathways',18:'ten supported pairs',
        20:'exchangeability and permutation resolution limit inference',24:'no confirmed independent evaluation',
        25:'descriptive block intervals only',27:'unsupported source substitution and fill scenarios deferred',
        30:'14 districts plus unassigned residual',34:'public distribution scope documented'}
    dash=load(M/'PREPROCESSING_DASHBOARD.json')
    trials=pd.read_csv(res(14)/'ablation.csv')
    checks=load(M/'RUN.json')['stages']
    notes.update({
        1:'524 of 524 raw files verified by SHA-256',
        2:'All stage cell tables checked against the reference index and analysis rasters against its shape, transform, CRS and mask',
        3:'620877 unique land centres, EPSG:32643',
        4:f"417 groups reviewed, {load(M/'SOURCE_COUNTS.json')['groups_with_links']} groups linked to an output",
        5:f"{dash['feature_store']['registered']} feature records with complete core metadata",
        6:f"Drought valid in {dash['gates']['drought']['fraction']:.1%} of applicable cells, erosion excluded",
        7:f"{dash['coverage']['before']} missing values before and {dash['coverage']['after']} after review",
        8:f"{dash['imputation']['trials']} diagnostic trials, no fill adopted",
        9:'Spearman, mutual information, VIF, PCA and three clustering thresholds',
        10:'36 notebooks across eight directories',11:'36 executed with fresh Python kernels on the recorded host',
        14:'Process, entropy and CRITIC budgets for five hazards',
        15:'Cellwise median and dispersion across five methods for all eligible hazards',
        16:'Six sets of applicability, validity and unknown masks',
        17:'Mean, maximum, ordered weighted average and geometric mean',
        19:'P80, P90 and P95 on fixed support',
        21:'Rook, queen, 500 m and 8 nearest neighbours',
        22:f"Relative difference {dash['exposure']['relative_difference']:.6%}",
        23:f"{len(pd.read_csv(res(10)/'summary.csv'))} selections, with population and mapped assets",
        26:f"{trials.kind.isin(['feature','group']).sum()} omissions spanning all eligible hazards",
        28:f"{checks['monte_carlo']['summary']['n']} scenarios, final update MAE {checks['monte_carlo']['summary']['last_mae']:.6f}",
        29:'Five agreement thresholds, primary cutoff 80%',
        31:'22 figures as PNG and PDF, plus combined atlas',32:dash['tests'],
        33:'Release ledger excludes manifest and checksum list themselves',
        35:'15 updated dispositions including restricted use of atlas evidence',
        36:'CLI stages, notebook driver, environment and release checks documented'})
    rows=[]
    for i,(entry,p) in enumerate(zip(catalogue['criteria'],paths,strict=True),1):
        assert p.is_file() or i in (2,33),p
        rows.append(dict(**entry,evidence=p.as_posix(),scope=notes[i],
                         disposition='qualified' if i in (6,8,11,12,13,18,20,24,25,27,30,34,35) else 'verified'))
    save(REPORT/'ACCEPTANCE.csv',pd.DataFrame(rows))
    methods=pd.DataFrame(catalogue['methods'])
    exceptions={'M04':'diagnostic trials only','M06':'truncated hydrology, no validated HAND',
        'M08':'published SPEI only','M09':'withheld without verified optical bands',
        'M10':'withheld pending local validity','M11':'paired HTL transects, NSM, SCE and date-constrained endpoint rates only',
        'M19':'no expert judgments','M29':'optional GMM deferred, use seed stability and k search',
        'M35':'withheld without validated construct','M37':'descriptive presence checks',
        'M38':'conditional on mapped evidence'}
    hypotheses=['E02','E04 and E05','E06','E02 and E18','E13','E15 and E16','E09 and E22','E17','E20 and E21','NB19 and coast.csv']
    methods['scope']=[exceptions.get(k,'implemented in linked notebook') if k.startswith('M') else hypotheses[int(k[1:])-1] for k in methods.id]
    save(REPORT/'METHOD_INDEX.csv',methods)

def files_release():
    for path in [M,I,D,R,REPORT,*[res(i) for i in range(1,19)],*P.glob('*/phase_iii')]:
        for f in path.rglob('*'):
            if f.is_file() and f.name not in ['MASTER_RESEARCH_OUTPUT_MANIFEST.csv','OUTPUT_CHECKSUMS.sha256']:
                assert '.building' not in f.name
                yield f
    yield REF/'phase_iii_admin.parquet'
    for row in load(REPORT/'notebooks.json').values():
        yield Path(row['path'])

def release():
    from .briefing import write_brief
    c=configuration()
    state=load(M/'RUN.json')
    assert state['config_hash']==sha(state['config'])
    stages=state['stages']
    assert set(stages)==set(plan('research'))
    print('Validating stage outputs and cell products',flush=True)
    hashes,tracked,counts=inspect_outputs(stages)
    print('Recomputing scenario votes and susceptibility summaries',flush=True)
    results=verify_science(c,stages)
    shoreline=verify_supplements()
    save(M/'SUPPLEMENT_OUTPUTS.json',{k:v for k,v in stages['synthesis']['outputs'].items()
        if any(s in k for s in ('/shoreline/','/coastal_erosion/','/surface_water','/pairwise_P90',
        '/PAIR_CODES','/FINAL_','/SOURCE_','/REUSED_PRODUCTS','/document_check'))})
    qa=pd.read_csv(M/'VALIDATION_RESULTS.csv')
    qa.loc[qa.check=='shoreline rates','evidence']='Statewide rate assessment remains deferred. Partial two-period diagnostics are available.'
    qa.loc[len(qa)]=['local shoreline observations','passed',f"{shoreline['transects']} transects checked for geometry, dates, rate arithmetic and grid links"]
    save(M/'FINAL_VALIDATION_RESULTS.csv',qa)
    notebooks=inspect_notebooks()
    figure_book()
    scorecard()
    print('Checking source and prior output hashes',flush=True)
    assert check_raw()==524
    prior=load(M/'historical.json')
    assert all(sha(k)==v for k,v in prior.items())
    code=[*Path('preprocessing_pipeline/research').glob('*.py'),*Path('preprocessing_pipeline/research').glob('*.ps1'),
          Path('preprocessing_pipeline/cli.py'),Path(state['config']),Path('config/research_catalogue.json'),
          Path('config/notebook_analyses.json'),Path('config/shoreline_evidence.json'),*Path('tests/phase_iii').glob('*.py')]
    save(M/'CODE_CHECKSUMS.json',{p.as_posix():sha(p) for p in code})
    release_info=dict(run=state['id'],status='partial_with_documented_scientific_gaps',raw_before=524,raw_after=524,
        historical=len(prior),shoreline=shoreline,source_counts=load(M/'SOURCE_COUNTS.json'),
        finished=now(),stage_seconds=sum(s['seconds'] for s in stages.values()),
        timing='Latest successful execution of each stage. Notebook time separate. Earlier retries in run journal.',
        peak_process_bytes=max(s['peak_bytes'] for s in stages.values()),technical=counts,scientific=results,notebooks=notebooks,
        qa=stages['qa']['summary'],tests=(R/'pytest.txt').read_text().splitlines()[-1],prior_failures_recovered=len(state['failures']),
        figures=22,experiments=22,blockers_reviewed=15,independent_evaluations=0,
        input_sha256='data/metadata/phase_iii/MASTER_DATASET_INVENTORY.csv',
        omitted='The manifest and checksum ledger exclude themselves. Byte totals exclude the release summary as well.')
    write_brief(release_info)
    with pdf.open(REPORT/'POST_IMPLEMENTATION_100_LINES.pdf') as doc:
        assert len(doc)==5 and all(len(p.get_text())>900 for p in doc)
    for path in REPORT.glob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding='utf-8')):
            if not link.startswith(('https://','http://','#')):
                assert (path.parent/link.split('#')[0]).exists(),(path,link)
    files=set(files_release())
    release_info['bytes']=sum(p.stat().st_size for p in files if p!=REPORT/'RELEASE.json')
    save(REPORT/'RELEASE.json',release_info)
    rows=[]
    for p in sorted(set(files_release())):
        file=p.as_posix()
        stage=tracked.get(file,'notebook' if 'NB' in file or p.suffix=='.ipynb' else 'release')
        rows.append(dict(path=file,stage=stage,bytes=p.stat().st_size,sha256=hashes[file] if file in hashes else sha(p),
            dependencies=' '.join(stages.get(stage,{}).get('dependencies',[])),run=state['id'],
            config=state['config'],config_sha256=state['config_hash']))
    assert set(hashes).issubset({r['path'] for r in rows})
    save(M/'MASTER_RESEARCH_OUTPUT_MANIFEST.csv',pd.DataFrame(rows))
    save(M/'OUTPUT_CHECKSUMS.sha256',''.join(r['sha256']+'  '+r['path']+'\n' for r in rows))
    print(len(rows),'verified products',release_info)

def verify_release():
    """Re-read final bytes without regenerating the underlying products."""
    manifest=pd.read_csv(M/'MASTER_RESEARCH_OUTPUT_MANIFEST.csv')
    ledger=(M/'OUTPUT_CHECKSUMS.sha256').read_text(encoding='utf-8').splitlines()
    assert len(ledger)==len(manifest) and manifest.path.is_unique
    assert set(manifest.path)=={f.as_posix() for f in files_release()}
    for row,line in zip(manifest.itertuples(),ledger,strict=True):
        assert line==row.sha256+'  '+row.path,row.path
        assert Path(row.path).stat().st_size==row.bytes and sha(row.path)==row.sha256,row.path
    for file,h in load(M/'CODE_CHECKSUMS.json').items():
        assert sha(file)==h,file
    info=load(REPORT/'RELEASE.json')
    assert set(manifest.run)=={info['run']}
    assert int(manifest.bytes.sum())-(REPORT/'RELEASE.json').stat().st_size==info['bytes']
    checks=pd.read_csv(REPORT/'ACCEPTANCE.csv')
    assert len(checks)==checks.id.nunique()==36 and all(Path(f).exists() for f in checks.evidence)
    experiments=pd.read_csv(REPORT/'EXPERIMENTS.csv')
    assert all(Path(f).exists() for f in experiments.inputs)
    lines=(REPORT/'POST_IMPLEMENTATION_100_LINES.md').read_text(encoding='utf-8').splitlines()
    assert len(lines)==100 and all(s.startswith(f'{i}. ') for i,s in enumerate(lines,1))
    print('Verified',len(manifest),'products, code, ledger, byte totals, 36 evidence links, 22 experiments and 100 lines')

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--verify-only',action='store_true')
    if not parser.parse_args().verify_only:
        release()
    verify_release()
