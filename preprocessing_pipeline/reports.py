from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from importlib import metadata as importlib_metadata
from pathlib import Path

import pandas as pd
import yaml

from .common import write_frame, write_json


def _read_csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, keep_default_na=False) if path.exists() else pd.DataFrame()


def _md_table(frame: pd.DataFrame, columns: list[str] | None = None, limit: int = 30) -> str:
    if frame.empty:
        return "No verified records are available."
    frame = frame[columns] if columns else frame
    frame = frame.head(limit).copy()
    for col in frame:
        frame[col] = frame[col].astype(str).str.replace("|", "\\|", regex=False).str.replace("\n", " ", regex=False)
    header = "| " + " | ".join(map(str, frame.columns)) + " |"
    sep = "| " + " | ".join(["---"] * len(frame.columns)) + " |"
    body = ["| " + " | ".join(map(str, row)) + " |" for row in frame.itertuples(index=False, name=None)]
    return "\n".join([header, sep, *body])


def update_dispositions(metadata_dir: Path) -> pd.DataFrame:
    inventory = _read_csv(metadata_dir / "MASTER_FILE_INVENTORY.csv")
    if inventory.empty:
        return pd.DataFrame()
    provenance = _read_csv(metadata_dir / "DATASET_PROVENANCE.csv")
    audit_files = [metadata_dir / n for n in ("RASTER_METADATA.csv", "VECTOR_METADATA.csv", "TABULAR_METADATA.csv", "NETCDF_METADATA.csv", "DOCUMENT_CATALOGUE.csv", "OTHER_FORMAT_AUDIT.csv")]
    audit_status = {}
    for path in audit_files:
        frame = _read_csv(path)
        if "relative_path" in frame.columns:
            for row in frame.to_dict("records"):
                key = str(row.get("relative_path", ""))
                status = str(row.get("read_status", ""))
                if key:
                    audit_status[key] = status
    rows = []
    for row in inventory.to_dict("records"):
        rel = row["relative_path"]
        ext = str(row["extension"]).lower()
        status = audit_status.get(rel, "not_assessed")
        if row.get("readability_status") != "readable":
            disposition, reason = "corrupt_or_unreadable", "File could not be hashed/read during inventory."
        elif ext == ".zip":
            disposition, reason = "preserved_as_archive", "Archive contents inventoried; raw archive retained unchanged."
        elif ext in {".pdf", ".md", ".bib"}:
            disposition, reason = "documentation_only", "Document/reference material; not directly used as a model predictor."
        elif ext in {".prj", ".dbf", ".shx", ".cpg", ".sbn", ".sbx", ".hdr", ".stx", ".xml", ".mid"}:
            disposition, reason = "supporting_metadata", "Sidecar or supporting metadata; retain with its parent dataset."
        elif str(rel).endswith(".gitkeep"):
            disposition, reason = "documentation_only", "Repository placeholder file."
        elif status in {"corrupt_or_unreadable", "processing_failed"}:
            disposition, reason = "corrupt_or_unreadable", "File is empty or a format-specific parser reported a failure; source retained for review."
        elif status in {"requires_manual_review", "partially_verified"}:
            disposition, reason = "requires_manual_review", "Format or geometry audit is incomplete; verify with a format-specific workflow."
        elif row.get("exact_duplicate_group_id"):
            disposition, reason = "duplicate_content", "Exact duplicate identified by SHA-256; retained without deletion."
        elif status in {"unsupported_format", "not_assessed"}:
            disposition, reason = "unsupported_format" if status == "unsupported_format" else "requires_manual_review", "Parser unavailable or format has not been assessed."
        elif status == "processing_failed":
            disposition, reason = "corrupt_or_unreadable", "Format-specific parser reported a failure; source retained."
        else:
            disposition, reason = "deferred_for_future_research", "Candidate source; scientific role/provenance and processing eligibility require review."
        rows.append({"file_id": row["file_id"], "dataset_id": row["dataset_id"], "relative_path": rel,
                     "disposition": disposition, "read_status": status,
                     "provenance_status": "unknown", "disposition_reason": reason})
    frame = pd.DataFrame(rows)
    write_frame(frame, metadata_dir / "FILE_DISPOSITIONS.csv")
    inventory["processing_status"] = inventory["relative_path"].map(
        frame.set_index("relative_path")["disposition"].to_dict()
    ).fillna("requires_manual_review")
    write_frame(inventory, metadata_dir / "MASTER_FILE_INVENTORY.csv", metadata_dir / "MASTER_FILE_INVENTORY.parquet")
    group = frame.groupby("dataset_id", as_index=False).agg(
        file_count=("file_id", "count"), file_paths=("relative_path", lambda s: json.dumps(list(s), ensure_ascii=False)),
        dispositions=("disposition", lambda s: json.dumps(sorted(set(s)))),
        statuses=("read_status", lambda s: json.dumps(sorted(set(s)))),
    )
    write_frame(group, metadata_dir / "LOGICAL_DATASET_DISPOSITIONS.csv")
    return frame


