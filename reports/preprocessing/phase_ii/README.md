# Phase II preprocessing reports

This folder preserves the Phase II data preparation and readiness reports. It is a phase-specific evidence snapshot; generated manifests, checksums, grid products, source data, and technical test logs referenced by the reports are not included in the GitHub source distribution.

The original Phase II command is:

    python -m preprocessing_pipeline.cli --project-root . --config config/phase_ii.yaml --stage phase_ii --resume

This command requires the local inputs and frozen reference grid listed in config/phase_ii.yaml. A fresh clone is not sufficient. Review the [data access guide](../../../docs/DATA_ACCESS.md) and [full reproduction guide](../../feature_study/REPRODUCE.md) before attempting to rerun it.

Use the [Phase III report index](../phase_iii/README.md) and current [feature-study report](../../feature_study/FINAL_RESEARCH_REPORT.md) for later evidence and current study scope. The historical status remains partial with documented scientific gaps; these reports do not establish calibrated probabilities, expected losses, or causal cascade relationships.
