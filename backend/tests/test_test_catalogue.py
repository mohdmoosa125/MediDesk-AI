"""Facility test catalogue: create / approve (four-eyes) / retire, scope, audit, approved_tests,
and the idempotent demo sample list (spec-kiosk-ai-interview story 3)."""

import uuid

import pytest
from sqlalchemy import select

from app.models import AuditEvent, Clinic, TestCatalogueEntry
from app.models.constants import CLINICIAN, CLINICIAN_APPROVER
from app.services.sample_content import SAMPLE_TEST_CATALOGUE
from app.services.test_catalogue import approved_tests
from scripts.seed_demo_tests import seed_sample_tests
from tests.factories import make_facility, make_user

URL = "/api/v1/test-catalogue"


def _create(client, code="cbc", name_en="Complete blood count", name_hi="पूर्ण रक्त गणना"):
    body = {"code": code, "name_en": name_en}
    if name_hi is not None:
        body["name_hi"] = name_hi
    return client.post(URL, json=body)


def _error_code(response):
    return response.json()["error"]["code"]


# --- Create -----------------------------------------------------------------


def test_admin_creates_placeholder(make_client, facility, db):
    response = _create(make_client(facility.admin))
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "placeholder" and body["is_placeholder"] is True
    assert body["label"] == "Placeholder — not clinically validated"
    assert body["is_sample"] is False and body["name_hi"] == "पूर्ण रक्त गणना"
    entry = db.get(TestCatalogueEntry, uuid.UUID(body["id"]))
    assert entry.created_by_id == facility.admin.id and entry.clinic_id == facility.clinic.id


def test_clinician_may_create_reception_and_tech_may_not(make_client, facility):
    assert _create(make_client(facility.clinician), code="ecg").status_code == 201
    assert _create(make_client(facility.staff), code="tsh").status_code == 403
    assert _create(make_client(facility.tech), code="lft").status_code == 403
    assert make_client(facility.staff).get(URL).status_code == 403
    assert make_client().get(URL).status_code == 401


def test_duplicate_active_code_refused(make_client, facility):
    admin = make_client(facility.admin)
    assert _create(admin).status_code == 201
    again = _create(admin, name_en="Another name")
    assert again.status_code == 409 and _error_code(again) == "duplicate_code"


def test_retired_code_can_be_added_again(make_client, facility):
    admin = make_client(facility.admin)
    first = _create(admin).json()
    assert admin.post(f"{URL}/{first['id']}/retire").status_code == 200
    assert _create(admin).status_code == 201


def test_same_code_in_another_facility_is_allowed(make_client, facility, db):
    other = make_facility(db)
    assert _create(make_client(facility.admin)).status_code == 201
    assert _create(make_client(other.admin)).status_code == 201


@pytest.mark.parametrize(
    "overrides",
    [
        {"code": "CBC"},
        {"code": "c"},
        {"code": "x" * 41},
        {"code": "blood-sugar"},
        {"code": "blood sugar"},
        {"name_en": "A"},
        {"name_en": "   "},
        {"name_en": "x" * 81},
        {"name_hi": "क" * 81},
    ],
)
def test_validation_errors_are_422(make_client, facility, overrides):
    body = {"code": "cbc", "name_en": "Complete blood count", **overrides}
    response = make_client(facility.admin).post(URL, json=body)
    assert response.status_code == 422, response.text


def test_missing_fields_and_extra_fields_are_422(make_client, facility):
    admin = make_client(facility.admin)
    assert admin.post(URL, json={"code": "cbc"}).status_code == 422
    assert admin.post(URL, json={"name_en": "CBC test"}).status_code == 422
    extra = {"code": "cbc", "name_en": "CBC test", "status": "approved"}
    assert admin.post(URL, json=extra).status_code == 422


def test_hindi_name_optional_and_blank_becomes_null(make_client, facility):
    admin = make_client(facility.admin)
    assert _create(admin, code="ecg", name_hi=None).json()["name_hi"] is None
    assert _create(admin, code="tsh", name_hi="  ").json()["name_hi"] is None


# --- Approve ----------------------------------------------------------------


def test_another_approver_approves(make_client, facility, db):
    entry = _create(make_client(facility.admin)).json()
    response = make_client(facility.approver).post(f"{URL}/{entry['id']}/approve")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "approved" and body["label"] is None
    assert body["approved_by_name"] == facility.approver.full_name and body["approved_at"]


def test_self_approval_refused(make_client, facility):
    approver = make_client(facility.approver)
    entry = _create(approver).json()
    refused = approver.post(f"{URL}/{entry['id']}/approve")
    assert refused.status_code == 409 and _error_code(refused) == "same_person_not_allowed"


