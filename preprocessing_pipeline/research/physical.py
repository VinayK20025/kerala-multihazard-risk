"""Native terrain summaries, substrate classes, surface cover and drainage context."""
from .core import *
import subprocess, shutil
import geopandas as gp
from rasterio.features import rasterize
from scipy import ndimage as nd
from scipy.spatial import cKDTree
from pyproj import Transformer
from skimage.morphology import reconstruction
import shapely

def burn(gdf,values=1,fill=0,touch=False):
    with rio.open(REF/'analysis_grid_250m.tif') as ref:
        return rasterize(gdf.geometry if np.isscalar(values) else zip(gdf.geometry,values),
                         out_shape=ref.shape,transform=ref.transform,fill=fill,all_touched=touch,dtype='int32')
def at(g,a):
    return a[g.row,g.column]
def distance(g,mask):
    assert mask.any()
    return at(g,nd.distance_transform_edt(~mask.astype(bool))*250).astype('float32')
def geo(name):
    a=gp.read_file(RAW/(name+'.geojson')).to_crs(32643)
    a.geometry=a.make_valid()
    return a[a.geometry.notna() & ~a.is_empty].copy()
def zone(g,name,field):
    a=geo(name)
    ids,labels=pd.factorize(a[field])
    x=burn(a,ids+1)
    count=burn(a,ids+1,touch=False)
    assert np.array_equal(x,count)
    r=pd.Series(at(g,x)).map(dict(enumerate(labels,1)))
    return r
