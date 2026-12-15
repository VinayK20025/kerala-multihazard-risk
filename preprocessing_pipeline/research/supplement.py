"""Post-study evidence supplements. Never feed these diagnostics back into the fixed scoring design."""
from .assessment import *
from rasterio.warp import reproject, Resampling
import fnmatch
import pymupdf as pdf

def surface_water(g):
    """Treat a missing observation as unknown, even outside the water-only footprint."""
    out=D/'hydrology'
    rows=[]
    fields={}
    with rio.open(REF/'analysis_grid_250m.tif') as ref:
        for path in sorted(RAW.glob('KERALA_JRC*.tif')):
            if ' (1)' in path.name:
                continue
            with rio.open(path) as src:
                for band,k in enumerate(src.descriptions,1):
                    if k not in ['occurrence','seasonality','water_month_count']:
                        continue
                    key=k if k!='water_month_count' else k+path.stem[-5:]
                    dst=np.full(ref.shape,np.nan,'f')
                    reproject(rio.band(src,band),dst,dst_transform=ref.transform,dst_crs=ref.crs,
                              src_nodata=np.nan,dst_nodata=np.nan,resampling=Resampling.average)
                    v=dst[g.row,g.column]
                    limit=100 if k=='occurrence' else 12
                    valid=(v>=0)&(v<=limit)
                    fields[key]=np.where(valid,v,np.nan)
                    rows.append(dict(feature=key,source=path.as_posix(),sha256=sha(path),band=band,
                        units='percent' if k=='occurrence' else 'months',native_m=src.res[0],
                        domain='unmasked water observations within source extent only',
                        period='1984-2021' if k!='water_month_count' else path.stem[-4:],
                        method='average of observed source support only',observed=valid.sum(),missing=(~valid).sum(),
                        zero=(v==0).sum(),status='context only, incomplete footprint or observation quality'))
    bycell(out/'surface_water.parquet',g,fields)
    save(out/'surface_water.csv',pd.DataFrame(rows))

def overlaps(g):
    scores=hazard_frame()
    table=pd.read_csv(res(7)/'overlap.csv')
    outputs={}
    for pair in table.query('q == 0.9').itertuples():
        a,b=pair.a,pair.b
        ok=scores[[a,b]].notna().all(axis=1)
        high_a=top(scores.loc[ok,a].values,.9)
        high_b=top(scores.loc[ok,b].values,.9)
        code=high_a.astype(int)+2*high_b
        assert int((code==3).sum())==pair.both
        outputs[a+'__'+b]=full(len(g),ok,code)
    bycell(res(7)/'pairwise_P90.parquet',g,outputs,True)
    save(res(7)/'PAIR_CODES.md','# Pairwise upper-decile maps\n\nBand names separate the first and second hazard with a double underscore. Each pair uses its own common valid cells. Code 0 means neither reaches P90, 1 means the first only, 2 the second only, and 3 both. NoData marks cells without joint support. The thresholds describe relative scores. No cell represents verified absence.\n')

def documentation():
    rows=[]
    for p in (RAW/'Shoreline_Change_Atlas_Vol-III.pdf',RAW/'Vol-3-Full.pdf'):
        if not p.exists():
            continue
        with pdf.open(p) as doc:
            for i,page in enumerate(doc):
                t=page.get_text().lower()
                keys=['transect','kerala','erosion','shoreline','uncertainty','accuracy','wgs','datum','georeferenc','tide']
                rows.append(dict(document=p.name,page=i+1,text_characters=len(t),graphics=len(page.get_images()),
                      geospatial_viewport=doc.xref_get_key(page.xref,'VP')[0]!='null',**{k:t.count(k) for k in keys}))
    save(D/'shoreline/atlas_pages.csv',pd.DataFrame(rows))
    import hashlib
    records=[]
    for row in pd.read_csv(M.parent/'RESEARCH_DOCUMENT_INPUTS.csv').itertuples():
        file=Path.home()/'Downloads'/row.filename
        if not file.exists():
            file=file.parent/file.stem/file.name
        match=file.is_file() and sha(file)==row.sha256
        count=None
        if match:
            with pdf.open(file) as doc:
                count=len(doc)
        records.append(dict(name=row.filename,sha256=row.sha256,verified=match,pages=count))
    save(M/'document_check.csv',pd.DataFrame(records))
    return dict(atlas_pages=len(rows),document_matches=sum(r['verified'] for r in records))

def build():
    g=grid()
    print('Water and mapped overlap supplements',flush=True)
    surface_water(g)
    overlaps(g)
    return documentation()
