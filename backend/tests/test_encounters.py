import uuid

from sqlalchemy import select

from app.models import (
    AuditEvent,
    ConsentRecord,
    Encounter,
    IntakeSession,
    PrivacyNotice,
    Questionnaire,
    QuestionnaireVersion,
    SafetyAlert,
)
from app.services.clock import local_today, utcnow
from app.services.encounter_status import change_status
from tests.factories import make_department, make_facility, make_user

# ---------------------------------------------------------------------------
# Helpers (also used by test_patients and test_dashboard)
# ---------------------------------------------------------------------------


def publish_questionnaire(db, facility, department=None) -> QuestionnaireVersion:
    department = department or facility.department
    questionnaire = Questionnaire(
        id=uuid.uuid4(), clinic_id=facility.clinic.id, name="Synthetic OPD form"
    )
    db.add(questionnaire)
    db.flush()
    version = QuestionnaireVersion(
        id=uuid.uuid4(),
        questionnaire_id=questionnaire.id,
        version_no=1,
        status="published",
        definition={"questions": []},
        is_sample=True,
        published_at=utcnow(),
    )
    db.add(version)
    department.questionnaire_id = questionnaire.id
    db.commit()
    return version


def register_patient(client, **overrides) -> dict:
    body = {
        "full_name": f"Synthetic Patient {uuid.uuid4().hex[:6]}",
        "birth_year": 1980,
        "sex": "female",
        "preferred_language": "hi",
    }
    body.update(overrides)
    response = client.post("/api/v1/patients", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def new_visit(client, patient_id, department_id, **extra):
    return client.post(
        "/api/v1/encounters",
        json={"patient_id": str(patient_id), "department_id": str(department_id), **extra},
    )


def _events(db, clinic_id, action):
    db.expire_all()
    return db.scalars(
        select(AuditEvent).where(AuditEvent.clinic_id == clinic_id, AuditEvent.action == action)
    ).all()


def _ready(make_client, facility, db):
    """Published questionnaire, a registration client and one patient."""
    version = publish_questionnaire(db, facility)
    staff = make_client(facility.staff)
    patient = register_patient(staff)
    return version, staff, patient


# ---------------------------------------------------------------------------
# Create
# ---------------------------------------------------------------------------


def test_create_encounter_issues_token_and_code(make_client, facility, db):
    version, staff, patient = _ready(make_client, facility, db)

    response = new_visit(
        staff,
        patient["id"],
        facility.department.id,
        assigned_clinician_id=str(facility.clinician.id),
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["token_number"] == "GM-001"
    assert body["status"] == "waiting_for_intake"
    assert body["row_version"] == 1
    assert body["visit_date"] == local_today("Asia/Kolkata").isoformat()
    assert body["questionnaire_version_id"] == str(version.id)
    assert body["patient"]["id"] == patient["id"]
    assert body["department"] == {"id": str(facility.department.id), "name": "General Medicine OPD"}
    assert body["assigned_clinician"]["id"] == str(facility.clinician.id)
    intake = body["intake"]
    assert intake["status"] == "issued" and len(intake["code"]) == 6
    assert intake["link_path"] == f"/i/{intake['code']}"
    assert body["status_history"] == [
        {
            "from_status": None,
            "to_status": "waiting_for_intake",
            "actor_type": "staff",
            "actor_name": facility.staff.full_name,
            "reason": None,
            "created_at": body["status_history"][0]["created_at"],
        }
    ]
    assert body["open_alerts"] == [] and body["consent"] is None and body["report"] is None

    second = new_visit(staff, register_patient(staff)["id"], facility.department.id)
    assert second.json()["token_number"] == "GM-002"
    (event, _) = _events(db, facility.clinic.id, "encounter.create")
    assert "token" not in event.details and "full_name" not in str(event.details)


def test_manual_tokens_must_be_unique_and_auto_tokens_skip_them(make_client, facility, db):
    _, staff, patient = _ready(make_client, facility, db)

    manual = new_visit(staff, patient["id"], facility.department.id, token_number="gm-001")
    assert manual.status_code == 201 and manual.json()["token_number"] == "GM-001"
    clash = new_visit(staff, patient["id"], facility.department.id, token_number="GM-001")
    assert clash.status_code == 409
    assert clash.json()["error"]["code"] == "token_in_use"
    auto = new_visit(staff, patient["id"], facility.department.id)
    assert auto.json()["token_number"] == "GM-002"
    bad = new_visit(staff, patient["id"], facility.department.id, token_number="GM 01!")
    assert bad.status_code == 422


def test_tokens_are_counted_per_department(make_client, facility, db):
    _, staff, patient = _ready(make_client, facility, db)
    eye = make_department(db, facility.clinic, name="Eye OPD")
    eye.code = "EY"
    db.commit()
    publish_questionnaire(db, facility, eye)

    assert (
        new_visit(staff, patient["id"], facility.department.id).json()["token_number"] == "GM-001"
    )
    assert new_visit(staff, patient["id"], eye.id).json()["token_number"] == "EY-001"
    assert new_visit(staff, patient["id"], eye.id).json()["token_number"] == "EY-002"


def test_create_needs_published_questionnaire_and_active_department(make_client, facility, db):
    staff = make_client(facility.staff)
    patient = register_patient(staff)

    missing = new_visit(staff, patient["id"], facility.department.id)
    assert missing.status_code == 409
    assert missing.json()["error"]["code"] == "no_published_questionnaire"

    publish_questionnaire(db, facility)
    facility.department.is_active = False
    db.commit()
    assert new_visit(staff, patient["id"], facility.department.id).status_code == 409


def test_create_validation_and_cross_facility_references(make_client, facility, db):
    other = make_facility(db)
    publish_questionnaire(db, other)
    _, staff, patient = _ready(make_client, facility, db)
    other_patient = register_patient(make_client(other.staff))
    registrar = make_user(db, facility.clinic, ["registration_staff"])
    db.commit()

    assert new_visit(staff, other_patient["id"], facility.department.id).status_code == 422
    assert new_visit(staff, patient["id"], other.department.id).status_code == 422
    assert new_visit(staff, uuid.uuid4(), facility.department.id).status_code == 422
    for clinician_id in (other.clinician.id, registrar.id):
        response = new_visit(
            staff, patient["id"], facility.department.id, assigned_clinician_id=str(clinician_id)
        )
        assert response.status_code == 422
    assert staff.post("/api/v1/encounters", json={"patient_id": "nope"}).status_code == 422


def test_create_permissions(make_client, facility, db):
    _, _, patient = _ready(make_client, facility, db)
    for user in (facility.clinician, facility.tech):
        response = new_visit(make_client(user), patient["id"], facility.department.id)
        assert response.status_code == 403
    assert new_visit(make_client(), patient["id"], facility.department.id).status_code == 401
    admin = new_visit(make_client(facility.admin), patient["id"], facility.department.id)
    assert admin.status_code == 201


# ---------------------------------------------------------------------------
# Queue and detail
# ---------------------------------------------------------------------------


def test_queue_lists_today_sorted_with_filters(make_client, facility, db):
    other = make_facility(db)
    publish_questionnaire(db, other)
    other_staff = make_client(other.staff)
    new_visit(other_staff, register_patient(other_staff)["id"], other.department.id)

    _, staff, patient = _ready(make_client, facility, db)
    first = new_visit(staff, patient["id"], facility.department.id).json()
    second = new_visit(staff, register_patient(staff)["id"], facility.department.id).json()
    staff.post(
        f"/api/v1/encounters/{second['id']}/status",
        json={"to_status": "manual_intake", "row_version": second["row_version"]},
    )
    db.add(
        SafetyAlert(
            id=uuid.uuid4(),
            clinic_id=facility.clinic.id,
            encounter_id=uuid.UUID(first["id"]),
            kind="manual",
            reason="Synthetic manual alert",
            status="open",
        )
    )
    db.commit()

    for user in (facility.clinician, facility.admin):
        assert make_client(user).get("/api/v1/encounters").status_code == 200
    response = staff.get("/api/v1/encounters")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    assert [item["token_number"] for item in body["items"]] == ["GM-001", "GM-002"]
    item = body["items"][0]
    assert item["patient"]["patient_number"] == patient["patient_number"]
    assert item["department"]["name"] == "General Medicine OPD"
    assert item["open_alert_count"] == 1
    assert item["report_status"] is None
    assert item["intake"] == {"channel": "kiosk", "status": "issued", "help_requested_at": None}
    assert body["items"][1]["intake"]["status"] == "cancelled"

    filtered = staff.get("/api/v1/encounters", params={"status": "manual_intake,cancelled"})
    assert [i["id"] for i in filtered.json()["items"]] == [second["id"]]
    by_department = staff.get(
        "/api/v1/encounters", params={"department_id": str(other.department.id)}
    )
    assert by_department.json()["total"] == 0
    yesterday = staff.get("/api/v1/encounters", params={"visit_date": "2020-01-01"})
    assert yesterday.json()["total"] == 0
    assert staff.get("/api/v1/encounters", params={"status": "bogus"}).status_code == 422
    paged = staff.get("/api/v1/encounters", params={"page": 2, "page_size": 1}).json()
    assert paged["total"] == 2 and [i["token_number"] for i in paged["items"]] == ["GM-002"]
    assert make_client(facility.tech).get("/api/v1/encounters").status_code == 403
    assert make_client().get("/api/v1/encounters").status_code == 401


def test_detail_shows_alerts_consent_and_audits_view(make_client, facility, db):
    _, staff, patient = _ready(make_client, facility, db)
    created = new_visit(staff, patient["id"], facility.department.id).json()
    encounter_id = uuid.UUID(created["id"])
    notice = PrivacyNotice(
        id=uuid.uuid4(),
        clinic_id=facility.clinic.id,
        version_no=1,
        texts={"en": "Synthetic notice", "hi": "Synthetic notice"},
        is_sample=True,
        published_at=utcnow(),
    )
    db.add(notice)
    db.flush()
    db.add(
        ConsentRecord(
            id=uuid.uuid4(),
            clinic_id=facility.clinic.id,
            encounter_id=encounter_id,
            privacy_notice_id=notice.id,
            language="hi",
            decision="accepted",
            channel="kiosk",
        )
    )
    db.add(
        SafetyAlert(
            id=uuid.uuid4(),
            clinic_id=facility.clinic.id,
            encounter_id=encounter_id,
            kind="manual",
            reason="Synthetic reason",
            status="acknowledged",
        )
    )
    db.commit()

    response = make_client(facility.clinician).get(f"/api/v1/encounters/{encounter_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["consent"]["decision"] == "accepted" and body["consent"]["language"] == "hi"
    (alert,) = body["open_alerts"]
    assert alert["kind"] == "manual" and alert["status"] == "acknowledged"
    assert alert["rule_name"] is None and alert["reason"] == "Synthetic reason"
    (event,) = _events(db, facility.clinic.id, "encounter.view")
    assert event.target_id == str(encounter_id) and event.details == {}


def test_other_facility_encounter_is_not_found(make_client, facility, db):
    other = make_facility(db)
    publish_questionnaire(db, other)
    other_staff = make_client(other.staff)
    foreign = new_visit(other_staff, register_patient(other_staff)["id"], other.department.id)
    foreign_id = foreign.json()["id"]
    staff = make_client(facility.staff)

    assert staff.get(f"/api/v1/encounters/{foreign_id}").status_code == 404
    assert staff.get(f"/api/v1/encounters/{uuid.uuid4()}").status_code == 404
    assert (
        staff.post(
            f"/api/v1/encounters/{foreign_id}/status",
            json={"to_status": "manual_intake", "row_version": 1},
        ).status_code
        == 404
    )
    assert staff.post(f"/api/v1/encounters/{foreign_id}/intake-code").status_code == 404
    assert (
        staff.patch(
            f"/api/v1/encounters/{foreign_id}", json={"assigned_clinician_id": None}
        ).status_code
        == 404
    )


# ---------------------------------------------------------------------------
# Status changes
# ---------------------------------------------------------------------------


def test_status_change_with_row_version(make_client, facility, db):
    _, staff, patient = _ready(make_client, facility, db)
    created = new_visit(staff, patient["id"], facility.department.id).json()
    url = f"/api/v1/encounters/{created['id']}/status"

    help_needed = make_client(facility.clinician).post(
        url, json={"to_status": "needs_staff_assistance", "row_version": 1}
    )
    assert help_needed.status_code == 200, help_needed.text
    assert help_needed.json()["status"] == "needs_staff_assistance"
    assert help_needed.json()["row_version"] == 2
    # The live code is kept: the patient may still continue.
    assert help_needed.json()["intake"]["status"] == "issued"

    stale = staff.post(url, json={"to_status": "manual_intake", "row_version": 1})
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "stale"

    manual = staff.post(url, json={"to_status": "manual_intake", "row_version": 2})
    assert manual.status_code == 200
    assert manual.json()["intake"]["status"] == "cancelled"
    assert manual.json()["intake"]["code"] is None
    history = [(h["from_status"], h["to_status"]) for h in manual.json()["status_history"]]
    assert history == [
        (None, "waiting_for_intake"),
        ("waiting_for_intake", "needs_staff_assistance"),
        ("needs_staff_assistance", "manual_intake"),
    ]
    events = _events(db, facility.clinic.id, "encounter.status")
    assert len(events) == 2
    assert {e.details["to_status"] for e in events} == {"needs_staff_assistance", "manual_intake"}


def test_cancel_needs_reason_and_is_final(make_client, facility, db):
    _, staff, patient = _ready(make_client, facility, db)
    created = new_visit(staff, patient["id"], facility.department.id).json()
    url = f"/api/v1/encounters/{created['id']}/status"

    assert staff.post(url, json={"to_status": "cancelled", "row_version": 1}).status_code == 422
    assert (
        staff.post(
            url, json={"to_status": "cancelled", "row_version": 1, "reason": "x"}
        ).status_code
        == 422
    )
    cancelled = staff.post(
        url,
        json={"to_status": "cancelled", "row_version": 1, "reason": "Synthetic patient left"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status_history"][-1]["reason"] == "Synthetic patient left"
    (event,) = _events(db, facility.clinic.id, "encounter.status")
    assert "Synthetic patient left" not in str(event.details)
    assert event.details["reason_given"] is True

    again = staff.post(url, json={"to_status": "waiting_for_intake", "row_version": 2})
    assert again.status_code == 409
    for target in ("reviewed", "intake_submitted", "nonsense"):
        assert staff.post(url, json={"to_status": target, "row_version": 2}).status_code == 422
    assert (
        make_client(facility.tech)
        .post(url, json={"to_status": "manual_intake", "row_version": 2})
        .status_code
        == 403
    )


# ---------------------------------------------------------------------------
# Intake code reissue and clinician assignment
# ---------------------------------------------------------------------------


def test_reissue_intake_code(make_client, facility, db):
    _, staff, patient = _ready(make_client, facility, db)
    created = new_visit(staff, patient["id"], facility.department.id).json()
    old_code = created["intake"]["code"]
    url = f"/api/v1/encounters/{created['id']}/intake-code"

    fresh = staff.post(url)

    assert fresh.status_code == 200
    assert fresh.json()["intake"]["code"] not in (None, old_code)
    db.expire_all()
    sessions = db.scalars(
        select(IntakeSession).where(IntakeSession.encounter_id == uuid.UUID(created["id"]))
    ).all()
    assert sorted(s.status for s in sessions) == ["cancelled", "issued"]
    assert len(_events(db, facility.clinic.id, "intake.code_issued")) == 1
    assert make_client(facility.clinician).post(url).status_code == 403


def test_reissue_moves_intake_in_progress_back_to_waiting(make_client, facility, db):
    _, staff, patient = _ready(make_client, facility, db)
    created = new_visit(staff, patient["id"], facility.department.id).json()
    encounter = db.get(Encounter, uuid.UUID(created["id"]))
    change_status(db, encounter, "intake_in_progress", actor_type="patient")
    db.commit()

    response = staff.post(f"/api/v1/encounters/{created['id']}/intake-code")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "waiting_for_intake"
    assert body["status_history"][-1]["from_status"] == "intake_in_progress"
    assert body["intake"]["status"] == "issued"


def test_reissue_refused_after_cancel(make_client, facility, db):
    _, staff, patient = _ready(make_client, facility, db)
    created = new_visit(staff, patient["id"], facility.department.id).json()
    staff.post(
        f"/api/v1/encounters/{created['id']}/status",
        json={"to_status": "cancelled", "row_version": 1, "reason": "Synthetic duplicate visit"},
    )

    response = staff.post(f"/api/v1/encounters/{created['id']}/intake-code")

    assert response.status_code == 409


def test_assign_clinician(make_client, facility, db):
    _, staff, patient = _ready(make_client, facility, db)
    created = new_visit(staff, patient["id"], facility.department.id).json()
    url = f"/api/v1/encounters/{created['id']}"

    assigned = staff.patch(url, json={"assigned_clinician_id": str(facility.approver.id)})
    assert assigned.status_code == 200
    assert assigned.json()["assigned_clinician"] == {
        "id": str(facility.approver.id),
        "full_name": facility.approver.full_name,
    }
    assert assigned.json()["row_version"] == 2
    assert (
        staff.patch(url, json={"assigned_clinician_id": str(facility.staff.id)}).status_code == 422
    )
    assert staff.patch(url, json={}).status_code == 422

    cleared = make_client(facility.clinician).patch(url, json={"assigned_clinician_id": None})
    assert cleared.status_code == 200 and cleared.json()["assigned_clinician"] is None
    assert len(_events(db, facility.clinic.id, "encounter.assign")) == 2
    queue = staff.get(
        "/api/v1/encounters", params={"assigned_clinician_id": str(facility.approver.id)}
    )
    assert queue.json()["total"] == 0
