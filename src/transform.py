"""SILVER layer — clean, type, validate and de-duplicate the Bronze JSON.

The Silver layer turns the nested API JSON into a tidy, strongly-typed hourly
table with one row per timestamp.

Null-handling policy
--------------------
Measurement values (temperature, precipitation, wind) are **not imputed**.
Imputing weather observations would fabricate data; instead we keep nulls,
count them, surface them via a data-quality check, and let the Gold
aggregations skip them (pandas mean/sum are NaN-aware) while still reporting
how many records were actually used per day.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pandas as pd

import config
from ingest import latest_bronze


def load_bronze(path: Path | None = None) -> dict:
    """Load a Bronze record (defaults to the latest one)."""
    path = Path(path) if path else latest_bronze()
    return json.loads(path.read_text(encoding="utf-8"))


def to_silver(record: dict) -> tuple[pd.DataFrame, dict]:
    """Flatten + clean a Bronze record into a typed hourly DataFrame.

    Returns the DataFrame and a `metrics` dict used for row-count
    reconciliation and data-quality reporting.
    """
    payload = record["payload"]
    hourly = payload["hourly"]
    df = pd.DataFrame(hourly)

    metrics: dict = {
        "bronze_rows": len(df),
        "units": payload.get("hourly_units", {}),
    }

    # --- Enforce types ---
    df["time"] = pd.to_datetime(df["time"], errors="coerce")  # bad strings -> NaT
    for col in config.HOURLY_VARIABLES:
        df[col] = pd.to_numeric(df[col], errors="coerce").astype("float64")

    # --- Drop invalid timestamps (but count them) ---
    invalid_time = int(df["time"].isna().sum())
    df = df.dropna(subset=["time"])
    metrics["invalid_timestamps_dropped"] = invalid_time

    # --- Drop future (not-yet-observed) hours ---
    # The /v1/forecast endpoint returns today's remaining hours as a forecast.
    # We keep only real, already-elapsed observations (today up to the current
    # hour included) so no forecast value ever enters the dataset.
    now_local = pd.Timestamp.now(tz=config.TIMEZONE).tz_localize(None)
    future_mask = df["time"] > now_local
    metrics["future_timestamps_dropped"] = int(future_mask.sum())
    df = df[~future_mask]

    # --- De-duplicate on timestamp (keep first occurrence) ---
    dup_mask = df.duplicated(subset=["time"], keep="first")
    metrics["duplicate_timestamps_dropped"] = int(dup_mask.sum())
    df = df[~dup_mask]

    # --- Order + enrich ---
    df = df.sort_values("time").reset_index(drop=True)
    df["date"] = df["time"].dt.date.astype("string")
    df = df[["time", "date", *config.HOURLY_VARIABLES]]

    metrics["silver_rows"] = len(df)
    metrics["null_counts"] = {c: int(df[c].isna().sum()) for c in config.HOURLY_VARIABLES}
    return df, metrics


def inject_dirty_rows(record: dict) -> dict:
    """Return a copy of a Bronze record with deliberately bad rows added.

    Used by `run_pipeline.py --simulate-dq-failure` to demonstrate that the
    cleaning logic and the data-quality checks actually fire:
      1. a duplicate timestamp      -> removed by de-duplication
      2. an invalid timestamp       -> coerced to NaT and dropped
      3. an implausible temperature -> survives cleaning, trips the range check

    (The implausible row uses a valid PAST timestamp so it survives the
    invalid/future/duplicate filters and reaches the value-range check.)
    """
    record = copy.deepcopy(record)
    h = record["payload"]["hourly"]

    def append(time, t, p, w):
        h["time"].append(time)
        h["temperature_2m"].append(t)
        h["precipitation"].append(p)
        h["wind_speed_10m"].append(w)

    append(h["time"][0], h["temperature_2m"][0], h["precipitation"][0], h["wind_speed_10m"][0])
    append("not-a-real-timestamp", 12.0, 0.0, 5.0)
    append("2020-01-01T00:00", 999.0, 0.0, 5.0)
    return record


def run(bronze_path: Path | None = None) -> tuple[pd.DataFrame, dict]:
    """Build the Silver table from a Bronze file and persist it as Parquet."""
    record = load_bronze(bronze_path)
    df, metrics = to_silver(record)
    df.to_parquet(config.SILVER_PATH, index=False)
    print(f"[silver] {metrics['silver_rows']} rows -> {config.SILVER_PATH}")
    return df, metrics


if __name__ == "__main__":
    run()
