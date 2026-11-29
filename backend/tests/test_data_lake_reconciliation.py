from datetime import datetime, timezone
from decimal import Decimal
import pyarrow as pa
import pyarrow.parquet as pq
from app.services.data_lake_reconciliation import run_data_lake_reconciliation
from app.services.data_lake_writer import BRONZE_SCHEMA
from app.services.silver_processor import SILVER_SCHEMA, QUARANTINE_SCHEMA
from app.services.gold_analytics import DAILY_SCHEMA, CHANNEL_SCHEMA, ACCOUNT_SCHEMA

def write(path, rows, schema):
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows, schema=schema), path)

def fixture(tmp_path, daily_total="100.00", bronze_offset=7, silver_offset=7):
    roots = {name: tmp_path/name for name in ("bronze","silver","quarantine","gold")}
    now = datetime(2026,11,29,10,tzinfo=timezone.utc)
    key = {"source_topic":"bank.transactions.v1","source_partition":0,"source_offset":silver_offset}
    event = {"event_id":"event-1","event_type":"bank.transaction.created.v1","event_version":1,
      "occurred_at_utc":now,"transaction_id":"txn-1","sender_account_id":"A1","receiver_account_id":"A2",
      "amount":Decimal("100.00"),"currency":"INR","transaction_type":"TRANSFER","channel":"UPI",
      "status":"COMPLETED","transaction_timestamp_utc":now,**key,"kafka_timestamp_ms":1,"ingested_at_utc":now}
    bkey = {**key,"source_offset":bronze_offset}
    write(roots["bronze"]/"b.parquet",[{**bkey,"kafka_timestamp_ms":1,"ingested_at_utc":now,"raw_value":b"{}"}],BRONZE_SCHEMA)
    write(roots["silver"]/"s.parquet",[event],SILVER_SCHEMA)
    write(roots["quarantine"]/"q.parquet",[],QUARANTINE_SCHEMA)
    amount=Decimal(daily_total)
    write(roots["gold"]/"daily_transactions.parquet",[{"transaction_date_utc":now.date(),"transaction_count":1,
      "total_amount":amount,"average_amount":amount.quantize(Decimal("0.000001")),"minimum_amount":amount,
      "maximum_amount":amount,"currency":"INR"}],DAILY_SCHEMA)
    write(roots["gold"]/"channel_transactions.parquet",[{"transaction_date_utc":now.date(),"channel":"UPI",
      "currency":"INR","transaction_count":1,"total_amount":Decimal("100.00"),
      "average_amount":Decimal("100.000000")}],CHANNEL_SCHEMA)
    write(roots["gold"]/"account_activity.parquet",[
      {"account_id":"A1","direction":"OUTGOING","transaction_count":1,"total_amount":Decimal("100.00"),
       "average_amount":Decimal("100.000000"),"currency":"INR"},
      {"account_id":"A2","direction":"INCOMING","transaction_count":1,"total_amount":Decimal("100.00"),
       "average_amount":Decimal("100.000000"),"currency":"INR"}],ACCOUNT_SCHEMA)
    return roots

def run(roots, report=None):
    return run_data_lake_reconciliation(roots["bronze"],roots["silver"],roots["quarantine"],roots["gold"],report)

def test_consistent_layers_pass_and_report_is_written(tmp_path):
    roots=fixture(tmp_path)
    report=run(roots,tmp_path/"report.json")
    assert report["status"]=="PASS"
    assert all(check["passed"] for check in report["checks"])
    assert (tmp_path/"report.json").exists()

def test_missing_source_coordinate_fails_coverage(tmp_path):
    roots=fixture(tmp_path,bronze_offset=8,silver_offset=7)
    report=run(roots)
    check=next(c for c in report["checks"] if c["name"]=="bronze_coverage_in_silver_or_quarantine")
    assert report["status"]=="FAIL" and check["details"]["missing"]==1

def test_gold_amount_mismatch_fails_reconciliation(tmp_path):
    roots=fixture(tmp_path,daily_total="99.00")
    report=run(roots)
    check=next(c for c in report["checks"] if c["name"]=="gold_daily_matches_completed_silver")
    assert report["status"]=="FAIL" and not check["passed"]
