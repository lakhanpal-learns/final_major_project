# Sentinel Workspace Navigation Architecture

**Status:** Implemented in the frontend; local lint, production build and browser verification pending  
**Scope:** Main sidebar information architecture and workspace/page ownership  
**Project:** Sentinel — Banking Fraud Detection and Anti-Money Laundering Intelligence Platform

## 1. Navigation model

The main sidebar is organized into top-level workspaces. Each workspace owns a small set of child pages. Selecting a child page changes the main content area without duplicating the underlying feature.

Rules:
- Each page has one clear owning workspace.
- Keep the number of pages focused on distinct user tasks.
- Reuse existing API endpoints and workflows; do not duplicate implementations.
- Operational health must be based on observable measurements. If a metric is not instrumented, display **Not measured** or **Unavailable**.
- Model evaluation statistics are not live infrastructure health.
- Synthetic model findings and predictions are not confirmed financial crime outcomes.

## 2. Current workspace hierarchy

\`\`\`mermaid
flowchart TB
    S["SENTINEL — Main Sidebar"]

    S --> M["MONITORING WORKSPACE"]
    M --> M1["System Overview"]
    M --> M2["Pipeline Monitoring"]
    M --> M3["Infrastructure Monitoring"]
    M --> M4["Data & Model Monitoring"]

    S --> F["FRAUD WORKSPACE"]
    F --> F1["Overview"]
    F --> F2["Monitoring"]
    F --> F3["Investigations"]

    S --> A["AML WORKSPACE"]
    A --> A1["Overview"]
    A --> A2["Monitoring"]
    A --> A3["Investigations"]

    S --> AN["ANALYST WORKSPACE"]
    AN --> AN1["Overview"]
    AN --> AN2["Customers"]
    AN --> AN3["Accounts"]
    AN --> AN4["Transactions"]
\`\`\`

## 3. Monitoring Workspace responsibilities

### System Overview
A concise cross-platform summary of:
- FastAPI process response from \`GET /health\`.
- Database-backed read-path success from the Analyst overview query.
- Local synthetic generator process state.
- Data lake filesystem status.
- Persisted fraud prediction and AML V3 finding counts.
- Kafka and consumer-lag visibility, explicitly marked unmeasured where no live measurement exists.

### Pipeline Monitoring
Shows the known processing path and its evidence:
1. Synthetic transaction generator.
2. PostgreSQL canonical ledger.
3. Transactional outbox.
4. Kafka broker/topic.
5. Fraud inference outputs.
6. AML findings.
7. Data lake Bronze/Silver/Quarantine/Gold evidence.

The current API exposes generator state, ledger query counts, persisted fraud/AML summaries and data-lake partition/layer evidence. It does **not** currently expose outbox publisher throughput/backlog, active Kafka broker health, consumer lag or end-to-end latency. Those stages must remain explicitly unmeasured; persisted output counts alone do not prove a healthy live pipeline.

### Infrastructure Monitoring
Shows:
- FastAPI process liveness.
- PostgreSQL query success as a point-in-time read-path check, not a continuous database uptime monitor.
- Synthetic generator process state and last reported error.
- Kafka broker and consumer-lag fields only when actually measured.
- Data lake filesystem inspection status.

Host CPU, memory, disk pressure, container restarts and network health are not currently collected and must not be represented as healthy.

### Data & Model Monitoring
Consolidates the existing Data Lake page with the key persisted detection summaries:
- Bronze, Silver, Quarantine and Gold file/row visibility.
- Partition progress and offset evidence returned by the data lake inspector.
- Cross-layer quality and reconciliation checks.
- Gold output presence and read-only recovery policy.
- Fraud model version, prediction counts, average score and decision threshold.
- AML V3 finding counts, severity and typology distribution.

Important interpretation:
- Layer row totals are not deduplicated across layers.
- Fraud outputs are model predictions, not confirmed fraud.
- AML findings are synthetic rule-based review leads, not confirmed money laundering.
- Inbox-to-ledger coverage is a persistence/reconciliation ratio, not AML recall or accuracy.
- Model evaluation metrics and live system health must remain separate.

## 4. Domain workspaces

### Fraud Workspace
- **Overview:** persisted fraud prediction counts and model decision distribution.
- **Monitoring:** prediction queue, filters, transaction context and review handoff.
- **Investigations:** case assignment, status, notes and append-only history.

### AML Workspace
- **Overview:** AML V3 finding/severity/typology summary and case workload.
- **Monitoring:** finding queue, evidence and review handoff.
- **Investigations:** case assignment, status, notes and append-only history.

### Analyst Workspace
- **Overview:** canonical customer, account and transaction summaries.
- **Customers:** customer records and details.
- **Accounts:** account records and details.
- **Transactions:** canonical ledger transactions and details.

## 5. Implementation boundary

This navigation consolidation is a frontend organization and read-only monitoring task. It does not authorize changes to fraud model logic, AML V3 rules, thresholds, synthetic data generation, event processing, or database schemas.

The Monitoring Workspace currently consumes existing endpoints:
- \`/health\`
- \`/simulation/status\`
- \`/analyst/overview\`
- \`/data-lake/status\`
- \`/data-lake/quality\`
- \`/data-lake/recovery-policy\`
- \`/fraud/summary\`
- \`/aml/summary?rule_version=aml_rules_v3\`

No new backend endpoint is claimed by this implementation.

## 6. Acceptance checks

- [x] Monitoring is a top-level workspace with four focused child pages.
- [x] Existing Data Lake monitoring is consolidated into Data & Model Monitoring.
- [x] Fraud, AML and Analyst remain separate domain workspaces.
- [x] Monitoring pages distinguish measured, unavailable and uninstrumented values.
- [ ] Run frontend lint.
- [ ] Run production build.
- [ ] Verify all four Monitoring pages in the browser.
- [ ] Verify existing Fraud, AML and Analyst navigation and workflows after consolidation.
