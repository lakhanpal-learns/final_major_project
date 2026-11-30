"""Controlled backfill of stored AML inbox events through the active V3 rules.

Dry-run is the default. Use --apply to persist findings; the CLI then requires
an explicit interactive confirmation. Historical rule versions are untouched.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import timezone
from typing import Any

from sqlalchemy import select

from app.db.database import create_db_engine, create_session_factory
from app.db.tables import AMLFindingRow, AMLEventInboxRow
from app.models.events import TransactionCreatedEvent
from app.services.aml_rules import RULE_VERSION, evaluate_aml_event, persist_aml_findings


def run_backfill(*, apply: bool = False) -> dict[str, Any]:
    """Evaluate all stored inbox events in transaction-time order.

    The function is idempotent because persistence uses the existing
    (transaction_id, typology, rule_version) uniqueness contract.
    """
    engine = create_db_engine()
    session_factory = create_session_factory(engine)
    try:
        with session_factory.begin() as session:
            inbox_rows = session.scalars(
                select(AMLEventInboxRow).order_by(AMLEventInboxRow.received_at, AMLEventInboxRow.event_id)
            ).all()
            events = [
                TransactionCreatedEvent.model_validate(row.payload)
                for row in inbox_rows
            ]
            events.sort(key=lambda event: (event.transaction.timestamp, str(event.event_id)))

            existing_rows = session.execute(
                select(AMLFindingRow.transaction_id, AMLFindingRow.typology).where(
                    AMLFindingRow.rule_version == RULE_VERSION
                )
            ).all()
            existing_keys = {(row.transaction_id, row.typology) for row in existing_rows}

            candidate_keys: set[tuple[str, str]] = set()
            candidate_counts: Counter[str] = Counter()
            inserted = 0

            for event in events:
                findings = evaluate_aml_event(session, event)
                for finding in findings:
                    key = (
                        finding.get("transaction_id", event.transaction.transaction_id),
                        finding["typology"],
                    )
                    if key not in existing_keys:
                        candidate_keys.add(key)
                if apply:
                    inserted += persist_aml_findings(session, event, findings)

            for _transaction_id, typology in candidate_keys:
                candidate_counts[typology] += 1

            result = {
                "mode": "apply" if apply else "dry_run",
                "rule_version": RULE_VERSION,
                "inbox_events_scanned": len(events),
                "existing_v3_findings_before_run": len(existing_keys),
                "new_unique_finding_candidates": len(candidate_keys),
                "candidate_counts_by_typology": dict(sorted(candidate_counts.items())),
            }
            if apply:
                result["findings_inserted"] = inserted
        return result
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill stored AML inbox events through AML V3.")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Persist V3 findings. Without this flag, the command only performs a dry run.",
    )
    args = parser.parse_args()

    if args.apply:
        confirmation = input(
            f"This will write AML findings for {RULE_VERSION}. "
            "Existing historical versions will be retained. Type APPLY to continue: "
        )
        if confirmation != "APPLY":
            print("Cancelled; no findings were written.")
            return

    result = run_backfill(apply=args.apply)
    print(json.dumps(result, indent=2, default=str))


if __name__ == "__main__":
    main()
