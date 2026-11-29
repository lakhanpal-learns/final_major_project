"""CLI entry point for Silver-to-Gold analytics aggregation."""
import json
import os
from pathlib import Path
from app.services.gold_analytics import build_gold


def main() -> None:
    backend = Path(__file__).resolve().parents[1]
    silver = Path(os.getenv("SENTINEL_SILVER_DIR", str(backend / "data/lake/silver")))
    gold = Path(os.getenv("SENTINEL_GOLD_DIR", str(backend / "data/lake/gold")))
    result = build_gold(silver, gold)
    print("Silver-to-Gold analytics completed:")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
