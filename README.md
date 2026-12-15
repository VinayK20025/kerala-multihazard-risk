# Kerala Multi Hazard 
Paper - Are Hazards Really Cascading, or Are We Just Counting Them?

This repository contains the code, configurations, notebooks, and research documentation for an evidence-aware, indicator-based multi-hazard screening study in Kerala, India. The current assessment uses a common 250 m reporting grid while retaining the source resolution and time support of each input.

The study screens inland flood, landslide, potential coastal inundation, drought, and wildfire. Coastal erosion is withheld because the available shoreline evidence is incomplete. Outputs are relative screening indices and spatial summaries. They are not calibrated event probabilities, expected losses, or causal estimates of hazard interaction or cascading impacts. See the [final research report](reports/feature_study/FINAL_RESEARCH_REPORT.md) and [methods and evidence boundaries](reports/feature_study/METHODS.md).

## Start Here
- [Reproduction guide](reports/feature_study/REPRODUCE.md): environment, input data requirements, run order, and release verification.
- [Data acquisition and licensing](docs/DATA_ACCESS.md): how to prepare local inputs without distributing restricted data.
- [Notebook guide](notebooks/README.md): the current 36-notebook collection and its execution order.
- [Documentation index](docs/README.md): current study docs and archived preparation reports.
- [Final report](reports/feature_study/FINAL_RESEARCH_REPORT.md), [experiment register](reports/feature_study/EXPERIMENTS.md), and [shoreline evidence](reports/feature_study/SHORELINE_EVIDENCE.md).
- [Source register](data/external_sources.csv) and [citation guidance](data/raw/DATASET_CITATION.md).

## Repository Contents
- /config: Study Definitions, Run Settings, and the 36-notebook catalogue.
- /preprocessing_pipeline: Inventory, Preprocessing, study, notebook, and release code.
- /notebooks: Executable research notebooks, Grouped by study stage.
- /reports/feature_study: Current study findings, methods, experiments, and reproduction instructions.
- /reports/preprocessing: Phase-specific evidence and data-readiness snapshots.
- /data: Source register and local data folders; raw, intermediate, processed, derived, and metadata products are excluded from Git.
- /outputs and results: Generated products; Excluded from Git by default.

## Data Availability and Limits
A clean GitHub checkout does not contain the source datasets or generated feature tables. The current release used 524 local raw files, 417 logical source groups, and earlier grid and Phase II products. Those files are excluded because they are large, have different source licenses, or are not approved for redistribution. The tracked [external source register](data/external_sources.csv) is a provider and access starting point, not a complete frozen download manifest or a guarantee that every source is publicly downloadable.

The full feature-study workflow also verifies the file-level checksum inventory at data/metadata/MASTER_FILE_INVENTORY.csv and uses prior grid and Phase II outputs. These artifacts are not included in this source-only distribution. Therefore, the code and workflow are inspectable from GitHub, but the reported release cannot be regenerated from a fresh clone alone. See [data access](docs/DATA_ACCESS.md) for what is required before attempting a full run. Do not treat missing or unobserved data as hazard absence.

The 250 m grid is a reporting and alignment framework, not the native resolution of every input. Historical event checks are descriptive and do not supply fabricated negative examples. Spatial overlap is not evidence of triggering or a causal cascade.

## Quick start
Use Python 3.13, matching the documented release environment. From the repository root:
    python -m venv .venv

Windows PowerShell activation:

    .venv\Scripts\Activate.ps1

macOS or Linux activation:

    source .venv/bin/activate

Install the project dependencies:

    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt

Inspect the current Phase III dependency plans without opening local datasets:

    python -m preprocessing_pipeline.cli --config config/phase_iii_preprocessing.yaml --stage all --dry-run
    python -m preprocessing_pipeline.cli --config config/phase_iii_preprocessing.yaml --stage research --dry-run

A full run is only appropriate after installing the matching raw files, file inventory, frozen grid, and Phase II products described in the [reproduction guide](reports/feature_study/REPRODUCE.md). Package installation alone is not sufficient. The original host used Windows and the Microsoft Access Database Engine for one read-only HWSD extraction; a compatible database driver may be needed when rebuilding that input on other systems.

## GitHub Workflow
The GitHub Actions source-integrity workflow checks Python syntax and parses configuration and notebook files. It does not download data, execute notebooks, run the scientific pipeline, or validate the reported results. Follow [CONTRIBUTING.md](CONTRIBUTING.md) to prepare a clean commit. Keep raw and generated data out of commits, check the file list before pushing, and push only the intended branch.

## License and Attribution
The repository code is released under the [MIT License](LICENSE). That license does not grant rights to source datasets, maps, imagery, or generated derivatives. Follow the provider-specific terms and attribution requirements recorded in [data/external_sources.csv](data/external_sources.csv) and [data/raw/DATASET_CITATION.md](data/raw/DATASET_CITATION.md). Cite the software using [CITATION.cff](CITATION.cff).
