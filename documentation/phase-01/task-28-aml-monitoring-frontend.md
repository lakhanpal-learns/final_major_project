# Task 28 — AML Monitoring Frontend

## Objective
Add a read-only AML monitoring workspace to the Sentinel dashboard using the existing AML monitoring API. Detection logic and persisted findings are not modified by this frontend task.

## Scope
- Add AML Monitoring to the sidebar and workspace routing.
- Display summary counts for total findings, severity, inbox events, ledger transactions, and inbox-to-ledger coverage.
- Display counts by AML typology for the selected rule version.
- Support rule-version selection (V1, V2, V3).
- List findings with pagination and filters for typology, severity, and text search.
- Fetch and display finding detail including subject account, transaction, related accounts, and structured rule evidence.
- Display a clear disclaimer that findings are synthetic rule-generated leads, not confirmed money laundering.

## API dependencies
- GET /aml/summary?rule_version=...
- GET /aml/findings?rule_version=...&limit=...&offset=...&typology=...&severity=...&search=...
- GET /aml/findings/{finding_id}

## Files
- frontend/app/aml-workspace.tsx — AML workspace UI and API integration.
- frontend/app/page.tsx — sidebar navigation and workspace routing.
- frontend/app/globals.css — AML workspace styles.

## Verification
Run from frontend:
- npm run lint
- npm run build
- npm run dev, then open AML Monitoring and verify V3 summary, finding list, filters, pagination, and detail view against the local API.

## Limitations
- Read-only interface; no AML case-management workflow is introduced.
- Inbox-to-ledger coverage is event representation, not detection recall or accuracy.
- Findings are synthetic rule-based investigation leads and are not proof of money laundering.
