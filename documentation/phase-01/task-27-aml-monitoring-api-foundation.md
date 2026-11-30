# Task 27 — AML Monitoring API Foundation

## Objective

Expose the already implemented AML V3 findings to the Sentinel dashboard through read-only FastAPI endpoints. This task does not modify the AML detection rules or run a new evaluation.

## Existing implementation reused

- `backend/app/services/aml_rules.py`: frozen `aml_rules_v3` detection logic.
- `backend/app/services/aml_event_consumer.py`: independent Kafka consumer processing `bank.transactions.v1`.
- `backend/app/consume_aml.py`: standalone AML worker entry point.
- `aml_event_inbox` and `aml_findings`: persisted event inbox and rule findings.

## API endpoints added

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/aml/summary` | Active rule-version counts by typology and severity, inbox count, ledger count and coverage |
| GET | `/aml/findings` | Paginated findings with typology, severity, rule-version and text filters |
| GET | `/aml/findings/{finding_id}` | One finding with evidence and canonical transaction/account context |

The default rule version is `aml_rules_v3`; historical rule versions can be requested explicitly. Findings are joined to canonical transaction, account and customer records. The API does not expose synthetic AML labels as operational detection results.

## Files

- `backend/app/services/aml_monitoring.py`
- `backend/app/main.py`
- `backend/tests/test_aml_monitoring_api.py`

## Verification

Automated API tests are included for:
- Active-version summary counts and exclusion of historical rule versions by default.
- Finding filters and canonical account/customer context.
- Finding detail 404 behavior.
- Rejection of unsupported typology and severity filters.

Run from `backend`:

```powershell
python -m pytest tests/test_aml_monitoring_api.py -v
python -m pytest
```

Runtime verification against the user's PostgreSQL database is pending until the updated branch is pulled and these tests pass locally.

## Interpretation and limitations

- AML findings are synthetic rule-based investigation leads, not confirmed money laundering.
- The summary's inbox-to-ledger ratio is event processing coverage, not model recall or detection coverage.
- The endpoints are read-only and do not create AML cases or change findings.
- Authentication and role-based access control are not implemented in this academic prototype.
- AML V3 thresholds and detection logic remain unchanged.
