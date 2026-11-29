from fastapi.testclient import TestClient

from app import main


client = TestClient(main.app)


def _set_lake_paths(monkeypatch, tmp_path):
    paths = {
        "bronze": tmp_path / "bronze",
        "silver": tmp_path / "silver",
        "quarantine": tmp_path / "quarantine",
        "gold": tmp_path / "gold",
    }
    for name, path in paths.items():
        monkeypatch.setenv(f"SENTINEL_{name.upper()}_DIR", str(path))
    return paths


def test_data_lake_status_endpoint_uses_configured_paths(monkeypatch, tmp_path):
    paths = _set_lake_paths(monkeypatch, tmp_path)
    captured = {}

    def fake_inspect(bronze, silver, quarantine, gold):
        captured["paths"] = (bronze, silver, quarantine, gold)
        return {"status": "HEALTHY", "checks": []}

    monkeypatch.setattr(main, "inspect_data_lake", fake_inspect)

    response = client.get("/data-lake/status")

    assert response.status_code == 200
    assert response.json() == {"status": "HEALTHY", "checks": []}
    assert captured["paths"] == tuple(paths[name] for name in (
        "bronze", "silver", "quarantine", "gold"
    ))


def test_data_lake_quality_endpoint_returns_live_reconciliation(monkeypatch, tmp_path):
    paths = _set_lake_paths(monkeypatch, tmp_path)
    captured = {}

    def fake_reconciliation(bronze, silver, quarantine, gold):
        captured["paths"] = (bronze, silver, quarantine, gold)
        return {"status": "PASS", "summary": {"silver_rows": 12}, "checks": []}

    monkeypatch.setattr(main, "run_data_lake_reconciliation", fake_reconciliation)

    response = client.get("/data-lake/quality")

    assert response.status_code == 200
    assert response.json()["status"] == "PASS"
    assert response.json()["summary"]["silver_rows"] == 12
    assert captured["paths"] == tuple(paths[name] for name in (
        "bronze", "silver", "quarantine", "gold"
    ))


def test_data_lake_status_maps_inspection_errors_to_service_unavailable(monkeypatch):
    def fail_inspection(*args):
        raise OSError("disk unavailable")

    monkeypatch.setattr(main, "inspect_data_lake", fail_inspection)

    response = client.get("/data-lake/status")

    assert response.status_code == 503
    assert "Unable to inspect data lake" in response.json()["detail"]


def test_recovery_policy_is_visible_but_not_executable_over_api():
    response = client.get("/data-lake/recovery-policy")

    assert response.status_code == 200
    payload = response.json()
    assert payload["execution_via_api"] is False
    assert payload["policy"]["automatic_file_deletion"] is False
    assert payload["policy"]["incomplete_silver_quarantine_pairs"] == "FAIL_CLOSED"
    assert payload["recovery_command"] == "python -m app.recover_data_lake"
