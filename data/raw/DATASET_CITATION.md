# Dataset citations and attribution

Use this file to cite source datasets used by the Kerala multi-hazard risk project. This citation register was prepared against the source inventory documented on 11 December 2026; compare it with the files and original download records available when preparing a paper. Match the citation to the actual input version and product, include the required map attribution, and preserve the access date and local file lineage. The inventory describes a mixture of source data, clipped or summarized products, sidecars, and documentary maps; a filename alone does not establish a product version.

For source-file descriptions and known limitations, see [`RAW_DATASET_README.md`](RAW_DATASET_README.md). For dataset references and attribution requirements, see this register. The project source register is [`../../docs/data_sources.md`](../../docs/data_sources.md). The entries below distinguish verified citation details from citations that still require product-level confirmation.

## Citation rules for this project

1. Cite the dataset or product actually used, and cite its methods paper when the provider requests one. A methods paper does not substitute for the product-specific data citation.
2. Record the provider, product/version or collection, source URL/DOI, access date, native temporal and spatial support, license, local filename, and any transformations.
3. Keep the source dataset citation with every derived raster, table, map, event geometry and notebook export. For map-derived event layers, cite the source PDF and describe the georeferencing/digitization method and positional uncertainty.
4. Do not assign a familiar product citation to a file whose identity is unverified. In particular, do not cite the DEM tiles as SRTM until their source is established.
5. Check reuse terms for the exact downloaded product and source document before publication or redistribution. Citations and licenses are separate requirements.

## Dataset-to-citation register

