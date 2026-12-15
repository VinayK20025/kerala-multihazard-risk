"""Final reconciliation of consumption, contextual evidence, exclusions and support."""
from .core import *
import fnmatch
from .prepare import MASTER, DOM
from collections import defaultdict

def reconcile(stages):
    files=pd.read_csv(M/'MASTER_DATASET_INVENTORY.csv')
    groups=pd.read_csv(M/'DATASET_PROVENANCE.csv')
    matches=[]
    def link(pattern,role,output,provider,period,unit,domain,source='local metadata',version='unresolved'):
        hits=[r for r in files.itertuples() if fnmatch.fnmatchcase(r.relative_path,pattern)]
        assert hits,pattern
        assert output.is_file(),output
        h=sha(output)
        for r in hits:
            matches.append(dict(file_id=r.file_id,dataset_id=r.dataset_id,source=r.relative_path,raw_sha256=r.sha256,
             role=role,provider_or_product=provider,time_support=period,unit=unit,valid_domain=domain,
             evidence=source,version=version,representative_output=output.as_posix(),derived_sha256=h))
    t=D/'terrain/features.parquet'
    link('gee_review_revisions/srtm_30m/*mosaic*.tif','prior derivative',t,'SRTM','static DEM','m','observed elevations','Phase II DEM metadata','GL1 v003')
    link('ESA_WorldCover*Map.tif','prior derivative',D/'landcover/features.parquet','ESA WorldCover','2021','class fractions','valid subpixels','10.5281/zenodo.7254221','v200')
    link('ind_pop_2024*.tif','conservation benchmark',proc('exposure')/'assets.parquet','WorldPop','2024','persons','mapped population cells','10.5258/SOTON/WP00800','R2024A v1')
    link('gee_review_revisions/hydrosheds/*15arcsec.tif','native processing',D/'hydrology/features.parquet','HydroSHEDS','static','upstream count or D8 code','non-247 paired cells','paired accumulation support and native D8 consistency')
    link('southern-zone*.pbf','native processing',I/'extracted/osm.parquet','OpenStreetMap','extract, date unresolved','mapped geometry','southern zone window','OpenStreetMap contributors, ODbL')
    link('imdweb*.nc','prior daily series',D/'climate/precipitation/annual.parquet','IMD','2020-2025','mm/day','complete calendar years','NetCDF variable and timestamps')
    for key,u in [('TERRACLIMATE','mm, C, kPa, m/s and index'),('ERA5LAND_TEMPERATURE','C'),('GPM_IMERG','mm/h')]:
        link('KERALA_'+key+'_*.tif','native processing',D/'climate/atmosphere/features.parquet',key,'2018-2024',u,'seven valid annual exports','export band labels')
    link('DroughtAtlas_v2.zip','native processing',D/'drought/periods.csv','Drought Atlas of India','1901-2025 file calendar','SPEI','complete windows per source cell',
         'https://zenodo.org/records/20368514 matched MD5','v2')
    for key in ['KERALA_JRC_WATER_MONTH_COUNT_*.tif','KERALA_JRC_GSW*0000000000.tif']:
        link(key,'water context',D/'hydrology/surface_water.parquet','JRC surface water','file-specific','percent or months','observed water pixels only')
    for suffix in ['hdr','mdb','prj','bil']:
        link('HWSD2.'+suffix,'substrate context',D/'soil/features.parquet','FAO and IIASA','static mapping','see HWSD2_LAYERS_METADATA','dominant component by mapping unit','10.4060/cc3823en','2')
    for key in ['gsi_geology_2m','gsi_lineaments_250k']:
        link(key+'.geojson','geology context',D/'geology/features.parquet','GSI layer','survey epoch unresolved','class or line','mapped features only')
    for key in ['wris_lakes','wris_reservoirs','wris_waterbodies']:
        link(key+'.geojson','surface water support',D/'hydrology/features.parquet','WRIS layer','epoch unresolved','polygon','mapped waters')
    for key in ['lgd_subdistricts','lgd_panchayats','wris_subbasin']:
        link(key+'.geojson','administrative linkage',REF/'phase_iii_admin.parquet',key,'epoch unresolved','identifier','cell centre intersection')
    for key in ['nhp_hospitals','udise_schools']:
        link(key+'.geojson','mapped records',proc('exposure')/'assets.parquet',key,'epoch unresolved','records','unique IDs within land centres')
    link('gee_review_revisions/map_healthcare*/*minutes.tif','access context',proc('coping_capacity')/'travel_proxy.parquet',
         'healthcare accessibility export','source snapshot','minutes','nonnegative travel estimates')
    link('ibtracs.NI*.csv','prior track series',D/'cyclone/tracks.parquet','NOAA IBTrACS','1980-2024','degrees, knots and mb','North Indian Ocean regional subset','CSV units row','v04r01')
    for key,h in [('india_flood_inventory.geojson','flood'),('gsi_landslide_inventory.geojson','landslide'),('doi-*/Kerela landslide.*','landslide')]:
        link(key,'reserved observation source',proc('validation')/(h+'.parquet'),key,'mixed precision','event geometry','candidate records only')
    for key in ['DL_FIRE*.zip','modis_*India.csv']:
        link(key,'fire observations',proc('validation')/'active_fire.parquet','FIRMS export','individual acquisition dates','detections','reported satellite detections')
    link('gee_review_revisions/mcd64a1*/*.tif','burn observations',proc('validation')/'burns.parquet',
         'MCD64A1','2018-2024','burn day and QA','valid land and full monthly window','https://developers.google.com/earth-engine/datasets/catalog/MODIS_061_MCD64A1')
    link('gee_review_revisions/global_flood_database/*.tif','flood diagnostic',proc('validation')/'gfd_coverage.parquet','Global Flood Database candidate','event windows unresolved',
         'binary extent, duration, coverage','clear views outside permanent water','conditional catalogue order, slope mask')
    link('DFO_*.zip','extent check',proc('validation')/'flood_sources.csv','GFD archive','source filename','coverage','no local intersection')
    for f in ['Shoreline_Change_Atlas_Vol-III.pdf','Vol-3-Full.pdf']:
        link(f,'atlas review',D/'shoreline/atlas_pages.csv',f,'document','pages','atlas support only')
    link('Shoreline_Change_Atlas_Vol-III.pdf','historical HTL diagnostics',D/'shoreline/atlas_transects.parquet',
         'SAC ISRO and CWC','2004-06 and 2014-16 sheet dates','metres, metres per year','paired Kerala sheets only',
         'PDF pages 15-17, 58-112, 121-124. Official use marking.','Volume III')
    df=pd.DataFrame(matches)
    save(M/'SOURCE_TO_PRODUCT.csv',df)
    def join(v):
        return ' | '.join(sorted(set(v)))
    summary=df.groupby('dataset_id').agg({k:join for k in ['role','provider_or_product','time_support','unit','valid_domain',
                                    'evidence','version','representative_output','derived_sha256']})
    reconciled=groups.merge(summary.reset_index(),on='dataset_id',how='left',suffixes=['_initial',''])
    reconciled['role']=reconciled.role.fillna(reconciled.category)
    reconciled['derived_sha256']=reconciled.derived_sha256.fillna('no mapped derivative')
    reconciled['final_status']=np.where(reconciled.representative_output.notna(),'linked to output','retained in inventory only')
    save(M/'FINAL_DATASET_DISPOSITIONS.csv',reconciled.fillna('unresolved'))
    assert len(reconciled)==417
    old=[G,OLD,REF/'analysis_grid_250m.tif',REF/'kerala_land_mask_250m.tif',REF/'kerala_boundary.gpkg',
         P/'hazards/phase_ii/landslide/observations.parquet',P/'hazards/phase_ii/flood/observations.parquet',
         *list((I.parent/'phase_ii/climate').glob('imd_daily*.parquet')),*list((I.parent/'phase_ii/cyclone').glob('*.parquet')),
         *list((D.parent/'phase_ii/terrain').glob('*.tif')),*list((I.parent/'phase_ii/terrain').glob('*.tif'))]
    save(M/'REUSED_PRODUCTS.csv',pd.DataFrame([dict(path=p.as_posix(),sha256=sha(p)) for p in old]))
    counts=dict(reused_prior_data_products=len(old),prior_checked=stages['audit']['summary']['prior_verified'],
                source_files_with_links=df.source.nunique(),groups_with_links=len(summary),
                directly_processed_groups=df[~df.role.str.startswith(('prior','reserved','atlas','extent'))].dataset_id.nunique(),
                registered_before=47,retained_prior_columns=42,new_registered=stages['feature_store']['summary']['registered']-42,
                contextual_water_variables=len(pd.read_csv(D/'hydrology/surface_water.csv')))
    save(M/'SOURCE_COUNTS.json',counts)
    return counts
