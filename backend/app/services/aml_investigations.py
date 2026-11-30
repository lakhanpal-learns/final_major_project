"""AML investigation workflow, separate from immutable rule findings."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.tables import AMLFindingRow, AMLInvestigationHistoryRow, AMLInvestigationRow
from app.services.aml_monitoring import get_aml_finding

INVESTIGATION_STATUSES = {"OPEN", "UNDER_REVIEW", "CLOSED"}


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _history_payload(row: AMLInvestigationHistoryRow) -> dict:
    return {
        "history_id": row.history_id,
        "action": row.action,
        "status": row.status,
        "assigned_to": row.assigned_to,
        "note": row.note,
        "created_at_utc": _iso(row.created_at),
    }


def _case_payload(session: Session, row: AMLInvestigationRow) -> dict:
    history = session.scalars(
        select(AMLInvestigationHistoryRow)
        .where(AMLInvestigationHistoryRow.investigation_id == row.investigation_id)
        .order_by(AMLInvestigationHistoryRow.created_at, AMLInvestigationHistoryRow.history_id)
    ).all()
    return {
        "investigation_id": row.investigation_id,
        "finding_id": row.finding_id,
        "status": row.status,
        "assigned_to": row.assigned_to,
        "created_at_utc": _iso(row.created_at),
        "updated_at_utc": _iso(row.updated_at),
        "closed_at_utc": _iso(row.closed_at),
        "finding": get_aml_finding(session, row.finding_id),
        "history": [_history_payload(item) for item in history],
    }


def list_aml_investigations(
    session: Session, *, status: str | None = None, limit: int = 25, offset: int = 0
) -> dict:
    statement = select(AMLInvestigationRow)
    if status:
        statement = statement.where(AMLInvestigationRow.status == status)
    total = int(session.scalar(
        select(func.count()).select_from(statement.subquery())
    ) or 0)
    rows = session.scalars(
        statement.order_by(AMLInvestigationRow.updated_at.desc())
        .offset(offset).limit(limit)
    ).all()
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "items": [_case_payload(session, row) for row in rows],
    }


def get_aml_investigation(session: Session, investigation_id: str) -> dict | None:
    row = session.get(AMLInvestigationRow, investigation_id)
    return _case_payload(session, row) if row else None


def create_aml_investigation(
    session: Session, *, finding_id: str, assigned_to: str | None, note: str | None
) -> dict:
    if session.get(AMLFindingRow, finding_id) is None:
        raise LookupError("AML finding not found")
    existing = session.scalar(
        select(AMLInvestigationRow).where(AMLInvestigationRow.finding_id == finding_id)
    )
    if existing:
        raise FileExistsError("An investigation already exists for this AML finding")

    now = datetime.now(timezone.utc)
    row = AMLInvestigationRow(
        investigation_id=str(uuid4()),
        finding_id=finding_id,
        status="OPEN",
        assigned_to=assigned_to,
        created_at=now,
        updated_at=now,
        closed_at=None,
    )
    session.add(row)
    try:
        session.flush()
        session.add(AMLInvestigationHistoryRow(
            history_id=str(uuid4()),
            investigation_id=row.investigation_id,
            action="OPENED",
            status="OPEN",
            assigned_to=assigned_to,
            note=note,
            created_at=now,
        ))
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise FileExistsError(
            "An investigation already exists for this AML finding"
        ) from exc
    return _case_payload(session, row)


def update_aml_investigation(
    session: Session, *, investigation_id: str, status: str | None,
    assigned_to: str | None, update_assignee: bool, note: str | None,
) -> dict | None:
    row = session.get(AMLInvestigationRow, investigation_id)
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
            raise ValueError("Closed investigations cannot be reopened")
        row.status = status
        row.closed_at = now if status == "CLOSED" else None
        action_parts.append("STATUS_CHANGED")
    if update_assignee:
        row.assigned_to = assigned_to
        action_parts.append("ASSIGNEE_CHANGED")
    if note is not None:
        action_parts.append("NOTE_ADDED")

    row.updated_at = now
    session.add(AMLInvestigationHistoryRow(
        history_id=str(uuid4()),
        investigation_id=row.investigation_id,
        action="+".join(action_parts),
        status=row.status,
        assigned_to=row.assigned_to,
        note=note,
        created_at=now,
    ))
    session.commit()
    return _case_payload(session, row)
