import os
import tempfile
import time
import urllib.request
import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st
import yaml

st.set_page_config(page_title="Universal Shift-Left Data Contract Gatekeeper", layout="wide")

DEFAULT_RAW = "data/raw/yellow_tripdata_2025-03.parquet"
NYC_TLC_URL = "https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2025-03.parquet"
DEFAULT_CONTRACT = "contracts/tlc_yellow_v1.yaml"
BENCHMARK_CSV = "results/benchmark_metrics.csv"

st.title("Universal Shift-Left Data Contract & Quarantine Gatekeeper")
st.caption("Upload any CSV, Parquet, or JSON dataset • Validate schema drift & quality rules with DuckDB")


def read_sql_expr(file_path: str) -> str:
    """Return the right DuckDB reader expression for any supported file."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".parquet":
        return f"read_parquet('{file_path}')"
    if ext == ".csv":
        return f"read_csv_auto('{file_path}', ignore_errors=true)"
    if ext in (".json", ".jsonl"):
        return f"read_json_auto('{file_path}')"
    raise ValueError(f"Unsupported file format: {ext}")


def inspect_schema(con, sql_expr: str):
    """Safely fetch column names and DuckDB types for any dataset."""
    rows = con.execute(f"DESCRIBE SELECT * FROM {sql_expr}").fetchall()
    return {r[0]: r[1] for r in rows}


def save_uploaded_file(uploaded_file) -> str:
    suffix = os.path.splitext(uploaded_file.name)[1].lower()
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix)
    tmp.write(uploaded_file.getbuffer())
    tmp.close()
    return tmp.name.replace("\\", "/")


# ============================================================
# SIDEBAR: UNIVERSAL DATA & CONTRACT LOADER
# ============================================================
st.sidebar.header("1. Data Source")
source_mode = st.sidebar.radio(
    "Choose input dataset:",
    ["Upload any file (CSV / Parquet / JSON)", "Use default NYC TLC (March 2025)"]
)

active_file_path = None
active_file_label = None

if source_mode == "Upload any file (CSV / Parquet / JSON)":
    uploaded_data = st.sidebar.file_uploader(
        "Drop a dataset file",
        type=["parquet", "csv", "json", "jsonl"]
    )
    if uploaded_data is not None:
        active_file_path = save_uploaded_file(uploaded_data)
        active_file_label = uploaded_data.name
else:
    if not os.path.exists(DEFAULT_RAW):
        os.makedirs(os.path.dirname(DEFAULT_RAW), exist_ok=True)
        with st.sidebar.status("Downloading default NYC TLC dataset (66.7 MB)...", expanded=False):
            urllib.request.urlretrieve(NYC_TLC_URL, DEFAULT_RAW)
    active_file_path = DEFAULT_RAW
    active_file_label = "yellow_tripdata_2025-03.parquet"

if not active_file_path:
    st.info("Upload a **CSV, Parquet, or JSON** file in the left sidebar (or switch to the default NYC TLC dataset) to begin validation.")
    st.stop()

con = duckdb.connect()
sql_src = read_sql_expr(active_file_path)

try:
    schema_map = inspect_schema(con, sql_src)
    raw_cols = list(schema_map.keys())
except Exception as e:
    st.error(f"Could not read file schema (physical corruption or invalid format): {e}")
    st.stop()

# ============================================================
# SIDEBAR: CONTRACT & DRIFT POLICY
# ============================================================
st.sidebar.header("2. Data Contract")
contract_mode = st.sidebar.radio(
    "Contract source:",
    ["Auto-generate from this file", "Upload YAML contract", "Use NYC TLC v1.0.0 contract"]
)

contract = None
if contract_mode == "Upload YAML contract":
    uploaded_yaml = st.sidebar.file_uploader("Upload `.yaml` / `.yml` contract", type=["yaml", "yml"])
    if uploaded_yaml is not None:
        contract = yaml.safe_load(uploaded_yaml.read())
elif contract_mode == "Use NYC TLC v1.0.0 contract" and os.path.exists(DEFAULT_CONTRACT):
    with open(DEFAULT_CONTRACT) as f:
        contract = yaml.safe_load(f)

if contract is None:
    # Auto-generate a baseline contract from the uploaded file
    contract = {
        "contract_name": os.path.splitext(active_file_label)[0],
        "version": "1.0.0",
        "owner": "data-platform-team",
        "required_columns": raw_cols,
        "rules": {}
    }

expected_cols = contract.get("required_columns", [])
extra_cols = sorted(set(raw_cols) - set(expected_cols))
missing_cols = sorted(set(expected_cols) - set(raw_cols))

st.sidebar.header("3. Schema Drift Policy")
drift_policy = st.sidebar.selectbox(
    "When extra/unexpected columns arrive:",
    ["Warn & Drop Extra (Safe Silver)", "Warn & Allow Extra", "Strict Block if Missing/Extra"]
)

# Downloadable auto-generated YAML
st.sidebar.download_button(
    "Download Active Contract (.yaml)",
    data=yaml.dump(contract, sort_keys=False),
    file_name=f"{contract.get('contract_name', 'contract')}_v{contract.get('version', '1.0.0')}.yaml",
    mime="text/yaml"
)

# ============================================================
# SIDEBAR: GENERIC QUALITY RULES
# ============================================================
st.sidebar.header("4. Quality Rules")
non_null_cols = st.sidebar.multiselect(
    "Must NOT be NULL:",
    options=raw_cols,
    default=raw_cols if contract_mode == "Auto-generate from this file" else []
)
numeric_cols = [c for c, t in schema_map.items() if any(k in t.upper() for k in ("INT", "DOUBLE", "FLOAT", "DECIMAL", "BIGINT"))]
non_neg_cols = st.sidebar.multiselect(
    "Must be >= 0 (no negatives):",
    options=numeric_cols,
    default=numeric_cols if contract_mode == "Auto-generate from this file" else []
)

# Build dynamic SQL CASE WHEN expression
conditions = []
for col in non_null_cols:
    conditions.append(f'WHEN "{col}" IS NULL THEN \'NULL_{col.upper()}\'')
for col in non_neg_cols:
    conditions.append(f'WHEN "{col}" < 0 THEN \'NEGATIVE_{col.upper()}\'')

# Include built-in TLC rules when using the TLC contract on TLC data
if contract_mode == "Use NYC TLC v1.0.0 contract" and {"tpep_pickup_datetime", "tpep_dropoff_datetime", "fare_amount", "trip_distance", "passenger_count", "RatecodeID"}.issubset(raw_cols):
    rules = contract.get("rules", {})
    conditions = [
        "WHEN tpep_pickup_datetime IS NULL OR tpep_dropoff_datetime IS NULL THEN 'NULL_TIMESTAMP'",
        "WHEN tpep_dropoff_datetime < tpep_pickup_datetime THEN 'NEGATIVE_DURATION'",
        f"WHEN fare_amount IS NULL OR fare_amount < {rules.get('min_fare_amount', 0.01)} THEN 'INVALID_FARE_AMOUNT'",
        f"WHEN trip_distance IS NULL OR trip_distance < {rules.get('min_trip_distance', 0.01)} THEN 'ZERO_OR_NEGATIVE_DISTANCE'",
        f"WHEN passenger_count IS NULL OR passenger_count < {rules.get('min_passenger_count', 1)} THEN 'INVALID_PASSENGER_COUNT'",
        f"WHEN RatecodeID IS NULL OR RatecodeID NOT IN {tuple(rules.get('valid_rate_codes', [1,2,3,4,5,6]))} THEN 'INVALID_RATE_CODE'",
    ] + conditions

if conditions:
    case_sql = "CASE " + " ".join(conditions) + " ELSE NULL END"
else:
    case_sql = "CAST(NULL AS VARCHAR)"

# Execute vectorized tagging view
t0 = time.perf_counter()
con.execute(f"""
    CREATE OR REPLACE TEMP VIEW tagged AS
    SELECT *, {case_sql} AS error_reason
    FROM {sql_src}
