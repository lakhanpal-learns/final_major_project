"""Evidence-first comparison of offline and live fraud feature distributions.

This module measures parity; it deliberately does not impose pass/fail thresholds.
Thresholds must be chosen from repeated live samples, not guessed from one run.
"""

from collections import Counter
import math
from typing import Iterable, Mapping, Sequence


def _numeric_values(rows: Sequence[Mapping], field: str) -> list[float]:
    values: list[float] = []
    for row in rows:
        value = row.get(field)
        if value is None:
            continue
        number = float(value)
        if not math.isfinite(number):
            raise ValueError(f"Non-finite value in numeric feature {field!r}")
        values.append(number)
    return values


def _quantile(sorted_values: Sequence[float], probability: float) -> float | None:
    if not sorted_values:
        return None
    position = (len(sorted_values) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[lower]
    weight = position - lower
    return sorted_values[lower] * (1.0 - weight) + sorted_values[upper] * weight


def summarize_numeric_feature(rows: Sequence[Mapping], field: str) -> dict:
    """Return stable descriptive statistics for one numeric feature."""
    values = _numeric_values(rows, field)
    if not values:
        return {
            "count": 0, "mean": None, "stddev": None, "min": None,
            "p50": None, "p90": None, "p95": None, "max": None,
            "zero_rate": None,
        }
    ordered = sorted(values)
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    return {
        "count": len(values),
        "mean": mean,
        "stddev": math.sqrt(variance),
        "min": ordered[0],
        "p50": _quantile(ordered, 0.50),
        "p90": _quantile(ordered, 0.90),
        "p95": _quantile(ordered, 0.95),
        "max": ordered[-1],
        "zero_rate": sum(value == 0 for value in values) / len(values),
    }


def compare_numeric_feature(
    reference_rows: Sequence[Mapping],
    candidate_rows: Sequence[Mapping],
    field: str,
) -> dict:
    """Compare candidate statistics with a live/reference cohort."""
    reference = summarize_numeric_feature(reference_rows, field)
    candidate = summarize_numeric_feature(candidate_rows, field)
    result = {"reference": reference, "candidate": candidate}
    if not reference["count"] or not candidate["count"]:
        result["delta"] = None
        return result

    delta = {}
    for metric in ("mean", "stddev", "p50", "p90", "p95", "zero_rate"):
        reference_value = reference[metric]
        candidate_value = candidate[metric]
        absolute = candidate_value - reference_value
        delta[f"{metric}_absolute"] = absolute
        denominator = abs(reference_value)
        delta[f"{metric}_relative"] = (
            absolute / denominator if denominator > 1e-12 else None
        )
    result["delta"] = delta
    return result


def summarize_categorical_feature(rows: Sequence[Mapping], field: str) -> dict:
    """Return category counts and proportions, including missing values."""
    values = [str(row.get(field, "<MISSING>")) for row in rows]
    counts = Counter(values)
    total = len(values)
    return {
        "count": total,
        "counts": dict(sorted(counts.items())),
        "proportions": {
            key: count / total for key, count in sorted(counts.items())
        } if total else {},
    }


def compare_categorical_feature(
    reference_rows: Sequence[Mapping],
    candidate_rows: Sequence[Mapping],
    field: str,
) -> dict:
    """Compare category proportions using total variation distance (0..1)."""
    reference = summarize_categorical_feature(reference_rows, field)
    candidate = summarize_categorical_feature(candidate_rows, field)
    categories = set(reference["proportions"]) | set(candidate["proportions"])
    distance = None
    if reference["count"] and candidate["count"]:
        distance = 0.5 * sum(
            abs(
                reference["proportions"].get(category, 0.0)
                - candidate["proportions"].get(category, 0.0)
            )
            for category in categories
        )
    return {
        "reference": reference,
        "candidate": candidate,
        "total_variation_distance": distance,
    }


def compare_feature_distributions(
    reference_rows: Sequence[Mapping],
    candidate_rows: Sequence[Mapping],
    numeric_features: Iterable[str],
    categorical_features: Iterable[str],
) -> dict:
    """Build a JSON-serializable report for selected model features."""
    return {
        "reference_rows": len(reference_rows),
        "candidate_rows": len(candidate_rows),
        "numeric": {
            field: compare_numeric_feature(reference_rows, candidate_rows, field)
            for field in numeric_features
        },
        "categorical": {
            field: compare_categorical_feature(reference_rows, candidate_rows, field)
            for field in categorical_features
        },
        "interpretation": (
            "Descriptive comparison only. No parity threshold is implied; "
            "set tolerances only after collecting repeated representative live samples."
        ),
    }
