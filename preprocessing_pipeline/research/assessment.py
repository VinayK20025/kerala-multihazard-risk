"""Post-gate susceptibility, fixed-domain comparisons and spatial diagnostics."""
from .prepare import *
from scipy.special import xlogy
from sklearn.cluster import MiniBatchKMeans
from sklearn.metrics import silhouette_score,davies_bouldin_score,adjusted_rand_score
from threadpoolctl import threadpool_limits
from itertools import combinations
from rasterio.features import shapes
import geopandas as gp
import shapely

ASSETS=proc('exposure')/'assets.parquet'
MULTI=res(6)/'composite.parquet'
PRIORITY=res(12)/'priority.parquet'
INLAND=['flood','landslide','drought','wildfire']
def path(h):
    return res(5)/h/'scores.parquet'
def matrix(h,method='robust'):
    return read((N if method in ['robust','minmax','rank'] else B)/h/(method+'.parquet')).iloc[:,1:].values
def fitted(h):
    w=pd.read_csv(W/'weights.csv')
    return {m:q.weight.to_numpy(dtype='f') for m,q in w[w.hazard==h].groupby('method')}
def wlc(x,w):
    return np.einsum('ij,j->i',x,w)
def top(x,q):
    return np.isfinite(x)&(x>=np.nanquantile(x,q))
def jaccard(a,b):
    return float((a&b).sum()/max(1,(a|b).sum()))
def full(n,ok,v):
    a=np.full(n,np.nan,'f')
    a[ok]=v
    return a
def individual(c):
    dom=read(DOM)
    g=grid()
    summary=[]
    pairs=[]
    for h,v in load(F/'gates.json').items():
        out=path(h).parent
        save(out/'eligibility.json',v)
        if not v['eligible']:
            continue
        ok=dom[h+'_valid'].values
        x=matrix(h)
        w=fitted(h)
        y={k:wlc(x,w[k]) for k in c['weights']}
        z=matrix(h,'sigmoid')
        y['fuzzy']=wlc(z,w['process'])
        y['geometric']=np.exp(wlc(np.log(z.clip(1e-8)),w['process']))
        y['geometric'][(z==0).any(1)]=0
        pos=np.linalg.norm((1-x)*w['process'],axis=1)
        neg=np.linalg.norm(x*w['process'],axis=1)
        y['topsis']=neg/(neg+pos)
        for k,b in combinations(y,2):
            pairs.append(dict(hazard=h,a=k,b=b,rho=stats.spearmanr(y[k],y[b]).statistic,
                              jaccard=jaccard(top(y[k],.9),top(y[b],.9))))
        array=np.stack([y[k] for k in [*c['weights'],'fuzzy','geometric']])
        y['consensus']=np.median(array,axis=0)
        y['disagreement']=array.std(axis=0)
        y['top10']=top(y['consensus'],.9)
        bycell(path(h),g,{k:full(len(g),ok,b) for k,b in y.items()},True)
        contributions=pd.DataFrame(x*w['process'],columns=v['features'])
        for group,keys in hierarchy(c,h).items():
            contributions[group]=contributions[list(keys)].sum(axis=1)
        bycell(out/'contributions.parquet',g,{k:full(len(g),ok,b) for k,b in contributions.items()},True)
        summary.append(dict(hazard=h,n=int(ok.sum()),mean=float(y['consensus'].mean()),p90=float(np.quantile(y['consensus'],.9)),
                          mean_disagreement=float(y['disagreement'].mean())))
    save(res(5)/'hazards.csv',pd.DataFrame(summary))
    save(res(5)/'method_agreement.csv',pd.DataFrame(pairs))
    return summary


def hazard_frame():
    return pd.DataFrame({h:read(path(h),['consensus']).consensus for h,v in load(F/'gates.json').items() if v['eligible']})

