"""Sentinel API application entry point and local simulation controls."""

import os
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_transactions_per_second
from app.db.database import create_db_engine, create_schema, create_session_factory
from app.services.fraud_investigations import (
    create_investigation,
    get_investigation,
    list_investigations,
    update_investigation,
)
from app.services.fraud_monitoring import (
    get_fraud_prediction,
    get_fraud_summary,
    list_fraud_predictions,
)
from app.services.aml_monitoring import (
    get_aml_finding,
    get_aml_summary,
    list_aml_findings,
)
from app.services.aml_investigations import (
    create_aml_investigation,
    get_aml_investigation,
    list_aml_investigations,
    update_aml_investigation,
)
from app.services.live_banking_engine import LiveBankingEngine
from app.services.data_lake_operations import inspect_data_lake
from app.services.data_lake_reconciliation import run_data_lake_reconciliation
from app.services.analyst_workspace import (
    get_analyst_overview, get_customer, get_account, get_transaction,
    list_customers, list_accounts, list_transactions,
)

app = FastAPI(
    title="Sentinel Banking Intelligence API",
    description=(
        "Downstream fraud detection and AML monitoring platform "
        "for a simulated banking environment."
    ),
    version="0.2.0",
)

# Keep browser access limited to the local Next.js development origin by default.
_cors_origins = [
    origin.strip()
    for origin in os.getenv("SENTINEL_CORS_ORIGINS", "http://localhost:3000").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    allow_headers=["Accept", "Content-Type"],
)

_live_engine: LiveBankingEngine | None = None


def _get_live_engine() -> LiveBankingEngine:
    """Create one process-local worker controller on first use."""
    global _live_engine
    if _live_engine is None:
        database_engine = create_db_engine()
        _live_engine = LiveBankingEngine(
            create_session_factory(database_engine),
            transactions_per_second=get_transactions_per_second(),
        )
    return _live_engine


@app.get("/health", tags=["Operations"])
async def health_check() -> dict[str, str]:
    """Return basic process health; dependency health is added in a later task."""
    return {"status": "ok", "service": "sentinel-api", "version": "0.2.0"}


@app.get("/simulation/status", tags=["Simulation"])
async def simulation_status() -> dict[str, object]:
    """Read the local synthetic banking worker state."""
    if _live_engine is None:
        return {
            "state": "stopped",
            "transactions_per_second": get_transactions_per_second(),
            "generated_transactions": 0,
            "last_error": None,
        }
    return _live_engine.status()


@app.post("/simulation/start", tags=["Simulation"])
async def start_simulation() -> dict[str, object]:
    """Start continuous transaction generation in a background thread."""
    try:
        return _get_live_engine().start()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/simulation/pause", tags=["Simulation"])
async def pause_simulation() -> dict[str, object]:
    """Pause the running generator without terminating its worker thread."""
    if _live_engine is None:
        raise HTTPException(status_code=409, detail="engine is not running")
    try:
        return _live_engine.pause()
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/simulation/resume", tags=["Simulation"])
async def resume_simulation() -> dict[str, object]:
    """Resume a paused generator."""
    if _live_engine is None:
        raise HTTPException(status_code=409, detail="engine is not running")
    try:
        return _live_engine.resume()
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/simulation/stop", tags=["Simulation"])
async def stop_simulation() -> dict[str, object]:
    """Stop the worker and wait for its current database operation to finish."""
    if _live_engine is None:
        return {
            "state": "stopped",
            "transactions_per_second": get_transactions_per_second(),
            "generated_transactions": 0,
            "last_error": None,
        }
    try:
        return _live_engine.stop()
    except TimeoutError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


class InvestigationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transaction_id: str = Field(min_length=1, max_length=32)
    assigned_to: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=4000)


class InvestigationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str | None = Field(default=None, pattern="^(OPEN|UNDER_REVIEW|CLOSED)$")
    assigned_to: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=4000)


class AMLInvestigationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    finding_id: str = Field(min_length=1, max_length=36)
    assigned_to: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=4000)


class AMLInvestigationUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str | None = Field(default=None, pattern="^(OPEN|UNDER_REVIEW|CLOSED)$")
    assigned_to: str | None = Field(default=None, max_length=120)
    note: str | None = Field(default=None, max_length=4000)


@app.post("/fraud/investigations", status_code=201, tags=["Fraud Investigation"])
def open_fraud_investigation(payload: InvestigationCreateRequest) -> dict[str, object]:
    engine = create_db_engine()
    try:
        create_schema(engine)
        with create_session_factory(engine)() as session:
            try:
                return create_investigation(
                    session, transaction_id=payload.transaction_id,
                    assigned_to=payload.assigned_to, note=payload.note,
                )
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except (ValueError, FileExistsError) as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
    finally:
        engine.dispose()


