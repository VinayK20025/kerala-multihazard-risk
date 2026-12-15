from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import rasterio
import yaml

from .archives import inspect_archives
from .common import configure_logging, read_json, stage_marker, write_frame, write_json
from .inventory import scan_raw, sha256_file
from .products import prepare_verified_raster_candidates
from .quality import audit_files
from .registries import build_provenance, build_scientific_registries
from .reports import build_reports, update_dispositions
from .spatial import create_reference_and_grid


ALL_STAGES = ["inventory", "archive", "quality", "grid", "products", "registries", "validate", "report"]
DEPENDENCIES = {
    "inventory": ["inventory"],
    "archive": ["inventory", "archive"],
    "quality": ["inventory", "archive", "quality"],
    "prepare": ["inventory", "archive", "quality", "grid", "products", "registries"],
    "validate": ALL_STAGES[:-1],
    "report": ALL_STAGES,
    "all": ALL_STAGES,
}


def load_config(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
    if not isinstance(config, dict):
        raise ValueError(f"Configuration must be a YAML mapping: {path}")
    if config.get("spatial", {}).get("resolution_m") != 250:
        raise ValueError("The user-selected project analysis grid must be 250 m.")
    return config


def _validate(project_root: Path, config: dict, metadata_dir: Path, logger) -> pd.DataFrame:
    results = []
    inventory_path = metadata_dir / "MASTER_FILE_INVENTORY.csv"
    inventory = pd.read_csv(inventory_path, keep_default_na=False)
    raw_root = project_root / config["paths"]["raw"]
    matched = changed = missing = unreadable = 0
    for i, row in enumerate(inventory.to_dict("records"), start=1):
        path = raw_root / Path(row["relative_path"])
        if not path.exists():
            missing += 1
            continue
        try:
            actual = sha256_file(path)
            if actual == row["sha256"]:
                matched += 1
            else:
                changed += 1
        except OSError:
            unreadable += 1
        if i % 100 == 0:
            logger.info("Verified raw checksums %d/%d", i, len(inventory))
    results.append({"check": "raw_inputs_unchanged_sha256", "status": "passed" if missing == changed == unreadable == 0 and matched == len(inventory) else "failed",
                    "observed": matched, "expected": len(inventory), "details": json.dumps({"missing": missing, "changed": changed, "unreadable": unreadable})})

    grid_path = project_root / config["paths"]["processed"] / "reference" / "analysis_grid_250m.tif"
    mask_path = project_root / config["paths"]["processed"] / "reference" / "kerala_land_mask_250m.tif"
    if grid_path.exists() and mask_path.exists():
        with rasterio.open(grid_path) as grid, rasterio.open(mask_path) as mask:
            checks = {
                "grid_resolution_250m": grid.res == (250.0, 250.0),
                "grid_crs_epsg32643": grid.crs.to_epsg() == 32643,
                "grid_and_mask_shape_match": (grid.width, grid.height) == (mask.width, mask.height),
                "grid_and_mask_transform_match": grid.transform == mask.transform,
            }
            for name, passed in checks.items():
                results.append({"check": name, "status": "passed" if passed else "failed", "observed": str(passed),
                                "expected": "true", "details": f"shape={grid.width}x{grid.height}; crs={grid.crs}; resolution={grid.res}"})
            definition = json.loads((grid_path.parent / "grid_definition_250m.json").read_text(encoding="utf-8"))
            for key, name in (("expected_width_match", "manuscript_expected_width"),
                              ("expected_height_match", "manuscript_expected_height"),
                              ("expected_land_cell_count_match", "manuscript_expected_land_cell_count")):
                passed = bool(definition.get("grid_checks", {}).get(key))
                results.append({"check": name, "status": "passed" if passed else "warning", "observed": str(definition.get(key.replace("_match", ""), "see grid definition")),
                                "expected": "match manuscript report if boundary and snapping coincide", "details": json.dumps(definition.get("grid_checks", {}))})
    else:
        results.append({"check": "250m_reference_grid_exists", "status": "failed", "observed": "missing", "expected": "grid and land mask", "details": "Grid preparation stage did not produce both required rasters."})

    product_manifest = metadata_dir / "PREPARED_RASTER_PRODUCTS.csv"
    if product_manifest.exists():
        products = pd.read_csv(product_manifest, keep_default_na=False)
        for row in products.to_dict("records"):
            output = project_root / row["output_path"]
            exists = output.exists()
            status = "passed" if exists and row.get("status") == "processed_successfully" else "warning"
            results.append({"check": f"processed_product_exists:{row.get('dataset_id')}", "status": status,
                            "observed": str(exists), "expected": "true when marked processed_successfully",
                            "details": row.get("scientific_limit", "")})
    frame = pd.DataFrame(results)
    write_frame(frame, metadata_dir / "VALIDATION_RESULTS.csv")
    summary = {"generated_utc": datetime.now(timezone.utc).isoformat(), "check_count": len(frame),
               "passed": int((frame["status"] == "passed").sum()), "warnings": int((frame["status"] == "warning").sum()),
               "failed": int((frame["status"] == "failed").sum()), "status": "passed" if not (frame["status"] == "failed").any() else "failed"}
    write_json(summary, metadata_dir / "VALIDATION_SUMMARY.json")
    report_path = project_root / config["paths"]["reports"] / "VALIDATION_SUMMARY.md"
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text("# Pipeline validation summary\n\n" +
                           f"Checks: {summary['check_count']}; passed: {summary['passed']}; warnings: {summary['warnings']}; failed: {summary['failed']}.\n\n"+
                           "See `data/metadata/VALIDATION_RESULTS.csv`. Grid dimension differences are warnings when the validated boundary/snap yields a different extent than the manuscript-reported dimensions.\n", encoding="utf-8")
    return frame


def run_pipeline(project_root: Path, config_path: Path, stage: str, resume: bool = False,
                 dry_run: bool = False, manuscript: Path | None = None,
                 reviews: Path | None = None, active_hazards: list[str] | None = None) -> dict:
    project_root = project_root.resolve()
    config_path = config_path.resolve()
    if stage == "phase_ii":
        from .phase_ii import run_phase_ii
        return run_phase_ii(project_root, config_path, resume=resume, dry_run=dry_run,
                            active_hazards=active_hazards)
    config = load_config(config_path)
    if active_hazards:
        invalid = sorted(set(active_hazards) - set(config["hazards"]["core"]) - set(config["hazards"]["optional"]))
        if invalid:
            raise ValueError(f"Unknown hazard filter(s): {invalid}")
        config["hazards"]["core"] = [h for h in config["hazards"]["core"] if h in active_hazards]
        config["hazards"]["optional"] = [h for h in config["hazards"]["optional"] if h in active_hazards]
    config_bytes = config_path.read_bytes()
    config_hash = hashlib.sha256(config_bytes + json.dumps(active_hazards or [], sort_keys=True).encode()).hexdigest()
    sequence = DEPENDENCIES[stage]
    marker = stage_marker(project_root / config["paths"]["metadata"])
    current = read_json(marker, default=None)
    prior_duration = current.get("duration_seconds") if current else None
    if resume and current and current.get("config_sha256") == config_hash:
        state = current
        run_id = state["run_id"]
    elif current and current.get("status") == "running":
        raise RuntimeError("An unfinished preprocessing run exists; use --resume with the same config or inspect PREPROCESSING_RUN.json.")
    elif current and not resume:
        raise RuntimeError("A prior preprocessing run owns the output paths. Use --resume to continue it; do not overwrite generated outputs implicitly.")
    else:
        run_id = datetime.now(timezone.utc).strftime("kerala-prep-%Y%m%dT%H%M%SZ")
        state = {"run_id": run_id, "config_path": config_path.relative_to(project_root).as_posix(),
                 "config_sha256": config_hash, "started_utc": datetime.now(timezone.utc).isoformat(),
                 "status": "running", "stages": {}, "source_documents": {}, "duration_seconds": None}
    metadata_dir = project_root / config["paths"]["metadata"]
    log_path = project_root / config["paths"]["log"]
    if manuscript:
        if not manuscript.exists():
            raise FileNotFoundError(f"Manuscript file not found: {manuscript}")
        state["source_documents"]["manuscript"] = manuscript.name
    if reviews:
        if not reviews.exists():
            raise FileNotFoundError(f"Optional source document not found: {reviews}")
        state["source_documents"]["supplemental_source"] = reviews.name
    if dry_run:
        return {"run_id": run_id, "dry_run": True, "stages": sequence,
                "raw_root": str(project_root / config["paths"]["raw"]),
                "grid": config["spatial"], "active_hazards": config["hazards"],
                "outputs": {k: str(project_root / v) for k,v in config["paths"].items()}}

    metadata_dir.mkdir(parents=True, exist_ok=True)
    logger = configure_logging(log_path)
    logger.info("Starting %s; stages=%s; resume=%s", run_id, sequence, resume)
    t0 = time.monotonic()
    write_json(state, marker)
    for stage_name in sequence:
        if resume and state.get("stages", {}).get(stage_name, {}).get("status") == "completed":
            logger.info("Resume: stage %s already completed; skipping", stage_name)
            continue
        logger.info("Stage start: %s", stage_name)
        stage_started = time.monotonic()
        state.setdefault("stages", {})[stage_name] = {"status": "running", "started_utc": datetime.now(timezone.utc).isoformat()}
        write_json(state, marker)
        try:
            if stage_name == "inventory":
                inventory, registry = scan_raw(project_root / config["paths"]["raw"], metadata_dir, logger)
                provenance = build_provenance(project_root, config, inventory, registry, metadata_dir, logger)
                result = {"file_count": len(inventory), "logical_dataset_count": len(registry), "provenance_rows": len(provenance)}
            elif stage_name == "archive":
                inventory = pd.read_csv(metadata_dir / "MASTER_FILE_INVENTORY.csv", keep_default_na=False)
                summaries = inspect_archives(project_root / config["paths"]["raw"], metadata_dir, inventory, logger)
                result = {"archive_count": len(summaries), "verified": int((summaries["archive_status"] == "verified").sum()) if not summaries.empty else 0}
            elif stage_name == "quality":
                inventory = pd.read_csv(metadata_dir / "MASTER_FILE_INVENTORY.csv", keep_default_na=False)
                tables = audit_files(project_root / config["paths"]["raw"], inventory, metadata_dir, logger)
                result = {"format_families": len(tables), "summary": tables["summary"].to_dict("records")}
            elif stage_name == "grid":
                result = create_reference_and_grid(project_root, config, logger)
            elif stage_name == "products":
                inventory = pd.read_csv(metadata_dir / "MASTER_FILE_INVENTORY.csv", keep_default_na=False)
                result = prepare_verified_raster_candidates(project_root, config, inventory, logger)
            elif stage_name == "registries":
                inventory = pd.read_csv(metadata_dir / "MASTER_FILE_INVENTORY.csv", keep_default_na=False)
                registry = pd.read_csv(metadata_dir / "LOGICAL_DATASET_REGISTRY.csv", keep_default_na=False)
                result = build_scientific_registries(project_root, config, inventory, registry, metadata_dir,
                                                     manuscript, reviews, logger)
            elif stage_name == "validate":
                result = _validate(project_root, config, metadata_dir, logger).to_dict("records")
            elif stage_name == "report":
                update_dispositions(metadata_dir)
                result = build_reports(project_root, config, state, logger)
            else:
                raise ValueError(f"Unknown pipeline stage: {stage_name}")
            state["stages"][stage_name] = {"status": "completed", "started_utc": state["stages"][stage_name]["started_utc"],
                                            "completed_utc": datetime.now(timezone.utc).isoformat(),
                                            "duration_seconds": round(time.monotonic() - stage_started, 3), "result": result}
            write_json(state, marker)
            logger.info("Stage complete: %s (%.1fs)", stage_name, time.monotonic() - stage_started)
        except Exception as exc:
            state["stages"][stage_name] = {"status": "failed", "error": f"{type(exc).__name__}: {exc}",
                                            "failed_utc": datetime.now(timezone.utc).isoformat(),
                                            "duration_seconds": round(time.monotonic() - stage_started, 3)}
            state["status"] = "failed"
            state["duration_seconds"] = round(time.monotonic() - t0, 3)
            write_json(state, marker)
            logger.exception("Stage failed: %s", stage_name)
            raise
    state["status"] = "completed" if all(state.get("stages", {}).get(s, {}).get("status") == "completed" for s in sequence) else "partial"
    state["completed_utc"] = datetime.now(timezone.utc).isoformat()
    elapsed = time.monotonic() - t0
    state["duration_seconds"] = round((float(prior_duration or 0) + elapsed) if resume else elapsed, 3)
    write_json(state, marker)
    # Refresh the final report after duration/status have been recorded.
    if "report" in sequence:
        state["stages"]["report"]["result"] = build_reports(project_root, config, state, logger)
        write_json(state, marker)
    return state
