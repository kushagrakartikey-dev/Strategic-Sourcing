#!/usr/bin/env python3
"""One-command build: regenerate synthetic data, run the full pipeline, and
produce the HTML executive report and the Excel workbook.

ALL DATA IS SYNTHETIC — see src/sourcing/data_generator.py.

Usage:
    python run_demo.py                 # reuse previously generated data if present
    python run_demo.py --regenerate    # regenerate synthetic data from scratch
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from src.shared.config import PROJECT_ROOT
from src.shared.logging_setup import get_logger
from src.sourcing.excel_report import build_workbook
from src.sourcing.html_report import write_report
from src.sourcing.pipeline import run_pipeline
from src.sourcing.static_dashboard import write_dashboard

logger = get_logger("run_demo")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--regenerate", action="store_true", help="Regenerate synthetic data from scratch")
    args = parser.parse_args()

    t0 = time.time()
    logger.info("=== Strategic Sourcing Intelligence Engine — full build ===")

    results = run_pipeline(regenerate=args.regenerate)

    html_path = write_report(results, PROJECT_ROOT / "outputs" / "html" / "executive_report.html")
    logger.info("HTML report: %s", html_path)

    excel_path = build_workbook(results, PROJECT_ROOT / "outputs" / "excel" / "sourcing_intelligence.xlsx")
    logger.info("Excel workbook: %s", excel_path)

    dashboard_path = write_dashboard(results, PROJECT_ROOT / "docs" / "index.html")
    logger.info("Static dashboard (GitHub Pages source): %s", dashboard_path)

    summary = results["register"].summary()
    elapsed = time.time() - t0

    print()
    print("=" * 70)
    print(f"  Validation status : {summary['status']}")
    print(f"  Errors            : {summary['n_errors']}")
    print(f"  Warnings          : {summary['n_warnings']}")
    print(f"  Elapsed           : {elapsed:.1f}s")
    print(f"  Validation report : outputs/reports/validation_report.json")
    print(f"  HTML report       : {html_path.relative_to(PROJECT_ROOT)}")
    print(f"  Excel workbook    : {excel_path.relative_to(PROJECT_ROOT)}")
    print(f"  Static dashboard  : {dashboard_path.relative_to(PROJECT_ROOT)}")
    print("=" * 70)

    if summary["n_errors"] > 0:
        print("\nBUILD FAILED — validation gates did not pass. See details above / validation_report.json.")
        return 1

    print("\nBUILD SUCCEEDED — 0 failed gates.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
