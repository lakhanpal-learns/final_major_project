"""Read-only query services for persisted AML rule findings."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.tables import (
    AccountRow, AMLFindingRow, AMLEventInboxRow, CustomerRow, TransactionRow,
)
from app.services.aml_rules import RULE_VERSION


def _iso(value):
    return value.isoformat() if value is not None else None


def _finding_query():
    statement = (
        select(AMLFindingRow, TransactionRow, AccountRow, CustomerRow)
        .join(TransactionRow, TransactionRow.transaction_id == AMLFindingRow.transaction_id)
        .join(AccountRow, AccountRow.account_id == AMLFindingRow.subject_account_id)
        .join(CustomerRow, CustomerRow.customer_id == AccountRow.customer_id)
    )
    return statement


def _payload(finding, transaction, account, customer) -> dict[str, Any]:
    return {
        "finding_id": finding.finding_id,
        "event_id": finding.event_id,
        "rule_version": finding.rule_version,
        "typology": finding.typology,
        "severity": finding.severity,
        "subject_account": {
            "account_id": account.account_id,
            "account_number": account.account_number,
            "account_type": account.account_type,
            "customer_id": customer.customer_id,
            "customer_name": customer.full_name,
        },
        "related_account_ids": finding.related_account_ids,
        "transaction": {
            "transaction_id": transaction.transaction_id,
            "amount": str(transaction.amount),
            "currency": transaction.currency,
            "channel": transaction.channel,
            "transaction_type": transaction.transaction_type,
            "status": transaction.status,
            "timestamp_utc": _iso(transaction.timestamp),
        },
        "evidence": finding.evidence,
        "created_at_utc": _iso(finding.created_at),
    }


def get_aml_summary(session: Session, *, rule_version: str = RULE_VERSION) -> dict[str, Any]:
    """Summarize persisted findings for one rule version, excluding historical versions by default."""
    base = select(AMLFindingRow).where(AMLFindingRow.rule_version == rule_version)
    total = int(session.scalar(select(func.count()).select_from(base.subquery())) or 0)
    inbox_count = int(session.scalar(select(func.count()).select_from(AMLEventInboxRow)) or 0)
    ledger_count = int(session.scalar(select(func.count()).select_from(TransactionRow)) or 0)
    typology_rows = session.execute(
        select(AMLFindingRow.typology, func.count())
        .where(AMLFindingRow.rule_version == rule_version)
        .group_by(AMLFindingRow.typology)
        .order_by(AMLFindingRow.typology)
    ).all()
    severity_rows = session.execute(
        select(AMLFindingRow.severity, func.count())
        .where(AMLFindingRow.rule_version == rule_version)
        .group_by(AMLFindingRow.severity)
        .order_by(AMLFindingRow.severity)
    ).all()
    latest = session.scalar(
        select(AMLFindingRow.created_at)
        .where(AMLFindingRow.rule_version == rule_version)
        .order_by(AMLFindingRow.created_at.desc())
        .limit(1)
    )
    return {
        "rule_version": rule_version,
        "finding_count": total,
        "typology_counts": {name: int(count) for name, count in typology_rows},
        "severity_counts": {name: int(count) for name, count in severity_rows},
        "aml_inbox_event_count": inbox_count,
        "ledger_transaction_count": ledger_count,
        "inbox_to_ledger_coverage": (inbox_count / ledger_count) if ledger_count else 0.0,
        "latest_finding_at_utc": _iso(latest),
        "interpretation": (
            "Findings are synthetic rule-based investigation leads, not confirmed money laundering."
        ),
    }


def list_aml_findings(
    session: Session, *, limit: int = 25, offset: int = 0,
    typology: str | None = None, severity: str | None = None,
    rule_version: str = RULE_VERSION, search: str | None = None,
) -> dict[str, Any]:
    statement = _finding_query().where(AMLFindingRow.rule_version == rule_version)
    if typology:
        statement = statement.where(AMLFindingRow.typology == typology)
    if severity:
        statement = statement.where(AMLFindingRow.severity == severity)
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(or_(
            AMLFindingRow.transaction_id.ilike(term),
            AccountRow.account_number.ilike(term),
            CustomerRow.full_name.ilike(term),
        ))
    total = int(session.scalar(
        statement.with_only_columns(func.count()).order_by(None)
    ) or 0)
    rows = session.execute(
        statement.order_by(AMLFindingRow.created_at.desc(), AMLFindingRow.finding_id)
        .offset(offset).limit(limit)
    ).all()
    return {
        "total": total, "limit": limit, "offset": offset,
        "rule_version": rule_version,
        "items": [_payload(*row) for row in rows],
    }


def get_aml_finding(session: Session, finding_id: str) -> dict[str, Any] | None:
    row = session.execute(
        _finding_query().where(AMLFindingRow.finding_id == finding_id)
    ).first()
    return _payload(*row) if row else None