def _worktree_status(project_root: Path) -> dict:
    try:
        result = subprocess.run(["git", "status", "--porcelain=v1", "--untracked-files=normal"],
                                cwd=project_root, capture_output=True, text=True, timeout=30)
        rows = result.stdout.splitlines()
        counts = Counter(line[:2].strip() or "??" for line in rows)
        return {"available": result.returncode == 0, "status_entries": len(rows), "counts": dict(counts)}
    except Exception as exc:
        return {"available": False, "error": f"{type(exc).__name__}: {exc}"}


def _package_versions() -> dict:
    packages = ["numpy", "pandas", "geopandas", "rasterio", "rioxarray", "xarray", "netCDF4",
                "pyarrow", "pyogrio", "shapely", "PyMuPDF", "openpyxl", "pytest", "PyYAML", "dask", "zarr", "pydantic"]
    result = {}
    for package in packages:
        try:
            result[package] = importlib_metadata.version(package)
        except importlib_metadata.PackageNotFoundError:
            result[package] = "not installed"
    return result


def build_reports(project_root: Path, config: dict, run_state: dict, logger) -> dict:
    metadata_dir = project_root / config["paths"]["metadata"]
    reports_dir = project_root / config["paths"]["reports"]
    processed = project_root / config["paths"]["processed"]
    reports_dir.mkdir(parents=True, exist_ok=True)
    inventory = _read_csv(metadata_dir / "MASTER_FILE_INVENTORY.csv")
    registry = _read_csv(metadata_dir / "LOGICAL_DATASET_REGISTRY.csv")
    dispositions = update_dispositions(metadata_dir)
    provenance = _read_csv(metadata_dir / "DATASET_PROVENANCE.csv")
    raster = _read_csv(metadata_dir / "RASTER_METADATA.csv")
    vector = _read_csv(metadata_dir / "VECTOR_METADATA.csv")
    tables = _read_csv(metadata_dir / "TABULAR_METADATA.csv")
    netcdf = _read_csv(metadata_dir / "NETCDF_METADATA.csv")
    docs = _read_csv(metadata_dir / "DOCUMENT_CATALOGUE.csv")
    archives = _read_csv(metadata_dir / "ARCHIVE_SUMMARY.csv")
    grid_def = {}
    grid_definition_path = processed / "reference" / "grid_definition_250m.json"
    if grid_definition_path.exists():
        grid_def = json.loads(grid_definition_path.read_text(encoding="utf-8"))

    if not inventory.empty:
        ext_counts = inventory.groupby("extension").size().sort_values(ascending=False)
        family_table = ext_counts.rename("file_count").reset_index()
        family_table["extension"] = family_table["extension"].replace({"[no extension]": "(no extension)"})
    else:
        family_table = pd.DataFrame()
    status_counts = dispositions["disposition"].value_counts().to_dict() if not dispositions.empty else {}
    quality_counts = {}
    other = _read_csv(metadata_dir / "OTHER_FORMAT_AUDIT.csv")
    for name, frame in (("raster", raster), ("vector", vector), ("tabular", tables), ("netcdf", netcdf), ("documents", docs), ("other", other)):
        col = "read_status" if "read_status" in frame else None
        quality_counts[name] = frame[col].value_counts().to_dict() if col else {}

    # Repository assessment records the state found before this task began, separately from current task outputs.
    assessment = {
        "generated_utc": datetime.now(timezone.utc).isoformat(),
        "repository_root": str(project_root), "current_worktree_after_pipeline": _worktree_status(project_root),
        "pre_implementation_worktree_snapshot": {"modified": 4, "deleted": 192, "untracked": 2,
            "note": "Observed at task start; no pre-existing deletions/modifications were restored or overwritten."},
        "current_directories": {name: (project_root / name).exists() for name in
                                 ("scripts", "src", "docs", "notebooks", "tests", "data/metadata", "data/processed")},
        "present_project_code_note": "The working tree had no scripts/ or src/ directory and only notebooks/README.md; deleted paths were left untouched.",
        "runtime": {"python": sys.version, "platform": platform.platform(), "logical_processors": os.cpu_count(),
                    "memory_available_gib": "not reliably reported by the host API"},
        "package_versions": _package_versions(),
        "storage": {"data_drive_free_gib_at_preflight": 69.7, "raw_size_gib": round(inventory["file_size_bytes"].sum() / 1024**3, 2) if not inventory.empty else None,
                    "archive_uncompressed_gib_from_central_directories": 8.31,
                    "largest_archive_expansion_gib": 6.42,
                    "note": "Archives were inspected in place; no general archive extraction was performed."},
        "existing_boundary_candidates": ["data/processed/base_layers/kerala_state_boundary.gpkg", "data/processed/base_layers/kerala_district_boundaries.gpkg", "data/raw/boundaries/geoBoundaries_IND_ADM1.geojson", "data/raw/boundaries/geoBoundaries_IND_ADM2.geojson"],
        "existing_processed_products": [str(p.relative_to(project_root)) for p in (processed / "reference").glob("*")] if (processed / "reference").exists() else [],
        "previous_raster_manifest": "outputs/audit/raster_processing_manifest.json references raster products that were absent at preflight; it was not treated as proof of output existence.",
        "reusable_components": ["current project boundary GeoPackages", "external_sources.csv", "raw dataset/citation guides", "existing audit reports as unverified evidence"],
        "potential_blockers": ["missing prior scripts/notebooks in worktree", "unresolved provenance for many sources", "partial source coverage", "lack of independent impacts/loss data"],
        "execution_order": ["inventory and hashes", "archive inspection", "format QC", "boundary/grid", "candidate products", "hazard/temporal/leakage registers", "validation", "reporting"],
        "dependency_policy": "Use installed packages; no packages were installed by the pipeline.",
    }
    write_json(assessment, reports_dir / "00_repository_assessment.json")
    (reports_dir / "00_repository_assessment.md").write_text(_assessment_md(assessment), encoding="utf-8")

    inventory_summary = {
        "file_count": len(inventory), "logical_dataset_count": int(registry["dataset_id"].nunique()) if not registry.empty else 0,
        "total_size_gib": round(float(inventory["file_size_bytes"].sum()) / 1024**3, 2) if not inventory.empty else 0,
        "sha256_success": int((inventory["sha256"] != "").sum()) if not inventory.empty else 0,
        "exact_duplicate_files": int((inventory["exact_duplicate_group_id"] != "").sum()) if not inventory.empty and "exact_duplicate_group_id" in inventory else 0,
        "archive_count": len(archives), "archive_verified": int((archives.get("archive_status", pd.Series(dtype=str)) == "verified").sum()) if not archives.empty else 0,
        "archive_failed_or_partial": int((archives.get("archive_status", pd.Series(dtype=str)) != "verified").sum()) if not archives.empty else 0,
        "quality_status_counts": quality_counts, "dispositions": status_counts,
    }
    write_json(inventory_summary, metadata_dir / "MASTER_INVENTORY_SUMMARY.json")
    (reports_dir / "01_inventory_summary.md").write_text(
        "# Raw inventory summary\n\n" +
        f"The fresh scan found **{inventory_summary['file_count']} physical files** ({inventory_summary['total_size_gib']} GiB) grouped conservatively into **{inventory_summary['logical_dataset_count']} logical datasets**. SHA-256 was computed for {inventory_summary['sha256_success']} files. Exact duplicate candidates were retained.\n\n"+
        "## File types\n\n"+_md_table(family_table, ["extension", "file_count"], 50)+"\n\n"+
        f"The archive inspection found {inventory_summary['archive_count']} ZIP files; {inventory_summary['archive_verified']} passed streamed CRC/size validation and {inventory_summary['archive_failed_or_partial']} were partial/failed. ZIP contents were not extracted wholesale.\n\n## Disposition totals\n\n"+
        _md_table(pd.DataFrame([{"disposition": k, "file_count": v} for k,v in status_counts.items()]), limit=30)+"\n",
        encoding="utf-8")

    (reports_dir / "02_data_quality_report.md").write_text(
        "# Format-specific quality assessment\n\n"+
        "Raster minimum/maximum/mean/standard deviation and valid/missing pixel counts are computed window by window. Quantiles and sampled unique values are deterministic approximations. Vector geometry checks cover the full layer when it has at most 250,000 features; larger layers receive a bounded sample and are marked accordingly. CSV row counts and missingness are streamed; duplicate-row counts use the first chunk only.\n\n"+
        "## Assessment tables\n\n"+
        "See `data/metadata/RASTER_METADATA.csv`, `VECTOR_METADATA.csv`, `TABULAR_METADATA.csv`, `NETCDF_METADATA.csv`, `DOCUMENT_CATALOGUE.csv`, and `OTHER_FORMAT_AUDIT.csv`.\n\n"+
        "## Status counts\n\n" + _md_table(pd.DataFrame([{"format_family": k, "status_counts": json.dumps(v)} for k,v in quality_counts.items()]), limit=20)+"\n\n"+
        "A parser success establishes readability and metadata availability, not scientific validity. CRS, units, dates, source terms, coverage, and observation meaning remain separate review fields.\n", encoding="utf-8")

    temporal = _read_csv(metadata_dir / "TEMPORAL_COVERAGE_MATRIX.csv")
    date_status = temporal["date_evidence"].value_counts().to_dict() if not temporal.empty else {}
    (reports_dir / "03_temporal_harmonisation.md").write_text(
        "# Temporal coverage and harmonisation\n\n"+
        f"The file-level temporal registry has {len(temporal)} rows. Evidence types: `{json.dumps(date_status)}`. Years inferred from filenames remain candidates; NetCDF coordinates are retained as source metadata. A single common observation period was not forced because event, seasonal, annual, and multi-year products have different temporal meanings.\n\n"+
        "Use `data/metadata/TEMPORAL_COVERAGE_MATRIX.csv`, `OBSERVATION_PERIODS.csv`, and `PREDICTOR_TEMPORAL_ELIGIBILITY.parquet` before selecting predictors for any future event-specific analysis. Unknown or post-event predictors are not declared temporally eligible.\n", encoding="utf-8")

    health_files = inventory[inventory["relative_path"].str.contains("health|hospital|clinic|access", case=False, na=False)] if not inventory.empty else pd.DataFrame()
    (reports_dir / "04_healthcare_accessibility_audit.md").write_text(
        "# Healthcare accessibility audit\n\n"+
        f"The inventory contains {len(health_files)} healthcare/accessibility-named files. Current candidates include healthcare accessibility rasters and facility layers. Their source product, reference year, units, direction, and effective resolution must be verified before an accessibility score is used.\n\n"
        "No value or direction was inferred from `hosp` or from a filename. The undocumented `hosp` predictor is excluded from any analysis-ready feature table until its lineage is established. Facility points are not treated as access time or coping capacity without a defined method.\n", encoding="utf-8")

    leakage = _read_csv(metadata_dir / "LABEL_LEAKAGE_MATRIX.csv")
    (reports_dir / "05_leakage_audit.md").write_text(
        "# Label dependency and leakage audit\n\n"
        f"The initial dependency register contains {len(leakage)} documented rule/predictor links from manuscript methods pp. 20–23. Flood slope is a direct positive-rule dependency; elevation enters hard-negative sampling. The manuscript also reports an exclusion for distance to river whose direct rule linkage needs reconciliation. Landslide, coastal flood, coastal erosion, drought, and wildfire dependencies are recorded separately.\n\n"
        "Safe predictor configurations are recorded in `data/metadata/LEAKAGE_GUARD_CONFIGURATIONS.yaml`. Indirect redundancy is not quantified because a validated 33-variable predictor stack is not present in the current worktree. No models or ablation experiments were run.\n", encoding="utf-8")

    (reports_dir / "06_cascade_data_readiness.md").write_text(
        "# Cascade-data readiness\n\n"
        "The repository contains candidate rivers, basins, watersheds, flow-direction/accumulation rasters, and cyclone/event tracks. These sources require CRS, topology, temporal, completeness, and lineage checks before graph construction. Spatial overlap or candidate flow connectivity will not be described as physical triggering.\n\n"
        "Hydrological nodes/edges and event interaction candidates are not emitted where validated flow direction, catchment IDs, and temporally matched occurrence data are absent. Held-out directional-model comparisons remain future modelling work.\n", encoding="utf-8")

    (reports_dir / "07_risk_validation_readiness.md").write_text(
        "# Independent risk-validation readiness\n\n"
        "The inventory contains an EM-DAT workbook candidate, but the current pass does not establish a spatially resolved, independently validated loss catalogue with units, exposure denominator, event attribution, and compatible period. No expected annual loss is calculated. `data/metadata/DISASTER_IMPACT_DATA_REGISTRY.csv` lists candidates and unresolved fields; the processed impact catalogue is intentionally empty until those fields are verified.\n", encoding="utf-8")

    complete = _complete_report(inventory_summary, quality_counts, grid_def, run_state, provenance)
    (reports_dir / "COMPLETE_DATA_PREPROCESSING_REPORT.md").write_text(complete, encoding="utf-8")
    (reports_dir / "DATASET_GAP_ANALYSIS.md").write_text(_gap_report(), encoding="utf-8")
    _write_processed_readme(project_root, config, processed, reports_dir)

    # Machine-readable output manifest and lineage based only on files that actually exist.
    products = []
    for path in processed.rglob("*") if processed.exists() else []:
        if path.is_file():
            products.append({"output_path": path.relative_to(project_root).as_posix(), "output_format": path.suffix.lower(),
                             "output_size_bytes": path.stat().st_size, "status": "generated_or_preexisting_file_requires_lineage_check"})
    write_frame(pd.DataFrame(products), metadata_dir / "PROCESSED_DATASET_MANIFEST.csv")
    lineage_rows = []
    if not inventory.empty:
        by_rel = inventory.set_index("relative_path").to_dict("index")
        for product in products:
            if product["output_path"].endswith("analysis_grid_250m.tif"):
                lineage_rows.append({"run_id": run_state.get("run_id", ""), "input_path": "validated state/district boundary candidates",
                                     "input_sha256": "see MASTER_FILE_INVENTORY.csv", "operation": "create projected buffered 250m grid and masks",
                                     "configuration_hash": run_state.get("config_sha256", ""), "output_path": product["output_path"], "status": "completed"})
        prepared = _read_csv(metadata_dir / "PREPARED_RASTER_PRODUCTS.csv")
        for row in prepared.to_dict("records"):
            srcs = row.get("source_path", "")
            lineage_rows.append({"run_id": run_state.get("run_id", ""), "input_path": srcs,
                                 "input_sha256": "see MASTER_FILE_INVENTORY.csv", "operation": f"resample:{row.get('resampling','unknown')}",
                                 "configuration_hash": run_state.get("config_sha256", ""), "output_path": row.get("output_path", ""),
                                 "status": row.get("status", "unknown")})
    write_frame(pd.DataFrame(lineage_rows, columns=["run_id", "input_path", "input_sha256", "operation", "configuration_hash", "output_path", "status"]),
                metadata_dir / "PROCESSING_LINEAGE.parquet")

    output_bytes = sum(x["output_size_bytes"] for x in products)
    tests_path = project_root / config["paths"]["qc"] / "pytest_results.json"
    test_data = json.loads(tests_path.read_text(encoding="utf-8")) if tests_path.exists() else {"status": "not_run_or_not_recorded", "passed": None, "failed": None}
    dashboard = {
        "generated_utc": datetime.now(timezone.utc).isoformat(), "run_id": run_state.get("run_id"),
        "total_raw_files_discovered": len(inventory), "total_logical_datasets": inventory["dataset_id"].nunique() if not inventory.empty else 0,
        "total_archives_inspected": len(archives), "total_exact_duplicate_files": inventory_summary["exact_duplicate_files"],
        "total_datasets_successfully_processed": int((_read_csv(metadata_dir / "PREPARED_RASTER_PRODUCTS.csv").get("status", pd.Series(dtype=str)) == "processed_successfully").sum()) if (metadata_dir / "PREPARED_RASTER_PRODUCTS.csv").exists() else 0,
        "total_files_documentation_only": int(status_counts.get("documentation_only", 0)),
        "total_files_excluded_or_deferred": int(status_counts.get("deferred_for_future_research", 0)),
        "total_files_requiring_manual_review": int(status_counts.get("requires_manual_review", 0)),
        "total_unresolved_provenance_records": len(_read_csv(metadata_dir / "UNRESOLVED_PROVENANCE.csv")),
        "total_processing_failures": int(sum(v.get("processing_failed", 0) for v in quality_counts.values())),
        "analysis_ready_raster_products": int((processed / "reference" / "analysis_grid_250m.tif").exists()) + len(_read_csv(metadata_dir / "PREPARED_RASTER_PRODUCTS.csv")),
        "analysis_ready_vector_products": int((processed / "reference" / "kerala_boundary.gpkg").exists()) + int((processed / "reference" / "administrative_boundaries.gpkg").exists()),
        "analysis_ready_tabular_products": len(_read_csv(metadata_dir / "PREPARED_RASTER_PRODUCTS.csv")),
        "temporal_product_records": len(temporal), "candidate_validation_events": len(_read_csv(metadata_dir / "EVENT_VALIDATION_CATALOGUE.csv")),
        "prepared_environmental_features": 0, "automated_tests": test_data,
        "output_storage_bytes": output_bytes, "execution_duration_seconds": run_state.get("duration_seconds"),
        "grid": grid_def, "completion_status": "partial_with_documented_scientific_gaps",
    }
    write_json(dashboard, reports_dir / "PREPROCESSING_COMPLETION_DASHBOARD.json")
    (reports_dir / "PREPROCESSING_COMPLETION_SUMMARY.md").write_text(
        "# Preprocessing completion summary\n\n"
        f"Run `{dashboard['run_id']}` inventoried {dashboard['total_raw_files_discovered']} raw files and {dashboard['total_logical_datasets']} conservative logical groups. The 250 m grid status is **{grid_def.get('grid_status','not created')}**. This run produced {dashboard['analysis_ready_raster_products']} analysis/reference raster products and {dashboard['analysis_ready_vector_products']} vector reference layers.\n\n"
        "The pipeline is marked **partial with documented scientific gaps**. No final hazard model, occurrence probability, composite risk score, or causal cascade claim was generated. See the complete report and gap analysis for limitations.\n", encoding="utf-8")
    logger.info("Reports written under %s", reports_dir)
    return dashboard


