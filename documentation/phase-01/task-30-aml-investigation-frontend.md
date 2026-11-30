# Task 30 — AML Investigation Frontend

## Objective

Integrate AML case management into the existing AML monitoring workspace. The UI consumes the Task 29 AML investigation API and keeps case records separate from immutable rule findings.

## User workflow

- Open a case from the selected AML finding, optionally supplying an analyst label and opening note.
- Browse cases and filter by OPEN, UNDER_REVIEW, or CLOSED.
- Open a case workspace to inspect the source finding, current status, analyst assignment, and audit history.
- Update the free-text analyst assignment, add notes, and change status.
- Closed cases are displayed as read-only for assignment/status changes; the backend remains authoritative and rejects reopening.

## API integration

- POST /aml/investigations
- GET /aml/investigations?status=...&limit=50&offset=0
- GET /aml/investigations/{investigation_id}
- PATCH /aml/investigations/{investigation_id}

The frontend refreshes the case list after successful mutations and surfaces API errors, including duplicate-case conflicts.

## Limitations

- Analyst assignment is a free-text label, not an authenticated identity.
- Authentication and role-based authorization are not implemented.
- The UI does not alter AML findings, evidence, or AML V3 detection rules.
- Findings remain synthetic rule-generated leads, not confirmed financial crime.

## Verification

From frontend:

```powershell
npm run lint
npm run build
```

Then run the local frontend and API and verify:
- Open a case from an existing AML finding.
- Confirm the case appears in the case list and duplicate creation is rejected.
- Save an analyst assignment and add a note.
- Move the case to UNDER_REVIEW and then CLOSED.
- Confirm history entries persist after refresh and the closed case cannot be reopened.
