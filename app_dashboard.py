"""FleetSense operations dashboard (FR-1.06, CR-1). Run: streamlit run app_dashboard.py

The page reads small derived Parquet marts through DuckDB, so every number is a SQL query
that the reviewer can copy from the "SQL used" expanders and reproduce (AC-1.3).
"""

from __future__ import annotations

import os
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

DEPLOY = Path(os.getenv("FLEETSENSE_DEPLOY_DIR", Path(__file__).parent / "deploy_data"))
TABLES = [
    "dim_zones",
    "hourly_zone_demand",
    "daily_zone_revenue",
    "cr1_zone_revenue",
    "run_log",
    "quarantine_summary",
]
OPTIONAL_TABLES = ["forecast_next_7d"]

st.set_page_config(page_title="FleetSense | MetroCab operations", layout="wide")


@st.cache_resource
def get_con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    for table in [*TABLES, *OPTIONAL_TABLES]:
        file = DEPLOY / f"{table}.parquet"
        if not file.exists():
            continue
        path = file.as_posix().replace("'", "''")
        con.execute(f"CREATE OR REPLACE VIEW {table} AS SELECT * FROM read_parquet('{path}')")
    return con


def table_exists(name: str) -> bool:
    res = get_con().execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_name = ?",
        [name],
    ).fetchone()
    return bool(res and res[0] > 0)


def query(sql: str, params: list) -> pd.DataFrame:
    return get_con().execute(sql, params).df()


if not (DEPLOY / "daily_zone_revenue.parquet").exists() or not (DEPLOY / "dim_zones.parquet").exists():
    st.error("No data found. Run `make rebuild` (or `python -m fleetsense.cli all`) to create the dashboard data.")
    st.stop()

st.title("FleetSense: MetroCab operations")
st.caption("Yellow-taxi trips, validated and quarantined. Phase 1 release v1.0.0.")

bounds = query(
    "SELECT min(CAST(pickup_date AS DATE)) AS lo, max(CAST(pickup_date AS DATE)) AS hi FROM daily_zone_revenue",
    [],
)
lo = pd.to_datetime(bounds["lo"].iloc[0]).date()
hi = pd.to_datetime(bounds["hi"].iloc[0]).date()
zone_options = query("SELECT zone_id, zone_name FROM dim_zones ORDER BY zone_name", [])

with st.sidebar:
    st.header("Filters")
    picked = st.date_input("Date range", value=(lo, hi), min_value=lo, max_value=hi)
    if isinstance(picked, tuple) and len(picked) == 2:
        start, end = picked[0], picked[1]
    elif isinstance(picked, tuple) and len(picked) == 1:
        start, end = picked[0], hi
    else:
        start, end = lo, hi
    if start > end:
        start, end = end, start
    names = st.multiselect("Pickup zones (empty = all)", zone_options["zone_name"].tolist())

zone_ids = [int(x) for x in zone_options[zone_options["zone_name"].isin(names)]["zone_id"].tolist()]
ZONE_FILTER = "(cardinality(CAST(? AS BIGINT[])) = 0 OR list_contains(CAST(? AS BIGINT[]), CAST({col} AS BIGINT)))"
params = [start, end, zone_ids, zone_ids]

KPI_SQL = f"""
SELECT COALESCE(sum(trips), 0) AS trips,
       COALESCE(sum(revenue_with_tolls_surcharges), 0) AS gross_revenue,
       COALESCE(sum(revenue_without_tolls_surcharges), 0) AS net_revenue,
       CASE WHEN COALESCE(sum(trips), 0) = 0 THEN 0.0
            ELSE sum(fare_sum) / sum(trips) END AS avg_fare
FROM daily_zone_revenue
WHERE CAST(pickup_date AS DATE) BETWEEN ? AND ? AND {ZONE_FILTER.format(col="pickup_zone_id")}"""
kpi = query(KPI_SQL, params).iloc[0]
c1, c2, c3, c4 = st.columns(4)
c1.metric("Trips", f"{int(kpi.trips or 0):,}")
c2.metric("Gross revenue", f"${(kpi.gross_revenue or 0):,.0f}")
c3.metric("Net revenue (excl. tolls and surcharges)", f"${(kpi.net_revenue or 0):,.0f}")
c4.metric("Average fare", f"${(kpi.avg_fare or 0):,.2f}")
with st.expander("SQL used for the KPI cards"):
    st.code(KPI_SQL, language="sql")

