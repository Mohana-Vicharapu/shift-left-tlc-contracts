import time
import tracemalloc
from datetime import datetime
from typing import Optional
import duckdb
from pydantic import BaseModel, Field, model_validator

class TripContract(BaseModel):
    VendorID: Optional[int] = None
    tpep_pickup_datetime: datetime
    tpep_dropoff_datetime: datetime
    passenger_count: Optional[int] = Field(default=None, ge=1)
    trip_distance: float = Field(ge=0.01)
    RatecodeID: Optional[int] = None
    fare_amount: float = Field(ge=0.01)
    total_amount: float

    @model_validator(mode="after")
    def check_business_rules(self):
        if self.tpep_dropoff_datetime < self.tpep_pickup_datetime:
            raise ValueError("NEGATIVE_DURATION")
        if self.passenger_count is None:
            raise ValueError("INVALID_PASSENGER_COUNT")
        if self.RatecodeID is None or self.RatecodeID not in (1, 2, 3, 4, 5, 6):
            raise ValueError("INVALID_RATE_CODE")
        return self

def run_pydantic_validation(parquet_path: str, limit: int = 100_000):
    con = duckdb.connect()
    rows = con.execute(f"""
        SELECT VendorID, tpep_pickup_datetime, tpep_dropoff_datetime,
               passenger_count, trip_distance, RatecodeID,
               fare_amount, total_amount
        FROM '{parquet_path}'
        LIMIT {limit}
    """).fetchall()
    cols = ["VendorID", "tpep_pickup_datetime", "tpep_dropoff_datetime",
            "passenger_count", "trip_distance", "RatecodeID",
            "fare_amount", "total_amount"]

    tracemalloc.start()
    t0 = time.perf_counter()

    valid_count = 0
    invalid_count = 0
    for r in rows:
        record = dict(zip(cols, r))
        try:
            TripContract(**record)
            valid_count += 1
        except Exception:
            invalid_count += 1

    elapsed = time.perf_counter() - t0
    _, peak_mem = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    return {
        "engine": "pydantic",
        "rows": limit,
        "elapsed_sec": round(elapsed, 4),
        "peak_py_mem_mb": round(peak_mem / (1024 * 1024), 2),
        "valid_rows": valid_count,
        "invalid_rows": invalid_count
    }

if __name__ == "__main__":
    print(run_pydantic_validation("data/raw/yellow_tripdata_2025-03.parquet", limit=100_000))