from datetime import datetime, timezone
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import create_schema
from app.db.repository import save_registry
from app.db.tables import AccountRow, OutboxEventRow, TransactionRow
from app.services.live_banking_engine import (
    LiveBankingEngine,
    _FRAUD_SCENARIOS,
    _is_fraud_slot,
)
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
        assert transaction.status == "COMPLETED"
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


def test_fraud_slots_are_exactly_two_per_2000_transactions():
    slots = [sequence for sequence in range(1, 2001) if _is_fraud_slot(sequence)]
    assert slots == [1000, 1001]


def test_live_generator_injects_a_two_event_high_value_scenario_pair(session_factory):
    engine = LiveBankingEngine(session_factory, transactions_per_second=10, seed=21)
    engine._generated = 999

    transaction_ids = [engine.generate_one(), engine.generate_one()]

    with session_factory() as session:
        rows = [session.get(TransactionRow, item) for item in transaction_ids]
        assert all(row is not None for row in rows)
        assert all(row.is_fraud is True for row in rows)
        assert all(row.is_aml_suspicious is False for row in rows)
        assert all(row.fraud_scenario == "HIGH_VALUE_BEHAVIORAL_DEVIATION" for row in rows)
        assert len({row.sender_account_id for row in rows}) == 1
        assert all(row.amount >= Decimal("20000") for row in rows)
        outbox = session.query(OutboxEventRow).filter_by(aggregate_id=transaction_ids[0]).one()
        assert "is_fraud" not in outbox.payload["transaction"]
        assert "is_aml_suspicious" not in outbox.payload["transaction"]
    assert engine.status()["generated_fraud_transactions"] == 2
    assert engine.status()["generated_transactions"] == 1001
    assert engine.status()["generated_fraud_scenarios"]["HIGH_VALUE_BEHAVIORAL_DEVIATION"] == 2


@pytest.mark.parametrize("scenario", _FRAUD_SCENARIOS)
def test_live_generator_builds_each_offline_fraud_behaviour_family(session_factory, scenario):
    scenario_index = _FRAUD_SCENARIOS.index(scenario)
    engine = LiveBankingEngine(session_factory, transactions_per_second=10, seed=31)
    engine._generated = 999 + scenario_index * 2000

    transaction_ids = [engine.generate_one(), engine.generate_one()]

    with session_factory() as session:
        rows = [session.get(TransactionRow, item) for item in transaction_ids]
        assert all(row is not None for row in rows)
        assert all(row.is_fraud is True for row in rows)
        assert {row.fraud_scenario for row in rows} == {scenario}
        assert len({row.sender_account_id for row in rows}) == 1
        assert all(row.status == "COMPLETED" for row in rows)

        if scenario == "REPEATED_BENEFICIARY_BURST":
            assert rows[0].receiver_account_id == rows[1].receiver_account_id
        elif scenario == "MULTI_RECIPIENT_BURST":
            assert rows[0].receiver_account_id != rows[1].receiver_account_id
        elif scenario == "LOW_VALUE_HIGH_VELOCITY":
            assert all(row.amount <= Decimal("2000") for row in rows)
        elif scenario == "HIGH_VALUE_BEHAVIORAL_DEVIATION":
            assert all(row.amount >= Decimal("20000") for row in rows)
        elif scenario == "UNUSUAL_TIME_CHANNEL_ACTIVITY":
            profile = engine._behavior_profiles[rows[0].sender_account_id]
            assert all(row.channel not in profile.channels for row in rows)
            hour_distance = abs((rows[0].timestamp.hour - profile.active_hour + 12) % 24 - 12)
            assert hour_distance > 4
        elif scenario == "RAPID_REPEATED_TRANSFERS":
            elapsed = abs((rows[1].timestamp - rows[0].timestamp).total_seconds())
            assert elapsed < 60

    assert engine.status()["generated_fraud_transactions"] == 2


@pytest.mark.parametrize(
    "typology",
    ("STRUCTURING", "FAN_IN", "FAN_OUT", "LAYERING", "CIRCULAR_TRANSFER"),
)
def test_live_generator_injects_each_four_edge_aml_typology_per_3000(
    session_factory, typology
):
    typology_index = ("STRUCTURING", "FAN_IN", "FAN_OUT", "LAYERING", "CIRCULAR_TRANSFER").index(typology)
    engine = LiveBankingEngine(session_factory, transactions_per_second=10, seed=22)
    engine._generated = 2995 + typology_index * 3000

    transaction_ids = [engine.generate_one() for _ in range(4)]

    with session_factory() as session:
        rows = [session.get(TransactionRow, item) for item in transaction_ids]
        assert all(row is not None for row in rows)
        assert all(row.is_aml_suspicious is True for row in rows)
        assert {row.aml_typology for row in rows} == {typology}
        assert all(row.is_fraud is False for row in rows)
        assert all(row.status == "COMPLETED" for row in rows)

        if typology == "FAN_IN":
            assert len({row.sender_account_id for row in rows}) == 4
            assert len({row.receiver_account_id for row in rows}) == 1
            assert all(Decimal("45000") <= row.amount <= Decimal("100000") for row in rows)
            assert sum((row.amount for row in rows), Decimal("0")) >= Decimal("100000")
        elif typology == "FAN_OUT":
            assert len({row.sender_account_id for row in rows}) == 1
            assert len({row.receiver_account_id for row in rows}) == 4
        elif typology == "STRUCTURING":
            assert len({row.sender_account_id for row in rows}) == 1
            assert len({row.receiver_account_id for row in rows}) == 4
            assert all(Decimal("25000") <= row.amount <= Decimal("45000") for row in rows)
        elif typology == "LAYERING":
            assert all(rows[i].receiver_account_id == rows[i + 1].sender_account_id for i in range(3))
            assert all(rows[i].timestamp < rows[i + 1].timestamp for i in range(3))
        else:
            assert all(rows[i].receiver_account_id == rows[(i + 1) % 4].sender_account_id
                       for i in range(4))
            assert all(rows[i].timestamp < rows[i + 1].timestamp for i in range(3))

    assert engine.status()["generated_aml_transactions"] == 4
    assert engine.status()["generated_aml_scenarios"] == 1
    assert engine.status()["generated_transactions"] == 2999 + typology_index * 3000


def test_live_normal_stream_includes_three_edge_hard_negative_hub_motifs(session_factory):
    engine = LiveBankingEngine(session_factory, transactions_per_second=10, seed=23)
    engine._generated = 4

    transaction_ids = [engine.generate_one() for _ in range(3)]

    with session_factory() as session:
        rows = [session.get(TransactionRow, item) for item in transaction_ids]
        assert all(row is not None for row in rows)
        assert all(row.is_aml_suspicious is False for row in rows)
        assert all(row.aml_typology is None for row in rows)
        fan_in = len({row.sender_account_id for row in rows}) == 3 and len(
            {row.receiver_account_id for row in rows}
        ) == 1
        fan_out = len({row.sender_account_id for row in rows}) == 1 and len(
            {row.receiver_account_id for row in rows}
        ) == 3
        assert fan_in or fan_out
