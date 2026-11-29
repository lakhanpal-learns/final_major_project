# Task 20 — Data Lake Operational Monitoring and Recovery

## Operational status

Run from the backend directory:

    python -m app.data_lake_status

The status report includes:
- Parquet file count, row count, total bytes, and latest file modification time for Bronze, Silver, Quarantine, and Gold.
- Per-topic/partition row counts and observed minimum/maximum source offsets in Bronze, Silver, and Quarantine.
- Duplicate source-coordinate checks.
- Bronze-to-Silver/Quarantine coverage and required Gold output presence.
- Explicit Kafka fields marked `NOT_CHECKED` and `NOT_MEASURED`.

A `HEALTHY` result means the inspected local files pass these checks. It does not prove Kafka broker health, consumer-group lag, or that all Kafka events ever produced reached Bronze.

## Safe recovery

Run from the backend directory:

    python -m app.recover_data_lake

Recovery runs in this order:
1. Reprocess Bronze files into Silver and Quarantine.
2. Existing complete Silver/Quarantine output pairs are skipped by the existing processor.
3. Rebuild all Gold aggregates from Silver.
4. Run cross-layer reconciliation and write `data/lake/data_quality_report.json`.

Bronze source files are preserved. The command does not delete or overwrite incomplete Silver/Quarantine pairs; the existing processor fails closed when only one member of a pair exists. Investigate and back up those files before any manual repair.

## Kafka restart recovery

The Bronze consumer uses manual commits and commits each partition only after its Parquet batch has been written. If the process stops before the commit, Kafka can redeliver those records. The writer's deterministic filename suppresses an exact replay of the same batch. Different batch boundaries can still overlap, so Silver deduplicates by `(source_topic, source_partition, source_offset)`.

Restart the existing consumer with:

    python -m app.consume_data_lake

Kafka retention is finite; this local replay design cannot recover records that have expired from Kafka and were never written to Bronze. PostgreSQL remains the operational source of truth.

## Configuration

The status and recovery commands honor:
- `SENTINEL_BRONZE_DIR`
- `SENTINEL_SILVER_DIR`
- `SENTINEL_QUARANTINE_DIR`
- `SENTINEL_GOLD_DIR`
- `SENTINEL_DATA_QUALITY_REPORT` (recovery report path)

These are local filesystem operations. No new infrastructure is introduced.
