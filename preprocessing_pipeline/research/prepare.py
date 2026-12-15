"""Build linked feature tables, eligibility gates and support-aware matrices."""
from .core import *
from scipy import stats, ndimage as nd, sparse
from scipy.cluster.hierarchy import linkage,fcluster
from scipy.spatial import cKDTree
from scipy.spatial.distance import squareform
from sklearn.decomposition import PCA
from sklearn.metrics import mutual_info_score

MASTER=F/'MASTER_FEATURE_STORE_250M.parquet'
DOM=proc('hazard_domains')/'domains.parquet'
U=proc('uncertainty_inputs')
A=D/'feature_diagnostics'
N=D/'normalisation'
B=D/'fuzzy_membership'
W=proc('mcda_inputs')
def hierarchy(c,h):
    # Local lineament coverage is sparse and includes ridges. Retain the distance only for diagnostics.
    return {k:v for k,v in c['hazards'][h].items() if k!='structure'}
def signs(c,h):
    return {k:v for group in hierarchy(c,h).values() for k,v in group.items()}
def selection(c,h):
    return list(signs(c,h))
def feature_store(c):
    g=grid()
    a=read(OLD)
    assert a.cell_id.equals(g.cell_id)
    reg=pd.read_csv(M.parent/'phase_ii/MASTER_FEATURE_DICTIONARY.csv')
    cols='feature_name units source_path native_support temporal_support aggregation_or_transform'.split()
    meta=[reg.loc[reg.feature_name.isin(a.columns),cols]]
    support=[]
    for p in sorted(D.rglob('definitions.csv')):
        x=read(p.parent/'features.parquet')
        assert x.cell_id.equals(a.cell_id)
        meta.append(pd.read_csv(p))
        a=pd.concat([a,x.drop(columns='cell_id')],axis=1)
    for p in [I/'temporal/support.parquet',I/'hydrology/support.parquet',D/'soil/support.parquet',D/'drought/support.parquet']:
        x=read(p)
        assert x.cell_id.equals(g.cell_id)
        support.append(x.drop(columns='cell_id'))
    bycell(F/'native_support.parquet',g,pd.concat(support,axis=1))
    adm=read(REF/'phase_iii_admin.parquet')
    assert adm.cell_id.equals(g.cell_id)
    a=pd.concat([a,adm.drop(columns='cell_id')],axis=1)
    a['coastal_domain']=a.connected_10km
    a['road_distance_m']=read(proc('predictors')/'access.parquet').road_distance_m
    meta.append(pd.DataFrame([['road_distance_m','m','data/raw/southern-zone-261208.osm.pbf',
         'vector intersected with 250 m grid','undated OSM extract','distance to cells with mapped roads']],columns=cols))
    reg=pd.concat(meta,ignore_index=True)
    assert reg.feature_name.is_unique
    roles={k:[] for k in reg.feature_name}
    dom={}
    gates={}
    land=a.worldcover_fraction_permanent_water<c['water_max']
    for h in c['hazards']:
        sel=selection(c,h)
        for k,v in signs(c,h).items():
            roles[k].append(h+(' increasing' if v==1 else ' decreasing'))
        applicable=land.copy()
        unknown=land.isna()
        if h=='wildfire':
            applicable&=a.fuel>=c['fuel_min']
        elif h=='coastal_flood':
            unknown=land&a.spill_m.isna()&(a.coast_distance_m<=20000)
            applicable&=a.connected_10km
        elif h=='coastal_erosion':
            applicable&=read(D/'shoreline/link.parquet').segment>0
        groups=hierarchy(c,h)
        checks={k:(a[list(v)].notna().all(axis=1) if v else pd.Series(False,index=a.index)) for k,v in groups.items()}
        cover=pd.DataFrame(checks).mean(axis=1)
        ready=all(groups.values()) and (cover[applicable]==1).any()
        good=applicable&(cover==1)&~unknown&bool(ready)
        state=np.select([unknown,~applicable,good,cover>0],[4,3,0,1],2).astype('int8')
        if not ready:
            state[applicable&~unknown]=2
        for label,v in [('applicable',applicable&~unknown),('valid',good),('unknown',unknown),('status',state),('coverage',cover.astype('f'))]:
            dom[h+'_'+label]=v
        out=proc('hazards')/h
        bycell(out/'features.parquet',g,a[sel])
        bycell(out/'process_groups.parquet',g,checks)
        save(out/'hierarchy.json',groups)
        gates[h]=dict(eligible=bool(ready),features=sel,applicable=int(applicable.sum()),valid=int(good.sum()),
                      fraction=float(good.sum()/max(1,applicable.sum())),missing_groups=[k for k,v in groups.items() if not v],
                      complete_by_group={k:int((v&applicable).sum()) for k,v in checks.items()})
    dom['common']=np.logical_and.reduce([dom[h+'_valid'] for h in ['flood','landslide','drought','wildfire']])
    dom['extension']=dom['common']&dom['coastal_flood_valid']
    bycell(DOM,g,dom,True)
    save(F/'gates.json',gates)
    save(MASTER,a)
    reg['directionality']=reg.feature_name.map(lambda k:', '.join(roles[k]) or 'context only, no imposed direction')
    reg['analysis_role']=reg.feature_name.map(lambda k:'scoring' if roles[k] and k!='slope_degree_unused' else 'context')
    reg['imputation']='retain missing without redistribution'
    reg['spatial_reference']='EPSG:32643 centres, 250 m reporting'
    reg['domain']='valid source intersection with land and hazard applicability'
    reg['measurement_uncertainty']='unquantified'
    reg['positional_uncertainty']='unquantified'
    reg['source_quality']='local audit, see DATASET_PROVENANCE'
    reg['resampling_uncertainty']='unquantified, use native support IDs'
    reg['physical_confidence']='interpret conditionally within process group'
    reg['alternatives']='see sensitivity register, no stochastic measurement error assumed'
    reg['membership_uncertainty']='relative quantiles and alternative response curves for scoring features'
    for k,fields in [('DICTIONARY',reg.columns),('PROVENANCE',cols),('TEMPORAL_SUPPORT',['feature_name','temporal_support']),
                     ('NATIVE_RESOLUTION',['feature_name','native_support'])]:
        save(F/f'MASTER_FEATURE_{k}.csv',reg[list(fields)])
    save(U/'parameters.csv',reg)
    save(U/'scenarios.json',c)
    save(F/'linked_tables.json',{'exposure':str(proc('exposure')/'assets.parquet'),'domains':str(DOM),
        'time':[p.as_posix() for p in D.rglob('*.parquet') if p.name in ['annual.parquet','monthly.parquet']],
        'vulnerability':'unverified, see data/processed/vulnerability/phase_iii/sources.csv',
        'normalised':str(N),'membership':str(B),'confidence':str(U)})
    return dict(columns=len(a.columns),registered=len(reg),common=int(dom['common'].sum()),extension=int(dom['extension'].sum()))

