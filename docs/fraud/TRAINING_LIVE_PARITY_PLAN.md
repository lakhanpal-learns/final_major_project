# Sentinel Fraud + AML Generator / Live Parity Plan

**Status:** Approved implementation plan; measurement-first parity work in progress  
**Branch:** `feature/fraud-v3-live-parity`  
**Scope:** Shared synthetic banking event generation, offline/live parity, fraud feature parity, and AML V3 rule validation.

## 1. Problem statement

Sentinel currently has separate offline and live transaction-generation paths. They do not create equivalent event distributions:

- Offline generation includes six fraud behaviour families, five AML typologies, and legitimate fan-in/fan-out lookalikes.
- Live generation currently injects only a narrow fraud pattern schedule and one four-edge FAN_IN AML motif.
- Live and offline event-time density and timestamp semantics differ.
- The latest controlled live sample generated 1,686 transactions in 359.45 seconds: approximately 4.69 TPS against a configured 10 TPS. The run ended by its six-minute timeout without an engine exception.
- In that sample, only two live fraud-labelled transactions were injected; no live AML-labelled transactions were injected. The first AML slot was not reached.

These are measured simulator observations, not estimates of real-bank behaviour.

## 2. Correct system boundary

Fraud and AML consume the same canonical completed-transaction ledger but make decisions independently:

- **Fraud:** supervised ML scoring. The model receives inference-safe transaction features. Backend policy applies the decision threshold.
- **AML:** deterministic rule engine. AML V3 is not trained as an ML model. It evaluates ordered ledger history and produces typology findings.
- **Shared source:** one synthetic event stream, account registry, transaction identity, amount, channel, status, and event-time contract.
- **Ground truth:** fraud/AML labels and scenario metadata are retained only for offline evaluation and controlled testing. They must not be included in Kafka inference payloads, fraud model features, or AML rule decisions.

Do not describe AML as model training. Its parity work is scenario generation, event-history consistency, and rule validation.

## 3. Frozen components

The following must remain unchanged during generator parity work:

- AML V3 rule logic and thresholds in `backend/app/services/aml_rules.py`.
- Fraud V2 model artifact and its recorded metrics.
- Existing backend-controlled fraud decision threshold unless a separately evaluated model release explicitly changes it.

New fraud artifacts, if justified after validation, must be separately versioned (for example `fraud_random_forest_v3.joblib` and `fraud_model_metrics_v3.json`). Never overwrite V2 during experimentation.

## 4. Target generation contract

Create one small, deterministic scenario-generation contract shared by offline and live paths. Avoid a large framework or duplicated scenario logic.

The contract must define:

1. Canonical account profiles and allowed channels.
2. Normal transaction behaviour and amount sampling.
3. Legitimate hard-negative motifs, including three-edge fan-in/fan-out patterns that should remain below AML's four-counterparty trigger.
4. Six fraud scenario families:
   - HIGH_VALUE_BEHAVIORAL_DEVIATION
   - RAPID_REPEATED_TRANSFERS
   - UNUSUAL_TIME_CHANNEL_ACTIVITY
   - MULTI_RECIPIENT_BURST
   - LOW_VALUE_HIGH_VELOCITY
   - REPEATED_BENEFICIARY_BURST
5. Five AML scenario families:
   - STRUCTURING
   - FAN_IN
   - FAN_OUT
   - LAYERING
   - CIRCULAR_TRANSFER
6. Deterministic event ordering and timestamps, including strict prior-event semantics for rolling windows and AML path evaluation.
7. Explicit separation between event specification and persistence. Live persistence must still enforce valid balances, completed status, canonical ledger writes, and outbox publication.

The generator must not force suspicious findings by weakening rules or selecting thresholds to hit an alert-rate target.

## 5. Scenario frequency policy

Use the current live schedule as a provisional simulator reference, not a claim about real-world prevalence:

- Fraud: two injected events per 2,000 successful generated transactions (0.1%).
- AML: four-edge scenario group per 3,000 successful generated transactions (approximately 0.133% of events).

Rotate AML scenario groups across all five typologies rather than emitting FAN_IN only. Keep the four-edge group structure only where it satisfies the relevant rule's evidence requirements. Validate each motif against AML V3 before treating it as covered.

Offline supervised fraud training may be scenario-enriched to provide enough positive examples. Its validation/test cohort must be independent and generated under the intended live operating conditions; report the actual class prevalence. AML is rule-based, so use dedicated typology test fixtures for coverage and a separate low-prevalence mixed-stream evaluation for operational false-positive measurement.

