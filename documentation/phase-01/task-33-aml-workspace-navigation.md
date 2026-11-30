# Task 33 — AML Workspace Navigation and Overview

## Objective

Separate the existing AML monitoring and investigation workflows into three navigable child pages under one AML Workspace. Reuse existing APIs and preserve the AML finding and case-management behavior.

## Navigation

- AML Workspace
  - Overview
  - Monitoring
  - Investigations

## Page responsibilities

### Overview

- Displays stored finding count for the selected AML rule version.
- Displays high- and medium-severity finding counts.
- Displays AML inbox-to-ledger coverage with its correct interpretation.
- Displays the total number of investigation cases returned by the case-list API.
- Displays finding counts by typology, latest finding timestamp, and selected rule version.
- Does not claim that findings are confirmed money laundering or that inbox coverage measures detection recall.

### Monitoring

- Displays the AML finding queue with search, typology and severity filters, and pagination.
- Opens finding details and exposes the rule evidence.
- Allows an analyst to open an investigation case from a selected finding.
- Does not display the investigation case-management table.

### Investigations

- Displays investigation cases with status filtering.
- Preserves case detail, analyst assignment, notes, status transitions, and audit history.
- Closed cases remain read-only in the UI; backend validation remains authoritative.

## Implementation boundaries

- No backend API, database schema, AML rule, threshold, model, or detection behavior changes.
- AML V3 remains frozen.
- Findings remain separate from investigation cases.
- Existing free-text analyst assignment and lack of authentication/role-based authorization remain unchanged.
- Summary and findings APIs load on Overview/Monitoring. Investigation records load on Overview/Investigations.

## Verification

From `frontend`:

```powershell
npm run lint
npm run build
npm run dev
```

Browser checks:
- Expand AML Workspace and confirm Overview, Monitoring, and Investigations child pages.
- Overview loads summary metrics and typology counts.
- Monitoring loads the findings queue, filters, finding details, and case-opening action.
- Investigations loads cases and supports assignment, notes, status updates, and history.
- Confirm switching pages does not duplicate or lose existing persisted cases.
