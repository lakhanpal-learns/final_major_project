from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq
from app.services.gold_analytics import DAILY_SCHEMA, CHANNEL_SCHEMA, ACCOUNT_SCHEMA, build_gold


def write_silver(path: Path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    schema = pa.schema([
        pa.field("transaction_id", pa.string()),
        pa.field("sender_account_id", pa.string()),
        pa.field("receiver_account_id", pa.string()),
        pa.field("amount", pa.decimal128(18, 2)),
        pa.field("currency", pa.string()),
        pa.field("channel", pa.string()),
        pa.field("status", pa.string()),
        pa.field("transaction_timestamp_utc", pa.timestamp("us", tz="UTC")),
        pa.field("source_topic", pa.string()),
        pa.field("source_partition", pa.int32()),
        pa.field("source_offset", pa.int64()),
    ])
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), path)


def row(txn, amount, channel, offset, sender="A1", receiver="A2"):
    return {
        "transaction_id": txn, "sender_account_id": sender, "receiver_account_id": receiver,
        "amount": Decimal(amount), "currency": "INR", "channel": channel, "status": "COMPLETED",
        "transaction_timestamp_utc": datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc),
        "source_topic": "bank.transactions.v1", "source_partition": 0, "source_offset": offset,
    }


def test_gold_daily_channel_and_account_aggregates(tmp_path):
    silver = tmp_path / "silver"
    write_silver(silver / "part-0.parquet", [row("t1", "100.00", "UPI", 1), row("t2", "250.00", "IMPS", 2)])
    result = build_gold(silver, tmp_path / "gold")
    assert result["completed_transactions_aggregated"] == 2
    assert result["daily_aggregate_rows"] == 1
    assert result["channel_aggregate_rows"] == 2
    assert result["account_activity_rows"] == 2
    daily = pq.read_table(tmp_path / "gold/daily_transactions.parquet").to_pylist()[0]
    assert daily["transaction_count"] == 2
    assert daily["total_amount"] == Decimal("350.00")
    assert daily["average_amount"] == Decimal("175.000000")


def test_gold_deduplicates_source_coordinates_across_silver_files(tmp_path):
    silver = tmp_path / "silver"
    write_silver(silver / "a.parquet", [row("t1", "100.00", "UPI", 1)])
    write_silver(silver / "b.parquet", [row("duplicate", "900.00", "UPI", 1)])
    result = build_gold(silver, tmp_path / "gold")
    assert result["unique_source_records"] == 1
    assert result["duplicate_source_records_ignored"] == 1
    assert result["completed_transactions_aggregated"] == 1


def test_gold_outputs_are_rebuilt_deterministically(tmp_path):
    silver = tmp_path / "silver"
    write_silver(silver / "part.parquet", [row("t1", "100.00", "UPI", 1)])
    first = build_gold(silver, tmp_path / "gold")
    second = build_gold(silver, tmp_path / "gold")
    assert first["completed_transactions_aggregated"] == second["completed_transactions_aggregated"] == 1
    assert pq.read_table(tmp_path / "gold/daily_transactions.parquet").num_rows == 1