def _assessment_md(a: dict) -> str:
    pkgs = pd.DataFrame([{"package": k, "version": v} for k,v in a["package_versions"].items()])
    return ("# Repository assessment\n\n"
            f"Repository root: `{a['repository_root']}`.\n\n"
            "## Pre-existing state\n\n"
            "At task start the worktree already contained 192 tracked deletions, four modified files, and two untracked files. These were preserved. The working tree does not contain the prior `scripts/` or `src/` implementation, and `notebooks/` contains only its README.\n\n"
            "The project includes existing Kerala state/district GeoPackages, an external source register, and audit manifests. The raster manifest references outputs that were absent during preflight. Existing manifests were therefore treated as claims to verify, not as proof that products exist.\n\n"
            "## Runtime and dependencies\n\n"
            f"Python: `{a['runtime']['python'].splitlines()[0]}`; logical processors: {a['runtime']['logical_processors']}; free disk at preflight: {a['storage']['data_drive_free_gib_at_preflight']} GiB. Memory could not be reliably queried.\n\n"
            + _md_table(pkgs, limit=30)+"\n\n"
            + "## Data and execution constraints\n\n"
            + f"Raw data occupied {a['storage']['raw_size_gib']} GiB. ZIP central directories reported {a['storage']['archive_uncompressed_gib_from_central_directories']} GiB uncompressed total; no blanket extraction was performed.\n\n"
            + "The current configuration selects EPSG:32643 and was changed from 5 km to the user-selected 250 m resolution. The manuscript reports a 10 km processing buffer and expected 1192 × 2065 buffered dimensions; these are checked against the selected boundary during grid creation.\n")


