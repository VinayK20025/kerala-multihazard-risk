"""Shared paths, atomic outputs, grid contracts and dependency execution."""
import json, os, time, hashlib, sys, importlib, traceback, platform
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager
import numpy as np
import pandas as pd
import rasterio as rio
import yaml, psutil

RAW=Path('data/raw')
M=Path('data/metadata/phase_iii')
I=Path('data/interim/phase_iii')
D=Path('data/derived/phase_iii')
R=Path('reports/preprocessing/phase_iii')
P=Path('data/processed')
REF=P/'reference'
F=P/'feature_store/phase_iii'
G=REF/'phase_ii_grid_index_250m.parquet'
OLD=P/'feature_store/phase_ii/MASTER_FEATURE_STORE.parquet'
RESULTS='data_quality environmental_features feature_diagnostics mcda_weights individual_hazards multi_hazard hazard_overlap spatial_statistics hotspot_typologies exposure vulnerability potential_risk validation sensitivity uncertainty robust_hotspots administrative_assessment publication'.split()
def res(n):
    return Path('results')/f'{n:02}_{RESULTS[n-1]}'
def proc(name):
    return P/name/'phase_iii'
def now():
    return datetime.now(timezone.utc).isoformat()
def sha(p):
    with open(p,'rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()
def load(p):
    return json.loads(Path(p).read_text(encoding='utf-8'))
def read(p, columns=None):
    return pd.read_parquet(p,columns=columns)
def serial(o):
    if isinstance(o,np.ndarray):
        return o.tolist()
    if isinstance(o,np.generic):
        return o.item()
    return str(o)

products={}
@contextmanager
def atomic(p):
    p=Path(p)
    p.parent.mkdir(parents=True,exist_ok=True)
    t=p.with_name('.'+p.stem+'.building'+p.suffix)
    try:
        yield t
        os.replace(t,p)
        products[p.as_posix()]={'sha256':sha(p),'bytes':p.stat().st_size}
    finally:
        t.unlink(missing_ok=True)
def save(p,obj):
    p=Path(p)
    with atomic(p) as t:
        if p.suffix=='.parquet':
            obj.to_parquet(t,index=False,compression='zstd')
        elif p.suffix=='.csv':
            obj.to_csv(t,index=False)
        elif p.suffix=='.json':
            t.write_text(json.dumps(obj,default=serial,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8')
        else:
            t.write_text(obj,encoding='utf-8')
def grid():
    return read(G)
def canvas(g,v,fill=np.nan):
    a=np.full((2071,1198),fill,dtype='float32')
    a[g.row,g.column]=v
    return a
def raster(p,g,df):
    with rio.open(REF/'analysis_grid_250m.tif') as ref:
        profile=ref.profile.copy()
    profile.update(dtype='float32',nodata=-9999,count=len(df.columns),compress='deflate',predictor=3,
                   tiled=True,blockxsize=256,blockysize=256)
    with atomic(p) as t, rio.open(t,'w',**profile) as out:
        for i,k in enumerate(df,1):
            a=canvas(g,df[k])
            out.write(np.where(np.isfinite(a),a,-9999),i)
            out.set_band_description(i,k)
def bycell(p,g,fields,tif=False):
    df=pd.DataFrame(fields)
    if tif:
        raster(Path(p).with_suffix('.tif'),g,df)
    assert len(df)==len(g)
    df.insert(0,'cell_id',g.cell_id.to_numpy())
    save(p,df)
    return df
def features(folder,g,values,meta):
    """Metadata tuples give units, source, support, period and transform."""
    assert set(values)==set(meta)
    df=bycell(folder/'features.parquet',g,values)
    save(folder/'definitions.csv',pd.DataFrame([[k,*v] for k,v in meta.items()],
        columns=['feature_name','units','source_path','native_support','temporal_support','aggregation_or_transform']))
    return {'features':len(values),'coverage':df.notna().mean().round(5).to_dict()}
def configuration(path='config/phase_iii_preprocessing.yaml'):
    return yaml.safe_load(Path(path).read_text(encoding='utf-8'))
def check_raw():
    files=pd.read_csv(M.parent/'MASTER_FILE_INVENTORY.csv')
    actual={x.relative_to(RAW).as_posix() for x in RAW.rglob('*') if x.is_file()}
    assert actual==set(files.relative_path),(actual^set(files.relative_path))
    for row in files.itertuples():
        if sha(RAW/row.relative_path)!=row.sha256:
            raise ValueError(f'Raw data changed {row.relative_path}')
    return len(files)
def verify(outputs):
    return all(Path(p).is_file() and Path(p).stat().st_size==v['bytes'] and sha(p)==v['sha256']
               for p,v in outputs.items())

# The preprocessing command ends at reports. Research is an explicit subsequent command.
DAG={}
def register(module,steps):
    for name,deps in steps.items():
        DAG[name]=(module,deps.split())
register('audit',{'audit':'','vectors':'audit'})
register('physical',{'terrain':'audit','hydrology':'terrain vectors','soil':'audit','geology':'audit',
                     'vegetation':'audit','coastal':'terrain vectors','cyclone':'coastal'})
register('climate',{'climate':'audit','drought':'climate','wildfire':'vegetation climate'})
register('people',{'exposure':'vegetation vectors','validation':'wildfire'})
register('prepare',{'feature_store':'hydrology geology soil cyclone drought wildfire exposure validation',
                    'missingness':'feature_store','imputation':'missingness','diagnostics':'imputation',
                    'normalisation':'diagnostics','membership':'normalisation','mcda_inputs':'membership',
                    'spatial_weights':'audit'})
register('quality',{'qa':'mcda_inputs spatial_weights','reports':'qa'})
register('assessment',{'individual':'reports','aggregate':'individual','typology':'aggregate','spatial':'aggregate',
                       'patches':'spatial','priorities':'aggregate','historical':'individual','sensitivity':'aggregate'})
register('uncertainty',{'monte_carlo':'sensitivity','robust':'monte_carlo','districts':'robust priorities'})
register('publication',{'figures':'districts historical typology patches','synthesis':'figures'})
def plan(stage):
    names=[]
    def visit(s):
        for d in DAG[s][1]:
            visit(d)
        if s not in names:
            names.append(s)
    visit({'all':'reports','research':'synthesis'}.get(stage,stage))
    return names
def run(root,config,stage='all',resume=True,dry=False):
    os.chdir(root)
    cfg=configuration(config)
    todo=plan(stage)
    if dry:
        return todo
    marker=M/'RUN.json'
    if marker.exists() and not resume:
        raise ValueError('Existing study detected. Use --resume to validate and reuse its stages.')
    state=load(marker) if marker.exists() else {'id':'kerala-study-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'),
        'started':now(),'stages':{},'seed':cfg['seed'],'failures':[]}
    state.update(config=Path(config).resolve().relative_to(Path.cwd()).as_posix(),config_hash=sha(config))
    runs=state['stages']
    for name in todo:
        module,deps=DAG[name]
        mod=importlib.import_module('.'+module,__package__)
        signature=hashlib.sha256(str([sha(__file__),sha(mod.__file__),sha(config),*[runs[d]['signature'] for d in deps]]).encode()).hexdigest()
        step=runs.get(name,{})
        if step.get('status')=='executed' and signature==step['signature'] and verify(step['outputs']):
            print('Reused',name,flush=True)
            continue
        print(now(),name,flush=True)
        started=time.perf_counter()
        runs[name]=step={'started':now(),'status':'running','dependencies':deps,'signature':signature}
        save(marker,state)
        products.clear()
        try:
            step['summary']=getattr(mod,name)(cfg)
            step['outputs']=products.copy()
            step['status']='executed'
        except BaseException:
            step['status']='failed'
            state['failures'].append(dict(stage=name,time=now(),detail=traceback.format_exc()))
            raise
        finally:
            mem=psutil.Process().memory_info()
            step.update(end=now(),seconds=round(time.perf_counter()-started,3),peak_bytes=getattr(mem,'peak_wset',mem.rss))
            save(marker,state)
        print('Finished',name,step['seconds'],flush=True)
    return dict(id=state['id'],stages=todo,last=runs[todo[-1]]['summary'])
