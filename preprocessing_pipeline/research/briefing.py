"""Write the post-implementation report as 100 numbered findings and five illustrated pages."""
from .core import *
import io
import pymupdf as pdf
from reportlab.pdfgen import canvas as canv
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth

REPORT=Path('reports/feature_study')
PUB=res(18)
NAME='POST_IMPLEMENTATION_100_LINES'

def facts(info):
    dash=load(M/'PREPROCESSING_DASHBOARD.json')
    source=info['source_counts']
    sc=info['scientific']
    stage=load(M/'RUN.json')['stages']
    r=info['shoreline']
    def data(i,name):
        return pd.read_csv(res(i)/name)
    t=data(16,'thresholds.csv').set_index('q')
    a=t.loc[.8]
    d=data(17,'district.csv').query("district!='Unassigned'").sort_values('robust_km2',ascending=False)
    pop=data(10,'summary.csv').set_index('hazard')
    profile=data(18,'tables/drivers.csv').drop_duplicates('feature').set_index('feature')
    sl=profile.loc['slope_degree']
    rain=profile.loc['rx5day']
    obs=data(13,'capture.csv').query('q==0.9').set_index('source')
    ls=obs.query("hazard=='landslide'").concentration
    flood=obs.query("hazard=='flood'").iloc[0]
    fire=obs.query("hazard=='wildfire'").concentration
    agg=data(6,'aggregation.csv').query("domain=='inland' and q==0.9").set_index('method')
    pair=data(7,'overlap.csv').query('q==0.9').sort_values('lift',ascending=False).iloc[0]
    stab=data(5,'method_agreement.csv').jaccard
    ab=data(14,'ablation.csv').query("kind in ['group','feature']")
    eta=data(15,'effects.csv').set_index('factor').loc['q','eta_squared']
    spatial=data(8,'global.csv')
    land=dash['exposure']
    quality=info['qa']
    def fraction(h):
        x=dash['gates'][h]
        return f"{x['valid']:,} of {x['applicable']:,} applicable cells ({x['fraction']:.1%})"
    def p(k):
        return f"{pop.loc[k,'persons']:,.0f}"
    sections=[
    ('Where hotspots persist',21,'Inland comparison   /   Results 06, 10, 16 and 17',[
        'This study maps relative environmental susceptibility and exposure in Kerala, India.',
        'Five pathways support screening. Coastal erosion remains outside the assessment.',
        'The scientific status is partial with documented gaps in coverage and validation.',
        f"The fixed 250 m grid contains {sc['cells']:,} land centres in UTM zone 43N.",
        f"Four inland hazards share observations in {sc['common']:,} cells ({sc['common']/sc['cells']:.1%} of the grid).",
        'The inland comparison combines flood, landslide, drought and wildfire conditions.',
        f"Adding coastal inundation narrows their shared coverage to {sc['coastal']:,} cells.",
        'The scenario analysis varies methodological choices across the common inland area.',
        f"Persistent cells meet the selected hotspot cutoff in at least 80% of {sc['scenarios']:,} scenarios.",
        f"That rule identifies {int(a.cells):,} cells covering {a.km2:,.1f} km² after accounting for partial land cover.",
        f"These cells contain an estimated {a.people:,.0f} residents using the 2024 population surface.",
        f"Mapped assets include {int(a.schools)} school records, {int(a.hospitals)} hospital records and {a.road:,.0f} km of roads.",
        f"{d.iloc[0].district} contains the largest persistent area at {d.iloc[0].robust_km2:.1f} km².",
        f"{d.iloc[1].district} follows with {d.iloc[1].robust_km2:.1f} km². Together these districts account for {d.robust_km2.iloc[:2].sum()/a.km2:.1%} of the total.",
        f"Mean slope in persistent cells is {sl.persistent_mean:.1f} degrees versus {sl.common_mean:.1f} across comparable cells.",
        f"Annual five-day rainfall maxima average {rain.persistent_mean:.0f} mm versus {rain.common_mean:.0f} mm in the same comparison.",
        'Shared terrain and climate gradients can raise several susceptibility scores together.',
        'Spatial concurrence alone cannot establish that one hazard triggers another.',
        'Scenario agreement measures sensitivity to the tested choices. It gives no event probability.',
        'Use the maps to prioritise further investigation. They cannot estimate losses or individual safety.'
    ]),
    ('Which hazards can be mapped',9,'Hazard coverage   /   Final readiness register, Results 05 and 10',[
        'A cell receives a score only where the required physical processes have observations.',
        f"Inland flood support covers {fraction('flood')}.",
        'The flood index combines storage, upstream area, river proximity, heavy rain and built cover.',
        f"Landslide support covers {fraction('landslide')}.",
        'The landslide index represents relief, slope, heavy rain and road disturbance.',
        'Local material strength and independent slope-failure observations remain uncertain.',
        f"Coastal inundation covers {fraction('coastal_flood')}.",
        'A connected terrain path defines the coastal screen. Surge and tide levels are unavailable.',
        f"Drought support covers {fraction('drought')}.",
        'The 1981–2010 drought reference period requires complete monthly index coverage.',
        'Missing western climate cells limit the geographic reach of inland comparisons.',
        f"Wildfire support covers {fraction('wildfire')}.",
        'Fuel cover, atmospheric dryness, heat, wind, slope and access inform the fire index.',
        'Tree plantations and agricultural burning can complicate local interpretation.',
        f"The shoreline audit recovered paired high-tide vectors on {r['paired']} of {r['sheets']} Kerala atlas sheets.",
        f"Of {r['transects']} accepted transects, {r['date_resolved']} have a unique date pair for endpoint rates.",
        f"Candidate dates give rate ranges for {r['date_bounded']} others. The remaining {r['no_match']} have no rate.",
        f"Only {r['domain_cells']} of {dash['gates']['coastal_erosion']['applicable']} mapped coastal cells have linked shoreline observations.",
        'Partial coverage and missing wave or sediment evidence prevent an erosion ranking.',
        f"The five individual upper deciles together contain {p('individual union')} people, counting each cell once."
    ]),
    ('How the methods affect the map',13,'Model comparison   /   Results 04–09, 14 and 15',[
        'The baseline gives each physical process an equal share of its hazard score.',
        'Entropy and CRITIC provide alternative weights based on the observed feature distributions.',
        'The consensus takes the median of three linear scores, a fuzzy score and a geometric score.',
        'Pairwise overlap divides the shared high-score area in cells by the union of those cells.',
        f"Across methods, including TOPSIS, upper-decile Jaccard overlap ranges from {stab.min():.3f} to {stab.max():.3f}.",
        'The inland baseline averages four hazard scores on their common observed footprint.',
        f"Substituting the maximum for the mean gives an upper-decile overlap of {agg.loc['maximum','jaccard_mean']:.3f}.",
        f"Ordered averaging gives {agg.loc['owa','jaccard_mean']:.3f} and geometric averaging gives {agg.loc['geometric','jaccard_mean']:.3f}.",
        'Each of ten hazard pairs uses its own shared coverage at three percentile thresholds.',
        f"The largest upper-decile lift is {pair.lift:.2f} for {pair.a} and {pair.b}.",
        'Lift compares observed overlap with the overlap expected under marginal independence.',
        f"Clustering selected {stage['typology']['summary']['k']} environmental profiles. The labels carry no severity order.",
        f"Global Moran’s I ranges from {spatial.moran.min():.3f} to {spatial.moran.max():.3f} across four neighbourhoods.",
        'Repeated climate values within source pixels limit the interpretation of permutation tests.',
        f"Removing inputs in {len(ab)} feature or process trials reduced overlap as low as {ab.jaccard.min():.3f}.",
        f"The hotspot cutoff accounts for {eta:.1%} of sampled population variance in a marginal comparison.",
        'This fraction depends on the scenario design and can overlap with other effects.',
        f"At 75% agreement, selected land covers {t.loc[.75,'km2']:.1f} km². At 90% it covers {t.loc[.9,'km2']:.1f} km².",
        f"Mean absolute change in cell frequency was {stage['monte_carlo']['summary']['last_mae']:.5f} over the final batch.",
        'Convergence of the simulation leaves uncertainties about measurement and missing processes.'
    ]),

    ('Exposure and historical evidence',18,'Exposure and observations   /   Results 10, 12, 13 and 17',[
        f"The inland upper decile contains {p('inland')} modelled residents on the common footprint.",
        f"The five-hazard coastal extension has {p('extension')} people in its separate upper decile.",
        'The priority index combines susceptibility rank with population and built-cover ranks.',
        f"Its upper decile contains {p('priority')} people, partly because population enters the index.",
        f"It includes {pop.loc['priority','school_records']:,.0f} mapped school records and {pop.loc['priority','hospital_records']:,.0f} hospital records.",
        f"Population values are available in {land['observed']:,} land cells. Another {land['missing']:,} have missing values.",
        f"The grid links {land['school']['linked']:,} of {land['school']['unique']:,} school records and {land['hospital']['linked']} of {land['hospital']['unique']} hospital records.",
        'Facility counts cannot establish service capacity, use or vulnerability.',
        f"Across 14 districts, comparable land ranges from {d.coverage.min():.1%} to {d.coverage.max():.1%} of each district.",
        f"The reference grid retains {grid().district_name.isna().sum():,} centres without district assignment as a separate residual.",
        'Historical checks compare the fraction of mapped evidence captured with the area selected.',
        f"The two landslide inventories have upper-decile concentration ratios of {ls.max():.2f} and {ls.min():.2f}.",
        'Landslide records concentrate in the selected cells, subject to uneven sampling and duplication.',
        f"The flood ratio is {flood.concentration:.2f} with a 95% spatial block interval of {flood.low:.2f} to {flood.high:.2f}.",
        'The flood comparison depends on assumed export band order and an upstream terrain filter.',
        f"Burned area and active fire records give concentration ratios of {fire.loc['MCD64']:.2f} and {fire.loc['FIRMS high confidence']:.2f}.",
        'The flood and fire comparisons provide weak support for the selected upper decile.',
        'Local verification should focus on omitted lowlands, flood extents and fire attribution.',
        'No inventory establishes an independently sampled evaluation domain with known coverage.',
        'The analysis creates no artificial absence observations and makes no accuracy claim.'
    ]),
    ('What the audit established',22,'Reproduction   /   Phase III dashboard, release ledger and district table',[
        f"Checksums agree for all {info['raw_after']} raw files before and after the study across 417 logical groups.",
        f"Of {source['prior_checked']} checked Phase II products, the reuse register lists {source['reused_prior_data_products']} direct inputs.",
        f"The source ledger links {source['groups_with_links']} groups to products and classifies {source['directly_processed_groups']} as directly processed.",
        f"The feature store registers {sc['registered']} variables including {source['new_registered']} new definitions.",
        f"Physical screening uses {sc['scored']} distinct variables. The other {sc['registered']-sc['scored']} remain outside susceptibility scores.",
        f"Six additional surface-water variables describe observed water support separately.",
        'A 250 m grid does not add detail to coarse rainfall, drought or atmospheric measurements.',
        'Incomplete upstream drainage limits interpretation of local river height and routing.',
        f"The study evaluated {dash['imputation']['trials']} reconstruction trials. No fill method was approved for production.",
        f"Missing feature values total {dash['coverage']['before']:,} before and {dash['coverage']['after']:,} after that decision.",
        f"The design provides {dash['normalisation']['representations']} normalised tables and {dash['membership']['products']} fuzzy membership products.",
        'All six hazard bundles retain applicability, observed support and unknown status.',
        f"The workflow executed {info['notebooks']['notebooks']} notebooks covering {info['experiments']} experiments and {info['figures']} publication figures.",
        f"The release records 36 public acceptance criteria and {info['blockers_reviewed']} scientific blockers.",
        f"The technical suite passed {info['tests'].split()[0]} tests. Preprocessing recorded {quality['passed']} passes and {quality['failed']} failures.",
        f"Preprocessing also recorded {quality['warning']} warnings and {quality['deferred']} deferrals. The later atlas audit adds limited evidence.",
        f"Successful stages took {info['stage_seconds']/60:.1f} minutes and notebook runs took {info['notebooks']['seconds']/60:.1f} minutes.",
        'RELEASE.json records the final byte count, timing basis and software checks.',
        'The output manifest under data/metadata/phase_iii links each research product to its checksum.',
        'See reports/feature_study/REPRODUCE.md for local requirements, commands and evidence.'
    ])]
    assert len(sections)==5 and all(len(s[3])==20 for s in sections)
    return sections

