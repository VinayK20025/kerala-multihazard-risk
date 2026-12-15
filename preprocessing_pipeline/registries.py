from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path

import pandas as pd
import yaml

from .common import write_frame, write_json


HAZARD_KEYWORDS = {
    "flood": ("flood", "inund", "dfo_", "event_"),
    "landslide": ("landslide", "landslide", "slide_inventory", "landslide"),
    "coastal_flood": ("coastal_flood", "flood", "inund", "dfo_"),
    "coastal_erosion": ("shoreline", "coastal", "erosion"),
    "drought": ("drought", "spi_", "sri_", "ssmi_", "spei", "drought"),
    "wildfire": ("fire", "burn", "burned_area"),
    "cyclone_optional": ("ibtracs", "hurricane", "cyclone", "ir_tracks", "storm_track"),
}


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(s).casefold()).strip("_")


def _source_match(dataset_name: str, file_paths: list[str], sources: pd.DataFrame) -> pd.Series | None:
    text = " ".join([dataset_name, *file_paths]).casefold()
    aliases = {
        "worldpop": ["worldpop", "population_2024"], "hwsd2": ["hwsd2", "hwsd"],
        "chirps_v3": ["chirps"], "ibtracs": ["ibtracs"], "osm_kerala": ["southern-zone", ".osm.pbf"],
        "geoboundaries_adm1": ["geoboundaries_ind_adm1", "kerala_state_boundary"],
        "geoboundaries_adm2": ["geoboundaries_ind_adm2", "kerala_district_boundaries"],
        "india_drought_monitor": ["cdi_", "spi_", "sri_", "ssmi_", "idm_query"],
        "india_spei_atlas": ["droughtatlas", "india-drought-atlas"],
        "nrsc_flood": ["flood-inundation", "dfo_", "india_flood_inventory"],
        "nrsc_landslide": ["landslideatlas", "gsi_landslide"],
        "mcd64a1": ["mcd64a1"], "firms": ["modis_2024_india", "modis_2025_india"],
        "ksdma_event_maps": ["flood_2018", "flood_2019", "landslide-2018", "landslide-2019"],
        "nccr_shoreline": ["shoreline_change", "shoreline_atlas"],
    }
    for source_id, words in aliases.items():
        if any(word in text for word in words):
            matches = sources[sources["dataset_id"].astype(str) == source_id]
            if not matches.empty:
                return matches.iloc[0]
    return None


