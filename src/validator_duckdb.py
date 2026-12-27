import time, tracemalloc
import duckdb, yaml

def run_duckdb_validation(parquet_path: str, contract_path: str):
    with open(contract_path) as f:
        contract = yaml.safe_load(f)

    con = duckdb.connect()
    tracemalloc.start()
    t0 = time.perf_counter()

    # 1. Inspect incoming schema vs contract
    cols = [r[0] for r in con.execute(f"SELECT DISTINCT name FROM parquet_schema('{parquet_path}') WHERE num_children IS NULL").fetchall()]
    expected = set(contract["required_columns"])
    extra_cols = sorted(set(cols) - expected)
    missing_cols = sorted(expected - set(cols))

    # 2. Tag every row in a single vectorized pass
    con.execute(f"""
        CREATE OR REPLACE TEMP VIEW tagged AS
        SELECT
            *,
            CASE
                WHEN tpep_pickup_datetime IS NULL OR tpep_dropoff_datetime IS NULL THEN 'NULL_TIMESTAMP'
                WHEN tpep_dropoff_datetime < tpep_pickup_datetime THEN 'NEGATIVE_DURATION'
                WHEN fare_amount IS NULL OR fare_amount < {contract['rules']['min_fare_amount']} THEN 'INVALID_FARE_AMOUNT'
                WHEN trip_distance IS NULL OR trip_distance < {contract['rules']['min_trip_distance']} THEN 'ZERO_OR_NEGATIVE_DISTANCE'
                WHEN passenger_count IS NULL OR passenger_count < {contract['rules']['min_passenger_count']} THEN 'INVALID_PASSENGER_COUNT'
                WHEN RatecodeID IS NULL OR RatecodeID NOT IN {tuple(contract['rules']['valid_rate_codes'])} THEN 'INVALID_RATE_CODE'
                ELSE NULL
            END AS error_reason,
            '{contract["version"]}' AS contract_version
        FROM '{parquet_path}'
    """)

    # 3. Route clean rows to Silver & dirty rows to Quarantine
    con.execute("COPY (SELECT * EXCLUDE (error_reason, contract_version) FROM tagged WHERE error_reason IS NULL) TO 'data/lakehouse/silver_trips.parquet' (FORMAT PARQUET)")
    con.execute("COPY (SELECT * FROM tagged WHERE error_reason IS NOT NULL) TO 'data/quarantine/quarantine_trips.parquet' (FORMAT PARQUET)")

    # 4. Build Gold summary
    con.execute("""
        COPY (
            SELECT
                DATE_TRUNC('day', tpep_pickup_datetime) AS trip_date,
                COUNT(*) AS valid_trips,
                ROUND(SUM(total_amount), 2) AS total_revenue
            FROM 'data/lakehouse/silver_trips.parquet'
            GROUP BY 1 ORDER BY 1
        ) TO 'data/lakehouse/gold_daily_revenue.parquet' (FORMAT PARQUET)
    """)

    elapsed = time.perf_counter() - t0
    _, peak_mem = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    breakdown = con.execute("""
        SELECT error_reason, COUNT(*) AS cnt
        FROM 'data/quarantine/quarantine_trips.parquet'
        GROUP BY 1 ORDER BY 2 DESC
    """).fetchall()

    return {
        "elapsed_sec": round(elapsed, 4),
        "peak_py_mem_mb": round(peak_mem / (1024 * 1024), 2),
        "missing_cols": missing_cols,
        "extra_cols_drift": extra_cols,
        "quarantine_breakdown": breakdown
    }

if __name__ == "__main__":
    print(run_duckdb_validation("data/raw/yellow_tripdata_2025-03.parquet", "contracts/tlc_yellow_v1.yaml"))