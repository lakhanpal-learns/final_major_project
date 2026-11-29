from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_local_frontend_origin_is_allowed():
    response = client.options(
        "/data-lake/status",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_unlisted_origin_is_not_allowed():
    response = client.options(
        "/data-lake/status",
        headers={
            "Origin": "https://untrusted.example",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert "access-control-allow-origin" not in response.headers


def test_local_frontend_can_preflight_investigation_writes():
    for method in ("POST", "PATCH"):
        response = client.options(
            "/fraud/investigations",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": method,
                "Access-Control-Request-Headers": "content-type",
            },
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == "http://localhost:3000"
        assert method in response.headers["access-control-allow-methods"]
