"""Run a descriptive offline-vs-live fraud feature distribution comparison.

Example (from backend/):
python -m scripts.compare_fraud_parity --start 2026-12-01T09:59:44+00:00 --end 2026-12-01T10:05:45+00:00
"""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from sqlalchemy import func, select

from app.db.database import create_db_engine, create_session_factory
from app.db.tables import AccountRow, CustomerRow
from app.services.fraud_features import FEATURE_COLUMNS
from app.services.fraud_parity import compare_feature_distributions
from app.services.fraud_parity_cohorts import (
    build_feature_cohort,
    load_live_feature_cohort,
    transaction_to_fraud_record,
)
from app.services.registry import BankingRegistry, build_registry
from app.services.transaction_generator import generate_transactions


NUMERIC_FEATURES = (
    "amount",
    "log_amount",
    "transaction_hour",
    "day_of_week",
    "sender_txn_count_5m",
    "sender_txn_count_15m",
    "sender_txn_count_1h",
    "sender_txn_count_24h",
    "sender_amount_sum_24h",
    "sender_unique_recipients_1h",
    "sender_unique_recipients_24h",
    "sender_max_recipient_txn_count_24h",
    "sender_recipient_repeat_ratio_24h",
    "receiver_txn_count_24h",
    "sender_avg_amount_30d",
)
CATEGORICAL_FEATURES = (
    "currency",
    "transaction_type",
    "channel",
    "sender_account_type",
    "receiver_account_type",
)


def _parse_datetime(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise argparse.ArgumentTypeError("timestamps must include a timezone, e.g. +00:00")
    return parsed.astimezone(timezone.utc)


def _load_matching_registry(session) -> BankingRegistry:
    """Rebuild the seeded registry only after verifying it matches persisted accounts."""
    customer_count = session.scalar(select(func.count()).select_from(CustomerRow))
    if not customer_count:
        raise RuntimeError("No customers found; seed the Sentinel database first.")

    registry = build_registry(customer_count=int(customer_count), seed=42)
    persisted = dict(session.execute(
        select(AccountRow.account_id, AccountRow.account_type)
    ).all())
    generated = {account.account_id: account.account_type for account in registry.accounts}
    if persisted != generated:
        raise RuntimeError(
            "Persisted account IDs/types do not match build_registry(seed=42). "
            "Refusing to compare cohorts built from different account populations."
        )
    return registry


def _build_offline_cohort(
    registry: BankingRegistry,
    start: datetime,
    end: datetime,
    normal_count: int,
    fraud_count: int,
    aml_count: int,
    seed: int,
) -> list[dict]:
    transactions = generate_transactions(
        registry,
        normal_count=normal_count,
        fraud_count=fraud_count,
        aml_count=aml_count,
        seed=seed,
    )
    account_types = {
        account.account_id: account.account_type for account in registry.accounts
    }
    records = [
        transaction_to_fraud_record(transaction, account_types)
        for transaction in transactions
    ]
    return build_feature_cohort(records, start, end)


def run_comparison(args) -> Path:
    engine = create_db_engine()
    session_factory = create_session_factory(engine)
    try:
        with session_factory() as session:
            registry = _load_matching_registry(session)
            live_rows = load_live_feature_cohort(session, args.start, args.end)
            offline_transactions = generate_transactions(
                registry,
                normal_count=args.normal_count,
                fraud_count=args.fraud_count,
                aml_count=args.aml_count,
                seed=args.seed,
            )
            account_types = {
                account.account_id: account.account_type
                for account in registry.accounts
            }
            offline_records = [
                transaction_to_fraud_record(item, account_types)
                for item in offline_transactions
            ]
            offline_start = min(item["timestamp"] for item in offline_records)
            offline_end = max(item["timestamp"] for item in offline_records)
            offline_rows = build_feature_cohort(
                offline_records,
                offline_start,
                offline_end.replace(microsecond=offline_end.microsecond + 1)
                if offline_end.microsecond < 999999
                else offline_end.replace(second=offline_end.second + 1, microsecond=0),
            )

        report = compare_feature_distributions(
            reference_rows=live_rows,
            candidate_rows=offline_rows,
            numeric_features=NUMERIC_FEATURES,
            categorical_features=CATEGORICAL_FEATURES,
        )
        report["cohort_metadata"] = {
            "reference": {
                "source": "PostgreSQL completed ledger",
                "window_start_utc": args.start.isoformat(),
                "window_end_utc_exclusive": args.end.isoformat(),
                "window_seconds": (args.end - args.start).total_seconds(),
                "feature_rows": len(live_rows),
                "fraud_label_count": sum(row["is_fraud"] for row in live_rows),
            },
            "candidate": {
                "source": "deterministic offline synthetic generator",
                "generator_seed": args.seed,
                "normal_count": args.normal_count,
                "fraud_count": args.fraud_count,
                "aml_count": args.aml_count,
                "generated_rows": len(offline_transactions),
                "feature_rows": len(offline_rows),
                "window_start_utc": offline_start.isoformat(),
                "window_end_utc": offline_end.isoformat(),
                "window_seconds": (offline_end - offline_start).total_seconds(),
                "fraud_label_count": sum(row["is_fraud"] for row in offline_rows),
            },
            "feature_columns": list(FEATURE_COLUMNS),
        }
        report["interpretation"] = (
            "Descriptive comparison only. The live and offline observation windows "
            "may have different durations and event rates; rolling-count differences "
            "must be interpreted alongside cohort_metadata. This report does not "
            "establish production parity or justify retraining by itself."
        )

        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        output_path = output_dir / "offline_live_feature_comparison.json"
        output_path.write_text(
            json.dumps(report, indent=2, sort_keys=True, default=str) + "\n",
            encoding="utf-8",
        )
        return output_path
    finally:
        engine.dispose()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--start", required=True, type=_parse_datetime,
                        help="Live cohort start, timezone-aware ISO-8601")
    parser.add_argument("--end", required=True, type=_parse_datetime,
                        help="Live cohort end (exclusive), timezone-aware ISO-8601")
    parser.add_argument("--normal-count", type=int, default=20_000)
    parser.add_argument("--fraud-count", type=int, default=1_000)
    parser.add_argument("--aml-count", type=int, default=1_000)
    parser.add_argument("--seed", type=int, default=99)
    parser.add_argument(
        "--output-dir",
        default="data/processed/fraud_parity",
        help="Output directory, relative to the backend working directory",
    )
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.start >= args.end:
        parser.error("--start must be earlier than --end")
    if min(args.normal_count, args.fraud_count, args.aml_count) < 0:
        parser.error("generation counts cannot be negative")
    output_path = run_comparison(args)
    print(f"Comparison report written to: {output_path}")


if __name__ == "__main__":
    main()
