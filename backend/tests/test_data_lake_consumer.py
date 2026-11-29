import json
import threading
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from kafka.structs import OffsetAndMetadata, TopicPartition

from app.services.data_lake_consumer import run_data_lake_consumer
from app.services.data_lake_writer import BronzeParquetWriter


class Message:
    def __init__(self, topic, partition, offset, value, timestamp=1760000000000):
        self.topic = topic
        self.partition = partition
        self.offset = offset
        self.value = value
        self.timestamp = timestamp


class FakeConsumer:
    def __init__(self, records, stop_event):
        self.records = records
        self.stop_event = stop_event
        self.commits = []

    def poll(self, timeout_ms, max_records):
        self.stop_event.set()
        return self.records

    def commit(self, offsets):
        self.commits.append(offsets)


def test_writer_creates_readable_parquet_with_raw_event_and_source_metadata(tmp_path):
    payload = {"event_id": "evt-1", "transaction": {"transaction_id": "txn-1"}}
    messages = [
        Message("bank.transactions.v1", 1, 10, json.dumps(payload).encode()),
        Message("bank.transactions.v1", 1, 11, b'{"event_id":"evt-2"}'),
    ]
    writer = BronzeParquetWriter(tmp_path)

    path = writer.write_partition_batch(messages)

    assert path.is_file()
    table = pq.read_table(path)
    assert table.num_rows == 2
    rows = table.to_pylist()
    assert [row["source_offset"] for row in rows] == [10, 11]
    assert rows[0]["raw_value"] == json.dumps(payload).encode()
    assert rows[0]["source_topic"] == "bank.transactions.v1"
    assert rows[0]["source_partition"] == 1


def test_writer_replay_of_same_batch_does_not_create_second_file(tmp_path):
    writer = BronzeParquetWriter(tmp_path)
    messages = [Message("bank.transactions.v1", 0, 7, b'{"x":1}')]

    first = writer.write_partition_batch(messages)
    second = writer.write_partition_batch(messages)

    assert first == second
    assert len(list(Path(tmp_path).rglob("*.parquet"))) == 1


def test_writer_rejects_mixed_partitions_and_duplicate_offsets(tmp_path):
    writer = BronzeParquetWriter(tmp_path)
    with pytest.raises(ValueError, match="one topic and partition"):
        writer.write_partition_batch([
            Message("bank.transactions.v1", 0, 1, b"{}"),
            Message("bank.transactions.v1", 1, 2, b"{}"),
        ])
    with pytest.raises(ValueError, match="duplicate Kafka offsets"):
        writer.write_partition_batch([
            Message("bank.transactions.v1", 0, 1, b"{}"),
            Message("bank.transactions.v1", 0, 1, b"{}"),
        ])


def test_consumer_commits_partition_offset_only_after_parquet_file_exists(tmp_path):
    stop_event = threading.Event()
    messages = [
        Message("bank.transactions.v1", 2, 20, b'{"id":20}'),
        Message("bank.transactions.v1", 2, 21, b'{"id":21}'),
    ]
    tp = TopicPartition("bank.transactions.v1", 2)
    consumer = FakeConsumer({tp: messages}, stop_event)
    writer = BronzeParquetWriter(tmp_path)

    def verify_commit(_result):
        assert len(list(Path(tmp_path).rglob("*.parquet"))) == 1
        assert pq.read_table(next(Path(tmp_path).rglob("*.parquet"))).num_rows == 2

    run_data_lake_consumer(
        consumer, writer, stop_event=stop_event, on_result=verify_commit
    )

    assert consumer.commits[0][tp].offset == 22


def test_writer_preserves_non_utf8_raw_bytes(tmp_path):
    raw = b"raw-\xff-event"
    path = BronzeParquetWriter(tmp_path).write_partition_batch([
        Message("bank.transactions.v1", 0, 1, raw)
    ])
    assert pq.read_table(path).to_pylist()[0]["raw_value"] == raw


def test_consumer_does_not_commit_when_parquet_write_fails(tmp_path):
    class FailingWriter:
        def write_partition_batch(self, messages):
            raise OSError("disk unavailable")

    stop_event = threading.Event()
    tp = TopicPartition("bank.transactions.v1", 0)
    consumer = FakeConsumer(
        {tp: [Message("bank.transactions.v1", 0, 1, b"{}")]}, stop_event
    )
    with pytest.raises(OSError, match="disk unavailable"):
        run_data_lake_consumer(
            consumer, FailingWriter(), stop_event=stop_event
        )
    assert consumer.commits == []


def test_consumer_commits_each_partition_after_its_file_is_written(tmp_path):
    stop_event = threading.Event()
    tp0 = TopicPartition("bank.transactions.v1", 0)
    tp1 = TopicPartition("bank.transactions.v1", 1)
    consumer = FakeConsumer({
        tp0: [Message("bank.transactions.v1", 0, 5, b'{"p":0}')],
        tp1: [Message("bank.transactions.v1", 1, 8, b'{"p":1}')],
    }, stop_event)
    writer = BronzeParquetWriter(tmp_path)

    run_data_lake_consumer(consumer, writer, stop_event=stop_event)

    assert len(consumer.commits) == 2
    assert consumer.commits[0][tp0].offset == 6
    assert consumer.commits[1][tp1].offset == 9
    assert len(list(Path(tmp_path).rglob("*.parquet"))) == 2
