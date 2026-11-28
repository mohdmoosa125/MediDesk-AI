"""System status for staff: GET /health/status (docs/design/v2-features.md section 4)."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy.exc import OperationalError

from app.core.config import get_settings
from app.models import AIRun, Heartbeat, Job, SafetyAlert, VoiceTranscript
from app.services import system_status as system_status_service
from app.services.clock import utcnow
from tests.conftest import make_settings
from tests.report_helpers import PATIENT_NAME, PATIENT_UHID, make_patient, make_submitted_encounter

URL = "/api/v1/health/status"


@pytest.fixture
def encounter(db, facility):
    patient = make_patient(db, facility.clinic, uhid=PATIENT_UHID)
    return make_submitted_encounter(db, facility, patient=patient)


@pytest.fixture
def worker_enabled(db_app, db_engine):
    """The API reports as if the AI worker were enabled (no thread is started)."""
    settings = make_settings(
        database_url=db_engine.url.render_as_string(hide_password=False), ai_worker_enabled=True
    )
    db_app.dependency_overrides[get_settings] = lambda: settings
    return settings


def _heartbeat(db, seconds_ago: float) -> None:
    db.merge(
        Heartbeat(component="ai_worker", last_seen_at=utcnow() - timedelta(seconds=seconds_ago))
    )
    db.commit()


def _alert(db, encounter, *, minutes_ago: float, status: str = "open") -> SafetyAlert:
    alert = SafetyAlert(
        id=uuid.uuid4(),
        clinic_id=encounter.clinic_id,
        encounter_id=encounter.id,
        kind="manual",
        reason="Synthetic manual alert",
        status=status,
        escalation_level=0,
        created_at=utcnow() - timedelta(minutes=minutes_ago),
    )
    db.add(alert)
    db.commit()
    return alert


def _job(db, encounter, status: str, *, hours_ago: float = 0) -> None:
    when = utcnow() - timedelta(hours=hours_ago)
    db.add(
        Job(
            id=uuid.uuid4(),
            clinic_id=encounter.clinic_id,
            kind="ai_draft",
            encounter_id=encounter.id,
            status=status,
            attempts=3 if status == "failed" else 0,
            max_attempts=3,
            run_after=when,
            last_error_code="timeout" if status == "failed" else None,
            created_at=when,
            finished_at=when if status == "failed" else None,
        )
    )
    db.commit()


def _ai_run(db, encounter, outcome: str, minutes_ago: float, purpose: str = "draft") -> None:
    db.add(
        AIRun(
            id=uuid.uuid4(),
            clinic_id=encounter.clinic_id,
            encounter_id=encounter.id,
            provider="mock",
            model="mock-1",
            outcome=outcome,
            error_code=None if outcome == "ok" else outcome,
            latency_ms=12,
            purpose=purpose,
            created_at=utcnow() - timedelta(minutes=minutes_ago),
        )
    )
    db.commit()


def _status(client) -> dict:
    response = client.get(URL)
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------------------
# Access
# ---------------------------------------------------------------------------


def test_facility_and_technical_admin_can_read_status(make_client, facility):
    for user in (facility.admin, facility.tech):
        body = _status(make_client(user))
        assert set(body) == {
            "checked_at",
            "database",
            "ai",
            "stt",
            "alerts",
            "kiosk_interview",
            "overall",
        }
        assert body["database"] == "ok"


@pytest.mark.parametrize("role", ["staff", "clinician", "approver"])
def test_other_roles_are_refused(make_client, facility, role):
    assert make_client(getattr(facility, role)).get(URL).status_code == 403


def test_anonymous_is_refused(make_client):
    assert make_client().get(URL).status_code == 401


# ---------------------------------------------------------------------------
# Healthy baseline
# ---------------------------------------------------------------------------


def test_all_ok_when_a_responder_is_online_and_worker_disabled(make_client, facility):
    make_client(facility.clinician)  # an Alert Responder signs in
    body = _status(make_client(facility.admin))

    assert body["overall"] == "ok"
    assert body["checked_at"].endswith("+00:00")
    assert body["ai"] == {
        "provider": "mock",
        "enabled_for_facility": False,
        "last_run": None,
        "last_failure_at": None,
        "worker": {
            "enabled": False,
            "last_seen_at": body["ai"]["worker"]["last_seen_at"],
            "healthy": True,
            "queued": 0,
            "failed_24h": 0,
        },
    }
    assert body["stt"] == {"provider": "mock", "voice_enabled": False, "last_failure_at": None}
    assert body["alerts"] == {
        "responders_online": 1,
        "open": 0,
        "unacknowledged_over_5min": 0,
        "delivery": "ok",
    }


def test_facility_switches_are_reported(db, make_client, facility):
    facility.clinic.ai_enabled = True
    facility.clinic.voice_enabled = True
    db.commit()
    body = _status(make_client(facility.admin))
    assert body["ai"]["enabled_for_facility"] is True
    assert body["stt"]["voice_enabled"] is True


# ---------------------------------------------------------------------------
# Degraded conditions
# ---------------------------------------------------------------------------


def test_no_responder_online_degrades_alert_delivery(make_client, facility):
    body = _status(make_client(facility.admin))  # the admin is not an Alert Responder
    assert body["alerts"]["responders_online"] == 0
    assert body["alerts"]["delivery"] == "degraded"
    assert body["overall"] == "degraded"


def test_alert_unacknowledged_over_five_minutes_degrades(db, make_client, facility, encounter):
    make_client(facility.clinician)
    admin = make_client(facility.admin)
    _alert(db, encounter, minutes_ago=1)
    _alert(db, encounter, minutes_ago=30, status="acknowledged")
    body = _status(admin)
    assert body["alerts"]["open"] == 1
    assert body["alerts"]["unacknowledged_over_5min"] == 0
    assert body["overall"] == "ok"

    _alert(db, encounter, minutes_ago=6)
    body = _status(admin)
    assert body["alerts"]["open"] == 2
    assert body["alerts"]["unacknowledged_over_5min"] == 1
    assert body["alerts"]["delivery"] == "degraded"
    assert body["overall"] == "degraded"


def test_stale_worker_heartbeat_degrades(db, make_client, facility, worker_enabled):
    make_client(facility.clinician)
    admin = make_client(facility.admin)

    _heartbeat(db, seconds_ago=5)
    body = _status(admin)
    assert body["ai"]["worker"]["enabled"] is True
    assert body["ai"]["worker"]["healthy"] is True
    assert body["ai"]["worker"]["last_seen_at"] is not None
    assert body["overall"] == "ok"

    _heartbeat(db, seconds_ago=45)
    body = _status(admin)
    assert body["ai"]["worker"]["healthy"] is False
    assert body["overall"] == "degraded"


def test_missing_worker_heartbeat_is_unhealthy(db, make_client, facility, worker_enabled):
    db.query(Heartbeat).filter(Heartbeat.component == "ai_worker").delete()
    db.commit()
    body = _status(make_client(facility.tech))
    assert body["ai"]["worker"] == {
        "enabled": True,
        "last_seen_at": None,
        "healthy": False,
        "queued": 0,
        "failed_24h": 0,
    }
    assert body["overall"] == "degraded"


def test_job_counts(db, make_client, facility, encounter):
    other = make_submitted_encounter(db, facility)
    _job(db, encounter, "queued")
    _job(db, other, "failed", hours_ago=2)
    _job(db, other, "failed", hours_ago=30)  # outside 24 h
    _job(db, other, "done")
    worker = _status(make_client(facility.admin))["ai"]["worker"]
    assert worker["queued"] == 1
    assert worker["failed_24h"] == 1


def test_ai_last_run_and_last_failure(db, make_client, facility, encounter):
    _ai_run(db, encounter, "timeout", minutes_ago=10)
    _ai_run(db, encounter, "disabled", minutes_ago=8)
    _ai_run(db, encounter, "ok", minutes_ago=2)
    make_client(facility.clinician)
    body = _status(make_client(facility.admin))
    assert body["ai"]["last_run"]["outcome"] == "ok"
    assert body["ai"]["last_failure_at"] is not None
    assert body["ai"]["last_failure_at"] < body["ai"]["last_run"]["at"]
    # AI failures alone fall back to the Basic Draft and do not degrade the system.
    assert body["overall"] == "ok"


def test_ai_section_ignores_interview_runs(db, make_client, facility, encounter):
    _ai_run(db, encounter, "ok", minutes_ago=10)
    _ai_run(db, encounter, "timeout", minutes_ago=2, purpose="interview")
    _ai_run(db, encounter, "error", minutes_ago=1, purpose="interview")
    body = _status(make_client(facility.admin))
    assert body["ai"]["last_run"]["outcome"] == "ok"
    assert body["ai"]["last_failure_at"] is None


def test_stt_last_failure(db, make_client, facility, encounter):
    db.add(
        VoiceTranscript(
            id=uuid.uuid4(),
            clinic_id=encounter.clinic_id,
            encounter_id=encounter.id,
            purpose="intake_answer",
            question_id="q_concern",
            language="hi",
            provider="mock",
            status="failed",
            error_code="stt_failed",
            audio_bytes=2048,
        )
    )
    db.commit()
    assert _status(make_client(facility.admin))["stt"]["last_failure_at"] is not None


def test_other_facility_rows_are_not_counted(db, make_client, facility, encounter):
    from tests.factories import make_facility

    _alert(db, encounter, minutes_ago=30)
    _job(db, encounter, "queued")
    _ai_run(db, encounter, "error", minutes_ago=1)
    other = make_facility(db)
    body = _status(make_client(other.admin))
    assert body["alerts"]["open"] == 0
    assert body["alerts"]["unacknowledged_over_5min"] == 0
    assert body["ai"]["worker"]["queued"] == 0
    assert body["ai"]["last_run"] is None and body["ai"]["last_failure_at"] is None


def test_status_contains_no_patient_data(db, make_client, facility, encounter):
    _alert(db, encounter, minutes_ago=30)
    _job(db, encounter, "failed")
    _ai_run(db, encounter, "invalid_output", minutes_ago=1)
    text = make_client(facility.admin).get(URL).text
    for sensitive in (PATIENT_NAME, PATIENT_UHID, str(encounter.id), encounter.token_number):
        assert sensitive not in text
    assert "Synthetic manual alert" not in text


def test_database_failure_reports_unavailable(db, facility, settings, monkeypatch):
    def broken(*args, **kwargs):
        raise OperationalError("SELECT 1", {}, Exception("down"))

    monkeypatch.setattr(system_status_service, "_ai_section", broken)
    body = system_status_service.system_status(db, facility.clinic, settings)
    assert body["database"] == "unavailable"
    assert body["overall"] == "degraded"
    assert body["alerts"]["delivery"] == "degraded"