def write_brief(info):
    sections=facts(info)
    lines=[line for _,_,_,points in sections for line in points]
    text=''.join(f'{i}. {sentence}\n' for i,sentence in enumerate(lines,1))
    assert len(text.splitlines())==100
    save(REPORT/(NAME+'.md'),text)
    W,H=A4
    ink='#122F43'
    sea='#006B67'
    grey='#476173'
    buffer=io.BytesIO()
    sheet=canv.Canvas(buffer,pagesize=A4,invariant=1)
    sheet.setTitle('Kerala | Multi-hazard hotspot assessment')
    def label(x,y,s,size=10,bold=False,color=ink,right=False,limit=None):
        font='Helvetica-Bold' if bold else 'Helvetica'
        if limit:
            size=min(size,size*limit/stringWidth(s,font,size))
        assert size>8,(size,s)
        sheet.setFillColor(HexColor(color))
        sheet.setFont(font,size)
        (sheet.drawRightString if right else sheet.drawString)(x,y,s)
    for i,(title,fig,note,points) in enumerate(sections):
        sheet.setFillColor(HexColor(sea))
        sheet.rect(0,H-8,W,8,fill=1,stroke=0)
        label(34,H-34,'KERALA    /    MULTI-HAZARD HOTSPOT ASSESSMENT',9,True,sea)
        label(W-34,H-34,f'RESEARCH BRIEF     {i+1} / 5',9,True,grey,True)
        label(34,H-68,title,25,True,limit=W-68)
        label(34,H-86,note,9,False,grey)
        for j,s in enumerate(points):
            y=H-376-j*21.05
            if j%5==0:
                sheet.setFillColor(HexColor('#D6E8E6'))
                sheet.rect(34,y+13,W-68,.8,fill=1,stroke=0)
            label(56,y,f'{i*20+j+1:02}',9,True,sea,True)
            label(67,y,s,10,limit=W-100)
        label(34,28,'250 m reporting grid    /    Partial study with documented scientific gaps',9,False,grey)
        label(W-34,28,f'FIGURE {fig:02}    /    KERALA STUDY',8.5,True,sea,True)
        sheet.showPage()
    sheet.save()
    with pdf.open(stream=buffer.getvalue(),filetype='pdf') as book:
        for i,(_,fig,_,_) in enumerate(sections):
            with pdf.open(PUB/f'figures/fig{fig:02}.pdf') as chart:
                book[i].show_pdf_page(pdf.Rect(33,94,W-33,354),chart,0)
        book.set_toc([[1,title,i+1] for i,(title,_,_,_) in enumerate(sections)])
        with atomic(REPORT/(NAME+'.pdf')) as tmp:
            book.save(tmp,garbage=4,deflate=True)

if __name__=='__main__':
    write_brief(load(REPORT/'RELEASE.json')|dict(source_counts=load(M/'SOURCE_COUNTS.json'),shoreline=load(D/'shoreline/atlas_summary.json')))