def test_approve_needs_clinician_approver(make_client, facility):
    entry = _create(make_client(facility.admin)).json()
    for user in (facility.staff, facility.admin, facility.clinician, facility.tech):
        assert make_client(user).post(f"{URL}/{entry['id']}/approve").status_code == 403


def test_approve_non_placeholder_refused(make_client, facility, db):
    second = make_user(db, facility.clinic, [CLINICIAN], [CLINICIAN_APPROVER])
    db.commit()
    entry = _create(make_client(facility.admin)).json()
    approver = make_client(facility.approver)
    assert approver.post(f"{URL}/{entry['id']}/approve").status_code == 200
    again = make_client(second).post(f"{URL}/{entry['id']}/approve")
    assert again.status_code == 409 and _error_code(again) == "invalid_status"
    make_client(facility.admin).post(f"{URL}/{entry['id']}/retire")
    retired = approver.post(f"{URL}/{entry['id']}/approve")
    assert retired.status_code == 409 and _error_code(retired) == "invalid_status"


# --- Retire -----------------------------------------------------------------


def test_retire_hides_from_approved_tests(make_client, facility, db):
    entry = _create(make_client(facility.admin)).json()
    make_client(facility.approver).post(f"{URL}/{entry['id']}/approve")
    assert [t["code"] for t in approved_tests(db, facility.clinic.id)] == ["cbc"]
    retired = make_client(facility.clinician).post(f"{URL}/{entry['id']}/retire")
    assert retired.status_code == 200 and retired.json()["status"] == "retired"
    assert retired.json()["retired_at"]
    db.expire_all()
    assert approved_tests(db, facility.clinic.id) == []
    # Never hard-deleted.
    assert db.get(TestCatalogueEntry, uuid.UUID(entry["id"])) is not None


def test_retire_twice_refused_and_reception_forbidden(make_client, facility):
    admin = make_client(facility.admin)
    entry = _create(admin).json()
    assert make_client(facility.staff).post(f"{URL}/{entry['id']}/retire").status_code == 403
    assert admin.post(f"{URL}/{entry['id']}/retire").status_code == 200
    again = admin.post(f"{URL}/{entry['id']}/retire")
    assert again.status_code == 409 and _error_code(again) == "invalid_status"


# --- List and Facility scope -------------------------------------------------


def test_list_own_facility_with_status_filter(make_client, facility, db):
    other = make_facility(db)
    _create(make_client(other.admin), code="other_test")
    admin = make_client(facility.admin)
    placeholder = _create(admin, code="ecg", name_en="ECG").json()
    approved = _create(admin, code="cbc").json()
    make_client(facility.approver).post(f"{URL}/{approved['id']}/approve")

    everything = admin.get(URL).json()
    assert {e["code"] for e in everything["items"]} == {"ecg", "cbc"}
    assert everything["total"] == 2
    only_placeholder = admin.get(URL, params={"status": "placeholder"}).json()["items"]
    assert [e["id"] for e in only_placeholder] == [placeholder["id"]]
    only_approved = admin.get(URL, params={"status": "approved"}).json()["items"]
    assert [e["id"] for e in only_approved] == [approved["id"]]
    assert admin.get(URL, params={"status": "retired"}).json()["items"] == []
    assert admin.get(URL, params={"status": "deleted"}).status_code == 422


def test_other_facility_entry_is_404(make_client, facility, db):
    other = make_facility(db)
    foreign = _create(make_client(other.admin)).json()
    for client, path in (
        (make_client(facility.admin), f"{URL}/{foreign['id']}"),
        (make_client(facility.approver), f"{URL}/{foreign['id']}/approve"),
        (make_client(facility.admin), f"{URL}/{foreign['id']}/retire"),
    ):
        response = client.get(path) if path.endswith(foreign["id"]) else client.post(path)
        assert response.status_code == 404, path
    assert make_client(facility.admin).get(f"{URL}/{uuid.uuid4()}").status_code == 404
    db.expire_all()
    assert db.get(TestCatalogueEntry, uuid.UUID(foreign["id"])).status == "placeholder"


# --- Audit ------------------------------------------------------------------


