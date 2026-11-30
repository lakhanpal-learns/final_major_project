"""Persistence operations for the canonical customer/account/transaction ledger."""

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.tables import AccountRow, CustomerRow, OutboxEventRow, TransactionRow
from app.models.banking import Account, Customer
from app.models.transaction import Transaction
from app.services.registry import BankingRegistry


def save_registry(session: Session, registry: BankingRegistry) -> None:
    """Insert canonical customers and accounts into the current transaction."""
    session.add_all([
        CustomerRow(
            customer_id=item.customer_id,
            full_name=item.full_name,
            customer_type=item.customer_type,
            city=item.city,
            created_at=item.created_at,
        )
        for item in registry.customers
    ])
    session.flush()
    session.add_all([
        AccountRow(
            account_id=item.account_id,
            account_number=item.account_number,
            customer_id=item.customer_id,
            account_type=item.account_type,
            currency=item.currency,
            balance=item.balance,
            status=item.status,
            opened_at=item.opened_at,
        )
        for item in registry.accounts
    ])
    session.flush()


def save_transactions(session: Session, transactions: list[Transaction]) -> None:
    """Insert transactions after their referenced accounts have been persisted."""
    session.add_all([
        TransactionRow(
            transaction_id=item.transaction_id,
            sender_account_id=item.sender_account_id,
            receiver_account_id=item.receiver_account_id,
            amount=item.amount,
            currency=item.currency,
            transaction_type=item.transaction_type,
            channel=item.channel,
            status=item.status,
            timestamp=item.timestamp,
            sender_balance_before=item.sender_balance_before,
            sender_balance_after=item.sender_balance_after,
            receiver_balance_before=item.receiver_balance_before,
            receiver_balance_after=item.receiver_balance_after,
            is_fraud=item.is_fraud,
            is_aml_suspicious=item.is_aml_suspicious,
            fraud_scenario=item.fraud_scenario,
            aml_typology=item.aml_typology,
        )
        for item in transactions
    ])
    session.flush()


def list_customers(session: Session) -> list[Customer]:
    rows = session.scalars(select(CustomerRow).order_by(CustomerRow.customer_id)).all()
    return [
        Customer(
            customer_id=row.customer_id,
            full_name=row.full_name,
            customer_type=row.customer_type,
            city=row.city,
            created_at=row.created_at,
        )
        for row in rows
    ]


def list_accounts(session: Session) -> list[Account]:
    rows = session.scalars(select(AccountRow).order_by(AccountRow.account_id)).all()
    return [
        Account(
            account_id=row.account_id,
            account_number=row.account_number,
            customer_id=row.customer_id,
            account_type=row.account_type,
            currency=row.currency,
            balance=row.balance,
            status=row.status,
            opened_at=row.opened_at,
        )
        for row in rows
    ]


def list_transactions(session: Session) -> list[Transaction]:
    rows = session.scalars(
        select(TransactionRow).order_by(TransactionRow.timestamp, TransactionRow.transaction_id)
    ).all()
    return [
        Transaction(
            transaction_id=row.transaction_id,
            sender_account_id=row.sender_account_id,
            receiver_account_id=row.receiver_account_id,
            amount=row.amount,
            currency=row.currency,
            transaction_type=row.transaction_type,
            channel=row.channel,
            status=row.status,
            timestamp=row.timestamp,
            sender_balance_before=row.sender_balance_before,
            sender_balance_after=row.sender_balance_after,
            receiver_balance_before=row.receiver_balance_before,
            receiver_balance_after=row.receiver_balance_after,
            is_fraud=row.is_fraud,
            is_aml_suspicious=row.is_aml_suspicious,
            fraud_scenario=row.fraud_scenario,
            aml_typology=row.aml_typology,
        )
        for row in rows
    ]


def persist_live_transfer(
    session: Session,
    *,
    transaction_id: str,
    sender_account_id: str,
    receiver_account_id: str,
    amount,
    timestamp,
    channel: str,
    is_fraud: bool = False,
    is_aml_suspicious: bool = False,
    fraud_scenario: str | None = None,
    aml_typology: str | None = None,
) -> None:
    """Atomically update balances and insert ledger row plus an outbox event.

    Ground-truth labels are stored only in the canonical database row. They are
    intentionally omitted from the Kafka payload so inference consumers cannot
    accidentally use labels as model features.
    """
    if sender_account_id == receiver_account_id:
        raise ValueError("sender and receiver must be different accounts")
    transfer_amount = Decimal(amount).quantize(Decimal("0.01"))
    if transfer_amount <= 0:
        raise ValueError("transfer amount must be positive")

    account_ids = sorted((sender_account_id, receiver_account_id))
    rows = session.scalars(
        select(AccountRow)
        .where(AccountRow.account_id.in_(account_ids))
        .order_by(AccountRow.account_id)
        .with_for_update()
    ).all()
    by_id = {row.account_id: row for row in rows}
    if len(by_id) != 2:
        raise ValueError("sender and receiver accounts must both exist")

    sender = by_id[sender_account_id]
    receiver = by_id[receiver_account_id]
    if sender.status != "ACTIVE" or receiver.status != "ACTIVE":
        raise ValueError("both accounts must be active")
    sender_before = Decimal(sender.balance)
    receiver_before = Decimal(receiver.balance)
    if transfer_amount > sender_before:
        raise ValueError("insufficient sender balance")

    sender.balance = sender_before - transfer_amount
    receiver.balance = receiver_before + transfer_amount

    event_id = str(uuid.uuid4())
    event_type = "bank.transaction.created.v1"
    event_payload = {
        "event_id": event_id,
        "event_type": event_type,
        "event_version": 1,
        "occurred_at": timestamp.isoformat(),
        "transaction": {
            "transaction_id": transaction_id,
            "sender_account_id": sender_account_id,
            "receiver_account_id": receiver_account_id,
            "amount": str(transfer_amount),
            "currency": sender.currency,
            "transaction_type": "TRANSFER",
            "channel": channel,
            "status": "COMPLETED",
            "timestamp": timestamp.isoformat(),
        },
    }

    session.add(
        TransactionRow(
            transaction_id=transaction_id,
            sender_account_id=sender_account_id,
            receiver_account_id=receiver_account_id,
            amount=transfer_amount,
            currency=sender.currency,
            transaction_type="TRANSFER",
            channel=channel,
            status="COMPLETED",
            timestamp=timestamp,
            sender_balance_before=sender_before,
            sender_balance_after=sender.balance,
            receiver_balance_before=receiver_before,
            receiver_balance_after=receiver.balance,
            is_fraud=is_fraud,
            is_aml_suspicious=is_aml_suspicious,
            fraud_scenario=fraud_scenario,
            aml_typology=aml_typology,
        )
    )
    session.add(
        OutboxEventRow(
            event_id=event_id,
            aggregate_type="transaction",
            aggregate_id=transaction_id,
            event_type=event_type,
            payload=event_payload,
            created_at=datetime.now(timezone.utc),
            published_at=None,
            attempts=0,
            last_error=None,
        )
    )
    session.flush()
