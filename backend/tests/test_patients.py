import json
import threading
import uuid

from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.models import AuditEvent, Patient
from app.services.patients import next_counter
from tests.factories import make_facility
from tests.test_encounters import new_visit, publish_questionnaire, register_patient


def _events(db, clinic_id, action):
    db.expire_all()
    return db.scalars(
        select(AuditEvent).where(AuditEvent.clinic_id == clinic_id, AuditEvent.action == action)
    ).all()


def _body(**overrides):
    body = {
        "full_name": "Synthetic Asha Devi",
        "birth_year": 1975,
        "sex": "female",
        "preferred_language": "hi",
        "uhid": "MRN/2026-0001",
        "mobile": "9876543210",
    }
    body.update(overrides)
    return body


# ---------------------------------------------------------------------------
# Registration
# ---------------------------------------------------------------------------


def test_register_patient(make_client, facility, db):
    response = make_client(facility.staff).post("/api/v1/patients", json=_body())

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["patient_number"] == "P000001"
    assert body["full_name"] == "Synthetic Asha Devi"
    assert body["uhid"] == "MRN/2026-0001" and body["mobile"] == "9876543210"
    assert body["encounters"] == []
    db.expire_all()
    stored = db.get(Patient, uuid.UUID(body["id"]))
    assert stored.normalized_name == "synthetic asha devi"
    assert stored.clinic_id == facility.clinic.id
    (event,) = _events(db, facility.clinic.id, "patient.create")
    assert event.target_id == body["id"]
    assert "Asha" not in json.dumps(event.details) and "9876543210" not in json.dumps(event.details)


def test_patient_numbers_are_sequential_per_facility(make_client, facility, db):
    other = make_facility(db)
    staff = make_client(facility.staff)
    numbers = [register_patient(staff)["patient_number"] for _ in range(3)]
    assert numbers == ["P000001", "P000002", "P000003"]
    assert register_patient(make_client(other.staff))["patient_number"] == "P000001"


def test_counter_rows_are_locked_until_commit(db_engine):
    """A second transaction waits for the first, so the same number is never handed out."""
    factory = sessionmaker(bind=db_engine)
    scope = f"test:{uuid.uuid4()}"
    first, second = factory(), factory()
    results = {}

    def take_second():
        results["second"] = next_counter(second, scope)
        second.commit()

    try:
        results["first"] = next_counter(first, scope)
        worker = threading.Thread(target=take_second)
        worker.start()
        worker.join(timeout=0.5)
        assert worker.is_alive(), "second transaction should wait for the row lock"
        first.commit()
        worker.join(timeout=10)
        assert not worker.is_alive()
    finally:
        first.close()
        second.close()
    assert results == {"first": 1, "second": 2}


def test_registration_validation(make_client, facility):
    staff = make_client(facility.staff)
    cases = [
        _body(full_name="A"),
        _body(birth_year=1899),
        _body(birth_year=2999),
        _body(sex="unknown"),
        _body(preferred_language="ta"),  # not offered by this Facility
        _body(uhid="MRN 2026#1"),
        _body(uhid="X" * 41),
        _body(mobile="12345"),
        _body(mobile="5876543210"),
        {"full_name": "Synthetic Missing Fields"},
    ]
    for body in cases:
        response = staff.post("/api/v1/patients", json=body)
        assert response.status_code == 422, body
        assert "9876543210" not in response.text


def test_mobile_and_blank_fields_are_normalized(make_client, facility):
    staff = make_client(facility.staff)
    body = register_patient(staff, mobile="+91 98765-43210", uhid="  ", full_name="  Ravi   Kumar ")
    assert body["mobile"] == "9876543210"
    assert body["uhid"] is None
    assert body["full_name"] == "Ravi Kumar"


def test_registration_permissions(make_client, facility):
    for user in (facility.clinician, facility.tech):
        assert make_client(user).post("/api/v1/patients", json=_body()).status_code == 403
    assert make_client().post("/api/v1/patients", json=_body()).status_code == 401
    assert make_client(facility.admin).post("/api/v1/patients", json=_body()).status_code == 201


def test_uhid_in_use(make_client, facility, db):
    staff = make_client(facility.staff)
    first = register_patient(staff, uhid="MRN-77")

    clash = staff.post("/api/v1/patients", json=_body(uhid="mrn-77", mobile=None))

    assert clash.status_code == 409
    error = clash.json()["error"]
    assert error["code"] == "uhid_in_use"
    assert error["details"] == [{"id": first["id"], "patient_number": first["patient_number"]}]
    # Even confirming "not a duplicate" does not allow a second patient with the same UHID.
    confirmed = staff.post(
        "/api/v1/patients", json=_body(uhid="MRN-77", confirm_not_duplicate=True)
    )
    assert confirmed.status_code == 409
    # Another Facility may use the same UHID.
    other = make_facility(db)
    register_patient(make_client(other.staff), uhid="MRN-77")