def missingness(c):
    a=read(MASTER)
    g=grid()
    dom=read(DOM)
    reg=pd.read_csv(F/'MASTER_FEATURE_DICTIONARY.csv')
    mask=a[reg.feature_name].isna()
    rows=[]
    for k in mask:
        regions,n=nd.label(canvas(g,mask[k],0))
        v=a[k]
        stats1={} if not pd.api.types.is_numeric_dtype(v) else dict(minimum=float(v.min()),maximum=float(v.max()),zeros=int((v==0).sum()))
        rows.append(dict(feature_name=k,total=len(a),observed=v.count(),missing=mask[k].sum(),pct_missing=mask[k].mean()*100,
                    missing_after=mask[k].sum(),imputed=0,largest_gap=np.bincount(regions.ravel())[1:].max(initial=0),
                    mechanism='undefined flat aspect' if k.startswith('aspect') else 'source mask, invalid support or edge' if n else 'complete',**stats1))
    report=pd.DataFrame(rows)
    save(F/'MASTER_FEATURE_MISSINGNESS.csv',report)
    bycell(F/'missing.parquet',g,mask)
    bycell(F/'imputed.parquet',g,mask&False)
    save(F/'district_missing.csv',mask.groupby(a.district_name.fillna('Unassigned')).sum().reset_index())
    bycell(U/'confidence.parquet',g,{h:dom[h+'_coverage'].where(dom[h+'_applicable']) for h in c['hazards']},True)
    coverage=[]
    gates=load(F/'gates.json')
    for h in c['hazards']:
        ok=dom[h+'_applicable']
        for k in mask:
            coverage.append(dict(hazard=h,feature_name=k,eligible=int(ok.sum()),missing=int(mask.loc[ok,k].sum()),
                                 fraction=1-mask.loc[ok,k].mean(),core=k in selection(c,h)))
    save(F/'hazard_missing.csv',pd.DataFrame(coverage))
    reg=reg.merge(report)
    reg['readiness']=np.where((reg.analysis_role=='scoring')&(reg.observed>0),5,3)
    reg['exception']=np.where(reg.pct_missing>5,'partial support, preserve gaps','')
    save(F/'MASTER_FEATURE_QUALITY.csv',reg)
    save(F/'MASTER_FEATURE_ELIGIBILITY.csv',reg[['feature_name','readiness','analysis_role','directionality','exception']])
    return dict(before=int(mask.sum().sum()),after=int(mask.sum().sum()),eligible=int((reg.readiness==5).sum()),
                context=int((reg.readiness<5).sum()))

