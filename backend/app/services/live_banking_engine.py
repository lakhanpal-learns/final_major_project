"""Continuous synthetic transfer engine with controlled anomaly injection.

Fraud ground truth is injected as two adjacent labelled transfers per
2,000 successful transactions. Each pair shares a sender and expresses one
of the offline generator's six fraud behaviour families. AML injection remains
one four-edge FAN_IN scenario per 3,000 successful transactions.

Ground-truth labels are persisted in PostgreSQL and omitted from Kafka events.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
import math
import random
import threading
import uuid

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.db.repository import persist_live_transfer
from app.db.tables import AccountRow
from app.services.transaction_generator import (
    _AML_TYPOLOGIES,
    _CHANNELS,
    _FRAUD_SCENARIOS,
    _build_aml_edges,
    _profile_accounts,
)


def _is_fraud_slot(sequence: int) -> bool:
    """Reserve two adjacent fraud events in each 2,000-transaction window."""
    return sequence > 0 and sequence % 2000 in (1000, 1001)


def _fraud_scenario_for_sequence(sequence: int) -> str:
    """Rotate through the six offline fraud families once per 2,000-event block."""
    if not _is_fraud_slot(sequence):
        raise ValueError("sequence is not a fraud injection slot")
    block = (sequence - 1000) // 2000
    return _FRAUD_SCENARIOS[block % len(_FRAUD_SCENARIOS)]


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
        self._fraud_scenario_counts = {name: 0 for name in _FRAUD_SCENARIOS}
        self._fraud_scenario_accounts: tuple[str, tuple[str, str]] | None = None
        self._fraud_scenario_name: str | None = None
        self._aml_injected = 0
        self._aml_scenarios = 0
        self._aml_scenario_edges: list[tuple[str, str, Decimal]] | None = None
        self._aml_scenario_typology: str | None = None
        self._normal_hard_negative: tuple[str, tuple[str, str, str], bool] | None = None
        self._last_event_timestamp: datetime | None = None
        self._behavior_profiles: dict[str, object] | None = None
        self._last_error: str | None = None
        self._rate = transactions_per_second

    def status(self) -> dict[str, object]:
        with self._lock:
            return {
                "state": self._state,
                "transactions_per_second": self._rate,
                "generated_transactions": self._generated,
                "generated_fraud_transactions": self._fraud_injected,
                "generated_fraud_scenarios": dict(self._fraud_scenario_counts),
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

    def _get_behavior_profiles(self, accounts: list[AccountRow]) -> dict[str, object]:
        """Build the same account profiles, in registry order, as offline generation."""
        if self._behavior_profiles is None:
            self._behavior_profiles = _profile_accounts(accounts, self._rng)
        return self._behavior_profiles

    def _start_fraud_pair(
        self,
        accounts: list[AccountRow],
        profiles: dict[str, object],
        sequence: int,
        timestamp: datetime,
    ) -> None:
        scenario = _fraud_scenario_for_sequence(sequence)
        if scenario == "UNUSUAL_TIME_CHANNEL_ACTIVITY":
            def outside_active_window(account: AccountRow) -> bool:
                profile = profiles[account.account_id]
                hour_distance = abs((timestamp.hour - profile.active_hour + 12) % 24 - 12)
                return hour_distance > 4

            candidates = [row for row in accounts if outside_active_window(row)]
            sender = self._rng.choice(candidates or accounts)
        elif scenario == "HIGH_VALUE_BEHAVIORAL_DEVIATION":
            candidates = [row for row in accounts if Decimal(row.balance) >= Decimal("2000000")]
            sender = self._rng.choice(candidates or sorted(
                accounts, key=lambda row: Decimal(row.balance), reverse=True
            )[:1])
        else:
            sender = self._rng.choice(accounts)
        available_receivers = [row.account_id for row in accounts if row.account_id != sender.account_id]
        if scenario == "REPEATED_BENEFICIARY_BURST":
            receiver_ids = (self._rng.choice(available_receivers),) * 2
        else:
            receiver_ids = tuple(self._rng.sample(available_receivers, 2))
        self._fraud_scenario_accounts = (sender.account_id, receiver_ids)
        self._fraud_scenario_name = scenario

    def _fraud_transfer(
        self, *, profile, scenario: str
    ) -> tuple[Decimal, str]:
        """Return scenario-specific requested amount and channel for one pair edge."""
        if scenario == "HIGH_VALUE_BEHAVIORAL_DEVIATION":
            requested = Decimal(min(400_000, max(20_000, int(profile.typical_amount) * self._rng.randint(3, 8))))
            channel = self._rng.choice(profile.channels)
        elif scenario == "RAPID_REPEATED_TRANSFERS":
            requested = Decimal(self._rng.randint(2_000, 80_000))
            channel = self._rng.choice(profile.channels)
        elif scenario == "UNUSUAL_TIME_CHANNEL_ACTIVITY":
            requested = Decimal(self._rng.randint(5_000, 250_000))
            unusual_channels = tuple(item for item in _CHANNELS if item not in profile.channels)
            channel = self._rng.choice(unusual_channels or _CHANNELS)
        elif scenario == "MULTI_RECIPIENT_BURST":
            requested = Decimal(self._rng.randint(3_000, 120_000))
            channel = self._rng.choice(profile.channels)
        elif scenario == "LOW_VALUE_HIGH_VELOCITY":
            requested = Decimal(self._rng.randint(100, 2_000))
            channel = self._rng.choice(profile.channels)
        else:  # REPEATED_BENEFICIARY_BURST
            requested = Decimal(self._rng.randint(2_000, 90_000))
            channel = self._rng.choice(profile.channels)
        return requested, channel

    def generate_one(self) -> str | None:
        """Generate and commit one completed transfer with deterministic slot scheduling."""
        with self._lock:
            sequence = self._generated + 1

        with self._session_factory() as session:
            accounts = session.scalars(
                select(AccountRow)
                .where(AccountRow.status == "ACTIVE")
                .order_by(AccountRow.account_id)
            ).all()
            if len(accounts) < 2:
                raise RuntimeError("at least two active accounts are required")
            by_id = {account.account_id: account for account in accounts}
            profiles = self._get_behavior_profiles(accounts)
            aml_edge = _aml_slot(sequence)
            is_aml = aml_edge is not None
            is_fraud = _is_fraud_slot(sequence)
            timestamp = datetime.now(timezone.utc)
            if self._last_event_timestamp is not None and timestamp <= self._last_event_timestamp:
                from datetime import timedelta
                timestamp = self._last_event_timestamp + timedelta(microseconds=1)
            fraud_scenario = None

            if is_aml:
                if aml_edge == 0:
                    block = (sequence - 2996) // 3000
                    self._aml_scenario_typology = _AML_TYPOLOGIES[block % len(_AML_TYPOLOGIES)]
                    self._aml_scenario_edges = _build_aml_edges(
                        self._aml_scenario_typology,
                        [account.account_id for account in accounts],
                        4,
                        self._rng,
                    )
                if self._aml_scenario_edges is None or self._aml_scenario_typology is None:
                    raise RuntimeError("AML scenario state is missing")
                sender_id, receiver_id, requested = self._aml_scenario_edges[aml_edge]
                aml_typology = self._aml_scenario_typology
                channel = self._rng.choice(_CHANNELS)
            elif is_fraud:
                if sequence % 2000 == 1000:
                    self._start_fraud_pair(accounts, profiles, sequence, timestamp)
                if self._fraud_scenario_accounts is None or self._fraud_scenario_name is None:
                    raise RuntimeError("fraud scenario pair state is missing")
                sender_id, receiver_ids = self._fraud_scenario_accounts
                pair_offset = sequence % 2000 - 1000
                receiver_id = receiver_ids[pair_offset]
                fraud_scenario = self._fraud_scenario_name
                sender_profile = profiles[sender_id]
                requested, channel = self._fraud_transfer(
                    profile=sender_profile,
                    scenario=fraud_scenario,
                )
                aml_typology = None
            else:
                hard_negative_offset = sequence % 20 - 5
                if hard_negative_offset == 0:
                    chosen = self._rng.sample(accounts, 4)
                    hub_id = chosen[0].account_id
                    other_ids = tuple(row.account_id for row in chosen[1:])
                    fan_in = ((sequence // 20) % 2) == 0
                    self._normal_hard_negative = (hub_id, other_ids, fan_in)
                if hard_negative_offset in (0, 1, 2) and self._normal_hard_negative is not None:
                    hub_id, other_ids, fan_in = self._normal_hard_negative
                    other_id = other_ids[hard_negative_offset]
                    sender_id, receiver_id = (other_id, hub_id) if fan_in else (hub_id, other_id)
                    if hard_negative_offset == 2:
                        self._normal_hard_negative = None
                else:
                    sender, receiver = self._rng.sample(accounts, 2)
                    sender_id, receiver_id = sender.account_id, receiver.account_id
                sender_profile = profiles[sender_id]
                if self._rng.random() < 0.08:
                    requested = Decimal(self._rng.randrange(50_000, 350_001))
                else:
                    sampled = math.exp(
                        self._rng.gauss(math.log(float(sender_profile.typical_amount)), 0.8)
                    )
                    requested = Decimal(str(min(200_000, max(100, round(sampled)))))
                channel = self._rng.choice(sender_profile.channels)
                aml_typology = None

            sender = by_id[sender_id]
            receiver = by_id[receiver_id]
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
                timestamp=timestamp,
                channel=channel,
                is_fraud=is_fraud,
                is_aml_suspicious=is_aml,
                fraud_scenario=fraud_scenario,
                aml_typology=aml_typology,
            )
            session.commit()

        self._last_event_timestamp = timestamp
        with self._lock:
            self._generated += 1
            if is_fraud:
                self._fraud_injected += 1
                self._fraud_scenario_counts[fraud_scenario] += 1
                if sequence % 2000 == 1001:
                    self._fraud_scenario_accounts = None
                    self._fraud_scenario_name = None
            if is_aml:
                self._aml_injected += 1
                if aml_edge == 3:
                    self._aml_scenarios += 1
                    self._aml_scenario_edges = None
                    self._aml_scenario_typology = None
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
