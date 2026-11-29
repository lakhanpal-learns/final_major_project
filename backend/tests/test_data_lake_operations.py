import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from app.services.data_lake_operations import inspect_data_lake, recover_data_lake
from app.services.data_lake_writer import BRONZE_SCHEMA
from app.services.silver_processor import SILVER_SCHEMA, QUARANTINE_SCHEMA
from app.services.gold_analytics import DAILY_SCHEMA, CHANNEL_SCHEMA, ACCOUNT_SCHEMA


def _write(path: Path, rows, schema):
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), path)


def _fixture_lake(root: Path):
    bronze = root / "bronze"
    silver = root / "silver"
    quarantine = root / "quarantine"
    gold = root / "gold"
    timestamp = datetime(2026, 11, 29, 5, 30, tzinfo=timezone.utc)
    event = {
        "event_id": "event-1", "event_type": "bank.transaction.created.v1",
        "event_version": 1, "occurred_at_utc": timestamp,
        "transaction_id": "txn-1", "sender_account_id": "ACC1",
        "receiver_account_id": "ACC2", "amount": Decimal("100.00"), "currency": "INR",
        "transaction_type": "TRANSFER", "channel": "UPI", "status": "COMPLETED",
        "transaction_timestamp_utc": timestamp, "source_topic": "bank.transactions.v1",
        "source_partition": 0, "source_offset": 7, "kafka_timestamp_ms": 1795930200000,
        "ingested_at_utc": timestamp,
    }
    _write(bronze / "topic=bank.transactions.v1" / "partition=0" / "ingest_date=2026-11-29" / "batch-00000000000000000007-00000000000000000007.parquet", [{
        "source_topic": "bank.transactions.v1", "source_partition": 0,
        "source_offset": 7, "kafka_timestamp_ms": 1795930200000,
        "ingested_at_utc": timestamp, "raw_value": b'{"event_id":"event-1"}',
    }], BRONZE_SCHEMA)
    _write(silver / "topic=bank.transactions.v1" / "partition=0" / "ingest_date=2026-11-29" / "silver-batch-00000000000000000007-00000000000000000007.parquet", [event], SILVER_SCHEMA)
    _write(quarantine / "topic=bank.transactions.v1" / "partition=0" / "ingest_date=2026-11-29" / "quarantine-batch-00000000000000000007-00000000000000000007.parquet", [], QUARANTINE_SCHEMA)
    _write(gold / "daily_transactions.parquet", [{
        "transaction_date_utc": timestamp.date(), "transaction_count": 1,
        "total_amount": Decimal("100.00"), "average_amount": Decimal("100.000000"),
        "minimum_amount": Decimal("100.00"), "maximum_amount": Decimal("100.00"), "currency": "INR",
    }], DAILY_SCHEMA)
    _write(gold / "channel_transactions.parquet", [{
        "transaction_date_utc": timestamp.date(), "channel": "UPI", "currency": "INR",
        "transaction_count": 1, "total_amount": Decimal("100.00"), "average_amount": Decimal("100.000000"),
    }], CHANNEL_SCHEMA)
    _write(gold / "account_activity.parquet", [
        {"account_id": "ACC1", "direction": "OUTGOING", "transaction_count": 1,
         "total_amount": Decimal("100.00"), "average_amount": Decimal("100.000000"), "currency": "INR"},
        {"account_id": "ACC2", "direction": "INCOMING", "transaction_count": 1,
         "total_amount": Decimal("100.00"), "average_amount": Decimal("100.000000"), "currency": "INR"},
    ], ACCOUNT_SCHEMA)
    return bronze, silver, quarantine, gold


def test_status_reports_healthy_layers_and_partition_offsets(tmp_path):
    paths = _fixture_lake(tmp_path)
    report = inspect_data_lake(*paths)

    assert report["status"] == "HEALTHY"
    assert report["layers"]["bronze"]["rows"] == 1
    assert report["layers"]["silver"]["rows"] == 1
    assert report["partition_progress"][0]["bronze"]["max_offset"] == 7
    assert report["partition_progress"][0]["silver"]["max_offset"] == 7
    assert report["kafka"]["consumer_group_lag"] == "NOT_MEASURED"


def test_status_reports_degraded_when_bronze_record_is_not_processed(tmp_path):
    paths = _fixture_lake(tmp_path)
    # Remove the original processed record, then leave an empty Silver file.
    for existing in paths[1].rglob("*.parquet"):
        existing.unlink()
    _write(paths[1] / "silver.parquet", [], SILVER_SCHEMA)

    report = inspect_data_lake(*paths)

    assert report["status"] == "DEGRADED"
    coverage = next(item for item in report["checks"] if item["name"] == "bronze_output_coverage")
    assert coverage["details"]["not_yet_processed"] == 1


def test_status_reports_degraded_when_a_gold_output_is_missing(tmp_path):
    paths = _fixture_lake(tmp_path)
    (paths[3] / "channel_transactions.parquet").unlink()

    report = inspect_data_lake(*paths)

    assert report["status"] == "DEGRADED"
    assert "channel_transactions.parquet" not in report["gold_outputs_present"]


def test_recovery_replays_layers_and_writes_reconciliation_report(tmp_path):
    paths = _fixture_lake(tmp_path)
    report_path = tmp_path / "data_quality_report.json"

    result = recover_data_lake(*paths, report_path=report_path)

    assert result["status"] == "PASS"
    assert result["silver_reprocessing"]["files_skipped"] == 1
    assert result["gold_rebuild"]["completed_transactions_aggregated"] == 1
    assert json.loads(report_path.read_text())["status"] == "PASS"
    assert result["recovery_policy"]["automatic_file_deletion"] is False
