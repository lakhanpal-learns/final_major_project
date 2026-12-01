import pytest

from app.services.fraud_parity import (
    compare_categorical_feature,
    compare_feature_distributions,
    compare_numeric_feature,
    summarize_numeric_feature,
)


def test_numeric_summary_reports_quantiles_and_zero_rate():
    rows = [{"x": value} for value in (0, 10, 20, 30)]
    summary = summarize_numeric_feature(rows, "x")

    assert summary["count"] == 4
    assert summary["mean"] == 15
    assert summary["p50"] == 15
    assert summary["p90"] == pytest.approx(27)
    assert summary["zero_rate"] == 0.25


def test_numeric_comparison_reports_reference_and_candidate_deltas():
    reference = [{"x": 0}, {"x": 2}, {"x": 4}]
    candidate = [{"x": 0}, {"x": 4}, {"x": 8}]
    result = compare_numeric_feature(reference, candidate, "x")

    assert result["reference"]["mean"] == 2
    assert result["candidate"]["mean"] == 4
    assert result["delta"]["mean_absolute"] == 2
    assert result["delta"]["mean_relative"] == 1


def test_categorical_comparison_uses_total_variation_distance():
    reference = [{"channel": "UPI"}, {"channel": "UPI"}, {"channel": "NEFT"}]
    candidate = [{"channel": "UPI"}, {"channel": "NEFT"}, {"channel": "NEFT"}]
    result = compare_categorical_feature(reference, candidate, "channel")

    assert result["total_variation_distance"] == pytest.approx(1 / 3)


def test_empty_cohort_is_reported_without_fabricated_statistics():
    result = compare_feature_distributions(
        [], [{"x": 1}], numeric_features=["x"], categorical_features=["channel"]
    )

    assert result["numeric"]["x"]["delta"] is None
    assert result["categorical"]["channel"]["total_variation_distance"] is None


def test_non_finite_numeric_values_are_rejected():
    with pytest.raises(ValueError, match="Non-finite"):
        summarize_numeric_feature([{"x": float("nan")}], "x")
