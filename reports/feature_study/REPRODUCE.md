# Reproducing the Kerala feature study

## Reproduction status

This repository is a source-code and documentation release, not a complete data release. The reported study used 524 local raw files, a file-level SHA-256 inventory, frozen reference-grid and Phase II products, and generated metadata. Those inputs and outputs are not present in a fresh GitHub checkout. The tracked provider register is partial and does not contain enough information to recreate every local source. As a result, the documented code workflow is inspectable, but exact end-to-end reproduction is not possible from this repository alone.

The processing code expects the local source files under data/raw/, a checksum inventory at data/metadata/MASTER_FILE_INVENTORY.csv, and the prior grid and Phase II products under data/processed/ and data/metadata/. Check [data access](../../docs/DATA_ACCESS.md) and [the source register](../../data/external_sources.csv) before acquiring data. Confirm source terms and exact product versions with each provider. Do not substitute files based only on matching filenames.

## Environment

The recorded study environment used Windows and Python 3.13. Install the dependencies from the repository root:

    python -m venv .venv
    .venv\Scripts\Activate.ps1
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt

On macOS or Linux, activate the environment with source .venv/bin/activate. Some source preparation may require native geospatial utilities. The original host used GDAL with OSM support and the 64-bit Microsoft Access Database Engine for a read-only HWSD extraction. That Access provider is Windows-specific; users on other systems need an equivalent supported way to prepare the same input. requirements.txt provides minimum package versions, not a lockfile for the original release environment.

## Workflow

Run commands from the repository root. After installation, a source-only clone can inspect the Phase III dependency plans without opening local datasets:

    python -m preprocessing_pipeline.cli --config config/phase_iii_preprocessing.yaml --stage all --dry-run
    python -m preprocessing_pipeline.cli --config config/phase_iii_preprocessing.yaml --stage research --dry-run

The Phase II dry-run also reads the frozen reference grid and mask before it prints the plan. It therefore requires the local baseline files. A complete run requires the matching source data, file checksum inventory, 250 m reference grid, and Phase I/II baseline products. These are not available in a clean clone. The source register is not a complete download recipe.

Once the exact data and baseline are available, run Phase II and then the current Phase III study:

    python -m preprocessing_pipeline.cli --project-root . --config config/phase_ii.yaml --stage phase_ii --resume
    python -m preprocessing_pipeline.cli --config config/phase_iii_preprocessing.yaml --stage all --resume
    python -m preprocessing_pipeline.cli --config config/phase_iii_preprocessing.yaml --stage research --resume
    python -m preprocessing_pipeline.research.notebooks
    python -m preprocessing_pipeline.research.release
    python -m preprocessing_pipeline.research.release --verify-only

Phase II uses a pre-existing frozen 250 m grid, source inventory, and supporting Phase I products; it does not create that baseline from an empty checkout. The generic config/preprocessing.yaml workflow is an earlier preparation configuration with a different expected grid size and is not a substitute for the frozen Phase II baseline. Phase III all runs preprocessing and readiness reports; research runs analyses, sensitivity and historical diagnostics, maps, and synthesis. The notebook driver executes the current 36 notebooks in numeric order using fresh Python kernels; add --start 17 --end 22 to select a notebook range. The release command writes study summaries and performs release-level consistency checks. Verify-only checks a previously generated local release; it cannot work from a source-only clone with no outputs.

Use --dry-run before a long run once its required inputs are available. Resume markers are specific to local input and configuration signatures. Do not copy a previous run marker or mix outputs from different source versions when comparing results. Some source preparation is memory and storage intensive. A completed release took about 20 minutes for the recorded processing stages on its original host, excluding notebook execution; this is not a runtime guarantee.

## Inputs not needed for core computation

Privately supplied source documents and comment-level response mappings are not included in this repository and are not required for the core preprocessing or feature-study calculations. Do not configure machine-specific Downloads paths or add private correspondence to tracked configuration files.


## Outputs and interpretation

Generated tables, rasters, manifests, figures, maps, and notebook exports are written below data/, outputs/, results/, and reports/preprocessing/. They are excluded from Git unless a small documentation file is explicitly allowed. The checked-in report files summarize one local release; they do not bundle the analytical output tables or make the source inputs downloadable.

The analysis is an evidence-aware screening assessment, not a calibrated probability or expected-loss model. Historical event checks are descriptive. No fabricated negative observations are used. Coastal erosion remains unscored because the evidence is patchy. Spatial co-occurrence does not establish a physical trigger or a causal cascade.

For the current findings and methodology, see the [final research report](FINAL_RESEARCH_REPORT.md), [methods](METHODS.md), [experiment register](EXPERIMENTS.md), [shoreline evidence](SHORELINE_EVIDENCE.md), [release record](RELEASE.json), and [notebook guide](../../notebooks/README.md).
