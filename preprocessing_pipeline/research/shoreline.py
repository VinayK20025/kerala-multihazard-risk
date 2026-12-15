"""Conservative, sheet-level recovery of two atlas HTLs. Diagnostic only."""
from .core import *
import re
import pymupdf as pdf
import geopandas as gp
import shapely as sh
from shapely.ops import transform
from pyproj import Transformer
from collections import defaultdict, Counter

OUT=D/'shoreline'
TARGET=proc('hazards')/'coastal_erosion'
TO_UTM=Transformer.from_crs(4326,32643,always_xy=True).transform

def annex(doc,c):
    a,b=c['dates_inclusive']
    rows=[]
    for page in range(a,b+1):
        txt=' '.join(doc[page-1].get_text().split())
        if page==a:
            txt=txt.split('Table No. 5:')[1]
        for m in re.finditer(r'(\d+) (\d{2}[A-Z]+\d{1,2}[NS][EW]) (IRS P6|Resourcesat-2) (.{1,55}?) (\d{1,2}-(?:\d\d|[A-Za-z]{3})-\d{2,4})',txt):
            n,sheet,sat,scene,date=m.groups()
            old=sat=='IRS P6'
            date=datetime.strptime(date,'%d-%m-%Y' if old else '%d-%b-%y')
            rows.append(dict(page=page,entry=int(n),sheet=sheet,epoch='old' if old else 'recent',
                             scene=sat+' '+scene,date=date.date().isoformat()))
    dates=pd.DataFrame(rows)
    save(OUT/'atlas_dates.csv',dates)
    return dates

def viewport(doc,page):
    v=doc.xref_get_key(page.xref,'VP')[1]
    if v=='null':
        return None
    def numbers(s,k):
        return np.fromstring(re.search('/'+k+r'\s*\[([^\]]+)',s)[1],sep=' ')
    x,y,x2,y2=numbers(v,'BBox')
    frame=sh.box(x,page.rect.height-y,x2,page.rect.height-y2)
    obj=doc.xref_object(int(re.search(r'Measure (\d+)',v)[1]))
    ref=doc.xref_object(int(re.search(r'GCS (\d+)',obj)[1]))
    if 'GCS_WGS_1984' not in ref or 'PROJCS' in ref:
        return None
    ll=numbers(obj,'GPTS').reshape(-1,2)
    uv=numbers(obj,'LPTS').reshape(-1,2)
    # This atlas stores the vertical axis of its normalized frame top to bottom.
    if not np.allclose(uv,[[0,1],[0,0],[1,0],[1,1]]) or not np.allclose(np.ptp(ll,axis=0),.125,atol=.002):
        return None
    assert ll[0,0]<ll[1,0] and ll[1,1]<ll[2,1] and x2>x and y>y2
    def project(xs,ys):
        u=(np.asarray(xs)-x)/(x2-x)
        w=(np.asarray(ys)-page.rect.height+y)/(y-y2)
        lat,lon=ll.T@np.vstack(((1-u)*w,(1-u)*(1-w),u*(1-w),u*w))
        return TO_UTM(lon,lat)
    return frame,project,ll,14000/min(x2-x,y-y2)

def stroke(z,rgb):
    return z['color'] and len(z['color'])==3 and max(abs(a-b) for a,b in zip(z['color'],rgb))<.003 and abs((z['width'] or 0)-1.44)<.02

def read_lines(page,frame,project,c):
    paths=page.get_drawings()
    words=page.get_text('words')
    lines=defaultdict(list)
    for k,color in c['htl_strokes_rgb'].items():
        label={'old':'2004-06','recent':'2014-16'}[k]
        y=[(w[1]+w[3])/2 for w in words if w[4]==label and 885<w[1]<1050]
        legend=[z['rect'].y0 for z in paths if stroke(z,c['legend_strokes_rgb'][k]) and z['rect'].x0<150 and z['rect'].y0>880]
        if len(y)!=1 or not any(abs(yl-y[0])<8 for yl in legend):
            return {}
        for z in paths:
            if not stroke(z,color) or z['rect'].y0>=frame.bounds[3]:
                continue
            # Keep disjoint PDF subpaths disjoint and never connect across sheet edges.
            runs=[]
            for item in z['items']:
                if item[0]!='l':
                    continue
                a,b=tuple(item[1]),tuple(item[2])
                if not runs or a!=runs[-1][-1]:
                    runs.append([a])
                runs[-1].append(b)
            for coords in runs:
                for piece in sh.get_parts(sh.LineString(coords).intersection(frame)):
                    if piece.geom_type=='LineString' and piece.length>0:
                        lines[k].append(transform(project,piece))
    return lines