""")

raw_cnt = con.execute("SELECT COUNT(*) FROM tagged").fetchone()[0]
quar_cnt = con.execute("SELECT COUNT(*) FROM tagged WHERE error_reason IS NOT NULL").fetchone()[0]
silver_cnt = raw_cnt - quar_cnt
elapsed_sec = time.perf_counter() - t0

# Determine which columns go to Silver based on drift policy
if drift_policy == "Warn & Drop Extra (Safe Silver)":
    silver_cols = [f'"{c}"' for c in raw_cols if c in expected_cols]
    silver_select = ", ".join(silver_cols) if silver_cols else "*"
else:
    silver_select = "* EXCLUDE (error_reason)"

# ============================================================
# TABS
# ============================================================
tab1, tab2, tab3, tab4 = st.tabs([
    "📊 Overview & Schema Drift",
    "🚨 Quarantine Inspector",
    "📥 Safe Download (Silver & Quarantine)",
    "⚡ Benchmarks"
])

# --- TAB 1: OVERVIEW & SCHEMA DRIFT ---
with tab1:
    st.markdown(f"**Active Dataset:** `{active_file_label}` • **Contract:** `{contract.get('contract_name')}` `v{contract.get('version')}` • **Validated in:** `{elapsed_sec:.3f}s`")

    if drift_policy == "Strict Block if Missing/Extra" and (missing_cols or extra_cols):
        st.error("🚨 Pipeline Blocked by Strict Schema Drift Policy! Resolve missing/extra columns before ingesting.")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Rows", f"{raw_cnt:,}")
    c2.metric("Clean (Silver)", f"{silver_cnt:,}", f"{silver_cnt / max(raw_cnt, 1) * 100:.1f}% passed")
    c3.metric("Quarantined", f"{quar_cnt:,}", f"{quar_cnt / max(raw_cnt, 1) * 100:.1f}% isolated", delta_color="inverse")
    c4.metric("Extra Drift Columns", len(extra_cols))

    st.divider()
    left, right = st.columns([1, 1])

    with left:
        st.subheader("Schema Drift Check")
        if missing_cols:
            st.error(f"Missing required columns ({len(missing_cols)}): {missing_cols}")
        else:
            st.success("All required contract columns are present.")

        if extra_cols:
            st.warning(f"Unexpected upstream columns detected ({len(extra_cols)}):")
            st.code(", ".join(extra_cols), language="text")
        else:
            st.info("No extra/unexpected columns detected.")

    with right:
        st.subheader("Incoming Column Types")
        schema_df = pd.DataFrame([
            {
                "Column": c,
                "Type": schema_map[c],
                "Status": "⚠️ Extra (Drift)" if c in extra_cols else "✅ In Contract"
            }
            for c in raw_cols
        ])
        st.dataframe(schema_df, use_container_width=True, height=280)

# --- TAB 2: QUARANTINE INSPECTOR ---
with tab2:
    if quar_cnt == 0:
        st.success("Zero quarantined rows! Every row passed your active contract rules.")
    else:
        breakdown_df = con.execute("""
            SELECT error_reason, COUNT(*) AS count
            FROM tagged
            WHERE error_reason IS NOT NULL
            GROUP BY 1 ORDER BY 2 DESC
        """).df()

        fig_q = px.bar(
            breakdown_df, x="error_reason", y="count", text_auto=True,
            color="error_reason", title="Quarantine Breakdown by Rule Violation"
        )
        st.plotly_chart(fig_q, use_container_width=True)

        selected_reason = st.selectbox("Filter by error reason:", ["ALL"] + breakdown_df["error_reason"].tolist())
        row_limit = st.slider("Rows to preview", 10, 200, 50)
        where_sql = "WHERE error_reason IS NOT NULL" if selected_reason == "ALL" else f"WHERE error_reason = '{selected_reason}'"
        sample_df = con.execute(f"SELECT * FROM tagged {where_sql} LIMIT {row_limit}").df()
        st.dataframe(sample_df, use_container_width=True)

# --- TAB 3: SAFE DOWNLOAD ---
with tab3:
    st.subheader("Export Clean Silver & Quarantine Outputs")
    st.write(f"Active drift policy: **{drift_policy}**")

    col_a, col_b = st.columns(2)
    with col_a:
        if st.button("Prepare Clean Silver CSV (first 100k rows)"):
            silver_df = con.execute(f"SELECT {silver_select} FROM tagged WHERE error_reason IS NULL LIMIT 100000").df()
            st.download_button(
                "⬇️ Download silver_clean.csv",
                data=silver_df.to_csv(index=False).encode("utf-8"),
                file_name="silver_clean.csv",
                mime="text/csv"
            )
    with col_b:
        if quar_cnt > 0 and st.button("Prepare Quarantine CSV (first 100k rows)"):
            quar_df = con.execute("SELECT * FROM tagged WHERE error_reason IS NOT NULL LIMIT 100000").df()
            st.download_button(
                "⬇️ Download quarantine_rows.csv",
                data=quar_df.to_csv(index=False).encode("utf-8"),
                file_name="quarantine_rows.csv",
                mime="text/csv"
            )

# --- TAB 4: BENCHMARKS ---
with tab4:
    st.subheader("Saved Benchmarks: DuckDB vs. Pydantic")
    if os.path.exists(BENCHMARK_CSV):
        bench_df = pd.read_csv(BENCHMARK_CSV)
        b1, b2 = st.columns(2)
        with b1:
            fig_lat = px.bar(bench_df, x="rows", y="avg_elapsed_sec", color="engine", barmode="group", title="Average Latency (s)")
            st.plotly_chart(fig_lat, use_container_width=True)
        with b2:
            fig_tp = px.bar(bench_df, x="rows", y="throughput_rows_per_sec", color="engine", barmode="group", title="Throughput (rows/s)")
            st.plotly_chart(fig_tp, use_container_width=True)
        st.dataframe(bench_df, use_container_width=True)
    else:
        st.info("Run `python src/benchmark.py` to populate `results/benchmark_metrics.csv`.")

con.close()