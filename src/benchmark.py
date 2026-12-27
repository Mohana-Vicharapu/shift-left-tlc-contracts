import csv
import os
import time
import duckdb
import yaml
import matplotlib.pyplot as plt
from validator_pydantic import run_pydantic_validation

PARQUET_PATH = "data/raw/yellow_tripdata_2025-03.parquet"
CONTRACT_PATH = "contracts/tlc_yellow_v1.yaml"
SCALES = [10_000, 100_000, 500_000]
TRIALS = 3

os.makedirs("results/figures", exist_ok=True)


def run_duckdb_subset(parquet_path: str, contract_path: str, limit: int):
    with open(contract_path) as f:
        contract = yaml.safe_load(f)

    con = duckdb.connect()
    t0 = time.perf_counter()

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
            END AS error_reason
        FROM (SELECT * FROM '{parquet_path}' LIMIT {limit})
    """)

    res = con.execute("""
        SELECT
            COUNT(*) FILTER (WHERE error_reason IS NULL) AS valid_rows,
            COUNT(*) FILTER (WHERE error_reason IS NOT NULL) AS invalid_rows
        FROM tagged
    """).fetchone()

    elapsed = time.perf_counter() - t0
    con.close()
    return {
        "engine": "duckdb",
        "rows": limit,
        "elapsed_sec": elapsed,
        "valid_rows": res[0],
        "invalid_rows": res[1],
    }


def main():
    rows_out = []
    duck_times, pyd_times, throughputs_duck, throughputs_pyd = [], [], [], []

    for n in SCALES:
        print(f"Benchmarking {n:,} rows ({TRIALS} trials)...")

        d_runs = [run_duckdb_subset(PARQUET_PATH, CONTRACT_PATH, n)["elapsed_sec"] for _ in range(TRIALS)]
        p_runs = [run_pydantic_validation(PARQUET_PATH, limit=n)["elapsed_sec"] for _ in range(TRIALS)]

        d_avg = round(sum(d_runs) / TRIALS, 4)
        p_avg = round(sum(p_runs) / TRIALS, 4)
        speedup = round(p_avg / d_avg, 2) if d_avg > 0 else 0

        d_tp = round(n / d_avg, 0)
        p_tp = round(n / p_avg, 0)

        duck_times.append(d_avg)
        pyd_times.append(p_avg)
        throughputs_duck.append(d_tp)
        throughputs_pyd.append(p_tp)

        rows_out.append(["duckdb", n, d_avg, d_tp, speedup])
        rows_out.append(["pydantic", n, p_avg, p_tp, 1.0])
        print(f"  DuckDB avg: {d_avg}s ({d_tp:,.0f} rows/s) | Pydantic avg: {p_avg}s ({p_tp:,.0f} rows/s) | Speedup: {speedup}x")

    # Save CSV
    csv_path = "results/benchmark_metrics.csv"
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["engine", "rows", "avg_elapsed_sec", "throughput_rows_per_sec", "speedup_vs_pydantic"])
        w.writerows(rows_out)
    print(f"\nSaved metrics to {csv_path}")

    # Figure 1: Latency Comparison
    labels = [f"{n//1000}k" for n in SCALES]
    x = range(len(labels))
    width = 0.35

    plt.figure(figsize=(7, 4.5))
    plt.bar([i - width / 2 for i in x], duck_times, width, label="DuckDB (Vectorized SQL)", color="#1f77b4")
    plt.bar([i + width / 2 for i in x], pyd_times, width, label="Pydantic (Row-by-Row)", color="#ff7f0e")
    plt.xticks(list(x), labels)
    plt.ylabel("Execution Time (seconds)")
    plt.xlabel("Dataset Size (NYC TLC Yellow Taxi Rows)")
    plt.title("Validation Latency: DuckDB vs. Pydantic")
    plt.legend()
    plt.grid(axis="y", linestyle="--", alpha=0.5)
    plt.tight_layout()
    plt.savefig("results/figures/latency_comparison.png", dpi=300)
    plt.close()

    # Figure 2: Throughput Comparison
    plt.figure(figsize=(7, 4.5))
    plt.bar([i - width / 2 for i in x], [t / 1000 for t in throughputs_duck], width, label="DuckDB (Vectorized SQL)", color="#2ca02c")
    plt.bar([i + width / 2 for i in x], [t / 1000 for t in throughputs_pyd], width, label="Pydantic (Row-by-Row)", color="#d62728")
    plt.xticks(list(x), labels)
    plt.ylabel("Throughput (Thousand Rows / Second)")
    plt.xlabel("Dataset Size (NYC TLC Yellow Taxi Rows)")
    plt.title("Validation Throughput: DuckDB vs. Pydantic")
    plt.legend()
    plt.grid(axis="y", linestyle="--", alpha=0.5)
    plt.tight_layout()
    plt.savefig("results/figures/throughput_comparison.png", dpi=300)
    plt.close()

    print("Saved charts to results/figures/latency_comparison.png and throughput_comparison.png")


if __name__ == "__main__":
    main()