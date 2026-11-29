"""CLI for a local filesystem-backed data lake operational snapshot."""
import json
import os
from pathlib import Path

from app.services.data_lake_operations import inspect_data_lake


def main() -> None:
    backend = Path(__file__).resolve().parents[1]
    lake = backend / "data" / "lake"
    report = inspect_data_lake(
        os.getenv("SENTINEL_BRONZE_DIR", str(lake / "bronze")),
        os.getenv("SENTINEL_SILVER_DIR", str(lake / "silver")),
        os.getenv("SENTINEL_QUARANTINE_DIR", str(lake / "quarantine")),
        os.getenv("SENTINEL_GOLD_DIR", str(lake / "gold")),
    )
    print("Sentinel data lake operational status:")
    print(json.dumps(report, indent=2, default=str))
    if report["status"] != "HEALTHY":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
