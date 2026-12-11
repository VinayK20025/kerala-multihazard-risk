#!/usr/bin/env python3
"""Extract OSM roads, buildings and mapped infrastructure for Kerala."""
from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.preprocessing.osm_processing import process_osm


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/kerala_config.yaml")
    parser.add_argument("--overwrite", action="store_true", help="Replace generated OSM outputs; raw PBF is never changed")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(message)s")
    config = Path(args.config)
    if not config.is_absolute():
        config = ROOT / config
    result = process_osm(ROOT, config, overwrite=args.overwrite)
    print(f"OSM roads: {result['roads']['features']}")
    print(f"OSM buildings: {result['building_footprints']['features']}")
    print(f"OSM infrastructure feature counts: {result['infrastructure_feature_counts']}")
    print(f"Audit: outputs/audit/osm_processing_report.json")


if __name__ == "__main__":
    main()
