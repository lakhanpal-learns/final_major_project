from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from app.services.fraud_parity_cohorts import (
    align_records_to_event_times,
    build_feature_cohort,
    transaction_to_fraud_record,
)


def _record(txid, timestamp, sender="A", receiver="B", amount="100"):
    return {
        "transaction_id": txid,
        "sender_account_id": sender,
        "receiver_account_id": receiver,
        "amount": Decimal(amount),
        "currency": "INR",
        "transaction_type": "TRANSFER",
        "channel": "UPI",
        "timestamp": timestamp,
        "sender_account_type": "SAVINGS",
        "receiver_account_type": "CURRENT",
        "is_fraud": False,
    }


def test_cohort_keeps_only_target_window_but_uses_prior_history():
    start = datetime(2026, 1, 2, tzinfo=timezone.utc)
    records = [
        _record("history", start - timedelta(minutes=2)),
        _record("inside", start + timedelta(minutes=1)),
        _record("outside", start + timedelta(days=1)),
    ]

    rows = build_feature_cohort(records, start, start + timedelta(hours=1))

    assert len(rows) == 1
    assert rows[0]["sender_txn_count_5m"] == 1


def test_cohort_rejects_invalid_time_window():
    now = datetime(2026, 1, 2, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="earlier"):
        build_feature_cohort([], now, now)


def test_transaction_conversion_requires_both_account_types():
    class Transaction:
        transaction_id = "TX1"
        sender_account_id = "A"
        receiver_account_id = "B"
        amount = Decimal("25.00")
        currency = "INR"
        transaction_type = "TRANSFER"
        channel = "UPI"
        timestamp = datetime(2026, 1, 2, tzinfo=timezone.utc)
        is_fraud = False

    converted = transaction_to_fraud_record(
        Transaction(), {"A": "SAVINGS", "B": "CURRENT"}
    )
    assert converted["sender_account_type"] == "SAVINGS"
    assert converted["receiver_account_type"] == "CURRENT"

    with pytest.raises(ValueError, match="Unknown account type"):
        transaction_to_fraud_record(Transaction(), {"A": "SAVINGS"})


def test_align_records_to_event_times_uses_sorted_observed_schedule():
    first = datetime(2026, 1, 2, tzinfo=timezone.utc)
    later = first + timedelta(seconds=2)
    records = [_record("b", later), _record("a", first)]
    aligned = align_records_to_event_times(records, [later, first])

    assert [row["transaction_id"] for row in aligned] == ["a", "b"]
    assert [row["timestamp"] for row in aligned] == [first, later]


def test_align_records_to_event_times_rejects_count_mismatch():
    now = datetime(2026, 1, 2, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="count must equal"):
        align_records_to_event_times([_record("a", now)], [])
