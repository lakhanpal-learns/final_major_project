from datetime import datetime, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import main
from app.db.database import Base
from app.db.tables import AccountRow, CustomerRow, FraudPredictionRow, TransactionRow


def _client(monkeypatch, tmp_path):
    # File-backed SQLite survives the API's per-request engine.dispose().
    engine = create_engine("sqlite:///" + str(tmp_path / "investigations.db"))
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    now = datetime(2026, 11, 29, 10, 0, tzinfo=timezone.utc)
    with factory() as session:
        session.add_all([
            CustomerRow(customer_id="C1", full_name="Asha Sharma", customer_type="PERSON", city="Delhi", created_at=now),
            CustomerRow(customer_id="C2", full_name="Ravi Kumar", customer_type="PERSON", city="Mumbai", created_at=now),
            AccountRow(account_id="A1", account_number="10000001", customer_id="C1", account_type="SAVINGS", currency="INR", balance=Decimal("900"), status="ACTIVE", opened_at=now),
            AccountRow(account_id="A2", account_number="10000002", customer_id="C2", account_type="CURRENT", currency="INR", balance=Decimal("100"), status="ACTIVE", opened_at=now),
            TransactionRow(transaction_id="TX1", sender_account_id="A1", receiver_account_id="A2", amount=Decimal("100"), currency="INR", transaction_type="TRANSFER", channel="UPI", status="COMPLETED", timestamp=now),
            FraudPredictionRow(transaction_id="TX1", event_id="EV1", model_version="rf-v2", fraud_probability=Decimal("0.91"), decision_threshold=Decimal("0.42"), predicted_is_fraud=True, feature_snapshot={}, created_at=now),
            TransactionRow(transaction_id="TX2", sender_account_id="A1", receiver_account_id="A2", amount=Decimal("50"), currency="INR", transaction_type="TRANSFER", channel="UPI", status="COMPLETED", timestamp=now),
            FraudPredictionRow(transaction_id="TX2", event_id="EV2", model_version="rf-v2", fraud_probability=Decimal("0.1"), decision_threshold=Decimal("0.42"), predicted_is_fraud=False, feature_snapshot={}, created_at=now),
        ])
        session.commit()
    monkeypatch.setattr(main, "create_db_engine", lambda: engine)
    return TestClient(main.app), engine


def test_create_investigation_for_predicted_fraud_and_record_opening_history(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        response = client.post("/fraud/investigations", json={"transaction_id": "TX1", "assigned_to": "analyst-1", "note": "Review unusual transfer"})
        assert response.status_code == 201
        payload = response.json()
        assert payload["status"] == "OPEN"
        assert payload["prediction"]["predicted_is_fraud"] is True
        assert payload["history"][0]["action"] == "OPENED"
        assert payload["history"][0]["note"] == "Review unusual transfer"
    finally:
        engine.dispose()


def test_cannot_open_investigation_for_not_flagged_prediction(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        response = client.post("/fraud/investigations", json={"transaction_id": "TX2"})
        assert response.status_code == 409
    finally:
        engine.dispose()


def test_duplicate_investigation_is_rejected(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        first = client.post("/fraud/investigations", json={"transaction_id": "TX1"})
        second = client.post("/fraud/investigations", json={"transaction_id": "TX1"})
        assert first.status_code == 201
        assert second.status_code == 409
    finally:
        engine.dispose()


def test_update_status_and_note_appends_history_without_changing_prediction(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        opened = client.post("/fraud/investigations", json={"transaction_id": "TX1"}).json()
        response = client.patch(f"/fraud/investigations/{opened['investigation_id']}", json={"status": "UNDER_REVIEW", "note": "Checked account activity"})
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "UNDER_REVIEW"
        assert len(payload["history"]) == 2
        with sessionmaker(bind=engine)() as session:
            prediction = session.get(FraudPredictionRow, "TX1")
            assert prediction.predicted_is_fraud is True
    finally:
        engine.dispose()


def test_close_investigation_sets_closed_timestamp_and_blocks_reopen(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        opened = client.post("/fraud/investigations", json={"transaction_id": "TX1"}).json()
        closed = client.patch(f"/fraud/investigations/{opened['investigation_id']}", json={"status": "CLOSED"})
        assert closed.status_code == 200
        assert closed.json()["closed_at_utc"] is not None
        reopened = client.patch(f"/fraud/investigations/{opened['investigation_id']}", json={"status": "OPEN"})
        assert reopened.status_code == 409
    finally:
        engine.dispose()


def test_investigation_list_filter_and_unknown_detail(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        opened = client.post("/fraud/investigations", json={"transaction_id": "TX1"}).json()
        listed = client.get("/fraud/investigations?status=OPEN")
        assert listed.status_code == 200 and listed.json()["total"] == 1
        assert client.get("/fraud/investigations/unknown").status_code == 404
        assert client.get(f"/fraud/investigations/{opened['investigation_id']}").status_code == 200
    finally:
        engine.dispose()