def parts(lines):
    return [p for p in sh.get_parts(sh.line_merge(sh.MultiLineString(lines))) if p.length>0]

def crossings(c,lines,land,tree,osm,sheet,dates,step,log):
    h=c['tangent_half_width_m']
    r=c['transect_half_width_m']
    periods=dates[dates.sheet==sheet]
    elapsed=[(pd.Timestamp(b)-pd.Timestamp(a)).days/365.2425 for a in periods[periods.epoch=='old'].date
              for b in periods[periods.epoch=='recent'].date]
    older=sh.MultiLineString(lines['old'])
    newer=sh.MultiLineString(lines['recent'])
    for j,line in enumerate(lines['old']):
        for distance in np.arange(c['baseline_spacing_m']/2,line.length-h,c['baseline_spacing_m']):
            log['candidates']+=1
            base=line.interpolate(distance)
            xy=np.array(base.coords[0])
            dx,dy=np.subtract(line.interpolate(distance+h).coords[0],line.interpolate(distance-h).coords[0])
            if np.hypot(dx,dy)<h:
                log['curvature']+=1
                continue
            normal=np.array([-dy,dx])/np.hypot(dx,dy)
            # Use two scales to orient the normal independently of measured change.
            hits=[tuple(sh.contains_xy(land,*(xy+sign*normal*rad)) for sign in (-1,1)) for rad in c['land_test_m']]
            if len(set(hits))!=1 or sum(hits[0])!=1:
                log['orientation']+=1
                continue
            if hits[0][1]:
                normal=-normal
            transect=sh.LineString([xy-normal*r,xy+normal*r])
            first=transect.intersection(older)
            last=transect.intersection(newer)
            if first.geom_type!='Point' or first.is_empty or first.distance(base)>.1 or last.geom_type!='Point' or last.is_empty:
                log['ambiguous_or_missing_intersection']+=1
                continue
            offsets=[p.distance(osm[tree.nearest(p)]) for p in (first,last)]
            if max(offsets)>c['osm_max_distance_m']:
                log['offset']+=1
                continue
            shift=float(np.dot(np.array(last.coords[0])-xy,normal))
            assert abs(first.distance(last)-abs(shift))<.1
            # Linear stress allowance. This is not a statistical error model.
            allowance=2*c['source_planimetry_m']+c['image_pixel_m']+np.sqrt(2)*step*c['pdf_vertex_step_pt']
            rates=[shift/t for t in elapsed]
            log['accepted']+=1
            yield dict(sheet=sheet,baseline_id=f'{sheet}-old-{j}',chainage_m=distance,geometry=transect,
                old_x=first.x,old_y=first.y,recent_x=last.x,recent_y=last.y,sea_bearing_deg=np.degrees(np.arctan2(*normal))%360,
                osm_offset_m=max(offsets),nsm_m=shift,sce_m=first.distance(last),allowance_m=allowance,
                beyond_allowance=abs(shift)>allowance,dates_old='|'.join(sorted(set(periods[periods.epoch=='old'].date))),
                dates_recent='|'.join(sorted(set(periods[periods.epoch=='recent'].date))),
                epr_m_year=rates[0] if len(set(elapsed))==1 else np.nan,
                epr_date_min=min(rates,default=np.nan),epr_date_max=max(rates,default=np.nan),
                epr_stress_min=min(((shift-allowance)/t for t in elapsed),default=np.nan),
                epr_stress_max=max(((shift+allowance)/t for t in elapsed),default=np.nan))


