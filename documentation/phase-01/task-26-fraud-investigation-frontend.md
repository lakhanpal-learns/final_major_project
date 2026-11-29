# Task 26 — Fraud Investigation Frontend

## Objective
Add an investigation workspace to the existing Next.js dashboard without replacing Data Lake or Fraud Monitoring.

## Interface
- Investigation queue with status filtering and pagination.
- Open a case from the first 100 returned predicted-fraud transactions; the backend remains authoritative and rejects ineligible/duplicate cases.
- Review status, assignee, timestamps, model score, transaction details and sender/receiver context.
- Change status to UNDER_REVIEW or CLOSED.
- Update assignee and append investigator notes.
- Display append-only backend history.

## API integration
Uses GET /fraud/investigations, GET /fraud/investigations/{id}, POST /fraud/investigations, PATCH /fraud/investigations/{id}, and existing fraud prediction endpoints.

The backend CORS allow-method list now includes POST and PATCH for the configured frontend origin. A preflight regression test covers both methods.

## Limitations
The opening selector loads at most 100 predicted-fraud records, so it is a convenience list rather than exhaustive candidate search. Assignee is a free-text label, not an authenticated user. The application has no authentication or role-based access control and must remain a local academic prototype.

## Verification
Pending local frontend lint/build, backend CORS tests and full backend suite.
