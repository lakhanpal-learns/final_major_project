from app.services.fraud_parity_behaviour import (
    compare_account_behaviour,
    summarize_account_behaviour,
)


def _row(sender, receiver, amount=100, channel="UPI"):
    return {
        "sender_account_id": sender,
        "receiver_account_id": receiver,
        "amount": amount,
        "channel": channel,
    }


def test_summarizes_sender_receiver_counts_and_repeated_pairs():
    rows = [
        _row("A", "B"),
        _row("A", "B", 200, "IMPS"),
        _row("A", "C"),
        _row("D", "B"),
    ]

    result = summarize_account_behaviour(rows)

    assert result["sender_transactions_per_active_account"]["active_accounts"] == 2
    assert result["sender_transactions_per_active_account"]["mean"] == 2
    assert result["receiver_transactions_per_active_account"]["active_accounts"] == 2
    assert result["sender_receiver_pairs"]["unique_pairs"] == 3
    assert result["sender_receiver_pairs"]["repeated_pairs"] == 1
    assert result["sender_receiver_pairs"]["transaction_share_on_repeated_pairs"] == 0.5
    assert result["sender_receiver_pairs"]["max_transactions_per_pair"] == 2


def test_reports_sender_concentration():
    rows = [_row("A", "B") for _ in range(8)] + [
        _row("C", "D"),
        _row("E", "F"),
    ]

    result = summarize_account_behaviour(rows)

    import pytest

    assert result["sender_concentration"]["hhi"] == pytest.approx(0.66)
    assert result["sender_concentration"]["top_1pct_account_transaction_share"] == 0.8


def test_conditions_amount_and_channel_on_sender_activity():
    rows = [
        _row("A", "B", 100, "UPI"),
        _row("A", "C", 200, "IMPS"),
        _row("B", "C", 300, "NEFT"),
    ]

    result = summarize_account_behaviour(rows)
    buckets = result["amount_and_channel_by_sender_activity"]

    assert buckets["1"]["transactions"] == 1
    assert buckets["1"]["mean_amount"] == 300
    assert buckets["2"]["transactions"] == 2
    assert buckets["2"]["mean_amount"] == 150
    assert buckets["2"]["channel_counts"] == {"IMPS": 1, "UPI": 1}


def test_empty_cohort_is_supported():
    result = summarize_account_behaviour([])

    assert result["transactions"] == 0
    assert result["sender_transactions_per_active_account"]["mean"] is None
    assert result["sender_receiver_pairs"]["repeated_pair_share"] is None


def test_rejects_self_transfer_and_non_finite_amount():
    import pytest

    with pytest.raises(ValueError, match="self-transfer"):
        summarize_account_behaviour([_row("A", "A")])
    with pytest.raises(ValueError, match="finite"):
        summarize_account_behaviour([_row("A", "B", float("nan"))])


def test_comparison_keeps_reference_and_candidate_separate():
    reference = [_row("A", "B"), _row("C", "D")]
    candidate = [_row("A", "B"), _row("A", "C")]

    result = compare_account_behaviour(reference, candidate)

    assert result["reference"]["sender_transactions_per_active_account"]["mean"] == 1
    assert result["candidate"]["sender_transactions_per_active_account"]["mean"] == 2
    assert "threshold" in result["interpretation"]
