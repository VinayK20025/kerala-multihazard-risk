# Kerala Multi-Hazard Risk and Fusion Modelling

A reproducible research codebase for multi-hazard susceptibility, event validation, ensemble fusion, spatial co-occurrence, cascade sensitivity, and risk assessment in Kerala, India.

> Research scaffold: these files do not assert model results, hazard labels, ensemble weights, cascade relationships, or validated risk estimates. Confirm all methods against verified data and implementation.

## Candidate Hazards
Flood, landslide, drought, coastal erosion, cyclone, and wildfire. Confirm final operational definitions and periods against the authoritative methods before training.

## Structure
- `config/`: study area and model settings.
- `data/`: raw, intermediate, processed data and provenance register. Large/restricted data are excluded from Git.
- `notebooks/`: staged analysis workflows.
- `src/`: reusable modules for ingestion, preprocessing, hazard models, fusion, validation, cascade and risk.
- `tests/`: tests.
- `outputs/`: generated metrics, figures, maps and audits.
- `docs/`: methodology and reproducibility protocols.

## Setup
Python 3.10+ recommended.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m pytest
```

## Data policy
Record provider, product/version, dates, native resolution, CRS, licence, download date, checksum and processing. Do not commit raw or restricted NRSC/GSI/NCCR products without confirming redistribution rights.

## Scientific safeguards
1. Separate event inventories from predictors.
2. Document positive labels and negative-sampling rules per hazard.
3. Audit target-derived predictors and event overlap.
4. Use geographically separated folds and report fold-level and pooled out-of-fold metrics.
5. Distinguish model scores from calibrated probabilities.
6. Compare fusion against base learners on identical folds.
7. Treat spatial co-occurrence as association, not proof of triggering.
8. Test sensitivity to hazard overlap, weights and vulnerability/cascade parameters.
9. Report failed fits and missing predictions; do not silently impute them.

See `docs/validation_protocol.md` and `docs/reproducibility.md` before production analysis.