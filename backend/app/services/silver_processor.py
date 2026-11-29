"""Bronze-to-Silver validation, normalization, and source-offset deduplication."""
from __future__ import annotations
import os, tempfile
from datetime import timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
import pyarrow as pa
import pyarrow.parquet as pq
from app.models.events import TransactionCreatedEvent

SILVER_SCHEMA = pa.schema([
    pa.field("event_id", pa.string(), nullable=False),
    pa.field("event_type", pa.string(), nullable=False),
    pa.field("event_version", pa.int16(), nullable=False),
    pa.field("occurred_at_utc", pa.timestamp("us", tz="UTC"), nullable=False),
    pa.field("transaction_id", pa.string(), nullable=False),
    pa.field("sender_account_id", pa.string(), nullable=False),
    pa.field("receiver_account_id", pa.string(), nullable=False),
    pa.field("amount", pa.decimal128(18, 2), nullable=False),
    pa.field("currency", pa.string(), nullable=False),
    pa.field("transaction_type", pa.string(), nullable=False),
    pa.field("channel", pa.string(), nullable=False),
    pa.field("status", pa.string(), nullable=False),
    pa.field("transaction_timestamp_utc", pa.timestamp("us", tz="UTC"), nullable=False),
    pa.field("source_topic", pa.string(), nullable=False),
    pa.field("source_partition", pa.int32(), nullable=False),
    pa.field("source_offset", pa.int64(), nullable=False),
    pa.field("kafka_timestamp_ms", pa.int64(), nullable=True),
    pa.field("ingested_at_utc", pa.timestamp("us", tz="UTC"), nullable=False),
])
QUARANTINE_SCHEMA = pa.schema([
    pa.field("source_topic", pa.string(), nullable=False),
    pa.field("source_partition", pa.int32(), nullable=False),
    pa.field("source_offset", pa.int64(), nullable=False),
    pa.field("ingested_at_utc", pa.timestamp("us", tz="UTC"), nullable=False),
    pa.field("raw_value", pa.binary(), nullable=False),
    pa.field("error", pa.string(), nullable=False),
])

def _atomic_write(table: pa.Table, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".silver-", suffix=".tmp", dir=target.parent)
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

def _key(row: dict[str, Any]) -> tuple[str, int, int]:
    return str(row["source_topic"]), int(row["source_partition"]), int(row["source_offset"])

def _existing_keys(root: Path, excluding: Path) -> set[tuple[str, int, int]]:
    keys = set()
    if root.exists():
        for path in sorted(root.rglob("*.parquet")):
            if path.resolve() == excluding.resolve() or path.name.startswith("."):
                continue
            table = pq.read_table(path, columns=["source_topic", "source_partition", "source_offset"])
            keys.update(_key(row) for row in table.to_pylist())
    return keys

def process_bronze_file(bronze_path: str | Path, *, silver_root: str | Path, quarantine_root: str | Path) -> dict[str, Any]:
    source = Path(bronze_path)
    table = pq.read_table(source)
    required = {"source_topic", "source_partition", "source_offset", "kafka_timestamp_ms", "ingested_at_utc", "raw_value"}
    if not required.issubset(table.column_names):
        raise ValueError(f"Bronze schema missing columns: {sorted(required - set(table.column_names))}")
    relative_parent = Path(*source.parts[-4:-1])
    silver_path = Path(silver_root) / relative_parent / f"silver-{source.stem}.parquet"
    quarantine_path = Path(quarantine_root) / relative_parent / f"quarantine-{source.stem}.parquet"
    if silver_path.exists() and quarantine_path.exists():
        return {"source": str(source), "silver_rows": pq.read_metadata(silver_path).num_rows,
                "quarantined_rows": pq.read_metadata(quarantine_path).num_rows, "duplicates": 0, "skipped": True}
    if silver_path.exists() or quarantine_path.exists():
        raise RuntimeError(f"incomplete prior Silver output for {source}; inspect both output files")

    seen = _existing_keys(Path(silver_root), silver_path)
    good, bad, duplicates = [], [], 0
    for row in table.to_pylist():
        key = _key(row)
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        raw = row["raw_value"]
        try:
            event = TransactionCreatedEvent.model_validate_json(raw)
            txn = event.transaction
            if event.occurred_at.tzinfo is None or txn.timestamp.tzinfo is None:
                raise ValueError("event timestamps must include a timezone")
            amount = Decimal(txn.amount).quantize(Decimal("0.01"))
            if amount > Decimal("9999999999999999.99"):
                raise ValueError("amount exceeds Silver decimal precision")
            good.append({
                "event_id": str(event.event_id), "event_type": event.event_type,
                "event_version": event.event_version, "occurred_at_utc": event.occurred_at.astimezone(timezone.utc),
                "transaction_id": txn.transaction_id, "sender_account_id": txn.sender_account_id,
                "receiver_account_id": txn.receiver_account_id, "amount": amount,
                "currency": txn.currency.upper(), "transaction_type": txn.transaction_type,
                "channel": txn.channel, "status": txn.status,
                "transaction_timestamp_utc": txn.timestamp.astimezone(timezone.utc),
                "source_topic": row["source_topic"], "source_partition": row["source_partition"],
                "source_offset": row["source_offset"], "kafka_timestamp_ms": row["kafka_timestamp_ms"],
                "ingested_at_utc": row["ingested_at_utc"],
            })
        except Exception as exc:
            bad.append({"source_topic": row["source_topic"], "source_partition": row["source_partition"],
                        "source_offset": row["source_offset"], "ingested_at_utc": row["ingested_at_utc"],
                        "raw_value": raw, "error": f"{type(exc).__name__}: {exc}"[:4000]})

    _atomic_write(pa.Table.from_pylist(good, schema=SILVER_SCHEMA), silver_path)
    _atomic_write(pa.Table.from_pylist(bad, schema=QUARANTINE_SCHEMA), quarantine_path)
    return {"source": str(source), "silver_path": str(silver_path), "quarantine_path": str(quarantine_path),
            "silver_rows": len(good), "quarantined_rows": len(bad), "duplicates": duplicates, "skipped": False}

def process_bronze_directory(bronze_root: str | Path, *, silver_root: str | Path, quarantine_root: str | Path) -> dict[str, Any]:
    files = sorted(Path(bronze_root).rglob("*.parquet")) if Path(bronze_root).exists() else []
    results = [process_bronze_file(p, silver_root=silver_root, quarantine_root=quarantine_root) for p in files]
    return {"files_seen": len(files), "files_processed": sum(not x["skipped"] for x in results),
            "files_skipped": sum(x["skipped"] for x in results),
            "silver_rows": sum(x["silver_rows"] for x in results),
            "quarantined_rows": sum(x["quarantined_rows"] for x in results),
            "duplicates": sum(x["duplicates"] for x in results), "results": results}
