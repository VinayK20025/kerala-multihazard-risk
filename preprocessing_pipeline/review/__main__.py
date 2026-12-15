"""Run from the Kerala project root after the feature-study release."""

import argparse
import hashlib
import platform
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from ..research.core import G, check_raw, now
from ..research.release import verify_release
from . import (
    checks,
    comparisons,
    diagnostics,
    figures,
    legacy,
    maps,
    replay,
    report,
    sensitivity,
)
from .base import CONFIG, OUT, PRIOR, REPORT, M, load, pd, read, require, save, sha

MANIFEST = REPORT / "MANIFEST.csv"
RUN = REPORT / "RUN.json"


def sources():
    package = Path("preprocessing_pipeline/review")
    files = [
        *package.glob("*.py"),
        *Path("tests/reviewer").glob("*.py"),
        CONFIG,
        Path("config/phase_iii_preprocessing.yaml"),
        M / "MASTER_RESEARCH_OUTPUT_MANIFEST.csv",
        M / "CODE_CHECKSUMS.json",
        M.parent / "RESEARCH_DOCUMENT_INPUTS.csv",
        PRIOR / "RELEASE.json",
    ]
    return {f.as_posix(): sha(f) for f in sorted(files)}


def outputs():
    return sorted(
        f for p in (OUT, REPORT) for f in p.rglob("*") if f.is_file() and f != MANIFEST
    )


def verify(g):
    rows = pd.read_csv(MANIFEST)
    files = outputs()
    require(
        set(rows.path) == {f.as_posix() for f in files} and len(rows) == len(files),
        "Untracked reviewer products",
    )
    for row in rows.itertuples():
        require(
            Path(row.path).stat().st_size == row.bytes and sha(row.path) == row.sha256,
            row.path,
        )
    state = load(RUN)
    require(sources() == state["source_hashes"], "Review inputs or code changed")
    require(
        state["test_result"].find("passed") != -1 and state["test_exit"] == 0,
        "Missing passing tests",
    )
    checks.run(g)
    print(
        f"Passed local evidence verification for {len(files)} artifacts.",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--documents", type=Path, default=Path.home() / "Downloads")
    parser.add_argument(
        "--bundle",
        type=Path,
        help="Optional audited row-level inputs, see reports/code_review/METHODS.md",
    )
    args = parser.parse_args()
    require(__debug__, "The underlying study checks require assertions enabled")
    require(
        (REPORT / "METHODS.md").exists(),
        "Missing study documentation. Run from the project root.",
    )
    print("Checking the underlying study ledger", flush=True)
    verify_release()
    g = read(G)
    if args.verify_only:
        verify(g)
        return
    start = now()
    inputs = sources()
    print("Rechecking raw inputs and running tests", flush=True)
    raw_count = check_raw()
    tests = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "tests/preprocessing_pipeline",
            "tests/phase_iii",
            "tests/reviewer",
        ],
        text=True,
        capture_output=True,
        check=False,
    )
    require(tests.returncode == 0, tests.stdout + tests.stderr)
    save(REPORT / "TESTS.txt", tests.stdout + tests.stderr)
    legacy.run(args.documents)
    gates = replay.run(g, args.bundle)
    maps.extract(g)
    comparisons.run(g)
    sensitivity.run(g)
    diagnostics.run(g)
    figures.run(g)
    report.report()
    require(sources() == inputs, "Study or reviewer code changed during execution")
    base = (
        subprocess.run(
            ["git", "rev-parse", "HEAD"], text=True, capture_output=True, check=False
        ).stdout.strip()
        if Path(".git").exists()
        else None
    )
    state = {
        "started": start,
        "completed_analyses": now(),
        "source_hashes": inputs,
        "snapshot": hashlib.sha256(str(sorted(inputs.items())).encode()).hexdigest(),
        "study_run": load(PRIOR / "RELEASE.json")["run"],
        "git_base_only": base,
        "code_version": "Source file hashes identify the working tree. Git base alone excludes local changes.",
        "platform": platform.platform(),
        "python": platform.python_version(),
        "packages": {
            p: version(p)
            for p in (
                "numpy",
                "pandas",
                "pyarrow",
                "pyproj",
                "PyMuPDF",
                "shapely",
                "scikit-learn",
                "matplotlib",
                "rasterio",
                "scipy",
                "threadpoolctl",
            )
        },
        "raw_verified": raw_count,
        "tests": "python -m pytest -q tests/preprocessing_pipeline tests/phase_iii tests/reviewer",
        "test_exit": tests.returncode,
        "test_result": tests.stdout.strip().splitlines()[-1],
        "conditional_evidence": gates,
    }
    try:
        state["packages"]["xgboost"] = version("xgboost")
    except PackageNotFoundError:
        state["packages"]["xgboost"] = None
    save(RUN, state)
    entries = pd.DataFrame(
        [
            {
                "path": f.as_posix(),
                "bytes": f.stat().st_size,
                "sha256": sha(f),
                "snapshot": state["snapshot"],
            }
            for f in outputs()
        ]
    )
    save(MANIFEST, entries)
    verify(g)


if __name__ == "__main__":
    main()
