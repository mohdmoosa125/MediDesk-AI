from sqlalchemy import create_engine

from app.db.session import get_engine
from tests.conftest import UNREACHABLE_DATABASE_URL


def test_liveness_reports_ok_without_sensitive_details(client):
    response = client.get("/api/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "MediDesk AI",
        "version": "0.1.0",
        "demo_mode": True,
    }


def test_responses_carry_request_id_and_security_headers(client):
    response = client.get("/api/v1/health")

    assert len(response.headers["X-Request-ID"]) >= 8
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Cache-Control"] == "no-store"


def test_unsafe_incoming_request_id_is_replaced(client):
    response = client.get("/api/v1/health", headers={"X-Request-ID": "<script>bad</script>"})

    assert "<" not in response.headers["X-Request-ID"]


def test_readiness_ok_when_database_answers(app, client):
    app.dependency_overrides[get_engine] = lambda: create_engine("sqlite://")

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "checks": {"database": "ok"}}


def test_readiness_503_without_leaking_connection_details(app, client):
    unreachable = create_engine(UNREACHABLE_DATABASE_URL, connect_args={"connect_timeout": 1})
    app.dependency_overrides[get_engine] = lambda: unreachable

    response = client.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "checks": {"database": "unavailable"}}
    assert "nobody" not in response.text and "127.0.0.1" not in response.text


def test_status_requires_sign_in_and_public_checks_stay_public(client):
    response = client.get("/api/v1/health/status")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "not_authenticated"
    assert client.get("/api/v1/health").status_code == 200
