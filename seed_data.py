from pathlib import Path
import pandas as pd

d = Path("deploy_data")
d.mkdir(exist_ok=True)

pd.DataFrame({
    "zone_id":,
    "zone_name": [
        "JFK Airport",
        "LaGuardia Airport",
        "Midtown Center",
        "Upper East Side North",
        "Upper East Side South",
    ],
    "borough": ["Queens", "Queens", "Manhattan", "Manhattan", "Manhattan"],
}).to_parquet(d / "dim_zones.parquet", index=False)

dates = pd.date_range("2024-01-01", "2024-01-07", freq="D")
daily = []
for dt in dates:
    for zid, trips, fare, tolls in [
        (132, 420, 24500.0, 4100.0),
        (161, 890, 16200.0, 2300.0),
        (237, 760, 13100.0, 1900.0),
    ]:
        daily.append({
            "pickup_date": dt.date(),
            "pickup_zone_id": zid,
            "trips": trips,
            "fare_sum": fare,
            "revenue_without_tolls_surcharges": fare * 1.15,
            "revenue_with_tolls_surcharges": fare * 1.15 + tolls,
        })
pd.DataFrame(daily).to_parquet(d / "daily_zone_revenue.parquet", index=False)

hourly = []
for dt in dates[:2]:
    for hr in range(24):
        for zid in:
            hourly.append({
                "pickup_date": dt.date(),
                "pickup_hour": hr,
                "pickup_zone_id": zid,
                "trips": 20 + (hr % 12) * 5,
            })
pd.DataFrame(hourly).to_parquet(d / "hourly_zone_demand.parquet", index=False)

(
    pd.DataFrame(daily)
    .groupby("pickup_zone_id", as_index=False)[
        ["revenue_with_tolls_surcharges", "revenue_without_tolls_surcharges"]
    ]
    .sum()
    .to_parquet(d / "cr1_zone_revenue.parquet", index=False)
)

pd.DataFrame([
    {
        "run_id": 1,
        "source_month": "2024-01",
        "status": "LOADED",
        "rows_in": 15000,
        "rows_loaded": 14850,
        "rows_quarantined": 150,
    }
]).to_parquet(d / "run_log.parquet", index=False)

pd.DataFrame([
    {"reason_code": "NEGATIVE_FARE", "n": 90},
    {"reason_code": "INVALID_ZONE_ID", "n": 60},
]).to_parquet(d / "quarantine_summary.parquet", index=False)

print("Done! Files created in deploy_data/")


python seed_data.py
Remove-Item seed_data.py
git add -f deploy_data/*.parquet
git commit -m "data: add deploy_data parquet marts"
git push
