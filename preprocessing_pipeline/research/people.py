"""Extensive quantities, administrative support, and independent evidence audit."""
from .core import *
from .physical import geo,zone,at,distance
import geopandas as gp
import shapely
from pyproj import Transformer
from numba import njit
from rasterio.features import rasterize
import zipfile

@njit(cache=True)
def lengths(coords,idx):
    # Split each segment at every crossing of a vertical or horizontal grid line.
    a=np.zeros((2071,1198))
    for j in range(1,len(idx)):
        if idx[j]!=idx[j-1]:
            continue
        x,y=coords[j-1]
        dx,dy=coords[j,0]-x,coords[j,1]-y
        length=np.hypot(dx,dy)
        x,y=(x-475500)/250,(1424750-y)/250
        dx,dy=dx/250,-dy/250
        tx=(np.floor(x)+1-x)/dx if dx>0 else (np.ceil(x)-1-x)/dx if dx<0 else np.inf
        ty=(np.floor(y)+1-y)/dy if dy>0 else (np.ceil(y)-1-y)/dy if dy<0 else np.inf
        t=0.
        while t<1:
            stop=min(tx,ty,1.)
            col=int(np.floor(x+dx*(t+stop)/2))
            row=int(np.floor(y+dy*(t+stop)/2))
            if 0<=col<1198 and 0<=row<2071:
                a[row,col]+=length*(stop-t)
            t=stop
            if tx<=stop:
                tx+=1/abs(dx)
            if ty<=stop:
                ty+=1/abs(dy)
    return a

def population(g):
    # Independent extensive benchmark over exactly the centre-selected reporting cells.
    xform=Transformer.from_crs(4326,32643,always_xy=True)
    total=np.zeros((2071,1198))
    n=np.zeros_like(total)
    with rio.open(next(RAW.glob('ind_pop*2024*.tif'))) as f:
        assert f.crs=='EPSG:4326'
        w=rio.windows.from_bounds(74.7,8.1,77.6,13,f.transform).round_offsets().round_lengths()
        for start in range(int(w.row_off),int(w.row_off+w.height),128):
            a=f.read(1,window=rio.windows.Window(w.col_off,start,w.width,128),masked=True)
            r,k=np.where(~np.ma.getmaskarray(a)&(a.data>=0))
            lon,lat=f.transform*(k+w.col_off+.5,r+start+.5)
            x,y=xform.transform(lon,lat)
            rows,cols=np.floor((1424750-y)/250).astype(int),np.floor((x-475500)/250).astype(int)
            ok=(rows>=0)&(cols>=0)&(rows<2071)&(cols<1198)
            np.add.at(total,(rows[ok],cols[ok]),a.data[r[ok],k[ok]])
            np.add.at(n,(rows[ok],cols[ok]),1)
    return at(g,np.where(n>0,total,np.nan))

def exposure(c):
    g=grid()
    out=proc('exposure')
    p=read(OLD)
    src=population(g)
    pop=p.worldpop_estimated_persons_2024
    stats=dict(source_centres=float(np.nansum(src)),sum_resampling=pop.sum(),relative_difference=pop.sum()/np.nansum(src)-1,
               observed=int(pop.notna().sum()),missing=int(pop.isna().sum()))
    assert abs(stats['relative_difference'])<.02,stats
    # Equal-area cell footprint by transformation of all four corners.
    t=Transformer.from_crs(32643,6933,always_xy=True)
    corners=[t.transform(g.center_x_m+x,g.center_y_m+y) for x,y in [(-125,-125),(125,-125),(125,125),(-125,125)]]
    x,y=corners[0]
    area=sum((x1-x)*(y2-y)-(x2-x)*(y1-y) for (x1,y1),(x2,y2) in zip(corners,corners[1:]))/2e6
    v=dict(persons=pop,source_centres=src,persons_km2=pop/area,area_km2=area,land_km2=area*g.land_fraction_4x4_estimate)
    for k,j in [('built_up','built'),('tree_cover','tree'),('cropland','crop')]:
        v[j+'_km2']=p['worldcover_fraction_'+k]*v['land_km2']
    for name,key,idcol in [('udise_schools','school','udise_sch_'),('nhp_hospitals','hospital','Sr_No')]:
        a=geo(name)
        a=a[a.geometry.geom_type=='Point'].drop_duplicates(idcol)
        cols=np.floor((a.geometry.x-475500)/250)
        rows=np.floor((1424750-a.geometry.y)/250)
        counts=(rows*1198+cols).where(cols.between(0,1197)).value_counts()
        v[key+'_records']=(g.row*1198+g.column).map(counts).fillna(0).astype(int)
        stats[key]=dict(unique=len(a),linked=int(v[key+'_records'].sum()))
    net=gp.read_parquet(I/'extracted/osm.parquet')
    for kind in ['road','rail']:
        geom=net[net.kind==kind].geometry
        a=lengths(*shapely.get_coordinates(geom.array,return_index=True))
        v[kind+'_km']=at(g,a)/1000
        stats[kind]=v[kind+'_km'].sum()
        if kind=='road':
            road_dist=distance(g,a>0)
    bycell(out/'assets.parquet',g,v,True)
    bycell(proc('predictors')/'access.parquet',g,dict(road_distance_m=road_dist))
    zones={k:zone(g,n,j) for k,n,j in [('subdistrict_id','lgd_subdistricts','subdt_lgd'),
                ('panchayat_id','lgd_panchayats','gpcode'),('subbasin_id','wris_subbasin','sub_basin')]}
    bycell(REF/'phase_iii_admin.parquet',g,zones)
    access={}
    for f in RAW.glob('gee*/map*/*minutes.tif'):
        with rio.open(f) as d:
            r,k=rio.transform.rowcol(d.transform,g.longitude,g.latitude)
            ok=(r>=0)&(k>=0)&(r<d.height)&(k<d.width)
            a=np.full(len(g),np.nan)
            a[ok]=d.read(1)[r[ok],k[ok]]
            access[f.stem]=np.where(a>=0,a,np.nan)
    bycell(proc('coping_capacity')/'travel_proxy.parquet',g,access)
    save(proc('vulnerability')/'sources.csv',pd.read_csv(M.parent/'VULNERABILITY_INDICATOR_REGISTRY.csv'))
    return {**stats,'administrative_links':{k:int(a.notna().sum()) for k,a in zones.items()},
            'access_coverage':{k:float(np.isfinite(a).mean()) for k,a in access.items()}}


