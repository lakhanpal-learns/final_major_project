"""Atomic Parquet writer for the Sentinel Bronze event layer.

Bronze preserves the original Kafka value as bytes plus source-position metadata.
It is an append-only event archive, not an operational database.
"""
from __future__ import annotations

import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote

import pyarrow as pa
import pyarrow.parquet as pq


BRONZE_SCHEMA = pa.schema([
    pa.field("source_topic", pa.string(), nullable=False),
    pa.field("source_partition", pa.int32(), nullable=False),
    pa.field("source_offset", pa.int64(), nullable=False),
    pa.field("kafka_timestamp_ms", pa.int64(), nullable=True),
    pa.field("ingested_at_utc", pa.timestamp("us", tz="UTC"), nullable=False),
    pa.field("raw_value", pa.binary(), nullable=False),
])


def _safe_topic(topic: str) -> str:
    # URL quoting keeps topic names from creating unintended path segments.
    return quote(topic, safe="-_.")


class BronzeParquetWriter:
    """Write one immutable Parquet micro-batch per topic/partition poll batch."""

    def __init__(self, root_dir: str | Path) -> None:
        self.root_dir = Path(root_dir).expanduser().resolve()

    def write_partition_batch(self, messages: Iterable[Any]) -> Path:
        rows = sorted(list(messages), key=lambda item: item.offset)
        if not rows:
            raise ValueError("cannot write an empty Bronze batch")
        topic = rows[0].topic
        partition = int(rows[0].partition)
        if any(item.topic != topic or int(item.partition) != partition for item in rows):
            raise ValueError("a Bronze batch must contain one topic and partition")
        offsets = [int(item.offset) for item in rows]
        if len(offsets) != len(set(offsets)):
            raise ValueError("duplicate Kafka offsets in one Bronze batch")

        ingested_at = datetime.now(timezone.utc)
        table_rows = []
        for item in rows:
            value = item.value
            if isinstance(value, str):
                value = value.encode("utf-8")
            elif not isinstance(value, bytes):
                value = bytes(value)
            timestamp_ms = getattr(item, "timestamp", None)
            table_rows.append({
                "source_topic": topic,
                "source_partition": partition,
                "source_offset": int(item.offset),
                "kafka_timestamp_ms": int(timestamp_ms) if timestamp_ms is not None and timestamp_ms >= 0 else None,
                "ingested_at_utc": ingested_at,
                "raw_value": value,
            })

        day = ingested_at.strftime("%Y-%m-%d")
        target_dir = (
            self.root_dir / "bronze" / f"topic={_safe_topic(topic)}"
            / f"partition={partition}" / f"ingest_date={day}"
        )
        target_dir.mkdir(parents=True, exist_ok=True)
        start_offset, end_offset = min(offsets), max(offsets)
        target = target_dir / f"batch-{start_offset:020d}-{end_offset:020d}.parquet"

        # Deterministic names make a replay of the same poll batch a no-op.
        if target.exists():
            return target

        table = pa.Table.from_pylist(table_rows, schema=BRONZE_SCHEMA)
        fd, temp_name = tempfile.mkstemp(prefix=".bronze-", suffix=".tmp", dir=target_dir)
        os.close(fd)
        temp_path = Path(temp_name)
        try:
            pq.write_table(table, temp_path, compression="zstd")
            with temp_path.open("r+b") as handle:
                handle.flush()
                os.fsync(handle.fileno())
            # Atomic rename within the same directory prevents partial final files.
            try:
                os.link(temp_path, target)
            except FileExistsError:
                pass
            temp_path.unlink(missing_ok=True)
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
        return target
