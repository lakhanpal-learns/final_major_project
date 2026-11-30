# Task 32 — Fraud Workspace: Three-Page Navigation

## Scope

Implement a dedicated Fraud Workspace with exactly three child pages:

1. **Overview** — consolidated persisted fraud-prediction counts, predicted decision distribution, average model score, latest model version, decision threshold and latest prediction timestamp.
2. **Monitoring** — read-only inspection of individual fraud predictions, including search, decision filters, pagination and canonical transaction/sender/receiver details.
3. **Investigations** — case opening and investigation workflow, including assignment, notes, status transitions and append-only history.

## Navigation

```text
Workspaces
├── Analyst Workspace
│   ├── Overview
│   ├── Customers
│   ├── Accounts
│   └── Transactions
└── Fraud Workspace
    ├── Overview
    ├── Monitoring
    └── Investigations

Monitoring (existing section; to be reorganized in a later task)
├── Data Lake
└── AML Monitoring
```

## Implementation

- `frontend/app/page.tsx` now owns the selected Fraud Workspace child page and renders the child navigation beneath the Fraud Workspace parent.
- `frontend/app/fraud-workspace.tsx` accepts an `activePage` prop and renders the Overview, Monitoring or Investigations page.
- The existing fraud prediction table/detail workflow remains on Monitoring.
- The existing fraud case-management workflow is reused under Investigations; it is not duplicated or rewritten.
- Overview uses existing `GET /fraud/summary` data. Monitoring uses the existing `GET /fraud/predictions` and `GET /fraud/predictions/{transaction_id}` APIs.
- No backend schema, API, model, threshold or detection-rule changes were made.

## Boundaries and interpretation

- Overview counts are persisted model decisions, not confirmed fraud outcomes.
- Fraud probability is a model score and must not be presented as a calibrated real-world likelihood.
- System health, Kafka lag, data-lake health, pipeline checks and general model-serving infrastructure metrics are intentionally excluded. They belong in the future Monitoring/System Monitoring Workspace.
- Existing AML and Data Lake navigation is left unchanged in this task.

## Verification status

Code changes were committed to the default branch. Local lint, production build and browser workflow verification must be run from the project checkout before marking the UI as verified.


## Active investigation queue rule

- The Fraud Monitoring prediction list excludes transactions linked to an investigation in **OPEN** or **UNDER_REVIEW** status.
- When an investigation is **CLOSED**, its prediction becomes eligible to appear in Monitoring again, subject to the selected filters and pagination.
- This is enforced in the backend query before total-count calculation and pagination, so hidden cases do not create empty pages or misleading result totals.
- The prediction record, investigation record and append-only history are not deleted or modified by this queue filter.
- Regression coverage verifies OPEN and UNDER_REVIEW exclusion and CLOSED reappearance.
