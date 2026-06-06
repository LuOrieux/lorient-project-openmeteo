# AI Usage

I used AI to accelerate this task, and I take full ownership of the final
solution. Below is exactly what the AI did, what I decided and drove myself,
how I reviewed the output, and how I validated the result.

## Tool used
**Claude (via Claude Code)**, used as a pair-programming / coding assistant.

## Which parts AI helped with
- Drafting boilerplate code: the Open-Meteo API request, the pandas
  cleaning/aggregation logic, and the data-quality check functions.
- Writing the orchestrator (`run_pipeline.py`) and the EDA notebook
  (`notebooks/eda.ipynb`) from my instructions.
- Drafting the documentation (`README.md`, this file).

## What I decided and drove myself
- **Project structure & module decomposition**: the medallion layout and the
  split into separate `src/` modules (ingest / transform / aggregate / quality).
- **Architecture & format choices**: Bronze as immutable raw JSON, Silver/Gold
  as Parquet, plus a CSV copy of Gold for easy review.
- **Data-quality strategy**: which checks matter and how to grade them
  (ERROR = fail the run, e.g. bad units/ranges; WARNING = surface only).
- **The forecast-vs-observed decision**: I noticed
  the `/v1/forecast` endpoint returns today's not-yet-elapsed hours as a
  *forecast*. I decided the dataset must contain **observations only**, while
  still capturing today's hours that have already happened. I implemented
  `forecast_days=1` + a "drop future hours" filter in Silver, instead
  of its initial simpler approach.
- **Null policy**: not imputing weather measurements, and reporting
  `n_hourly_records` so daily figures stay interpretable.
- **API parameters**: `past_days=7` + `forecast_days=1`, `timezone=Europe/Paris`.

## How I reviewed and changed the AI output
- I read the code and made sure I understood every step before keeping it; I
  asked the AI to explain parts I was unsure about rather than accepting them
  blindly.
- I refined the daily-completeness check after review: the first version flagged
  the current (in-progress) day as a warning, which is misleading. I changed it
  so it only judges *completed* days and reports today as informational.
- Review caught a real mistake: at one point the notebook's plot cell had been
  overwritten and a stale notes cell was left behind. I had it fixed and the
  notebook re-run so its outputs are correct.
- I adjusted the simulated-failure injection so it genuinely trips a check
  (an out-of-range value on a valid past timestamp) instead of being silently
  cleaned away.

## How I validated the final result
- Ran the full pipeline end-to-end against the live API: 192 raw hourly rows →
  179 in Silver (7 full days + today's elapsed hours, 13 future forecast hours
  dropped) → 8 daily summaries; all checks PASS and row counts reconcile
  (192 = 179 + 13).
- Ran `--simulate-dq-failure` and confirmed the checks fire: 1 duplicate + 1
  invalid timestamp dropped, reconciliation held (195 = 180 + 15), the range
  check raised an ERROR, and the pipeline exited non-zero.
- Spot-checked Gold figures against the Silver hourly values and confirmed units.
- Executed the notebook top-to-bottom so its outputs are real, not hand-written.
