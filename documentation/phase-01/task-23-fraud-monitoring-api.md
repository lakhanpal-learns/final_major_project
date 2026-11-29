# Task 23 — Fraud Monitoring API Foundation

## Objective

Expose persisted Random Forest fraud predictions through read-only FastAPI endpoints so the frontend can build a transaction-centred fraud monitoring and investigation workspace.

## Existing source of truth

The API reads the existing `fraud_predictions` table and joins each prediction to the canonical `transactions`, `accounts` and `customers` records. It does not create synthetic dashboard metrics, retrain the model, or modify fraud predictions.

## Endpoints

| Endpoint | Purpose |
|---|---|
| `GET /fraud/summary` | Prediction count, predicted-fraud count, predicted-not-fraud count, average probability, latest prediction time, latest model version and threshold |
| `GET /fraud/predictions` | Paginated prediction list with optional result, probability, text-search and transaction-time filters |
| `GET /fraud/predictions/{transaction_id}` | One prediction joined to its canonical transaction, sender/receiver accounts and customer names |

List query parameters:

- `limit`: 1–100, default 25.
- `offset`: zero-based pagination offset.
- `predicted_is_fraud`: optional boolean.
- `min_probability`, `max_probability`: optional inclusive range from 0 to 1.
- `search`: transaction ID, account number or customer name.
- `since`, `until`: optional transaction timestamp bounds.

Invalid probability and timestamp ranges return HTTP 422. A missing detail record returns HTTP 404. Database access failures return HTTP 503.

## Interpretation and safety

- Counts are model predictions, not confirmed fraud cases.
- A model-positive prediction is not an investigator conclusion.
- Probability and decision threshold are returned as stored.
- Account/customer display data is joined from canonical records.
- Feature snapshots, scenario labels and synthetic ground-truth labels are not exposed by these endpoints.
- All endpoints are read-only; no alert, case, model or ledger state is modified.

## Tests

Added SQLite-backed API tests for persisted summary counts, canonical account/customer joins, filtering, 404 behaviour and invalid query ranges.

## Verification status

Implementation and automated tests are committed. Run the backend test suite and exercise the endpoints against the local PostgreSQL database before marking this task complete. This task does not yet provide the fraud frontend workspace, transaction graph, case management or confirmed-fraud workflow.
