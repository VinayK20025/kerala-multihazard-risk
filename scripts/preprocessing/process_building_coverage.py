#!/usr/bin/env python3
"""Create a 1-km mapped building-footprint coverage raster from OSM polygons."""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.preprocessing.osm_processing import process_building_coverage


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/kerala_config.yaml")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    config = Path(args.config)
    if not config.is_absolute():
        config = ROOT / config
    result = process_building_coverage(ROOT, config, overwrite=args.overwrite)
    print(f"Building features: {result['building_features']}; valid grid cells: {result['valid_grid_cells']}")
    print(f"Output: {result['output']}")


if __name__ == "__main__":
    main()