def test_possible_duplicate_warning_and_override(make_client, facility, db):
    staff = make_client(facility.staff)
    first = register_patient(staff, full_name="Synthetic Meena Sharma", birth_year=1990)

    same_name = staff.post(
        "/api/v1/patients",
        json=_body(full_name="synthetic  MEENA sharma", birth_year=1990, uhid=None, mobile=None),
    )
    assert same_name.status_code == 409
    error = same_name.json()["error"]
    assert error["code"] == "possible_duplicate"
    assert error["details"] == [
        {
            "id": first["id"],
            "patient_number": first["patient_number"],
            "full_name": "Synthetic Meena Sharma",
            "birth_year": 1990,
            "uhid": None,
        }
    ]

    # Different year of birth and no shared mobile: not a candidate.
    register_patient(staff, full_name="Synthetic Meena Sharma", birth_year=1991)

    with_mobile = register_patient(staff, mobile="9123456789")
    same_mobile = staff.post(
        "/api/v1/patients",
        json=_body(full_name="Synthetic Someone Else", uhid=None, mobile="9123456789"),
    )
    assert same_mobile.status_code == 409
    assert [d["id"] for d in same_mobile.json()["error"]["details"]] == [with_mobile["id"]]

    override = staff.post(
        "/api/v1/patients",
        json=_body(
            full_name="Synthetic Meena Sharma",
            birth_year=1990,
            uhid=None,
            mobile=None,
            confirm_not_duplicate=True,
        ),
    )
    assert override.status_code == 201
    assert override.json()["id"] != first["id"]
    assert override.json()["patient_number"] != first["patient_number"]
    db.expire_all()
    # Never merged: both records exist.
    same = db.scalars(
        select(Patient).where(
            Patient.clinic_id == facility.clinic.id,
            Patient.normalized_name == "synthetic meena sharma",
            Patient.birth_year == 1990,
        )
    ).all()
    assert len(same) == 2
    (event,) = _events(db, facility.clinic.id, "patient.duplicate_override")
    assert event.details == {"candidate_count": 1}
    assert event.target_id == override.json()["id"]


def test_duplicates_are_only_searched_in_own_facility(make_client, facility, db):
    other = make_facility(db)
    register_patient(make_client(other.staff), full_name="Synthetic Shared Name", birth_year=1970)
    response = make_client(facility.staff).post(
        "/api/v1/patients",
        json=_body(full_name="Synthetic Shared Name", birth_year=1970, uhid=None, mobile=None),
    )
    assert response.status_code == 201


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------


def test_search_by_name_and_identifiers(make_client, facility, db):
    other = make_facility(db)
    register_patient(make_client(other.staff), full_name="Synthetic Kavita Rao")
    staff = make_client(facility.staff)
    kavita = register_patient(
        staff, full_name="Synthetic Kavita Rao", uhid="UH/9", mobile="9000012345"
    )
    register_patient(staff, full_name="Synthetic Kavya Iyer")
    publish_questionnaire(db, facility)
    new_visit(staff, kavita["id"], facility.department.id)

    by_name = staff.post("/api/v1/patients/search", json={"query": "  KAVITA   rao"})
    assert by_name.status_code == 200
    body = by_name.json()
    assert body["total"] == 1 and body["page"] == 1 and body["page_size"] == 25
    (item,) = body["items"]
    assert item["id"] == kavita["id"]
    assert item["mobile_last4"] == "2345"
    assert item["uhid"] == "UH/9"
    assert item["last_visit_date"] is not None
    assert "mobile" not in item

    partial = staff.post("/api/v1/patients/search", json={"query": "kav"}).json()
    assert partial["total"] == 2
    for criteria in ({"uhid": "uh/9"}, {"patient_number": kavita["patient_number"].lower()}):
        found = staff.post("/api/v1/patients/search", json=criteria).json()
        assert [i["id"] for i in found["items"]] == [kavita["id"]], criteria
    by_mobile = staff.post("/api/v1/patients/search", json={"mobile": "+919000012345"}).json()
    assert [i["id"] for i in by_mobile["items"]] == [kavita["id"]]
    assert staff.post("/api/v1/patients/search", json={"query": "%"}).status_code == 422
    assert staff.post("/api/v1/patients/search", json={"query": "___"}).json()["total"] == 0
    paged = staff.post("/api/v1/patients/search", json={"query": "kav", "page_size": 1}).json()
    assert len(paged["items"]) == 1 and paged["total"] == 2


