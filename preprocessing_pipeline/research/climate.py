"""Calendar-checked native-support descriptors and reserved fire observations."""
from .core import *
import zipfile, re, calendar
from scipy import stats
from pyproj import Transformer
import geopandas as gp
import pyogrio

def support(g,d):
    r,k=rio.transform.rowcol(d.transform,g.center_x_m,g.center_y_m)
    return np.where((r>=0)&(k>=0)&(r<d.height)&(k<d.width),r*d.width+k,-1)
def annual(x):
    y=x.values
    wet=y>=1
    def longest(a):
        return np.diff(np.r_[-1,np.flatnonzero(~a),len(a)]).max()-1
    return dict(total=y.sum(),prcptot=y[wet].sum(),wet_days=wet.sum(),wet_frequency=wet.mean(),
                sdii=y[wet].mean() if wet.any() else np.nan,r10=(y>=10).sum(),r20=(y>=20).sum(),
                cdd=longest(~wet),cwd=longest(wet),
                **{f'rx{k}day':np.convolve(y,np.ones(k),'valid').max() for k in (1,3,5,7)})
def climate(c):
    g=grid()
    folder=D/'climate/precipitation'
    p=next((I.parent/'phase_ii/climate').glob('imd_daily*.parquet'))
    a=read(p)
    dates=pd.date_range('2020-01-01','2025-12-31')
    x=a.pivot(index='time',columns='source_grid_cell_id',values='rain_mm_day')
    assert x.index.equals(dates) and x.min().min()>=0
    lookup=a.drop_duplicates('source_grid_cell_id').set_index('source_grid_cell_id')
    assert set(x.count())=={0,len(dates)}
    from scipy.spatial import cKDTree
    ds,idx=cKDTree(lookup[['longitude','latitude']]).query(g[['longitude','latitude']].values,p=np.inf)
    ids=np.where(ds<=.125,lookup.index.values[idx],-1)
    lookup['valid_days']=x.count()
    lookup['centres']=pd.Series(ids).value_counts().reindex(lookup.index,fill_value=0)
    save(folder/'domain.csv',lookup.reset_index())
    a=x.dropna(axis=1)
    thresholds=a.where(a>=1).quantile([.95,.99])
    rows=[]
    for i,series in a.items():
        for year,group in series.groupby(series.index.year):
            row=dict(imd_id=i,year=year,**annual(group))
            for q in [.95,.99]:
                t=thresholds.at[q,i]
                row[f'p{int(q*100)}_threshold']=t
                row[f'r{int(q*100)}p']=group[group>t].sum()
            for s,months in [('winter',[1,2]),('premonsoon',[3,4,5]),('sw',[6,7,8,9]),('ne',[10,11,12])]:
                row[s]=group[group.index.month.isin(months)].sum()
            for m,total in group.groupby(group.index.month).sum().items():
                row[f'month{m}']=total
            rows.append(row)
    rain=pd.DataFrame(rows)
    for k in ['total','sw','ne','premonsoon','winter']:
        rain[k+'_anomaly']=rain[k]-rain.groupby('imd_id')[k].transform('mean')
        rain[k+'_deficit']=(-rain[k+'_anomaly']).clip(lower=0)
    save(folder/'annual.parquet',rain)
    means=rain.groupby('imd_id').mean().drop(columns='year')
    means['annual_median']=rain.groupby('imd_id').total.median()
    means['annual_sd']=rain.groupby('imd_id').total.std()
    means['annual_cv']=means.annual_sd/means.total
    save(folder/'reference.csv',means.reset_index())
    fields='total annual_median annual_sd annual_cv wet_frequency prcptot rx1day rx3day rx5day rx7day sdii r10 r20 r95p r99p cdd cwd sw ne premonsoon'.split()
    v={k:pd.Series(ids).map(means[k]).astype('f') for k in fields}
    meta={k:('days' if k in ['cdd','cwd','r10','r20'] else 'ratio' if k in ['annual_cv','wet_frequency'] else
             'mm/wet day' if k=='sdii' else 'mm',p.as_posix(),'IMD 0.25 degree','2020–2025',
             'mean annual descriptor, within-year windows, wet >=1 mm, all wet days for P95 and P99') for k in fields}
    s=features(folder,g,v,meta)
    frames=[]
    atm=D/'climate/atmosphere'
    cols='tc_precip tc_tmax tc_tmin tc_aet tc_pet tc_deficit tc_soil tc_pdsi tc_vpd tc_wind'.split()
    for year in range(2018,2025):
        with rio.open(RAW/f'KERALA_TERRACLIMATE_{year}.tif') as d:
            if year==2018:
                tc=support(g,d)
                labels=d.descriptions
                trans=d.transform
            assert d.crs=='EPSG:32643' and d.descriptions==labels and d.transform==trans
            a=pd.DataFrame(d.read().reshape(10,-1).T,columns=cols).dropna()
            a['tc_id']=a.index
            a['year']=year
            assert (a.tc_tmax>=a.tc_tmin).all() and (a.tc_pet>0).all()
            a['p_pet']=a.tc_precip/a.tc_pet
            a['balance']=a.tc_precip-a.tc_pet
            a['dtr']=a.tc_tmax-a.tc_tmin
            frames.append(a)
    totals=pd.concat(frames)
    for name in ['tc_precip','tc_soil','tc_tmax','tc_deficit']:
        totals[name+'_anomaly']=totals[name]-totals.groupby('tc_id')[name].transform('mean')
    save(atm/'annual.parquet',totals)
    base=totals.groupby('tc_id').filter(lambda q:len(q)==7).groupby('tc_id').mean()
    base['tmax_sd']=totals.groupby('tc_id').tc_tmax.std()
    fields=cols+['p_pet','balance','dtr','tmax_sd']
    values={k:pd.Series(tc).map(base[k]).astype('f') for k in fields}
    units=['mm/year','C','C','mm/year','mm/year','mm/year','mm','index','kPa','m/s','ratio','mm/year','C','C']
    info={k:(u,'data/raw/KERALA_TERRACLIMATE_*.tif','5000 m export','2018–2024',
             'complete 7-year mean of '+method) for k,u,method in zip(fields,units,[*labels,'P/PET','P minus PET','mean Tmax minus Tmin','interannual Tmax SD'])}
    supports={'imd_id':ids,'tc_id':tc}
    for product,names in [('GPM_IMERG',['gpm_rate','gpm_error']),('ERA5LAND_TEMPERATURE',['era_air','era_dew','era_skin'])]:
        cubes=[]
        for yr in range(2018,2025):
            with rio.open(RAW/f'KERALA_{product}_{yr}.tif') as f:
                cubes.append(f.read().reshape(len(names),-1))
                if yr==2018:
                    sid=support(g,f)
                    supports[names[0]+'_id']=sid
                assert np.array_equal(sid,support(g,f))
        for k,b in zip(names,np.mean(cubes,axis=0)):
            values[k]=np.where(sid>=0,b[sid],np.nan)
            info[k]=('C' if k.startswith('era') else 'mm/h',f'data/raw/KERALA_{product}_*.tif','11132 m export','2018–2024','mean of annual means at source cell')
    bycell(I/'temporal/support.parquet',g,supports)
    s2=features(atm,g,values,info)
    return dict(rain=s,atmosphere=s2,valid_days=x.count().sum(),missing_days=x.isna().sum().sum(),complete_sources=len(means),
                excluded_sources=x.shape[1]-len(means),eligible_missing=int(v['total'].isna().sum()),complete_years=len(rain))


