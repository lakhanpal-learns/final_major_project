from datetime import datetime, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import main
from app.db.database import Base
from app.db.tables import (
    AccountRow, AMLFindingRow, AMLInvestigationHistoryRow, AMLInvestigationRow,
    CustomerRow, TransactionRow,
)


def _client(monkeypatch, tmp_path):
    # File-backed SQLite preserves data when API requests dispose their engines.
    engine = create_engine(
        f"sqlite:///{(tmp_path / 'aml_investigations.db').as_posix()}"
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
        session.add_all([
            AMLFindingRow(
                finding_id="F1", event_id="EV1", transaction_id="TX1",
                typology="FAN_IN", subject_account_id="A2",
                related_account_ids=["A1"], evidence={"distinct_senders": 4},
                severity="MEDIUM", rule_version="aml_rules_v3", created_at=now,
            ),
            AMLFindingRow(
                finding_id="F2", event_id="EV2", transaction_id="TX2",
                typology="LAYERING", subject_account_id="A1",
                related_account_ids=["A2"], evidence={"chain_edges": 3},
                severity="HIGH", rule_version="aml_rules_v3", created_at=now,
            ),
        ])
    monkeypatch.setattr(main, "create_db_engine", lambda: engine)
    return TestClient(main.app), engine


def test_create_aml_investigation_and_record_opening_history(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        response = client.post("/aml/investigations", json={
            "finding_id": "F1", "assigned_to": "analyst-1",
            "note": "Review linked account activity",
        })
        assert response.status_code == 201
        payload = response.json()
        assert payload["status"] == "OPEN"
        assert payload["finding_id"] == "F1"
        assert payload["finding"]["typology"] == "FAN_IN"
        assert payload["history"][0]["action"] == "OPENED"
        assert payload["history"][0]["note"] == "Review linked account activity"
    finally:
        engine.dispose()


def test_unknown_finding_returns_404_and_duplicate_case_returns_409(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        assert client.post(
            "/aml/investigations", json={"finding_id": "UNKNOWN"}
        ).status_code == 404
        assert client.post(
            "/aml/investigations", json={"finding_id": "F1"}
        ).status_code == 201
        duplicate = client.post(
            "/aml/investigations", json={"finding_id": "F1"}
        )
        assert duplicate.status_code == 409
    finally:
        engine.dispose()


def test_update_case_appends_history_and_does_not_modify_source_finding(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        opened = client.post(
            "/aml/investigations", json={"finding_id": "F1"}
        ).json()
        response = client.patch(
            f"/aml/investigations/{opened['investigation_id']}",
            json={
                "status": "UNDER_REVIEW", "assigned_to": "analyst-2",
                "note": "Checked transaction evidence",
            },
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "UNDER_REVIEW"
        assert payload["assigned_to"] == "analyst-2"
        assert len(payload["history"]) == 2
        assert payload["history"][1]["action"] == (
            "STATUS_CHANGED+ASSIGNEE_CHANGED+NOTE_ADDED"
        )
        with sessionmaker(bind=engine)() as session:
            finding = session.get(AMLFindingRow, "F1")
            assert finding.typology == "FAN_IN"
            assert finding.evidence == {"distinct_senders": 4}
    finally:
        engine.dispose()


def test_closed_case_cannot_be_reopened(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        opened = client.post(
            "/aml/investigations", json={"finding_id": "F1"}
        ).json()
        case_id = opened["investigation_id"]
        closed = client.patch(
            f"/aml/investigations/{case_id}", json={"status": "CLOSED"}
        )
        assert closed.status_code == 200
        assert closed.json()["closed_at_utc"] is not None
        reopened = client.patch(
            f"/aml/investigations/{case_id}", json={"status": "OPEN"}
        )
        assert reopened.status_code == 409
    finally:
        engine.dispose()


def test_list_filter_pagination_detail_and_unknown_case(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        first = client.post(
            "/aml/investigations", json={"finding_id": "F1"}
        ).json()
        client.post("/aml/investigations", json={"finding_id": "F2"})
        listed = client.get("/aml/investigations?status=OPEN&limit=1")
        assert listed.status_code == 200
        assert listed.json()["total"] == 2
        assert len(listed.json()["items"]) == 1
        assert client.get(
            f"/aml/investigations/{first['investigation_id']}"
        ).status_code == 200
        assert client.get("/aml/investigations/UNKNOWN").status_code == 404
        assert client.get("/aml/investigations?status=INVALID").status_code == 422
    finally:
        engine.dispose()


def test_empty_update_is_rejected(monkeypatch, tmp_path):
    client, engine = _client(monkeypatch, tmp_path)
    try:
        opened = client.post(
            "/aml/investigations", json={"finding_id": "F1"}
        ).json()
        response = client.patch(
            f"/aml/investigations/{opened['investigation_id']}", json={}
        )
        assert response.status_code == 409
    finally:
        engine.dispose()
