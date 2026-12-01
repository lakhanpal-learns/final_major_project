"""Build comparable fraud-feature cohorts from offline records and live ledger rows."""

from datetime import datetime, timedelta, timezone
from typing import Mapping, Sequence

from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.db.tables import AccountRow, TransactionRow
from app.services.fraud_features import build_fraud_feature_rows


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def transaction_to_fraud_record(transaction, account_types: Mapping[str, str]) -> dict:
    """Convert a generated transaction plus registry types to feature input."""
    sender_id = str(transaction.sender_account_id)
    receiver_id = str(transaction.receiver_account_id)
    try:
        sender_type = account_types[sender_id]
        receiver_type = account_types[receiver_id]
    except KeyError as exc:
        raise ValueError(f"Unknown account type for transaction account {exc.args[0]}") from exc

    return {
        "transaction_id": str(transaction.transaction_id),
        "sender_account_id": sender_id,
        "receiver_account_id": receiver_id,
        "amount": transaction.amount,
        "currency": transaction.currency,
        "transaction_type": transaction.transaction_type,
        "channel": transaction.channel,
        "timestamp": transaction.timestamp,
        "sender_account_type": sender_type,
        "receiver_account_type": receiver_type,
        "is_fraud": bool(transaction.is_fraud),
    }


def align_records_to_event_times(
    records: Sequence[Mapping],
    event_times: Sequence[datetime],
) -> list[dict]:
    """Assign an observed, ordered event-time schedule to generated records.

    This aligns global event-time density; it does not align account selection,
    scenario composition, or per-account behaviour.
    """
    if len(records) != len(event_times):
        raise ValueError(
            "Generated record count must equal observed event-time count "
            f"({len(records)} != {len(event_times)})."
        )
    ordered_records = sorted(
        records,
        key=lambda row: (_utc(row["timestamp"]), str(row["transaction_id"])),
    )
    ordered_times = sorted(_utc(value) for value in event_times)
    return [
        {**dict(record), "timestamp": timestamp}
        for record, timestamp in zip(ordered_records, ordered_times)
    ]


def build_feature_cohort(
    records: Sequence[Mapping],
    start: datetime,
    end: datetime,
) -> list[dict]:
    """Build features with preceding history, returning only [start, end) rows.

    Supply at least 30 days of pre-window history if the source has it. The
    feature builder itself applies the exact strict 30-day boundary.
    """
    start_utc = _utc(start)
    end_utc = _utc(end)
    if start_utc >= end_utc:
        raise ValueError("Cohort start must be earlier than cohort end.")

    ordered_records = sorted(
        records,
        key=lambda row: (_utc(row["timestamp"]), str(row["transaction_id"])),
    )
    feature_rows = build_fraud_feature_rows(ordered_records)
    return [
        row for row, record in zip(feature_rows, ordered_records)
        if start_utc <= _utc(record["timestamp"]) < end_utc
    ]


def load_live_feature_records(
    session: Session,
    start: datetime,
    end: datetime,
) -> list[dict]:
    """Load completed ledger records in [start - 30d, end), with account types."""
    start_utc = _utc(start)
    end_utc = _utc(end)
    if start_utc >= end_utc:
        raise ValueError("Cohort start must be earlier than cohort end.")

    sender_account = aliased(AccountRow)
    receiver_account = aliased(AccountRow)
    statement = (
        select(
            TransactionRow,
            sender_account.account_type,
            receiver_account.account_type,
        )
        .join(sender_account, sender_account.account_id == TransactionRow.sender_account_id)
        .join(receiver_account, receiver_account.account_id == TransactionRow.receiver_account_id)
        .where(
            TransactionRow.status == "COMPLETED",
            TransactionRow.timestamp > start_utc - timedelta(days=30),
            TransactionRow.timestamp < end_utc,
        )
        .order_by(TransactionRow.timestamp, TransactionRow.transaction_id)
    )
    rows = session.execute(statement).all()
    return [
        {
            "transaction_id": transaction.transaction_id,
            "sender_account_id": transaction.sender_account_id,
            "receiver_account_id": transaction.receiver_account_id,
            "amount": transaction.amount,
            "currency": transaction.currency,
            "transaction_type": transaction.transaction_type,
            "channel": transaction.channel,
            "timestamp": transaction.timestamp,
            "sender_account_type": sender_type,
            "receiver_account_type": receiver_type,
            "is_fraud": bool(transaction.is_fraud),
        }
        for transaction, sender_type, receiver_type in rows
    ]


def load_live_feature_cohort(
    session: Session,
    start: datetime,
    end: datetime,
) -> list[dict]:
    """Load live ledger history and build online-contract features for a window."""
    records = load_live_feature_records(session, start, end)
    return build_feature_cohort(records, start, end)
