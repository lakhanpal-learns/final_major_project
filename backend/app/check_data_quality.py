"""CLI for cross-layer data lake quality reconciliation."""
import json, os
from pathlib import Path
from app.services.data_lake_reconciliation import run_data_lake_reconciliation

def main():
    lake = Path(__file__).resolve().parents[1] / "data" / "lake"
    bronze = Path(os.getenv("SENTINEL_BRONZE_DIR", str(lake / "bronze")))
    silver = Path(os.getenv("SENTINEL_SILVER_DIR", str(lake / "silver")))
    quarantine = Path(os.getenv("SENTINEL_QUARANTINE_DIR", str(lake / "quarantine")))
    gold = Path(os.getenv("SENTINEL_GOLD_DIR", str(lake / "gold")))
    report_path = Path(os.getenv("SENTINEL_DATA_QUALITY_REPORT", str(lake / "data_quality_report.json")))
    report = run_data_lake_reconciliation(bronze, silver, quarantine, gold, report_path)
    print("Sentinel data lake reconciliation:")
    print(json.dumps(report, indent=2, default=str))
    if report["status"] != "PASS":
        raise SystemExit(1)

if __name__ == "__main__":
    main()