def _complete_report(summary: dict, quality: dict, grid: dict,
                     run_state: dict, provenance: pd.DataFrame) -> str:
    return ("# Complete data preprocessing report\n\n"
            f"Run ID: `{run_state.get('run_id','')}`; generated `{datetime.now(timezone.utc).isoformat()}`.\n\n"
            "## Executive summary\n\n"
            f"The recursive inventory contains {summary['file_count']} files ({summary['total_size_gib']} GiB) and {summary['logical_dataset_count']} conservative logical dataset groups. Archive contents were listed and streamed for CRC/size/SHA checks without broad extraction. The only analysis grid created is 250 m in EPSG:32643.\n\n"
            "This run establishes inventory, provenance, file-level QA, reference-grid, and readiness products. It does not recreate the manuscript’s trained models, 5 km co-occurrence summaries, weighted risk outputs, or model performance.\n\n"
            "## Repository and data inventory\n\n"
            "See `00_repository_assessment.md`, `01_inventory_summary.md`, and the master metadata files under `data/metadata/`. Files without source evidence remain unresolved.\n\n"
            "## Quality, spatial framework, and time\n\n"
            f"Format audit record counts: `{json.dumps(quality)}`. Grid: {grid.get('grid_width')} × {grid.get('grid_height')} pixels, {grid.get('land_cells')} land-mask cells, status `{grid.get('grid_status')}`. The reported manuscript dimensions/count are comparison targets, not forced values.\n\n"
            "Temporal sources remain separate; filename-derived years are candidates. No shared observation interval was imposed. Native resolutions and incomplete coverage remain in per-source metadata.\n\n"
            "## Hazard readiness\n\n"
            "Flood and landslide event candidates can support a future inventory comparison, but event geometries and independence from label-construction windows require verification. Coastal flooding remains a deterministic subset in the manuscript’s operational rule, not evidence of a separate marine mechanism. Drought and wildfire files are observation/proxy candidates, not verified occurrence or absence labels. Coastal erosion atlases and shoreline extracts need geospatial and positional-accuracy review. Cyclone tracks remain optional and are not local impact inventories.\n\n"
            "## Exposure, vulnerability, and healthcare\n\n"
            "Population estimates were aggregated with a sum resampler to the 250 m grid; their source support remains approximately 3 arc-seconds. WorldCover dominant classes were mode-aggregated, with full target land-cell coverage observed for this run. Other infrastructure and socioeconomic files remain candidate indicators until definitions, temporal match, and licensing are verified. Healthcare access was not assigned a direction or substituted for the undocumented `hosp` variable.\n\n"
            "## Leakage, validation, interaction, and risk readiness\n\n"
            "The leakage matrix records the manuscript’s operational label rules . Flood slope is a direct positive-rule dependency and elevation enters hard-negative selection; predictor ablations were not run. Candidate event partitions are recorded for August 2018 flooding and the 30 July 2024 Wayanad landslide, but no model was refit. Hydrological graph products are withheld unless flow direction and linkage are validated. No event-loss catalogue supports independent expected-loss validation.\n\n"
            "## Reproducibility and limitations\n\n"
            "Use `python -m preprocessing_pipeline.cli --config config/preprocessing.yaml --stage all --manuscript <path> --reviews <path> --resume` to rerun the documented stages. Raw input checksums are recorded and rechecked. The current worktree lacks the previously tracked scripts and notebooks; no attempt was made to restore them. The 250 m grid does not increase the effective resolution of coarse climate products.\n\n"
            "See `DATASET_GAP_ANALYSIS.md`, `06_cascade_data_readiness.md`, and `07_risk_validation_readiness.md` before future modelling.\n")


