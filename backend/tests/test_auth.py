import json
import re
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import AuditEvent, UserSession
from app.services.clock import as_utc, utcnow
from tests.factories import PASSWORD, make_user


def test_sign_in_sets_http_only_cookie_and_returns_profile(make_client, facility):
    client = make_client()
    response = client.post(
        "/api/v1/auth/login", json={"username": facility.clinician.username, "password": PASSWORD}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["roles"] == ["clinician"]
    assert body["clinic"]["name"] == "Synthetic Test Hospital"
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert "password_hash" not in response.text and PASSWORD not in response.text


def test_wrong_password_and_unknown_user_get_the_same_message(make_client, facility):
    client = make_client()
    wrong = client.post(
        "/api/v1/auth/login", json={"username": facility.staff.username, "password": "nope"}
    )
    unknown = client.post("/api/v1/auth/login", json={"username": "ghost", "password": "nope"})

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]


def test_lockout_after_repeated_failures(make_client, facility, db):
    client = make_client()
    for _ in range(5):
        client.post(
            "/api/v1/auth/login", json={"username": facility.staff.username, "password": "bad"}
        )
    locked = client.post(
        "/api/v1/auth/login", json={"username": facility.staff.username, "password": PASSWORD}
    )

    assert locked.status_code == 429
    failures = db.scalars(
        select(AuditEvent).where(
            AuditEvent.clinic_id == facility.clinic.id,
            AuditEvent.action == "auth.sign_in_failed",
        )
    ).all()
    assert len(failures) == 5
    assert all("password" not in event.details for event in failures)


def test_protected_endpoint_needs_sign_in(make_client):
    assert make_client().get("/api/v1/auth/me").status_code == 401


def test_logout_revokes_the_session(make_client, facility):
    client = make_client(facility.staff)
    assert client.get("/api/v1/auth/me").status_code == 200

    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_idle_session_expires(make_client, facility, db):
    client = make_client(facility.staff)
    session = db.scalar(select(UserSession).where(UserSession.user_id == facility.staff.id))
    session.last_seen_at = utcnow() - timedelta(minutes=31)
    db.commit()

    response = client.get("/api/v1/auth/me")

    assert response.status_code == 401
    assert "expired" in response.json()["error"]["message"]


def test_unsafe_request_without_csrf_header_is_refused(db_app, facility):
    from fastapi.testclient import TestClient

    with TestClient(db_app) as bare:
        response = bare.post(
            "/api/v1/auth/login", json={"username": facility.staff.username, "password": PASSWORD}
        )
    assert response.status_code == 403


def test_temporary_password_must_be_changed(make_client, facility, db):
    user = make_user(db, facility.clinic, ["registration_staff"], must_change_password=True)
    db.commit()
    client = make_client(user)

    assert client.get("/api/v1/auth/me").status_code == 200  # allowed: needed to show the form
    weak = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "short"},
    )
    assert weak.status_code == 422
    ok = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": PASSWORD, "new_password": "Better-Password-2026"},
    )
    assert ok.status_code == 200
    assert ok.json()["must_change_password"] is False


def test_alert_station_needs_alert_responder_permission(make_client, facility):
    client = make_client()
    refused = client.post(
        "/api/v1/auth/login",
        json={"username": facility.admin.username, "password": PASSWORD, "alert_station": True},
    )
    allowed = client.post(
        "/api/v1/auth/login",
        json={"username": facility.staff.username, "password": PASSWORD, "alert_station": True},
    )

    assert refused.status_code == 403
    assert allowed.status_code == 200
    assert allowed.json()["session"]["alert_station"] is True


def test_alert_station_session_does_not_idle_out(make_client, facility, db):
    client = make_client()
    client.post(
        "/api/v1/auth/login",
        json={"username": facility.staff.username, "password": PASSWORD, "alert_station": True},
    )
    session = db.scalar(
        select(UserSession).where(
            UserSession.user_id == facility.staff.id, UserSession.alert_station.is_(True)
        )
    )
    session.last_seen_at = utcnow() - timedelta(hours=2)
    db.commit()

    assert client.get("/api/v1/auth/me").status_code == 200


def test_audit_events_cannot_be_deleted(db, facility):
    import pytest
    from sqlalchemy import delete
    from sqlalchemy.exc import DBAPIError

    from app.services import audit

    audit.record(db, action="test.event", clinic_id=facility.clinic.id, actor_type="system")
    db.commit()
    with pytest.raises(DBAPIError):
        db.execute(delete(AuditEvent).where(AuditEvent.clinic_id == facility.clinic.id))
        db.commit()
    db.rollback()


