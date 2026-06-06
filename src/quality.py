"""Data-quality checks applied across the medallion layers.

Each check returns a `CheckResult`. Checks are graded by severity:
  * ERROR   -> violates a hard contract; the pipeline exits non-zero.
  * WARNING -> worth surfacing but tolerable (e.g. a partial day at the edge
               of the 7-day window, or kept null values).

The full report is also written to data/quality_report.json for auditing.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass

import pandas as pd

import config


@dataclass
class CheckResult:
    name: str
    passed: bool
    level: str  # "ERROR" | "WARNING"
    details: str


# --- Individual checks -----------------------------------------------------

def check_required_columns(silver: pd.DataFrame) -> CheckResult:
    required = {"time", "date", *config.HOURLY_VARIABLES}
    missing = required - set(silver.columns)
    return CheckResult(
        "required_columns_present", not missing, "ERROR",
        "all present" if not missing else f"missing: {sorted(missing)}",
    )


def check_dtypes(silver: pd.DataFrame) -> CheckResult:
    issues = []
    if not pd.api.types.is_datetime64_any_dtype(silver["time"]):
        issues.append("time is not datetime")
    for col in config.HOURLY_VARIABLES:
        if not pd.api.types.is_float_dtype(silver[col]):
            issues.append(f"{col} is not float")
    return CheckResult(
        "numeric_and_datetime_dtypes", not issues, "ERROR",
        "ok" if not issues else "; ".join(issues),
    )


def check_valid_timestamps(silver: pd.DataFrame) -> CheckResult:
    n_nat = int(silver["time"].isna().sum())
    return CheckResult(
        "timestamps_valid", n_nat == 0, "ERROR",
        f"{n_nat} invalid (NaT) timestamps in Silver",
    )


def check_no_duplicate_timestamps(silver: pd.DataFrame) -> CheckResult:
    n = int(silver["time"].duplicated().sum())
    return CheckResult(
        "no_duplicate_timestamps", n == 0, "ERROR",
        f"{n} duplicate timestamps remain in Silver",
    )


def check_nulls(silver: pd.DataFrame) -> CheckResult:
    counts = {c: int(silver[c].isna().sum()) for c in config.HOURLY_VARIABLES}
    total = sum(counts.values())
    # Nulls are kept (not imputed) by design -> a WARNING, never a hard failure.
    return CheckResult(
        "null_measurements", total == 0, "WARNING",
        f"null counts: {counts}",
    )


def check_value_ranges(silver: pd.DataFrame) -> CheckResult:
    issues = {}
    for col, (lo, hi) in config.PLAUSIBLE_RANGES.items():
        bad = int(((silver[col] < lo) | (silver[col] > hi)).sum())
        if bad:
            issues[col] = bad
    return CheckResult(
        "plausible_value_ranges", not issues, "ERROR",
        "ok" if not issues else f"out-of-range values: {issues}",
    )


def check_units(units: dict) -> CheckResult:
    mismatches = {}
    for var, expected in config.EXPECTED_UNITS.items():
        actual = units.get(var)
        if actual != expected:
            mismatches[var] = f"expected {expected!r}, got {actual!r}"
    return CheckResult(
        "expected_units", not mismatches, "ERROR",
        "ok" if not mismatches else str(mismatches),
    )


def check_row_counts(metrics: dict) -> CheckResult:
    bronze = metrics["bronze_rows"]
    silver = metrics["silver_rows"]
    dropped = (
        metrics["invalid_timestamps_dropped"]
        + metrics["future_timestamps_dropped"]
        + metrics["duplicate_timestamps_dropped"]
    )
    ok = bronze == silver + dropped
    return CheckResult(
        "row_count_reconciliation", ok, "ERROR",
        f"bronze={bronze} == silver={silver} + dropped={dropped} -> {ok}",
    )


def check_daily_completeness(gold: pd.DataFrame) -> CheckResult:
    expected = config.EXPECTED_RECORDS_PER_DAY
    today = pd.Timestamp.now(tz=config.TIMEZONE).date().isoformat()

    # The current day is legitimately still in progress, so we judge only the
    # *completed* days. A past day with fewer than 24 records is a real issue.
    completed = gold[gold["date"] != today]
    incomplete = completed[completed["n_hourly_records"] != expected]
    ok = incomplete.empty

    today_rows = gold.loc[gold["date"] == today, "n_hourly_records"]
    today_note = (
        f" (today {today} in progress: {int(today_rows.iloc[0])}/{expected})"
        if len(today_rows)
        else ""
    )
    detail = (
        f"all {len(completed)} completed days have {expected} records{today_note}"
        if ok
        else "incomplete past days: "
        + ", ".join(f"{r.date}={r.n_hourly_records}" for r in incomplete.itertuples())
        + today_note
    )
    return CheckResult("daily_completeness_24h", ok, "WARNING", detail)


# --- Orchestration ---------------------------------------------------------

def run_all(silver: pd.DataFrame, gold: pd.DataFrame, metrics: dict) -> list[CheckResult]:
    return [
        check_required_columns(silver),
        check_dtypes(silver),
        check_valid_timestamps(silver),
        check_no_duplicate_timestamps(silver),
        check_nulls(silver),
        check_value_ranges(silver),
        check_units(metrics["units"]),
        check_row_counts(metrics),
        check_daily_completeness(gold),
    ]


def report(results: list[CheckResult], row_counts: dict | None = None) -> tuple[bool, dict]:
    """Print a readable report, persist JSON, and return (no_errors, payload)."""
    print("\n=== DATA QUALITY REPORT ===")
    for r in results:
        status = "PASS" if r.passed else f"FAIL[{r.level}]"
        tag = f"[{status}]"
        # Left-align the tag to a fixed width so the check names line up,
        # without padding the text inside the brackets.
        print(f"{tag:<15} {r.name}: {r.details}")

    payload = {"checks": [asdict(r) for r in results]}
    if row_counts:
        payload["row_counts"] = row_counts
    config.QUALITY_REPORT_PATH.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    errors = [r for r in results if not r.passed and r.level == "ERROR"]
    return len(errors) == 0, payload
