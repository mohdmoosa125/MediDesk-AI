"""Questionnaire versions (draft -> approve -> publish) and Privacy Notice versions."""

import copy
import uuid

import pytest
from sqlalchemy import select

from app.models import AuditEvent, Encounter, QuestionnaireVersion, SafetyRule
from app.services.clock import utcnow
from app.services.sample_content import GENERAL_OPD_QUESTIONNAIRE
from tests.factories import make_facility
from tests.intake_helpers import make_intake


@pytest.fixture
def setup(db, facility):
    return make_intake(db, facility)


def _definition_without(*question_ids):
    definition = copy.deepcopy(GENERAL_OPD_QUESTIONNAIRE)
    definition["questions"] = [q for q in definition["questions"] if q["id"] not in question_ids]
    return definition


def _new_version(client, questionnaire_id, definition=None):
    return client.post(
        f"/api/v1/questionnaires/{questionnaire_id}/versions",
        json={"definition": definition or copy.deepcopy(GENERAL_OPD_QUESTIONNAIRE)},
    )


# ---------------------------------------------------------------------------
# Listing and creation
# ---------------------------------------------------------------------------


def test_list_questionnaires_by_role(make_client, setup):
    response = make_client(setup.facility.clinician).get("/api/v1/questionnaires")
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 1
    version = items[0]["versions"][0]
    assert version["status"] == "published" and version["is_sample"] is True
    assert version["question_count"] == len(GENERAL_OPD_QUESTIONNAIRE["questions"])
    assert make_client(setup.facility.admin).get("/api/v1/questionnaires").status_code == 200
    assert make_client(setup.facility.staff).get("/api/v1/questionnaires").status_code == 403


def test_get_version_and_facility_scope(make_client, setup, db):
    url = f"/api/v1/questionnaire-versions/{setup.version.id}"
    response = make_client(setup.facility.clinician).get(url)
    assert response.status_code == 200
    assert response.json()["definition"]["questions"][0]["id"] == "q_urgent"
    other = make_facility(db)
    assert make_client(other.admin).get(url).status_code == 404
    missing = f"/api/v1/questionnaire-versions/{uuid.uuid4()}"
    assert make_client(setup.facility.admin).get(missing).status_code == 404


def test_create_questionnaire_and_draft_version(make_client, setup, db):
    admin = make_client(setup.facility.admin)
    created = admin.post("/api/v1/questionnaires", json={"name": "Paediatrics OPD"})
    assert created.status_code == 201
    qid = created.json()["id"]

    version = _new_version(admin, qid)
    assert version.status_code == 201, version.text
    assert version.json()["status"] == "draft" and version.json()["version_no"] == 1
    second = _new_version(admin, qid)
    assert second.json()["version_no"] == 2

    assert (
        make_client(setup.facility.clinician)
        .post("/api/v1/questionnaires", json={"name": "Nope"})
        .status_code
        == 403
    )
    db.expire_all()
    actions = {
        e.action
        for e in db.scalars(
            select(AuditEvent).where(AuditEvent.clinic_id == setup.facility.clinic.id)
        )
    }
    assert {"questionnaire.create", "questionnaire.version_create"} <= actions


def test_invalid_definition_is_refused_with_details(make_client, setup):
    admin = make_client(setup.facility.admin)
    definition = copy.deepcopy(GENERAL_OPD_QUESTIONNAIRE)
    definition["questions"][1]["text"].pop("hi")
    definition["questions"].append(copy.deepcopy(definition["questions"][2]))  # duplicate id
    response = _new_version(admin, setup.questionnaire.id, definition)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "invalid_definition"
    messages = " ".join(d["message"] for d in error["details"])
    assert "missing in: hi" in messages and "more than once" in messages


def test_other_facility_cannot_add_versions(make_client, setup, db):
    other = make_facility(db)
    response = _new_version(make_client(other.admin), setup.questionnaire.id)
    assert response.status_code == 404


# ---------------------------------------------------------------------------
# Approve and publish
# ---------------------------------------------------------------------------


def test_approve_needs_clinician_approver(make_client, setup):
    admin = make_client(setup.facility.admin)
    version_id = _new_version(admin, setup.questionnaire.id).json()["id"]
    url = f"/api/v1/questionnaire-versions/{version_id}/approve"

    assert admin.post(url).status_code == 403
    assert make_client(setup.facility.clinician).post(url).status_code == 403
    approver = make_client(setup.facility.approver)
    approved = approver.post(url)
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["approved_by_name"] == setup.facility.approver.full_name
    assert approver.post(url).status_code == 409  # only from draft