Do not force training prevalence to equal live injection frequency. Do not present scenario-enriched metrics as operational metrics.

## 6. Event-time and throughput policy

Offline and live generation must share explicit event-time semantics. Before implementation, inspect persistence and feature-window assumptions and select a documented approach.

Requirements:
- Events in a multi-edge motif must be ordered and fall inside the AML rule windows.
- Equal timestamps must not cause same-time events to become prior evidence.
- Rolling feature windows must use the same boundary inclusivity and completed-transaction rules offline and live.
- If simulated logical event time is used, label it as synthetic event time; do not describe it as wall-clock arrival time.
- Measure achieved TPS independently from configured TPS. Fix the live worker's scheduling/commit overhead only if the measured bottleneck is confirmed; do not silently claim 10 TPS.

## 7. Implementation sequence

1. Inspect both generators, persistence, feature construction, AML consumer/rules, and existing tests.
2. Record the concrete differences and preserve current public interfaces where practical.
3. Extract shared deterministic scenario/event-specification helpers used by offline and live generation.
4. Add all five AML typologies to live generation while keeping AML V3 rules frozen.
5. Add matching legitimate hard-negative motifs to live normal traffic.
6. Align event-time ordering and rolling-window semantics across offline/live paths.
7. Preserve six fraud families and validate each live/offline scenario definition.
8. Add tests for all 6 fraud families, all 5 AML typologies, hard negatives, event ordering, balance constraints, label isolation, and feature parity.
9. Run the AML V3 engine against generated AML and hard-negative streams; verify expected typology findings and absence of unintended findings.
10. Measure offline/live feature distributions and generator scenario frequencies. Explain any remaining differences.
11. Fix throughput separately based on profiling/measurement.
12. Only after parity evidence, generate a fresh fraud training cohort, train a separately versioned candidate, and evaluate it on independent chronological validation/test cohorts.
13. Keep V2 available for rollback. Do not reset the user's local database until code and tests pass and the user approves the reset.

## 8. Acceptance criteria

| Area | Evidence required |
|---|---|
| Fraud scenario coverage | All six scenario families generated and covered by tests |
| AML scenario coverage | All five AML typologies generated and detected by the unchanged AML V3 engine |
| Normal hard negatives | Legitimate lookalikes generated without unintended AML findings |
| Shared generation | Offline/live paths use the same scenario contract, not copied parallel logic |
| Feature parity | Offline/live features match for controlled histories, including window boundaries and same-time events |
| Event-time correctness | Motif order and rule/feature windows are deterministic and documented |
| Label isolation | Labels and scenario metadata absent from inference events/features and AML decisions |
| Regression | Full backend suite passes |
| Operational measurements | Achieved TPS, scenario counts, alert counts, and false-positive counts are reported with sample size and time range |
| Model release safety | V2 artifacts untouched; V3 candidate evaluated on independent test data before any switch |

## 9. What this plan does not prove

Passing synthetic tests proves only that the implementation behaves as specified on the tested synthetic cases. It does not establish real-bank fraud prevalence, real-world model accuracy, fairness, regulatory compliance, or production readiness. Generator parity reduces one source of train/serve mismatch; it does not guarantee model quality.

## 10. Working rule

Implement first, test second, measure third, retrain last. No unnecessary database resets or repeated manual SQL diagnostics before the code and automated tests are ready.

## 11. Implementation progress

The first implementation slice is committed on `feature/fraud-v3-live-parity`:

- Added `_build_aml_edges()` in `transaction_generator.py`; offline generation and live generation now use the same AML topology/amount builder.
- Live AML injection rotates through STRUCTURING, FAN_IN, FAN_OUT, LAYERING, and CIRCULAR_TRANSFER, with a four-edge group per 3,000 successful transactions.
- Live normal traffic now emits three-edge fan-in/fan-out hard-negative motifs every 20 successful transactions.
- Live event timestamps are forced to increase strictly within one engine process, so a generated multi-edge motif cannot be reordered by equal timestamps.
- Added tests for all five live AML motifs, the shared motif builder against the unchanged AML V3 evaluator, and three-edge fan-in/fan-out lookalikes remaining below the four-counterparty AML fan trigger.
- AML offline groups now require enough edges to satisfy V3 evidence; undersized counts are rejected rather than silently producing undetectable AML motifs.

**Not yet verified:** These commits have not been executed in the user's local environment. Run the focused test suite before treating this slice as passing.

