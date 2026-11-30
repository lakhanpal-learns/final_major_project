"""Read-only banking data exploration queries for the Analyst Workspace.

Only canonical customer, account and transaction fields are returned. Synthetic
fraud/AML labels and scenario metadata are intentionally excluded.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app.db.tables import AccountRow, CustomerRow, TransactionRow


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _money(value: Decimal | None) -> str | None:
    return str(value) if value is not None else None


def _customer_payload(row: CustomerRow) -> dict[str, Any]:
    return {
        "customer_id": row.customer_id,
        "full_name": row.full_name,
        "customer_type": row.customer_type,
        "city": row.city,
        "created_at_utc": _iso(row.created_at),
    }


def _account_payload(row: AccountRow, customer: CustomerRow | None = None) -> dict[str, Any]:
    result = {
        "account_id": row.account_id,
        "account_number": row.account_number,
        "customer_id": row.customer_id,
        "account_type": row.account_type,
        "currency": row.currency,
        "balance": _money(row.balance),
        "status": row.status,
        "opened_at_utc": _iso(row.opened_at),
    }
    if customer is not None:
        result["customer"] = _customer_payload(customer)
    return result


def _transaction_payload(
    row: TransactionRow,
    sender: AccountRow | None = None,
    receiver: AccountRow | None = None,
) -> dict[str, Any]:
    result = {
        "transaction_id": row.transaction_id,
        "sender_account_id": row.sender_account_id,
        "receiver_account_id": row.receiver_account_id,
        "amount": _money(row.amount),
        "currency": row.currency,
        "transaction_type": row.transaction_type,
        "channel": row.channel,
        "status": row.status,
        "timestamp_utc": _iso(row.timestamp),
    }
    if sender is not None:
        result["sender_account_number"] = sender.account_number
        result["sender_customer_id"] = sender.customer_id
    if receiver is not None:
        result["receiver_account_number"] = receiver.account_number
        result["receiver_customer_id"] = receiver.customer_id
    return result


def get_analyst_overview(session: Session) -> dict[str, Any]:
    customer_count = int(session.scalar(select(func.count()).select_from(CustomerRow)) or 0)
    account_count = int(session.scalar(select(func.count()).select_from(AccountRow)) or 0)
    transaction_count = int(session.scalar(select(func.count()).select_from(TransactionRow)) or 0)
    status_rows = session.execute(
        select(TransactionRow.status, func.count())
        .group_by(TransactionRow.status).order_by(TransactionRow.status)
    ).all()
    channel_rows = session.execute(
        select(TransactionRow.channel, func.count())
        .group_by(TransactionRow.channel).order_by(TransactionRow.channel)
    ).all()
    amount_rows = session.execute(
        select(TransactionRow.currency, func.sum(TransactionRow.amount), func.count())
        .group_by(TransactionRow.currency).order_by(TransactionRow.currency)
    ).all()
    return {
        "customer_count": customer_count,
        "account_count": account_count,
        "transaction_count": transaction_count,
        "transaction_status_counts": {str(k): int(v) for k, v in status_rows},
        "transaction_channel_counts": {str(k): int(v) for k, v in channel_rows},
        "transaction_amount_by_currency": [
            {"currency": str(currency), "amount": _money(total), "transaction_count": int(count)}
            for currency, total, count in amount_rows
        ],
        "interpretation": "Counts and amounts describe persisted canonical ledger records. Amounts are grouped by currency and are not converted or combined.",
    }


def list_customers(session: Session, *, limit: int = 25, offset: int = 0, search: str | None = None) -> dict[str, Any]:
    statement = select(CustomerRow)
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(or_(
            CustomerRow.customer_id.ilike(term),
            CustomerRow.full_name.ilike(term),
            CustomerRow.city.ilike(term),
            CustomerRow.customer_type.ilike(term),
        ))
    total = int(session.scalar(select(func.count()).select_from(statement.subquery())) or 0)
    rows = session.scalars(statement.order_by(CustomerRow.customer_id).offset(offset).limit(limit)).all()
    return {"total": total, "limit": limit, "offset": offset, "items": [_customer_payload(row) for row in rows]}


def get_customer(session: Session, customer_id: str) -> dict[str, Any] | None:
    customer = session.get(CustomerRow, customer_id)
    if customer is None:
        return None
    accounts = session.scalars(
        select(AccountRow).where(AccountRow.customer_id == customer_id).order_by(AccountRow.account_id)
    ).all()
    account_ids = [row.account_id for row in accounts]
    transaction_count = 0
    if account_ids:
        transaction_count = int(session.scalar(
            select(func.count()).select_from(TransactionRow).where(or_(
                TransactionRow.sender_account_id.in_(account_ids),
                TransactionRow.receiver_account_id.in_(account_ids),
            ))
        ) or 0)
    return {
        **_customer_payload(customer),
        "accounts": [_account_payload(row) for row in accounts],
        "account_count": len(accounts),
        "transaction_count": transaction_count,
    }


def list_accounts(session: Session, *, limit: int = 25, offset: int = 0, search: str | None = None, status: str | None = None) -> dict[str, Any]:
    statement = select(AccountRow, CustomerRow).join(CustomerRow, CustomerRow.customer_id == AccountRow.customer_id)
    if status:
        statement = statement.where(AccountRow.status == status)
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(or_(
            AccountRow.account_id.ilike(term), AccountRow.account_number.ilike(term),
            AccountRow.customer_id.ilike(term), CustomerRow.full_name.ilike(term),
        ))
    total = int(session.scalar(statement.with_only_columns(func.count()).order_by(None)) or 0)
    rows = session.execute(statement.order_by(AccountRow.account_id).offset(offset).limit(limit)).all()
    return {"total": total, "limit": limit, "offset": offset, "items": [_account_payload(account, customer) for account, customer in rows]}


def get_account(session: Session, account_id: str, *, transaction_limit: int = 25, transaction_offset: int = 0) -> dict[str, Any] | None:
    row = session.execute(
        select(AccountRow, CustomerRow).join(CustomerRow, CustomerRow.customer_id == AccountRow.customer_id)
        .where(AccountRow.account_id == account_id)
    ).first()
    if row is None:
        return None
    account, customer = row
    sender = aliased(AccountRow)
    receiver = aliased(AccountRow)
    statement = (
        select(TransactionRow, sender, receiver)
        .join(sender, sender.account_id == TransactionRow.sender_account_id)
        .join(receiver, receiver.account_id == TransactionRow.receiver_account_id)
        .where(or_(TransactionRow.sender_account_id == account_id, TransactionRow.receiver_account_id == account_id))
    )
    total = int(session.scalar(statement.with_only_columns(func.count()).order_by(None)) or 0)
    transactions = session.execute(
        statement.order_by(TransactionRow.timestamp.desc(), TransactionRow.transaction_id)
        .offset(transaction_offset).limit(transaction_limit)
    ).all()
    return {
        **_account_payload(account, customer),
        "transaction_count": total,
        "transactions": [_transaction_payload(tx, from_account, to_account) for tx, from_account, to_account in transactions],
        "transaction_limit": transaction_limit,
        "transaction_offset": transaction_offset,
    }


def list_transactions(
    session: Session, *, limit: int = 25, offset: int = 0, search: str | None = None,
    status: str | None = None, channel: str | None = None,
    transaction_type: str | None = None, currency: str | None = None,
) -> dict[str, Any]:
    sender = aliased(AccountRow)
    receiver = aliased(AccountRow)
    statement = (
        select(TransactionRow, sender, receiver)
        .join(sender, sender.account_id == TransactionRow.sender_account_id)
        .join(receiver, receiver.account_id == TransactionRow.receiver_account_id)
    )
    if status:
        statement = statement.where(TransactionRow.status == status)
    if channel:
        statement = statement.where(TransactionRow.channel == channel)
    if transaction_type:
        statement = statement.where(TransactionRow.transaction_type == transaction_type)
    if currency:
        statement = statement.where(TransactionRow.currency == currency)
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(or_(
            TransactionRow.transaction_id.ilike(term),
            sender.account_id.ilike(term), sender.account_number.ilike(term),
            receiver.account_id.ilike(term), receiver.account_number.ilike(term),
        ))
    total = int(session.scalar(statement.with_only_columns(func.count()).order_by(None)) or 0)
    rows = session.execute(
        statement.order_by(TransactionRow.timestamp.desc(), TransactionRow.transaction_id)
        .offset(offset).limit(limit)
    ).all()
    return {
        "total": total, "limit": limit, "offset": offset,
        "items": [_transaction_payload(tx, from_account, to_account) for tx, from_account, to_account in rows],
    }


def get_transaction(session: Session, transaction_id: str) -> dict[str, Any] | None:
    sender = aliased(AccountRow)
    receiver = aliased(AccountRow)
    row = session.execute(
        select(TransactionRow, sender, receiver)
        .join(sender, sender.account_id == TransactionRow.sender_account_id)
        .join(receiver, receiver.account_id == TransactionRow.receiver_account_id)
        .where(TransactionRow.transaction_id == transaction_id)
    ).first()
    return _transaction_payload(*row) if row else None