def terrain(c):
    g=grid()
    path=next((D.parent/'phase_ii/terrain').glob('*.tif'))
    dst=D/'terrain'
    k='zmin zmax zsd slope_max slope_p90 low5 profile_curvature plan_curvature laplacian'.split()
    vals={j:np.full(len(g),np.nan,'f') for j in k}
    with rio.open(path) as src:
        assert src.res==(30,30) and src.descriptions[:2]==('elevation_m','slope_degree')
        # Native centres inside the reporting footprint. Use a halo for second derivatives.
        for start in range(0,len(g),6000):
            q=g.iloc[start:start+6000]
            rr,cc=rio.transform.rowcol(src.transform,q.center_x_m-125,q.center_y_m+125)
            r0,c0=rr.min()-3,cc.min()-3
            z,s=src.read([1,2],window=rio.windows.Window(c0,r0,cc.max()-c0+14,rr.max()-r0+14),
                         masked=True,boundless=True).filled(np.nan)
            row=rr[:,None,None]-r0+np.arange(10)[None,:,None]
            col=cc[:,None,None]-c0+np.arange(10)[None,None,:]
            x,y=src.transform*(col+c0+.5,row+r0+.5)
            dx=x-q.center_x_m.values[:,None,None]
            dy=y-q.center_y_m.values[:,None,None]
            sel=(dx>=-125)&(dx<125)&(dy>-125)&(dy<=125)
            a,b=np.where(sel,z[row,col],np.nan),np.where(sel,s[row,col],np.nan)
            zy,zx=np.gradient(z,30.)
            yy,xy=np.gradient(zy,30.)
            _,xx=np.gradient(zx,30.)
            mag=zx*zx+zy*zy
            with np.errstate(divide='ignore',invalid='ignore'):
                prof=-(xx*zx*zx+2*xy*zx*zy+yy*zy*zy)/(mag*(1+mag)**1.5)
                plan=(xx*zy*zy-2*xy*zx*zy+yy*zx*zx)/mag**1.5
            def avg(v):
                return np.nanmean(np.where(sel,v[row,col],np.nan),axis=(1,2))
            axes=(1,2)
            import warnings
            with warnings.catch_warnings():
                warnings.filterwarnings('ignore',category=RuntimeWarning)
                arrays=[np.nanmin(a,axes),np.nanmax(a,axes),np.nanstd(a,axes),np.nanmax(b,axes),
                        np.nanpercentile(b,90,axis=axes),np.nanmean(np.where(np.isfinite(a),a<=5,np.nan),axes),
                        avg(prof),avg(plan),avg(xx+yy)]
            for j,v in zip(k,arrays):
                vals[j][start:start+len(q)]=v
    meta={j:(u,path.as_posix(),'30 m','static SRTM','native centre bins, '+j+' with 30 m gradients for curvature')
          for j,u in zip(k,['m','m','m','degree','degree','fraction','1/m','1/m','1/m'])}
    z=canvas(g,read(OLD,['elevation_m']).elevation_m)
    valid=np.isfinite(z)
    for m in c['terrain_scales_m']:
        w=2*(m//250)+1
        den=nd.uniform_filter(valid.astype(float),w)
        av=nd.uniform_filter(np.where(valid,z,0).astype(float),w)/np.maximum(den,1e-8)
        hi=nd.maximum_filter(np.where(valid,z,-np.inf),w)
        lo=nd.minimum_filter(np.where(valid,z,np.inf),w)
        for key,a in [('relative',z-av),('relief',hi-lo),('valley_depth',hi-z)]:
            j=f'{key}_{m}m'
            vals[j]=at(g,np.where((den>=.5)&valid,a,np.nan)).astype('f')
            meta[j]=('m',OLD.as_posix(),'250 m terrain mean','static SRTM',f'{key} in square half-width {m} m, >=50% support')
    return features(dst,g,vals,meta)

def soil(c):
    g=grid()
    with rio.open(RAW/'HWSD2.bil') as d:
        assert d.crs.is_geographic
        rr,cc=rio.transform.rowcol(d.transform,g.longitude,g.latitude)
        a=d.read(1,window=rio.windows.Window(cc.min(),rr.min(),np.ptp(cc)+1,np.ptp(rr)+1))
        codes=a[rr-rr.min(),cc-cc.min()]
    ids=','.join(str(x) for x in np.unique(codes) if 0<x<65535)
    target=I/'decoded/HWSD2.tsv'
    # Keep Access lock files outside raw, even with a read-only connection.
    temp=I/'decoded/soil_readonly.mdb'
    shutil.copyfile(RAW/'HWSD2.mdb',temp)
    try:
        with atomic(target) as t:
            subprocess.run(['powershell','-NoProfile','-File',str(Path(__file__).with_name('soil.ps1')),
                            str(temp.resolve()),str(t.resolve()),ids],check=True)
    finally:
        temp.unlink(missing_ok=True)
    a=pd.read_csv(target,sep='\t',encoding='utf-8-sig')
    a=a.query('TOPDEP == 0 and BOTDEP == 20 and SHARE > 0').sort_values(['SHARE','SEQUENCE'],ascending=[False,True])
    a=a.drop_duplicates('HWSD2_SMU_ID').set_index('HWSD2_SMU_ID')
    assert len(a)>0
    values,meta={},{}
    for k,u in zip('SAND SILT CLAY BULK ORG_CARBON TEXTURE_USDA DRAINAGE AWC ROOT_DEPTH'.split(),
                   ['wt %']*3+['g/cm3','wt %','class','class','mm','class']):
        v=a[k]
        if u!='class':
            v=pd.to_numeric(v.astype(str).str.replace(',','.'),errors='coerce')
            v=v.where(v>=0)
        values['soil_'+k]=pd.Series(codes).map(v)
        meta['soil_'+k]=(u,'data/raw/HWSD2.mdb and HWSD2.bil','30 arcsec mapping unit','HWSD2 static compilation',
                          'highest-share D1 (0–20 cm), first sequence at ties. AWC and root depth refer to profile')
    save(D/'soil/dominant_component.csv',a.reset_index())
    bycell(D/'soil/support.parquet',g,dict(unit=codes,soil_pixel=rr*43200+cc))
    return features(D/'soil',g,values,meta)

def geology(c):
    g=grid()
    lines=geo('gsi_lineaments_250k')
    mask=burn(lines,touch=True)
    v={'lineament_distance_m':distance(g,mask),'lineament_occupancy':at(g,nd.uniform_filter(mask.astype('f'),9)),
       'formation':zone(g,'gsi_geology_2m','index_')}
    meta={k:(u,'data/raw/gsi_'+src+'.geojson',scale,'static mapping, survey date unknown',method)
          for k,u,src,scale,method in zip(v,['m','fraction','category'],['lineaments_250k']*2+['geology_2m'],
          ['1:250000']*2+['1:2000000'],['distance to mapped lineament cells, includes ridges','9 x 9 fraction of line cells','formation at centre'])}
    return features(D/'geology',g,v,meta)

def vegetation(c):
    g=grid()
    a=read(OLD).filter(regex='^worldcover_fraction_')
    a.columns=a.columns.str.replace('worldcover_fraction_','')
    assert (a.sum(axis=1)-1).abs().max()<1e-5
    fuel=a.tree_cover+a.grassland+a.shrubland
    tree=canvas(g,a.tree_cover>=.5)
    edge=np.zeros_like(tree)
    for axis in (0,1):
        diff=np.abs(np.diff(tree,axis=axis,append=np.nan))
        edge+=np.nan_to_num(diff)
    v=dict(fuel=fuel,vegetated=fuel+a.cropland+a.mangroves,lc_diversity=-(a*np.log(a.clip(lower=1e-10))).sum(axis=1),
           fragmentation=1-(a*a).sum(axis=1),tree_edge_km_km2=at(g,nd.uniform_filter(edge,5))*4)
    meta={k:(u,'ESA WorldCover v200 via '+str(OLD.as_posix()),'10 m fractions','2021',method) for k,u,method in
          zip(v,['fraction','fraction','nats','index','km/km2'],['tree+grass+shrub','fuel+crop+mangrove','Shannon','Gini-Simpson within-cell mix',
          'tree majority transitions in 5 x 5 reporting window, edge support partial'])}
    bycell(D/'vegetation/cover.parquet',g,{'tree':a.tree_cover,'grass':a.grassland,'shrub':a.shrubland})
    return features(D/'landcover',g,v,meta)

def coastal(c):
    g=grid()
    osm=gp.read_parquet(I/'extracted/osm.parquet')
    shore=osm[osm.kind=='shore']
    line=burn(shore,touch=True).astype(bool)
    z=canvas(g,read(OLD,['elevation_m']).elevation_m)
    domain=np.isfinite(z)
    # A shore may fall between centres. Only seed adjacent terrain. Propagate maximum barrier height.
    seed=nd.binary_dilation(line)&domain
    floor=np.where(domain,np.maximum(z,0),5000)
    spill=reconstruction(np.where(seed,floor,5000),floor,method='erosion',footprint=nd.generate_binary_structure(2,1))
    dist=distance(g,line)
    v={'coast_distance_m':dist,'spill_m':at(g,np.where(spill<5000,spill,np.nan))}
    for kind in ['tidal_channel','structure']:
        if (osm.kind==kind).any():
            v[kind+'_distance_m']=distance(g,burn(osm[osm.kind==kind],touch=True))
    for km,m in zip(c['coast_km'],c['coast_m']):
        v[f'connected_{km}km']=(dist<=km*1000)&(v['spill_m']<=m)
    idx=burn(shore,np.arange(1,len(shore)+1),touch=True)
    seg=shore.copy()
    seg['segment']=np.arange(1,len(seg)+1)
    seg['position_error_m']=np.nan
    seg['epoch']='undated single OSM extract'
    save(D/'shoreline/segments.parquet',seg)
    bycell(D/'shoreline/link.parquet',g,{'segment':at(g,idx),'seed':at(g,seed)})
    meta={k:('boolean' if 'connected' in k else 'm','OSM southern-zone PBF and SRTM','mapped lines and 250 m terrain',
             'single snapshot, shoreline epoch unresolved','four-neighbour minimum spill barrier or distance to intersected cells') for k in v}
    return features(D/'shoreline',g,v,meta)

def cyclone(c):
    g=grid()
    t=read(next((I.parent/'phase_ii/cyclone').glob('*.parquet')))
    assert t.ISO_TIME.notna().all() and t.SID.nunique()==702
    a=t[t.ISO_TIME.dt.year.between(*c['storm_period'])].sort_values(['SID','ISO_TIME']).copy()
    a['x'],a['y']=Transformer.from_crs(4326,32643,always_xy=True).transform(a.LON,a.LAT)
    for k in ['WMO_WIND','WMO_PRES']:
        a[k]=pd.to_numeric(a[k],errors='coerce')
    tracks=[]
    for sid,s in a.groupby('SID'):
        for _,q in s.groupby(s.ISO_TIME.diff().gt(pd.Timedelta(hours=12)).cumsum()):
            coords=q[['x','y']].drop_duplicates()
            geom=shapely.LineString(coords) if len(coords)>1 else shapely.Point(coords.values[0])
            tracks.append((sid,geom,q.ISO_TIME.min(),q.WMO_WIND.max(),q.WMO_PRES.min()))
    tr=gp.GeoDataFrame(tracks,columns=['SID','geometry','start','wind_kt','pressure_mb'],crs=32643)
    save(D/'cyclone/tracks.parquet',tr)
    # 1 km sampling along segments for distance, one vote per storm.
    dist=np.full(len(g),np.inf)
    count=np.zeros(len(g),int)
    xy=g[['center_x_m','center_y_m']].values
    for _,q in tr.groupby('SID'):
        coords=shapely.get_coordinates(shapely.segmentize(q.geometry.array,1000))
        if not ((coords[:,0]>280000)&(coords[:,0]<970000)&(coords[:,1]>710000)&(coords[:,1]<1620000)).any():
            continue
        d=cKDTree(coords).query(xy,workers=4,distance_upper_bound=200001)[0]
        np.minimum(dist,d,out=dist)
        count+=d<=100000
    v={'storm_distance_km':np.minimum(dist,200000)/1000,'storms_100km':count}
    return features(D/'cyclone',g,v,{k:(u,'IBTrACS NI v04r01','regional tracks, 1 km along-track samples',
        '1980–2024','minimum distance capped at 200 km or distinct SIDs within 100 km, gaps >12 h split') for k,u in zip(v,['km','storms'])})

def hydrology(c):
    from .drainage import drainage
    return drainage(c)
