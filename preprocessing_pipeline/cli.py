from __future__ import annotations

import argparse
import json
from pathlib import Path

from .pipeline import run_pipeline


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Audit and prepare Kerala multi-hazard datasets with raw data preserved.")
    parser.add_argument("--config", default="config/preprocessing.yaml", help="YAML configuration path, relative to project root")
    parser.add_argument("--stage", default="all", help="Preprocessing stage, all, or research for the feature study")
    parser.add_argument("--project-root", default=".", help="Project root")
    parser.add_argument("--manuscript", default=None, help="Read-only manuscript PDF used as research evidence")
    parser.add_argument("--reviews", default=None, help="Optional private source document, recorded by filename and checksum only")
    parser.add_argument("--hazard", action="append", default=[], help="Optional hazard filter for future stage-specific implementations")
    parser.add_argument("--dry-run", action="store_true", help="Show the stage plan without writing outputs")
    parser.add_argument("--resume", action="store_true", help="Resume the same run using its run marker and stage completion records")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    root = Path(args.project_root).resolve()
    config_path = Path(args.config)
    if not config_path.is_absolute():
        config_path = root / config_path
    import yaml
    if yaml.safe_load(config_path.read_text(encoding="utf-8")).get("workflow") == "feature_study":
        from .research.study import run
        result = run(root, config_path, args.stage, args.resume, args.dry_run)
    elif args.stage in {"inventory", "archive", "quality", "prepare", "validate", "report", "all", "phase_ii"}:
        result = run_pipeline(root, config_path, args.stage, args.resume, args.dry_run,
                          Path(args.manuscript).resolve() if args.manuscript else None,
                          Path(args.reviews).resolve() if args.reviews else None,
                          args.hazard or None)
    else:
        _parser().error("This stage needs config/phase_iii_preprocessing.yaml")
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
