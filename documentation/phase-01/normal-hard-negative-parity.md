# Normal Hard-Negative Generator Parity

## Purpose

Sentinel injects legitimate three-edge fan-in/fan-out motifs into normal synthetic traffic. These are hard negatives: they resemble selected AML network patterns but are intentionally labelled as normal. They help evaluate whether detection logic distinguishes suspicious activity from legitimate lookalikes.

## Selection contract

Both offline and live generators must construct each motif from four distinct accounts:

- One hub account.
- Three distinct counterpart accounts.
- No self-transfers.
- Three edges, one per consecutive motif slot.
- Direction alternates between fan-in and fan-out by 20-transaction block.

For fan-in, the three counterpart accounts send to the hub. For fan-out, the hub sends to the three counterpart accounts.

The offline generator now samples four distinct account IDs without replacement and reuses the three selected counterpart IDs for the motif. This matches the live engine's existing `random.sample(accounts, 4)` policy. Previously, offline generation sampled each counterpart independently with replacement, so a counterpart could repeat within one motif; live generation did not permit that. The hard-negative motif is emitted only when at least four accounts are available. With a smaller valid registry (two or three accounts), normal events use the ordinary two-distinct-account path instead of failing.

## Scope and compatibility

This correction changes only normal hard-negative counterpart selection in offline synthetic generation. It does not change:

- Fraud scenario generation or Fraud V2/V3 model artifacts.
- AML V3 rules, thresholds, or typology construction.
- The three-edge motif frequency or fan-in/fan-out alternation.
- Live transaction persistence or Kafka event contracts.

## Validation

The backend test suite includes a regression test for the offline fan-out motif requiring three distinct receivers. The existing fan-in test verifies the single shared receiver pattern. Run:

```powershell
cd backend
python -m pytest tests/test_transaction_generator.py -q
python -m pytest -q
```

After tests pass, rerun the five-seed offline/live parity comparison. Compare results descriptively; five offline seeds against one live run do not establish production-level parity or live-run variability.

## Interpretation limitation

This is a confirmed source-level mismatch and a targeted consistency fix. It is a plausible contributor to the earlier receiver-concentration difference, but its quantitative effect is not established until the parity reports are regenerated. Do not claim that this correction alone proves offline/live behavioural parity.
