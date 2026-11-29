"""Build analytics-ready Gold aggregates from validated Silver transaction events."""
from __future__ import annotations

import os
import tempfile
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq


DAILY_SCHEMA = pa.schema([
    pa.field("transaction_date_utc", pa.date32(), nullable=False),
    pa.field("transaction_count", pa.int64(), nullable=False),
    pa.field("total_amount", pa.decimal128(24, 2), nullable=False),
    pa.field("average_amount", pa.decimal128(24, 6), nullable=False),
    pa.field("minimum_amount", pa.decimal128(18, 2), nullable=False),
    pa.field("maximum_amount", pa.decimal128(18, 2), nullable=False),
    pa.field("currency", pa.string(), nullable=False),
])
CHANNEL_SCHEMA = pa.schema([
    pa.field("transaction_date_utc", pa.date32(), nullable=False),
    pa.field("channel", pa.string(), nullable=False),
    pa.field("currency", pa.string(), nullable=False),
    pa.field("transaction_count", pa.int64(), nullable=False),
    pa.field("total_amount", pa.decimal128(24, 2), nullable=False),
    pa.field("average_amount", pa.decimal128(24, 6), nullable=False),
])
ACCOUNT_SCHEMA = pa.schema([
    pa.field("account_id", pa.string(), nullable=False),
    pa.field("direction", pa.string(), nullable=False),
    pa.field("transaction_count", pa.int64(), nullable=False),
    pa.field("total_amount", pa.decimal128(24, 2), nullable=False),
    pa.field("average_amount", pa.decimal128(24, 6), nullable=False),
    pa.field("currency", pa.string(), nullable=False),
])


def _average(total: Decimal, count: int) -> Decimal:
    """Return an average at the Gold schema's six-decimal precision."""
    return (total / count).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def _atomic_write(table: pa.Table, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".gold-", suffix=".tmp", dir=target.parent)
    os.close(fd)
    temp = Path(name)
    try:
        pq.write_table(table, temp, compression="zstd")
        with temp.open("r+b") as handle:
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
    except Exception:
        temp.unlink(missing_ok=True)
        raise


def _read_silver(silver_root: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in sorted(silver_root.rglob("*.parquet")):
        table = pq.read_table(path)
        required = {
            "transaction_id", "sender_account_id", "receiver_account_id", "amount",
            "currency", "channel", "status", "transaction_timestamp_utc",
            "source_topic", "source_partition", "source_offset",
        }
        missing = required - set(table.column_names)
        if missing:
            raise ValueError(f"Silver file {path} missing required columns: {sorted(missing)}")
        rows.extend(table.to_pylist())
    return rows


def build_gold(silver_root: str | Path, gold_root: str | Path) -> dict[str, Any]:
    """Rebuild deterministic Gold aggregate snapshots from all Silver files."""
    silver = Path(silver_root)
    gold = Path(gold_root)
    if not silver.exists():
        raise FileNotFoundError(f"Silver directory does not exist: {silver}")

    rows = _read_silver(silver)
    # Defend against accidental repeated source positions across Silver files.
    unique: dict[tuple[str, int, int], dict[str, Any]] = {}
    for row in rows:
        key = (str(row["source_topic"]), int(row["source_partition"]), int(row["source_offset"]))
        unique.setdefault(key, row)
    records = list(unique.values())

    daily: dict[tuple[date, str], list[Decimal]] = defaultdict(list)
    channel: dict[tuple[date, str, str], list[Decimal]] = defaultdict(list)
    accounts: dict[tuple[str, str, str], list[Decimal]] = defaultdict(list)

    for row in records:
        if row["status"] != "COMPLETED":
            continue
        timestamp = row["transaction_timestamp_utc"]
        if timestamp.tzinfo is None:
            raise ValueError(f"transaction timestamp must be timezone-aware: {row['transaction_id']}")
        day = timestamp.astimezone(timezone.utc).date()
        currency = str(row["currency"]).upper()
        amount = Decimal(row["amount"])
        daily[(day, currency)].append(amount)
        channel[(day, str(row["channel"]), currency)].append(amount)
        accounts[(str(row["sender_account_id"]), "OUTGOING", currency)].append(amount)
        accounts[(str(row["receiver_account_id"]), "INCOMING", currency)].append(amount)

    daily_rows = []
    for (day, currency), amounts in sorted(daily.items()):
        total = sum(amounts, Decimal("0"))
        daily_rows.append({
            "transaction_date_utc": day, "transaction_count": len(amounts),
            "total_amount": total, "average_amount": _average(total, len(amounts)),
            "minimum_amount": min(amounts), "maximum_amount": max(amounts), "currency": currency,
        })

    channel_rows = []
    for (day, name, currency), amounts in sorted(channel.items()):
        total = sum(amounts, Decimal("0"))
        channel_rows.append({
            "transaction_date_utc": day, "channel": name, "currency": currency,
            "transaction_count": len(amounts), "total_amount": total,
            "average_amount": _average(total, len(amounts)),
        })

    account_rows = []
    for (account_id, direction, currency), amounts in sorted(accounts.items()):
        total = sum(amounts, Decimal("0"))
        account_rows.append({
            "account_id": account_id, "direction": direction, "currency": currency,
            "transaction_count": len(amounts), "total_amount": total,
            "average_amount": _average(total, len(amounts)),
        })

    outputs = {
        "daily_transactions": (daily_rows, DAILY_SCHEMA),
        "channel_transactions": (channel_rows, CHANNEL_SCHEMA),
        "account_activity": (account_rows, ACCOUNT_SCHEMA),
    }
    for name, (data, schema) in outputs.items():
        _atomic_write(pa.Table.from_pylist(data, schema=schema), gold / f"{name}.parquet")

    return {
        "silver_rows_read": len(rows),
        "unique_source_records": len(records),
        "completed_transactions_aggregated": sum(
            1 for row in records if row["status"] == "COMPLETED"
        ),
        "duplicate_source_records_ignored": len(rows) - len(records),
        "daily_aggregate_rows": len(daily_rows),
        "channel_aggregate_rows": len(channel_rows),
        "account_activity_rows": len(account_rows),
        "gold_files": [str(gold / f"{name}.parquet") for name in outputs],
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
    }
