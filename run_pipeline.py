"""End-to-end medallion pipeline: Bronze -> Silver -> Gold -> Data Quality.

This is the single entry point to run the whole workflow.

Usage
-----
    python run_pipeline.py                     # full run (calls the API)
    python run_pipeline.py --no-fetch          # reuse latest Bronze (offline)
    python run_pipeline.py --simulate-dq-failure   # inject bad rows to show
                                                   # the DQ checks firing
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Make the src/ modules importable regardless of the working directory.
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

import config           # noqa: E402  (root-level config)
import ingest           # noqa: E402
import transform        # noqa: E402
import aggregate        # noqa: E402
import quality          # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="Lorient weather medallion pipeline")
    parser.add_argument("--no-fetch", action="store_true",
                        help="reuse the latest Bronze file instead of calling the API")
    parser.add_argument("--simulate-dq-failure", action="store_true",
                        help="inject deliberately bad rows to demonstrate the DQ checks")
    args = parser.parse_args()

    # --- Bronze ---
    if args.no_fetch:
        bronze_path = ingest.latest_bronze()
        print(f"[bronze] reusing {bronze_path}")
    else:
        bronze_path = ingest.run()

    # --- Silver ---
    record = transform.load_bronze(bronze_path)
    if args.simulate_dq_failure:
        record = transform.inject_dirty_rows(record)
        print("[sim]    injected dirty rows into the Bronze payload (in memory only)")

    silver, metrics = transform.to_silver(record)
    silver.to_parquet(config.SILVER_PATH, index=False)
    print(f"[silver] {metrics['silver_rows']} rows -> {config.SILVER_PATH}")

    # --- Gold ---
    gold = aggregate.run(silver)

    # --- Data Quality ---
    results = quality.run_all(silver, gold, metrics)
    row_counts = {
        "bronze_rows": metrics["bronze_rows"],
        "silver_rows": metrics["silver_rows"],
        "gold_rows": len(gold),
        "dropped_invalid_timestamps": metrics["invalid_timestamps_dropped"],
        "dropped_future_timestamps": metrics["future_timestamps_dropped"],
        "dropped_duplicate_timestamps": metrics["duplicate_timestamps_dropped"],
    }
    ok, _ = quality.report(results, row_counts)

    print("\nRow counts across layers:", row_counts)
    if not ok:
        print("\n[FAIL] Pipeline finished with ERROR-level data-quality failures.")
        sys.exit(1)
    print("\n[OK] Pipeline completed successfully.")


if __name__ == "__main__":
    main()
