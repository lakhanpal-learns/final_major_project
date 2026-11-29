# Task 21 — Data Lake API Integration

## Objective

Expose the local Parquet data lake's operational status and reconciliation results through the Sentinel FastAPI service. The API is read-only: it does not ingest, transform, rebuild, or delete data.

## Endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/data-lake/status` | Live Bronze/Silver/Quarantine/Gold file statistics, partition offset progress, coverage checks, and explicit Kafka measurement limitations |
| GET | `/data-lake/quality` | Run read-only cross-layer reconciliation and return the current report |
| GET | `/data-lake/recovery-policy` | Show the safe recovery sequence and operator-invoked recovery command |

All endpoints are documented in Swagger at `/docs`.

## Configuration

The API uses the same environment variables and defaults as the data-lake CLI tools:

- `SENTINEL_BRONZE_DIR`
- `SENTINEL_SILVER_DIR`
- `SENTINEL_QUARANTINE_DIR`
- `SENTINEL_GOLD_DIR`

If unset, paths resolve under `backend/data/lake/`.

## Safety and limitations

- Status and quality endpoints read local Parquet files. They do not query Kafka.
- Kafka broker connectivity remains `NOT_CHECKED`; consumer lag remains `NOT_MEASURED`.
- The quality endpoint computes a fresh reconciliation response and does not write a report file.
- Recovery is intentionally not exposed as an unauthenticated HTTP action. It can rewrite derived Silver and Gold outputs, so an operator must run `python -m app.recover_data_lake` from the backend directory.
- Recovery preserves Bronze, skips complete Silver/Quarantine output pairs, fails closed on incomplete pairs, and does not automatically delete files.
- These endpoints report local synthetic-project data and are not a production security or availability guarantee.

## Local verification

From `backend/`:

```powershell
python -m pytest
uvicorn app.main:app --reload
```

Then call:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/data-lake/status
Invoke-RestMethod http://127.0.0.1:8000/data-lake/quality
Invoke-RestMethod http://127.0.0.1:8000/data-lake/recovery-policy
```

Inspect the same endpoints in Swagger: `http://127.0.0.1:8000/docs`.

Task 21 is complete only after the local test suite and all three HTTP endpoints have been exercised successfully.
