"""Reconcile local inventories and reserve observation sources before feature construction."""
from .core import *
import subprocess, shutil, re
from importlib.metadata import version
import geopandas as gp
import pyarrow.parquet as pq

def audit(c):
    for sub in 'extracted decoded cleaned reprojected mosaics temporal hydrology shoreline quality_masks'.split():
        (I/sub).mkdir(parents=True,exist_ok=True)
    for sub in 'vulnerability coping_capacity predictors'.split():
        proc(sub).mkdir(parents=True,exist_ok=True)
    files=pd.read_csv(M.parent/'MASTER_FILE_INVENTORY.csv')
    n=check_raw()
    assert n==c['raw_count']
    old={}
    for line in (M.parent/'phase_ii/OUTPUT_CHECKSUMS.sha256').read_text().splitlines():
        h,p=line.split('  ')
        assert sha(p)==h,p
        old[p]=h
    hist={p.as_posix():sha(p) for p in R.parent.rglob('*') if p.is_file() and R not in p.parents}
    save(M/'historical.json',dict(old,**hist))
    g=grid()
    with rio.open(REF/'analysis_grid_250m.tif') as ref,rio.open(REF/'kerala_land_mask_250m.tif') as mask:
        cfg=c['grid']
        assert [ref.width,ref.height]==[cfg['width'],cfg['height']]
        assert ref.crs==cfg['crs'] and list(ref.transform)[:6]==cfg['transform']
        assert ref.transform==mask.transform and ref.crs==mask.crs
        assert np.array_equal(mask.read(1)==1,canvas(g,1)==1)
        assert np.array_equal(ref.read(1)[g.row,g.column],g.cell_id)
        assert np.array_equal(ref.read(1)!=-1,mask.read(1)!=255)
        assert len(g)==g.cell_id.nunique()==cfg['cells']
        assert g.land_fraction_4x4_estimate.between(0,1).all()
        outline=gp.read_file(REF/'kerala_boundary.gpkg').to_crs(6933)
        info=dict(bounds=list(ref.bounds),land=len(g),area_km2=outline.area.sum()/1e6,
                  buffer=int((mask.read(1)!=255).sum()),**cfg)
    save(M/'GRID.json',info)
    registry=pd.read_csv(M.parent/'LOGICAL_DATASET_REGISTRY.csv')
    provenance=pd.read_csv(M.parent/'DATASET_PROVENANCE.csv')
    assert set(files.dataset_id)==set(registry.dataset_id)==set(provenance.dataset_id)
    assert len(registry)==registry.dataset_id.nunique()==c['groups']
    def disposition(r):
        if r.file_size_bytes==0:
            return 'invalid','empty file'
        s=r.relative_path.lower()
        for pattern,kind,reason in [
            ('pdf|readme|citation|\\.md$','documentation','retain at source support'),
            ('inventory|landslide|fire|dfo_|flood_database|ndem_all_india','evaluation','reserve observations and review quality'),
            ('worldcover.*map|ind_pop_|srtm_gl1_003_mosaic|hydrosheds|imdweb|terraclimate|droughtatlas_v2|southern-zone','primary','physical features or counts with coverage gates'),
            ('hwsd2|gsi_|wris_|lgd_|era5land_temperature|ibtracs.ni|gpm_imerg|jrc_|boundaries|core_mws','supplementary','check native support and definitions'),
            ('hospital|healthcare|schools|highways|airport','exposure','mapped records with incomplete enumeration'),
            ('census|households|population','vulnerability','administrative context only'),
            ('clinic|facility|emergency','coping capacity','service capacity unverified')]:
            if re.search(pattern,s):
                return kind,reason
        if pd.notna(r.exact_duplicate_group_id):
            return 'duplicate','checksum group retained'
        return 'deferred','unverified definition, geography, time or redundant source'
    files[['category','reason']]=[disposition(r) for r in files.itertuples()]
    save(M/'MASTER_DATASET_INVENTORY.csv',files)
    def join(x):
        return ' | '.join(sorted(set(x.astype(str))))
    grouped=files.groupby('dataset_id').agg({'category':join,'reason':join,'sha256':join,'detected_format':join})
    reg=provenance.join(grouped,on='dataset_id').fillna('unresolved')
    for k in ['version','valid_domain','derived_checksum']:
        reg[k]='unresolved' if k!='derived_checksum' else 'see stage manifests for generated products'
    save(M/'DATASET_PROVENANCE.csv',reg)
    save(M/'RESERVED_EVIDENCE.csv',files.loc[files.category=='evaluation'])
    save(M/'DAG.json',DAG)
    src=Path('data/metadata/phase_ii')
    phase2=load(src/'PREPROCESSING_DASHBOARD.json')
    assert len(pd.read_csv(src/'SCIENTIFIC_BLOCKERS.csv'))==15
    assert len(pd.read_csv(src/'MASTER_FEATURE_DICTIONARY.csv'))==47
    assert len(pq.ParquetFile(OLD).schema.names)==55
    git=subprocess.run(['git','status','--short'],capture_output=True,text=True)
    save(M/'initial_git.txt',git.stdout or git.stderr)
    versions={k:version(k) for k in 'numpy scipy pandas geopandas shapely pyarrow rasterio pyproj scikit-learn matplotlib numba psutil nbformat nbclient ipykernel pytest pyogrio pyyaml scikit-image pymupdf'.split()}
    save(M/'environment.txt',''.join(f'{k}=={v}\n' for k,v in versions.items()))
    damaged=[]
    for p in P.rglob('*.parquet'):
        if 'phase_iii' in str(p):
            continue
        try:
            pq.ParquetFile(p)
        except Exception as e:
            damaged.append([p.as_posix(),str(e)[:100]])
    s=dict(raw=n,bytes=int(files.file_size_bytes.sum()),groups=len(reg),zip=int((files.extension=='.zip').sum()),
           prior_verified=len(old),prior_reports=len(hist),phase2=phase2['run_id'],invalid_parquet=damaged,
           free=shutil.disk_usage('.').free,ram=psutil.virtual_memory().total,cpu=os.cpu_count(),
           python=platform.python_version(),categories=files.category.value_counts().to_dict(),grid=info)
    save(M/'REPOSITORY_AUDIT.json',s)
    return s

def vectors(c):
    src=next(RAW.glob('*.osm.pbf'))
    # Read the mapped network directly. Empty GeoJSON exports are unsuitable.
    a=gp.read_file(src,layer='lines',bbox=(74.5,8,77.7,13.1),engine='pyogrio',
        where="""waterway IN ('stream','river','tidal_channel') OR railway='rail'
        OR highway IN ('motorway','trunk','primary','secondary','tertiary','residential','unclassified')
        OR other_tags LIKE '%"natural"=>"coastline"%' OR other_tags LIKE '%"man_made"=>"groyne"%'""")
    a=a.to_crs(32643)
    a['kind']=np.select([a.other_tags.fillna('').str.contains('coastline'),a.waterway.notna(),a.highway.notna(),
                         a.railway.notna()],['shore',a.waterway.fillna('unknown').astype(str).to_numpy(dtype=str),'road','rail'],'structure')
    print(a.kind.value_counts(),flush=True)
    assert {'river','road','shore'}<=set(a.kind)
    save(I/'extracted/osm.parquet',a[['osm_id','kind','geometry']])
    return a.kind.value_counts().to_dict()
