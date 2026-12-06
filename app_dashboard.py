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
TABLES = ["dim_zones", "hourly_zone_demand", "daily_zone_revenue", "cr1_zone_revenue",
          "run_log", "quarantine_summary"]
OPTIONAL_TABLES = ["forecast_next_7d"]

st.set_page_config(page_title="FleetSense | MetroCab operations", layout="wide")


@st.cache_resource
def get_con() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    for table in [*TABLES, *OPTIONAL_TABLES]:
        file = DEPLOY / f"{table}.parquet"
        if table in OPTIONAL_TABLES and not file.exists():
            continue
        path = file.as_posix().replace("'", "''")
        con.execute(f"CREATE VIEW {table} AS SELECT * FROM read_parquet('{path}')")
    return con


def query(sql: str, params: list) -> pd.DataFrame:
    return get_con().execute(sql, params).df()


if not (DEPLOY / "daily_zone_revenue.parquet").exists():
    st.error("No data found. Run `make rebuild` to create the dashboard data.")
    st.stop()

st.title("FleetSense: MetroCab operations")
st.caption("Yellow-taxi trips, validated and quarantined. Phase 1 release v1.0.0.")

bounds = query("SELECT min(pickup_date) AS lo, max(pickup_date) AS hi FROM daily_zone_revenue", [])
lo, hi = bounds.lo[0], bounds.hi[0]
zone_options = query("SELECT zone_id, zone_name FROM dim_zones ORDER BY zone_name", [])

with st.sidebar:
    st.header("Filters")
    picked = st.date_input("Date range", value=(lo, hi), min_value=lo, max_value=hi)
    start, end = (picked if isinstance(picked, tuple) and len(picked) == 2 else (lo, hi))
    names = st.multiselect("Pickup zones (empty = all)", zone_options.zone_name.tolist())

zone_ids = zone_options[zone_options.zone_name.isin(names)].zone_id.tolist()
ZONE_FILTER = "(cardinality(?) = 0 OR list_contains(?, {col}))"
params = [start, end, zone_ids, zone_ids]

KPI_SQL = f"""
SELECT sum(trips) AS trips,
       sum(revenue_with_tolls_surcharges) AS gross_revenue,
       sum(revenue_without_tolls_surcharges) AS net_revenue,
       sum(fare_sum) / sum(trips) AS avg_fare
FROM daily_zone_revenue
WHERE pickup_date BETWEEN ? AND ? AND {ZONE_FILTER.format(col="pickup_zone_id")}"""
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
    HOURLY_SQL = f"""
SELECT pickup_hour AS hour, sum(trips) AS trips
FROM hourly_zone_demand
WHERE pickup_date BETWEEN ? AND ? AND {ZONE_FILTER.format(col="pickup_zone_id")}
GROUP BY 1 ORDER BY 1"""
    hourly = query(HOURLY_SQL, params)
    st.bar_chart(hourly, x="hour", y="trips")
    with st.expander("SQL used"):
        st.code(HOURLY_SQL, language="sql")

with tab_zones:
    RANK_SQL = f"""
SELECT z.zone_name, z.borough, sum(d.trips) AS trips,
       round(sum(d.revenue_with_tolls_surcharges), 2) AS gross_revenue,
       round(sum(d.revenue_without_tolls_surcharges), 2) AS net_revenue
FROM daily_zone_revenue d JOIN dim_zones z ON z.zone_id = d.pickup_zone_id
WHERE d.pickup_date BETWEEN ? AND ? AND {ZONE_FILTER.format(col="d.pickup_zone_id")}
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
       round(sum(d.revenue_with_tolls_surcharges), 2) AS revenue_with_tolls_surcharges,
       round(sum(d.revenue_without_tolls_surcharges), 2) AS revenue_without_tolls_surcharges,
       round(sum(d.revenue_with_tolls_surcharges - d.revenue_without_tolls_surcharges), 2)
           AS difference
FROM daily_zone_revenue d JOIN dim_zones z ON z.zone_id = d.pickup_zone_id
WHERE d.pickup_date BETWEEN ? AND ? AND {ZONE_FILTER.format(col="d.pickup_zone_id")}
GROUP BY 1, 2 ORDER BY difference DESC"""
    cr1 = query(CR1_SQL, params)
    st.dataframe(cr1, hide_index=True, use_container_width=True)
    total_with = cr1.revenue_with_tolls_surcharges.sum()
    total_diff = cr1.difference.sum()
    if total_with:
        st.info(f"Tolls and surcharges make up {100 * total_diff / total_with:.1f}% "
                f"of gross revenue in the selected range (${total_diff:,.0f}).")
    with st.expander("SQL used"):
        st.code(CR1_SQL, language="sql")

with tab_forecast:
    if not (DEPLOY / "forecast_next_7d.parquet").exists():
        st.info("No forecast yet. Run `python -m fleetsense.cli train` and redeploy.")
    else:
        st.write("Hourly pickups forecast for the busiest zones, with an 80% interval and the "
                 "7-day naive baseline for comparison.")
        FC_SQL = f"""
SELECT ts, sum(predicted_trips) AS forecast, sum(lower) AS lower, sum(upper) AS upper,
       sum(baseline_7d_naive) AS naive_7d
FROM forecast_next_7d
WHERE {ZONE_FILTER.format(col="zone_id")}
GROUP BY ts ORDER BY ts"""
        fc = query(FC_SQL, [zone_ids, zone_ids])
        if fc.empty:
            st.warning("The selected zones are not covered by the forecast (busiest zones only).")
        else:
            st.line_chart(fc, x="ts", y=["forecast", "lower", "upper", "naive_7d"])
            ZONE_FC_SQL = f"""
SELECT z.zone_name, round(sum(f.predicted_trips)) AS forecast_trips,
       round(sum(f.baseline_7d_naive)) AS naive_7d_trips
FROM forecast_next_7d f JOIN dim_zones z ON z.zone_id = f.zone_id
WHERE {ZONE_FILTER.format(col="f.zone_id")}
GROUP BY 1 ORDER BY forecast_trips DESC"""
            st.dataframe(query(ZONE_FC_SQL, [zone_ids, zone_ids]), hide_index=True,
                         use_container_width=True)
            with st.expander("SQL used"):
                st.code(FC_SQL, language="sql")
                st.code(ZONE_FC_SQL, language="sql")

with tab_quality:
    st.subheader("Run log reconciliation (rows in = loaded + quarantined)")
    st.dataframe(
        query("""SELECT source_month, status, rows_in, rows_loaded, rows_quarantined,
                        rows_in = rows_loaded + rows_quarantined AS balanced
                 FROM run_log WHERE status IN ('LOADED', 'IDEMPOTENT_SKIP')
                 ORDER BY source_month, run_id""", []),
        hide_index=True, use_container_width=True,
    )
    st.subheader("Quarantined rows by reason")
    st.dataframe(
        query("""SELECT reason_code, sum(n) AS rows FROM quarantine_summary
                 GROUP BY 1 ORDER BY 2 DESC""", []),
        hide_index=True, use_container_width=True,
    )
