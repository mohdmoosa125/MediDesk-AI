import uuid
from datetime import timedelta

from sqlalchemy import select

from app.models import SafetyAlert, UserSession
from app.services.clock import local_today, utcnow
from tests.factories import PASSWORD, make_department, make_facility
from tests.test_encounters import new_visit, publish_questionnaire, register_patient

ZERO = {
    "encounters": 0,
    "waiting_for_intake": 0,
    "intake_in_progress": 0,
    "needs_staff_assistance": 0,
    "manual_intake": 0,
    "intake_submitted": 0,
    "awaiting_review": 0,
    "review_in_progress": 0,
    "reviewed": 0,
    "cancelled": 0,
    "open_alerts": 0,
}


def _alert(db, facility, encounter_id, status="open"):
    db.add(
        SafetyAlert(
            id=uuid.uuid4(),
            clinic_id=facility.clinic.id,
            encounter_id=uuid.UUID(encounter_id),
            kind="manual",
            reason="Synthetic alert",
            status=status,
        )
    )
    db.commit()


def test_empty_dashboard(make_client, facility):
    response = make_client(facility.admin).get("/api/v1/dashboard/today")

    assert response.status_code == 200
    body = response.json()
    assert body["date"] == local_today("Asia/Kolkata").isoformat()
    assert body["timezone"] == "Asia/Kolkata"
    assert body["counts"] == ZERO
    assert body["responders_online"] == 0


def test_dashboard_counts_today(make_client, facility, db):
    other = make_facility(db)
    publish_questionnaire(db, other)
    other_staff = make_client(other.staff)
    foreign = new_visit(other_staff, register_patient(other_staff)["id"], other.department.id)
    _alert(db, other, foreign.json()["id"])

    eye = make_department(db, facility.clinic, name="Eye OPD")
    db.commit()
    publish_questionnaire(db, facility)
    publish_questionnaire(db, facility, eye)
    staff = make_client(facility.staff)  # an Alert Responder, now online
    patient = register_patient(staff)["id"]
    first = new_visit(staff, patient, facility.department.id).json()
    second = new_visit(staff, patient, facility.department.id).json()
    third = new_visit(staff, patient, facility.department.id).json()
    eye_visit = new_visit(staff, patient, eye.id).json()
    staff.post(
        f"/api/v1/encounters/{second['id']}/status",
        json={"to_status": "manual_intake", "row_version": 1},
    )
    staff.post(
        f"/api/v1/encounters/{third['id']}/status",
        json={"to_status": "cancelled", "row_version": 1, "reason": "Synthetic left"},
    )
    _alert(db, facility, first["id"])
    _alert(db, facility, first["id"], status="resolved")
    _alert(db, facility, eye_visit["id"], status="attended")

    response = make_client(facility.clinician).get("/api/v1/dashboard/today")

    assert response.status_code == 200
    body = response.json()
    assert body["counts"] == {
        **ZERO,
        "encounters": 4,
        "waiting_for_intake": 2,
        "manual_intake": 1,
        "cancelled": 1,
        "open_alerts": 2,
    }
    # The registration desk and the clinician are both signed-in Alert Responders.
    assert body["responders_online"] == 2

    general = staff.get(
        "/api/v1/dashboard/today", params={"department_id": str(facility.department.id)}
    ).json()
    assert general["counts"]["encounters"] == 3
    assert general["counts"]["waiting_for_intake"] == 1
    assert general["counts"]["open_alerts"] == 1


def test_responders_online_ignores_idle_and_revoked_sessions(make_client, facility, db):
    make_client(facility.staff)
    make_client(facility.clinician)
    station = make_client()
    station.post(
        "/api/v1/auth/login",
        json={"username": facility.approver.username, "password": PASSWORD, "alert_station": True},
    )
    db.expire_all()
    idle = db.scalar(select(UserSession).where(UserSession.user_id == facility.staff.id))
    idle.last_seen_at = utcnow() - timedelta(minutes=45)
    revoked = db.scalar(select(UserSession).where(UserSession.user_id == facility.clinician.id))
    revoked.revoked_at = utcnow()
    approver = db.scalar(select(UserSession).where(UserSession.user_id == facility.approver.id))
    approver.last_seen_at = utcnow() - timedelta(hours=3)
    db.commit()
    # The Alert Station screen keeps polling in the background: it is on duty.
    station.get("/api/v1/alerts/summary", headers={"X-Background-Request": "1"})

    body = make_client(facility.admin).get("/api/v1/dashboard/today").json()
    assert body["responders_online"] == 1


def test_closed_alert_station_stops_counting_within_minutes(make_client, facility, db):
    """A crashed or closed Alert Station must not hide the "no responder" warning."""
    station = make_client()
    station.post(
        "/api/v1/auth/login",
        json={"username": facility.approver.username, "password": PASSWORD, "alert_station": True},
    )
    db.expire_all()
    session = db.scalar(select(UserSession).where(UserSession.user_id == facility.approver.id))
    session.last_seen_at = utcnow() - timedelta(minutes=5)
    session.last_poll_at = utcnow() - timedelta(minutes=5)
    db.commit()

    body = make_client(facility.admin).get("/api/v1/dashboard/today").json()
    assert body["responders_online"] == 0


def test_dashboard_permissions(make_client, facility):
    assert make_client().get("/api/v1/dashboard/today").status_code == 401
    assert make_client(facility.tech).get("/api/v1/dashboard/today").status_code == 403
    assert make_client(facility.staff).get("/api/v1/dashboard/today").status_code == 200
