"""Standalone process entry point for the independent Bronze data-lake consumer."""
import logging
import signal
import threading

from app.services.data_lake_consumer import (
    create_data_lake_kafka_consumer,
    data_lake_consumer_settings,
    run_data_lake_consumer,
)
from app.services.data_lake_writer import BronzeParquetWriter

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("sentinel.data_lake_consumer")


def main() -> None:
    settings = data_lake_consumer_settings()
    consumer = create_data_lake_kafka_consumer(
        topic=settings["topic"],
        group_id=settings["group_id"],
        max_poll_records=settings["max_poll_records"],
    )
    writer = BronzeParquetWriter(settings["root_dir"])
    stop_event = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop_event.set())
    signal.signal(signal.SIGTERM, lambda *_: stop_event.set())
    try:
        logger.info(
            "Data-lake consumer started: topic=%s group_id=%s root=%s",
            settings["topic"], settings["group_id"], writer.root_dir,
        )
        run_data_lake_consumer(
            consumer,
            writer,
            stop_event=stop_event,
            poll_timeout_ms=settings["poll_timeout_ms"],
            max_poll_records=settings["max_poll_records"],
            on_result=lambda result: logger.info("Bronze batch: %s", result),
        )
    finally:
        consumer.close()
        logger.info("Data-lake consumer stopped")


if __name__ == "__main__":
    main()
