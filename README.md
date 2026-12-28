# Universal Shift-Left Data Contract & Quarantine Gatekeeper

A high-performance, multi-dataset **shift-left data quality gatekeeper** built with **DuckDB**, **Pydantic**, and **Streamlit**. It validates incoming **Parquet, CSV, and JSONL** datasets against declarative **YAML data contracts** before they reach downstream analytics or ML pipelines—automatically isolating malformed rows into a quarantine sink while preserving clean records with zero silent failures.

Checkout my project here: [![Streamlit App](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://shift-left-tlc-contracts-zvpgvdgyghjyybmfdja3xm.streamlit.app/)
---

## Key Features

- **Vectorized SQL Contract Engine (DuckDB):** Evaluates schema conformance, `non_null`, `non_negative`, numeric `ranges`, and type integrity directly inside DuckDB at millions of rows per second.
- **Declarative YAML Contracts:** Decouples validation rules from application code (`contracts/*.yaml`), supporting both domain-specific benchmarks and custom user uploads.
- **Automated Quarantine & Replay:** Routes failing rows with explicit violation reasons into quarantine instead of crashing the entire ingestion pipeline, paired with `src/replay_quarantine.py` for remediation workflows.
- **Benchmarking Suite:** Includes side-by-side validation benchmarking (`src/benchmark.py`) comparing vectorized DuckDB execution against row-by-row Pydantic validation (`src/validator_pydantic.py`).
- **Lazy Dataset Registry:** Automatically downloads or synthesizes benchmark datasets into `data/raw/` on demand (`src/presets.py`) with timeout protection, `User-Agent` headers, and graceful error handling.
- **Interactive Streamlit UI:** Supports one-click preset benchmarks as well as arbitrary **CSV / Parquet / JSON** file uploads.

---

## Supported Benchmark Presets

| Dataset Preset | Format | Approx. Scale | Contract | Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **NYC Yellow Taxi (Mar 2025)** | Parquet | 4.14M rows | `contracts/tlc_yellow_v1.yaml` | Real-world schema drift & fare/distance anomalies |
| **NYC Green Taxi (Jan 2024)** | Parquet | 56k rows | `contracts/green_taxi_v1.yaml` | Domain-specific trip & fare validation |
| **Dutch Train Services** | Parquet | 381k rows | `contracts/dutch_trains_v1.yaml` | Public transit timetable records |
| **Flights 200k (UW Mosaic)** | Parquet | 231k rows | `contracts/flights_200k_v1.yaml` | Clean control benchmark (0% false-positive check) |
| **Flights 10M (UW Mosaic)** | Parquet | 10M rows | `contracts/flights_10m_v1.yaml` | High-scale vectorized stress test |
| **Synthetic Dirty CSV** | CSV | 100k rows | `contracts/dirty_csv_v1.yaml` | Late-file type corruption past DuckDB's 20,480-row sniff window |
| **Hugging Face Dolly 15k** | JSONL | 15k rows | `contracts/hf_dolly_v1.yaml` | NLP / instruction-tuning JSONL ingestion |
| **TPC-H `lineitem` (SF0.1)** | Parquet | 600k rows | `contracts/tpch_lineitem_v1.yaml` | Locally generated via DuckDB `dbgen(sf=0.1)` |
| **Custom Upload** | CSV / Parquet / JSON | Any | `contracts/generic_template.yaml` (or custom) | Supports external datasets such as LDBC SNB shards |

---

## Repository Structure

```text
shift-left-tlc-contracts/
├── app.py                        # Streamlit web application & interactive gatekeeper UI
├── contracts/                    # Declarative YAML data contracts
│   ├── dirty_csv_v1.yaml
│   ├── dutch_trains_v1.yaml
│   ├── flights_10m_v1.yaml
│   ├── flights_200k_v1.yaml
│   ├── generic_template.yaml
│   ├── green_taxi_v1.yaml
│   ├── hf_dolly_v1.yaml
│   ├── ldbc_comment_v1.yaml
│   ├── tlc_yellow_v1.yaml
│   └── tpch_lineitem_v1.yaml
├── src/
│   ├── presets.py                # Lazy dataset downloader, dirty CSV & TPC-H generators
│   ├── validator_duckdb.py       # Vectorized DuckDB contract validation engine
│   ├── validator_pydantic.py     # Row-level Pydantic baseline validator
│   ├── benchmark.py              # Throughput & latency benchmark runner
│   └── replay_quarantine.py      # Quarantine inspection & replay utilities
├── results/                      # Saved benchmark outputs
├── Dockerfile                    # Containerized deployment setup
├── .dockerignore
├── .gitignore
├── requirements.txt
└── README.md
```

---

## Quick Start

### 1. Local Installation

```bash
git clone [https://github.com/Mohana-Vicharapu/shift-left-tlc-contracts.git](https://github.com/Mohana-Vicharapu/shift-left-tlc-contracts.git)
cd shift-left-tlc-contracts

python -m venv .venv
source .venv/bin/activate        # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Run the Streamlit App

```bash
streamlit run app.py
```

Open the local URL shown in your terminal, pick a **Benchmark Preset Dataset** from the sidebar (or upload your own CSV/Parquet/JSON file), and inspect valid vs. quarantined records.

### 3. Run Benchmarks (Optional)

```bash
python src/benchmark.py
```

### 4. Run with Docker

```bash
docker build -t shift-left-gatekeeper .
docker run -p 8501:8501 shift-left-gatekeeper
```

---

## Writing a Custom YAML Contract

Create a new file in `contracts/` using `generic_template.yaml` as a starting point:

```yaml
contract_name: my_dataset
version: "1.0.0"
owner: data-platform-team
description: Declarative quality rules for custom ingestion.
required_columns:
  - id
  - amount
  - created_at
rules:
  non_null:
    - id
    - created_at
  non_negative:
    - amount
  ranges:
    amount: [0, 100000]
```

---

## License

This project is intended for academic, benchmarking, and data engineering research use.
