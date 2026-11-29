# Task 25 — Fraud Alert Investigation API

## Objective
Add a minimal investigation workflow for persisted predicted-fraud transactions. Investigation state and investigator notes are separate from immutable model prediction records.

## Database
- `fraud_investigations`: one investigation per transaction, status, assignee and timestamps.
- `fraud_investigation_history`: append-only history entries for opening, status changes, assignee changes and notes.
- Investigation rows reference `fraud_predictions.transaction_id`; no prediction columns are updated.

## API
- `POST /fraud/investigations`: open an investigation for a transaction whose prediction is flagged as fraud.
- `GET /fraud/investigations`: paginated list, optional status filter.
- `GET /fraud/investigations/{investigation_id}`: detail and history.
- `PATCH /fraud/investigations/{investigation_id}`: change status, assignee and/or append a note.

Statuses: `OPEN`, `UNDER_REVIEW`, `CLOSED`. Duplicate investigations are rejected. Closed investigations cannot be reopened in this initial workflow.

## Safety and limitations
- Model prediction is immutable through this API and remains distinct from investigator status.
- The assignee is an operator-supplied label, not an authenticated identity.
- This local academic prototype has no authentication, role-based authorization, or concurrent-edit conflict handling. Do not expose it publicly.
- Database schema creation uses the existing development `create_schema` helper; production migrations are not included.

## Verification
Local tests and runtime checks are pending. Run the focused and full backend test suites, then verify the endpoints against the local PostgreSQL database.
