"""Central configuration for the Lorient weather medallion pipeline.
Keeping every tunable value (location, API parameters, expected units, paths)
in one place makes the workflow reproducible and easy to review.
"""
from pathlib import Path

# --- Location: Lorient, France (coordinates provided in the brief) ---
LATITUDE = 47.7482
LONGITUDE = -3.3702
TIMEZONE = "Europe/Paris"  # return timestamps in Lorient local time

# --- Open-Meteo Forecast API ---
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY_VARIABLES = ["temperature_2m", "precipitation", "wind_speed_10m"]
PAST_DAYS = 7        # the brief asks for the most recent 7 days
FORECAST_DAYS = 1    # include today so we capture the hours that already happened
                     # this morning. Future (not-yet-observed) hours are dropped in
                     # the Silver layer, so NO forecast data ends up in the dataset.

# Units we expect Open-Meteo to return. A data-quality check compares the
# observed `hourly_units` against this contract to catch silent unit changes.
EXPECTED_UNITS = {
    "temperature_2m": "°C",
    "precipitation": "mm",
    "wind_speed_10m": "km/h",
}

# Plausible physical ranges, used by a sanity-check on Silver values.
PLAUSIBLE_RANGES = {
    "temperature_2m": (-40.0, 50.0),
    "precipitation": (0.0, 200.0),
    "wind_speed_10m": (0.0, 250.0),
}

EXPECTED_RECORDS_PER_DAY = 24

# --- Paths (medallion layers live under data/) ---
PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
BRONZE_DIR = DATA_DIR / "bronze"
SILVER_DIR = DATA_DIR / "silver"
GOLD_DIR = DATA_DIR / "gold"

SILVER_PATH = SILVER_DIR / "weather_hourly.parquet"
GOLD_PATH = GOLD_DIR / "weather_daily.parquet"
GOLD_CSV_PATH = GOLD_DIR / "weather_daily.csv"
QUALITY_REPORT_PATH = DATA_DIR / "quality_report.json"

# Create the layer directories on import so every entry point is safe to run.
for _d in (BRONZE_DIR, SILVER_DIR, GOLD_DIR):
    _d.mkdir(parents=True, exist_ok=True)