def test_audit_create_approve_retire_ids_and_code_only(make_client, facility, db):
    entry = _create(make_client(facility.admin)).json()
    make_client(facility.approver).post(f"{URL}/{entry['id']}/approve")
    make_client(facility.admin).post(f"{URL}/{entry['id']}/retire")
    events = db.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.clinic_id == facility.clinic.id,
            AuditEvent.action.like("test_catalogue.%"),
        )
        .order_by(AuditEvent.created_at)
    ).all()
    assert [e.action for e in events] == [
        "test_catalogue.create",
        "test_catalogue.approve",
        "test_catalogue.retire",
    ]
    for event in events:
        assert event.target_id == entry["id"]
        assert event.details == {"entry_id": entry["id"], "code": "cbc"}
    assert events[0].actor_user_id == facility.admin.id
    assert events[1].actor_user_id == facility.approver.id


# --- approved_tests ---------------------------------------------------------


def test_approved_tests_returns_only_approved_ordered_by_name(make_client, facility, db):
    admin = make_client(facility.admin)
    approver = make_client(facility.approver)
    zinc = _create(admin, code="zinc", name_en="Zinc level", name_hi=None).json()
    cbc = _create(admin, code="cbc", name_en="Complete blood count").json()
    _create(admin, code="ecg", name_en="ECG")  # stays a placeholder
    retired = _create(admin, code="tsh", name_en="Aaa thyroid").json()
    for entry in (zinc, cbc, retired):
        approver.post(f"{URL}/{entry['id']}/approve")
    admin.post(f"{URL}/{retired['id']}/retire")
    other = make_facility(db)
    foreign = _create(make_client(other.admin), code="foreign").json()
    make_client(other.approver).post(f"{URL}/{foreign['id']}/approve")

    db.expire_all()
    assert approved_tests(db, facility.clinic.id) == [
        {"code": "cbc", "name_en": "Complete blood count", "name_hi": "पूर्ण रक्त गणना"},
        {"code": "zinc", "name_en": "Zinc level", "name_hi": None},
    ]


# --- Demo sample list -------------------------------------------------------


def test_sample_list_is_the_twelve_specified_codes():
    assert [t["code"] for t in SAMPLE_TEST_CATALOGUE] == [
        "cbc",
        "blood_sugar_random",
        "hba1c",
        "urine_routine",
        "lft",
        "kft",
        "lipid_profile",
        "tsh",
        "ecg",
        "chest_xray",
        "malaria_test",
        "dengue_ns1",
    ]
    assert all(t["name_hi"] and 2 <= len(t["name_en"]) <= 80 for t in SAMPLE_TEST_CATALOGUE)
    assert all(len(t["name_hi"]) <= 80 for t in SAMPLE_TEST_CATALOGUE)


def test_seed_sample_tests_is_idempotent_and_approved(make_client, facility, db):
    clinic_id = facility.clinic.id
    added = seed_sample_tests(db, clinic_id, facility.admin.id, facility.approver.id)
    db.commit()
    assert added == 12
    assert seed_sample_tests(db, clinic_id, facility.admin.id, facility.approver.id) == 0
    db.commit()
    rows = db.scalars(
        select(TestCatalogueEntry).where(TestCatalogueEntry.clinic_id == clinic_id)
    ).all()
    assert len(rows) == 12
    assert all(
        r.status == "approved"
        and r.is_sample
        and r.created_by_id == facility.admin.id
        and r.approved_by_id == facility.approver.id
        and r.approved_at is not None
        for r in rows
    )
    assert len(approved_tests(db, clinic_id)) == 12
    listed = make_client(facility.admin).get(URL).json()["items"]
    assert {e["label"] for e in listed} == {"Sample — not clinically validated"}


def test_seed_tops_up_only_missing_codes(facility, db):
    clinic_id = facility.clinic.id
    db.add(
        TestCatalogueEntry(
            id=uuid.uuid4(),
            clinic_id=clinic_id,
            code="cbc",
            name_en="Hospital CBC",
            status="retired",
            created_by_id=facility.admin.id,
        )
    )
    db.commit()
    assert seed_sample_tests(db, clinic_id, facility.admin.id, facility.approver.id) == 11
    db.commit()
    codes = [t["code"] for t in approved_tests(db, clinic_id)]
    assert "cbc" not in codes and len(codes) == 11
    assert db.get(Clinic, clinic_id) is not None


# --- Review fixes -------------------------------------------------------------


def test_unknown_creator_cannot_be_approved(make_client, facility, db):
    entry = TestCatalogueEntry(
        id=uuid.uuid4(),
        clinic_id=facility.clinic.id,
        code="cbc",
        name_en="Complete blood count",
        status="placeholder",
        created_by_id=None,
    )
    db.add(entry)
    db.commit()
    refused = make_client(facility.approver).post(f"{URL}/{entry.id}/approve")
    assert refused.status_code == 409 and _error_code(refused) == "same_person_not_allowed"
    db.expire_all()
    assert db.get(TestCatalogueEntry, entry.id).status == "placeholder"


