# Lorient Weather — Medallion Data Workflow

A small, reproducible local workflow that ingests recent hourly weather data for
**Lorient, France** from the [Open-Meteo Forecast API](https://open-meteo.com/en/docs)
and structures it using a **Bronze / Silver / Gold** (medallion) approach.

- **Bronze** — raw, immutable API responses (JSON) with ingestion metadata
- **Silver** — cleaned, typed, de-duplicated hourly table; forecast/future hours
  removed so it holds **observations only** (Parquet)
- **Gold** — daily weather summaries (Parquet + CSV)
- Practical **data-quality checks** between every layer
- A thin **EDA notebook** for exploration

---

## Project structure

```
technical_exercise/
├── config.py              # location, API params, paths, expected units
├── run_pipeline.py        # >>> single entry point: Bronze -> Silver -> Gold -> DQ
├── requirements.txt
├── README.md
├── AI_USAGE.md
├── src/
│   ├── ingest.py          # Bronze: call API, store raw JSON
│   ├── transform.py       # Silver: flatten, type, clean, drop future, de-duplicate
│   ├── aggregate.py       # Gold: daily summaries
│   └── quality.py         # data-quality checks + report
├── notebooks/
│   └── eda.ipynb          # thin notebook: EDA + visual checks
└── data/
    ├── bronze/            # forecast_<UTC-timestamp>.json (raw, append-only)
    ├── silver/            # weather_hourly.parquet
    ├── gold/              # weather_daily.parquet + weather_daily.csv
    └── quality_report.json
```

---

## How to run

### 1. Install dependencies

```powershell
pip install -r requirements.txt
```

### 2. Run the whole workflow end-to-end (the one clear way to run)

```powershell
python run_pipeline.py
```

This fetches the 7 most recent days plus today's elapsed hours, writes all three
layers, runs the data-quality checks, prints a report, and writes
`data/quality_report.json`. It exits with a non-zero code if any **ERROR**-level
check fails.

> **Windows note:** if `python` opens the Microsoft Store instead of running,
> use the Python launcher `py run_pipeline.py`, or disable the Store alias in
> *Settings → Apps → App execution aliases*.

**Useful variants**

```powershell
python run_pipeline.py --no-fetch            # replay the latest Bronze file (offline)
python run_pipeline.py --simulate-dq-failure # inject bad rows to see the checks fire
```

> After running `--simulate-dq-failure`, re-run `python run_pipeline.py --no-fetch`
> to restore clean Silver/Gold outputs.

### 3. Explore (EDA)

```powershell
jupyter notebook notebooks/eda.ipynb
```

The notebook is intentionally thin — it imports the `src/` modules and explores
the outputs (schema, summary stats, missing values, daily Gold table, plots).
It ships with cell outputs already populated.

---

## Data model

### Silver — `weather_hourly.parquet` (one row per hour)

| column          | type     | notes                          |
|-----------------|----------|--------------------------------|
| time            | datetime | Lorient local time (Europe/Paris) |
| date            | string   | calendar day                   |
| temperature_2m  | float64  | °C                             |
| precipitation   | float64  | mm                             |
| wind_speed_10m  | float64  | km/h                           |

### Gold — `weather_daily.parquet` / `.csv` (one row per day)

| column               | description                          |
|----------------------|--------------------------------------|
| date                 | calendar day                         |
| avg_temperature_2m   | mean hourly temperature (°C)         |
| min_temperature_2m   | daily minimum temperature (°C)       |
| max_temperature_2m   | daily maximum temperature (°C)       |
| total_precipitation  | sum of hourly precipitation (mm)     |
| avg_wind_speed_10m   | mean hourly wind speed (km/h)        |
| n_hourly_records     | hourly records used for the day      |

---

## Data-quality checks

Run automatically by the pipeline (`src/quality.py`). Each is graded **ERROR**
(fails the run) or **WARNING** (surfaced, tolerated):

| Check | Level | What it guards against |
|-------|-------|------------------------|
| `required_columns_present` | ERROR | missing fields / schema drift |
| `numeric_and_datetime_dtypes` | ERROR | wrong types |
| `timestamps_valid` | ERROR | invalid / unparseable dates |
| `no_duplicate_timestamps` | ERROR | duplicate hourly records |
| `null_measurements` | WARNING | unexpected null values |
| `plausible_value_ranges` | ERROR | impossible values (bad units / sensor errors) |
| `expected_units` | ERROR | silent upstream unit changes |
| `row_count_reconciliation` | ERROR | rows lost/gained Bronze→Silver |
| `daily_completeness_24h` | WARNING | *completed* days without 24 records (the current day is allowed to be in progress) |

### How the workflow would handle real-world issues

Even though the live Open-Meteo data is clean, the workflow is built to cope with:

- **Null values** — kept, never imputed; counted by `null_measurements` and
  excluded from aggregations (pandas mean/sum are NaN-aware). `n_hourly_records`
  reports the true sample size behind each daily figure.
- **Missing fields / schema changes** — `required_columns_present` and
  `expected_units` fail fast if the API response shape or units change.
- **Invalid dates** — coerced to `NaT` in Silver and dropped; counted for
  reconciliation by `timestamps_valid`.
- **Duplicate timestamps** — removed (`keep="first"`); count tracked.
- **Unexpected units** — caught by comparing the response `hourly_units` against
  the expected contract in `config.EXPECTED_UNITS`.
- **Partial API responses** — `row_count_reconciliation` and
  `daily_completeness_24h` surface short days; Bronze stays immutable so a
  re-fetch never corrupts earlier data.
- **Forecast vs observed data** — the `/v1/forecast` endpoint returns today's
  not-yet-elapsed hours as a *forecast*. Silver drops every timestamp after the
  current time, so the dataset stays 100% observations. These dropped rows are
  tracked as `dropped_future_timestamps` in the reconciliation.

The `--simulate-dq-failure` flag injects a duplicate row, an invalid timestamp,
and an out-of-range temperature to demonstrate these checks firing live.

---

## EDA — key observations

(From the run covering 2026-05-30 → 2026-06-06, 179 hourly rows: 7 full days of
24 records + today's 11 elapsed hours, 8 daily rows.)

- The 7 completed days each had the full **24 hourly records**; today is still
  in progress (11 records), which the completeness check treats as expected
  rather than a failure. No nulls, no duplicates.
- 13 future (forecast) hours for today were dropped in Silver, as intended.
- Temperatures showed a clear cooling trend over the week (daily averages
  ~22 °C down to ~15 °C) with the usual day/night cycle.
- Precipitation was light and uneven (a few mm on the wettest days, several dry
  days), and wind speed rose mid-week — a coherent passing weather front.
- Units returned as expected (°C / mm / km/h).

---

## Assumptions & possible improvements

- `past_days=7` + `forecast_days=1`, then **future hours are dropped in Silver**.
  This captures the 7 most recent full days **plus today's already-elapsed hours**
  (e.g. this morning) while guaranteeing **no forecast value** enters the dataset.
  Today therefore appears as a partial day, flagged (not failed) by the
  completeness check.
- Timezone fixed to `Europe/Paris` so daily aggregation aligns with local days.
- **With more time**: parametrise location (via the Geocoding API), add unit tests
  for the transforms, partition Silver/Gold by date or use Delta, schedule
  incremental ingestion, and add a CLI/`Makefile`.

---

## Data source & attribution

Weather data by [Open-Meteo.com](https://open-meteo.com/), licensed under
[CC BY 4.0](https://open-meteo.com/en/license). No API key required for
non-commercial use.