def validation(c):
    out=proc('validation')
    g=grid()
    summaries={}
    for h in ['flood','landslide']:
        a=read(P/f'hazards/phase_ii/{h}/observations.parquet')
        geom=shapely.from_wkb(a.geometry_wkb.values,on_invalid='ignore')
        a['valid_geometry']=shapely.is_valid(geom)&~shapely.is_empty(geom)
        year_only=a.observed_at.fillna('').str.fullmatch(r'\d{4}')
        a['event_date']=pd.to_datetime(a.observed_at.mask(year_only),format='mixed',dayfirst=True,errors='coerce')
        a['duplicate_group']=a.groupby(['geometry_wkb','observed_at'],dropna=False).ngroup()
        a['spatial_accuracy']='unreported'
        a['observation_date']='unknown'
        a['temporal_accuracy']=np.select([year_only,a.event_date.notna()],['year only','reported day'],'unknown or narrative')
        a['confidence']='candidate'
        a['dependency']='historical inventory excluded from features, post-event cover and temporal overlap possible'
        a['independence']='descriptive only, sampling frame unresolved'
        a['domain']='mapped records intersecting land cells, unsurveyed area unknown'
        save(out/(h+'.parquet'),a)
        summaries[h]=dict(rows=len(a),geometry=a.valid_geometry.sum(),dates=a.event_date.notna().sum(),
                          matched_cells=a.cell_id.isin(g.cell_id).sum(),duplicates=a.duplicated('duplicate_group').sum())
    # GFD masks have a slope filter. Use only as a circularity-sensitive diagnostic.
    inputs=[]
    masks={}
    for f in sorted(RAW.glob('gee*/global*/event*.tif')):
        with rio.open(f) as d:
            assert d.count==5 and d.crs=='EPSG:4326'
            r,k=rio.transform.rowcol(d.transform,g.longitude,g.latitude)
            ok=(r>=0)&(k>=0)&(r<d.height)&(k<d.width)
            x=d.read()[:,r[ok],k[ok]]
            inside=(x[2]>0)&(x[4]==0)&np.isin(x[0],[0,1])
            positive=inside&(x[0]==1)&(x[1]>0)
            code=np.full(len(g),-1,dtype='int8')
            code[ok]=np.select([positive,inside],[1,0],-1)
            masks[f.stem]=code
            inputs.append(dict(source=f.as_posix(),footprint=int(inside.sum()),observations=int(positive.sum()),
                           status='conditional on GFD band order, excludes permanent water, slope-dependent'))
    bycell(out/'gfd_coverage.parquet',g,masks)
    for f in RAW.glob('DFO*zip'):
        with zipfile.ZipFile(f) as z, rio.open('zip://'+f.resolve().as_posix()+'!'+z.namelist()[0]) as d:
            overlap=not rio.coords.disjoint_bounds(d.bounds,(74.8,8.2,77.5,12.9))
            inputs.append(dict(source=f.as_posix(),status='verify geographic intersection' if overlap else 'outside study extent'))
    save(out/'flood_sources.csv',pd.DataFrame(inputs))
    save(out/'observation_roles.csv',pd.DataFrame([
        ('inventory polygons','district reporting footprint','unknown exact flood extent'),
        ('GFD','secondary area diagnostic','slope mask and uncertain export order'),
        ('DANS and GSI','point diagnostic','dates, survey area and duplicates unresolved'),
        ('MCD64A1','burned-pixel diagnostic','agricultural vs wildfire unresolved'),
        ('FIRMS','active fire diagnostic','detection bias and land use unresolved'),
        ('SPEI 2011-25','temporal contrast','same source series, overlap with TerraClimate'),
        ('coastal atlas','withheld','positional accuracy and dated geometry unavailable')],
        columns=['source','role','limits']))
    return summaries
