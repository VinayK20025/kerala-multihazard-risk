# Analysis notebooks

Create these notebooks in order:

1. `01_data_exploration.ipynb`: inspect boundaries, source metadata, spatial/temporal coverage and nodata.
2. `02_hazard_labels.ipynb`: document event labels and negative sampling; export label audits.
3. `03_model_training.ipynb`: spatial-block evaluation, base learners, fusion, calibration and ablations.
4. `04_risk_assessment.ipynb`: overlap-aware aggregation, vulnerability and cascade sensitivity.

Keep substantive analysis in importable `src/` modules; notebooks should orchestrate and present results.