@app.get("/fraud/investigations", tags=["Fraud Investigation"])
def fraud_investigation_list(
    status: str | None = Query(default=None, pattern="^(OPEN|UNDER_REVIEW|CLOSED)$"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, object]:
    engine = create_db_engine()
    try:
        create_schema(engine)
        with create_session_factory(engine)() as session:
            return list_investigations(session, status=status, limit=limit, offset=offset)
    finally:
        engine.dispose()


@app.get("/fraud/investigations/{investigation_id}", tags=["Fraud Investigation"])
def fraud_investigation_detail(investigation_id: str) -> dict[str, object]:
    engine = create_db_engine()
    try:
        create_schema(engine)
        with create_session_factory(engine)() as session:
            result = get_investigation(session, investigation_id)
            if result is None:
                raise HTTPException(status_code=404, detail="Investigation not found")
            return result
    finally:
        engine.dispose()


@app.patch("/fraud/investigations/{investigation_id}", tags=["Fraud Investigation"])
def update_fraud_investigation(
    investigation_id: str, payload: InvestigationUpdateRequest
) -> dict[str, object]:
    engine = create_db_engine()
    try:
        create_schema(engine)
        with create_session_factory(engine)() as session:
            try:
                result = update_investigation(
                    session, investigation_id=investigation_id, status=payload.status,
                    assigned_to=payload.assigned_to,
                    update_assignee="assigned_to" in payload.model_fields_set,
                    note=payload.note,
                )
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            if result is None:
                raise HTTPException(status_code=404, detail="Investigation not found")
            return result
    finally:
        engine.dispose()


@app.get("/aml/summary", tags=["AML Monitoring"])
def aml_monitoring_summary(
    rule_version: str = Query(default="aml_rules_v3", min_length=1, max_length=40),
) -> dict[str, object]:
    """Return persisted AML finding counts for the selected rule version."""
    engine = create_db_engine()
    try:
        with create_session_factory(engine)() as session:
            return get_aml_summary(session, rule_version=rule_version)
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"Unable to read AML monitoring summary: {exc}"
        ) from exc
    finally:
        engine.dispose()


@app.get("/aml/findings", tags=["AML Monitoring"])
def aml_finding_list(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    typology: str | None = Query(default=None, pattern="^(FAN_IN|FAN_OUT|STRUCTURING|LAYERING|CIRCULAR_TRANSFER)$"),
    severity: str | None = Query(default=None, pattern="^(LOW|MEDIUM|HIGH|CRITICAL)$"),
    rule_version: str = Query(default="aml_rules_v3", min_length=1, max_length=40),
    search: str | None = Query(default=None, min_length=1, max_length=120),
) -> dict[str, object]:
    """Return paginated persisted AML findings joined to canonical account context."""
    engine = create_db_engine()
    try:
        with create_session_factory(engine)() as session:
            return list_aml_findings(
                session, limit=limit, offset=offset, typology=typology,
                severity=severity, rule_version=rule_version, search=search,
            )
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"Unable to read AML findings: {exc}"
        ) from exc
    finally:
        engine.dispose()


@app.get("/aml/findings/{finding_id}", tags=["AML Monitoring"])
def aml_finding_detail(finding_id: str) -> dict[str, object]:
    """Return one persisted AML finding and its structured evidence."""
    engine = create_db_engine()
    try:
        with create_session_factory(engine)() as session:
            result = get_aml_finding(session, finding_id)
            if result is None:
                raise HTTPException(status_code=404, detail="AML finding not found")
            return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"Unable to read AML finding: {exc}"
        ) from exc
    finally:
        engine.dispose()


@app.post("/aml/investigations", status_code=201, tags=["AML Investigation"])
def open_aml_investigation(payload: AMLInvestigationCreateRequest) -> dict[str, object]:
    """Open one case for an existing AML finding without modifying the finding."""
    engine = create_db_engine()
    try:
        create_schema(engine)
        with create_session_factory(engine)() as session:
            try:
                return create_aml_investigation(
                    session, finding_id=payload.finding_id,
                    assigned_to=payload.assigned_to, note=payload.note,
                )
            except LookupError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc
            except FileExistsError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
    finally:
        engine.dispose()


