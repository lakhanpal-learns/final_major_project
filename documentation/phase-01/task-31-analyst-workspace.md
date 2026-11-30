# Task 31 — Analyst Workspace

## Purpose
Provide a read-only workspace for exploring canonical simulated banking records. It is separate from Fraud Monitoring, Fraud Investigations, AML Monitoring and AML Investigations.

## Pages
1. **Overview** — customer, account and transaction counts; transaction status and channel counts; transaction amounts grouped by currency.
2. **Customers** — searchable customer directory and customer details with linked accounts and transaction count.
3. **Accounts** — searchable account directory and account details with recorded balance, status and recent linked transactions.
4. **Transactions** — searchable ledger transaction list and transaction detail with sender/receiver account context.

## Data boundaries
- Source of truth: existing `customers`, `accounts` and `transactions` PostgreSQL tables.
- Read-only. No create, update or delete endpoints.
- Synthetic detection labels and scenario metadata (`is_fraud`, `is_aml_suspicious`, `fraud_scenario`, `aml_typology`) are excluded from every Analyst API response.
- Fraud predictions and AML findings remain in their dedicated workspaces.
- Transaction amounts are aggregated separately by currency. No exchange-rate conversion or cross-currency total is calculated.
- Account balance is the currently recorded account balance; this workspace does not claim to provide a historical balance series.
- Search and pagination are supported. List page size is capped at 100.
- No risk scores, behavioural predictions, customer profiling, network analytics or inferred suspicious-activity claims.

## API
- `GET /analyst/overview`
- `GET /analyst/customers`
- `GET /analyst/customers/{customer_id}`
- `GET /analyst/accounts`
- `GET /analyst/accounts/{account_id}`
- `GET /analyst/transactions`
- `GET /analyst/transactions/{transaction_id}`

## Verification
Backend tests are in `backend/tests/test_analyst_workspace_api.py`. They cover overview aggregates, search/detail behavior, account-linked transactions, not-found responses and exclusion of synthetic fraud/AML metadata. Local test execution and browser verification must be recorded after running the project locally; GitHub commits alone do not establish runtime success.