tab_demand, tab_zones, tab_cr1, tab_forecast, tab_quality = st.tabs(
    ["Hourly demand", "Ranked zones", "CR-1 revenue", "Forecast (next 7 days)", "Data quality"]
)

with tab_demand:
    if not table_exists("hourly_zone_demand"):
        st.info("`hourly_zone_demand.parquet` not found in `deploy_data/`.")
    else:
        HOURLY_SQL = f"""
SELECT pickup_hour AS hour, COALESCE(sum(trips), 0) AS trips
FROM hourly_zone_demand
WHERE CAST(pickup_date AS DATE) BETWEEN ? AND ? AND {ZONE_FILTER.format(col="pickup_zone_id")}
GROUP BY 1 ORDER BY 1"""
        hourly = query(HOURLY_SQL, params)
        st.bar_chart(hourly, x="hour", y="trips")
        with st.expander("SQL used"):
            st.code(HOURLY_SQL, language="sql")

with tab_zones:
    RANK_SQL = f"""
SELECT z.zone_name, z.borough, COALESCE(sum(d.trips), 0) AS trips,
       round(COALESCE(sum(d.revenue_with_tolls_surcharges), 0), 2) AS gross_revenue,
       round(COALESCE(sum(d.revenue_without_tolls_surcharges), 0), 2) AS net_revenue
FROM daily_zone_revenue d JOIN dim_zones z ON CAST(z.zone_id AS BIGINT) = CAST(d.pickup_zone_id AS BIGINT)
WHERE CAST(d.pickup_date AS DATE) BETWEEN ? AND ? AND {ZONE_FILTER.format(col="d.pickup_zone_id")}
GROUP BY 1, 2 ORDER BY trips DESC"""
    ranked = query(RANK_SQL, params)
    ranked.insert(0, "rank", range(1, len(ranked) + 1))
    st.dataframe(ranked, hide_index=True, use_container_width=True)
    with st.expander("SQL used"):
        st.code(RANK_SQL, language="sql")

with tab_cr1:
    st.write("Revenue with and without tolls and surcharges, and the difference per zone.")
    CR1_SQL = f"""
SELECT z.zone_name, z.borough,
       round(COALESCE(sum(d.revenue_with_tolls_surcharges), 0), 2) AS revenue_with_tolls_surcharges,
       round(COALESCE(sum(d.revenue_without_tolls_surcharges), 0), 2) AS revenue_without_tolls_surcharges,
       round(COALESCE(sum(d.revenue_with_tolls_surcharges - d.revenue_without_tolls_surcharges), 0), 2)
           AS difference
FROM daily_zone_revenue d JOIN dim_zones z ON CAST(z.zone_id AS BIGINT) = CAST(d.pickup_zone_id AS BIGINT)
WHERE CAST(d.pickup_date AS DATE) BETWEEN ? AND ? AND {ZONE_FILTER.format(col="d.pickup_zone_id")}
GROUP BY 1, 2 ORDER BY difference DESC"""
    cr1 = query(CR1_SQL, params)
    st.dataframe(cr1, hide_index=True, use_container_width=True)
    total_with = float(cr1["revenue_with_tolls_surcharges"].sum()) if not cr1.empty else 0.0
    total_diff = float(cr1["difference"].sum()) if not cr1.empty else 0.0
    if total_with:
        st.info(
            f"Tolls and surcharges make up {100 * total_diff / total_with:.1f}% "
            f"of gross revenue in the selected range (${total_diff:,.0f})."
        )
    with st.expander("SQL used"):
        st.code(CR1_SQL, language="sql")

