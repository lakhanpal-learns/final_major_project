"""Read-only query services for persisted fraud model predictions."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app.db.tables import (
    AccountRow, CustomerRow, FraudInvestigationRow, FraudPredictionRow, TransactionRow,
)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _account_payload(account: AccountRow, customer: CustomerRow) -> dict[str, str]:
    return {
        "account_id": account.account_id,
        "account_number": account.account_number,
        "account_type": account.account_type,
        "currency": account.currency,
        "status": account.status,
        "customer_id": customer.customer_id,
        "customer_name": customer.full_name,
    }


def _prediction_payload(
    prediction: FraudPredictionRow,
    transaction: TransactionRow,
    sender: AccountRow,
    sender_customer: CustomerRow,
    receiver: AccountRow,
    receiver_customer: CustomerRow,
) -> dict[str, Any]:
    return {
        "transaction_id": prediction.transaction_id,
        "event_id": prediction.event_id,
        "model_version": prediction.model_version,
        "fraud_probability": float(prediction.fraud_probability),
        "decision_threshold": float(prediction.decision_threshold),
        "predicted_is_fraud": bool(prediction.predicted_is_fraud),
        "prediction_created_at_utc": _iso(prediction.created_at),
        "transaction": {
            "transaction_id": transaction.transaction_id,
            "amount": str(transaction.amount),
            "currency": transaction.currency,
            "transaction_type": transaction.transaction_type,
            "channel": transaction.channel,
            "status": transaction.status,
            "timestamp_utc": _iso(transaction.timestamp),
        },
        "sender": _account_payload(sender, sender_customer),
        "receiver": _account_payload(receiver, receiver_customer),
    }


def _prediction_query():
    sender = aliased(AccountRow)
    sender_customer = aliased(CustomerRow)
    receiver = aliased(AccountRow)
    receiver_customer = aliased(CustomerRow)
    statement = (
        select(
            FraudPredictionRow,
            TransactionRow,
            sender,
            sender_customer,
            receiver,
            receiver_customer,
        )
        .join(TransactionRow, TransactionRow.transaction_id == FraudPredictionRow.transaction_id)
        .join(sender, sender.account_id == TransactionRow.sender_account_id)
        .join(sender_customer, sender_customer.customer_id == sender.customer_id)
        .join(receiver, receiver.account_id == TransactionRow.receiver_account_id)
        .join(receiver_customer, receiver_customer.customer_id == receiver.customer_id)
    )
    return statement, sender, sender_customer, receiver, receiver_customer


def _apply_filters(
    statement,
    sender,
    sender_customer,
    receiver,
    receiver_customer,
    *,
    predicted_is_fraud: bool | None,
    min_probability: float | None,
    max_probability: float | None,
    search: str | None,
    since: datetime | None,
    until: datetime | None,
):
    if predicted_is_fraud is not None:
        statement = statement.where(FraudPredictionRow.predicted_is_fraud.is_(predicted_is_fraud))
    if min_probability is not None:
        statement = statement.where(FraudPredictionRow.fraud_probability >= min_probability)
    if max_probability is not None:
        statement = statement.where(FraudPredictionRow.fraud_probability <= max_probability)
    if since is not None:
        statement = statement.where(TransactionRow.timestamp >= since)
    if until is not None:
        statement = statement.where(TransactionRow.timestamp <= until)
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(or_(
            FraudPredictionRow.transaction_id.ilike(term),
            sender.account_number.ilike(term),
            receiver.account_number.ilike(term),
            sender_customer.full_name.ilike(term),
            receiver_customer.full_name.ilike(term),
        ))
    return statement


def get_fraud_summary(session: Session) -> dict[str, Any]:
    """Summarize stored predictions; these counts are not confirmed fraud outcomes."""
    count, average, last_prediction = session.execute(
        select(
            func.count(FraudPredictionRow.transaction_id),
            func.avg(FraudPredictionRow.fraud_probability),
            func.max(FraudPredictionRow.created_at),
        )
    ).one()
    flagged_count = session.scalar(
        select(func.count()).select_from(FraudPredictionRow).where(
            FraudPredictionRow.predicted_is_fraud.is_(True)
        )
    ) or 0
    latest = session.scalar(
        select(FraudPredictionRow).order_by(FraudPredictionRow.created_at.desc()).limit(1)
    )
    total = int(count or 0)
    return {
        "prediction_count": total,
        "predicted_fraud_count": int(flagged_count),
        "predicted_not_fraud_count": total - int(flagged_count),
        "average_fraud_probability": (
            float(average) if average is not None else None
        ),
        "last_prediction_at_utc": _iso(last_prediction),
        "latest_model_version": latest.model_version if latest else None,
        "latest_decision_threshold": (
            float(latest.decision_threshold) if latest else None
        ),
        "interpretation": (
            "Counts represent model predictions, not confirmed fraud or investigator outcomes."
        ),
    }


def list_fraud_predictions(
    session: Session,
    *,
    limit: int = 25,
    offset: int = 0,
    predicted_is_fraud: bool | None = None,
    min_probability: float | None = None,
    max_probability: float | None = None,
    search: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
) -> dict[str, Any]:
    statement, sender, sender_customer, receiver, receiver_customer = _prediction_query()
    # Active investigations own the review workflow; keep their transactions out
    # of the monitoring queue until the case is closed.
    active_investigation = (
        select(FraudInvestigationRow.investigation_id)
        .where(
            FraudInvestigationRow.transaction_id == FraudPredictionRow.transaction_id,
            FraudInvestigationRow.status.in_(("OPEN", "UNDER_REVIEW")),
        )
        .exists()
    )
    statement = statement.where(~active_investigation)
    statement = _apply_filters(
        statement,
        sender,
        sender_customer,
        receiver,
        receiver_customer,
        predicted_is_fraud=predicted_is_fraud,
        min_probability=min_probability,
        max_probability=max_probability,
        search=search,
        since=since,
        until=until,
    )
    total = int(session.scalar(
        statement.with_only_columns(func.count()).order_by(None)
    ) or 0)
    rows = session.execute(
        statement.order_by(FraudPredictionRow.created_at.desc(), FraudPredictionRow.transaction_id)
        .offset(offset)
        .limit(limit)
    ).all()
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [
            _prediction_payload(*row)
            for row in rows
        ],
    }


def get_fraud_prediction(session: Session, transaction_id: str) -> dict[str, Any] | None:
    statement, *_ = _prediction_query()
    row = session.execute(
        statement.where(FraudPredictionRow.transaction_id == transaction_id)
    ).first()
    return _prediction_payload(*row) if row else None
