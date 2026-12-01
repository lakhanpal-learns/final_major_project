import json
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db.database import create_schema
from app.db.tables import AccountRow, CustomerRow, TransactionRow, AMLFindingRow, AMLEventInboxRow
from app.models.events import TransactionCreatedEvent
from app.services.aml_rules import evaluate_aml_event, persist_aml_findings
from app.services.transaction_generator import _AML_TYPOLOGIES, _build_aml_edges
from app.services.aml_event_consumer import process_aml_message


@pytest.fixture
def factory():
    engine = create_engine("sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    create_schema(engine)
    Session = sessionmaker(bind=engine, expire_on_commit=False)
    now = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)
    with Session.begin() as session:
        session.add(CustomerRow(customer_id="CUS1", full_name="Test", customer_type="PERSON", city="Mohali", created_at=now))
        for account in ("A1", "A2", "A3", "A4", "A5", "A6"):
            session.add(AccountRow(account_id=account, account_number=f"000{account}", customer_id="CUS1",
                account_type="SAVINGS", currency="INR", balance=Decimal("1000000"), status="ACTIVE", opened_at=now))
    yield Session, now
    engine.dispose()


def add_tx(session, txid, sender, receiver, amount, ts):
    session.add(TransactionRow(transaction_id=txid, sender_account_id=sender, receiver_account_id=receiver,
        amount=Decimal(str(amount)), currency="INR", transaction_type="TRANSFER", channel="UPI",
        status="COMPLETED", timestamp=ts, sender_balance_before=None, sender_balance_after=None,
        receiver_balance_before=None, receiver_balance_after=None, is_fraud=False, is_aml_suspicious=False,
        fraud_scenario=None, aml_typology=None))


def make_event(txid, sender, receiver, amount, ts):
    return TransactionCreatedEvent.model_validate({
        "event_id": str(uuid4()), "event_type": "bank.transaction.created.v1", "event_version": 1,
        "occurred_at": ts.isoformat(), "transaction": {"transaction_id": txid, "sender_account_id": sender,
        "receiver_account_id": receiver, "amount": str(amount), "currency": "INR",
        "transaction_type": "TRANSFER", "channel": "UPI", "status": "COMPLETED", "timestamp": ts.isoformat()}
    })


def test_detects_fan_in_without_using_aml_labels(factory):
    Session, now = factory
    with Session.begin() as s:
        add_tx(s, "P1", "A1", "A4", 50000, now - timedelta(minutes=30))
        add_tx(s, "P2", "A2", "A4", 50000, now - timedelta(minutes=20))
        add_tx(s, "P3", "A3", "A4", 50000, now - timedelta(minutes=10))
        add_tx(s, "CURRENT", "A5", "A4", 50000, now)
    with Session() as s:
        event = make_event("CURRENT", "A5", "A4", 50000, now)
        found = evaluate_aml_event(s, event)
    assert "FAN_IN" in {item["typology"] for item in found}


def test_detects_fan_out(factory):
    Session, now = factory
    with Session.begin() as s:
        add_tx(s, "P1", "A1", "A2", 50000, now - timedelta(minutes=30))
        add_tx(s, "P2", "A1", "A3", 50000, now - timedelta(minutes=20))
        add_tx(s, "P3", "A1", "A4", 50000, now - timedelta(minutes=10))
        add_tx(s, "CURRENT", "A1", "A5", 50000, now)
    with Session() as s:
        found = evaluate_aml_event(s, make_event("CURRENT", "A1", "A5", 50000, now))
    assert "FAN_OUT" in {item["typology"] for item in found}


def test_detects_pass_through_layering(factory):
    Session, now = factory
    with Session.begin() as s:
        add_tx(s, "IN1", "A1", "A2", 5000, now - timedelta(minutes=15))
        add_tx(s, "IN2", "A2", "A3", 4900, now - timedelta(minutes=10))
        add_tx(s, "IN3", "A3", "A4", 4800, now - timedelta(minutes=5))
        add_tx(s, "OUT", "A4", "A5", 4700, now)
    with Session() as s:
        found = evaluate_aml_event(s, make_event("OUT", "A4", "A5", 4700, now))
    assert "LAYERING" in {item["typology"] for item in found}


def test_detects_cycle_closure(factory):
    Session, now = factory
    with Session.begin() as s:
        add_tx(s, "P1", "A2", "A4", 1000, now - timedelta(minutes=30))
        add_tx(s, "P2", "A4", "A3", 1000, now - timedelta(minutes=20))
        add_tx(s, "P3", "A3", "A1", 1000, now - timedelta(minutes=10))
        add_tx(s, "CURRENT", "A1", "A2", 1000, now)
    with Session() as s:
        found = evaluate_aml_event(s, make_event("CURRENT", "A1", "A2", 1000, now))
    assert "CIRCULAR_TRANSFER" in {item["typology"] for item in found}


