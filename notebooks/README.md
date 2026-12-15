# Research notebooks

The repository contains 36 executable notebooks arranged into eight study stages. The machine-readable catalogue is [config/research_catalogue.json](../config/research_catalogue.json), and the recorded execution list is [reports/feature_study/notebooks.json](../reports/feature_study/notebooks.json). The notebooks implement the current feature-screening study; older ten-notebook HE-TFME and cascade-planning notebooks were removed from the active workflow.

## Notebook groups

| Stage | Directory | Contents |
| --- | --- | --- |
| 01 | [Data audit](01_data_audit/) | Repository and source inventory, reference grid, support audit, missingness |
| 02 | [Feature engineering](02_feature_engineering/) | Terrain, hydrology, rainfall, atmosphere, drought, land cover, soil, coast, storms |
| 03 | [Methodological foundations](03_methodological_foundations/) | Feature store and domains, membership transformations, redundancy, weighting |
| 04 | [Individual hazards](04_individual_hazards/) | Flood, landslide, coastal inundation, coastal erosion readiness, drought, wildfire |
| 05 | [Multi-hazard](05_multi_hazard/) | Aggregation, overlap, typology, spatial structure, persistent patches |
| 06 | [Exposure and risk](06_exposure_and_risk/) | Exposure, vulnerability readiness, potential priority screening |
| 07 | [Validation and uncertainty](07_validation_and_uncertainty/) | Historical evidence, ablation, Monte Carlo scenarios, robust hotspots |
| 08 | [Research synthesis](08_research_synthesis/) | Administrative summaries and publication outputs |

## Run order

Run the data pipeline from the repository root before executing notebooks. A full workflow requires the local raw inputs, checksum inventory, frozen grid, and earlier products described in the [reproduction guide](../reports/feature_study/REPRODUCE.md). The hosted GitHub workflow checks notebook file structure but does not execute notebooks.

    python -m preprocessing_pipeline.cli --config config/phase_iii_preprocessing.yaml --stage all --resume
    python -m preprocessing_pipeline.cli --config config/phase_iii_preprocessing.yaml --stage research --resume
    python -m preprocessing_pipeline.research.notebooks

The driver runs notebooks in numeric order in separate Python kernels and reuses an existing execution only when the relevant input and output signatures still match. To select a range, use --start 17 --end 22. Run the release audit after notebook generation:

    python -m preprocessing_pipeline.research.release

## Inputs and outputs

Notebooks consume generated products under data/processed/, data/derived/, data/interim/, and data/metadata/. Their outputs are saved under results/ and local report directories. These are not shipped with the source repository. Use the local run manifests and checksums produced by the pipeline to identify stale or mismatched outputs.

## Scientific safeguards

- Unknown event status is not absence; the workflow does not create artificial negative labels.
- The 250 m grid is a reporting scaffold and does not increase native source resolution.
- Historical enrichment and event concentration are descriptive associations, not causal evidence.
- Feature weights are not causal importance estimates.
- Spatial overlap is not proof of a physical cascade.
- Coastal erosion remains outside the scored pathways because the evidence is incomplete.
- Relative screening indices are not calibrated occurrence probabilities or expected losses.

See the [methods](../reports/feature_study/METHODS.md) and [final report](../reports/feature_study/FINAL_RESEARCH_REPORT.md) for the detailed interpretation limits.
