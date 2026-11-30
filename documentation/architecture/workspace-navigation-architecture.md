# Sentinel Workspace Navigation Architecture

**Status:** Proposed navigation requirement — not implemented yet  
**Scope:** Main sidebar information architecture and workspace/page ownership  
**Project:** Sentinel — Banking Fraud Detection and AML Intelligence Platform

## 1. Requirement

Sentinel's main sidebar must be organized into distinct **workspaces**. A workspace is a parent navigation section. Each workspace contains multiple independent pages. Selecting a page displays that page in the main content area.

The current `MONITORING` section is not a permanent container for every monitoring-related page. Existing pages must be reassigned to the workspace that owns the corresponding business or operational responsibility.

Requirements:

- Workspaces are the top-level sections in the main sidebar.
- Each workspace can expand/collapse to reveal its child pages.
- Each child page has one clear owning workspace.
- Selecting a child page changes the main content area while keeping the user inside the application.
- Do not duplicate the same page under multiple workspaces.
- Reorganize existing pages rather than creating duplicate versions.
- Define the complete page hierarchy before changing the frontend navigation.
- This document describes the proposed information architecture; it does not claim that all listed pages or monitoring metrics are implemented.

## 2. Proposed workspace hierarchy

The following is the current working proposal. Page names and boundaries can be refined before implementation.

```mermaid
flowchart TB
    S["SENTINEL — Main Sidebar"]

    S --> F["FRAUD WORKSPACE"]
    F --> FM["Fraud Monitoring"]
    F --> FI["Fraud Investigations"]

    S --> A["AML WORKSPACE"]
    A --> AM["AML Monitoring"]
    A --> AI["AML Investigations"]

    S --> SYS["SYSTEM MONITORING WORKSPACE"]
    SYS --> SO["System Overview"]
    SYS --> DL["Data Lake Monitoring"]
    SYS --> EP["End-to-End Pipeline Monitoring"]
    SYS --> BE["Backend & API Monitoring"]
    SYS --> KF["Kafka & Event Processing"]
    SYS --> DE["Data Engineering Checks"]
    SYS --> MP["Model / Detection Performance"]
    SYS --> DQ["Data Quality & Reconciliation"]

    S --> AN["ANALYST WORKSPACE"]
    AN --> AP["Analytical pages — to be defined"]

    FM --> C["Main Content Area"]
    FI --> C
    AM --> C
    AI --> C
    SO --> C
    DL --> C
    EP --> C
    BE --> C
    KF --> C
    DE --> C
    MP --> C
    DQ --> C
    AP --> C
```

## 3. Workspace responsibilities

### Fraud Workspace

Owns fraud-specific operational and casework pages:

- **Fraud Monitoring:** review fraud model predictions, scores, thresholds and related transaction details.
- **Fraud Investigations:** manage investigation cases originating from fraud findings/predictions.

### AML Workspace

Owns AML-specific monitoring and investigation pages:

- **AML Monitoring:** review AML findings, typologies, severity and supporting evidence.
- **AML Investigations:** manage cases originating from AML findings.

### System Monitoring Workspace

Owns platform operations, data engineering observability and system-level performance. It should provide visibility across the complete Sentinel processing path, including:

- Overall platform/service status.
- Data lake status and Bronze/Silver/Gold processing.
- End-to-end transaction/event pipeline checkpoints.
- Backend and API availability/errors.
- Kafka topics, consumer processing, offsets and lag where measurable.
- Data engineering ingestion and transformation checks.
- Fraud model evaluation/performance and AML rule/detection evaluation.
- Data quality, reconciliation, quarantine and recovery checks.

**Evidence rule:** show a metric only when its source and measurement are available. If a capability is not instrumented or a metric has not been measured, show it as unavailable/not instrumented rather than inventing a healthy status or value. Model evaluation metrics must be distinguished from live operational health.

### Analyst Workspace

A separate workspace for analyst-facing examination and analysis of the bank's customers, accounts, transactions and relationships using the canonical data already available in Sentinel.

Its individual pages are **not finalized yet**. They must be designed around analyst tasks and the project's actual data and capabilities. Do not simply duplicate Fraud Monitoring, AML Monitoring or their investigation case-management pages.

## 4. Navigation behaviour

1. The sidebar displays workspace-level parent sections.
2. A workspace can be expanded or collapsed.
3. Expanding a workspace reveals only its owned pages.
4. Selecting a page loads that page in the main content area.
5. The selected page should have a clear active state.
6. Navigation should preserve the existing application shell and avoid duplicate page implementations.
7. Workspace and page labels should remain consistent across the sidebar, page headings and route structure.

## 5. Migration from the current navigation

The current sidebar groups Data Lake, Fraud Monitoring, Investigation and AML Monitoring under a general Monitoring section. This is the current arrangement, not the target architecture.

Proposed ownership changes:

| Existing page/capability | Target workspace | Target page |
|---|---|---|
| Fraud Monitoring | Fraud | Fraud Monitoring |
| Fraud Investigation / case management | Fraud | Fraud Investigations |
| AML Monitoring | AML | AML Monitoring |
| AML Investigation / case management | AML | AML Investigations |
| Data Lake monitoring | System Monitoring | Data Lake Monitoring |

The generic **Investigation** page must be separated by domain ownership into Fraud Investigations and AML Investigations. Reuse existing implementations where possible; do not create duplicate copies of the same functionality.

## 6. Implementation constraints and acceptance criteria

- [ ] Finalize the Analyst Workspace page list before implementation.
- [ ] Finalize System Monitoring page scope and distinguish implemented metrics from planned instrumentation.
- [ ] Implement the sidebar hierarchy with workspaces as parent sections and pages as children.
- [ ] Move existing pages to their target workspaces without duplicating functionality.
- [ ] Verify each child page opens the correct content.
- [ ] Verify active-page indication and workspace expand/collapse behaviour.
- [ ] Verify existing Fraud and AML monitoring/investigation workflows still work after navigation changes.
- [ ] Verify Data Lake access under System Monitoring.
- [ ] Run frontend lint and production build; report actual results.
- [ ] Test navigation in the running application.

## 7. Important scope boundary

This is a navigation and information-architecture requirement. It does not authorize changes to fraud model logic, AML V3 rules, data generation, event processing or database behaviour. Those components should remain unchanged unless a separate requirement explicitly calls for changes.
