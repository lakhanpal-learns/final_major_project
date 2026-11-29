"""Fraud investigation workflow, kept separate from model predictions."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.tables import (
    FraudInvestigationNoteRow,
    FraudInvestigationRow,
    FraudPredictionRow,
)

INVESTIGATION_STATUSES = {"OPEN", "UNDER_REVIEW", "CLOSED"}


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _history_payload(row: FraudInvestigationNoteRow) -> dict:
    return {
        "history_id": row.history_id,
        "action": row.action,
        "status": row.status,
        "assigned_to": row.assigned_to,
        "note": row.note,
        "created_at_utc": _iso(row.created_at),
    }


def _investigation_payload(session: Session, row: FraudInvestigationRow) -> dict:
    prediction = session.get(FraudPredictionRow, row.transaction_id)
    history = session.scalars(
        select(FraudInvestigationNoteRow)
        .where(FraudInvestigationNoteRow.investigation_id == row.investigation_id)
        .order_by(FraudInvestigationNoteRow.created_at, FraudInvestigationNoteRow.history_id)
    ).all()
    return {
        "investigation_id": row.investigation_id,
        "transaction_id": row.transaction_id,
        "status": row.status,
        "assigned_to": row.assigned_to,
        "created_at_utc": _iso(row.created_at),
        "updated_at_utc": _iso(row.updated_at),
        "closed_at_utc": _iso(row.closed_at),
        "prediction": {
            "model_version": prediction.model_version,
            "fraud_probability": float(prediction.fraud_probability),
            "decision_threshold": float(prediction.decision_threshold),
            "predicted_is_fraud": bool(prediction.predicted_is_fraud),
        } if prediction else None,
        "history": [_history_payload(item) for item in history],
    }


def list_investigations(
    session: Session, *, status: str | None = None, limit: int = 25, offset: int = 0
) -> dict:
    statement = select(FraudInvestigationRow)
    if status:
        statement = statement.where(FraudInvestigationRow.status == status)
    total = len(session.scalars(statement).all())
    rows = session.scalars(
        statement.order_by(FraudInvestigationRow.updated_at.desc())
        .offset(offset).limit(limit)
    ).all()
    return {"total": total, "limit": limit, "offset": offset,
            "items": [_investigation_payload(session, row) for row in rows]}


def get_investigation(session: Session, investigation_id: str) -> dict | None:
    row = session.get(FraudInvestigationRow, investigation_id)
    return _investigation_payload(session, row) if row else None


def create_investigation(
    session: Session, *, transaction_id: str, assigned_to: str | None, note: str | None
) -> dict:
    prediction = session.get(FraudPredictionRow, transaction_id)
    if prediction is None:
        raise LookupError("Fraud prediction not found for transaction")
    if not prediction.predicted_is_fraud:
        raise ValueError("Investigations can only be opened for transactions predicted as fraud")
    existing = session.scalar(
        select(FraudInvestigationRow).where(
            FraudInvestigationRow.transaction_id == transaction_id
        )
    )
    if existing:
        raise FileExistsError("An investigation already exists for this transaction")
    now = datetime.now(timezone.utc)
    row = FraudInvestigationRow(
        investigation_id=str(uuid4()), transaction_id=transaction_id, status="OPEN",
        assigned_to=assigned_to, created_at=now, updated_at=now, closed_at=None,
    )
    session.add(row)
    session.flush()
    session.add(FraudInvestigationNoteRow(
        history_id=str(uuid4()), investigation_id=row.investigation_id,
        action="OPENED", status="OPEN", assigned_to=assigned_to, note=note, created_at=now,
    ))
    session.commit()
    return _investigation_payload(session, row)


def update_investigation(
    session: Session, *, investigation_id: str, status: str | None,
    assigned_to: str | None, update_assignee: bool, note: str | None,
) -> dict | None:
    row = session.get(FraudInvestigationRow, investigation_id)
    if row is None:
        return None
    if status is None and not update_assignee and note is None:
        raise ValueError("At least one of status, assigned_to, or note must be provided")
    now = datetime.now(timezone.utc)
    action_parts = []
    if status is not None:
        if status not in INVESTIGATION_STATUSES:
            raise ValueError("Invalid investigation status")
        if row.status == "CLOSED" and status != "CLOSED":
            raise ValueError("Closed investigations cannot be reopened in this workflow")
        row.status = status
        row.closed_at = now if status == "CLOSED" else None
        action_parts.append("STATUS_CHANGED")
    if update_assignee:
        row.assigned_to = assigned_to
        action_parts.append("ASSIGNEE_CHANGED")
    if note is not None:
        action_parts.append("NOTE_ADDED")
    row.updated_at = now
    session.add(FraudInvestigationNoteRow(
        history_id=str(uuid4()), investigation_id=row.investigation_id,
        action="+".join(action_parts), status=row.status, assigned_to=row.assigned_to,
        note=note, created_at=now,
    ))
    session.commit()
    return _investigation_payload(session, row)