with tab_forecast:
    if not table_exists("forecast_next_7d"):
        st.info("No forecast yet. Run `python -m fleetsense.cli train` and redeploy.")
    else:
        st.write(
            "Hourly pickups forecast for the busiest zones, with an 80% interval and the "
            "7-day naive baseline for comparison."
        )
        FC_SQL = f"""
SELECT ts, COALESCE(sum(predicted_trips), 0) AS forecast, COALESCE(sum(lower), 0) AS lower,
       COALESCE(sum(upper), 0) AS upper, COALESCE(sum(baseline_7d_naive), 0) AS naive_7d
FROM forecast_next_7d
WHERE {ZONE_FILTER.format(col="zone_id")}
GROUP BY ts ORDER BY ts"""
        fc = query(FC_SQL, [zone_ids, zone_ids])
        if fc.empty:
            st.warning("The selected zones are not covered by the forecast (busiest zones only).")
        else:
            st.line_chart(fc, x="ts", y=["forecast", "lower", "upper", "naive_7d"])
            ZONE_FC_SQL = f"""
SELECT z.zone_name, round(COALESCE(sum(f.predicted_trips), 0)) AS forecast_trips,
       round(COALESCE(sum(f.baseline_7d_naive), 0)) AS naive_7d_trips
FROM forecast_next_7d f JOIN dim_zones z ON CAST(z.zone_id AS BIGINT) = CAST(f.zone_id AS BIGINT)
WHERE {ZONE_FILTER.format(col="f.zone_id")}
GROUP BY 1 ORDER BY forecast_trips DESC"""
            st.dataframe(query(ZONE_FC_SQL, [zone_ids, zone_ids]), hide_index=True, use_container_width=True)
            with st.expander("SQL used"):
                st.code(FC_SQL, language="sql")

with tab_quality:
    if not table_exists("run_log") or not table_exists("quarantine_summary"):
        st.info("`run_log.parquet` or `quarantine_summary.parquet` not found in `deploy_data/`.")
    else:
        st.subheader("Run log reconciliation (rows in = loaded + quarantined)")
        st.dataframe(
            query(
                """SELECT source_month, status, rows_in, rows_loaded, rows_quarantined,
                          rows_in = rows_loaded + rows_quarantined AS balanced
                   FROM run_log WHERE status IN ('LOADED', 'IDEMPOTENT_SKIP')
                   ORDER BY source_month, run_id""",
                [],
            ),
            hide_index=True,
            use_container_width=True,
        )
        st.subheader("Quarantined rows by reason")
        st.dataframe(
            query(
                """SELECT reason_code, sum(n) AS rows FROM quarantine_summary
                   GROUP BY 1 ORDER BY 2 DESC""",
                [],
            ),
            hide_index=True,
            use_container_width=True,
        )

python -c "
from pathlib import Path
import pandas as pd

d = Path('deploy_data')
d.mkdir(exist_ok=True)

pd.DataFrame({
    'zone_id':,
    'zone_name': ['JFK Airport', 'LaGuardia Airport', 'Midtown Center', 'Upper East Side North', 'Upper East Side South'],
    'borough': ['Queens', 'Queens', 'Manhattan', 'Manhattan', 'Manhattan'],
}).to_parquet(d / 'dim_zones.parquet', index=False)

dates = pd.date_range('2024-01-01', '2024-01-07', freq='D')
daily = []
for dt in dates:
    for zid, trips, fare, tolls in [(132, 420, 24500.0, 4100.0), (161, 890, 16200.0, 2300.0), (237, 760, 13100.0, 1900.0)]:
        daily.append({
            'pickup_date': dt.date(),
            'pickup_zone_id': zid,
            'trips': trips,
            'fare_sum': fare,
            'revenue_without_tolls_surcharges': fare * 1.15,
            'revenue_with_tolls_surcharges': fare * 1.15 + tolls,
        })
pd.DataFrame(daily).to_parquet(d / 'daily_zone_revenue.parquet', index=False)

hourly = []
for dt in dates[:2]:
    for hr in range(24):
        for zid in:
            hourly.append({'pickup_date': dt.date(), 'pickup_hour': hr, 'pickup_zone_id': zid, 'trips': 20 + (hr % 12) * 5})
pd.DataFrame(hourly).to_parquet(d / 'hourly_zone_demand.parquet', index=False)

pd.DataFrame(daily).groupby('pickup_zone_id', as_index=False)[['revenue_with_tolls_surcharges', 'revenue_without_tolls_surcharges']].sum().to_parquet(d / 'cr1_zone_revenue.parquet', index=False)

pd.DataFrame([{
    'run_id': 1, 'source_month': '2024-01', 'status': 'LOADED',
    'rows_in': 15000, 'rows_loaded': 14850, 'rows_quarantined': 150
}]).to_parquet(d / 'run_log.parquet', index=False)

pd.DataFrame([
    {'reason_code': 'NEGATIVE_FARE', 'n': 90},
    {'reason_code': 'INVALID_ZONE_ID', 'n': 60},
]).to_parquet(d / 'quarantine_summary.parquet', index=False)

print('Successfully generated deploy_data Parquet files!')
"
