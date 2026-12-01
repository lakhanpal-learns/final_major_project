# Sentinel Backend

Initial FastAPI service scaffold for Sentinel. Sentinel is a downstream banking intelligence application; this API does not authorize or execute payments.

## Requirements

- Python 3.11 or newer

## Run locally (PowerShell)

    cd backend
    py -3.11 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install -r requirements-dev.txt
    uvicorn app.main:app --reload

Open http://127.0.0.1:8000/health for the process health endpoint and http://127.0.0.1:8000/docs for interactive API documentation.

## Run tests

    python -m pytest

The current health endpoint confirms that the API process responds. Database, Kafka, and model dependency checks will be added when those components are implemented.
## Run the outbox publisher (PowerShell)

Run this in a separate terminal while PostgreSQL and Kafka are healthy:

    cd backend
    python -m pip install -r requirements-dev.txt
    $env:KAFKA_BOOTSTRAP_SERVERS = "localhost:29092"
    $env:KAFKA_TRANSACTION_TOPIC = "bank.transactions.v1"
    python -m app.publish_outbox

The publisher reads pending rows from PostgreSQL and waits for Kafka acknowledgements before marking them published. Stop it with Ctrl+C. Its initial implementation is at-least-once: duplicate Kafka records are possible after a crash between broker acknowledgement and the PostgreSQL commit. Do not treat the publisher as verified until the project test suite and a real PostgreSQL-to-Kafka integration check pass.

## Run the fraud event consumer (PowerShell)

Run this in another terminal while PostgreSQL and Kafka are healthy. The consumer uses its own Kafka group and does not compete with the AML or dashboard consumers that will be added separately.

    cd backend
    python -m pip install -r requirements-dev.txt
    $env:KAFKA_BOOTSTRAP_SERVERS = "localhost:29092"
    $env:KAFKA_TRANSACTION_TOPIC = "bank.transactions.v1"
    $env:KAFKA_FRAUD_CONSUMER_GROUP_ID = "fraud-detector-v1"
    python -m app.consume_fraud

The first run uses `auto_offset_reset=earliest` for this new consumer group, so it will read existing retained events. It validates the v1 event contract and stores valid events in `fraud_event_inbox`. Invalid messages are durably quarantined in `fraud_event_rejections`. Kafka offsets are manually committed only after the corresponding database write completes.

This task implements durable event ingestion only. It does not perform fraud model inference, create fraud predictions, or generate fraud alerts. Stop the consumer with Ctrl+C.


## Prepare the offline fraud dataset (Task 11)

Generate the offline synthetic cohort first if it does not exist. PostgreSQL is not required for the default path. From the repository root:

    cd backend
    python -m app.generate_synthetic_data
    python -m app.prepare_fraud_dataset

This creates `data/processed/fraud/fraud_dataset.csv` and `fraud_dataset_metadata.json` under the backend directory. The default source is the offline CSV export under `data/raw/synthetic/`. The loader validates its metadata, row count, account references and transaction IDs. Use `--source postgres` only when you explicitly want the legacy PostgreSQL seed cohort. The CSV contains leakage-controlled features, the `is_fraud` target, and a chronological train/validation/test partition. The JSON file records class counts and any split warnings.

This command prepares data only. It does not train a model or run inference. See `documentation/phase-01/task-11-fraud-feature-engineering.md` for the feature definitions, cohort rule and limitations.


## Generate a larger offline synthetic cohort (Generator upgrade)

This command does not modify the operational PostgreSQL database or Kafka:

    cd backend
    python -m app.generate_synthetic_data

Default experiment parameters are 1,000 customers, 1,100 accounts, 20,000 normal-only transactions, 1,000 fraud-positive transactions and 1,000 AML-positive transactions. One transaction overlaps by default, so the expected total is 21,999. It writes customer, account and transaction CSV files plus a metadata JSON report under `data/raw/synthetic/`.

Override counts and seeds with `SENTINEL_CUSTOMER_COUNT`, `SENTINEL_NORMAL_COUNT`, `SENTINEL_FRAUD_COUNT`, `SENTINEL_AML_COUNT`, `SENTINEL_REGISTRY_SEED` and `SENTINEL_TRANSACTION_SEED`. Set `SENTINEL_SYNTHETIC_OUTPUT_DIR` to change the output directory. See `documentation/phase-01/synthetic-dataset-generator-upgrade.md`.

The expanded generator includes six fraud scenario families and variable-sized AML network groups. This remains synthetic rule-based data; it does not prove real-world model accuracy. Task 11 now reads this export by default, so the generated cohort is the input to feature preparation.

## Train the fraud Random Forest baseline (Task 12)

After preparing the Task 11 dataset, run from this directory:

    cd backend
    python -m pip install -r requirements-dev.txt
    python -m app.train_fraud_model

The trainer uses the existing chronological partitions without shuffling: it fits on train, selects a decision threshold using validation F1 (ties prefer higher precision), then evaluates the frozen threshold on test. It one-hot encodes categorical features and passes numeric features through to a Random Forest. The default output is `models/fraud/fraud_random_forest.joblib` and `models/fraud/fraud_model_metrics.json`.

The report includes precision, recall, F1, average precision (PR-AUC), ROC-AUC and confusion matrix. The model and metrics are generated local artifacts and are not committed. This is a synthetic-data baseline only; its metrics do not establish real-bank performance or production readiness. See `documentation/phase-01/task-12-fraud-random-forest-training.md`.


## Normal hard-negative generator parity

Offline and live normal hard-negative motifs use one hub and three distinct counterpart accounts. The offline generator samples the four accounts without replacement, matching the live engine. The three-edge cadence and alternating fan-in/fan-out direction are unchanged. This correction does not modify fraud generation or AML V3 rules.

See [Normal Hard-Negative Generator Parity](../documentation/phase-01/normal-hard-negative-parity.md) for the design rationale, scope, validation commands and interpretation limits.