def test_detects_six_edge_cycle_closure(factory):
    Session, now = factory
    with Session.begin() as s:
        add_tx(s, "C1", "A1", "A2", 20000, now - timedelta(minutes=50))
        add_tx(s, "C2", "A2", "A3", 19400, now - timedelta(minutes=40))
        add_tx(s, "C3", "A3", "A4", 18818, now - timedelta(minutes=30))
        add_tx(s, "C4", "A4", "A5", 18253, now - timedelta(minutes=20))
        add_tx(s, "C5", "A5", "A6", 17705, now - timedelta(minutes=10))
        add_tx(s, "CURRENT", "A6", "A1", 17174, now)
    with Session() as s:
        found = evaluate_aml_event(s, make_event("CURRENT", "A6", "A1", 17174, now))
    cycle_findings = [item for item in found if item["typology"] == "CIRCULAR_TRANSFER"]
    assert cycle_findings
    assert len(cycle_findings[0]["evidence"]["prior_path_transaction_ids"]) == 5


def test_does_not_use_same_timestamp_future_or_label_metadata(factory):
    Session, now = factory
    with Session.begin() as s:
        add_tx(s, "SAME1", "A1", "A4", 1000, now)
        add_tx(s, "SAME2", "A2", "A4", 1000, now)
        add_tx(s, "CURRENT", "A3", "A4", 1000, now)
    with Session() as s:
        found = evaluate_aml_event(s, make_event("CURRENT", "A3", "A4", 1000, now))
    assert "FAN_IN" not in {item["typology"] for item in found}


def test_consumer_persists_inbox_and_findings_idempotently(factory):
    Session, now = factory
    with Session.begin() as s:
        add_tx(s, "IN1", "A1", "A2", 5000, now - timedelta(minutes=10))
        add_tx(s, "IN2", "A2", "A3", 4900, now - timedelta(minutes=5))
        add_tx(s, "CURRENT", "A3", "A4", 4800, now)
    event = make_event("CURRENT", "A3", "A4", 4800, now)
    raw = json.dumps(event.model_dump(mode="json"))
    assert process_aml_message(Session, value=raw).startswith("processed:")
    assert process_aml_message(Session, value=raw) == "duplicate"
    with Session() as s:
        assert len(s.scalars(select(AMLEventInboxRow)).all()) == 1
        assert len(s.scalars(select(AMLFindingRow)).all()) >= 1


def test_event_must_match_canonical_ledger(factory):
    Session, now = factory
    with Session.begin() as s:
        add_tx(s, "CURRENT", "A1", "A2", 1000, now)
    with Session() as s:
        with pytest.raises(ValueError, match="does not match"):
            evaluate_aml_event(s, make_event("CURRENT", "A1", "A3", 1000, now))

 
def test_does_not_flag_layering_for_unrelated_amounts(factory):
    Session, now = factory
    with Session.begin() as s:
        add_tx(s, "IN", "A1", "A2", 10000, now - timedelta(minutes=5))
        add_tx(s, "OUT", "A2", "A3", 7796, now)
    with Session() as s:
        found = evaluate_aml_event(s, make_event("OUT", "A2", "A3", 7796, now))
    assert "LAYERING" not in {item["typology"] for item in found}


def test_detects_structuring_with_repeated_small_outgoing(factory):
    Session, now = factory
    with Session.begin() as s:
        add_tx(s, "S1", "A1", "A2", 30000, now - timedelta(minutes=30))
        add_tx(s, "S2", "A1", "A3", 30000, now - timedelta(minutes=20))
        add_tx(s, "S3", "A1", "A4", 30000, now - timedelta(minutes=10))
        add_tx(s, "S4", "A1", "A5", 30000, now)
    with Session() as s:
        found = evaluate_aml_event(s, make_event("S4", "A1", "A5", 30000, now))
    assert "STRUCTURING" in {item["typology"] for item in found}

@pytest.mark.parametrize("typology", _AML_TYPOLOGIES)
def test_shared_generated_aml_motif_is_detected_by_frozen_v3_rules(factory, typology):
    Session, now = factory
    edges = _build_aml_edges(
        typology,
        ["A1", "A2", "A3", "A4", "A5", "A6"],
        4,
        random.Random(41),
    )
    final_findings = []
    with Session() as session:
        for index, (sender, receiver, amount) in enumerate(edges):
            txid = f"GEN-{typology}-{index}"
            event_time = now + timedelta(minutes=index)
            with session.begin():
                add_tx(session, txid, sender, receiver, amount, event_time)
            event = make_event(txid, sender, receiver, amount, event_time)
            with Session() as evaluation_session:
                found = evaluate_aml_event(evaluation_session, event)
            final_findings = found
    assert typology in {item["typology"] for item in final_findings}
\n

@pytest.mark.parametrize("direction", ("FAN_IN", "FAN_OUT"))
def test_three_edge_normal_hub_lookalike_does_not_trigger_fan_rule(factory, direction):
    Session, now = factory
    if direction == "FAN_IN":
        edges = [("A1", "A4"), ("A2", "A4"), ("A3", "A4")]
    else:
        edges = [("A1", "A2"), ("A1", "A3"), ("A1", "A4")]
    with Session.begin() as session:
        for index, (sender, receiver) in enumerate(edges):
            add_tx(
                session,
                f"HARD-NEG-{direction}-{index}",
                sender,
                receiver,
                50000,
                now - timedelta(minutes=30 - index * 10),
            )
    sender, receiver = edges[-1]
    event = make_event(
        f"HARD-NEG-{direction}-2",
        sender,
        receiver,
        50000,
        now - timedelta(minutes=10),
    )
    with Session() as session:
        found = evaluate_aml_event(session, event)
    assert direction not in {item["typology"] for item in found}
\n