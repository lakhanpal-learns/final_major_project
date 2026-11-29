# Task 24 — Fraud Monitoring Frontend

## Objective
Add a read-only Fraud Monitoring workspace to the existing Next.js dashboard without replacing the Data Lake workspace or changing fraud model behavior.

## Implementation
- Added a workspace navigation control for Data Lake and Fraud Monitoring.
- Reads summary metrics from `GET /fraud/summary`.
- Reads paginated, searchable predictions from `GET /fraud/predictions`.
- Filters records by predicted decision (`predicted_is_fraud`).
- Loads a selected record's canonical transaction and sender/receiver details from `GET /fraud/predictions/{transaction_id}`.
- Displays model version, probability and decision threshold.
- Clearly labels outputs as model predictions, not confirmed fraud or investigator outcomes.
- Uses the existing API base URL configuration and read-only endpoints.
- Does not implement alert disposition, case management, AML investigation, or model retraining.

## Verification
Local verification is pending. Run from `frontend`:
```powershell
npm run lint
npm run build
npm run dev
```
Then verify both workspaces and inspect a prediction detail against the live API. Backend API tests and live endpoint checks were completed in Task 23.

## Limitations
- Synthetic data only; displayed scores and decisions do not establish real-world fraud probability or production performance.
- Summary counts describe persisted model predictions, not confirmed fraud.
- No authentication/authorization is included; keep the service local and do not expose it publicly.
