# Task 18 — Gold Layer Business Analytics

## Objective
Build deterministic analytics-ready Parquet aggregates from validated Silver transaction events.

## Gold datasets
- daily_transactions.parquet: UTC date and currency transaction count, total, average, minimum, and maximum amount.
- channel_transactions.parquet: daily transaction count and amount metrics by channel and currency.
- account_activity.parquet: incoming/outgoing transaction counts and amount metrics by account and currency.

## Run
From backend:
    python -m app.build_gold

## Configuration
- SENTINEL_SILVER_DIR (default data/lake/silver)
- SENTINEL_GOLD_DIR (default data/lake/gold)

## Data semantics
- Only COMPLETED transaction events are included in business aggregates.
- Amounts are grouped by currency; currencies are never summed together.
- Dates are derived from transaction timestamps normalized to UTC.
- Duplicate source coordinates (topic, partition, offset) are ignored defensively.
- Gold outputs are full snapshots rebuilt from Silver on each run.
- Fraud predictions and AML findings are not included: they are separate persisted analytical sources and are not present in the current Silver transaction-event schema.
- Synthetic ground-truth labels are not used as a substitute for operational model predictions or AML findings.

## Limitations
- Local batch processing; no incremental orchestration or data catalog.
- Account aggregates are account-level summaries, not customer-level risk scores.
- This academic dataset does not establish real-world fraud or AML prevalence.