def build_provenance(project_root: Path, config: dict, inventory: pd.DataFrame,
                     registry: pd.DataFrame, metadata_dir: Path, logger) -> pd.DataFrame:
    source_path = project_root / "data" / "external_sources.csv"
    sources = pd.read_csv(source_path, dtype=str, keep_default_na=False) if source_path.exists() else pd.DataFrame()
    provenance_rows, license_rows, unresolved_rows, bib_entries = [], [], [], []
    for item in registry.to_dict("records"):
        paths = json.loads(item["file_paths"])
        src = _source_match(item["dataset_name_candidate"], paths, sources) if not sources.empty else None
        if src is None:
            record = {
                "dataset_id": item["dataset_id"], "dataset_name": item["dataset_name_candidate"],
                "file_paths": json.dumps(paths, ensure_ascii=False), "provider": "", "title": "",
                "source_url": "", "doi": "", "citation": "", "licence": "",
                "acquisition_date": "", "observation_start": "", "observation_end": "",
                "temporal_resolution": "", "native_spatial_resolution": "", "spatial_extent": "",
                "crs": "", "measurement_units": "", "scale_factor": "", "offset": "",
                "missing_value_convention": "", "data_quality_flags": "", "processing_level": "",
                "project_transformations": "", "relevant_hazards": "", "scientific_role": "",
                "known_limitations": "", "metadata_evidence": "inventory filename only",
                "verification_status": "unknown", "external_source_status": "no_match",
            }
        else:
            record = {
                "dataset_id": item["dataset_id"], "dataset_name": item["dataset_name_candidate"],
                "file_paths": json.dumps(paths, ensure_ascii=False),
                "provider": src.get("provider", ""), "title": src.get("title", ""),
                "source_url": src.get("access_url", ""), "doi": "", "citation": "",
                "licence": src.get("licence_or_access_conditions", ""),
                "acquisition_date": src.get("download_date_utc", ""),
                "observation_start": str(src.get("observation_period", "")), "observation_end": "",
                "temporal_resolution": "", "native_spatial_resolution": src.get("spatial_resolution", ""),
                "spatial_extent": "", "crs": src.get("crs", ""), "measurement_units": "",
                "scale_factor": "", "offset": "", "missing_value_convention": "",
                "data_quality_flags": "", "processing_level": "", "project_transformations": src.get("processing_notes", ""),
                "relevant_hazards": src.get("hazard_or_role", ""), "scientific_role": src.get("hazard_or_role", ""),
                "known_limitations": src.get("licence_or_access_conditions", ""),
                "metadata_evidence": str(source_path.relative_to(project_root)),
                "verification_status": "partially_verified" if any(src.get(k, "") for k in ("provider", "title", "access_url")) else "unknown",
                "external_source_status": src.get("status", ""),
            }
            if record["source_url"] and record["title"]:
                key = _norm(str(src.get("dataset_id", "dataset")))
                bib_entries.append("@misc{" + key + ",\n  title = {" + str(record["title"]).replace("{", "").replace("}", "") + "},\n  author = {" + str(record["provider"]).replace("{", "").replace("}", "") + "},\n  url = {" + record["source_url"] + "},\n  note = {Access and licensing details require product-specific verification}\n}")
        provenance_rows.append(record)
        license_rows.append({"dataset_id": item["dataset_id"], "dataset_name": item["dataset_name_candidate"],
                             "licence_or_access_conditions": record["licence"] or "unknown",
                             "redistribution_status": "requires_manual_review", "evidence": record["metadata_evidence"]})
        if record["verification_status"] != "verified":
            unresolved_rows.append({"dataset_id": item["dataset_id"], "dataset_name": item["dataset_name_candidate"],
                                    "file_paths": record["file_paths"], "unresolved_fields": "provider, product/version, dates, native resolution, units, CRS, licence as applicable",
                                    "current_evidence": record["metadata_evidence"], "status": record["verification_status"]})
    provenance = pd.DataFrame(provenance_rows)
    write_frame(provenance, metadata_dir / "DATASET_PROVENANCE.csv", metadata_dir / "DATASET_PROVENANCE.parquet")
    write_frame(pd.DataFrame(license_rows), metadata_dir / "DATASET_LICENSES.csv")
    write_frame(pd.DataFrame(unresolved_rows), metadata_dir / "UNRESOLVED_PROVENANCE.csv")
    bib = "\n\n".join(sorted(set(bib_entries))) + "\n"
    (metadata_dir / "DATASET_CITATIONS.bib").write_text(bib, encoding="utf-8")
    logger.info("Provenance registry: %d logical datasets; %d unresolved or partial", len(provenance), len(unresolved_rows))
    return provenance


