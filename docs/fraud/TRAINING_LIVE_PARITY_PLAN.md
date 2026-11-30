# Fraud Model Training–Live Data Parity Plan

**Status:** Investigation findings recorded; implementation not started  
**Scope:** Fraud model training and live inference only  
**Out of scope:** AML V3 rules and model; keep AML V3 frozen.

## 1. Observed problem

During the clean-reset live simulation test, 329 transactions were generated and 329 fraud predictions were persisted. The generator status reported zero injected fraud transactions and zero AML transactions.

A read-only comparison of transaction labels and fraud predictions reported:

- Transactions: 329
- Ground-truth normal: 329
- Ground-truth fraud: 0
- Predictions: 329
- Predicted fraud: 47
- False positives in this run: 47 / 329 = 14.29%

This is a result from one synthetic run, not a production false-positive estimate.

## 2. Measured training/live distribution differences

The inspected training cohort was generated with 1,000 customers / 1,100 accounts and 20,000 normal transactions across approximately 30 days. The live reset registry used 100 customers / 110 accounts.

Timestamp diagnostics supplied during the investigation:

| Measurement | Offline training cohort | Live test |
|---|---:|---:|
| Transactions | 21,999 | 329 |
| Time span | 29 days, 23:52:46 | 67.724 seconds |
| Median inter-event gap | ~60 seconds | ~0.1888 seconds |
| Aggregate event rate | ~0.00849 tx/sec | ~4.858 tx/sec |

The live aggregate event rate in this sample was approximately 572 times the offline cohort's aggregate rate. These are whole-cohort measurements; they do not prove events are evenly distributed across accounts.

Feature distribution diagnostics also showed higher recent activity in the live normal cohort:

| Feature | Training normal mean | Live normal mean |
|---|---:|---:|
| sender_txn_count_5m | 0.110 | 1.632 |
| sender_txn_count_15m | 0.120 | 1.632 |
| sender_txn_count_1h | 0.161 | 1.632 |
| sender_txn_count_24h | 0.756 | 1.632 |
| sender_amount_sum_24h | ₹40,339 | ₹79,813 |
| sender_unique_recipients_24h | 0.753 | 1.587 |
| receiver_txn_count_24h | 0.739 | 1.511 |

These differences are evidence of a train/serve distribution mismatch candidate. They do not establish which features caused each false positive.

## 3. Existing model facts

The current V2 Random Forest uses 20 inference features and a selected threshold of approximately 0.418549. Its reported test metrics came from a separate synthetic test split. Those metrics do not guarantee performance on the live simulator's event distribution.

The offline dataset builder and online inference feature builder are separate implementations. Their calculations must be checked for parity rather than assumed equivalent.

## 4. Agreed engineering objective

Build training and evaluation data whose normal and suspicious transaction behaviour reflects the same configured synthetic bank and live simulation conditions. Avoid training on one event-density/account-population regime and evaluating live under a materially different regime.

The target architecture is a shared, tested contract for:
- bank/customer/account configuration;
- transaction and scenario generation;
- event timestamps and event ordering;
- feature names, types, windows, and prior-event semantics;
- label handling (labels and scenario metadata must never enter model inputs).

Training/export mode may retain ground-truth labels for supervised learning. Live inference must not expose those labels to the feature builder or model.

## 5. Implementation plan

1. Inspect the offline generator, live generator, offline feature builder, online feature builder, and model-loading configuration.
2. Document the current differences before changing code.
3. Create shared reusable generation/feature logic where practical, avoiding two independently drifting implementations.
4. Add parity tests that feed the same ordered event history into offline and online feature construction and compare all 20 feature values.
5. Generate a new training cohort using the same account population, normal transaction behaviour, event-time density, and scenario definitions as the live simulator.
6. Include diverse labelled fraud scenarios and difficult normal examples. Keep labels, scenario names, transaction identifiers, and AML metadata out of model features.
7. Use separate chronological train, validation, and test partitions. Evaluate on an independent cohort generated under the intended live operating conditions.
8. Report precision, recall, F1, PR-AUC, ROC-AUC, false-positive rate, confusion matrix, and alert volume at candidate thresholds. Assess probability calibration before describing model scores as calibrated probabilities.
9. Keep V2 artifacts intact. Save any replacement as a separately versioned model and metrics file; switch only after measured evaluation and end-to-end verification.
10. Keep the decision threshold backend-controlled and recorded with each prediction. Do not choose a numeric threshold or promise an alert rate without validation evidence.

## 6. Acceptance criteria

- Offline and online feature builders produce matching values for the same event history, including boundary timestamps and simultaneous events.
- No target label or scenario metadata is used as a model input.
- Training, validation, and test sets are isolated with documented generation parameters and seeds.
- Evaluation reflects the intended live account population and event-time density.
- Threshold selection is based on measured validation trade-offs; final metrics are reported on an untouched test cohort.
- Existing V2 model and metrics remain available for rollback.
- AML V3 remains unchanged.

## 7. Important limitations

Synthetic data can test software behaviour and controlled scenarios, but cannot establish real-bank fraud prevalence, real-world accuracy, or generalisation to actual banking customers. Matching the simulator reduces one source of mismatch; it does not prove the model is correct.

## 8. Next session starting point

Start with source inspection and a written comparison of the two generators and two feature builders. Do not retrain or overwrite V2 until feature parity and the new evaluation design are verified.
