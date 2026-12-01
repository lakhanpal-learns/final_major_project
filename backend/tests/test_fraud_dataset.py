from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.database import create_schema
from app.db.repository import save_registry, save_transactions
from app.db.tables import OutboxEventRow
from app.services.fraud_dataset import prepare_fraud_dataset, write_fraud_dataset
from app.services.registry import build_registry
from app.services.transaction_generator import generate_transactions
from app.services.fraud_dataset_validation import assign_chronological_splits, validate_fraud_dataset
from app.services.fraud_features import build_fraud_feature_rows


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    create_schema(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def test_dataset_extracts_seed_cohort_and_excludes_live_outbox_transactions(session):
    registry = build_registry(customer_count=20, seed=12)
    transactions = generate_transactions(
        registry, normal_count=30, fraud_count=6, aml_count=6, seed=13
    )
    save_registry(session, registry)
    save_transactions(session, transactions)

    live_id = "LIVE_TXN_0000000000000001"
    sender = registry.accounts[0]
    receiver = registry.accounts[1]
    live_time = datetime(2026, 1, 1, tzinfo=timezone.utc)
    from app.db.tables import TransactionRow
    session.add(TransactionRow(
        transaction_id=live_id,
        sender_account_id=sender.account_id,
        receiver_account_id=receiver.account_id,
        amount=Decimal("10.00"),
        currency="INR",
        transaction_type="TRANSFER",
        channel="UPI",
        status="COMPLETED",
        timestamp=live_time,
        is_fraud=False,
        is_aml_suspicious=False,
    ))
    session.add(TransactionRow(
        transaction_id="SEED_PENDING_0001",
        sender_account_id=sender.account_id,
        receiver_account_id=receiver.account_id,
        amount=Decimal("15.00"), currency="INR", transaction_type="TRANSFER",
        channel="UPI", status="PENDING",
        timestamp=live_time + timedelta(minutes=1),
        is_fraud=False, is_aml_suspicious=False,
    ))
    session.add(OutboxEventRow(
        event_id="00000000-0000-0000-0000-000000000001",
        aggregate_type="transaction",
        aggregate_id=live_id,
        event_type="bank.transaction.created.v1",
        payload={},
        created_at=live_time,
        attempts=0,
    ))
    session.commit()

    rows, summary = prepare_fraud_dataset(session)
    assert summary["total_rows"] == len(transactions)
    assert summary["excluded_live_transactions"] == 1
    assert summary["excluded_non_completed_transactions"] == 1
    assert summary["fraud"] == sum(item.is_fraud for item in transactions)
    assert all(row["dataset_split"] in {"train", "validation", "test"} for row in rows)
    assert "sender_balance_after" in summary["excluded_columns"]


def test_chronological_split_preserves_order_and_expected_partition_sizes():
    source = [{"value": index} for index in range(20)]
    split_rows = assign_chronological_splits(source)
    assert [row["dataset_split"] for row in split_rows] == (
        ["train"] * 14 + ["validation"] * 3 + ["test"] * 3
    )



def test_chronological_split_never_separates_equal_timestamp_events():
    source = [{"value": index} for index in range(20)]
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    # This three-event group crosses the nominal 70% boundary.
    timestamps = [
        start + timedelta(minutes=index if index < 13 else (13 if index < 16 else index))
        for index in range(20)
    ]

    split_rows = assign_chronological_splits(source, timestamps)
    labels_by_time = {}
    for timestamp, row in zip(timestamps, split_rows):
        labels_by_time.setdefault(timestamp, set()).add(row["dataset_split"])

    assert all(len(labels) == 1 for labels in labels_by_time.values())
    split_order = {"train": 0, "validation": 1, "test": 2}
    split_indices = [split_order[row["dataset_split"]] for row in split_rows]
    assert split_indices == sorted(split_indices)
    assert {row["dataset_split"] for row in split_rows[13:16]} == {"validation"}


def test_dataset_validation_rejects_unexpected_leakage_column():
    now = datetime(2025, 1, 1, tzinfo=timezone.utc)
    record = {
        "transaction_id": "x",
        "sender_account_id": "a",
        "receiver_account_id": "b",
        "amount": Decimal("10"),
        "currency": "INR",
        "transaction_type": "TRANSFER",
        "channel": "UPI",
        "timestamp": now,
        "sender_account_type": "SAVINGS",
        "receiver_account_type": "CURRENT",
        "is_fraud": False,
    }
    row = build_fraud_feature_rows([record])[0]
    split = {**row, "dataset_split": "train", "transaction_id": "x"}
    with pytest.raises(ValueError, match="invalid schema"):
        validate_fraud_dataset([split])


def test_dataset_export_writes_csv_and_metadata(tmp_path):
    rows = [{
        "amount": 10.0, "log_amount": 2.39, "currency": "INR",
        "transaction_type": "TRANSFER", "channel": "UPI",
        "transaction_hour": 10, "day_of_week": 2,
        "sender_account_type": "SAVINGS", "receiver_account_type": "CURRENT",
        "sender_txn_count_5m": 0, "sender_txn_count_15m": 0,
        "sender_txn_count_1h": 0, "sender_txn_count_24h": 0,
        "sender_amount_sum_24h": 0.0, "sender_unique_recipients_1h": 0,
        "sender_unique_recipients_24h": 0,
        "sender_max_recipient_txn_count_24h": 0,
        "sender_recipient_repeat_ratio_24h": 0.0,
        "receiver_txn_count_24h": 0, "sender_avg_amount_30d": 0.0,
        "is_fraud": 0, "dataset_split": "train",
    }]
    from app.services.fraud_dataset_validation import validate_fraud_dataset
    summary = validate_fraud_dataset(rows)
    csv_path, metadata_path = write_fraud_dataset(rows, summary, tmp_path)
    assert csv_path.exists()
    assert metadata_path.exists()
    assert "dataset_split" in csv_path.read_text(encoding="utf-8").splitlines()[0]


def test_offline_synthetic_csv_source_prepares_rows_without_database(tmp_path):
    import csv
    import json
    from app.services.fraud_dataset import prepare_fraud_dataset_from_csv

    accounts = [
        {"account_id": "ACC1", "account_type": "SAVINGS"},
        {"account_id": "ACC2", "account_type": "CURRENT"},
    ]
    transactions = [
        {
            "transaction_id": f"TXN{i}",
            "sender_account_id": "ACC1",
            "receiver_account_id": "ACC2",
            "amount": "100.00",
            "currency": "INR",
            "transaction_type": "TRANSFER",
            "channel": "UPI",
            "status": "COMPLETED",
            "timestamp": f"2025-01-01T00:{i:02d}:00+00:00",
            "sender_balance_before": "1000.00",
            "sender_balance_after": "900.00",
            "receiver_balance_before": "1000.00",
            "receiver_balance_after": "1100.00",
            "is_fraud": "True" if i == 2 else "False",
            "is_aml_suspicious": "False",
            "fraud_scenario": "LEAK_TEST" if i == 2 else "",
            "aml_typology": "",
        }
        for i in range(1, 11)
    ]
    for filename, rows in (("accounts.csv", accounts), ("transactions.csv", transactions)):
        with (tmp_path / filename).open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    (tmp_path / "metadata.json").write_text(json.dumps({
        "dataset_type": "synthetic",
        "counts": {"transaction_count": 10},
        "parameters": {"transaction_seed": 99},
    }), encoding="utf-8")

    rows, summary = prepare_fraud_dataset_from_csv(tmp_path)
    assert summary["total_rows"] == 10
    assert summary["fraud"] == 1
    assert summary["source_cohort"] == "offline synthetic CSV export"
    assert "fraud_scenario" in summary["excluded_columns"]
    assert all("fraud_scenario" not in row for row in rows)
    assert all("is_aml_suspicious" not in row for row in rows)


def test_offline_synthetic_csv_rejects_unknown_account_reference(tmp_path):
    import csv
    import json
    from app.services.fraud_dataset import load_synthetic_csv_records

    (tmp_path / "metadata.json").write_text(json.dumps({
        "dataset_type": "synthetic", "counts": {"transaction_count": 1}
    }), encoding="utf-8")
    with (tmp_path / "accounts.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["account_id", "account_type"])
        writer.writeheader()
        writer.writerow({"account_id": "ACC1", "account_type": "SAVINGS"})
    transaction = {
        "transaction_id": "TXN1", "sender_account_id": "ACC1",
        "receiver_account_id": "MISSING", "amount": "10.00",
        "currency": "INR", "transaction_type": "TRANSFER", "channel": "UPI",
        "status": "COMPLETED", "timestamp": "2025-01-01T00:00:00+00:00", "is_fraud": "False",
    }
    with (tmp_path / "transactions.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(transaction))
        writer.writeheader()
        writer.writerow(transaction)

    with pytest.raises(ValueError, match="Unknown account reference"):
        load_synthetic_csv_records(tmp_path)


def test_offline_synthetic_csv_rejects_non_completed_status(tmp_path):
    import csv
    import json
    from app.services.fraud_dataset import load_synthetic_csv_records

    (tmp_path / "metadata.json").write_text(json.dumps({
        "dataset_type": "synthetic", "counts": {"transaction_count": 1}
    }), encoding="utf-8")
    with (tmp_path / "accounts.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["account_id", "account_type"])
        writer.writeheader()
        writer.writerows([
            {"account_id": "ACC1", "account_type": "SAVINGS"},
            {"account_id": "ACC2", "account_type": "CURRENT"},
        ])
    transaction = {
        "transaction_id": "TXN1", "sender_account_id": "ACC1",
        "receiver_account_id": "ACC2", "amount": "10.00",
        "currency": "INR", "transaction_type": "TRANSFER", "channel": "UPI",
        "status": "PENDING", "timestamp": "2025-01-01T00:00:00+00:00",
        "is_fraud": "False",
    }
    with (tmp_path / "transactions.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(transaction))
        writer.writeheader()
        writer.writerow(transaction)

    with pytest.raises(ValueError, match="accepts COMPLETED only"):
        load_synthetic_csv_records(tmp_path)


def test_offline_synthetic_csv_requires_explicit_status(tmp_path):
    import csv
    import json
    from app.services.fraud_dataset import load_synthetic_csv_records

    (tmp_path / "metadata.json").write_text(json.dumps({
        "dataset_type": "synthetic", "counts": {"transaction_count": 1}
    }), encoding="utf-8")
    with (tmp_path / "accounts.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["account_id", "account_type"])
        writer.writeheader()
        writer.writerows([
            {"account_id": "ACC1", "account_type": "SAVINGS"},
            {"account_id": "ACC2", "account_type": "CURRENT"},
        ])
    transaction = {
        "transaction_id": "TXN1", "sender_account_id": "ACC1",
        "receiver_account_id": "ACC2", "amount": "10.00",
        "currency": "INR", "transaction_type": "TRANSFER", "channel": "UPI",
        "timestamp": "2025-01-01T00:00:00+00:00", "is_fraud": "False",
    }
    with (tmp_path / "transactions.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(transaction))
        writer.writeheader()
        writer.writerow(transaction)

    with pytest.raises(ValueError, match="missing required columns"):
        load_synthetic_csv_records(tmp_path)
