#!/usr/bin/env python3
"""Join and clip the official HWSD v2 raster and soil attribute database."""
from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.preprocessing.soil_processing import process_soil


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/kerala_config.yaml")
    parser.add_argument("--overwrite", action="store_true", help="Replace generated soil outputs; raw files are never changed")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(message)s")
    config = Path(args.config)
    if not config.is_absolute():
        config = ROOT / config
    result = process_soil(ROOT, config, overwrite=args.overwrite)
    print(f"Soil map-unit codes: {result['kerala_map_unit_codes']}")
    print(f"Joined map-unit codes: {result['matched_map_unit_codes']}")
    print(f"Soil polygons: {result['polygon_features']}")
    print("Audit: outputs/audit/soil_processing_report.json")


if __name__ == "__main__":
    main()
