from datetime import datetime, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import main
from app.db.database import Base
from app.db.tables import AccountRow, CustomerRow, TransactionRow


def _client(monkeypatch, tmp_path):
    # File-backed SQLite survives the API route disposing its engine per request.
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'analyst_workspace.db').as_posix()}"
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    now = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)
    with factory.begin() as session:
        session.add_all([
            CustomerRow(customer_id="C1", full_name="Asha Sharma", customer_type="PERSON", city="Mohali", created_at=now),
            CustomerRow(customer_id="C2", full_name="Ravi Kumar", customer_type="PERSON", city="Chandigarh", created_at=now),
        ])
        session.add_all([
            AccountRow(account_id="A1", account_number="10000001", customer_id="C1", account_type="SAVINGS", currency="INR", balance=Decimal("900.00"), status="ACTIVE", opened_at=now),
            AccountRow(account_id="A2", account_number="10000002", customer_id="C1", account_type="CURRENT", currency="INR", balance=Decimal("100.00"), status="ACTIVE", opened_at=now),
            AccountRow(account_id="A3", account_number="10000003", customer_id="C2", account_type="SAVINGS", currency="INR", balance=Decimal("500.00"), status="CLOSED", opened_at=now),
        ])
        session.add_all([
            TransactionRow(
                transaction_id="TX1", sender_account_id="A1", receiver_account_id="A2",
                amount=Decimal("100.00"), currency="INR", transaction_type="TRANSFER",
                channel="UPI", status="COMPLETED", timestamp=now,
                is_fraud=True, is_aml_suspicious=True, fraud_scenario="TEST_ONLY", aml_typology="TEST_ONLY",
            ),
            TransactionRow(
                transaction_id="TX2", sender_account_id="A2", receiver_account_id="A3",
                amount=Decimal("200.00"), currency="INR", transaction_type="TRANSFER",
                channel="NEFT", status="FAILED", timestamp=now,
            ),
        ])
    monkeypatch.setattr(main, "create_db_engine", lambda: engine)
    return TestClient(main.app), engine


def test_analyst_overview_reports_only_canonical_ledger_counts(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        response = client.get("/analyst/overview")
        assert response.status_code == 200
        body = response.json()
        assert body["customer_count"] == 2
        assert body["account_count"] == 3
        assert body["transaction_count"] == 2
        assert body["transaction_status_counts"] == {"COMPLETED": 1, "FAILED": 1}
        assert body["transaction_channel_counts"] == {"NEFT": 1, "UPI": 1}
        assert body["transaction_amount_by_currency"] == [
            {"currency": "INR", "amount": "300.00", "transaction_count": 2}
        ]
    finally:
        engine.dispose()


def test_customer_search_and_detail_include_accounts_but_not_detection_labels(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        listing = client.get("/analyst/customers?search=Asha").json()
        assert listing["total"] == 1
        detail_response = client.get("/analyst/customers/C1")
        assert detail_response.status_code == 200
        detail = detail_response.json()
        assert detail["account_count"] == 2
        assert detail["transaction_count"] == 2
        assert "is_fraud" not in str(detail).lower()
        assert "aml_typology" not in str(detail).lower()
    finally:
        engine.dispose()


def test_account_list_and_detail_show_balance_and_related_transactions(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        listing = client.get("/analyst/accounts?status=ACTIVE").json()
        assert listing["total"] == 2
        detail = client.get("/analyst/accounts/A1").json()
        assert detail["balance"] == "900.00"
        assert detail["transaction_count"] == 1
        assert detail["transactions"][0]["transaction_id"] == "TX1"
    finally:
        engine.dispose()


def test_transaction_filters_and_detail_exclude_synthetic_detection_metadata(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        listing = client.get("/analyst/transactions?channel=UPI&status=COMPLETED").json()
        assert listing["total"] == 1
        detail_response = client.get("/analyst/transactions/TX1")
        assert detail_response.status_code == 200
        detail = detail_response.json()
        assert detail["amount"] == "100.00"
        assert detail["sender_account_number"] == "10000001"
        assert "fraud" not in str(detail).lower()
        assert "aml" not in str(detail).lower()
    finally:
        engine.dispose()


def test_analyst_detail_routes_return_404_for_unknown_records(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        assert client.get("/analyst/customers/UNKNOWN").status_code == 404
        assert client.get("/analyst/accounts/UNKNOWN").status_code == 404
        assert client.get("/analyst/transactions/UNKNOWN").status_code == 404
    finally:
        engine.dispose()
