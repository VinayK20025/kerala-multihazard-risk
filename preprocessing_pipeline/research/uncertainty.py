"""Seeded methodological scenarios, blocked disk storage and zonal stability."""
from .assessment import *

def monte_carlo(c):
    rng=np.random.default_rng(c['seed'])
    g=grid()
    dom=read(DOM)
    ok=dom.common.values
    n=int(ok.sum())
    exp=read(ASSETS)
    pop=exp.persons[ok].values.astype(float)
    area=exp.land_km2[ok].values
    dist=pd.factorize(g.district_name[ok].fillna('Unassigned'),sort=True)
    district_ids,labels=dist
    totals=np.bincount(district_ids,area)
    out=res(15)
    scenarios=c['scenarios']
    methods=['robust','rank','minmax','sigmoid','gentle','j']
    samples={}
    for h in INLAND:
        index=ok[dom[h+'_valid']]
        samples[h]=[np.ascontiguousarray(matrix(h,k)[index].T) for k in methods]
    baseline={h:fitted(h) for h in INLAND}
    records=[]
    rank_rows=[]
    stable=[]
    previous=None
    hits=np.zeros(n,int)
    scores=np.zeros(n)
    squares=np.zeros(n)
    temp=I/'temporal'
    batch=c['batch']
    assert scenarios%batch==0
    signature=sha(__file__)+sha(M/'RUN.json')[:0]+load(M/'RUN.json')['stages']['sensitivity']['signature']
    for start in range(0,scenarios,batch):
        checkpoint=temp/f'draws_{start}.npz'
        meta=checkpoint.with_suffix('.json')
        if meta.exists() and checkpoint.exists() and load(meta)['signature']==signature and sha(checkpoint)==load(meta)['sha']:
            state=load(meta)
            rng.bit_generator.state=state['rng']
            sims=list(np.load(checkpoint)['scores'])
            params=state['params']
        else:
            sims=[]
            params=[]
            timer=time.perf_counter()
            for j in range(batch):
                row=dict(scenario=start+j,transform=rng.choice(methods),budget=rng.choice(c['weights']),
                         aggregation=rng.choice(['weighted','owa','geometric']),q=rng.choice(c['thresholds']))
                hs=[]
                for h in INLAND:
                    budget=baseline[h][row['budget']].copy()
                    # Optional single-feature deletion only within multi-indicator groups.
                    choices=[k for v in hierarchy(c,h).values() if len(v)>1 for k in v]
                    if choices and rng.random()<.25:
                        omit=rng.choice(choices)
                        budget[selection(c,h).index(omit)]=0
                        row['omit_'+h]=omit
                    budget*=rng.uniform(.8,1.2,size=len(budget))
                    budget/=budget.sum()
                    row['weights_'+h]=budget.tolist()
                    hs.append(np.einsum('ij,i->j',samples[h][methods.index(row['transform'])],budget))
                hazards=np.stack(hs)
                w=rng.uniform(.75,1.25,4).astype('f')
                w/=w.sum()
                row['hazard_weights']=w.tolist()
                score=np.einsum('ij,i->j',hazards,w)
                if row['aggregation']=='owa':
                    score=(score+hazards.max(0))/2
                if row['aggregation']=='geometric':
                    score=np.exp(np.einsum('ij,i->j',np.log(hazards.clip(1e-8)),w))
                    score[(hazards==0).any(0)]=0
                assert np.isfinite(score).all() and score.min()>=0 and score.max()<1.00001
                sims.append(score)
                params.append(row)
                if start+j==9:
                    print('Ten scenario pilot',round(time.perf_counter()-timer,2),'seconds',n*scenarios*4,'disk bytes',flush=True)
            with atomic(checkpoint) as t:
                np.savez(t,scores=np.stack(sims))
            save(meta,dict(signature=signature,sha=sha(checkpoint),rng=rng.bit_generator.state,params=params))
        for x,row in zip(sims,params):
            score=x.astype(float)
            hot=top(x,row['q'])
            hits+=hot
            scores+=score
            squares+=score**2
            rank_rows.append(np.bincount(district_ids,area*hot)/totals)
            records.append({**row,'people':np.nansum(pop[hot]),'area_km2':area[hot].sum(),'mean':score.mean()})
        agreement=hits/(start+batch)
        if previous is not None:
            stable.append(dict(n=start+batch,mae=np.abs(agreement-previous).mean(),max_change=np.abs(agreement-previous).max(),
                               hot_area=area[agreement>=.8].sum()))
        previous=agreement.copy()
        print('Scenarios',start+batch,flush=True)
    # Exact empirical tails on cell chunks. Archive the scenario parameters and compressed checkpoints.
    from tempfile import TemporaryDirectory
    with TemporaryDirectory(dir=I) as folder:
        buf=np.memmap(Path(folder)/'scenario.bin',dtype='float32',mode='w+',shape=(scenarios,n))
        for start in range(0,scenarios,batch):
            checkpoint=temp/f'draws_{start}.npz'
            buf[start:start+batch]=np.load(checkpoint)['scores']
            for p in (checkpoint,checkpoint.with_suffix('.json')):
                products[p.as_posix()]=dict(bytes=p.stat().st_size,sha256=sha(p))
        quantiles=np.hstack([np.quantile(buf[:,i:i+10000],[.05,.5,.95],axis=0) for i in range(0,n,10000)])
        del buf
    mean=scores/scenarios
    values=dict(mean=mean,sd=np.sqrt(np.maximum(0,squares/scenarios-mean**2)),q05=quantiles[0],
                median=quantiles[1],q95=quantiles[2],agreement=agreement)
    bycell(out/'uncertainty.parquet',g,{k:full(len(g),ok,v) for k,v in values.items()},True)
    save(out/'scenarios.csv',pd.DataFrame(records))
    save(out/'district_shares.csv',pd.DataFrame(rank_rows,columns=labels))
    save(out/'convergence.csv',pd.DataFrame(stable))
    tables=[]
    for k in ['aggregation','transform','budget','q']:
        df=pd.DataFrame(records)
        group=df.groupby(k).people
        means=group.mean()
        tables.append(dict(factor=k,mean_people_span=means.max()-means.min(),
                           eta_squared=np.sum(group.size()*(means-df.people.mean())**2)/np.sum((df.people-df.people.mean())**2)))
    save(out/'effects.csv',pd.DataFrame(tables))
    return dict(n=scenarios,last_mae=stable[-1]['mae'],converged=stable[-1]['mae']<c['convergence_mae'],
                people_interval=np.quantile(pd.DataFrame(records).people,[.05,.5,.95]).tolist())


