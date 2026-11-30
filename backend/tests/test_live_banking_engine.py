from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import create_schema
from app.db.repository import save_registry
from app.db.tables import AccountRow, OutboxEventRow, TransactionRow
from app.services.live_banking_engine import LiveBankingEngine
from app.services.registry import build_registry


@pytest.fixture
def session_factory():
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    create_schema(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        save_registry(session, build_registry(customer_count=10, seed=5))
        session.commit()
    yield factory
    engine.dispose()


def test_live_transfer_persists_event_and_updates_both_balances(session_factory):
    engine = LiveBankingEngine(session_factory, transactions_per_second=10, seed=7)
    with session_factory() as session:
        before = {
            row.account_id: Decimal(row.balance)
            for row in session.scalars(select(AccountRow)).all()
        }

    transaction_id = engine.generate_one()
    assert transaction_id is not None

    with session_factory() as session:
        transaction = session.get(TransactionRow, transaction_id)
        assert transaction is not None
        sender = session.get(AccountRow, transaction.sender_account_id)
        receiver = session.get(AccountRow, transaction.receiver_account_id)
        assert transaction.sender_balance_before == before[sender.account_id]
        assert transaction.sender_balance_after == sender.balance
        assert transaction.receiver_balance_after == receiver.balance
        assert sender.balance == transaction.sender_balance_before - transaction.amount
        assert receiver.balance == transaction.receiver_balance_before + transaction.amount


def test_engine_rejects_non_positive_rate(session_factory):
    with pytest.raises(ValueError):
        LiveBankingEngine(session_factory, transactions_per_second=0)


def test_engine_start_pause_resume_stop(session_factory):
    engine = LiveBankingEngine(session_factory, transactions_per_second=20, seed=9)
    assert engine.status()["state"] == "stopped"
    engine.start()
    assert engine.status()["state"] == "running"
    engine.pause()
    assert engine.status()["state"] == "paused"
    engine.resume()
    assert engine.status()["state"] == "running"
    result = engine.stop()
    assert result["state"] == "stopped"


def test_live_generator_injects_two_fraud_transfers_per_2000_window(session_factory):
    engine = LiveBankingEngine(session_factory, transactions_per_second=10, seed=21)
    engine._generated = 999

    transaction_id = engine.generate_one()

    with session_factory() as session:
        transaction = session.get(TransactionRow, transaction_id)
        assert transaction is not None
        assert transaction.is_fraud is True
        assert transaction.is_aml_suspicious is False
        assert transaction.fraud_scenario == "CONTROLLED_HIGH_VALUE_TRANSFER"
        assert transaction.aml_typology is None
        outbox = session.query(OutboxEventRow).filter_by(aggregate_id=transaction_id).one()
        assert "is_fraud" not in outbox.payload["transaction"]
        assert "is_aml_suspicious" not in outbox.payload["transaction"]
    assert engine.status()["generated_fraud_transactions"] == 1
    assert engine.status()["generated_transactions"] == 1000


def test_live_generator_injects_one_four_edge_aml_fan_in_per_3000(session_factory):
    engine = LiveBankingEngine(session_factory, transactions_per_second=10, seed=22)
    engine._generated = 2995

    transaction_ids = [engine.generate_one() for _ in range(4)]

    with session_factory() as session:
        rows = [session.get(TransactionRow, item) for item in transaction_ids]
        assert all(row is not None for row in rows)
        assert all(row.is_aml_suspicious is True for row in rows)
        assert all(row.aml_typology == "FAN_IN" for row in rows)
        assert all(row.is_fraud is False for row in rows)
        assert len({row.sender_account_id for row in rows}) == 4
        assert len({row.receiver_account_id for row in rows}) == 1
        assert all(Decimal("25000") <= row.amount <= Decimal("35000") for row in rows)
        assert sum((row.amount for row in rows), Decimal("0")) >= Decimal("100000")
        assert all(row.receiver_account_id not in {item.sender_account_id for item in rows}
                   for row in rows)
    assert engine.status()["generated_aml_transactions"] == 4
    assert engine.status()["generated_aml_scenarios"] == 1
    assert engine.status()["generated_transactions"] == 2999
