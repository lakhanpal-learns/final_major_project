# Task 16 — Independent Data Lake Consumer and Bronze Parquet Ingestion

## Objective
Add the third independent consumer group for `bank.transactions.v1`. It archives original Kafka event values to local Bronze Parquet files without depending on fraud or AML processing.

## Implementation
- `app.services.data_lake_consumer`: independent Kafka consumer group `sentinel-data-lake-v1`, manual offset commits, configurable poll batch size.
- `app.services.data_lake_writer`: writes one Parquet file per topic/partition poll batch, preserving raw event bytes and Kafka topic/partition/offset/timestamp metadata.
- `app.consume_data_lake`: standalone process entry point.
- Default output root: `backend/data/lake/bronze/`.
- Parquet writes use a temporary file and an atomic same-directory link into the final name. An incomplete temporary file is never exposed as a final Parquet file.
- Kafka offsets are committed only after the corresponding partition batch has been written successfully.

## Configuration
- `KAFKA_BOOTSTRAP_SERVERS`
- `KAFKA_TRANSACTION_TOPIC` (default `bank.transactions.v1`)
- `KAFKA_DATA_LAKE_CONSUMER_GROUP_ID` (default `sentinel-data-lake-v1`)
- `DATA_LAKE_CONSUMER_POLL_TIMEOUT_MS` (default `1000`)
- `DATA_LAKE_MAX_POLL_RECORDS` (default `100`)
- `SENTINEL_DATA_LAKE_DIR` (default `data/lake`, relative to the backend working directory)

## Run
From the `backend` directory:

```powershell
python -m app.consume_data_lake
```

The data-lake consumer can run alongside the outbox publisher, fraud consumer, and AML consumer. It uses its own Kafka group and does not connect to PostgreSQL.

## Delivery and recovery semantics
- Kafka automatic commits are disabled.
- A partition's next offset is committed only after its Parquet batch is durably written.
- A deterministic filename suppresses replay of the exact same topic/partition/offset-range batch.
- This is at-least-once delivery across Kafka and local files, not a claim of exactly-once delivery. If a replay arrives with a different batch boundary, overlapping source offsets can be archived again. Downstream Silver processing must deduplicate on `(source_topic, source_partition, source_offset)`.
- Kafka retention remains finite; PostgreSQL remains the operational source of truth.

## Scope and limitations
- Task 16 implements Bronze ingestion only. Silver/Gold transformations, compaction, retention, and historical backfills are separate tasks.
- Raw event bytes are preserved; the data-lake writer does not parse or modify labels or transaction fields.
- Local disk availability and backup remain operator responsibilities.
