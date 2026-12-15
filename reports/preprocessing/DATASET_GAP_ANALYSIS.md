> **Distribution scope:** This is a phase-specific evidence snapshot. Some cited manifests and generated data are stored locally and are not included in the GitHub source distribution. See the [reproduction guide](../feature_study/REPRODUCE.md).

# Dataset gap analysis

| gap_class | gap | scientific_consequence | available_alternative | priority |
| --- | --- | --- | --- | --- |
| Critical scientific blocker | Independent event inventories are incomplete or not geometrically verified for most hazards. | Do not interpret operational proxies as confirmed occurrence or absence. | Flood/landslide candidate sources; event files require inspection | High |
| Critical scientific blocker | DEM attribution/vertical units are unresolved for the root elevation tiles. | Terrain derivatives from those tiles remain withheld. | SRTM-named reviewed mosaic is a separate candidate | High |
| Required for independent validation | August 2018 flood and July 2024 Wayanad landslide candidate geometries overlap label construction periods. | Any independent model evaluation requires event exclusion/refitting or different events. | DFO/Global Flood Database; landslide inventories | High |
| Required for probability calibration | Case-control and hard-negative sampling do not estimate population prevalence. | Scores cannot be interpreted as occurrence probabilities. | Sampling metadata; representative observation coverage | High |
| Required for physical cascade investigation | Event-resolved time ordering and verified hydrological links are incomplete. | Spatial overlap and feature association cannot establish triggering. | HydroSHEDS/WRIS layers and event timestamps | High |
| Required for coastal hazard improvement | No independent marine-inundation mechanism inventory was verified. | Coastal-zone flood remains nested operational subset; compound mechanism unresolved. | NRSC/KS-DMA event maps; verified coastal inundation data | High |
| Required for vulnerability modelling | District/state socioeconomic indicators have incompatible years/geographic support. | No fine-grid vulnerability/coping score is generated. | Census and service datasets; verified methodology | High |
| Required for independent risk validation | No compatible, independently geolocated disaster loss catalogue is verified. | Expected annual loss and validated risk claims are withheld. | EM-DAT candidate requires schema/licence/spatial review | High |
| Required for scale harmonisation | The manuscript includes 5 km analysis-unit summaries, but this run is 250 m-grid only. | Aggregate outputs at 5 km and reconcile maxima before comparing reporting units. | Additional zonal summaries | Medium |
| Optional improvement | Many external source URLs, versions, dates, and licences are incomplete. | Unresolved provenance rows must be reviewed before publication/redistribution. | Official provider catalogues; source terms | Medium |

No data were downloaded to fill these gaps.