def _gap_report() -> str:
    rows = [
        ("Critical scientific blocker", "Independent event inventories are incomplete or not geometrically verified for most hazards.", "Do not interpret operational proxies as confirmed occurrence or absence.", "Flood/landslide candidate sources; event files require inspection", "High"),
        ("Critical scientific blocker", "DEM attribution/vertical units are unresolved for the root elevation tiles.", "Terrain derivatives from those tiles remain withheld.", "SRTM-named reviewed mosaic is a separate candidate", "High"),
        ("Required for independent validation", "August 2018 flood and July 2024 Wayanad landslide candidate geometries overlap label construction periods.", "Any independent model evaluation requires event exclusion/refitting or different events.", "DFO/Global Flood Database; landslide inventories", "High"),
        ("Required for probability calibration", "Case-control and hard-negative sampling do not estimate population prevalence.", "Scores cannot be interpreted as occurrence probabilities.", "Sampling metadata; representative observation coverage", "High"),
        ("Required for physical cascade investigation", "Event-resolved time ordering and verified hydrological links are incomplete.", "Spatial overlap and feature association cannot establish triggering.", "HydroSHEDS/WRIS layers and event timestamps", "High"),
        ("Required for coastal hazard improvement", "No independent marine-inundation mechanism inventory was verified.", "Coastal-zone flood remains nested operational subset; compound mechanism unresolved.", "NRSC/KS-DMA event maps; verified coastal inundation data", "High"),
        ("Required for vulnerability modelling", "District/state socioeconomic indicators have incompatible years/geographic support.", "No fine-grid vulnerability/coping score is generated.", "Census and service datasets; verified methodology", "High"),
        ("Required for independent risk validation", "No compatible, independently geolocated disaster loss catalogue is verified.", "Expected annual loss and validated risk claims are withheld.", "EM-DAT candidate requires schema/licence/spatial review", "High"),
        ("Required for scale harmonisation", "The manuscript includes 5 km analysis-unit summaries, but this run is 250 m-grid only.", "Aggregate outputs at 5 km and reconcile maxima before comparing reporting units.", "Additional zonal summaries", "Medium"),
        ("Optional improvement", "Many external source URLs, versions, dates, and licences are incomplete.", "Unresolved provenance rows must be reviewed before publication/redistribution.", "Official provider catalogues; source terms", "Medium"),
    ]
    frame = pd.DataFrame(rows, columns=["gap_class", "gap", "scientific_consequence", "available_alternative", "priority"])
    return "# Dataset gap analysis\n\n" + _md_table(frame, limit=30) + "\n\nNo data were downloaded to fill these gaps.\n"


