from datetime import datetime, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import main
from app.db.database import Base
from app.db.tables import (
    AccountRow, CustomerRow, FraudInvestigationRow, FraudPredictionRow, TransactionRow,
)


def _seeded_client(monkeypatch, tmp_path):
    database_path = tmp_path / "fraud_monitoring_test.db"
    engine = create_engine(
        f"sqlite:///{database_path}",
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    now = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)
    with factory() as session:
        session.add_all([
            CustomerRow(customer_id="C1", full_name="Asha Sharma", customer_type="PERSON", city="Delhi", created_at=now),
            CustomerRow(customer_id="C2", full_name="Ravi Kumar", customer_type="PERSON", city="Mumbai", created_at=now),
            AccountRow(account_id="A1", account_number="10000001", customer_id="C1", account_type="SAVINGS", currency="INR", balance=Decimal("900.00"), status="ACTIVE", opened_at=now),
            AccountRow(account_id="A2", account_number="10000002", customer_id="C2", account_type="CURRENT", currency="INR", balance=Decimal("100.00"), status="ACTIVE", opened_at=now),
            TransactionRow(transaction_id="TX1", sender_account_id="A1", receiver_account_id="A2", amount=Decimal("100.00"), currency="INR", transaction_type="TRANSFER", channel="UPI", status="COMPLETED", timestamp=now),
            FraudPredictionRow(transaction_id="TX1", event_id="EV1", model_version="rf-v2", fraud_probability=Decimal("0.91"), decision_threshold=Decimal("0.42"), predicted_is_fraud=True, feature_snapshot={}, created_at=now),
        ])
        session.commit()

    def fake_engine():
        return engine

    monkeypatch.setattr(main, "create_db_engine", fake_engine)
    return TestClient(main.app), engine


def test_fraud_summary_uses_persisted_prediction_counts(monkeypatch, tmp_path):
    client, engine = _seeded_client(monkeypatch, tmp_path)
    try:
        response = client.get("/fraud/summary")
        assert response.status_code == 200
        payload = response.json()
        assert payload["prediction_count"] == 1
        assert payload["predicted_fraud_count"] == 1
        assert payload["predicted_not_fraud_count"] == 0
        assert payload["latest_model_version"] == "rf-v2"
        assert "not confirmed fraud" in payload["interpretation"]
    finally:
        engine.dispose()


def test_fraud_prediction_list_filters_and_joins_canonical_accounts(monkeypatch, tmp_path):
    client, engine = _seeded_client(monkeypatch, tmp_path)
    try:
        response = client.get("/fraud/predictions?predicted_is_fraud=true&min_probability=0.8&search=Asha")
        assert response.status_code == 200
        payload = response.json()
        assert payload["total"] == 1
        assert payload["items"][0]["sender"]["customer_name"] == "Asha Sharma"
        assert payload["items"][0]["receiver"]["account_number"] == "10000002"
    finally:
        engine.dispose()


def test_fraud_prediction_detail_returns_404_for_unknown_transaction(monkeypatch, tmp_path):
    client, engine = _seeded_client(monkeypatch, tmp_path)
    try:
        response = client.get("/fraud/predictions/UNKNOWN")
        assert response.status_code == 404
    finally:
        engine.dispose()


def test_fraud_prediction_filters_reject_invalid_ranges():
    client = TestClient(main.app)
    assert client.get("/fraud/predictions?min_probability=0.9&max_probability=0.2").status_code == 422
    assert client.get("/fraud/predictions?since=2026-11-30T00:00:00Z&until=2026-11-29T00:00:00Z").status_code == 422


def test_fraud_monitoring_hides_transactions_with_active_investigations(monkeypatch, tmp_path):
    client, engine = _seeded_client(monkeypatch, tmp_path)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    try:
        with factory() as session:
            case = FraudInvestigationRow(
                investigation_id="CASE1",
                transaction_id="TX1",
                status="OPEN",
                assigned_to=None,
                created_at=datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc),
                updated_at=datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc),
                closed_at=None,
            )
            session.add(case)
            session.commit()

        # OPEN and UNDER_REVIEW cases are excluded from the monitoring queue.
        assert client.get("/fraud/predictions").json()["total"] == 0
        with factory() as session:
            case = session.get(FraudInvestigationRow, "CASE1")
            case.status = "UNDER_REVIEW"
            session.commit()
        assert client.get("/fraud/predictions").json()["total"] == 0

        # A closed case no longer suppresses the original prediction.
        with factory() as session:
            case = session.get(FraudInvestigationRow, "CASE1")
            case.status = "CLOSED"
            session.commit()
        response = client.get("/fraud/predictions")
        assert response.status_code == 200
        assert response.json()["total"] == 1
        assert response.json()["items"][0]["transaction_id"] == "TX1"
    finally:
        engine.dispose()
