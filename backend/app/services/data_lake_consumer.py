"""Independent Kafka consumer that archives raw events to Bronze Parquet."""
from __future__ import annotations

import os
import threading
from collections import defaultdict
from pathlib import Path
from typing import Any, Callable

from kafka import KafkaConsumer
from kafka.structs import OffsetAndMetadata, TopicPartition

from app.services.data_lake_writer import BronzeParquetWriter

DEFAULT_TOPIC = "bank.transactions.v1"
DEFAULT_GROUP_ID = "sentinel-data-lake-v1"


def create_data_lake_kafka_consumer(
    bootstrap_servers: str | None = None,
    *,
    topic: str = DEFAULT_TOPIC,
    group_id: str = DEFAULT_GROUP_ID,
    max_poll_records: int = 100,
) -> KafkaConsumer:
    servers = bootstrap_servers or os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:29092")
    if max_poll_records < 1:
        raise ValueError("max_poll_records must be positive")
    return KafkaConsumer(
        topic,
        bootstrap_servers=servers.split(","),
        group_id=group_id,
        enable_auto_commit=False,
        auto_offset_reset="earliest",
        max_poll_records=max_poll_records,
    )


def data_lake_consumer_settings() -> dict[str, Any]:
    settings = {
        "topic": os.getenv("KAFKA_TRANSACTION_TOPIC", DEFAULT_TOPIC),
        "group_id": os.getenv("KAFKA_DATA_LAKE_CONSUMER_GROUP_ID", DEFAULT_GROUP_ID),
        "poll_timeout_ms": int(os.getenv("DATA_LAKE_CONSUMER_POLL_TIMEOUT_MS", "1000")),
        "max_poll_records": int(os.getenv("DATA_LAKE_MAX_POLL_RECORDS", "100")),
        "root_dir": Path(os.getenv("SENTINEL_DATA_LAKE_DIR", "data/lake")),
    }
    if not settings["topic"] or not settings["group_id"]:
        raise ValueError("Kafka topic and data-lake consumer group must not be empty")
    if settings["poll_timeout_ms"] < 1 or settings["max_poll_records"] < 1:
        raise ValueError("data-lake poll settings must be positive")
    return settings


def run_data_lake_consumer(
    consumer: Any,
    writer: BronzeParquetWriter,
    *,
    stop_event: threading.Event | None = None,
    poll_timeout_ms: int = 1000,
    max_poll_records: int = 100,
    on_result: Callable[[str], None] | None = None,
) -> None:
    """Persist each partition batch before committing that partition's offset.

    Delivery remains at-least-once across Kafka and the filesystem. Deterministic
    batch names suppress exact-batch replay; consumers must not assume global
    exactly-once semantics across different batch boundaries.
    """
    if poll_timeout_ms < 1 or max_poll_records < 1:
        raise ValueError("poll_timeout_ms and max_poll_records must be positive")
    stop = stop_event or threading.Event()

    while not stop.is_set():
        records = consumer.poll(timeout_ms=poll_timeout_ms, max_records=max_poll_records)
        for topic_partition, messages in records.items():
            if not messages:
                continue
            ordered = sorted(messages, key=lambda message: message.offset)
            path = writer.write_partition_batch(ordered)
            last_offset = max(message.offset for message in ordered)
            consumer.commit({
                TopicPartition(topic_partition.topic, topic_partition.partition):
                    OffsetAndMetadata(last_offset + 1, "", -1)
            })
            if on_result is not None:
                on_result(f"written:{len(ordered)}:{path}")