@app.get("/aml/investigations", tags=["AML Investigation"])
def aml_investigation_list(
    status: str | None = Query(default=None, pattern="^(OPEN|UNDER_REVIEW|CLOSED)$"),
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> dict[str, object]:
    """List AML investigation cases with status filtering and pagination."""
    engine = create_db_engine()
    try:
        create_schema(engine)
        with create_session_factory(engine)() as session:
            return list_aml_investigations(
                session, status=status, limit=limit, offset=offset
            )
    finally:
        engine.dispose()


@app.get("/aml/investigations/{investigation_id}", tags=["AML Investigation"])
def aml_investigation_detail(investigation_id: str) -> dict[str, object]:
    """Return a case, its source finding, and append-only history."""
    engine = create_db_engine()
    try:
        create_schema(engine)
        with create_session_factory(engine)() as session:
            result = get_aml_investigation(session, investigation_id)
            if result is None:
                raise HTTPException(status_code=404, detail="AML investigation not found")
            return result
    finally:
        engine.dispose()


@app.patch("/aml/investigations/{investigation_id}", tags=["AML Investigation"])
def update_aml_investigation_route(
    investigation_id: str, payload: AMLInvestigationUpdateRequest
) -> dict[str, object]:
    """Update case workflow fields and append an immutable history entry."""
    engine = create_db_engine()
    try:
        create_schema(engine)
        with create_session_factory(engine)() as session:
            try:
                result = update_aml_investigation(
                    session, investigation_id=investigation_id, status=payload.status,
                    assigned_to=payload.assigned_to,
                    update_assignee="assigned_to" in payload.model_fields_set,
                    note=payload.note,
                )
            except ValueError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            if result is None:
                raise HTTPException(status_code=404, detail="AML investigation not found")
            return result
    finally:
        engine.dispose()


@app.get("/analyst/overview", tags=["Analyst Workspace"])
def analyst_overview() -> dict[str, object]:
    engine = create_db_engine()
    try:
        with create_session_factory(engine)() as session:
            return get_analyst_overview(session)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Unable to read analyst overview: {exc}") from exc
    finally:
        engine.dispose()


@app.get("/analyst/customers", tags=["Analyst Workspace"])
def analyst_customer_list(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, min_length=1, max_length=120),
) -> dict[str, object]:
    engine = create_db_engine()
    try:
        with create_session_factory(engine)() as session:
            return list_customers(session, limit=limit, offset=offset, search=search)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Unable to read customers: {exc}") from exc
    finally:
        engine.dispose()


@app.get("/analyst/customers/{customer_id}", tags=["Analyst Workspace"])
def analyst_customer_detail(customer_id: str) -> dict[str, object]:
    engine = create_db_engine()
    try:
        with create_session_factory(engine)() as session:
            result = get_customer(session, customer_id)
            if result is None:
                raise HTTPException(status_code=404, detail="Customer not found")
            return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Unable to read customer: {exc}") from exc
    finally:
        engine.dispose()


@app.get("/analyst/accounts", tags=["Analyst Workspace"])
def analyst_account_list(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, min_length=1, max_length=120),
    status: str | None = Query(default=None, min_length=1, max_length=20),
) -> dict[str, object]:
    engine = create_db_engine()
    try:
        with create_session_factory(engine)() as session:
            return list_accounts(session, limit=limit, offset=offset, search=search, status=status)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Unable to read accounts: {exc}") from exc
    finally:
        engine.dispose()


@app.get("/analyst/accounts/{account_id}", tags=["Analyst Workspace"])
def analyst_account_detail(
    account_id: str,
    transaction_limit: int = Query(default=25, ge=1, le=100),
    transaction_offset: int = Query(default=0, ge=0),
) -> dict[str, object]:
    engine = create_db_engine()
    try:
        with create_session_factory(engine)() as session:
            result = get_account(
                session, account_id, transaction_limit=transaction_limit,
                transaction_offset=transaction_offset,
            )
            if result is None:
                raise HTTPException(status_code=404, detail="Account not found")
            return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Unable to read account: {exc}") from exc
    finally:
        engine.dispose()


@app.get("/analyst/transactions", tags=["Analyst Workspace"])
def analyst_transaction_list(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, min_length=1, max_length=120),
    status: str | None = Query(default=None, min_length=1, max_length=20),
    channel: str | None = Query(default=None, min_length=1, max_length=20),
    transaction_type: str | None = Query(default=None, min_length=1, max_length=32),
    currency: str | None = Query(default=None, min_length=1, max_length=3),
) -> dict[str, object]:
    engine = create_db_engine()
    try:
        with create_session_factory(engine)() as session:
            return list_transactions(
                session, limit=limit, offset=offset, search=search, status=status,
                channel=channel, transaction_type=transaction_type, currency=currency,
            )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Unable to read transactions: {exc}") from exc
    finally:
        engine.dispose()


@app.get("/analyst/transactions/{transaction_id}", tags=["Analyst Workspace"])
def analyst_transaction_detail(transaction_id: str) -> dict[str, object]:
    engine = create_db_engine()
    try:
        with create_session_factory(engine)() as session:
            result = get_transaction(session, transaction_id)
            if result is None:
                raise HTTPException(status_code=404, detail="Transaction not found")
            return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Unable to read transaction: {exc}") from exc
    finally:
        engine.dispose()