def test_me_reports_whether_the_facility_offers_voice(make_client, facility, db):
    client = make_client(facility.clinician)
    assert client.get("/api/v1/auth/me").json()["clinic"]["voice_enabled"] is False
    facility.clinic.voice_enabled = True
    db.commit()
    assert client.get("/api/v1/auth/me").json()["clinic"]["voice_enabled"] is True


def test_background_polling_does_not_keep_an_idle_session_alive(make_client, facility, db):
    """Badge/chat/status polling must not reset the 30-minute idle timer."""
    client = make_client(facility.staff)
    session = db.scalar(select(UserSession).where(UserSession.user_id == facility.staff.id))
    session.last_seen_at = utcnow() - timedelta(minutes=29)
    db.commit()
    background = {"X-Background-Request": "1"}
    assert client.get("/api/v1/messages/unread", headers=background).status_code == 200
    db.refresh(session)
    assert as_utc(session.last_seen_at) < utcnow() - timedelta(minutes=28)
    session.last_seen_at = utcnow() - timedelta(minutes=31)
    db.commit()
    assert client.get("/api/v1/messages/unread", headers=background).status_code == 401


def test_user_requests_still_count_as_activity(make_client, facility, db):
    client = make_client(facility.staff)
    session = db.scalar(select(UserSession).where(UserSession.user_id == facility.staff.id))
    session.last_seen_at = utcnow() - timedelta(minutes=29)
    db.commit()
    assert client.get("/api/v1/auth/me").status_code == 200
    db.refresh(session)
    assert as_utc(session.last_seen_at) > utcnow() - timedelta(minutes=1)


# ---------------------------------------------------------------------------
# Lockout per username and device (threat model D-3) and failed sign-in audit (D-8)
# ---------------------------------------------------------------------------


@pytest.fixture
def device_client(db_app):
    """device_client("203.0.113.7") -> anonymous client whose requests come from that address."""
    from fastapi.testclient import TestClient

    clients = []

    def _make(host: str):
        test_client = TestClient(
            db_app,
            raise_server_exceptions=False,
            headers={"X-Requested-With": "medidesk"},
            client=(host, 50000),
        )
        test_client.__enter__()
        clients.append(test_client)
        return test_client

    yield _make
    for test_client in clients:
        test_client.__exit__(None, None, None)


def _login(client, username, password=PASSWORD, **extra):
    return client.post(
        "/api/v1/auth/login", json={"username": username, "password": password, **extra}
    )


def test_failures_from_another_device_do_not_lock_the_account(device_client, facility):
    """Somebody on the patient Wi-Fi cannot lock a nurse or doctor out."""
    attacker = device_client("203.0.113.7")
    for _ in range(5):
        assert _login(attacker, facility.staff.username, "bad").status_code == 401
    # The attacking device is locked for this username, even with the right password...
    assert _login(attacker, facility.staff.username).status_code == 429
    # ...but the nurse's own device signs in normally.
    assert _login(device_client("10.20.0.15"), facility.staff.username).status_code == 200


def test_device_is_rate_limited_after_30_failures(device_client, facility):
    noisy = device_client("203.0.113.8")
    tag = uuid.uuid4().hex[:8]  # audit rows persist between runs: unique names
    # Different (unknown) usernames: the per-username lockout never triggers.
    for number in range(30):
        assert _login(noisy, f"ghost-{tag}-{number}", "bad").status_code == 401
    limited = _login(noisy, facility.clinician.username)
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "rate_limited"
    assert "device" in limited.json()["error"]["message"]
    # Other devices are unaffected.
    assert _login(device_client("10.20.0.16"), facility.clinician.username).status_code == 200


def test_global_cap_per_username_across_devices(device_client, facility, db, db_settings):
    """Backstop against guessing from many devices: 50 failures in the window lock the name."""
    from app.services import mfa

    user = facility.clinician
    for number in range(mfa.GLOBAL_USERNAME_MAX_FAILURES - 1):
        device = mfa.ClientInfo.build(f"198.51.100.{number}", db_settings)
        mfa.record_sign_in_failure(db, user.username, user, db_settings, device)
    db.commit()
    assert _login(device_client("10.20.0.17"), user.username).status_code == 200

    last = mfa.ClientInfo.build("198.51.100.250", db_settings)
    mfa.record_sign_in_failure(db, user.username, user, db_settings, last)
    db.commit()
    locked = _login(device_client("10.20.0.18"), user.username)
    assert locked.status_code == 429
    assert locked.json()["error"]["message"] == mfa.LOCKED_MESSAGE