def robust(c):
    g=grid()
    a=read(ASSETS)
    x=read(res(15)/'uncertainty.parquet')
    s=read(MULTI)
    ok=x.agreement.notna()
    hot=top(s.inland_mean.values,.9)
    vote=x.agreement
    level=np.digitize(vote,[.25,.5,.75,.9])
    stats1=[]
    for q in [.25,.5,.75,.8,.9]:
        mask=vote>=q
        sub=a[mask]
        stats1.append(dict(q=q,cells=len(sub),km2=sub.land_km2.sum(),unknown=sub.persons.isna().sum(),
            people=sub.persons.sum(),schools=sub.school_records.sum(),hospitals=sub.hospital_records.sum(),
            built=sub.built_km2.sum(),road=sub.road_km.sum()))
    save(res(16)/'thresholds.csv',pd.DataFrame(stats1))
    bycell(res(16)/'consensus.parquet',g,dict(level=np.where(ok,level,np.nan),agreement=vote,
       persistent=np.where(ok,vote>=.8,np.nan),uncertain_high=np.where(ok,hot&(vote<.5),np.nan),
       persistent_low=np.where(ok,(vote<.2)&(x.q95<s.inland_mean.median()),np.nan)),True)
    p=patches_for(g,(vote>=.8).values,res(16),dict(multiple=s.inland_richness90>=2))
    return dict(patches=p,persistent=stats1[3])

def districts(c):
    g=grid()
    a=read(ASSETS)
    x=read(MULTI)
    r=read(res(15)/'uncertainty.parquet')
    p=read(PRIORITY)
    ok=x.inland_mean.notna()
    data=pd.DataFrame(dict(area=a.land_km2,comparable=a.land_km2.where(ok,0),
         hot_km2=a.land_km2.where(top(x.inland_mean.values,.9),0),
         robust_km2=a.land_km2.where(r.agreement>=.8,0),priority_people=a.persons.where(p.priority==1,0),
         robust_people=a.persons.where(r.agreement>=.8,0),population=a.persons,unknown=a.persons.isna(),
         richness_area=x.inland_richness90*a.land_km2,score_area=x.inland_mean*a.land_km2))
    for k in ['mean','maximum','geometric','owa']:
        data[k+'_hot']=a.land_km2.where(top(x['inland_'+k].values,.9),0)
    for k,b in hazard_frame().items():
        data[k+'_km2']=a.land_km2.where(top(b.values,.9),0)
        data[k+'_eligible']=a.land_km2.where(b.notna(),0)
    shares=pd.read_csv(res(15)/'district_shares.csv')
    ranks=shares.drop(columns='Unassigned',errors='ignore').rank(axis=1,ascending=False)
    admin=read(REF/'phase_iii_admin.parquet')
    units={'district':g.district_name.fillna('Unassigned'),**{k:admin[k] for k in admin if k!='cell_id'},
           'block':g.spatial_block_id,'segment':read(D/'shoreline/link.parquet').segment.replace(0,np.nan)}
    summary={}
    for name,b in units.items():
        tab=data.groupby(b).sum(min_count=1)
        tab['coverage']=tab.comparable/tab.area
        den=tab.comparable.replace(0,np.nan)
        tab['mean_score']=tab.score_area/den
        tab['mean_richness']=tab.richness_area/den
        tab['share']=tab.hot_km2/den
        for key in ['mean','maximum','geometric','owa']:
            tab[key+'_rank']=(tab[key+'_hot']/den).where(tab.index!='Unassigned').rank(ascending=False)
        if name=='district':
            for q in [.05,.5,.95]:
                tab['rank_'+str(q)]=ranks.quantile(q)
        save(res(17)/(name+'.csv'),tab.rename_axis(name).reset_index())
        summary[name]=dict(units=len(tab),with_support=den.count(),median_share=tab.share.median(),iqr=stats.iqr(tab.share.dropna()))
    save(res(17)/'scale.csv',pd.DataFrame(summary).T.rename_axis('scale').reset_index())
    return summary