def _data_lake_paths() -> dict[str, Path]:
    """Resolve data-lake directories using the same environment overrides as the CLIs."""
    backend = Path(__file__).resolve().parents[1]
    lake = backend / "data" / "lake"
    return {
        "bronze": Path(os.getenv("SENTINEL_BRONZE_DIR", str(lake / "bronze"))),
        "silver": Path(os.getenv("SENTINEL_SILVER_DIR", str(lake / "silver"))),
        "quarantine": Path(os.getenv("SENTINEL_QUARANTINE_DIR", str(lake / "quarantine"))),
        "gold": Path(os.getenv("SENTINEL_GOLD_DIR", str(lake / "gold"))),
    }


@app.get("/fraud/summary", tags=["Fraud Monitoring"])
def fraud_monitoring_summary() -> dict[str, object]:
    """Return aggregate counts from persisted fraud predictions."""
    engine = create_db_engine()
    session_factory = create_session_factory(engine)
    try:
        with session_factory() as session:
            return get_fraud_summary(session)
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"Unable to read fraud monitoring summary: {exc}"
        ) from exc
    finally:
        engine.dispose()


@app.get("/fraud/predictions", tags=["Fraud Monitoring"])
def fraud_prediction_list(
    limit: int = Query(default=25, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    predicted_is_fraud: bool | None = Query(default=None),
    min_probability: float | None = Query(default=None, ge=0, le=1),
    max_probability: float | None = Query(default=None, ge=0, le=1),
    search: str | None = Query(default=None, min_length=1, max_length=120),
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
) -> dict[str, object]:
    """Return paginated predictions joined to canonical transaction/account data."""
    if min_probability is not None and max_probability is not None and min_probability > max_probability:
        raise HTTPException(status_code=422, detail="min_probability must not exceed max_probability")
    if since is not None and until is not None and since > until:
        raise HTTPException(status_code=422, detail="since must not be later than until")
    engine = create_db_engine()
    session_factory = create_session_factory(engine)
    try:
        with session_factory() as session:
            return list_fraud_predictions(
                session,
                limit=limit,
                offset=offset,
                predicted_is_fraud=predicted_is_fraud,
                min_probability=min_probability,
                max_probability=max_probability,
                search=search,
                since=since,
                until=until,
            )
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"Unable to read fraud predictions: {exc}"
        ) from exc
    finally:
        engine.dispose()


@app.get("/fraud/predictions/{transaction_id}", tags=["Fraud Monitoring"])
def fraud_prediction_detail(transaction_id: str) -> dict[str, object]:
    """Return one persisted prediction and its canonical transaction context."""
    engine = create_db_engine()
    session_factory = create_session_factory(engine)
    try:
        with session_factory() as session:
            result = get_fraud_prediction(session, transaction_id)
            if result is None:
                raise HTTPException(status_code=404, detail="Fraud prediction not found")
            return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"Unable to read fraud prediction: {exc}"
        ) from exc
    finally:
        engine.dispose()


@app.get("/data-lake/status", tags=["Data Lake"])
def data_lake_status() -> dict[str, object]:
    """Return live filesystem-backed layer health and partition progress."""
    paths = _data_lake_paths()
    try:
        return inspect_data_lake(
            paths["bronze"], paths["silver"], paths["quarantine"], paths["gold"]
        )
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"Unable to inspect data lake: {exc}"
        ) from exc


@app.get("/data-lake/quality", tags=["Data Lake"])
def data_lake_quality() -> dict[str, object]:
    """Run read-only cross-layer reconciliation and return the current quality report."""
    paths = _data_lake_paths()
    try:
        return run_data_lake_reconciliation(
            paths["bronze"], paths["silver"], paths["quarantine"], paths["gold"]
        )
    except Exception as exc:
        raise HTTPException(
            status_code=503, detail=f"Unable to reconcile data lake: {exc}"
        ) from exc


@app.get("/data-lake/recovery-policy", tags=["Data Lake"])
def data_lake_recovery_policy() -> dict[str, object]:
    """Describe supported recovery safeguards; recovery is deliberately not API-triggered."""
    return {
        "recovery_command": "python -m app.recover_data_lake",
        "execution_via_api": False,
        "policy": {
            "existing_complete_silver_quarantine_pairs": "SKIPPED",
            "incomplete_silver_quarantine_pairs": "FAIL_CLOSED",
            "bronze_source_files": "PRESERVED",
            "automatic_file_deletion": False,
            "sequence": [
                "reprocess_bronze_into_silver_and_quarantine",
                "rebuild_gold_aggregates",
                "run_cross_layer_reconciliation",
            ],
        },
        "note": (
            "Recovery can rewrite derived Silver and Gold files. It remains an "
            "operator-invoked CLI action; this unauthenticated API exposes policy only."
        ),
    }