def aggregate(c):
    g=grid()
    dom=read(DOM)
    h=hazard_frame()
    a=read(ASSETS)
    results={}
    rows=[]
    pairs=[]
    for q in c['thresholds']:
        for i,j in combinations(h,2):
            ok=h[[i,j]].notna().all(axis=1)
            u=h.loc[ok,i].values
            v=h.loc[ok,j].values
            r,t=top(u,q),top(v,q)
            pairs.append(dict(a=i,b=j,q=q,n=len(u),both=(r&t).sum(),n_a=r.sum(),n_b=t.sum(),jaccard=jaccard(r,t),
                lift=(r&t).mean()/(r.mean()*t.mean()),rho=stats.spearmanr(u,v).statistic))
    for label,valid,keys in [('inland','common',INLAND),('coast','extension',INLAND+['coastal_flood'])]:
        ok=dom[valid].values
        x=h.loc[ok,keys].values
        assert np.isfinite(x).all() and len(x)>0
        z=np.sort(x)
        prob=x/x.sum(axis=1,keepdims=True).clip(1e-10)
        values=dict(mean=x.mean(1),maximum=z[:,-1],owa=(z.mean(1)+z[:,-1])/2,
                    geometric=x.prod(1)**(1/len(keys)),dominant=x.argmax(1)+1,
                    shannon=-xlogy(prob,prob).sum(1)/np.log(len(keys)),simpson=1-(prob**2).sum(1))
        for q in c['thresholds']:
            masks=x>=np.quantile(x,q,axis=0)
            values['richness'+str(int(q*100))]=masks.sum(1)
            values['combination'+str(int(q*100))]=masks@(2**np.arange(len(keys)))
            for method in ['mean','maximum','owa','geometric']:
                hot=top(values[method],q)
                rows.append(dict(domain=label,method=method,q=q,n=len(x),threshold=np.quantile(values[method],q),
                    jaccard_mean=jaccard(hot,top(values['mean'],q)),hot_cells=hot.sum(),
                    area=a.land_km2[ok].values[hot].sum(),persons=np.nansum(a.persons[ok].values[hot],dtype=float)))
        for k,b in values.items():
            results[label+'_'+k]=full(len(g),ok,b)
    bycell(MULTI,g,results,True)
    save(res(6)/'aggregation.csv',pd.DataFrame(rows))
    save(res(7)/'overlap.csv',pd.DataFrame(pairs))
    save(res(7)/'codes.json',dict(inland=INLAND,coast=INLAND+['coastal_flood'],combination='sum of powers of two starting at bit zero'))
    return dict(pairs=len(pairs),common=int(dom.common.sum()),coast=int(dom.extension.sum()))

def typology(c):
    g=grid()
    matrix1=read(proc('unsupervised_inputs')/'robust.parquet').iloc[:,1:]
    ok=read(DOM).common & matrix1.notna().all(1)
    x=matrix1[ok].values.clip(-5,5)
    sample=np.random.default_rng(c['seed']).choice(len(x),3000,replace=False)
    trials=[]
    models=[]
    with threadpool_limits(limits=2):
        pc=PCA(n_components=.95).fit(x)
        z=pc.transform(x)
        for k in c['clusters']:
            model=MiniBatchKMeans(k,random_state=c['seed'],batch_size=4096,n_init=5).fit(z)
            alt=MiniBatchKMeans(k,random_state=c['seed']+1,batch_size=4096,n_init=5).fit(z)
            labels=model.labels_[sample]
            trials.append(dict(k=k,silhouette=silhouette_score(z[sample],labels),
                davies=davies_bouldin_score(z[sample],labels),ari=adjusted_rand_score(labels,alt.labels_[sample])))
            models.append(model)
    best=models[np.argmax([t['silhouette'] for t in trials])]
    bycell(res(9)/'classes.parquet',g,dict(typology=full(len(g),ok,best.labels_+1)),True)
    frame=pd.concat([read(proc('unsupervised_inputs')/'physical.parquet').drop(columns='cell_id'),hazard_frame()],axis=1)[ok]
    profile=frame.groupby(best.labels_+1).median()
    profile['size']=frame.groupby(best.labels_+1).size()
    save(res(9)/'profiles.csv',profile.rename_axis('cluster').reset_index())
    save(res(9)/'trials.csv',pd.DataFrame(trials))
    return dict(k=best.n_clusters,pcs=pc.n_components_,n=len(x))



