"""Printable figures and evidence-led synthesis. Maps retain the original mask."""
from .assessment import *
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.colors import ListedColormap
import shutil

PUB=res(18)
FIG=PUB/'figures'
REPORT=Path('reports/feature_study')
def figures(c):
    plt.rcParams.update({'font.size':9,'font.family':'DejaVu Sans','axes.spines.right':False,
        'axes.spines.top':False,'axes.titleweight':'bold','axes.titlecolor':'#133954','text.color':'#193a50',
        'savefig.facecolor':'white','pdf.fonttype':42,'axes.grid':False})
    g=grid()
    a=read(MASTER)
    dom=read(DOM)
    h=hazard_frame()
    multi=read(MULTI)
    exposure=read(ASSETS)
    reg=pd.read_csv(F/'MASTER_FEATURE_QUALITY.csv')
    titles={'flood':'Inland flood','coastal_flood':'Coastal potential','landslide':'Landslide','drought':'Drought','wildfire':'Wildfire'}
    manifest=[]
    def finish(fig,n,title,note,source):
        fig.suptitle(f'{n:02}    {title}',x=.035,y=.976,ha='left',size=14,weight='bold',color='#0b4057')
        import textwrap
        fig.text(.035,.025,textwrap.fill(note,120),va='bottom',ha='left',fontsize=8,color='#385568')
        fig.tight_layout(rect=(.02,.105,.985,.92),pad=1.1)
        for ext in ['png','pdf']:
            with atomic(FIG/f'fig{n:02}.{ext}') as t:
                fig.savefig(t,dpi=330)
        plt.close(fig)
        manifest.append(dict(figure=n,title=title,caption=note,source=source))
    def maps(n,title,items,note,source,cmap='viridis',limits=None):
        fig,axes=plt.subplots(1,len(items),figsize=(max(8.8,3.35*len(items)),6.9),squeeze=False)
        for ax,(label,v) in zip(axes.flat,items.items()):
            ax.imshow(canvas(g,1),cmap=ListedColormap(['#e4e9ec']),extent=(475.5,775,907,1424.75))
            lo,hi=limits if limits else (np.nanmin(v),np.nanmax(v))
            im=ax.imshow(canvas(g,v),cmap=cmap,interpolation='nearest',vmin=lo,vmax=hi,extent=(475.5,775,907,1424.75))
            ax.set_title(label,fontsize=10)
            ax.set_axis_off()
            ax.plot([500,550],[936,936],lw=2,c='#17354b')
            ax.text(525,921,'50 km',ha='center',fontsize=7)
            ax.annotate('N',xy=(740,1390),xytext=(740,1345),ha='center',arrowprops=dict(arrowstyle='->',lw=1))
            fig.colorbar(im,ax=ax,orientation='horizontal',pad=.015,shrink=.79,aspect=25)
        finish(fig,n,title,note+'  Grey marks excluded or unavailable land. UTM 43N.',source)
    def frame():
        return plt.subplots(figsize=(9,5.6))
    maps(1,'Kerala study area and reporting support',{'Latitude (degrees)':g.latitude,'District codes':pd.factorize(g.district_name,sort=True)[0]+1,
        'Four-hazard domain':dom.common},'250 m centres. District codes follow alphabetical order, with zero unassigned.','NB02','cividis')
    fig,ax=frame()
    ax.set_axis_off()
    for i,(tag,body) in enumerate([('Inputs','Source audit and native support'),('Screening','Physical domains and complete groups'),
        ('Indices','Five method scores per hazard'),('Overlap','Fixed inland and coastal sets'),('Evidence','Historical checks and exposure'),('Stability','Sensitivity and scenario agreement')]):
        y=5-i
        ax.add_patch(FancyBboxPatch((.4,y+.13),8.6,.67,boxstyle='round,pad=.03',fc='#e4f2f2' if i%2==0 else '#edf1f8',ec='none'))
        ax.text(.65,y+.47,tag,weight='bold',va='center',size=11)
        ax.text(3,y+.47,body,va='center',size=11)
        if i<5:
            ax.annotate('',xy=(4.6,y-.17),xytext=(4.6,y+.13),arrowprops=dict(arrowstyle='->',lw=1.2))
    ax.set(xlim=(0,9.5),ylim=(0,6))
    finish(fig,2,'From environmental observations to stable hotspots','Historical evidence is reserved before feature construction. Missing essential processes close the corresponding gate.','NB36')
    maps(3,'Contrasting environmental drivers',{'Slope (degrees)':a.slope_degree,'Five-day maximum (mm)':a.rx5day,
        'Drying demand (kPa)':a.tc_vpd,'Fuel fraction':a.fuel},'Terrain and cover vary locally. Rainfall and atmospheric fields repeat at their source support.','NB05–12')
    fig,ax=frame()
    core=reg[reg.analysis_role=='scoring'].sort_values('pct_missing')
    ax.barh(core.feature_name,core.pct_missing,color='#158381')
    ax.axvline(5,ls='--',color='#bc5632')
    ax.set_xlabel('Missing land centres (%)')
    finish(fig,4,'Coverage of retained environmental indicators','Dashed line marks 5% missing. IMD represents 84 intersecting source cells. Atlas coverage limits the joint domain.','NB03–04')
    fig,ax=frame()
    keys=selection(c,'wildfire')
    r=pd.read_csv(A/'wildfire/association.csv')
    mat=pd.DataFrame(np.eye(len(keys)),index=keys,columns=keys)
    for row in r.itertuples():
        mat.loc[row.a,row.b]=mat.loc[row.b,row.a]=row.spearman
    m=ax.imshow(mat,vmin=-1,vmax=1,cmap='RdBu_r')
    ax.set_xticks(range(len(keys)),keys,rotation=35,ha='right')
    ax.set_yticks(range(len(keys)),keys)
    fig.colorbar(m,ax=ax,label='Spearman correlation')
    finish(fig,5,'Shared information in the wildfire indicators','Sampling is stratified by atmospheric source cell. Correlation reflects shared spatial structure.','NB14')
    fig,axs=plt.subplots(1,2,figsize=(10,5.8))
    for k in h:
        pca=pd.read_csv(A/k/'pca.csv')
        axs[0].plot(np.arange(1,len(pca)+1),pca.explained.cumsum(),marker='o',label=titles[k])
    axs[0].legend(fontsize=8)
    axs[0].set(xlabel='Components retained',ylabel='Cumulative explained variance')
    axs[1].barh(keys,pca.iloc[0,:-1],color='#147e89')
    axs[1].set_xlabel('Wildfire PC1 loading')
    finish(fig,6,'Effective dimensions and component loadings','Standardised variables within each eligible domain. The sign of a component is arbitrary.','NB14')
    fig,ax=frame()
    from .prepare import fuzzy
    t=np.linspace(0,1,200)
    for curve,y in [('Linear',t),('Sigmoid',fuzzy(t,'sigmoid',[8,.5])),('Gentle',fuzzy(t,'sigmoid',[4,.5])),('Convex',t*t)]:
        ax.plot(t,y,label=curve,lw=2)
    ax.legend()
    ax.set(xlabel='Oriented value after percentile clipping',ylabel='Membership')
    finish(fig,7,'Response to relative environmental gradients','The curves test alternative response shapes. Endpoints are empirical bounds.','NB15')
    fig,ax=frame()
    w=pd.read_csv(W/'weights.csv')
    w[w.hazard=='flood'].pivot(index='feature',columns='method',values='weight')[c['weights']].plot.barh(ax=ax,color=['#086477','#d98036','#7d75af'])
    finish(fig,8,'Flood indicator budgets','Process weights split each physical group equally. Other budgets reflect contrast and correlation in the sample.','NB16')
    maps(9,'Relative susceptibility within each domain',{titles[k]:h[k] for k in h},'Median of five methods. Coastal potential is restricted to connected terrain. Erosion is withheld.','NB17–22','magma',(0,1))
    maps(10,'Where individual methods disagree',{titles[k]:read(path(k)).disagreement for k in h},'Standard deviation across five methods. Larger values indicate greater sensitivity.','NB17–22','inferno',(0,.35))
    maps(11,'Alternative multi-hazard summaries',{'Inland mean':multi.inland_mean,'Inland maximum':multi.inland_maximum,'Ordered blend':multi.inland_owa,'Coastal mean':multi.coast_mean},
        'The first three panels share four hazards. The final panel adds potential inundation on the coastal overlap.','NB23','magma',(0,1))
    maps(12,'Hazard richness and composition',{'Above P90':multi.inland_richness90,'Shannon evenness':multi.inland_shannon,
        'Leading hazard code':multi.inland_dominant},'Codes 1 to 4 indicate flood, landslide, drought and wildfire. Ties take the first index.','NB24')

    fig,ax=frame()
    pairs=pd.read_csv(res(7)/'overlap.csv')
    mat=pd.DataFrame(np.eye(len(h.columns)),index=h.columns,columns=h.columns)
    for row in pairs.query('q==0.9').itertuples():
        mat.loc[row.a,row.b]=mat.loc[row.b,row.a]=row.jaccard
    m=ax.imshow(mat,cmap='Blues',vmin=0,vmax=1)
    for i,j in np.ndindex(mat.shape):
        ax.text(j,i,f'{mat.iat[i,j]:.2f}',ha='center',va='center',color='white' if mat.iat[i,j]>.55 else '#163555')
    ax.set_xticks(range(len(h.columns)),[titles[k] for k in h],rotation=20,ha='right')
    ax.set_yticks(range(len(h.columns)),[titles[k] for k in h])
    finish(fig,13,'Pairwise overlap of high scores','Jaccard index above each pair-specific 90th percentile. Denominators depend on the pair.','NB24')
    maps(14,'Environmental typologies and spatial context',{'Cluster ID':read(res(9)/'classes.parquet').typology,
        'Elevation (m)':a.elevation_m,'Tree fraction':a.worldcover_fraction_tree_cover},'Cluster IDs are nominal and depend on composition and scaling.','NB25','viridis')
    local=read(res(8)/'queen.parquet')
    maps(15,'Local spatial association across the inland domain',{'Local Moran I':local.local_moran,
        'Getis-Ord Gi*':local.gi_star,'High-high':local.high_high,'Hot Gi*':local.gi_hot},
        'Queen neighbours. Binary panels use permutation tests and false discovery control. Shared source pixels induce dependence.','NB26','RdBu_r')
    maps(16,'Population, settlements and transport',{'log(1 + persons)':np.log1p(exposure.persons),
        'Built area (ha)':exposure.built_km2*100,'Road length (km)':exposure.road_km},'Modelled 2024 counts, 2021 cover and mapped road segments have different reference dates.','NB28','inferno')
    pr=read(PRIORITY)
    maps(17,'Exposure and relative priority',{'Exposure rank blend':pr.exposure,'Product priority':pr['product'],'Upper decile':pr.priority},
        'The priority index multiplies susceptibility rank and the average of population and built-area ranks.','NB30','magma',(0,1))
    fig,ax=frame()
    for key,df in pd.read_csv(res(13)/'capture.csv').groupby('source'):
        df=df.sort_values('area_share')
        ax.plot(100*df.area_share,100*df.capture,'o-',label=key.replace('_',' '))
    ax.plot([0,52],[0,52],ls='--',c='grey')
    ax.set(xlabel='Area retained (%)',ylabel='Observation units captured (%)')
    ax.legend(fontsize=8)
    finish(fig,18,'Historical spatial concentration','Points represent unique cells. Flood observations use mapped area. Survey bias and detection filters limit inference.','NB31')
    fig,ax=frame()
    ab=pd.read_csv(res(14)/'ablation.csv').query("kind=='group'").sort_values('jaccard').head(12)
    ax.barh(ab.hazard+' / '+ab.label,ab.jaccard,color='#107780')
    ax.set_xlabel('Top-decile Jaccard after process removal')
    finish(fig,19,'Which process omissions change the hotspots?', 'The twelve lowest overlaps compare process omissions with the full process-weighted baseline.','NB32')
    u=read(res(15)/'uncertainty.parquet')
    maps(20,'Scenario spread in the shared inland domain',{'Median':u['median'],'Standard deviation':u.sd,'P95 minus P05':u.q95-u.q05},
        'Methodological scenarios vary feature sets, budgets, response curves, aggregation and hotspot thresholds.','NB33','inferno')
    robust=read(res(16)/'consensus.parquet')
    maps(21,'Persistent and sensitive inland hotspots',{'Agreement':u.agreement,'At least 80%':robust.persistent,
        'High but uncertain':robust.uncertain_high},'Uncertain areas are baseline hotspots with less than 50% agreement across scenarios.','NB34','viridis',(0,1))
    fig,ax=frame()
    tab=pd.read_csv(res(17)/'district.csv').query("district!='Unassigned'").sort_values('share')
    ax.barh(tab.district,tab.share*100,color='#0e7583',label='Baseline hotspot area')
    ax.barh(tab.district,100*tab.robust_km2/tab.comparable,color='#e69e49',height=.4,label='Persistent hotspot area')
    ax.legend()
    ax.set_xlabel('Share of assessed land (%)')
    finish(fig,22,'District comparisons on observed support','Bars use assessed area within each district. Consult the district table for coverage and scenario ranks.','NB35')
    save(PUB/'captions.csv',pd.DataFrame(manifest))
    return dict(figures=len(manifest))



def synthesis(c):
    from .synthesis import produce
    return produce(c)
