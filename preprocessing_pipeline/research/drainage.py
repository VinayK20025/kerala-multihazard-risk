"""Audit native HydroSHEDS topology, with cut-edge and outlet accounting."""
from .core import *
from .physical import burn,geo,distance,at
import geopandas as gp
from scipy import ndimage as nd
from rasterio.warp import reproject,Resampling
from skimage.morphology import reconstruction
from numba import njit

@njit(cache=True)
def route(z,dest,order,acc,threshold):
    h=np.full(z.size,np.nan)
    terminal=np.full(z.size,-1)
    stream=np.zeros(z.size,np.int32)
    branches=stream.copy()
    for i in order:
        if acc[i]<threshold:
            continue
        stream[i]=max(1,stream[i]+(branches[i]>1))
        j=dest[i]
        if j>=0:
            if stream[i]>stream[j]:
                stream[j]=stream[i]
                branches[j]=1
            elif stream[i]==stream[j]:
                branches[j]+=1
    for i in order[::-1]:
        j=dest[i]
        if stream[i]>0:
            h[i]=z[i]
        elif j>=0:
            h[i]=h[j]
        terminal[i]=i if j<0 else terminal[j]
    return z-h,terminal,stream

def drainage(c):
    g=grid()
    out=D/'hydrology'
    with rio.open(next(RAW.glob('**/*direction*15*.tif'))) as f, rio.open(next(RAW.glob('**/*accumulation*15*.tif'))) as a:
        assert f.transform==a.transform and f.shape==a.shape
        d,acc=f.read(1),a.read(1)
        rr,cc=rio.transform.rowcol(f.transform,g.longitude,g.latitude)
        z=np.full(f.shape,np.nan,'f')
        with rio.open(next((I.parent/'phase_ii/terrain').glob('*.tif'))) as dem:
            reproject(rio.band(dem,1),z,dst_transform=f.transform,dst_crs=f.crs,dst_nodata=np.nan,resampling=Resampling.average)
        water=gp.read_parquet(I/'extracted/osm.parquet')
        lakes=geo('wris_lakes')
        reservoir=geo('wris_reservoirs')
        from rasterio.features import rasterize
        preserve=rasterize(list(lakes.geometry)+list(reservoir.geometry),out_shape=d.shape,transform=f.transform).astype(bool)
        valid=(d!=247)&(acc>0)&np.isfinite(z)
        assert np.array_equal(d==247,acc==0)
        floor=np.where(valid,z,-10000)
        border=valid&~nd.binary_erosion(valid,border_value=0)
        seeds=border|preserve|~valid|(d==0)
        filled=reconstruction(np.where(seeds,floor,5000),floor,method='erosion')
        with atomic(out/'conditioned_native.tif') as t, rio.open(t,'w',driver='GTiff',width=f.width,height=f.height,
            crs=f.crs,transform=f.transform,nodata=-10000,dtype='float32',count=1,compress='deflate') as w:
            w.write(filled.astype('f'),1)
        ix=np.arange(d.size).reshape(d.shape)
        dest=np.full(d.shape,-1,int)
        for k,(dr,dc) in enumerate([(0,1),(1,1),(1,0),(1,-1),(0,-1),(-1,-1),(-1,0),(-1,1)]):
            r,l=np.where(valid&(d==2**k))
            ok=(r+dr>=0)&(r+dr<f.height)&(l+dc>=0)&(l+dc<f.width)
            r,l=r[ok],l[ok]
            dest[r,l]=ix[r+dr,l+dc]
        a1=acc.ravel().astype(float)
        links=dest.ravel()
        cut=(links>=0)&~valid.ravel()[links]
        violation=(links>=0)&~cut&(a1[links]<=a1)
        links[cut|violation]=-1
        good=links>=0
        delta=a1-1-np.bincount(links[good],a1[good],minlength=d.size)
        order=np.argsort(a1)
        order=order[valid.ravel()[order]]
        summaries=[]
        bycell(I/'hydrology/support.parquet',g,dict(hydro_id=ix[rr,cc]))
        slopes=np.hypot(*np.gradient(np.where(valid,z,np.nan),460))
        area=acc.astype(float)*np.cos(np.deg2rad(f.transform.f+f.transform.e*(np.arange(f.height)[:,None]+.5)))*(111320*f.res[0])**2
        sca=area/460
        river=burn(water[water.kind=='river'],touch=True)
        values={'upstream_cells':np.where(valid,acc,np.nan)[rr,cc],'upstream_km2':np.where(valid,area*1e-6,np.nan)[rr,cc],
                'twi':np.log(sca.clip(1)/np.maximum(slopes,np.tan(np.deg2rad(.1))))[rr,cc],
                'stream_power':(sca*slopes)[rr,cc],'specific_area_m':np.where(valid,sca,np.nan)[rr,cc],
                'river_distance_m':distance(g,river),'stream_distance_m':distance(g,burn(water[water.kind=='stream'],touch=True)),
                'water_distance_m':distance(g,burn(geo('wris_waterbodies'),touch=True)),
                'reservoir_distance_m':distance(g,burn(reservoir,touch=True))}
        units=['cells','km2','index','m','m']+['m']*4
        for threshold in c['stream_cells']:
            hand,basin,stream=route(np.where(valid,z,np.nan).ravel(),links,order,a1,threshold)
            sm=stream.reshape(f.shape)>0
            j=sm[rr,cc]
            summaries.append(dict(threshold=threshold,stream_cells=int(sm.sum()),negative_height=int((hand<0).sum()),
                                  river_within_500m=float((values['river_distance_m'][j]<=500).mean())))
            if threshold==c['stream_cells'][1]:
                bycell(out/'network_diagnostic.parquet',g,dict(terminal=basin[ix[rr,cc]],order=stream[ix[rr,cc]],
                    signed_drainage_height_m=hand[ix[rr,cc]],upstream_balance=delta[ix[rr,cc]]))
                values['stream_density']=nd.uniform_filter(sm.astype('f'),9)[rr,cc]/.46
                units.append('km/km2')
        save(out/'thresholds.csv',pd.DataFrame(summaries))
        audit=dict(code247=int((d==247).sum()),matches_zero_accumulation=True,cut=int(cut.sum()),nonincreasing=int(violation.sum()),
                   balance_mismatch=int((valid.ravel()&(delta!=0)).sum()),links=int(good.sum()),outlets=int((d==0).sum()),
                   filled=int((filled>floor).sum()),thresholds=summaries)
    meta={k:(u,'HydroSHEDS 15 arcsec, SRTM, OSM and WRIS','15 arcsec or mapped vector cells','static snapshots',
         'mapped cell distance' if 'distance' in k else 'source count, local latitude area, 460 m contour width, slope floor 0.1 degrees, 9-cell density') for k,u in zip(values,units)}
    return {**audit,**features(out,g,values,meta)}
