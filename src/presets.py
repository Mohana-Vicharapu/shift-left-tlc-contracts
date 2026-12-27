import os
import random
import urllib.request
import duckdb

PRESETS = {
    "NYC Yellow Taxi (Mar 2025 — 4.14M rows)": {
        "key": "tlc_yellow",
        "kind": "url",
        "filename": "yellow_tripdata_2025-03.parquet",
        "local_path": "data/raw/yellow_tripdata_2025-03.parquet",
        "url": "https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_2025-03.parquet",
        "contract_path": "contracts/tlc_yellow_v1.yaml",
    },
    "NYC Green Taxi (Jan 2024 — 56k rows)": {
        "key": "tlc_green",
        "kind": "url",
        "filename": "green_tripdata_2024-01.parquet",
        "local_path": "data/raw/green_tripdata_2024-01.parquet",
        "url": "https://d37ci6vzurychx.cloudfront.net/trip-data/green_tripdata_2024-01.parquet",
        "contract_path": "contracts/green_taxi_v1.yaml",
    },
    "Dutch Train Services (381k rows)": {
        "key": "dutch_trains",
        "kind": "url",
        "filename": "train_services.parquet",
        "local_path": "data/raw/train_services.parquet",
        "url": "https://blobs.duckdb.org/train_services.parquet",
        "contract_path": "contracts/dutch_trains_v1.yaml",
    },
    "Flights 200k (UW Mosaic — 231k rows)": {
        "key": "flights_200k",
        "kind": "url",
        "filename": "flights-200k.parquet",
        "local_path": "data/raw/flights-200k.parquet",
        "url": "https://idl.uw.edu/mosaic-datasets/data/flights-200k.parquet",
        "contract_path": "contracts/flights_200k_v1.yaml",
    },
    "Synthetic Dirty CSV (100k rows — Type Errors)": {
        "key": "dirty_csv",
        "kind": "dirty_csv",
        "filename": "synthetic_dirty_orders.csv",
        "local_path": "data/raw/synthetic_dirty_orders.csv",
        "contract_path": "contracts/dirty_csv_v1.yaml",
    },
    "Hugging Face Dolly 15k (NLP JSONL)": {
        "key": "hf_dolly_15k",
        "kind": "url",
        "filename": "databricks-dolly-15k.jsonl",
        "local_path": "data/raw/databricks-dolly-15k.jsonl",
        "url": "https://huggingface.co/datasets/databricks/databricks-dolly-15k/resolve/main/databricks-dolly-15k.jsonl",
        "contract_path": "contracts/hf_dolly_v1.yaml",
    },
    "⚠️ Flights 10M (Heavy Stress Test — 10M rows)": {
        "key": "flights_10m",
        "kind": "url",
        "filename": "flights-10m.parquet",
        "local_path": "data/raw/flights-10m.parquet",
        "url": "https://idl.uw.edu/mosaic-datasets/data/flights-10m.parquet",
        "contract_path": "contracts/flights_10m_v1.yaml",
    },
    "⚠️ TPC-H lineitem SF0.1 (600k rows — DuckDB dbgen)": {
        "key": "tpch_sf01",
        "kind": "tpch",
        "sf": 0.1,
        "filename": "tpch_lineitem_sf01.parquet",
        "local_path": "data/raw/tpch_lineitem_sf01.parquet",
        "contract_path": "contracts/tpch_lineitem_v1.yaml",
    },
}


def _generate_dirty_csv(path: str, n_rows: int = 100_000) -> None:
    """Create a CSV with late-file type corruption past DuckDB's 20,480-row sniff window."""
    random.seed(42)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("order_id,customer_name,qty,unit_price,status\n")
        for i in range(1, n_rows + 1):
            name = f"Customer_{i % 5000}"
            qty = str(random.randint(1, 20))
            price = f"{random.uniform(5.0, 250.0):.2f}"
            status = random.choice(["PAID", "SHIPPED", "PENDING"])

            if i > 25_000 and i % 197 == 0:
                qty = random.choice(["two", "N/A", "err"])
            if i % 311 == 0:
                price = f"{-random.uniform(1.0, 50.0):.2f}"
            if i % 409 == 0:
                name = ""
            f.write(f"{i},{name},{qty},{price},{status}\n")


def _generate_tpch_lineitem(path: str, sf: float = 0.1) -> None:
    """Generate TPC-H lineitem locally using DuckDB's built-in tpch extension."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = duckdb.connect()
    con.execute("INSTALL tpch; LOAD tpch;")
    con.execute(f"CALL dbgen(sf={sf});")
    con.execute(f"COPY lineitem TO '{path}' (FORMAT PARQUET);")
    con.close()


def ensure_preset_ready(preset_name: str) -> str:
    """Lazily download or generate the selected preset dataset into data/raw/."""
    info = PRESETS[preset_name]
    path = info["local_path"]
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        kind = info["kind"]
        try:
            if kind == "url":
                req = urllib.request.Request(
                    info["url"],
                    headers={"User-Agent": "Mozilla/5.0"}
                )
                with urllib.request.urlopen(req, timeout=60) as resp, open(path, "wb") as out:
                    out.write(resp.read())
            elif kind == "dirty_csv":
                _generate_dirty_csv(path)
            elif kind == "tpch":
                _generate_tpch_lineitem(path, sf=info.get("sf", 0.1))
        except Exception as e:
            if os.path.exists(path):
                os.remove(path)
            raise RuntimeError(
                f"Could not fetch {info['filename']} ({e}). Try uploading the file manually."
            )
    return path