def test_search_validation_permissions_and_audit(make_client, facility, db):
    staff = make_client(facility.staff)
    register_patient(staff, full_name="Synthetic Secret Name")

    assert staff.post("/api/v1/patients/search", json={"query": "ab"}).status_code == 422
    assert staff.post("/api/v1/patients/search", json={}).status_code == 422
    assert staff.post("/api/v1/patients/search", json={"mobile": "123"}).status_code == 422
    assert (
        staff.post("/api/v1/patients/search", json={"query": "abc", "page_size": 101}).status_code
        == 422
    )
    clinician = make_client(facility.clinician)
    assert clinician.post("/api/v1/patients/search", json={"query": "secret"}).status_code == 200
    assert (
        make_client(facility.tech)
        .post("/api/v1/patients/search", json={"query": "secret"})
        .status_code
        == 403
    )
    assert make_client().post("/api/v1/patients/search", json={"query": "abc"}).status_code == 401

    (event,) = _events(db, facility.clinic.id, "patient.search")
    assert event.details == {"result_count": 1, "criteria": ["query"]}
    assert event.actor_user_id == facility.clinician.id


# ---------------------------------------------------------------------------
# Profile and edits
# ---------------------------------------------------------------------------


def test_profile_lists_encounters_newest_first(make_client, facility, db):
    publish_questionnaire(db, facility)
    staff = make_client(facility.staff)
    patient = register_patient(staff)
    first = new_visit(staff, patient["id"], facility.department.id).json()
    second = new_visit(staff, patient["id"], facility.department.id).json()

    response = make_client(facility.clinician).get(f"/api/v1/patients/{patient['id']}")

    assert response.status_code == 200
    encounters = response.json()["encounters"]
    assert [e["id"] for e in encounters] == [second["id"], first["id"]]
    assert encounters[0] == {
        "id": second["id"],
        "visit_date": second["visit_date"],
        "department_name": "General Medicine OPD",
        "token_number": "GM-002",
        "status": "waiting_for_intake",
        "report_status": None,
        "report_id": None,
    }
    (event,) = _events(db, facility.clinic.id, "patient.view")
    assert event.target_id == patient["id"]


def test_profile_of_other_facility_is_not_found(make_client, facility, db):
    other = make_facility(db)
    foreign = register_patient(make_client(other.staff))
    staff = make_client(facility.staff)

    assert staff.get(f"/api/v1/patients/{foreign['id']}").status_code == 404
    assert staff.get(f"/api/v1/patients/{uuid.uuid4()}").status_code == 404
    assert staff.patch(f"/api/v1/patients/{foreign['id']}", json={"sex": "male"}).status_code == 404
    assert make_client(facility.tech).get(f"/api/v1/patients/{foreign['id']}").status_code == 403


def test_update_patient(make_client, facility, db):
    staff = make_client(facility.staff)
    patient = register_patient(staff, uhid="OLD-1", mobile="9811111111")
    register_patient(staff, uhid="TAKEN-1")
    url = f"/api/v1/patients/{patient['id']}"

    response = staff.patch(
        url, json={"full_name": "Synthetic New  Name", "uhid": None, "birth_year": 1981}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["full_name"] == "Synthetic New Name"
    assert body["uhid"] is None and body["mobile"] == "9811111111"
    assert body["birth_year"] == 1981
    db.expire_all()
    assert db.get(Patient, uuid.UUID(patient["id"])).normalized_name == "synthetic new name"
    (event,) = _events(db, facility.clinic.id, "patient.update")
    assert event.details == {"changed": ["birth_year", "full_name", "uhid"]}

    clash = staff.patch(url, json={"uhid": "taken-1"})
    assert clash.status_code == 409 and clash.json()["error"]["code"] == "uhid_in_use"
    assert staff.patch(url, json={"mobile": "123"}).status_code == 422
    assert staff.patch(url, json={"birth_year": 3000}).status_code == 422
    assert make_client(facility.clinician).patch(url, json={"sex": "male"}).status_code == 403
    # No change, no audit event.
    assert staff.patch(url, json={"full_name": "Synthetic New Name"}).status_code == 200
    assert len(_events(db, facility.clinic.id, "patient.update")) == 1
