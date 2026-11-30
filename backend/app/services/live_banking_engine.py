"""Continuous synthetic transfer engine with controlled anomaly injection.

Generation ratios are based on successful transactions in this engine process:
two fraud-labelled transfers per 2,000 transactions, and one four-transfer
AML fan-in scenario per 3,000 transactions. Ground-truth labels are persisted
in the ledger but deliberately excluded from Kafka inference event payloads.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
import random
import threading
import time
import uuid

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db.repository import persist_live_transfer
from app.db.tables import AccountRow


def _is_fraud_slot(sequence: int) -> bool:
    """Place two isolated fraud events in each 2,000-transaction window."""
    return sequence > 0 and sequence % 1000 == 0


def _aml_slot(sequence: int) -> int | None:
    """Return the 0-based edge index for the final four slots of each 3,000."""
    position = sequence % 3000
    if position in (2996, 2997, 2998, 2999):
        return position - 2996
    return None


class LiveBankingEngine:
    """Single-process background worker with start/pause/resume/stop controls."""

    def __init__(
        self,
        session_factory: sessionmaker,
        transactions_per_second: float = 10.0,
        seed: int | None = None,
    ) -> None:
        if transactions_per_second <= 0:
            raise ValueError("transactions_per_second must be greater than zero")
        self._session_factory = session_factory
        self._interval = 1.0 / transactions_per_second
        self._rng = random.Random(seed)
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._resume_event = threading.Event()
        self._resume_event.set()
        self._thread: threading.Thread | None = None
        self._state = "stopped"
        self._generated = 0
        self._fraud_injected = 0
        self._aml_injected = 0
        self._aml_scenarios = 0
        self._aml_scenario_accounts: tuple[list[str], str] | None = None
        self._last_error: str | None = None
        self._rate = transactions_per_second

    def status(self) -> dict[str, object]:
        with self._lock:
            return {
                "state": self._state,
                "transactions_per_second": self._rate,
                "generated_transactions": self._generated,
                "generated_fraud_transactions": self._fraud_injected,
                "generated_aml_transactions": self._aml_injected,
                "generated_aml_scenarios": self._aml_scenarios,
                "last_error": self._last_error,
            }

    def start(self) -> dict[str, object]:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return self.status()
            self._stop_event.clear()
            self._resume_event.set()
            self._state = "running"
            self._last_error = None
            self._thread = threading.Thread(
                target=self._run, name="sentinel-banking-engine", daemon=True
            )
            self._thread.start()
        return self.status()

    def pause(self) -> dict[str, object]:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                raise RuntimeError("engine is not running")
            self._resume_event.clear()
            self._state = "paused"
        return self.status()

    def resume(self) -> dict[str, object]:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                raise RuntimeError("engine is not running")
            self._resume_event.set()
            self._state = "running"
        return self.status()

    def stop(self, timeout: float = 10.0) -> dict[str, object]:
        with self._lock:
            thread = self._thread
            if thread is None:
                self._state = "stopped"
                return self.status()
            self._stop_event.set()
            self._resume_event.set()
        thread.join(timeout=timeout)
        if thread.is_alive():
            raise TimeoutError("engine did not stop within the requested timeout")
        with self._lock:
            self._state = "stopped"
            self._thread = None
        return self.status()

    def generate_one(self) -> str | None:
        """Generate and commit one transfer with deterministic rate scheduling."""
        with self._lock:
            sequence = self._generated + 1

        with self._session_factory() as session:
            accounts = session.scalars(
                select(AccountRow).where(AccountRow.status == "ACTIVE")
            ).all()
            if len(accounts) < 2:
                raise RuntimeError("at least two active accounts are required")
            by_id = {account.account_id: account for account in accounts}
            aml_edge = _aml_slot(sequence)
            is_aml = aml_edge is not None
            is_fraud = _is_fraud_slot(sequence)

            if is_aml:
                if aml_edge == 0:
                    chosen = self._rng.sample(accounts, 5)
                    self._aml_scenario_accounts = (
                        [account.account_id for account in chosen[:4]],
                        chosen[4].account_id,
                    )
                if self._aml_scenario_accounts is None:
                    raise RuntimeError("AML scenario state is missing")
                senders, receiver_id = self._aml_scenario_accounts
                sender_id = senders[aml_edge]
                receiver_id = receiver_id
                requested = Decimal(self._rng.randint(25_000, 35_000))
                aml_typology = "FAN_IN"
            else:
                sender, receiver = self._rng.sample(accounts, 2)
                sender_id, receiver_id = sender.account_id, receiver.account_id
                requested = (
                    Decimal(self._rng.randint(150_000, 300_000))
                    if is_fraud else Decimal(self._rng.randint(100, 100_000))
                )
                aml_typology = None

            sender = by_id[sender_id]
            available = Decimal(sender.balance)
            if available < Decimal("0.01"):
                return None
            amount = min(requested, available * Decimal("0.25"))
            amount = amount.quantize(Decimal("0.01"), rounding=ROUND_DOWN)
            if amount <= 0:
                return None

            transaction_id = f"TXN{uuid.uuid4().hex[:24].upper()}"
            persist_live_transfer(
                session,
                transaction_id=transaction_id,
                sender_account_id=sender_id,
                receiver_account_id=receiver_id,
                amount=amount,
                timestamp=datetime.now(timezone.utc),
                channel=self._rng.choice(("UPI", "IMPS", "NEFT", "RTGS", "INTERNAL")),
                is_fraud=is_fraud,
                is_aml_suspicious=is_aml,
                fraud_scenario="CONTROLLED_HIGH_VALUE_TRANSFER" if is_fraud else None,
                aml_typology=aml_typology,
            )
            session.commit()

        with self._lock:
            self._generated += 1
            if is_fraud:
                self._fraud_injected += 1
            if is_aml:
                self._aml_injected += 1
                if aml_edge == 3:
                    self._aml_scenarios += 1
                    self._aml_scenario_accounts = None
        return transaction_id

    def _run(self) -> None:
        while not self._stop_event.is_set():
            self._resume_event.wait()
            if self._stop_event.is_set():
                break
            try:
                self.generate_one()
                with self._lock:
                    self._last_error = None
            except Exception as exc:  # keep worker alive; expose failure to operations API
                with self._lock:
                    self._last_error = f"{type(exc).__name__}: {exc}"
            # Delay after each committed attempt; do not burst to catch up after DB latency.
            self._stop_event.wait(self._interval)
        with self._lock:
            self._state = "stopped"