**Still open:** Full fraud scenario-spec sharing; offline/live event-time density parity; end-to-end Kafka consumer validation on a generated live stream; achieved-TPS profiling/fix; full regression suite; and only then fraud V3 retraining/evaluation.

### 11.1 Fraud scenario sharing progress

- Added shared `_build_fraud_recipients()` for beneficiary reuse versus multi-recipient selection.
- Added shared `_fraud_transfer_values()` for scenario-specific amount and channel sampling.
- Offline fraud generation and the live engine now call these same helpers for all six named fraud families.
- Existing live schedule remains two fraud-labelled events per 2,000 successful events; offline group sizes remain scenario-enriched and may be larger. Therefore this is shared scenario semantics, not yet identical group-size or temporal-distribution parity.
- The next parity slice must address event-time density and group-size alignment without misrepresenting synthetic event time as real arrival time.

**Verification status:** The focused suite passed (45 tests), and the full backend regression passed after the shared fraud-helper change: 177 passed, 0 failed, 1 Starlette/httpx deprecation warning (19.30 seconds), as reported from the local environment on 2026-12-01.

**Next decision — event-time contract:** Offline normal events are spread across a 30-day synthetic period and offline fraud edges are generally spaced minutes apart. Live events use wall-clock timestamps and arrive at the configured generation cadence, subject to database commit overhead. The timestamp semantics and rolling-history density are therefore not yet equivalent. Do not accelerate or rewrite live timestamps until the project explicitly chooses whether live simulation represents wall-clock arrival time or accelerated logical event time, and tests verify the effects on consumers, recent-activity queries, and feature windows.


### 11.2 Feature-distribution measurement foundation

- Added `backend/app/services/fraud_parity.py` to compare numeric feature summaries (mean, standard deviation, quantiles, zero rate) and categorical distributions between a reference live cohort and a candidate offline cohort.
- Categorical comparison reports total variation distance; numeric comparison reports absolute and relative deltas.
- The utility deliberately does not impose pass/fail tolerances. A single six-minute live sample is insufficient to establish stable thresholds for all windows, especially 1h, 24h, and 30d features.
- Added unit tests for quantiles, zero rates, numeric deltas, categorical distance, empty cohorts, and non-finite values.
- **Next:** collect multiple representative live windows, export inference-safe feature rows from those windows, and compare against an offline cohort. Only then choose a sessionization strategy and tolerances. Session-based generation is a candidate, not an assumed solution.
- Keep scenario-enriched training separate from the low-prevalence operational validation/test cohort. Enrichment must not be described as live-prevalence parity.


### 11.3 Event-time-aligned diagnostic cohort

- Added `align_records_to_event_times()` to assign generated offline records the sorted timestamps observed in a selected live cohort. It rejects count mismatches rather than silently dropping or duplicating events.
- The parity runner now supports `--align-event-times-to-live`. In this mode it also prepends the exact live pre-window ledger history (up to the existing 30-day feature-history boundary) before building candidate features.
- This makes the candidate and reference use the same global event-time schedule and the same pre-window history. It removes the invalid 30-day-versus-six-minute comparison and makes rolling-window context comparable.
- **Important limitation:** generated account pairs, sender activity, values, channels, and fraud/AML scenario composition are still generated independently. Matching global timestamps does not prove per-account behavioural parity or that the live and offline generators are one shared event kernel.
- The mode requires the offline generated row count to equal the number of completed live transactions in the requested window. It intentionally fails on mismatch.
- Run focused tests locally before using the new mode. The GitHub commits have not been executed in the user's local environment.

### 11.4 Per-account behaviour diagnostic

- Added `backend/app/services/fraud_parity_behaviour.py` and integrated its output into `scripts.compare_fraud_parity`.
- The report now compares sender and receiver transaction counts per active account (mean, p50, p90, p95, maximum), sender/receiver concentration (HHI and top 1%/5% activity shares), repeated sender-receiver pairs, and amount/channel distributions conditioned on each sender's total cohort activity (1, 2, 3–4, 5+ transactions).
- These are cohort-window account summaries, not rolling-window features. Inactive registry accounts are excluded from the active-account count.
- The diagnostic is descriptive and introduces no arbitrary pass/fail thresholds. It does not align account identities between offline and live events or prove per-account sequence parity.
- Next action: run focused tests, regenerate the event-time-aligned report, and inspect these account-level summaries before changing generator behaviour.
