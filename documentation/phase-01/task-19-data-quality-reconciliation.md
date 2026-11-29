# Task 19 — Data Lake Quality and Reconciliation

## Run
From the backend directory:

    python -m app.check_data_quality

## Configuration
- SENTINEL_BRONZE_DIR (default data/lake/bronze)
- SENTINEL_SILVER_DIR (default data/lake/silver)
- SENTINEL_QUARANTINE_DIR (default data/lake/quarantine)
- SENTINEL_GOLD_DIR (default data/lake/gold)
- SENTINEL_DATA_QUALITY_REPORT (default data/lake/data_quality_report.json)

## Checks
- Detect duplicate source coordinates in Bronze and Silver using (topic, partition, offset).
- Confirm every unique Bronze coordinate exists in exactly one of Silver or Quarantine.
- Reconcile Gold daily and channel transaction counts and amounts against COMPLETED Silver events, grouped by currency (and channel for channel aggregates).
- Reconcile Gold incoming/outgoing account activity counts and amounts against COMPLETED Silver events.

The CLI writes a JSON report and exits with code 1 when any check fails. This verifies only the local files inspected; it does not prove completeness of Kafka data before Bronze ingestion or production reliability.