def build_scientific_registries(project_root: Path, config: dict, inventory: pd.DataFrame,
                                registry: pd.DataFrame, metadata_dir: Path,
                                manuscript_path: Path | None, reviews_path: Path | None,
                                logger) -> dict:
    audit_paths = {
        "raster": metadata_dir / "RASTER_METADATA.csv",
        "vector": metadata_dir / "VECTOR_METADATA.csv",
        "tabular": metadata_dir / "TABULAR_METADATA.csv",
        "netcdf": metadata_dir / "NETCDF_METADATA.csv",
    }
    provenance_path = metadata_dir / "DATASET_PROVENANCE.csv"
    provenance = pd.read_csv(provenance_path, keep_default_na=False) if provenance_path.exists() else pd.DataFrame()
    inventory_lookup = inventory.set_index("dataset_id", drop=False)
    hazard_rows = []
    exposure_rows, vulnerability_rows, coping_rows = [], [], []
    for dataset in registry.to_dict("records"):
        dsid = dataset["dataset_id"]
        paths = json.loads(dataset["file_paths"])
        combined = (dataset["dataset_name_candidate"] + " " + " ".join(paths)).casefold()
        assigned = []
        for hazard, words in HAZARD_KEYWORDS.items():
            if any(word in combined for word in words):
                assigned.append(hazard)
                hazard_rows.append({"dataset_id": dsid, "dataset_paths": json.dumps(paths, ensure_ascii=False),
                                    "hazard_or_role": hazard, "mapping_basis": "filename_keyword_candidate",
                                    "evidence_class": "uncertain_or_unverified_observation",
                                    "observation_period": "unknown", "role_status": "requires_manual_review",
                                    "limitation": "Filename match does not establish a validated event inventory or label."})
        for role, words, collection in [
            ("population_exposure", ("population", "household", "census", "built"), exposure_rows),
            ("infrastructure_exposure", ("hospital", "clinic", "school", "road", "rail", "power", "airport", "facility"), exposure_rows),
            ("vulnerability_candidate", ("gdp", "pension", "household", "social", "forest-revenue", "finance"), vulnerability_rows),
            ("coping_capacity_candidate", ("hospital", "healthcare", "fire station", "police", "clinic", "accessibility"), coping_rows),
        ]:
            if any(word in combined for word in words):
                collection.append({"dataset_id": dsid, "dataset_paths": json.dumps(paths, ensure_ascii=False),
                                   "indicator_or_asset_candidate": dataset["dataset_name_candidate"],
                                   "role": role, "unit": "unknown", "reference_year_or_period": "unknown",
                                   "status": "requires_manual_review", "limitation": "Candidate assignment from filename only; no verified indicator definition."})
    write_frame(pd.DataFrame(hazard_rows, columns=["dataset_id", "dataset_paths", "hazard_or_role", "mapping_basis", "evidence_class", "observation_period", "role_status", "limitation"]), metadata_dir / "HAZARD_DATASET_MAPPING.csv")
    write_frame(pd.DataFrame(exposure_rows), metadata_dir / "EXPOSURE_INDICATOR_REGISTRY.csv")
    write_frame(pd.DataFrame(vulnerability_rows), metadata_dir / "VULNERABILITY_INDICATOR_REGISTRY.csv")
    write_frame(pd.DataFrame(coping_rows), metadata_dir / "COPING_CAPACITY_INDICATOR_REGISTRY.csv")

    # Temporal values inferred from a filename remain explicitly marked as inferred.
    temporal_rows = []
    for row in inventory.to_dict("records"):
        years = sorted(set(re.findall(r"(?:19|20)\d{2}", row["filename"])))
        temporal_rows.append({"file_id": row["file_id"], "dataset_id": row["dataset_id"],
                              "relative_path": row["relative_path"], "observation_start_candidate": years[0] if years else "",
                              "observation_end_candidate": years[-1] if years else "",
                              "date_evidence": "filename_inferred" if years else "unknown",
                              "native_temporal_resolution": "unknown", "time_zone": "unknown",
                              "temporal_status": "requires_manual_review" if years else "unknown"})
    netcdf_path = metadata_dir / "NETCDF_METADATA.csv"
    if netcdf_path.exists():
        nc = pd.read_csv(netcdf_path, keep_default_na=False)
        for _, row in nc.iterrows():
            matching = next((x for x in temporal_rows if x["relative_path"] == row["relative_path"]), None)
            if matching and row.get("time_start"):
                matching["observation_start_candidate"] = row["time_start"]
                matching["observation_end_candidate"] = row["time_end"]
                matching["date_evidence"] = "netcdf_coordinate_metadata"
                matching["temporal_status"] = row.get("read_status", "requires_manual_review")
    temporal = pd.DataFrame(temporal_rows)
    write_frame(temporal, metadata_dir / "TEMPORAL_COVERAGE_MATRIX.csv")
    write_frame(temporal[["dataset_id", "relative_path", "observation_start_candidate", "observation_end_candidate", "temporal_status"]],
                metadata_dir / "OBSERVATION_PERIODS.csv")
    eligible = []
    for hazard in config["hazards"]["core"]:
        for row in temporal_rows:
            eligible.append({"hazard": hazard, "file_id": row["file_id"], "dataset_id": row["dataset_id"],
                             "relative_path": row["relative_path"], "temporal_eligibility": "unknown",
                             "eligibility_reason": "Temporal overlap and pre-event availability have not been established."})
    write_frame(pd.DataFrame(eligible), metadata_dir / "PREDICTOR_TEMPORAL_ELIGIBILITY.csv",
                metadata_dir / "PREDICTOR_TEMPORAL_ELIGIBILITY.parquet")

    label_rules = {
        "flood": [
            ("Sentinel-1 VV change", "positive_rule", "direct_label_dependency", "Sentinel-1 event-window VV drop threshold"),
            ("slope", "positive_rule", "direct_label_dependency", "Positive rule requires slope < 8 degrees"),
            ("Global Flood Database detection", "positive_rule", "direct_label_dependency", "Independent source contributes a positive label"),
            ("JRC water seasonality", "positive_rule", "direct_label_dependency", "Seasonality threshold >= 2"),
            ("permanent water mask", "eligibility_mask", "direct_label_dependency", "Persistent-water exclusion"),
            ("elevation", "negative_sampling_rule", "direct_label_dependency", "Hard negatives require elevation < 300 m; elevation is a direct negative-sampling dependency"),
            ("distance to positive pixels", "negative_sampling_rule", "direct_label_dependency", "Hard negatives are sampled within 8 km of positives"),
            ("distance to river", "manuscript_predictor_exclusion", "requires_review", "Excluded in manuscript guard; direct label-rule linkage is not established by the text"),
        ],
        "landslide": [
            ("NDVI change", "positive_rule", "direct_label_dependency", "Post-event NDVI decrease threshold"),
            ("slope", "positive_and_negative_rule", "direct_label_dependency", "Positive rule >12 degrees; negative rule >6 degrees"),
            ("built-up land cover", "positive_rule", "direct_label_dependency", "Built-up pixels excluded"),
            ("distance to positive pixels", "negative_sampling_rule", "direct_label_dependency", "Hard negatives sampled within 5 km of positives"),
        ],
        "coastal_flood": [
            ("flood label", "inherited_positive_rule", "direct_label_dependency", "Deterministic subset of flood-positive cells"),
            ("distance to coast", "positive_and_negative_rule", "direct_label_dependency", "Positive domain within 20 km of coast"),
            ("elevation", "positive_and_negative_rule", "direct_label_dependency", "Positive threshold <15 m; negative domain <37.5 m"),
            ("distance to river", "manuscript_predictor_exclusion", "requires_review", "Listed in manuscript predictor guard; independent label-rule pathway requires confirmation"),
        ],
        "coastal_erosion": [
            ("Sentinel-2 NDWI / shoreline change", "positive_rule", "direct_label_dependency", "Net shoreline loss threshold from high-resolution observations"),
            ("distance to coast", "eligibility_mask", "direct_label_dependency", "Label limited to 4 km coastal band"),
            ("eroded and accreted area fractions", "positive_and_negative_rule", "direct_label_dependency", "Positive/negative class thresholds use area fractions"),
        ],
        "drought": [
            ("MODIS NDVI / vegetation condition index", "positive_and_negative_rule", "direct_label_dependency", "VCI threshold in 2016; negative rule also uses 2012 VCI"),
            ("NDWI and NDBI", "manuscript_predictor_exclusion", "requires_review", "Listed in manuscript leakage guard; rule dependency is indirect or not explicit"),
        ],
        "wildfire": [
            ("VIIRS active-fire observation", "positive_rule", "direct_label_dependency", "Positive within 500 m of qualifying VNP14A1 FireMask >=7 observations"),
            ("burnable land-cover class", "negative_sampling_rule", "direct_label_dependency", "Hard negatives restricted to selected burnable classes"),
            ("absence of qualifying VIIRS observation", "negative_sampling_rule", "direct_label_dependency", "No detection is not independently verified absence"),
        ],
    }
    leakage_rows = []
    excluded = {}
    for hazard in config["hazards"]["core"]:
        rules = label_rules.get(hazard, [])
        for variable, usage, relation, evidence in rules:
            leakage_rows.append({"hazard": hazard, "predictor_or_source": variable, "label_or_sampling_role": usage,
                                 "dependency_type": relation, "evidence": evidence,
                                 "source_document": "manuscript methods pp. 20-23",
                                 "baseline_eligibility": "exclude_from_safe_baseline" if relation == "direct_label_dependency" else "requires_review",
                                 "indirect_redundancy_status": "not_assessed_no_validated_predictor_stack"})
        direct = [r[0] for r in rules if r[2] == "direct_label_dependency"]
        excluded[hazard] = sorted(direct)
    write_frame(pd.DataFrame(leakage_rows), metadata_dir / "LABEL_LEAKAGE_MATRIX.csv")
    write_frame(pd.DataFrame([{"hazard": r["hazard"], "predictor_or_dependency": r["predictor_or_source"],
                               "eligibility": r["baseline_eligibility"], "reason": r["evidence"]}
                              for r in leakage_rows]), metadata_dir / "HAZARD_PREDICTOR_ELIGIBILITY.csv")
    guards = {
        "all_eligible_predictors": {"exclusions": {h: [] for h in config["hazards"]["core"]}, "status": "configuration_only_no_models_run"},
        "positive_label_exclusions": {"exclusions": excluded, "status": "direct dependencies from manuscript rules; model comparison deferred"},
        "positive_and_negative_rule_exclusions": {"exclusions": excluded, "status": "includes documented hard-negative dependencies; refine with implementation lineage"},
        "redundant_proxy_group_exclusions": {"groups": "not defined until predictor stack and correlations are verified", "status": "deferred"},
        "temporally_eligible_only": {"eligibility_source": "PREDICTOR_TEMPORAL_ELIGIBILITY.parquet", "status": "unknown until temporal windows are resolved"},
        "dependency_flags": {"flood_slope": "direct positive-rule dependency; exclude in safe baseline",
                           "flood_elevation": "hard-negative sampling dependency; exclude in positive-and-negative safe baseline",
                           "distance_to_river": "manuscript exclusion recorded; rule pathway needs clarification"},
    }
    (metadata_dir / "LEAKAGE_GUARD_CONFIGURATIONS.yaml").write_text(yaml.safe_dump(guards, sort_keys=False, allow_unicode=True), encoding="utf-8")

    event_rows = [
        {"event_id": "candidate_kerala_flood_2018_08", "hazard": "flood", "event_start": "2018-08",
         "event_end": "2018-08", "event_location": "Kerala, India", "evidence_class": "candidate_external_inventory",
         "source_reference": "candidate external event inventory", "geometry_path": "",
         "event_independence_status": "overlaps_label_construction_period; hold out before any refit",
         "verification_status": "requires_manual_review"},
        {"event_id": "candidate_wayanad_landslide_2024_07_30", "hazard": "landslide", "event_start": "2024-07-30",
         "event_end": "2024-07-30", "event_location": "Mundakkai-Chooralmala, Wayanad, Kerala",
         "evidence_class": "candidate_external_inventory", "source_reference": "candidate external event inventory",
         "geometry_path": "", "event_independence_status": "overlaps_label_construction_period; hold out before any refit",
         "verification_status": "requires_manual_review"},
    ]
    event_frame = pd.DataFrame(event_rows)
    write_frame(event_frame, metadata_dir / "EVENT_VALIDATION_CATALOGUE.csv")
    write_frame(event_frame, project_root / config["paths"]["processed"] / "validation" / "event_partitions.csv",
                project_root / config["paths"]["processed"] / "validation" / "event_partitions.parquet")
    write_frame(event_frame, metadata_dir / "MASTER_HAZARD_EVENT_CATALOGUE.parquet")

    input_docs = []
    for label, p in (("manuscript", manuscript_path), ("supplemental_source", reviews_path)):
        if p and p.exists():
            input_docs.append({"document_role": label, "filename": p.name,
                               "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                               "source_handling": "read-only source evidence; source content does not change the configured processing scope"})
    write_frame(pd.DataFrame(input_docs, columns=["document_role", "filename", "sha256", "source_handling"]), metadata_dir / "RESEARCH_DOCUMENT_INPUTS.csv")

    _build_feature_dictionary(project_root, config, metadata_dir)
    _build_impact_registry(inventory, registry, metadata_dir, project_root, config)
    logger.info("Built hazard, temporal, leakage, and exposure registries")
    return {"hazard_dataset_mappings": len(hazard_rows),
            "label_dependency_rows": len(leakage_rows), "candidate_events": len(event_rows)}


def _build_feature_dictionary(project_root: Path, config: dict, metadata_dir: Path) -> None:
    feature_rows = []
    for filename, family in (("RASTER_METADATA.csv", "raster"), ("VECTOR_METADATA.csv", "vector"),
                             ("TABULAR_METADATA.csv", "tabular"), ("NETCDF_METADATA.csv", "netcdf")):
        path = metadata_dir / filename
        if not path.exists():
            continue
        frame = pd.read_csv(path, keep_default_na=False)
        for _, row in frame.iterrows():
            rel = str(row.get("relative_path", ""))
            feature_name = str(row.get("band_description") or row.get("layer") or Path(rel).stem)
            feature_rows.append({"feature_id": "feat_" + hashlib.sha256((rel + "|" + feature_name).encode()).hexdigest()[:16],
                                 "source_path": rel, "source_family": family, "feature_name": feature_name,
                                 "native_resolution": str(row.get("pixel_size_x", row.get("geometry_type", "unknown"))),
                                 "crs": str(row.get("crs", "")), "units": str(row.get("units", "unknown")),
                                 "temporal_support": "unknown", "transformation": "none",
                                 "scientific_interpretation_status": "requires_manual_review",
                                 "analysis_grid_resolution_m": config["spatial"]["resolution_m"]})
    feature_frame = pd.DataFrame(feature_rows)
    write_frame(feature_frame, metadata_dir / "DATA_DICTIONARY.csv", metadata_dir / "FEATURE_REGISTRY.parquet")


def _build_impact_registry(inventory: pd.DataFrame, registry: pd.DataFrame, metadata_dir: Path,
                           project_root: Path, config: dict) -> None:
    impacts = []
    for row in registry.to_dict("records"):
        text = (row["dataset_name_candidate"] + " " + row["file_paths"]).casefold()
        if any(word in text for word in ("emdat", "damage", "loss", "impact", "casualt")):
            impacts.append({"dataset_id": row["dataset_id"], "source_files": row["file_paths"],
                            "impact_variable": "unknown", "geographic_detail": "unknown",
                            "observation_period": "unknown", "validation_status": "requires_manual_review",
                            "notes": "Candidate impact source by filename only; no loss variable is asserted."})
    impact_frame = pd.DataFrame(impacts, columns=["dataset_id", "source_files", "impact_variable", "geographic_detail", "observation_period", "validation_status", "notes"])
    write_frame(impact_frame, metadata_dir / "DISASTER_IMPACT_DATA_REGISTRY.csv")
    processed = project_root / config["paths"]["processed"] / "impacts"
    processed.mkdir(parents=True, exist_ok=True)
    write_frame(pd.DataFrame(columns=["event_id", "impact_type", "value", "unit", "geography_id", "observation_date", "source_dataset_id", "verification_status"]),
                processed / "disaster_impact_catalogue.parquet")
