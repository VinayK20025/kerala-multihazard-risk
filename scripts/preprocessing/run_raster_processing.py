#!/usr/bin/env python3
"""Run selected, windowed raster preprocessing stages."""
from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.preprocessing.thematic_rasters import run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/kerala_config.yaml", help="Relative or absolute YAML config path")
    parser.add_argument("--products", default="dem,worldcover,population,rainfall,drought",
                        help="Comma-separated choices: dem,worldcover,population,rainfall,drought")
    parser.add_argument("--overwrite", action="store_true", help="Replace generated outputs; raw inputs are never changed")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(message)s")
    products = {item.strip().lower() for item in args.products.split(",") if item.strip()}
    valid = {"dem", "worldcover", "population", "rainfall", "drought"}
    if not products or products - valid:
        parser.error(f"Invalid product list: {sorted(products - valid)}; choices are {sorted(valid)}")
    config_path = Path(args.config)
    if not config_path.is_absolute():
        config_path = ROOT / config_path
    result = run(ROOT, config_path, products, overwrite=args.overwrite)
    print(f"Processed {len(result['datasets'])} dataset outputs")
    print(f"Manifest: {result['manifest'].relative_to(ROOT)}")
    for row in result["datasets"]:
        print(f"- {row.get('dataset')}: {row.get('status')}")


if __name__ == "__main__":
    main()
