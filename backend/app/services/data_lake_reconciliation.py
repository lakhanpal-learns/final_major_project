"""Cross-layer data quality and reconciliation for the local Sentinel data lake."""
from __future__ import annotations
import json, os, tempfile
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
import pyarrow.parquet as pq

def _rows(root: Path) -> list[dict[str, Any]]:
    if not root.exists():
        return []
    paths = [root] if root.is_file() else sorted(root.rglob("*.parquet"))
    return [row for path in paths for row in pq.read_table(path).to_pylist()]

def _key(row: dict[str, Any]) -> tuple[str, int, int]:
    return str(row["source_topic"]), int(row["source_partition"]), int(row["source_offset"])

def _atomic_json(payload: dict[str, Any], target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".reconcile-", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, default=str)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, target)
    except Exception:
        Path(name).unlink(missing_ok=True)
        raise

def _source_totals(rows, group_field=None):
    result = defaultdict(lambda: [0, Decimal("0.00")])
    for row in rows:
        key = row["currency"] if group_field is None else (row[group_field], row["currency"])
        result[key][0] += 1
        result[key][1] += Decimal(row["amount"])
    return dict(result)

def _aggregate_totals(rows, group_field=None):
    result = defaultdict(lambda: [0, Decimal("0.00")])
    for row in rows:
        key = row["currency"] if group_field is None else (row[group_field], row["currency"])
        result[key][0] += int(row["transaction_count"])
        result[key][1] += Decimal(row["total_amount"])
    return dict(result)

def _json_safe(value):
    """Convert nested report data to JSON-safe values and string mapping keys."""
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value

def _check(name, passed, details):
    return {"name": name, "passed": bool(passed), "details": details}

def run_data_lake_reconciliation(bronze_root, silver_root, quarantine_root, gold_root, report_path=None):
    """Check coordinate coverage and reconcile Gold counts/amounts to completed Silver rows."""
    roots = {"Bronze": Path(bronze_root), "Silver": Path(silver_root),
             "Quarantine": Path(quarantine_root), "Gold": Path(gold_root)}
    for label, root in roots.items():
        if not root.exists():
            raise FileNotFoundError(f"{label} directory does not exist: {root}")
    bronze, silver, quarantine = (_rows(roots[name]) for name in ("Bronze", "Silver", "Quarantine"))
    daily = _rows(roots["Gold"] / "daily_transactions.parquet")
    channel = _rows(roots["Gold"] / "channel_transactions.parquet")
    account = _rows(roots["Gold"] / "account_activity.parquet")
    bk, sk, qk = ([_key(row) for row in values] for values in (bronze, silver, quarantine))
    bs, ss, qs = set(bk), set(sk), set(qk)
    silver_unique = {key: row for key, row in zip(sk, silver)}
    completed = [row for row in silver_unique.values() if row["status"] == "COMPLETED"]
    union = ss | qs
    missing, extra, overlap = bs - union, union - bs, ss & qs
    checks = [
        _check("bronze_coordinates_unique", len(bk) == len(bs),
               {"rows": len(bk), "unique": len(bs), "duplicates": len(bk)-len(bs)}),
        _check("silver_coordinates_unique", len(sk) == len(ss),
               {"rows": len(sk), "unique": len(ss), "duplicates": len(sk)-len(ss)}),
        _check("bronze_coverage_in_silver_or_quarantine", not missing and not extra and not overlap,
               {"bronze_unique": len(bs), "silver_unique": len(ss), "quarantine_unique": len(qs),
                "missing": len(missing), "unexpected": len(extra), "overlap": len(overlap)}),
    ]
    expected_daily = _source_totals(completed)
    expected_channel = _source_totals(completed, "channel")
    checks.extend([
        _check("gold_daily_matches_completed_silver", expected_daily == _aggregate_totals(daily),
               {"silver": expected_daily, "gold": _aggregate_totals(daily)}),
        _check("gold_channel_matches_completed_silver", expected_channel == _aggregate_totals(channel, "channel"),
               {"silver": expected_channel, "gold": _aggregate_totals(channel, "channel")}),
    ])
    expected_account = defaultdict(lambda: [0, Decimal("0.00")])
    for row in completed:
        for direction, account_id in (("OUTGOING", row["sender_account_id"]), ("INCOMING", row["receiver_account_id"])):
            bucket = expected_account[(direction, row["currency"])]
            bucket[0] += 1
            bucket[1] += Decimal(row["amount"])
    actual_account = defaultdict(lambda: [0, Decimal("0.00")])
    for row in account:
        bucket = actual_account[(row["direction"], row["currency"])]
        bucket[0] += int(row["transaction_count"])
        bucket[1] += Decimal(row["total_amount"])
    checks.append(_check("gold_account_activity_matches_completed_silver",
                         dict(expected_account) == dict(actual_account),
                         {"silver": dict(expected_account), "gold": dict(actual_account)}))
    report = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "PASS" if all(check["passed"] for check in checks) else "FAIL",
        "summary": {"bronze_rows": len(bronze), "silver_rows": len(silver),
                    "quarantine_rows": len(quarantine), "completed_silver_transactions": len(completed),
                    "gold_daily_rows": len(daily), "gold_channel_rows": len(channel),
                    "gold_account_activity_rows": len(account)},
        "checks": checks,
    }
    report = _json_safe(report)
    if report_path is not None:
        _atomic_json(report, Path(report_path))
        report["report_path"] = str(report_path)
    return report