def fdr(p):
    idx=np.argsort(p)
    q=np.empty_like(p,dtype=float)
    q[idx]=np.minimum.accumulate((p[idx]*len(p)/np.arange(1,len(p)+1))[::-1])[::-1].clip(0,1)
    return q

def spatial(c):
    g=grid()
    rng=np.random.default_rng(c['seed'])
    x=read(MULTI).inland_mean.values
    ok=np.isfinite(x)
    z=stats.zscore(x[ok]).astype('f')
    n=len(z)
    records=[]
    for name in c['neighbours']:
        a=sparse.load_npz(proc('spatial_weights')/(name+'.npz'))[ok][:,ok].astype('f')
        count=np.diff(a.indptr).astype('f')
        use=count>0
        norm=np.maximum(count,1)
        den=np.sqrt((count+1)*(n-count-1)/(n-1))
        def measures(z):
            lag=a@z
            local=z*lag/norm
            return local.sum()/use.sum(),local,(lag+z)/den
        moran,lm,gi=measures(z)
        pilot=time.perf_counter()
        null=[]
        l,gp1=np.zeros(n,int),np.zeros(n,int)
        for rep in range(c['permutations']):
            m,v,b=measures(rng.permutation(z))
            null.append(m)
            l+=abs(v)>=abs(lm)
            gp1+=abs(b)>=abs(gi)
            if rep==4:
                print(name,'5 permutation pilot seconds',time.perf_counter()-pilot,flush=True)
                assert np.isfinite(null).all()
        def adjust(k):
            return full(n,use,fdr((k[use]+1)/(len(null)+1)))
        q1,q2=adjust(l),adjust(gp1)
        hot=(q2<=c['fdr'])&(gi>0)
        cluster=(q1<=c['fdr'])&(z>0)&(lm>0)
        records.append(dict(name=name,n=n,isolates=(~use).sum(),moran=moran,
            p=(1+sum(np.array(null)>=moran))/(len(null)+1),null_sd=np.std(null),gi_hot=hot.sum(),high_high=cluster.sum()))
        vals={'local_moran':lm,'gi_star':gi,'moran_q':q1,'gi_q':q2,'high_high':cluster,'gi_hot':hot}
        bycell(res(8)/(name+'.parquet'),g,{k:full(len(g),ok,np.where(use,v,np.nan)) for k,v in vals.items()},True)
    save(res(8)/'global.csv',pd.DataFrame(records))
    return records

def patches_for(g,mask,out,extra):
    labels,n=nd.label(canvas(g,mask,0),structure=nd.generate_binary_structure(2,1))
    ids=labels[g.row,g.column]
    with rio.open(REF/'analysis_grid_250m.tif') as ref:
        polygons=list(shapes(labels,mask=labels>0,transform=ref.transform))
    if n==0:
        save(out/'empty.json',{'patches':0})
        return dict(patches=0)
    geom=[shapely.geometry.shape(p) for p,j in polygons]
    patches=gp.GeoDataFrame(dict(patch=[int(j) for p,j in polygons]),geometry=geom,crs=32643)
    patches['compactness']=4*np.pi*patches.area/patches.length**2
    a=read(ASSETS)
    data=pd.DataFrame(dict(persons=a.persons,km2=a.land_km2,known=a.persons.notna(),cells=1,**extra))
    stats1=data.groupby(ids).sum(min_count=1)
    patches=patches.join(stats1,on='patch')
    save(out/'polygons.parquet',patches)
    bycell(out/'patch.parquet',g,dict(patch=np.where(mask,ids,np.nan)),True)
    save(out/'size_sensitivity.csv',pd.DataFrame([dict(min_cells=k,n=(patches.cells>=k).sum(),
          km2=patches.km2[patches.cells>=k].sum()) for k in [1,4,16,64]]))
    return dict(patches=n,max_km2=patches.km2.max(),area=patches.km2.sum())
def patches(c):
    g=grid()
    a=read(MULTI)
    hot=top(a.inland_mean.values,.9)
    persistence=sum(top(a['inland_'+k].values,.9).astype(int) for k in ['mean','maximum','owa','geometric'])
    bycell(res(8)/'persistence.parquet',g,dict(method_votes=np.where(a.inland_mean.notna(),persistence,np.nan)),True)
    return patches_for(g,hot,res(8)/'patches',dict(unanimous=persistence==4,multiple=a.inland_richness90>=2))

