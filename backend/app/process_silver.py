"""CLI entry point for Bronze-to-Silver batch processing."""
import json, os
from pathlib import Path
from app.services.silver_processor import process_bronze_directory

def main():
    backend = Path(__file__).resolve().parents[1]
    bronze = Path(os.getenv("SENTINEL_BRONZE_DIR", str(backend / "data/lake/bronze")))
    silver = Path(os.getenv("SENTINEL_SILVER_DIR", str(backend / "data/lake/silver")))
    quarantine = Path(os.getenv("SENTINEL_QUARANTINE_DIR", str(backend / "data/lake/quarantine")))
    result = process_bronze_directory(bronze, silver_root=silver, quarantine_root=quarantine)
    print("Bronze-to-Silver processing completed:")
    print(json.dumps({k:v for k,v in result.items() if k != "results"}, indent=2))
    print(f"Silver output: {silver.resolve()}")
    print(f"Quarantine output: {quarantine.resolve()}")

if __name__ == "__main__":
    main()
