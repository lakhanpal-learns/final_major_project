"""Evaluate AML rules directly against an isolated generated CSV cohort.

This command uses an in-memory SQLite database. It does not connect to or modify
the configured PostgreSQL database or Kafka. Synthetic labels are loaded only
for post-hoc evaluation and are never included in TransactionCreatedEvent.
"""
from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import Index, create_engine
from sqlalchemy.orm import Session

from app.db.database import Base
from app.db.tables import (
    AccountRow,
    CustomerRow,
    TransactionRow,
)
from app.models.events import TransactionCreatedEvent
from app.services.aml_evaluation import build_aml_evaluation_report
from app.services.aml_rules import RULE_VERSION, evaluate_aml_event


def _read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise FileNotFoundError(f"Required generated dataset file not found: {path}")
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _dt(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _bool(value: str) -> bool:
    return value.strip().lower() in {"true", "1", "yes"}


def evaluate_dataset(input_dir: Path, output_dir: Path) -> dict:
    customers = _read_csv(input_dir / "customers.csv")
    accounts = _read_csv(input_dir / "accounts.csv")
    transactions = _read_csv(input_dir / "transactions.csv")
    if not transactions:
        raise ValueError("Generated transaction dataset is empty")

    engine = create_engine("sqlite+pysqlite:///:memory:")
    Base.metadata.create_all(engine)
    Index("ix_eval_tx_status_timestamp", TransactionRow.status, TransactionRow.timestamp).create(engine)
    Index("ix_eval_tx_sender_timestamp", TransactionRow.sender_account_id, TransactionRow.timestamp).create(engine)
    Index("ix_eval_tx_receiver_timestamp", TransactionRow.receiver_account_id, TransactionRow.timestamp).create(engine)
    try:
        with Session(engine) as session:
            session.add_all([
                CustomerRow(
                    customer_id=row["customer_id"],
                    full_name=row["full_name"],
                    customer_type=row["customer_type"],
                    city=row["city"],
                    created_at=_dt(row["created_at"]),
                )
                for row in customers
            ])
            session.flush()
            session.add_all([
                AccountRow(
                    account_id=row["account_id"],
                    account_number=row["account_number"],
                    customer_id=row["customer_id"],
                    account_type=row["account_type"],
                    currency=row["currency"],
                    balance=Decimal(row["balance"]),
                    status=row["status"],
                    opened_at=_dt(row["opened_at"]),
                )
                for row in accounts
            ])
            session.flush()

            transaction_rows = [
                TransactionRow(
                    transaction_id=row["transaction_id"],
                    sender_account_id=row["sender_account_id"],
                    receiver_account_id=row["receiver_account_id"],
                    amount=Decimal(row["amount"]),
                    currency=row.get("currency") or "INR",
                    transaction_type=row.get("transaction_type") or "TRANSFER",
                    channel=row["channel"],
                    status=row.get("status") or "COMPLETED",
                    timestamp=_dt(row["timestamp"]),
                    sender_balance_before=Decimal(row["sender_balance_before"]) if row.get("sender_balance_before") else None,
                    sender_balance_after=Decimal(row["sender_balance_after"]) if row.get("sender_balance_after") else None,
                    receiver_balance_before=Decimal(row["receiver_balance_before"]) if row.get("receiver_balance_before") else None,
                    receiver_balance_after=Decimal(row["receiver_balance_after"]) if row.get("receiver_balance_after") else None,
                    is_fraud=_bool(row.get("is_fraud", "false")),
                    is_aml_suspicious=_bool(row.get("is_aml_suspicious", "false")),
                    fraud_scenario=row.get("fraud_scenario") or None,
                    aml_typology=row.get("aml_typology") or None,
                )
                for row in transactions
            ]
            session.add_all(transaction_rows)
            session.flush()

            ordered = sorted(
                transaction_rows,
                key=lambda row: (_dt(row.timestamp.isoformat()), row.transaction_id),
            )
            all_findings: list[dict] = []
            for index, row in enumerate(ordered, start=1):
                event_time = _dt(row.timestamp.isoformat())
                event = TransactionCreatedEvent.model_validate({
                    "event_id": str(uuid5(NAMESPACE_URL, f"sentinel-aml-offline:{row.transaction_id}")),
                    "event_type": "bank.transaction.created.v1",
                    "event_version": 1,
                    "occurred_at": event_time.isoformat(),
                    "transaction": {
                        "transaction_id": row.transaction_id,
                        "sender_account_id": row.sender_account_id,
                        "receiver_account_id": row.receiver_account_id,
                        "amount": str(row.amount),
                        "currency": row.currency,
                        "transaction_type": row.transaction_type,
                        "channel": row.channel,
                        "status": row.status,
                        "timestamp": event_time.isoformat(),
                    },
                })
                findings = evaluate_aml_event(session, event)
                all_findings.extend(findings)
                if index % 1000 == 0:
                    print(f"  evaluated {index:,}/{len(ordered):,} transactions; findings={len(all_findings):,}", flush=True)

            transaction_data = [
                {
                    "transaction_id": row.transaction_id,
                    "is_aml_suspicious": row.is_aml_suspicious,
                    "aml_typology": row.aml_typology,
                }
                for row in transaction_rows
            ]
            finding_data = [
                {"transaction_id": item["transaction_id"], "typology": item["typology"]}
                for item in all_findings
            ]

        report, details = build_aml_evaluation_report(
            transaction_data,
            finding_data,
            total_ledger_transactions=len(transaction_rows),
            inbox_event_count=len(transaction_rows),
        )
        report["rule_version"] = RULE_VERSION
        report["dataset_source"] = str(input_dir)
        report["evaluation_mode"] = "isolated in-memory SQLite; no PostgreSQL/Kafka access"
        report["generated_at_utc"] = datetime.now(timezone.utc).isoformat()

        output_dir.mkdir(parents=True, exist_ok=True)
        (output_dir / "aml_rule_evaluation.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8"
        )
        detail_path = output_dir / "aml_rule_evaluation_transactions.csv"
        fields = [
            "transaction_id", "is_aml_suspicious", "aml_typology",
            "predicted_typologies", "predicted_any", "exact_typology_match",
        ]
        with detail_path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(details)

        print(f"Isolated AML evaluation completed for {RULE_VERSION}.")
        print(f"  dataset: {input_dir.resolve()}")
        print(f"  customers: {len(customers)}")
        print(f"  accounts: {len(accounts)}")
        print(f"  evaluated transactions: {report['evaluated_transactions']}")
        print(f"  AML-positive transactions: {report['ground_truth_aml_positive_transactions']}")
        print(f"  normal transactions flagged: {report['normal_transactions_flagged']}")
        print(f"  findings: {len(all_findings)}")
        print(f"  JSON report: {output_dir / 'aml_rule_evaluation.json'}")
        print(f"  transaction details: {detail_path}")
        print("  per-typology metrics:")
        for typology, metrics in report["per_typology"].items():
            print(
                f"    {typology}: precision={metrics['precision']:.4f}, "
                f"recall={metrics['recall']:.4f}, f1={metrics['f1']:.4f}, "
                f"tp={metrics['tp']}, fp={metrics['fp']}, fn={metrics['fn']}"
            )
        print("  database safety: configured PostgreSQL and Kafka were not accessed")
        return report
    finally:
        engine.dispose()


def main() -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input-dir",
        type=Path,
        default=backend_dir / "data" / "raw" / "aml_v2_validation",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=backend_dir / "models" / "aml" / "aml_v2_validation",
    )
    args = parser.parse_args()
    evaluate_dataset(args.input_dir, args.output_dir)


if __name__ == "__main__":
    main()
