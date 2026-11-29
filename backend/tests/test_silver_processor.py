import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
import pyarrow as pa
import pyarrow.parquet as pq
from app.services.data_lake_writer import BRONZE_SCHEMA
from app.services.silver_processor import process_bronze_directory, process_bronze_file

def event(txn="txn-1"):
    return {"event_id":str(uuid4()),"event_type":"bank.transaction.created.v1","event_version":1,
      "occurred_at":"2026-11-29T05:30:00+00:00","transaction":{"transaction_id":txn,
      "sender_account_id":"ACC0001","receiver_account_id":"ACC0002","amount":"1250.50","currency":"inr",
      "transaction_type":"TRANSFER","channel":"UPI","status":"COMPLETED","timestamp":"2026-11-29T05:29:00+00:00"}}

def bronze_row(offset, value):
    return {"source_topic":"bank.transactions.v1","source_partition":0,"source_offset":offset,
      "kafka_timestamp_ms":1795930140000,"ingested_at_utc":datetime.now(timezone.utc),
      "raw_value":value if isinstance(value,bytes) else json.dumps(value).encode()}

def write_bronze(path:Path, rows):
    path.parent.mkdir(parents=True,exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows,schema=BRONZE_SCHEMA),path)

def test_valid_event_is_normalized_and_source_coordinates_preserved(tmp_path):
    path=tmp_path/"bronze/topic=bank.transactions.v1/partition=0/ingest_date=2026-11-29/batch-0-0.parquet"
    write_bronze(path,[bronze_row(0,event())])
    result=process_bronze_file(path,silver_root=tmp_path/"silver",quarantine_root=tmp_path/"quarantine")
    out=next((tmp_path/"silver").rglob("*.parquet"))
    row=pq.read_table(out).to_pylist()[0]
    assert result["silver_rows"]==1 and result["quarantined_rows"]==0
    assert row["amount"].to_eng_string()=="1250.50" and row["currency"]=="INR"
    assert row["source_offset"]==0 and row["transaction_id"]=="txn-1"

def test_invalid_event_is_quarantined_with_original_bytes(tmp_path):
    path=tmp_path/"bronze/topic=bank.transactions.v1/partition=0/ingest_date=2026-11-29/batch-0-0.parquet"
    raw=b'{"bad":"payload"}'
    write_bronze(path,[bronze_row(0,raw)])
    result=process_bronze_file(path,silver_root=tmp_path/"silver",quarantine_root=tmp_path/"quarantine")
    row=pq.read_table(next((tmp_path/"quarantine").rglob("*.parquet"))).to_pylist()[0]
    assert result["quarantined_rows"]==1 and row["raw_value"]==raw
    assert "ValidationError" in row["error"]

def test_duplicate_source_coordinate_is_deduplicated_across_files(tmp_path):
    base=tmp_path/"bronze/topic=bank.transactions.v1/partition=0/ingest_date=2026-11-29"
    write_bronze(base/"batch-0-0.parquet",[bronze_row(0,event())])
    write_bronze(base/"batch-0-1.parquet",[bronze_row(0,event("duplicate-txn"))])
    result=process_bronze_directory(tmp_path/"bronze",silver_root=tmp_path/"silver",quarantine_root=tmp_path/"quarantine")
    assert result["silver_rows"]==1 and result["duplicates"]==1

def test_completed_bronze_file_is_skipped_on_rerun(tmp_path):
    path=tmp_path/"bronze/topic=bank.transactions.v1/partition=0/ingest_date=2026-11-29/batch-0-0.parquet"
    write_bronze(path,[bronze_row(0,event())])
    args={"silver_root":tmp_path/"silver","quarantine_root":tmp_path/"quarantine"}
    first=process_bronze_directory(tmp_path/"bronze",**args)
    second=process_bronze_directory(tmp_path/"bronze",**args)
    assert first["silver_rows"]==1 and second["files_skipped"]==1
