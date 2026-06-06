"""BRONZE layer — ingest raw hourly weather from the Open-Meteo Forecast API.

Design choices
--------------
* The raw API JSON is stored **verbatim and immutable**, wrapped with ingestion
  metadata (timestamp, request URL, parameters). This is the defining property
  of a Bronze layer: we can always replay downstream logic from the exact bytes
  the API returned, and we keep a full audit trail.
* Files are timestamped (UTC) so each ingestion is a new, append-only artifact.
* A small retry loop handles transient network errors.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import requests

import config


def build_params() -> dict:
    """Assemble the query parameters sent to /v1/forecast."""
    return {
        "latitude": config.LATITUDE,
        "longitude": config.LONGITUDE,
        "hourly": ",".join(config.HOURLY_VARIABLES),
        "past_days": config.PAST_DAYS,
        "forecast_days": config.FORECAST_DAYS,
        "timezone": config.TIMEZONE,
    }


def fetch_forecast(timeout: int = 30, retries: int = 3) -> tuple[dict, str]:
    """Call the API and return (json_payload, resolved_request_url)."""
    params = build_params()
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(config.FORECAST_URL, params=params, timeout=timeout)
            resp.raise_for_status()
            return resp.json(), resp.url
        except requests.RequestException as err:  # network / HTTP errors
            last_err = err
            print(f"[ingest] attempt {attempt}/{retries} failed: {err}")
    raise RuntimeError(f"Open-Meteo request failed after {retries} attempts") from last_err


def write_bronze(payload: dict, request_url: str) -> Path:
    """Persist the raw payload wrapped with ingestion metadata."""
    ingested_at = datetime.now(timezone.utc)
    record = {
        "ingestion_metadata": {
            "ingested_at_utc": ingested_at.isoformat(),
            "source": "open-meteo /v1/forecast",
            "request_url": request_url,
            "request_params": build_params(),
        },
        "payload": payload,
    }
    fname = f"forecast_{ingested_at.strftime('%Y%m%dT%H%M%SZ')}.json"
    path = config.BRONZE_DIR / fname
    path.write_text(json.dumps(record, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def latest_bronze() -> Path:
    """Return the most recent Bronze file (for offline / replay runs)."""
    files = sorted(config.BRONZE_DIR.glob("forecast_*.json"))
    if not files:
        raise FileNotFoundError("No Bronze files found — run ingestion first.")
    return files[-1]


def run() -> Path:
    """Fetch from the API and write a new Bronze file. Returns its path."""
    payload, url = fetch_forecast()
    path = write_bronze(payload, url)
    n = len(payload.get("hourly", {}).get("time", []))
    print(f"[bronze] wrote {n} hourly timestamps -> {path}")
    return path


if __name__ == "__main__":
    run()
