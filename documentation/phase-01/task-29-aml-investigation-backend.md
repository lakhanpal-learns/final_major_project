# Task 29 — AML Investigation Backend

## Objective

Add a case-management workflow for persisted AML findings. An investigation case is a separate operational record; the source finding and its rule evidence remain unchanged.

## Data model

- `aml_investigations`: one case per AML finding, enforced by a database unique constraint on `finding_id`.
- `aml_investigation_history`: append-only audit entries for case opening, status changes, assignment changes, and notes.
- Both tables are linked to their parent records with foreign keys.

## API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/aml/investigations` | Open a case for an existing finding |
| GET | `/aml/investigations` | List cases with status filter and pagination |
| GET | `/aml/investigations/{investigation_id}` | Read case, source finding, and history |
| PATCH | `/aml/investigations/{investigation_id}` | Update status, assignee, and/or add a note |

Statuses are `OPEN`, `UNDER_REVIEW`, and `CLOSED`. Closed cases cannot be reopened in this workflow. Duplicate cases for one finding are rejected. Unknown finding/case IDs return 404; duplicate creation and invalid workflow transitions return 409.

## Files

- `backend/app/db/tables.py`
- `backend/app/services/aml_investigations.py`
- `backend/app/main.py`
- `backend/tests/test_aml_investigations_api.py`

## Verification

Run from `backend`:

```powershell
python -m pytest tests/test_aml_investigations_api.py -v
python -m pytest
```

Then verify against the local PostgreSQL database:
- Open one case from an existing V3 finding.
- Confirm a second case for the same finding is rejected.
- Update assignment/status and add a note.
- Confirm history grows and the original finding/evidence remains unchanged.
- Close the case and confirm reopening is rejected.

## Limitations

- This task provides workflow records, not a conclusion that money laundering occurred.
- Findings remain synthetic, rule-based investigation leads.
- Authentication, authorization, and analyst identity verification are not implemented in this prototype. The `assigned_to` field is a free-text label, not an authenticated user.
- AML V3 detection rules and persisted findings are not changed.