def priorities(c):
    g=grid()
    h=hazard_frame()
    a=read(ASSETS)
    s=read(MULTI)
    h['inland']=s.inland_mean
    h['extension']=s.coast_mean
    records=[]
    def report(key,hot):
        sub=a[hot]
        records.append(dict(hazard=key,cells=len(sub),unknown_population=sub.persons.isna().sum(),
            **sub.drop(columns=['cell_id','persons_km2']).astype(float).sum(min_count=1).to_dict()))
    for k in h:
        hit=top(h[k].values,.9)
        report(k,hit)
        bycell(res(10)/(k+'.parquet'),g,{'persons_hot':a.persons.where(hit),'built_km2_hot':a.built_km2.where(hit),
                'road_km_hot':a.road_km.where(hit)},True)
    report('individual union',np.logical_or.reduce([top(h[k].values,.9) for k in h if k not in ['inland','extension']]))
    ok=s.inland_mean.notna()&a.persons.notna()
    population=a.persons.where(ok).rank(pct=True)
    built=a.built_km2.where(ok).rank(pct=True)
    env=s.inland_mean.where(ok).rank(pct=True)
    exposure=(population+built)/2
    priority=env*exposure
    hit=top(priority.values,.9)
    report('priority',hit)
    bycell(PRIORITY,g,dict(product=priority,additive=(env+exposure)/2,people_only=env*population,
        built_only=env*built,weighted_people=s.inland_mean*a.persons,exposure=exposure,
        bivariate=np.ceil(env*3)*10+np.ceil(exposure.rank(pct=True)*3),priority=np.where(ok,hit,np.nan)),True)
    save(res(10)/'summary.csv',pd.DataFrame(records))
    save(res(11)/'scope.json',dict(decision='withheld',reason='travel time is not service provision, no verified joint household indicators'))
    return records[-1]



def historical(c):
    out=res(13)
    g=grid()
    a=read(ASSETS)
    h=hazard_frame()
    rng=np.random.default_rng(c['seed'])
    directory=proc('validation')
    curves=[]
    def evaluate(key,hazard,presence,domain):
        good=np.isfinite(h[hazard])&domain
        x=h.loc[good,hazard].values
        point=np.asarray(presence)[good]
        area=a.land_km2[good].values
        if not point.sum():
            return
        blocks=pd.factorize(g.spatial_block_id[good])[0]
        n=blocks.max()+1
        draws=rng.integers(n,size=(c['bootstrap'],n))
        def totals(v):
            return np.bincount(blocks,v)[draws].sum(1)
        p0,a0=totals(point),totals(area)
        order=np.argsort(x)
        ranks=pd.DataFrame({'x':x,'a':area}).groupby('x').a.sum()
        fraction=(ranks.cumsum()-.5*ranks)/area.sum()
        percentile=np.average(fraction.loc[x],weights=point)
        for q in [.5,.7,.8,.9,.95,.99]:
            hi=top(x,q)
            capture=point[hi].sum()/point.sum()
            share=area[hi].sum()/area.sum()
            with np.errstate(divide='ignore',invalid='ignore'):
                ratio=(totals(hi*point)/p0)/(totals(hi*area)/a0)
            lo,hi1=np.nanquantile(np.where(np.isfinite(ratio),ratio,np.nan),[.025,.975])
            curves.append(dict(source=key,hazard=hazard,q=q,cells=len(x),presence_units=point.sum(),area_share=share,
                capture=capture,concentration=capture/share,low=lo,high=hi1,mean_area_percentile=percentile,
                blocks=n,positive_blocks=len(np.unique(blocks[point>0])),valid_draws=np.isfinite(ratio).sum()))
    events=read(directory/'landslide.parquet')
    for src,q in events[events.valid_geometry].groupby('source_id'):
        evaluate(src,'landslide',g.cell_id.isin(q.cell_id),True)
    flood=read(directory/'gfd_coverage.parquet').drop(columns='cell_id')
    evaluate('GFD union, slope dependent','flood',(flood==1).any(axis=1)*a.land_km2,(flood>=0).any(axis=1))
    burn=read(directory/'burns.parquet')
    fire=read(directory/'active_fire.parquet')
    for name,q in [('MCD64',burn),('FIRMS high confidence',fire[fire.screen])]:
        evaluate(name,'wildfire',g.cell_id.isin(q.cell_id),True)
    later=pd.read_csv(D/'drought/periods.csv').query("scale=='spei12' and period=='reserved'").set_index('source_id')
    ids=read(F/'native_support.parquet').atlas_id
    contrast=pd.DataFrame(dict(s=h.drought,id=ids)).groupby('id').s.mean().to_frame().join(later.frequency).dropna()
    save(out/'period_comparison.csv',contrast.reset_index())
    save(out/'capture.csv',pd.DataFrame(curves))
    return dict(curves=len(curves),independent=0,drought_same_source_rho=contrast.corr('spearman').iloc[0,1])

