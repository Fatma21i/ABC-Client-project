# Changelog

## 1.0.0
- Idempotent month-by-month ingestion with integrity checks and run log
- Validation, quarantine with reason codes, reconciliation view
- DuckDB warehouse, canonical metrics, CR-1 revenue with and without tolls and surcharges
- EDA, 7-day naive baseline and four-pillar diagnostics (time-ordered, no post-trip features)
- ML pipeline: rolling-origin backtest, model selection, 28-day holdout, saved model, 7-day forecast with intervals, model card
- Streamlit dashboard (with forecast tab), pytest suite, ruff, CI with secret scan