def _write_processed_readme(project_root: Path, config: dict, processed: Path, reports_dir: Path) -> None:
    path = processed / "README.md"
    if path.exists():
        # A previous README is user content; preserve it and emit a versioned guide beside it.
        path = processed / "PREPROCESSING_README.md"
    content = ("# Processed data guide\n\n"
               "The current run creates a 250 m reference grid and only those raster products whose source semantics support a defensible transformation. Source-native spatial/temporal support remains authoritative.\n\n"
               "## Core files\n\n"
               "- `reference/analysis_grid_250m.tif`: stable cell IDs over the 10 km processing buffer; `-1` outside the buffer.\n"
               "- `reference/kerala_land_mask_250m.tif`: 1 for state land pixel centers, 0 in the buffer outside the state, 255 outside the buffer.\n"
               "- `reference/grid_index_250m.parquet`: stable IDs, row/column, projected center coordinates, land membership, and estimated boundary-cell land fraction.\n"
               "- `exposure/population_count_2024_250m.tif`: WorldPop persons-per-source-cell summed to the grid; still modeled population, not observed counts.\n"
               "- `landcover/worldcover_2021_mode_250m.tif`: dominant WorldCover class where source coverage exists; 0 is NoData.\n\n"
               "## Loading examples\n\n"
               "```python\nimport rasterio\nimport pandas as pd\n\nwith rasterio.open('data/processed/reference/analysis_grid_250m.tif') as src:\n    cell_ids = src.read(1)\n    grid_crs = src.crs\n\ngrid = pd.read_parquet('data/processed/reference/grid_index_250m.parquet')\n```\n\n"
               "## Use limits\n\n"
               "Do not treat NoData as zero or as hazard absence. The grid resolution is 250 m, but input climate and population products remain at native coarser support. No hazard labels, calibrated probabilities, vulnerability/coping scores, cascade effects, or risk estimates are supplied. Coastal-flood evidence is not independent from general flood under the manuscript rule. Review `data/metadata/` and `reports/preprocessing/` before joining sources.\n\n"
               "## Reproduction\n\n"
               "Run from the repository root with `python -m preprocessing_pipeline.cli --config config/preprocessing.yaml --stage all --manuscript <path> --reviews <path> --resume`. The command supports `inventory`, `archive`, `quality`, `prepare`, `validate`, and `report` stages. Raw files are read-only.\n")
    path.write_text(content, encoding="utf-8")
