"""CLI to replay Bronze through Silver and rebuild Gold safely."""
import json
import os
from pathlib import Path

from app.services.data_lake_operations import recover_data_lake


def main() -> None:
    backend = Path(__file__).resolve().parents[1]
    lake = backend / "data" / "lake"
    report_path = Path(os.getenv(
        "SENTINEL_DATA_QUALITY_REPORT", str(lake / "data_quality_report.json")
    ))
    report = recover_data_lake(
        os.getenv("SENTINEL_BRONZE_DIR", str(lake / "bronze")),
        os.getenv("SENTINEL_SILVER_DIR", str(lake / "silver")),
        os.getenv("SENTINEL_QUARANTINE_DIR", str(lake / "quarantine")),
        os.getenv("SENTINEL_GOLD_DIR", str(lake / "gold")),
        report_path=report_path,
    )
    print("Sentinel data lake recovery:")
    print(json.dumps(report, indent=2, default=str))
    if report["status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