def imputation(c):
    g=grid()
    rng=np.random.default_rng(c['seed'])
    xy=g[['center_x_m','center_y_m']].values
    a=read(MASTER,['elevation_m','slope_degree','zsd','subbasin_id'])
    p=read(I/'temporal/support.parquet')
    # Hold out contiguous 1 km squares and restrict neighbours to the same sub-basin.
    blocks=np.unique((xy//1000)[:,0]*10000+(xy//1000)[:,1],return_inverse=True)[1]
    test=np.isin(blocks,rng.choice(np.unique(blocks),300,replace=False))
    records=[]
    def metrics(k,method,obs,pred):
        delta=pred-obs
        return dict(feature=k,method=method,n=len(delta),mae=np.abs(delta).mean(),rmse=np.mean(delta**2)**.5,
                    median_abs=np.median(np.abs(delta)),bias=delta.mean(),ks=stats.ks_2samp(obs,pred).statistic,
                    p99_delta=np.quantile(pred,.99)-np.quantile(obs,.99),range_violations=int(((pred<obs.min())|(pred>obs.max())).sum()),
                    lag_change=np.corrcoef(pred[:-1],pred[1:])[0,1]-np.corrcoef(obs[:-1],obs[1:])[0,1],
                    decision='withhold, target gaps are not exchangeable with masking experiment')
    for k in ['elevation_m','slope_degree','zsd']:
        pairs=[]
        for _,q in a.dropna(subset=[k]).groupby('subbasin_id'):
            train=q.index[~test[q.index]]
            target=q.index[test[q.index]]
            if len(train)<8 or not len(target):
                continue
            d,j=cKDTree(xy[train]).query(xy[target],8)
            w=1/d**2
            y=a[k].values[train.values[j]]
            pairs.append(np.column_stack([a[k].values[target],y[:,0],(w*y).sum(1)/w.sum(1)]))
        o,near,idw=np.vstack(pairs).T
        records.extend([metrics(k,'nearest',o,near),metrics(k,'IDW8',o,idw)])
    tc=read(D/'climate/atmosphere/annual.parquet').pivot(index='tc_id',columns='year',values='tc_tmax').dropna()
    for year in [2020,2021,2022]:
        records.append(metrics('tc_tmax',f'year holdout {year}',tc[year].values,((tc[year-1]+tc[year+1])/2).values))
    save(D/'imputation/validation.csv',pd.DataFrame(records))
    bycell(D/'imputation/experiment.parquet',g,dict(held_out=test,applied=False))
    return dict(trials=len(records),adopted=0)


def balanced(df,ok,h,c):
    ids=read(F/'native_support.parquet')
    key={'flood':'imd_id','landslide':'imd_id','drought':'atlas_id','wildfire':'tc_id'}.get(h)
    a=df[ok]
    if not key:
        return a.sample(min(c['sample'],len(a)),random_state=c['seed'])
    group=ids.loc[a.index,key]
    n=max(1,c['sample']//group.nunique())
    return a.sample(frac=1,random_state=c['seed']).groupby(group).head(n)

def diagnostics(c):
    dom=read(DOM)
    rows=[]
    for h,gate in load(F/'gates.json').items():
        if not gate['eligible']:
            continue
        keys=selection(c,h)
        x=read(MASTER,keys)
        ok=dom[h+'_valid']
        df=balanced(x,ok,h,c).astype(float)
        rho=df.corr('spearman')
        z=(df-df.mean())/df.std()
        assert np.isfinite(z).all().all(),h
        pca=PCA().fit(z)
        corr=df.corr()
        tree=linkage(squareform(np.clip(1-abs(rho.values),0,1),checks=False),method='average')
        stats1=pd.DataFrame(dict(mean=df.mean(),variance=df.var(),skew=df.skew(),missing=x.isna().sum(),
            vif=np.diag(np.linalg.pinv(corr)),support_sample=len(df)))
        for threshold in c['correlation']:
            stats1[str(threshold)]=fcluster(tree,1-threshold,criterion='distance')
        out=A/h
        save(out/'quality.csv',stats1.rename_axis('feature').reset_index())
        save(out/'pca.csv',pd.DataFrame(pca.components_,columns=keys).assign(explained=pca.explained_variance_ratio_))
        save(out/'tree.csv',pd.DataFrame(tree,columns=['left','right','distance','members']))
        b=df.apply(lambda s:pd.qcut(s,10,labels=False,duplicates='drop').fillna(0))
        pairs=[]
        for i,k in enumerate(keys):
            for j in keys[i+1:]:
                pairs.append(dict(a=k,b=j,pearson=corr.at[k,j],spearman=rho.at[k,j],
                    kendall=stats.kendalltau(df[k],df[j]).statistic,mi_nats=mutual_info_score(b[k],b[j])))
        save(out/'association.csv',pd.DataFrame(pairs))
        rows.append(dict(hazard=h,n=len(df),max_abs_rho=max(abs(v['spearman']) for v in pairs),
                         effective_dimension=1/sum(pca.explained_variance_ratio_**2)))
    save(A/'summary.csv',pd.DataFrame(rows))
    return rows

def scale(x,sgn,c):
    lo,hi=np.quantile(x,c['normalisation'])
    mn,mx=x.min(),x.max()
    med=np.median(x)
    iqr=stats.iqr(x)
    if mx<=mn:
        raise ValueError('Constant scoring feature')
    if hi<=lo:
        lo,hi=mn,mx
    def oriented(a):
        return a if sgn>0 else 1-a
    outputs={'minmax':oriented((x-mn)/(mx-mn)),'robust':oriented(np.clip((x-lo)/(hi-lo),0,1)),
        'rank':oriented((stats.rankdata(x)-1)/(len(x)-1)),'z':sgn*(x-x.mean())/x.std(),
        'iqr':sgn*(x-med)/(iqr or x.std())}
    if mn>=0:
        outputs['log']=oriented((np.log1p(x)-np.log1p(mn))/(np.log1p(mx)-np.log1p(mn)))
    return outputs,dict(lo=lo,hi=hi,mn=mn,mx=mx,mean=x.mean(),sd=x.std(),median=med,iqr=iqr)

def normalisation(c):
    dom=read(DOM)
    rows=[]
    for h,gate in load(F/'gates.json').items():
        if not gate['eligible']:
            continue
        a=read(proc('hazards')/h/'features.parquet').loc[dom[h+'_valid']]
        groups={}
        for k,sign in signs(c,h).items():
            outs,pars=scale(a[k].values.astype(float),sign,c)
            rows.append(dict(hazard=h,feature=k,direction=sign,n=len(a),**pars))
            for method,v in outs.items():
                groups.setdefault(method,{})[k]=v.astype('f')
        for method,values in groups.items():
            save(N/h/(method+'.parquet'),pd.DataFrame(dict(cell_id=a.cell_id.values,**values)))
    save(N/'parameters.csv',pd.DataFrame(rows))
    return dict(pairs=len(rows),representations=sum(len(list(p.glob('*.parquet'))) for p in N.iterdir() if p.is_dir()))

def fuzzy(x,kind,p):
    x=np.asarray(x,float)
    if kind=='sigmoid':
        y=lambda t:1/(1+np.exp(-p[0]*(t-p[1])))
        return (y(x)-y(0))/(y(1)-y(0))
    if kind=='gaussian':
        return np.exp(-.5*((x-p[0])/p[1])**2)
    if kind=='j':
        return x**p[0]
    if kind=='threshold':
        return (x>=p[0]).astype(float)
    if kind=='categorical':
        return np.array([p.get(t,np.nan) for t in x])
    return np.interp(x,*p)

MECHANISM={
    'slope_degree':'flat sites retain water, steep gradients promote instability and upslope fire spread',
    'relative_1000m':'locally depressed terrain receives runoff','river_distance_m':'proximity to mapped channels',
    'upstream_cells':'larger upstream drainage contribution','rx5day':'sustained runoff input',
    'worldcover_fraction_built_up':'impervious surface proxy','relief_500m':'local gravitational relief',
    'rx3day':'multi-day slope wetting','road_distance_m':'potential slope cuts or ignition access',
    'elevation_m':'low terrain is more accessible to marine water','coast_distance_m':'shorter marine path proxy',
    'spill_m':'lower minimum connecting barrier','spei12_frequency':'historical prolonged moisture deficits',
    'p_pet':'less precipitation per atmospheric demand','tc_vpd':'higher atmospheric drying demand',
    'fuel':'more contiguous combustible cover proxy','tc_deficit':'unmet evaporative demand',
    'tc_tmax':'heat supports drying','tc_wind':'wind promotes spread'}
def membership(c):
    rows=[]
    for h,gate in load(F/'gates.json').items():
        if not gate['eligible']:
            continue
        x=read(N/h/'robust.parquet').set_index('cell_id')
        for kind,p in [('linear',[[0,1],[0,1]]),('sigmoid',[8,.5]),('gentle',[4,.5]),('j',[2])]:
            b=fuzzy(x,'sigmoid' if kind=='gentle' else kind,p)
            assert np.isfinite(b).all() and b.min()>=-1e-7 and b.max()<=1.000001
            save(B/h/(kind+'.parquet'),pd.DataFrame(b.astype('f'),columns=x.columns,index=x.index).reset_index())
            for k,sgn in signs(c,h).items():
                rows.append(dict(hazard=h,feature=k,mechanism=MECHANISM[k],sign=sgn,curve=kind,parameters=str(p),
                    units='oriented robust unit interval',evidence='physical hypothesis, empirical quantiles in normalisation/parameters.csv',
                    domain=h+'_valid',confidence='conditional',limit='relative, uncalibrated',alternative='see other curves for pair'))
    save(B/'register.csv',pd.DataFrame(rows))
    return dict(products=len(rows))



def weights(x,groups):
    x=np.asarray(x,float)
    if x.min()<0 or len(x)<2:
        raise ValueError('entropy needs nonnegative observations')
    d=x.std(axis=0)
    active=d>1e-10
    p=x/np.maximum(x.sum(0),1e-12)
    info=np.maximum(0,1+(p*np.log(p.clip(1e-100))).sum(0)/np.log(len(x)))*active
    z=(x-x.mean(0))/np.maximum(d,1e-12)
    critic=d*((1-z.T@z/len(x))*active).sum(1)*active
    def unit(v):
        return v/v.sum() if v.sum()>0 else active/active.sum()
    if not active.any():
        raise ValueError('all features constant')
    process=unit(np.array([1/sum((groups==k)&active) if use else 0 for k,use in zip(groups,active)]))
    return dict(process=process,entropy=unit(info),critic=unit(critic),equal=unit(active.astype(float)),
                hybrid=(process+unit(info)+unit(critic))/3)

def mcda_inputs(c):
    gates=load(F/'gates.json')
    dom=read(DOM)
    rows=[]
    for h,v in gates.items():
        if not v['eligible']:
            continue
        x=read(N/h/'robust.parquet').drop(columns='cell_id')
        x.index=dom.index[dom[h+'_valid']]
        sample=balanced(x,dom.loc[x.index,h+'_valid'],h,c)
        groups=np.array([name for name,keys in hierarchy(c,h).items() for k in keys])
        for method,vec in weights(sample,groups).items():
            ref=weights(x,groups)[method]
            for k,group,w,b in zip(x.columns,groups,vec,ref):
                rows.append(dict(hazard=h,method=method,feature=k,group=group,weight=w,unbalanced=b))
        save(W/h/'critic.csv',sample.corr().assign(sd=sample.std()).rename_axis('feature').reset_index())
        save(W/h/'matrices.json',dict(equal_entropy_critic_topsis=str(N/h/'robust.parquet'),
            direction='all oriented for benefit',fuzzy=str(B/h),expert='withheld, no elicitation'))
    save(W/'weights.csv',pd.DataFrame(rows))
    sel=['slope_degree','relative_1000m','river_distance_m','rx5day','fuel','tc_vpd','spei12_frequency','road_distance_m']
    x=read(MASTER,['cell_id',*sel])
    u=proc('unsupervised_inputs')
    save(u/'physical.parquet',x)
    y=x.set_index('cell_id')
    save(u/'standard.parquet',((y-y.mean())/y.std()).reset_index())
    spread=y.quantile(.75)-y.quantile(.25)
    save(u/'robust.parquet',((y-y.median())/spread.where(spread>0,y.std())).reset_index())
    save(u/'matrices.json',dict(selected=sel,missing=str(F/'missing.parquet'),imputed=str(F/'imputed.parquet'),
         uncertainty='no imputation used',native=str(F/'native_support.parquet'),domain=str(DOM)))
    return dict(weight_rows=len(rows),selected=sel)

def spatial_weights(c):
    g=grid()
    out=proc('spatial_weights')
    ix=canvas(g,np.arange(len(g)),-1).astype(int)
    stats1=[]
    for name in c['neighbours']:
        if name=='knn8':
            t=cKDTree(g[['center_x_m','center_y_m']])
            j=t.query(t.data,k=9,workers=4)[1][:,1:].ravel()
            i=np.repeat(np.arange(len(g)),8)
        else:
            offsets=[(dr,dc) for dr in range(-2,3) for dc in range(-2,3) if 0<dr*dr+dc*dc<=dict(rook=1,queen=2,band500=4)[name]]
            j=np.concatenate([ix[g.row+dr,g.column+dc] for dr,dc in offsets])
            i=np.tile(np.arange(len(g)),len(offsets))
            i,j=i[j>=0],j[j>=0]
        a=sparse.csr_matrix((np.ones(len(i),'int8'),(i,j)),shape=(len(g),len(g)))
        n=np.diff(a.indptr)
        assert not a.diagonal().any()
        stats1.append(dict(neighbourhood=name,edges=a.nnz,isolates=int((n==0).sum()),mean=n.mean(),max=n.max()))
        with atomic(out/(name+'.npz')) as t:
            sparse.save_npz(t,a)
    save(out/'neighbours.csv',pd.DataFrame(stats1))
    return stats1