def drought(c):
    g=grid()
    lat,lon=np.floor(g.latitude*20).astype(int),np.floor(g.longitude*20).astype(int)
    ids=lat*10000+lon
    needed=set(ids)
    rows=[]
    series=[]
    src=RAW/'DroughtAtlas_v2.zip'
    with src.open('rb') as f:
        md5=hashlib.file_digest(f,'md5').hexdigest()
    with zipfile.ZipFile(src) as z:
        for name in z.namelist():
            if '/Gridded_SPEI/data_' not in name:
                continue
            y,x=map(float,name.split('_')[-2:])
            j=int(y*20)*10000+int(x*20)
            if j not in needed:
                continue
            a=np.fromstring(z.read(name).decode(),sep=' ').reshape(-1,6)
            dated=np.isfinite(a[:,1:3]).all(axis=1)
            assert np.isnan(a[~dated,1:]).all()
            assert np.array_equal((a[:,1]*12+a[:,2])[dated],np.arange(1901*12+1,2026*12+1)[dated])
            a=a[dated]
            s=pd.DataFrame(a[:,3:].astype('f'),columns=['spei1','spei4','spei12'])
            s['source_id']=j
            s['year']=a[:,1].astype(int)
            s['month']=a[:,2].astype(int)
            series.append(s)
            for era,lo,hi in [('baseline',*c['baseline']),('reserved',2011,2025)]:
                q=s[s.year.between(lo,hi)]
                for k in ['spei1','spei4','spei12']:
                    v=q[k].values
                    valid=np.isfinite(v)&(np.abs(v)<10)
                    flag=valid&(v<=-1)
                    runs=np.diff(np.r_[0,flag,0])
                    lengths=np.where(runs==-1)[0]-np.where(runs==1)[0]
                    rows.append(dict(source_id=j,latitude=y,longitude=x,period=era,scale=k,n=valid.sum(),
                        mean=v[valid].mean() if valid.any() else np.nan,sd=v[valid].std() if valid.any() else np.nan,
                        frequency=flag.mean() if valid.all() and len(v)==12*(hi-lo+1) else np.nan,duration=lengths.mean() if lengths.size else np.nan,
                        persistence=lengths.max(initial=0),severity=-v[flag].mean() if flag.any() else np.nan))
    out=D/'drought'
    save(out/'monthly.parquet',pd.concat(series,ignore_index=True))
    summary=pd.DataFrame(rows)
    save(out/'periods.csv',summary)
    values,meta={},{}
    for k,q in summary.query("period=='baseline' and n==360").groupby('scale'):
        for a,u in zip(['frequency','duration','persistence','severity'],['fraction','months','months','SPEI magnitude']):
            values[k+'_'+a]=ids.map(q.set_index('source_id')[a]).astype('f')
            meta[k+'_'+a]=(u,src.as_posix(),'0.05 degree','1981-2010','published monthly SPEI <= -1, '+a+' of runs, persistence = longest')
    bycell(out/'support.parquet',g,dict(atlas_id=ids))
    return dict(md5=md5,source_cells=len(series),**features(out,g,values,meta))

