"""Operational status and safe replay orchestration for the local data lake.

Filesystem checks do not measure Kafka broker health or consumer-group lag.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow.parquet as pq

from app.services.gold_analytics import build_gold
from app.services.silver_processor import process_bronze_directory
from app.services.data_lake_reconciliation import run_data_lake_reconciliation


GOLD_FILES = (
    "daily_transactions.parquet",
    "channel_transactions.parquet",
    "account_activity.parquet",
)


def _parquet_files(root: Path) -> list[Path]:
    if not root.exists():
        return []
    if root.is_file():
        return [root] if root.suffix == ".parquet" else []
    return sorted(root.rglob("*.parquet"))


def _read_layer(root: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    files = _parquet_files(root)
    rows: list[dict[str, Any]] = []
    total_bytes = 0
    latest_mtime = None
    for path in files:
        total_bytes += path.stat().st_size
        mtime = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
        latest_mtime = max(latest_mtime, mtime) if latest_mtime else mtime
        rows.extend(pq.read_table(path).to_pylist())
    return ({
        "path": str(root),
        "exists": root.exists(),
        "files": len(files),
        "rows": len(rows),
        "bytes": total_bytes,
        "latest_file_modified_at_utc": latest_mtime.isoformat() if latest_mtime else None,
    }, rows)


def _coordinate(row: dict[str, Any]) -> tuple[str, int, int]:
    return (
        str(row["source_topic"]),
        int(row["source_partition"]),
        int(row["source_offset"]),
    )


def _partition_progress(
    bronze: list[dict[str, Any]],
    silver: list[dict[str, Any]],
    quarantine: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, int], dict[str, list[int]]] = {}
    for layer_name, rows in (
        ("bronze", bronze), ("silver", silver), ("quarantine", quarantine)
    ):
        for row in rows:
            key = (str(row["source_topic"]), int(row["source_partition"]))
            grouped.setdefault(key, {"bronze": [], "silver": [], "quarantine": []})
            grouped[key][layer_name].append(int(row["source_offset"]))

    result = []
    for (topic, partition), layers in sorted(grouped.items()):
        item: dict[str, Any] = {"topic": topic, "partition": partition}
        for layer_name, offsets in layers.items():
            item[layer_name] = {
                "rows": len(offsets),
                "min_offset": min(offsets) if offsets else None,
                "max_offset": max(offsets) if offsets else None,
            }
        result.append(item)
    return result


def inspect_data_lake(
    bronze_root: str | Path,
    silver_root: str | Path,
    quarantine_root: str | Path,
    gold_root: str | Path,
) -> dict[str, Any]:
    """Return a filesystem-backed operational snapshot without claiming Kafka lag."""
    roots = {
        "bronze": Path(bronze_root),
        "silver": Path(silver_root),
        "quarantine": Path(quarantine_root),
        "gold": Path(gold_root),
    }
    snapshots = {}
    layer_rows = {}
    for name in ("bronze", "silver", "quarantine", "gold"):
        snapshots[name], layer_rows[name] = _read_layer(roots[name])

    bronze = layer_rows["bronze"]
    silver = layer_rows["silver"]
    quarantine = layer_rows["quarantine"]
    bronze_keys = [_coordinate(row) for row in bronze]
    silver_keys = [_coordinate(row) for row in silver]
    quarantine_keys = [_coordinate(row) for row in quarantine]
    bronze_set, silver_set, quarantine_set = (
        set(bronze_keys), set(silver_keys), set(quarantine_keys)
    )
    missing = bronze_set - (silver_set | quarantine_set)
    unexpected = (silver_set | quarantine_set) - bronze_set
    overlap = silver_set & quarantine_set
    gold_present = [
        name for name in GOLD_FILES if (roots["gold"] / name).is_file()
    ]
    checks = [
        {
            "name": "bronze_files_present",
            "passed": snapshots["bronze"]["files"] > 0,
            "details": {"files": snapshots["bronze"]["files"]},
        },
        {
            "name": "gold_outputs_present",
            "passed": len(gold_present) == len(GOLD_FILES),
            "details": {"present": gold_present, "required": list(GOLD_FILES)},
        },
        {
            "name": "source_coordinates_unique",
            "passed": (
                len(bronze_keys) == len(bronze_set)
                and len(silver_keys) == len(silver_set)
                and len(quarantine_keys) == len(quarantine_set)
            ),
            "details": {
                "bronze_duplicates": len(bronze_keys) - len(bronze_set),
                "silver_duplicates": len(silver_keys) - len(silver_set),
                "quarantine_duplicates": len(quarantine_keys) - len(quarantine_set),
            },
        },
        {
            "name": "bronze_output_coverage",
            "passed": not missing and not unexpected and not overlap,
            "details": {
                "bronze_unique": len(bronze_set),
                "silver_unique": len(silver_set),
                "quarantine_unique": len(quarantine_set),
                "not_yet_processed": len(missing),
                "unexpected_outputs": len(unexpected),
                "present_in_both_outputs": len(overlap),
            },
        },
    ]
    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "HEALTHY" if all(item["passed"] for item in checks) else "DEGRADED",
        "layers": snapshots,
        "gold_outputs_present": gold_present,
        "partition_progress": _partition_progress(bronze, silver, quarantine),
        "checks": checks,
        "kafka": {
            "broker_connectivity": "NOT_CHECKED",
            "consumer_group_lag": "NOT_MEASURED",
            "note": "This report inspects local Parquet files only; it does not query Kafka.",
        },
    }


def recover_data_lake(
    bronze_root: str | Path,
    silver_root: str | Path,
    quarantine_root: str | Path,
    gold_root: str | Path,
    *,
    report_path: str | Path | None = None,
) -> dict[str, Any]:
    """Replay Bronze into Silver, rebuild Gold, then verify all layers.

    Existing complete Silver/Quarantine file pairs are skipped by the Silver
    processor. Incomplete pairs fail closed and are never deleted automatically.
    """
    silver_result = process_bronze_directory(
        bronze_root, silver_root=silver_root, quarantine_root=quarantine_root
    )
    gold_result = build_gold(silver_root, gold_root)
    reconciliation = run_data_lake_reconciliation(
        bronze_root, silver_root, quarantine_root, gold_root, report_path
    )
    return {
        "status": reconciliation["status"],
        "silver_reprocessing": {
            key: value for key, value in silver_result.items() if key != "results"
        },
        "gold_rebuild": gold_result,
        "reconciliation": reconciliation,
        "recovery_policy": {
            "existing_complete_silver_pairs": "SKIPPED",
            "incomplete_silver_quarantine_pairs": "FAIL_CLOSED",
            "source_bronze_files": "PRESERVED",
            "automatic_file_deletion": False,
        },
    }
