"""Demo quick access: one-click demo sign-in and a synthetic kiosk visit (demo mode only)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import AuditEvent, Encounter, Patient
from app.services.clock import utcnow
from tests.conftest import make_settings
from tests.factories import make_facility
from tests.intake_helpers import make_notice, make_questionnaire

API = "/api/v1"


def _client(db_app, db_engine, **overrides):
    from sqlalchemy.orm import sessionmaker

    from app.core.config import get_settings
    from app.db.session import get_db, get_engine
    from app.main import create_app

    values = {"demo_quick_access": True, "demo_quick_access_loopback_only": False}
    values.update(overrides)
    settings = make_settings(
        database_url=db_engine.url.render_as_string(hide_password=False), **values
    )
    application = create_app(settings)
    factory = sessionmaker(bind=db_engine, expire_on_commit=False)

    def override_db():
        with factory() as session:
            yield session

    application.dependency_overrides[get_db] = override_db
    application.dependency_overrides[get_engine] = lambda: db_engine
    application.dependency_overrides[get_settings] = lambda: settings
    client = TestClient(
        application, raise_server_exceptions=False, headers={"X-Requested-With": "medidesk"}
    )
    client.__enter__()
    return client


@pytest.fixture
def demo(db):
    facility = make_facility(db)
    facility.clinic.name = f"Demo test {uuid.uuid4().hex[:8]}"
    make_questionnaire(db, facility)
    make_notice(db, facility)
    db.commit()
    return facility


@pytest.fixture
def demo_client(db_app, db_engine, demo):
    client = _client(db_app, db_engine, demo_clinic_name=demo.clinic.name)
    yield client
    client.__exit__(None, None, None)


def test_accounts_lists_demo_users_only(demo_client, demo, db):
    other = make_facility(db)
    body = demo_client.get(f"{API}/demo/accounts").json()
    names = {item["username"] for item in body["items"]}
    assert demo.staff.username in names and demo.approver.username in names
    assert other.staff.username not in names
    assert body["facility"] == demo.clinic.name
    assert "password" not in str(body).lower()


def test_sign_in_without_password(demo_client, demo, db):
    response = demo_client.post(f"{API}/demo/sign-in", json={"username": demo.clinician.username})
    assert response.status_code == 200, response.text
    assert response.json()["username"] == demo.clinician.username
    assert demo_client.get(f"{API}/auth/me").status_code == 200
    event = db.scalar(
        select(AuditEvent)
        .where(AuditEvent.actor_user_id == demo.clinician.id, AuditEvent.action == "auth.sign_in")
        .order_by(AuditEvent.created_at.desc())
    )
    assert event.details["demo_quick_access"] is True


def test_sign_in_refuses_other_facility_user(demo_client, db):
    other = make_facility(db)
    response = demo_client.post(f"{API}/demo/sign-in", json={"username": other.admin.username})
    assert response.status_code == 404


def test_sign_in_refuses_inactive_and_mfa_users(demo_client, demo, db):
    demo.tech.is_active = False
    demo.admin.mfa_enabled_at = utcnow()
    demo.admin.mfa_secret_encrypted = "synthetic"
    db.commit()
    assert (
        demo_client.post(f"{API}/demo/sign-in", json={"username": demo.tech.username}).status_code
        == 404
    )
    r = demo_client.post(f"{API}/demo/sign-in", json={"username": demo.admin.username})
    assert r.status_code == 409
    listed = {i["username"] for i in demo_client.get(f"{API}/demo/accounts").json()["items"]}
    assert demo.admin.username not in listed and demo.tech.username not in listed


def test_kiosk_visit_creates_startable_visit(demo_client, demo, db):
    response = demo_client.post(f"{API}/demo/kiosk-visit")
    assert response.status_code == 201, response.text
    body = response.json()
    started = demo_client.post(
        f"{API}/intake/start",
        json={"code": body["code"], "birth_year": body["birth_year"], "channel": "kiosk"},
    )
    assert started.status_code == 200, started.text
    encounter = db.scalar(
        select(Encounter)
        .where(Encounter.clinic_id == demo.clinic.id)
        .order_by(Encounter.created_at.desc())
    )
    patient = db.get(Patient, encounter.patient_id)
    assert patient.full_name.startswith("Demo Patient ")
    assert encounter.token_number == body["token_number"]


@pytest.mark.parametrize(
    "overrides",
    [{"demo_mode": False}, {"demo_quick_access": False}, {"demo_clinic_name": "No such clinic"}],
)
def test_everything_404_when_not_enabled(db_app, db_engine, demo, overrides):
    settings = {"demo_clinic_name": demo.clinic.name, **overrides}
    client = _client(db_app, db_engine, **settings)
    try:
        assert client.get(f"{API}/demo/accounts").status_code == 404
        assert (
            client.post(f"{API}/demo/sign-in", json={"username": demo.admin.username}).status_code
            == 404
        )
        assert client.post(f"{API}/demo/kiosk-visit").status_code == 404
    finally:
        client.__exit__(None, None, None)


def test_quick_access_is_off_by_default():
    settings = make_settings()
    assert settings.demo_quick_access is False
    assert settings.demo_quick_access_loopback_only is True


def test_refused_from_another_computer_when_loopback_only(db_app, db_engine, demo):
    # The test client's address is "testclient", i.e. not this computer.
    client = _client(
        db_app, db_engine, demo_clinic_name=demo.clinic.name, demo_quick_access_loopback_only=True
    )
    try:
        assert client.get(f"{API}/demo/accounts").status_code == 404
        assert client.post(f"{API}/demo/kiosk-visit").status_code == 404
    finally:
        client.__exit__(None, None, None)


def test_kiosk_visit_is_rate_limited(demo_client, monkeypatch):
    from app.api.routes import demo as demo_route

    monkeypatch.setattr(demo_route, "KIOSK_VISIT_LIMIT", 2)
    monkeypatch.setattr(demo_route, "_kiosk_visit_times", demo_route.deque())
    assert demo_client.post(f"{API}/demo/kiosk-visit").status_code == 201
    assert demo_client.post(f"{API}/demo/kiosk-visit").status_code == 201
    third = demo_client.post(f"{API}/demo/kiosk-visit")
    assert third.status_code == 429
    assert third.json()["error"]["code"] == "rate_limited"


def test_kiosk_visit_without_questionnaire_is_409(db_app, db_engine, db):
    bare = make_facility(db)
    bare.clinic.name = f"Demo bare {uuid.uuid4().hex[:8]}"
    db.commit()
    client = _client(db_app, db_engine, demo_clinic_name=bare.clinic.name)
    try:
        response = client.post(f"{API}/demo/kiosk-visit")
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "demo_not_ready"
    finally:
        client.__exit__(None, None, None)