def test_publish_admin_only_and_retires_previous(make_client, setup, db):
    admin = make_client(setup.facility.admin)
    approver = make_client(setup.facility.approver)
    version_id = _new_version(admin, setup.questionnaire.id).json()["id"]
    publish_url = f"/api/v1/questionnaire-versions/{version_id}/publish"

    assert admin.post(publish_url).status_code == 409  # still a draft
    approver.post(f"/api/v1/questionnaire-versions/{version_id}/approve")
    assert approver.post(publish_url).status_code == 403

    published = admin.post(publish_url)

    assert published.status_code == 200, published.text
    assert published.json()["status"] == "published"
    db.expire_all()
    assert db.get(QuestionnaireVersion, setup.version.id).status == "retired"
    # Existing encounters keep the version they were bound to.
    assert db.get(Encounter, setup.encounter.id).questionnaire_version_id == setup.version.id
    assert admin.post(publish_url).status_code == 409


def test_publish_refused_when_rules_reference_missing_questions(make_client, setup, db):
    rule = SafetyRule(
        id=uuid.uuid4(),
        clinic_id=setup.facility.clinic.id,
        rule_key="urgent_chest_pain",
        version_no=2,
        name="Chest pain now",
        status="approved",
        condition={"question_id": "q_urgent", "op": "includes", "value": "chest_pain"},
        patient_instruction={"en": "Go to the nursing station now.", "hi": "अभी जाएँ।"},
        staff_instruction={"en": "Go to the patient.", "hi": "मरीज़ के पास जाएँ।"},
        approved_by_id=setup.facility.approver.id,
        approved_at=utcnow(),
    )
    db.add(rule)
    db.commit()
    admin = make_client(setup.facility.admin)
    version_id = _new_version(
        admin, setup.questionnaire.id, _definition_without("q_urgent")
    ).json()["id"]
    make_client(setup.facility.approver).post(
        f"/api/v1/questionnaire-versions/{version_id}/approve"
    )

    response = admin.post(f"/api/v1/questionnaire-versions/{version_id}/publish")

    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "rules_reference_missing_questions"
    assert error["details"] == [
        {"rule_id": str(rule.id), "name": "Chest pain now", "question_id": "q_urgent"}
    ]
    db.expire_all()
    assert db.get(QuestionnaireVersion, setup.version.id).status == "published"


# ---------------------------------------------------------------------------
# Privacy notices
# ---------------------------------------------------------------------------

TEXTS = {"en": "Synthetic notice v2", "hi": "नमूना सूचना v2"}


def test_privacy_notice_requires_legal_review(make_client, setup):
    admin = make_client(setup.facility.admin)
    response = admin.post("/api/v1/privacy-notices", json={"texts": TEXTS})
    assert response.status_code == 422
    response = admin.post(
        "/api/v1/privacy-notices", json={"texts": TEXTS, "legal_review_confirmed": False}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "legal_review_required"


def test_privacy_notice_needs_every_language(make_client, setup):
    response = make_client(setup.facility.admin).post(
        "/api/v1/privacy-notices",
        json={"texts": {"en": "Only English"}, "legal_review_confirmed": True},
    )
    assert response.status_code == 422
    assert "hi" in response.json()["error"]["message"]


def test_publish_privacy_notice_new_version(make_client, setup):
    admin = make_client(setup.facility.admin)
    created = admin.post(
        "/api/v1/privacy-notices", json={"texts": TEXTS, "legal_review_confirmed": True}
    )
    assert created.status_code == 201, created.text
    assert created.json()["version_no"] == 2 and created.json()["is_sample"] is False

    current = make_client(setup.facility.staff).get("/api/v1/privacy-notices/current")
    assert current.status_code == 200 and current.json()["version_no"] == 2
    listing = admin.get("/api/v1/privacy-notices").json()["items"]
    assert [n["version_no"] for n in listing] == [2, 1]
    assert make_client(setup.facility.staff).get("/api/v1/privacy-notices").status_code == 403
    assert (
        make_client(setup.facility.clinician)
        .post("/api/v1/privacy-notices", json={"texts": TEXTS, "legal_review_confirmed": True})
        .status_code
        == 403
    )


def test_current_notice_404_when_none(make_client, facility):
    assert make_client(facility.staff).get("/api/v1/privacy-notices/current").status_code == 404


def test_author_cannot_approve_own_version(make_client, setup, db):
    """Four-eyes (threat model D-10): whoever drafted a version cannot approve it."""
    from tests.factories import make_user

    lead = make_user(
        db, setup.facility.clinic, ["facility_admin", "clinician"], ["clinician_approver"]
    )
    db.commit()
    author = make_client(lead)
    version_id = _new_version(author, setup.questionnaire.id).json()["id"]
    url = f"/api/v1/questionnaire-versions/{version_id}/approve"

    refused = author.post(url)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "same_person_not_allowed"
    db.expire_all()
    assert db.get(QuestionnaireVersion, uuid.UUID(version_id)).status == "draft"

    approved = make_client(setup.facility.approver).post(url)
    assert approved.status_code == 200, approved.text
    assert approved.json()["approved_by_name"] == setup.facility.approver.full_name
