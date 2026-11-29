# Task 17 — Silver Layer Validation and Deduplication

## Objective
Transform immutable Bronze Kafka records into typed, query-friendly Silver Parquet data. Bronze remains unchanged.

## Implementation
- Validate records against the same strict versioned Pydantic event contract used by the Fraud consumer.
- Normalize event and transaction timestamps to UTC, currency codes to uppercase, and amounts to fixed-precision decimals.
- Preserve Kafka topic, partition, offset, Kafka timestamp, and ingest timestamp.
- Deduplicate using (source_topic, source_partition, source_offset).
- Write invalid records to a separate Quarantine Parquet layer with original bytes and validation error.
- Use deterministic output names to make completed source-file reruns idempotent.

## Run
From backend:
    python -m app.process_silver

## Output
- data/lake/silver/
- data/lake/quarantine/

## Configuration
- SENTINEL_BRONZE_DIR (default data/lake/bronze)
- SENTINEL_SILVER_DIR (default data/lake/silver)
- SENTINEL_QUARANTINE_DIR (default data/lake/quarantine)

## Semantics and limitations
- Bronze files are read-only.
- Invalid records are quarantined, not silently discarded.
- Deduplication uses Kafka source coordinates, not event or transaction ID.
- Processing is batch-oriented and local-filesystem based, not streaming.
- A crash between Silver and Quarantine writes leaves an incomplete output pair; the next run fails closed for manual inspection.
- This is an academic local pipeline, not a production-grade governed lakehouse.
