from datetime import datetime, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main
from app.db.database import Base
from app.db.tables import (
    AccountRow, AMLFindingRow, AMLEventInboxRow, CustomerRow, TransactionRow,
)


def _client(monkeypatch):
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    now = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
    with factory.begin() as session:
        session.add(CustomerRow(
            customer_id="C1", full_name="Asha Sharma", customer_type="PERSON",
            city="Mohali", created_at=now,
        ))
        session.add_all([
            AccountRow(
                account_id="A1", account_number="10000001", customer_id="C1",
                account_type="SAVINGS", currency="INR", balance=Decimal("900.00"),
                status="ACTIVE", opened_at=now,
            ),
            AccountRow(
                account_id="A2", account_number="10000002", customer_id="C1",
                account_type="CURRENT", currency="INR", balance=Decimal("100.00"),
                status="ACTIVE", opened_at=now,
            ),
        ])
        session.add_all([
            TransactionRow(
                transaction_id="TX1", sender_account_id="A1", receiver_account_id="A2",
                amount=Decimal("100.00"), currency="INR", transaction_type="TRANSFER",
                channel="UPI", status="COMPLETED", timestamp=now,
            ),
            TransactionRow(
                transaction_id="TX2", sender_account_id="A2", receiver_account_id="A1",
                amount=Decimal("200.00"), currency="INR", transaction_type="TRANSFER",
                channel="NEFT", status="COMPLETED", timestamp=now,
            ),
        ])
        session.add(AMLEventInboxRow(
            event_id="EV1", transaction_id="TX1", payload={}, received_at=now,
        ))
        session.add_all([
            AMLFindingRow(
                finding_id="F1", event_id="EV1", transaction_id="TX1",
                typology="FAN_IN", subject_account_id="A2",
                related_account_ids=["A1"], evidence={"distinct_senders": 4},
                severity="MEDIUM", rule_version="aml_rules_v3", created_at=now,
            ),
            AMLFindingRow(
                finding_id="F2", event_id="EV1", transaction_id="TX2",
                typology="LAYERING", subject_account_id="A1",
                related_account_ids=["A2"], evidence={"chain_edges": 3},
                severity="HIGH", rule_version="aml_rules_v3", created_at=now,
            ),
            AMLFindingRow(
                finding_id="OLD1", event_id="EV1", transaction_id="TX1",
                typology="FAN_IN", subject_account_id="A2",
                related_account_ids=["A1"], evidence={},
                severity="MEDIUM", rule_version="aml_rules_v1", created_at=now,
            ),
        ])

    monkeypatch.setattr(main, "create_db_engine", lambda: engine)
    return TestClient(main.app), engine


def test_aml_summary_defaults_to_active_rule_version(monkeypatch):
    client, engine = _client(monkeypatch)
    try:
        response = client.get("/aml/summary")
        assert response.status_code == 200
        body = response.json()
        assert body["rule_version"] == "aml_rules_v3"
        assert body["finding_count"] == 2
        assert body["typology_counts"] == {"FAN_IN": 1, "LAYERING": 1}
        assert body["severity_counts"] == {"HIGH": 1, "MEDIUM": 1}
        assert body["aml_inbox_event_count"] == 1
        assert body["ledger_transaction_count"] == 2
        assert "not confirmed money laundering" in body["interpretation"]
    finally:
        engine.dispose()


def test_aml_findings_filters_and_returns_canonical_account_context(monkeypatch):
    client, engine = _client(monkeypatch)
    try:
        response = client.get("/aml/findings?typology=FAN_IN&severity=MEDIUM&search=Asha")
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        assert body["items"][0]["finding_id"] == "F1"
        assert body["items"][0]["subject_account"]["customer_name"] == "Asha Sharma"
        assert body["items"][0]["transaction"]["transaction_id"] == "TX1"
        assert body["items"][0]["evidence"]["distinct_senders"] == 4
    finally:
        engine.dispose()


def test_aml_finding_detail_returns_404_for_unknown_id(monkeypatch):
    client, engine = _client(monkeypatch)
    try:
        assert client.get("/aml/findings/UNKNOWN").status_code == 404
    finally:
        engine.dispose()


def test_aml_finding_filters_reject_unknown_typology_and_severity():
    client = TestClient(main.app)
    assert client.get("/aml/findings?typology=UNKNOWN").status_code == 422
    assert client.get("/aml/findings?severity=UNKNOWN").status_code == 422
