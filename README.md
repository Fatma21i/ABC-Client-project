# FleetSense Phase 1: Data Foundation and Operations Analytics (LV-DS-FLEETSENSE-P1)

Turns NYC TLC yellow-taxi history into a validated DuckDB warehouse, agreed metrics, a findings
base and a Streamlit dashboard for MetroCab operations. Release v1.0.0.

## Quick start

```bash
pip install -r requirements-dev.txt
make rebuild                 # download -> validate -> warehouse -> marts -> EDA -> diagnostics -> ML + forecast
make train                   # ML only: backtest, select, test, save model, forecast next 7 days
make dashboard               # streamlit run app_dashboard.py
make add-month MONTH=2025-01 # add one new month
make test lint
```

Defaults: 12 months from 2024-01 (`FLEETSENSE_START_MONTH`, `FLEETSENSE_N_MONTHS`).

## Layout

| Path | Purpose |
|---|---|
| `fleetsense/ingest.py` | Download with retries and integrity checks (FR-1.01). No fallback data. |
| `fleetsense/validate.py` | pandera schema check (FR-1.02) |
| `fleetsense/pipeline.py` | Idempotent month loader, quarantine, run log, marts |
| `sql/` | All warehouse models and the canonical metrics (FR-1.03, FR-1.04) |
| `fleetsense/eda.py` | Six charts and `reports/eda_summary.json` (FR-1.05, FR-1.07) |
| `fleetsense/modeling.py` | Feature panel, 7-day naive baseline and four-pillar diagnostics (NFR-04) |
| `fleetsense/ml.py` | ML pipeline: rolling-origin backtest, model selection, holdout test, saved model, 7-day forecast, model card |
| `app_dashboard.py` | Dashboard with date and zone filters, CR-1 tab, SQL shown for every figure |
| `deploy_data/` | Small derived Parquet marts read by the deployed dashboard (no raw data) |
| `tests/` | pytest suite, run in CI |
| `docs/` | Decisions, data dictionary, runbook |

Raw data lives in `data/` and is never committed.

## Machine learning

Task: forecast hourly pickups per zone for the next 7 days (busiest 50 zones).

1. **Features** known at forecast time: hour, weekday, weekend, US holiday, hour sin/cos, demand 1 to 4 weeks earlier and their mean.
2. **Backtest**: rolling origin, three 14-day folds, expanding training window, no shuffling.
3. **Models compared**: Ridge and two HistGradientBoosting settings, against the 7-day naive and 4-week seasonal-mean baselines.
4. **Holdout**: the last 28 days are never used to choose the model; results are reported overall and by hour band and weekday/weekend.
5. **Outputs**: `reports/ml_metrics.json`, `reports/model_card.md`, charts, `models/demand_model.joblib` (not committed), and the `forecast_next_7d` table with 80% intervals, shown on the dashboard.

Windows without `make`: `python -m fleetsense.cli all`, `python -m fleetsense.cli train`.