def test_unknown_username_is_never_stored_in_the_audit_log(device_client, db, db_settings):
    from app.services import mfa

    # e.g. a password typed into the username field (unique: audit rows persist between runs)
    typed = f"My-Secret-Pass-{uuid.uuid4().hex[:8]}"
    device = device_client("203.0.113.9")
    assert _login(device, typed, "whatever").status_code == 401

    username_fp = mfa.fingerprint("username", typed.lower(), db_settings)
    [event] = db.scalars(
        select(AuditEvent).where(
            AuditEvent.action == "auth.sign_in_failed",
            AuditEvent.details["username_fp"].astext == username_fp,
        )
    ).all()
    assert event.details == {
        "username": "(unknown)",
        "username_fp": username_fp,
        "client_fp": mfa.fingerprint("client", "203.0.113.9", db_settings),
    }
    stored = json.dumps(event.details).lower()
    assert typed.lower() not in stored and "203.0.113.9" not in stored
    assert re.fullmatch(r"[0-9a-f]{16}", event.details["client_fp"])
    assert event.clinic_id is None and event.actor_user_id is None


def test_unknown_usernames_lock_like_known_ones(device_client):
    """No difference between known and unknown usernames (no account discovery)."""
    device = device_client("203.0.113.10")
    nobody = f"nobody.{uuid.uuid4().hex[:8]}"
    for _ in range(5):
        assert _login(device, nobody, "bad").status_code == 401
    assert _login(device, nobody, "bad").status_code == 429


def test_known_username_failure_keeps_name_and_fingerprints(device_client, facility, db):
    assert _login(device_client("203.0.113.11"), facility.staff.username, "bad").status_code == 401
    [event] = db.scalars(
        select(AuditEvent).where(
            AuditEvent.clinic_id == facility.clinic.id,
            AuditEvent.action == "auth.sign_in_failed",
        )
    ).all()
    assert event.details["username"] == facility.staff.username
    assert set(event.details) == {"username", "username_fp", "client_fp"}
    assert "203.0.113.11" not in json.dumps(event.details)


# ---------------------------------------------------------------------------
# Alert Station sessions are limited to the alert screen (threat model D-4)
# ---------------------------------------------------------------------------


def _station(make_client, user):
    client = make_client()
    response = _login(client, user.username, alert_station=True)
    assert response.status_code == 200, response.text
    assert response.json()["session"]["alert_station"] is True
    return client


def test_alert_station_session_can_use_the_alert_screen(make_client, facility):
    station = _station(make_client, facility.clinician)
    assert station.get("/api/v1/auth/me").status_code == 200
    assert station.get("/api/v1/alerts?status=active&page_size=100").status_code == 200
    assert station.get("/api/v1/alerts/summary").status_code == 200
    assert station.get("/api/v1/departments").status_code == 200
    assert station.get("/api/v1/health").status_code == 200
    # Alert actions reach the handler (404: no such alert); they are not refused as station.
    missing = uuid.uuid4()
    for action in ("acknowledge", "attend"):
        assert station.post(f"/api/v1/alerts/{missing}/{action}").status_code == 404
    resolve = station.post(f"/api/v1/alerts/{missing}/resolve", json={"action_note": "Seen"})
    assert resolve.status_code == 404
    assert station.post("/api/v1/auth/logout").status_code == 200
    assert station.get("/api/v1/auth/me").status_code == 401


def test_alert_station_session_is_refused_everything_else(make_client, facility):
    user = facility.clinician  # a clinician: a normal session has these rights
    station = _station(make_client, user)
    refused = [
        station.get("/api/v1/encounters"),
        station.get("/api/v1/dashboard/today"),
        station.get("/api/v1/reviews"),
        station.get("/api/v1/messages/unread", headers={"X-Background-Request": "1"}),
        station.get("/api/v1/users/clinicians"),
        station.get("/api/v1/questionnaires"),
        station.get("/api/v1/safety-rules"),
        station.post("/api/v1/patients/search", json={"query": "Synthetic"}),
        station.post("/api/v1/departments", json={"name": "X", "code": "XX"}),
        station.post("/api/v1/auth/reauthenticate", json={"password": PASSWORD}),
    ]
    for response in refused:
        assert response.status_code == 403, response.request.url
        assert response.json()["error"]["code"] == "alert_station_only"
    # The same user's normal session keeps its rights.
    normal = make_client(user)
    assert normal.get("/api/v1/encounters").status_code == 200
    assert normal.get("/api/v1/reviews").status_code == 200