| Raw input family | Citation to use | Attribution and qualification |
|---|---|---|
| geoBoundaries India ADM1/ADM2 | Runfola et al. (2020), geoBoundaries paper; also cite the individual boundary record by ID and source metadata. | ADM1 `IND-ADM1-93758946`: source DataMeet India community, represented year 2011, CC BY 2.5 India. ADM2 `IND-ADM2-76128533`: source Pathways Data Pvt. Ltd./LGDirectory, represented year 2021, ODbL 1.0. Preserve the different lineages and cite the boundary snapshot actually used. |
| Elevation tiles `N08E076.tif`–`N12E075.tif` | **Citation pending source identification.** | The tiles are 1-arc-second EPSG:4326 elevation candidates, but embedded metadata does not establish the provider/product or vertical units. Do not cite SRTM or another named product on the basis of tile coordinates alone. |
| ESA WorldCover 2021 v200 | Zanaga et al. (2022), *ESA WorldCover 10 m 2021 v200*, DOI [10.5281/zenodo.7254221](https://doi.org/10.5281/zenodo.7254221). | Cite the map product and report its valid-data coverage. For published maps, use the attribution: `© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium`. Product manual states CC BY 4.0. |
| Dynamic World 2024 candidate tiles | Brown et al. (2022), *Dynamic World, Near real-time global 10 m land use land cover mapping*, DOI [10.1038/s41597-022-01307-4](https://doi.org/10.1038/s41597-022-01307-4). | Use this as the product-method reference; cite the exact source collection/date range if recovered. Required attribution: `This dataset is produced for the Dynamic World Project by Google in partnership with National Geographic Society and the World Resources Institute.` The product is CC BY 4.0. The local 2024-titled rasters have incomplete acquisition/compositing provenance and partial coverage. |
| WorldPop R2024A v1 | Bondarenko et al., *Unconstrained estimates of 2024 total number of people per grid square at a resolution of 3 arc-seconds (approximately 100 m at the equator), R2024A version v1*, WorldPop, University of Southampton, DOI [10.5258/SOTON/WP00800](https://doi.org/10.5258/SOTON/WP00800). | Use the DOI and exact release metadata in the paper. Values are modeled population counts per source cell, not observed counts or population density. Review the release-specific terms before redistribution. |
| GHSL population/built-up candidates | European Commission, Joint Research Centre (2023), *GHSL Data Package 2023*, DOI [10.2760/098587](https://doi.org/10.2760/098587). | Cite the exact GHSL product, layer, epoch and release after checking each raster’s band descriptions and metadata. The local filenames alone do not fully establish product/version. |
| CHIRPS v3 annual rainfall | Funk et al. (2026), *The Climate Hazards Center Infrared Precipitation with Stations, Version 3*, *Scientific Data*, 13, 718, DOI [10.1038/s41597-026-07096-4](https://doi.org/10.1038/s41597-026-07096-4); data access: [Climate Hazards Center CHIRPS v3](https://www.chc.ucsb.edu/data/chirps3). | Cite the annual product files used (`chirps-v3.0.2024.tif`, `chirps-v3.0.2025.tif`) and the product version. These two years are not a climatological normal. |
| IMD gridded rainfall NetCDF | Pai et al. (2014), *Development of a new high spatial resolution (0.25° × 0.25°) long period (1901–2010) daily gridded rainfall data set over India and its comparison with existing data sets over the region*, *MAUSAM*, 65(1), 1–18, DOI [10.54302/mausam.v65i1.851](https://doi.org/10.54302/mausam.v65i1.851); [IMD 0.25° gridded rainfall download page](https://imdpune.gov.in/cmpg/Griddata/Rainfall_25_NetCDF.html). | The paper is a methodological/source reference for the 0.25° IMD grid. The local NetCDF covers 2020–2025; its exact provider download, extension and packaging were not established from the filename. Recover the download record and cite the exact product before publication. |
| ERA5-Land temperature candidates | Muñoz-Sabater et al. (2021), *ERA5-Land: a state-of-the-art global reanalysis dataset for land applications*, *Earth System Science Data*, 13, 4349–4383, DOI [10.5194/essd-13-4349-2021](https://doi.org/10.5194/essd-13-4349-2021); dataset record: [Copernicus Climate Data Store ERA5-Land](https://doi.org/10.24381/cds.e2161bac). | The annual Kerala GeoTIFFs are candidate summaries. Confirm their originating CDS/collection asset, aggregation, variable and units; cite that exact data record and the methods paper. |
| GPM IMERG annual candidates | NASA GPM (2023), *Integrated Multi-satellitE Retrievals for GPM (IMERG) Algorithm Theoretical Basis Document, Version 07*, [NASA GPM IMERG V07 documentation](https://gpm.nasa.gov/resources/documents/imerg-v07-technical-documentation). | The local annual GeoTIFFs do not identify the IMERG run, level, version or GES DISC source product. Recover that product identifier and use its product-page citation/DOI; do not cite an arbitrary half-hourly or daily IMERG DOI for an unverified annual summary. |
| TerraClimate candidates | Abatzoglou et al. (2018), *TerraClimate, a high-resolution global dataset of monthly climate and climatic water balance from 1958–2015*, *Scientific Data*, 5, 170191, DOI [10.1038/sdata.2017.191](https://doi.org/10.1038/sdata.2017.191); data record DOI [10.7923/G43J3B0R](https://doi.org/10.7923/G43J3B0R). | Cite the exact variables and local annual summary transformation. Check the original monthly source and data version because the Kerala-prefixed files are summaries and do not expose complete source lineage. |
| JRC Global Surface Water | Pekel, Cottam, Gorelick, and Belward (2016), *High-resolution mapping of global surface water and its long-term changes*, *Nature*, 540, 418–422, DOI [10.1038/nature20584](https://doi.org/10.1038/nature20584); see also the [JRC GSW catalog](https://developers.google.com/earth-engine/datasets/catalog/JRC_GSW1_4_GlobalSurfaceWater). | Cite the actual GSW layer/version. Long-term occurrence or monthly water presence is not an event-specific flood observation. For map products, retain the provider attribution shown in the product catalog. |
| MODIS active-fire candidates | Giglio, Schroeder, and Justice (2016), *The Collection 6 MODIS active fire detection algorithm and fire products*, *Remote Sensing of Environment*, 178, 31–41, DOI [10.1016/j.rse.2016.02.054](https://doi.org/10.1016/j.rse.2016.02.054). | The local yearly summaries do not establish the exact MODIS product or collection. Confirm Terra/Aqua, collection, source granules, summary method and product DOI before treating this as the final data citation. Detection days are not unique fire events. |
| India Drought Monitor indicator grids and national series | Water and Climate Lab, IIT Gandhinagar. *India Drought Monitor — Combined Drought Index and related products*. [India Drought Monitor data download](https://indiadroughtmonitor.in/data-download.html), accessed 2026-12-09. | The provider requests this citation and identifies its default terms as CC BY 4.0 unless stated otherwise. The local files have incomplete date/method metadata; retain their exact filenames and do not infer missing dates or thresholds. |
| OpenStreetMap extract | © OpenStreetMap contributors. [OpenStreetMap copyright and license](https://www.openstreetmap.org/copyright). | The data are under ODbL 1.0. Attribute OpenStreetMap and its contributors in maps and publications and follow ODbL requirements for derived databases. `southern-zone-261208.osm.pbf` suggests 2026-12-08, but that date is not verified by the PBF header. |
| HWSD v2.0 | FAO & IIASA (2023), *Harmonized World Soil Database version 2.0*, Rome and Laxenburg, DOI [10.4060/cc3823en](https://doi.org/10.4060/cc3823en). | Cite the database and describe the map-unit join, depth layer and component-share handling. Check the source’s current license and reuse conditions; the grid is generalized soil mapping, not field observation. |
| Flood/landslide maps and atlas PDFs | Cite each original document using its title, named authoring/issuing agency, publication date, edition/volume and page or map number as printed in the PDF. | Project review records KSDMA and/or NRSC/ISRO map credits for selected flood/landslide products. A single citation does not cover every PDF. Digitized 2018/2019 event geometries must cite their source map and report approximate positional accuracy; they are not survey locations or complete inventories. |
| River basin, shoreline and hurricane reference PDFs | Cite each PDF from its cover/title and copyright pages; record agency, authors, year, volume and page/map number. | `RiverBasinAtlas_Full.pdf`, `Shoreline_Change_Atlas_Vol-III.pdf`, `Historical Hurricane Tracks.pdf` and `Vol-3-Full.pdf` need document-level metadata confirmation. A reference atlas does not substitute for a digital river network, shoreline time series or event dataset. |
| Unidentified raster `out.tif` | **No citation can be assigned yet.** | Identify its source and processing lineage before using or citing it. |

## Full references

### Administrative boundaries

Runfola, D., Anderson, A., Baier, H., Crittenden, M., Dowker, E., et al. (2020). geoBoundaries: A global database of political administrative boundaries. *PLOS ONE*, 15(4), e0231866. https://doi.org/10.1371/journal.pone.0231866. Cite the source providers and boundary release identifiers in addition to this paper.

### Land cover and population

Brown, C. F., Brumby, S. P., Guzder-Williams, B., Birch, T., Hyde, S. B., Mazzariello, J., Czerwinski, W., Pasquarella, V. J., Haertel, R., Ilyushchenko, S., et al. (2022). Dynamic World, Near real-time global 10 m land use land cover mapping. *Scientific Data*, 9, 251. https://doi.org/10.1038/s41597-022-01307-4.

Bondarenko, M., Priyatikanto, R., Tejedor-Garavito, N., Zhang, W., McKeen, T., Cunningham, A., Woods, T., Hilton, J., Cihan, D., Nosatiuk, B., Brinkhoff, T., Tatem, A., and Sorichetta, A. *Unconstrained estimates of 2024 total number of people per grid square at a resolution of 3 arc-seconds (approximately 100 m at the equator), R2024A version v1*. WorldPop, University of Southampton. https://doi.org/10.5258/SOTON/WP00800.

European Commission, Joint Research Centre. (2023). *GHSL Data Package 2023*. Publications Office of the European Union. https://doi.org/10.2760/098587.

Zanaga, D., Van De Kerchove, R., Daems, D., De Keersmaecker, W., Brockmann, C., Kirches, G., Wevers, J., Cartus, O., Santoro, M., Fritz, S., Lesiv, M., Herold, M., Tsendbazar, N. E., Xu, P., Ramoino, F., and Arino, O. (2022). *ESA WorldCover 10 m 2021 v200*. https://doi.org/10.5281/zenodo.7254221.

### Rainfall and climate

Abatzoglou, J. T., Dobrowski, S. Z., Parks, S. A., and Hegewisch, K. C. (2018). TerraClimate, a high-resolution global dataset of monthly climate and climatic water balance from 1958–2015. *Scientific Data*, 5, 170191. https://doi.org/10.1038/sdata.2017.191. Data record: https://doi.org/10.7923/G43J3B0R.

Funk, C., Peterson, P., Harrison, L., Saldivar, R., Landsfeld, M., Pedreros, D., Shukla, S., Fink, A. H., Davenport, F., Peterson, S., Turner, W., Sonnier, A., Budde, M., Tabor, K., Verdin, J., Hauzaree, N. D., Naim, M., Alaso, D., and Husak, G. (2026). The Climate Hazards Center Infrared Precipitation with Stations, Version 3. *Scientific Data*, 13, 718. https://doi.org/10.1038/s41597-026-07096-4.

Huffman, G. J., Bolvin, D. T., Joyce, R., Nelkin, E. J., Tan, J., Braithwaite, D., Hsu, K., Kelley, O. A., Nguyen, P., Sorooshian, S., Watters, D. C., West, B. J., and Xie, P. (2023). *Integrated Multi-satellitE Retrievals for GPM (IMERG) Algorithm Theoretical Basis Document, Version 07*. NASA Goddard Space Flight Center. [NASA GPM V07 technical documentation](https://gpm.nasa.gov/resources/documents/imerg-v07-technical-documentation); [ATBD PDF](https://gpm.nasa.gov/sites/default/files/2023-07/IMERG_V07_ATBD_final_230712.pdf). Add the exact GES DISC dataset citation after identifying the source product.

Muñoz-Sabater, J., Dutra, E., Agustí-Panareda, A., Albergel, C., Arduini, G., Balsamo, G., Boussetta, S., Choulga, M., Harrigan, S., Hersbach, H., Martens, B., Miralles, D. G., Piles, M., Rodríguez-Fernández, N. J., Zsoter, E., Buontempo, C., and Thépaut, J.-N. (2021). ERA5-Land: a state-of-the-art global reanalysis dataset for land applications. *Earth System Science Data*, 13, 4349–4383. https://doi.org/10.5194/essd-13-4349-2021. Dataset record: https://doi.org/10.24381/cds.e2161bac.

Pai, D. S., Sridhar, L., Rajeevan, M., Sreejith, O. P., Satbhai, N. S., and Mukhopadhyay, B. (2014). Development of a new high spatial resolution (0.25° × 0.25°) long period (1901–2010) daily gridded rainfall data set over India and its comparison with existing data sets over the region. *MAUSAM*, 65(1), 1–18. https://doi.org/10.54302/mausam.v65i1.851. This paper describes the grid method; the provenance of the local 2020–2025 NetCDF extension remains to be confirmed.

### Water and fire

Giglio, L., Schroeder, W., and Justice, C. O. (2016). The Collection 6 MODIS active fire detection algorithm and fire products. *Remote Sensing of Environment*, 178, 31–41. https://doi.org/10.1016/j.rse.2016.02.054. Confirm the local summary’s MODIS product and collection before final publication.

Pekel, J.-F., Cottam, A., Gorelick, N., and Belward, A. S. (2016). High-resolution mapping of global surface water and its long-term changes. *Nature*, 540, 418–422. https://doi.org/10.1038/nature20584.

### Soils and drought

Food and Agriculture Organization of the United Nations (FAO) and International Institute for Applied Systems Analysis (IIASA). (2023). *Harmonized World Soil Database version 2.0*. Rome and Laxenburg. https://doi.org/10.4060/cc3823en.

Water and Climate Lab, IIT Gandhinagar. *India Drought Monitor — Combined Drought Index and related products*. https://indiadroughtmonitor.in/ (accessed 2026-12-09). The data-download page requests this citation and states CC BY 4.0 unless otherwise noted.

### NRSC flood product

Project source notes record this candidate reference: NRSC (2021), “Aggregated Flood Inundated area based on Historical Satellite Observations (AFIHSO) 2003–20,” DSC-Flood Project, Disaster Management Support Programme, RSAA, National Remote Sensing Centre, ISRO, Hyderabad, India. Apply it only to the corresponding AFIHSO source product/map, not automatically to every flood PDF in the raw inventory.

## Map and derived-product attribution

- **ESA WorldCover map:** `© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) processed by ESA WorldCover consortium`.
- **Dynamic World map:** `This dataset is produced for the Dynamic World Project by Google in partnership with National Geographic Society and the World Resources Institute.` Cite Brown et al. (2022) and the precise data collection/date range used.
- **OpenStreetMap:** `© OpenStreetMap contributors` with a visible link to https://www.openstreetmap.org/copyright where practical; comply with ODbL 1.0.
- **geoBoundaries:** name the boundary ID, upstream source and its license; ADM1 and ADM2 in this project have different source providers and licenses.
- **Event-map derivatives:** state “digitized from” the specific source PDF, identify the event-map year as shown on the map rather than as an independently verified event date, and report positional limitations.

## Citations still requiring source-file review

Before a paper submission, inspect the cover, title, credits and publication/copyright pages of each available source document and complete a precise reference for:

- Flood maps: `CROWD_INUNDATION.pdf`, `Flood-Inundation-Map_2020.pdf`, `Flood_2018-1.pdf`, `Flood_2019-1.pdf`, `FLOOD_INUNDATION2013.pdf`.
- Landslide maps/atlases: `Landslide-2018-1.pdf`, `Landslide-2019-1.pdf`, `LandslideAtlas_new_2023.pdf`, `Landslides_Atlas_of_India_Updated_25Aug2023.pdf`.
- Other reference PDFs: `Historical Hurricane Tracks.pdf`, `RiverBasinAtlas_Full.pdf`, `Shoreline_Change_Atlas_Vol-III.pdf`, `Vol-3-Full.pdf`.
- Source identity/version for the elevation, GPM, ERA5-Land, Dynamic World, GHSL, MODIS, JRC, IMD NetCDF and TerraClimate local rasters where it is not recoverable from embedded metadata.
- The provenance of `out.tif`; do not cite or use it until identified.

The current local inputs are not a substitute for preserving original provider download records. Add source URLs, access dates and checksums to the inventory when they are available.