def build():
    c=load('config/shoreline_evidence.json')
    atlas=RAW/c['atlas']
    records=[]
    segments=[]
    transects=[]
    land=gp.read_file(REF/'kerala_boundary.gpkg').to_crs(32643).geometry.iloc[0]
    sh.prepare(land)
    osm=gp.read_parquet(OUT/'segments.parquet').geometry.to_numpy()
    tree=sh.STRtree(osm)
    with pdf.open(atlas) as doc:
        dates=annex(doc,c)
        start,end=c['kerala_sheets_inclusive']
        for n in range(start,end+1):
            p=doc[n-1]
            txt=' '.join(p.get_text().split())
            sheet=re.search(r'SHEET NO\. (\w+)',txt)[1]
            info=viewport(doc,p)
            log=Counter()
            row=dict(sheet=sheet,page=n,georeferenced=info is not None,paired=False)
            records.append(row)
            if info is None:
                continue
            frame,project,ll,step=info
            row.update(sw_lat=ll[0,0],sw_lon=ll[0,1],ne_lat=ll[2,0],ne_lon=ll[2,1])
            lines=read_lines(p,frame,project,c)
            if not all(lines.get(k) for k in ('old','recent')):
                continue
            row['paired']=True
            for key,paths in lines.items():
                lines[key]=parts(paths)
                row[key+'_length_m']=sum(l.length for l in lines[key])
                for j,path in enumerate(lines[key]):
                    segments.append(dict(sheet=sheet,page=n,epoch=key,segment_id=f'{sheet}-{key}-{j}',
                        geometry=path,length_m=path.length,planimetry_m=c['source_planimetry_m']))
            transects.extend(crossings(c,lines,land,tree,osm,sheet,dates,step,log))
            row.update(log)
    sheets=pd.DataFrame(records)
    save(OUT/'atlas_sheets.csv',sheets)
    save(OUT/'atlas_positions.parquet',gp.GeoDataFrame(segments,crs=32643))
    tr=gp.GeoDataFrame(transects,crs=32643)
    tr['transect_id']=np.arange(1,len(tr)+1)
    g=grid()
    with rio.open(REF/'analysis_grid_250m.tif') as ref:
        rows,cols=rio.transform.rowcol(ref.transform,tr.recent_x,tr.recent_y)
    ids=pd.Series(g.cell_id.to_numpy(),index=pd.MultiIndex.from_arrays([g.row,g.column]))
    tr['reporting_cell']=ids.reindex(pd.MultiIndex.from_arrays([rows,cols])).to_numpy()
    from .prepare import MASTER, DOM
    fields=['slope_degree','worldcover_fraction_mangroves','storm_distance_km','storms_100km','river_distance_m']
    context=read(MASTER,['cell_id',*fields]).set_index('cell_id')
    context['within_erosion_domain']=read(DOM,['coastal_erosion_applicable']).iloc[:,0].to_numpy()
    tr=tr.join(context,on='reporting_cell',validate='many_to_one')
    save(OUT/'atlas_transects.parquet',tr)
    by=tr.groupby('reporting_cell')
    cell=by[['nsm_m','sce_m','epr_m_year']].median()
    cell['count']=by.size()
    cell['unique_date_rate_count']=by.epr_m_year.count()
    cell=cell.reindex(g.cell_id)
    bycell(TARGET/'observed_change.parquet',g,{k:v.to_numpy() for k,v in cell.items()},True)
    result=dict(source=atlas.as_posix(),sha256=sha(atlas),role=c['role'],sheets=len(sheets),
        referenced=sheets.georeferenced.sum(),paired=sheets.paired.sum(),represented=tr.sheet.nunique(),
        candidates=int(sheets.candidates.sum()),transects=len(tr),date_resolved=tr.epr_m_year.count(),
        date_bounded=int((tr.epr_m_year.isna()&tr.epr_date_min.notna()).sum()),
        no_match=int(tr.epr_date_min.isna().sum()),median_offset_m=tr.osm_offset_m.median(),
        beyond=int(tr.beyond_allowance.sum()),linked=tr.reporting_cell.count(),cells=cell['count'].count(),
        domain_cells=int(tr.loc[tr.within_erosion_domain.eq(True),'reporting_cell'].nunique()),
        retreat=int((tr.nsm_m < -tr.allowance_m).sum()),advance=int((tr.nsm_m > tr.allowance_m).sum()))
    save(OUT/'atlas_summary.json',result)
    review=pd.read_csv(M/'SCIENTIFIC_BLOCKERS.csv')
    at=review.blocker_id.eq('B05')
    review.loc[at,'scientific_consequence']='Partial paired atlas HTLs. Tidal, seasonal, mixed-date and mapping errors limit interpretation.'
    review.loc[at,'modeling_implication']='Two-epoch change diagnostics only. No regression, training, validation or erosion ranking.'
    review.loc[at,'required_additional_data']='Full dated shoreline series with local error, comparable tidal support, sediment or marine forcing and independent checks.'
    review.loc[at,'recommended_next_action']='Check transects and dates against field and image records, resolve unsupported sheets and survey coastal processes.'
    review.loc[at,'revised_disposition']=f"Restricted atlas diagnostics from {len(tr)} transects, {result['domain_cells']} of 838 domain cells represented. Susceptibility withheld."
    save(M/'FINAL_SCIENTIFIC_BLOCKERS.csv',review)
    gates=load(F/'gates.json')
    gates['coastal_erosion']['historical_diagnostic_only']=result
    save(M/'FINAL_READINESS.json',gates)
    return result

if __name__=='__main__':
    print(build())