@pytest.mark.parametrize(
    "overrides",
    [
        {"name_en": "Blood\x00count"},
        {"name_en": "Blood\x07count"},
        {"name_hi": "रक्त\x00गणना"},
        {"name_hi": "रक्त\x85गणना"},
    ],
)
def test_control_characters_are_422(make_client, facility, overrides):
    body = {"code": "cbc", "name_en": "Complete blood count", **overrides}
    response = make_client(facility.admin).post(URL, json=body)
    assert response.status_code == 422, response.text
    assert _error_code(response) == "invalid_entry"


def test_empty_status_filter_is_422(make_client, facility):
    _create(make_client(facility.admin))
    response = make_client(facility.admin).get(f"{URL}?status=")
    assert response.status_code == 422


def test_concurrent_duplicate_maps_to_409(make_client, facility, monkeypatch):
    monkeypatch.setattr(
        "app.api.routes.test_catalogue.catalogue.active_code_exists", lambda *a, **k: False
    )
    admin = make_client(facility.admin)
    assert _create(admin).status_code == 201
    second = _create(admin)
    assert second.status_code == 409 and _error_code(second) == "duplicate_code"


def test_other_integrity_errors_are_not_duplicate_code(make_client, facility, monkeypatch):
    # A breach of another constraint (here a repeated primary key) must not be reported as a
    # duplicate code; it stays a server error.
    from types import SimpleNamespace

    admin = make_client(facility.admin)
    existing = uuid.UUID(_create(admin).json()["id"])
    monkeypatch.setattr(
        "app.api.routes.test_catalogue.uuid", SimpleNamespace(uuid4=lambda: existing)
    )
    response = _create(admin, code="ecg", name_en="ECG")
    assert response.status_code == 500


# --- Demo top-up --------------------------------------------------------------


def _demo(db, name):
    """A demo-like Facility. Usernames are unique server-wide, so the accounts get a suffix and
    the helpers are pointed at them through ``accounts``."""
    from tests.factories import make_clinic

    clinic = make_clinic(db, name=name)
    suffix = uuid.uuid4().hex[:6]
    users = {}
    for username, roles, perms in (
        ("admin.demo", ["facility_admin"], []),
        ("lead.demo", ["clinician"], ["clinician_approver"]),
    ):
        user = make_user(db, clinic, roles, perms)
        user.username = f"{username}.{suffix}"
        users[username] = user
    db.commit()
    accounts = (users["admin.demo"].username, users["lead.demo"].username)
    return clinic, users, accounts


def test_top_up_demo_adds_then_nothing(db):
    from scripts.seed_demo_tests import demo_skip_reason, top_up_demo

    name = f"Demo top-up {uuid.uuid4().hex[:8]}"
    clinic, users, accounts = _demo(db, name)
    assert demo_skip_reason(db, name, accounts) is None
    assert top_up_demo(db, name, accounts) == 12
    db.commit()
    assert top_up_demo(db, name, accounts) == 0
    db.commit()
    rows = db.scalars(
        select(TestCatalogueEntry).where(TestCatalogueEntry.clinic_id == clinic.id)
    ).all()
    assert len(rows) == 12
    assert {r.created_by_id for r in rows} == {users["admin.demo"].id}
    assert {r.approved_by_id for r in rows} == {users["lead.demo"].id}


def test_top_up_demo_skips_without_lead_or_when_closed(db):
    from scripts.seed_demo_tests import demo_skip_reason, top_up_demo

    missing = f"Demo missing {uuid.uuid4().hex[:8]}"
    _, users, accounts = _demo(db, missing)
    users["lead.demo"].username = f"renamed_{uuid.uuid4().hex[:6]}"
    db.commit()
    assert top_up_demo(db, missing, accounts) is None
    assert "accounts missing" in demo_skip_reason(db, missing, accounts)

    closed = f"Demo closed {uuid.uuid4().hex[:8]}"
    clinic, users, accounts = _demo(db, closed)
    for user in users.values():
        user.is_active = False
    db.commit()
    assert top_up_demo(db, closed, accounts) is None
    assert "closed" in demo_skip_reason(db, closed, accounts)
    assert (
        db.scalars(
            select(TestCatalogueEntry).where(TestCatalogueEntry.clinic_id == clinic.id)
        ).all()
        == []
    )
    assert top_up_demo(db, f"No such demo {uuid.uuid4().hex}") is None