def wildfire(c):
    out=proc('validation')
    g=grid()
    data=[]
    for f in RAW.glob('DL_FIRE*.zip'):
        uri='zip://'+f.resolve().as_posix()
        for layer,_ in pyogrio.list_layers(uri):
            a=gp.read_file(uri,layer=layer,bbox=(74.8,8.2,77.5,12.9))
            if a.empty:
                continue
            a['source']=f.name+'/'+layer
            data.append(pd.DataFrame(a.drop(columns='geometry')))
    for f in RAW.glob('modis_*India.csv'):
        a=pd.read_csv(f,low_memory=False)
        a.columns=a.columns.str.upper()
        a=a[a.LATITUDE.between(8.2,12.9)&a.LONGITUDE.between(74.8,77.5)].copy()
        a['source']=f.name
        data.append(a)
    a=pd.concat(data,ignore_index=True)
    a['CONFIDENCE']=a.CONFIDENCE.astype(str).str.lower()
    a['date']=pd.to_datetime(a.ACQ_DATE,errors='coerce')
    a['screen']=((pd.to_numeric(a.CONFIDENCE,errors='coerce')>=80)|a.CONFIDENCE.isin(['h','high']))&(pd.to_numeric(a.TYPE,errors='coerce')==0)
    x,y=Transformer.from_crs(4326,32643,always_xy=True).transform(a.LONGITUDE,a.LATITUDE)
    a['cell_id']=(np.floor(y/250).astype('int64')<<32)+np.floor(x/250).astype('int64')
    a=a[a.cell_id.isin(g.cell_id)].copy()
    a['duplicate_group']=a.groupby(['date','cell_id','INSTRUMENT'],dropna=False).ngroup()
    fields=['cell_id','LATITUDE','LONGITUDE','date','SATELLITE','INSTRUMENT','CONFIDENCE','TYPE','FRP','source','screen','duplicate_group']
    save(out/'active_fire.parquet',a[fields].astype({'SATELLITE':str,'TYPE':str}))
    burns=[]
    qa=[]
    for f in sorted(RAW.glob('**/mcd64a1_burndate_*.tif')):
        year=int(f.stem[-4:])
        with rio.open(f) as d,rio.open(f.with_name(f.name.replace('burndate','qa'))) as flags:
            assert d.count==flags.count==12 and d.transform==flags.transform and d.crs==flags.crs
            for m in range(1,13):
                v=d.read(m)
                mask=(flags.read(m)&7)==3
                r,k=np.where(mask&(v>0)&(v<=365+calendar.isleap(year)))
                dates=pd.Timestamp(year,1,1)+pd.to_timedelta(v[r,k].astype(int)-1,unit='D')
                px,py=rio.transform.xy(d.transform,r,k)
                x,y=Transformer.from_crs(d.crs,32643,always_xy=True).transform(px,py)
                sid=(np.floor(y/250).astype('int64')<<32)+np.floor(x/250).astype('int64')
                burns.append(pd.DataFrame(dict(cell_id=sid,date=dates,band=m,source=f.name,x=x,y=y)))
                qa.append(dict(year=year,band=m,valid=int(mask.sum()),detections=len(r),month_mismatch=int((dates.month!=m).sum())))
    b=pd.concat(burns)
    b=b[b.cell_id.isin(g.cell_id)]
    save(out/'burns.parquet',b)
    save(out/'burn_quality.csv',pd.DataFrame(qa))
    return dict(detections=len(a),screened=int(a.screen.sum()),burns=len(b),monthly_bands=len(qa))
