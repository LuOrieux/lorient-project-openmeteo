"""GOLD layer — daily weather summaries built from the Silver hourly table.

One row per calendar day with the fields requested in the brief plus a record
count so consumers can judge how complete each day is.
"""
from __future__ import annotations

import pandas as pd

import config


def to_gold(silver: pd.DataFrame) -> pd.DataFrame:
    """Aggregate the hourly Silver table into daily summaries."""
    df = silver.copy()
    df["date"] = df["time"].dt.date

    gold = (
        df.groupby("date")
        .agg(
            avg_temperature_2m=("temperature_2m", "mean"),
            min_temperature_2m=("temperature_2m", "min"),
            max_temperature_2m=("temperature_2m", "max"),
            total_precipitation=("precipitation", "sum"),
            avg_wind_speed_10m=("wind_speed_10m", "mean"),
            n_hourly_records=("time", "count"),
        )
        .reset_index()
    )

    # Sensible rounding for a human-readable summary.
    gold["avg_temperature_2m"] = gold["avg_temperature_2m"].round(2)
    gold["total_precipitation"] = gold["total_precipitation"].round(2)
    gold["avg_wind_speed_10m"] = gold["avg_wind_speed_10m"].round(2)

    gold["date"] = gold["date"].astype("string")
    return gold.sort_values("date").reset_index(drop=True)


def run(silver: pd.DataFrame) -> pd.DataFrame:
    """Build the Gold table and persist it as Parquet (+ a readable CSV)."""
    gold = to_gold(silver)
    gold.to_parquet(config.GOLD_PATH, index=False)
    gold.to_csv(config.GOLD_CSV_PATH, index=False)
    print(f"[gold]   {len(gold)} daily rows -> {config.GOLD_PATH} (+ .csv)")
    return gold


if __name__ == "__main__":
    # Allow `python src/aggregate.py` to rebuild Gold from the stored Silver.
    silver = pd.read_parquet(config.SILVER_PATH)
    run(silver)