def sensitivity(c):
    dom=read(DOM)
    pop=read(ASSETS).persons.astype(float).values
    reports=[]
    rng=np.random.default_rng(c['seed'])
    for h,v in load(F/'gates.json').items():
        if not v['eligible']:
            continue
        keys=v['features']
        ok=dom[h+'_valid'].values
        x=matrix(h)
        w=fitted(h)
        base=wlc(x,w['process'])
        index=rng.choice(len(x),min(50000,len(x)),replace=False)
        def compare(kind,label,y):
            new=top(y,.9)
            baseline=top(base,.9)
            reports.append(dict(hazard=h,kind=kind,label=label,rho=stats.spearmanr(base[index],y[index]).statistic,
                jaccard=jaccard(baseline,new),mean_abs=np.mean(abs(y-base)),
                population_delta=np.nansum(pop[ok][new])-np.nansum(pop[ok][baseline])))
        def drop(kind,label,remove):
            budget=w['process'].copy()
            budget[[keys.index(k) for k in remove]]=0
            compare(kind,label,wlc(x,budget/budget.sum()))
        for k in keys:
            drop('feature',k,[k])
        for group,items in hierarchy(c,h).items():
            drop('group',group,items)
        for method in ['rank','minmax','sigmoid','gentle','j']:
            compare('transform',method,wlc(matrix(h,method),w['process']))
        for method in ['entropy','critic','equal','hybrid']:
            compare('budget',method,wlc(x,w[method]))
        if h=='wildfire':
            raw=read(MASTER,['era_air','tc_tmax','tc_tmin','gpm_rate','tc_precip']).loc[ok]
            common=raw.era_air.notna()
            for name,b in [('tc_mean',(raw.tc_tmax+raw.tc_tmin)/2),('era_air',raw.era_air)]:
                alt=x.copy()
                alt[common,keys.index('tc_tmax')]=scale(b[common].values,1,c)[0]['robust']
                compare('heat proxy',name,wlc(alt,w['process']))
    save(res(14)/'ablation.csv',pd.DataFrame(reports))
    m=read(MASTER,['spill_m','coast_distance_m','slope_degree','elevation_m','worldcover_fraction_permanent_water'])
    coast=[]
    h='coastal_flood'
    a=read(path(h)).process.values
    ref=top(a,.9)
    for km in c['coast_km']:
        for elev in c['coast_m']:
            ok=(m.spill_m<=elev)&(m.coast_distance_m<=km*1000)&(m.worldcover_fraction_permanent_water<c['water_max'])
            x=np.column_stack([scale(m[k][ok].values,sgn,c)[0]['robust'] for k,sgn in signs(c,h).items()])
            score=full(len(a),ok,x.mean(1))
            coast.append(dict(km=km,m=elev,n=ok.sum(),jaccard=jaccard(ref,top(score,.9)),
                              inland_common=int((ok&dom.common).sum()),persons=np.nansum(pop[top(score,.9)])))
    save(res(14)/'coast.csv',pd.DataFrame(coast))
    return dict(comparisons=len(reports),coastal_domains=len(coast))
