import time
import duckdb

RAW_PATH = "data/raw/yellow_tripdata_2025-03.parquet"
QUARANTINE_PATH = "data/quarantine/quarantine_trips.parquet"


def benchmark_replay():
    con = duckdb.connect()

    # Scenario: Contract v2 relaxes passenger_count to allow NULL/0 (common in real TLC records)
    # 1. Measure FULL re-run from raw 4.14M-row file
    t0 = time.perf_counter()
    full_recovered = con.execute(f"""
        SELECT COUNT(*)
        FROM '{RAW_PATH}'
        WHERE tpep_pickup_datetime IS NOT NULL
          AND tpep_dropoff_datetime IS NOT NULL
          AND tpep_dropoff_datetime >= tpep_pickup_datetime
          AND fare_amount >= 0.01
          AND trip_distance >= 0.01
          AND RatecodeID IN (1, 2, 3, 4, 5, 6)
    """).fetchone()[0]
    full_sec = time.perf_counter() - t0

    # 2. Measure TARGETED replay from quarantine_trips.parquet only
    t1 = time.perf_counter()
    replayed_rows = con.execute(f"""
        SELECT COUNT(*)
        FROM '{QUARANTINE_PATH}'
        WHERE error_reason = 'INVALID_PASSENGER_COUNT'
          AND fare_amount >= 0.01
          AND trip_distance >= 0.01
          AND RatecodeID IN (1, 2, 3, 4, 5, 6)
          AND tpep_dropoff_datetime >= tpep_pickup_datetime
    """).fetchone()[0]
    replay_sec = time.perf_counter() - t1

    total_quarantine = con.execute(f"SELECT COUNT(*) FROM '{QUARANTINE_PATH}'").fetchone()[0]
    total_raw = con.execute(f"SELECT COUNT(*) FROM '{RAW_PATH}'").fetchone()[0]

    print(f"Total raw rows:        {total_raw:,}")
    print(f"Total quarantine rows: {total_quarantine:,}")
    print(f"Recovered via replay:  {replayed_rows:,}")
    print(f"Full re-run time:      {full_sec:.4f}s")
    print(f"Targeted replay time:  {replay_sec:.4f}s")
    print(f"Replay speedup:        {full_sec / replay_sec:.2f}x")
    con.close()


if __name__ == "__main__":
    benchmark_replay()