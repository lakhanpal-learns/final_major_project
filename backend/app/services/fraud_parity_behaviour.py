"""Per-account behavioural summaries for offline/live fraud parity diagnostics."""

from collections import Counter, defaultdict
import math
from typing import Mapping, Sequence


def _quantile(values: Sequence[float], probability: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return float(ordered[lower])
    fraction = position - lower
    return float(ordered[lower] * (1 - fraction) + ordered[upper] * fraction)


def _count_distribution(counts: Counter) -> dict:
    values = [float(value) for value in counts.values()]
    if not values:
        return {
            "active_accounts": 0,
            "total_transactions": 0,
            "mean": None,
            "p50": None,
            "p90": None,
            "p95": None,
            "max": None,
        }
    return {
        "active_accounts": len(values),
        "total_transactions": int(sum(values)),
        "mean": sum(values) / len(values),
        "p50": _quantile(values, 0.50),
        "p90": _quantile(values, 0.90),
        "p95": _quantile(values, 0.95),
        "max": max(values),
    }


def _concentration(counts: Counter) -> dict:
    total = sum(counts.values())
    if not total:
        return {
            "hhi": None,
            "top_1pct_account_transaction_share": None,
            "top_5pct_account_transaction_share": None,
        }
    ranked = sorted(counts.values(), reverse=True)
    shares = [value / total for value in ranked]
    top_1 = max(1, math.ceil(len(ranked) * 0.01))
    top_5 = max(1, math.ceil(len(ranked) * 0.05))
    return {
        "hhi": sum(share * share for share in shares),
        "top_1pct_account_transaction_share": sum(ranked[:top_1]) / total,
        "top_5pct_account_transaction_share": sum(ranked[:top_5]) / total,
    }


def _activity_bucket(count: int) -> str:
    if count == 1:
        return "1"
    if count == 2:
        return "2"
    if count <= 4:
        return "3-4"
    return "5+"


def summarize_account_behaviour(records: Sequence[Mapping]) -> dict:
    """Summarize account activity, repeated pairs and amount/channel by sender activity.

    Counts are calculated only over the supplied cohort window. This is a
    descriptive cohort-level diagnostic, not a rolling-window feature.
    """
    sender_counts: Counter = Counter()
    receiver_counts: Counter = Counter()
    pair_counts: Counter = Counter()
    amount_by_bucket: dict[str, list[float]] = defaultdict(list)
    channels_by_bucket: dict[str, Counter] = defaultdict(Counter)
    normalized = []

    for record in records:
        sender = str(record["sender_account_id"])
        receiver = str(record["receiver_account_id"])
        if sender == receiver:
            raise ValueError("self-transfer found in parity cohort")
        amount = float(record["amount"])
        if not math.isfinite(amount):
            raise ValueError("transaction amount must be finite")
        channel = str(record["channel"])
        sender_counts[sender] += 1
        receiver_counts[receiver] += 1
        pair_counts[(sender, receiver)] += 1
        normalized.append((sender, receiver, amount, channel))

    for sender, _receiver, amount, channel in normalized:
        bucket = _activity_bucket(sender_counts[sender])
        amount_by_bucket[bucket].append(amount)
        channels_by_bucket[bucket][channel] += 1

    repeated_pairs = {
        pair: count for pair, count in pair_counts.items() if count >= 2
    }
    transaction_count = len(normalized)
    repeated_pair_transactions = sum(repeated_pairs.values())
    bucket_summary = {}
    for bucket in ("1", "2", "3-4", "5+"):
        amounts = amount_by_bucket.get(bucket, [])
        channel_counts = channels_by_bucket.get(bucket, Counter())
        bucket_total = sum(channel_counts.values())
        bucket_summary[bucket] = {
            "transactions": len(amounts),
            "mean_amount": sum(amounts) / len(amounts) if amounts else None,
            "channel_counts": dict(sorted(channel_counts.items())),
            "channel_proportions": {
                channel: count / bucket_total
                for channel, count in sorted(channel_counts.items())
            } if bucket_total else {},
        }

    return {
        "transactions": transaction_count,
        "sender_transactions_per_active_account": _count_distribution(sender_counts),
        "receiver_transactions_per_active_account": _count_distribution(receiver_counts),
        "sender_concentration": _concentration(sender_counts),
        "receiver_concentration": _concentration(receiver_counts),
        "sender_receiver_pairs": {
            "unique_pairs": len(pair_counts),
            "repeated_pairs": len(repeated_pairs),
            "repeated_pair_share": (
                len(repeated_pairs) / len(pair_counts) if pair_counts else None
            ),
            "transactions_on_repeated_pairs": repeated_pair_transactions,
            "transaction_share_on_repeated_pairs": (
                repeated_pair_transactions / transaction_count if transaction_count else None
            ),
            "max_transactions_per_pair": max(pair_counts.values(), default=0),
        },
        "amount_and_channel_by_sender_activity": bucket_summary,
    }


def compare_account_behaviour(
    reference_records: Sequence[Mapping],
    candidate_records: Sequence[Mapping],
) -> dict:
    """Return side-by-side cohort summaries without imposing pass/fail thresholds."""
    return {
        "reference": summarize_account_behaviour(reference_records),
        "candidate": summarize_account_behaviour(candidate_records),
        "interpretation": (
            "Descriptive cohort-level account behaviour. Account counts are based "
            "only on transactions inside each supplied cohort; inactive registry "
            "accounts are not included. No parity threshold or pass/fail decision "
            "is implied."
        ),
    }
