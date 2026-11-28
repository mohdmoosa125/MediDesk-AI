"""Review queue, review page, versions, AI retry, approve / reject / follow-up."""

import copy
import json
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError

from app.models import (
    AuditEvent,
    ClinicalReview,
    Encounter,
    IntakeAnswer,
    IntakeReport,
    ReportVersion,
    UserSession,
)
from app.models.constants import AWAITING_REVIEW, CLINICIAN
from app.services import drafts, intake_service, report_service
from app.services.clock import utcnow
from tests.factories import PASSWORD, make_department, make_facility, make_user
from tests.report_helpers import DEFAULT_ANSWERS, answer_id, make_submitted_encounter


@pytest.fixture
def reviewed_case(db, facility, db_settings):
    """A submitted encounter with Basic (v1) + AI (v2) report."""
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, db_settings)
    db.expire_all()
    report = db.scalar(select(IntakeReport).where(IntakeReport.encounter_id == encounter.id))
    return encounter, report


def _open(client, encounter):
    response = client.get(f"/api/v1/encounters/{encounter.id}/review")
    assert response.status_code == 200, response.text
    return response.json()


def _approve(client, review, **overrides):
    body = {
        "version_id": review["report"]["current_version"]["id"],
        "identity_confirmed": True,
        "content_checked": True,
    }
    body.update(overrides)
    return client.post(f"/api/v1/reports/{review['report']['id']}/approve", json=body)


# ---------------------------------------------------------------------------
# Queue
# ---------------------------------------------------------------------------


def test_review_queue_is_scoped_to_facility_and_departments(db, facility, db_settings, make_client):
    mine = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, mine, db_settings)
    other_dept = make_department(db, facility.clinic, name="Orthopaedics OPD")
    elsewhere = make_submitted_encounter(db, facility, department=other_dept)
    drafts.on_intake_submitted(db, elsewhere, db_settings)
    other_facility = make_facility(db)
    foreign = make_submitted_encounter(db, other_facility)
    drafts.on_intake_submitted(db, foreign, db_settings)
    all_departments = make_user(db, facility.clinic, [CLINICIAN])
    db.commit()

    scoped = make_client(facility.clinician).get("/api/v1/reviews").json()
    unscoped = make_client(all_departments).get("/api/v1/reviews").json()

    assert [i["encounter_id"] for i in scoped["items"]] == [str(mine.id)]
    item = scoped["items"][0]
    assert item["report"]["status"] == "draft"
    assert item["report"]["draft_kind"] == "ai"
    assert item["report"]["version_no"] == 2
    assert item["patient"]["patient_number"] and item["submitted_at"]
    assert {i["encounter_id"] for i in unscoped["items"]} == {str(mine.id), str(elsewhere.id)}
    assert unscoped["total"] == 2


def test_only_clinicians_use_the_review_queue(facility, make_client):
    assert make_client(facility.staff).get("/api/v1/reviews").status_code == 403
    assert make_client(facility.admin).get("/api/v1/reviews").status_code == 403
    assert make_client(facility.tech).get("/api/v1/reviews").status_code == 403
    assert make_client().get("/api/v1/reviews").status_code == 401


# ---------------------------------------------------------------------------
# Review page
# ---------------------------------------------------------------------------


def test_opening_review_sets_review_in_progress(db, facility, reviewed_case, make_client):
    encounter, report = reviewed_case
    client = make_client(facility.clinician)

    review = _open(client, encounter)

    assert review["encounter"]["status"] == "review_in_progress"
    assert review["report"]["status"] == "draft"
    assert review["report"]["current_version"]["version_no"] == 2
    assert review["report"]["current_version"]["source_draft_kind"] == "ai"
    assert review["report"]["current_version"]["content"]["draft_kind"] == "ai"
    assert [v["version_no"] for v in review["report"]["versions"]] == [2, 1]
    assert review["newer_ai_draft"] is None
    assert len(review["answers"]) == 12
    first = review["answers"][0]
    assert set(first) >= {"answer_id", "question_text", "answer_state", "superseded", "voided"}
    assert review["questionnaire"]["is_sample"] is True
    assert review["patient"]["uhid"] and review["intake"]["channel"] == "kiosk"
    db.expire_all()
    assert db.get(IntakeReport, report.id).opened_by_clinician_at is not None
    assert db.get(Encounter, encounter.id).status == "review_in_progress"
    assert db.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "report.view", AuditEvent.target_id == str(report.id)
        )
    )


def test_review_of_other_facility_is_404(db, facility, reviewed_case, make_client):
    encounter, _report = reviewed_case
    outsider = make_facility(db)
    response = make_client(outsider.clinician).get(f"/api/v1/encounters/{encounter.id}/review")
    assert response.status_code == 404


def test_registration_staff_never_see_drafts(facility, reviewed_case, make_client):
    encounter, _report = reviewed_case
    response = make_client(facility.staff).get(f"/api/v1/encounters/{encounter.id}/review")
    assert response.status_code == 403


# ---------------------------------------------------------------------------
# Versions
# ---------------------------------------------------------------------------


def test_edit_creates_clinician_version_and_rejects_stale_base(
    db, facility, reviewed_case, make_client
):
    encounter, report = reviewed_case
    client = make_client(facility.clinician)
    review = _open(client, encounter)
    current = review["report"]["current_version"]
    content = copy.deepcopy(current["content"])
    content["fields"]["chief_concern"]["text"] = "Headache for three days, worse today"
    content["fields"]["other"].append(
        {
            "id": "c-1",
            "text": "Accompanied by daughter",
            "quote": None,
            "source_answer_ids": [],
            "source_question_ids": [],
            "origin": "patient",  # forced to clinician by the server
            "marked_incorrect": False,
        }
    )
    content["fields"]["medications"][1]["marked_incorrect"] = True
    content["clinician_note"] = "Patient also mentioned poor sleep."

    response = client.post(
        f"/api/v1/reports/{report.id}/versions",
        json={"base_version_id": current["id"], "content": content},
    )

    assert response.status_code == 200, response.text
    saved = response.json()["current_version"]
    assert saved["version_no"] == 3
    fields = saved["content"]["fields"]
    assert fields["chief_concern"]["origin"] == "clinician"
    assert fields["other"][-1]["origin"] == "clinician"
    assert fields["medications"][1]["marked_incorrect"] is True
    assert fields["medications"][2]["origin"] == "patient"  # untouched stays patient
    assert saved["content"]["draft_kind"] == "ai"

    stale = client.post(
        f"/api/v1/reports/{report.id}/versions",
        json={"base_version_id": current["id"], "content": content},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "stale"


def test_edit_refuses_unknown_answers_and_extra_fields(db, facility, reviewed_case, make_client):
    encounter, report = reviewed_case
    client = make_client(facility.clinician)
    current = _open(client, encounter)["report"]["current_version"]
    content = copy.deepcopy(current["content"])
    content["fields"]["chief_concern"]["source_answer_ids"] = [str(uuid.uuid4())]
    response = client.post(
        f"/api/v1/reports/{report.id}/versions",
        json={"base_version_id": current["id"], "content": content},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "unknown_answer_id"

    extra = copy.deepcopy(current["content"])
    extra["diagnosis"] = "x"
    response = client.post(
        f"/api/v1/reports/{report.id}/versions",
        json={"base_version_id": current["id"], "content": extra},
    )
    assert response.status_code == 422


def test_retry_while_open_offers_newer_draft_and_use_draft_switches(
    db, facility, db_settings, make_client
):
    disabled = db_settings.model_copy(update={"ai_provider": "disabled"})
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, disabled)
    client = make_client(facility.clinician)
    review = _open(client, encounter)
    assert review["report"]["current_version"]["content"]["draft_kind"] == "basic"

    retry = client.post(f"/api/v1/encounters/{encounter.id}/drafts/retry")

    assert retry.status_code == 200, retry.text
    body = retry.json()
    assert body["outcome"] == "ok" and body["draft"]["kind"] == "ai"
    review = _open(client, encounter)
    # The opened report is not replaced automatically.
    assert review["report"]["current_version"]["version_no"] == 1
    assert review["newer_ai_draft"]["id"] == body["draft"]["id"]

    switched = client.post(
        f"/api/v1/reports/{review['report']['id']}/use-draft",
        json={"draft_id": body["draft"]["id"]},
    )
    assert switched.status_code == 200, switched.text
    assert switched.json()["current_version"]["content"]["draft_kind"] == "ai"
    review = _open(client, encounter)
    assert review["report"]["current_version"]["source_draft_kind"] == "ai"
    assert review["newer_ai_draft"] is None


# ---------------------------------------------------------------------------
# Approval
# ---------------------------------------------------------------------------


def test_approve_happy_path(db, facility, reviewed_case, make_client):
    encounter, report = reviewed_case
    client = make_client(facility.clinician)
    review = _open(client, encounter)

    response = _approve(client, review)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "approved"
    db.expire_all()
    stored = db.get(IntakeReport, report.id)
    assert stored.approved_version_id == stored.current_version_id
    assert db.get(Encounter, encounter.id).status == "reviewed"
    decision = db.scalar(select(ClinicalReview).where(ClinicalReview.report_id == report.id))
    assert decision.decision == "approve" and decision.identity_confirmed is True
    assert decision.clinician_id == facility.clinician.id
    event = db.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "report.approve", AuditEvent.target_id == str(report.id)
        )
    )
    version = db.get(ReportVersion, stored.approved_version_id)
    assert decision.content_sha256 == report_service.content_sha256(version.content)
    assert decision.alerts_acknowledged is False and decision.mfa_verified is False
    assert event.details == {
        "version_no": 2,
        "identity_confirmed": True,
        "fingerprint": decision.content_sha256[:16],
        "unresolved_alerts": 0,
        "alerts_acknowledged": False,
        "mfa_verified": False,
    }
    # Approved reports are locked against edits.
    again = _approve(client, review)
    assert again.status_code == 409


def test_approval_refused_for_non_clinicians(facility, reviewed_case, make_client):
    encounter, report = reviewed_case
    review = _open(make_client(facility.clinician), encounter)
    for user in (facility.admin, facility.staff, facility.tech):
        assert _approve(make_client(user), review).status_code == 403


def test_approval_requires_identity_confirmation(facility, reviewed_case, make_client):
    encounter, _report = reviewed_case
    client = make_client(facility.clinician)
    review = _open(client, encounter)

    for value in (False, None):
        body = {"version_id": review["report"]["current_version"]["id"]}
        if value is not None:
            body["identity_confirmed"] = value
        response = client.post(f"/api/v1/reports/{review['report']['id']}/approve", json=body)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "identity_not_confirmed"


def test_approval_of_a_stale_version_is_refused(facility, reviewed_case, make_client):
    encounter, _report = reviewed_case
    client = make_client(facility.clinician)
    review = _open(client, encounter)
    older = review["report"]["versions"][-1]["id"]

    response = _approve(client, review, version_id=older)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "stale"


def test_approval_needs_recent_authentication(db, facility, reviewed_case, make_client):
    encounter, _report = reviewed_case
    client = make_client(facility.clinician)
    review = _open(client, encounter)
    session = db.scalar(select(UserSession).where(UserSession.user_id == facility.clinician.id))
    session.authenticated_at = utcnow() - timedelta(minutes=121)
    db.commit()

    response = _approve(client, review)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "reauth_required"

    assert (
        client.post("/api/v1/auth/reauthenticate", json={"password": PASSWORD}).status_code == 200
    )
    assert _approve(client, review).status_code == 200


def test_there_is_no_bulk_approve(facility, make_client):
    client = make_client(facility.clinician)
    assert client.post("/api/v1/reports/approve", json={}).status_code in (404, 405)
    assert client.post("/api/v1/reviews/approve", json={}).status_code in (404, 405)


# ---------------------------------------------------------------------------
# Reject, follow-up, re-review
# ---------------------------------------------------------------------------


def test_reject_moves_visit_to_staff_assistance(db, facility, reviewed_case, make_client):
    encounter, report = reviewed_case
    client = make_client(facility.clinician)
    _open(client, encounter)

    short = client.post(f"/api/v1/reports/{report.id}/reject", json={"reason": "  x "})
    assert short.status_code == 422
    response = client.post(
        f"/api/v1/reports/{report.id}/reject", json={"reason": "Answers belong to another patient"}
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "rejected"
    db.expire_all()
    assert db.get(Encounter, encounter.id).status == "needs_staff_assistance"
    review = db.scalar(select(ClinicalReview).where(ClinicalReview.report_id == report.id))
    assert review.decision == "reject"
    event = db.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "report.reject", AuditEvent.target_id == str(report.id)
        )
    )
    assert "another patient" not in str(event.details)


def test_follow_up_keeps_report_as_draft(db, facility, reviewed_case, make_client):
    encounter, report = reviewed_case
    client = make_client(facility.clinician)
    _open(client, encounter)

    response = client.post(
        f"/api/v1/reports/{report.id}/follow-up",
        json={"reason": "Please confirm the medicine names with the patient"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "draft"
    db.expire_all()
    assert db.get(Encounter, encounter.id).status == "needs_staff_assistance"
    decision = db.scalar(select(ClinicalReview).where(ClinicalReview.report_id == report.id))
    assert decision.decision == "request_staff_follow_up"


def test_changed_answers_after_approval_need_rereview(
    db, facility, reviewed_case, db_settings, make_client
):
    encounter, report = reviewed_case
    client = make_client(facility.clinician)
    review = _open(client, encounter)
    assert _approve(client, review).status_code == 200
    assert answer_id(db, encounter, "q_meds")

    db.expire_all()
    drafts.on_answers_changed(db, db.get(Encounter, encounter.id), db_settings)

    queue = client.get("/api/v1/reviews").json()
    item = next(i for i in queue["items"] if i["encounter_id"] == str(encounter.id))
    assert item["report"]["status"] == "needs_rereview"
    db.expire_all()
    assert db.get(Encounter, encounter.id).status == AWAITING_REVIEW
    # Re-open and approve again.
    review = _open(client, encounter)
    assert review["encounter"]["status"] == "review_in_progress"
    assert _approve(client, review).status_code == 200


# ---------------------------------------------------------------------------
# v2: stronger approval (alerts acknowledgement, two-step step-up, content hash, history)
# ---------------------------------------------------------------------------


def _manual_alert(db, facility, encounter, status="open"):
    from app.models import SafetyAlert

    alert = SafetyAlert(
        id=uuid.uuid4(),
        clinic_id=facility.clinic.id,
        encounter_id=encounter.id,
        kind="manual",
        reason="Synthetic manual alert",
        status=status,
        raised_by_id=facility.staff.id,
    )
    db.add(alert)
    db.commit()
    return alert


def _session_of(db, user):
    return db.scalar(
        select(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .order_by(UserSession.created_at.desc())
        .limit(1)
    )


def _system_messages(db, encounter):
    from app.models import EncounterMessage

    db.expire_all()
    return db.scalars(
        select(EncounterMessage)
        .where(EncounterMessage.encounter_id == encounter.id, EncounterMessage.kind == "system")
        .order_by(EncounterMessage.created_at)
    ).all()


def test_unresolved_alerts_must_be_acknowledged(db, facility, reviewed_case, make_client):
    encounter, report = reviewed_case
    _manual_alert(db, facility, encounter, status="resolved")  # resolved: does not count
    alert = _manual_alert(db, facility, encounter, status="acknowledged")
    client = make_client(facility.clinician)
    review = _open(client, encounter)
    assert review["unresolved_alerts_count"] == 1

    refused = _approve(client, review)
    assert refused.status_code == 422
    error = refused.json()["error"]
    assert error["code"] == "alerts_not_acknowledged"
    assert error["details"] == [
        {"id": str(alert.id), "kind": "manual", "rule_name": None, "status": "acknowledged"}
    ]
    assert _approve(client, review, alerts_acknowledged=False).status_code == 422

    ok = _approve(client, review, alerts_acknowledged=True)
    assert ok.status_code == 200, ok.text
    db.expire_all()
    decision = db.scalar(select(ClinicalReview).where(ClinicalReview.report_id == report.id))
    assert decision.alerts_acknowledged is True


def test_approval_without_alerts_needs_no_acknowledgement(db, facility, reviewed_case, make_client):
    encounter, _report = reviewed_case
    _manual_alert(db, facility, encounter, status="resolved")
    client = make_client(facility.clinician)
    assert _approve(client, _open(client, encounter)).status_code == 200


def test_approver_with_mfa_needs_a_recent_step_up(
    db, facility, reviewed_case, make_client, db_settings
):
    from tests.mfa_helpers import code_for, enable_mfa, sign_in_with_mfa

    encounter, report = reviewed_case
    user = facility.clinician
    secret, _ = enable_mfa(db, user, db_settings)
    client = sign_in_with_mfa(make_client, user, secret)
    review = _open(client, encounter)

    session = _session_of(db, user)
    session.mfa_verified_at = utcnow() - timedelta(minutes=db_settings.approval_mfa_minutes + 1)
    db.commit()
    missing = _approve(client, review)
    assert missing.status_code == 403
    assert missing.json()["error"]["code"] == "mfa_step_up_required"
    wrong = _approve(client, review, mfa_code="000000")
    assert wrong.status_code == 403
    assert wrong.json()["error"]["code"] == "mfa_step_up_required"
    db.expire_all()
    failures = db.scalars(
        select(AuditEvent).where(
            AuditEvent.actor_user_id == user.id, AuditEvent.action == "auth.mfa_failed"
        )
    ).all()
    assert [f.details["context"] for f in failures] == ["approval"]
    assert db.get(IntakeReport, report.id).status == "draft"

    ok = _approve(client, review, mfa_code=code_for(secret, 1))
    assert ok.status_code == 200, ok.text
    db.expire_all()
    decision = db.scalar(select(ClinicalReview).where(ClinicalReview.report_id == report.id))
    assert decision.mfa_verified is True
    assert utcnow() - db.get(UserSession, session.id).mfa_verified_at < timedelta(minutes=1)
    [item] = client.get(f"/api/v1/encounters/{encounter.id}/review").json()["approval_history"]
    assert item["auth_method"] == "password+mfa" and item["mfa_verified"] is True


def test_recent_sign_in_code_counts_as_step_up(
    db, facility, reviewed_case, make_client, db_settings
):
    from tests.mfa_helpers import enable_mfa, sign_in_with_mfa

    encounter, report = reviewed_case
    secret, _ = enable_mfa(db, facility.clinician, db_settings)
    client = sign_in_with_mfa(make_client, facility.clinician, secret)
    assert _approve(client, _open(client, encounter)).status_code == 200
    db.expire_all()
    decision = db.scalar(select(ClinicalReview).where(ClinicalReview.report_id == report.id))
    assert decision.mfa_verified is True


def test_identity_and_reauth_rules_still_come_first(
    db, facility, reviewed_case, make_client, db_settings
):
    encounter, _report = reviewed_case
    _manual_alert(db, facility, encounter)
    client = make_client(facility.clinician)
    review = _open(client, encounter)
    no_identity = _approve(client, review, identity_confirmed=False, alerts_acknowledged=True)
    assert no_identity.json()["error"]["code"] == "identity_not_confirmed"
    session = _session_of(db, facility.clinician)
    session.authenticated_at = utcnow() - timedelta(minutes=db_settings.approval_reauth_minutes + 1)
    db.commit()
    stale_auth = _approve(client, review, alerts_acknowledged=True)
    assert stale_auth.json()["error"]["code"] == "reauth_required"


def test_review_payload_has_history_alert_count_input_mode_and_job(
    db, facility, reviewed_case, make_client
):
    from app.models import Job

    encounter, report = reviewed_case
    client = make_client(facility.clinician)
    review = _open(client, encounter)
    assert review["approval_history"] == []
    assert review["unresolved_alerts_count"] == 0
    assert review["ai_job"] is None
    assert {a["input_mode"] for a in review["answers"]} == {"typed"}

    followed = client.post(
        f"/api/v1/reports/{report.id}/follow-up", json={"reason": "Check the medicine names"}
    )
    assert followed.status_code == 200
    db.add(
        Job(
            id=uuid.uuid4(),
            clinic_id=facility.clinic.id,
            kind="ai_draft",
            encounter_id=encounter.id,
            status="done",
            finished_at=utcnow(),
        )
    )
    db.commit()
    review = _open(client, encounter)
    assert review["ai_job"]["status"] == "done" and review["ai_job"]["updated_at"]
    [item] = review["approval_history"]
    assert item["decision"] == "request_staff_follow_up"
    assert item["reason"] == "Check the medicine names"
    assert item["clinician_name"] == facility.clinician.full_name
    assert item["version_no"] == 2
    assert item["content_sha256"] is None
    assert item["auth_method"] == "password"
    assert item["approval_kind"] is None
    assert item["server_time_utc"].endswith("Z")


def test_history_and_verify_after_approval(db, facility, reviewed_case, make_client):
    encounter, report = reviewed_case
    client = make_client(facility.clinician)
    assert _approve(client, _open(client, encounter)).status_code == 200
    db.expire_all()
    decision = db.scalar(select(ClinicalReview).where(ClinicalReview.report_id == report.id))
    digest = decision.content_sha256
    assert len(digest) == 64

    [item] = client.get(f"/api/v1/encounters/{encounter.id}/review").json()["approval_history"]
    assert item["decision"] == "approve"
    assert item["content_sha256"] == digest
    assert item["mfa_verified"] is False and item["alerts_acknowledged"] is False
    assert item["approval_kind"] == "electronic"
    assert item["auth_method"] == "password"
    assert item["identity_confirmed"] is True

    for user in (facility.clinician, facility.staff, facility.admin):
        reader = make_client(user)
        for value in (digest[:16], digest, digest[:16].upper()):
            response = reader.get(f"/api/v1/reports/{report.id}/verify?fingerprint={value}")
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["match"] is True
            assert body["version_no"] == 2
            assert body["approver_name"] == facility.clinician.full_name
            assert body["approved_at"]
            assert body["content_sha256"] == digest
            assert body["auth_method"] == "password"
            assert body["approval_kind"] == "electronic"
            assert body["server_time_utc"].endswith("Z")
            assert body["current"] is True

    other = "f" * 16 if digest.startswith("0") else "0" * 16
    miss = client.get(f"/api/v1/reports/{report.id}/verify?fingerprint={other}").json()
    assert miss["match"] is False and miss["version_no"] is None
    assert miss["approver_name"] is None
    for bad in ("xyz", digest[:15], digest[:20]):
        response = client.get(f"/api/v1/reports/{report.id}/verify?fingerprint={bad}")
        assert response.status_code == 422
    tech = make_client(facility.tech)
    assert (
        tech.get(f"/api/v1/reports/{report.id}/verify?fingerprint={digest[:16]}").status_code == 403
    )
    outsider = make_client(make_facility(db).clinician)
    assert (
        outsider.get(f"/api/v1/reports/{report.id}/verify?fingerprint={digest[:16]}").status_code
        == 404
    )
    events = db.scalars(
        select(AuditEvent).where(
            AuditEvent.action == "report.verify", AuditEvent.target_id == str(report.id)
        )
    ).all()
    assert events and all(set(e.details) == {"match"} for e in events)


def test_verify_after_answers_changed_is_not_current(
    db, facility, reviewed_case, db_settings, make_client
):
    encounter, report = reviewed_case
    client = make_client(facility.clinician)
    assert _approve(client, _open(client, encounter)).status_code == 200
    db.expire_all()
    digest = db.scalar(
        select(ClinicalReview.content_sha256).where(ClinicalReview.report_id == report.id)
    )
    drafts.on_answers_changed(db, db.get(Encounter, encounter.id), db_settings)

    body = client.get(f"/api/v1/reports/{report.id}/verify?fingerprint={digest[:16]}").json()
    assert body["match"] is True and body["current"] is False


def test_content_hash_is_canonical_json():
    import hashlib
    import json

    content = {"b": [1, "दर्द"], "a": {"z": None, "y": True}}
    expected = hashlib.sha256(
        json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
    assert report_service.content_sha256(content) == expected
    reordered = {"a": {"y": True, "z": None}, "b": [1, "दर्द"]}
    assert report_service.content_sha256(reordered) == expected


def test_decisions_post_system_messages_without_patient_text(
    db, facility, db_settings, make_client
):
    client = make_client(facility.clinician)

    approved = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, approved, db_settings)
    assert _approve(client, _open(client, approved)).status_code == 200
    [message] = _system_messages(db, approved)
    assert message.body == f"Report version 2 approved by {facility.clinician.full_name}."
    assert message.author_user_id is None

    rejected = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, rejected, db_settings)
    review = _open(client, rejected)
    response = client.post(
        f"/api/v1/reports/{review['report']['id']}/reject",
        json={"reason": "Answers belong to another patient (Ramesh)"},
    )
    assert response.status_code == 200
    [message] = _system_messages(db, rejected)
    assert message.body == (
        f"Report version 2 rejected by {facility.clinician.full_name}. "
        "Reason recorded in the review."
    )

    followed = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, followed, db_settings)
    review = _open(client, followed)
    response = client.post(
        f"/api/v1/reports/{review['report']['id']}/follow-up",
        json={"reason": "Metformin dose unclear"},
    )
    assert response.status_code == 200
    [message] = _system_messages(db, followed)
    assert message.body == (
        f"Staff follow-up requested by {facility.clinician.full_name}. "
        "Reason recorded in the review."
    )
    for encounter in (approved, rejected, followed):
        for m in _system_messages(db, encounter):
            assert "Ramesh" not in m.body and "Metformin" not in m.body


def test_approval_requires_the_content_check(make_client, facility, db):
    """Medicines, allergies and missing/contradictory items must be confirmed as checked."""
    encounter = make_submitted_encounter(db, facility)
    client = make_client(facility.clinician)
    review = _open(client, encounter)
    body = {"version_id": review["report"]["current_version"]["id"], "identity_confirmed": True}
    response = client.post(f"/api/v1/reports/{review['report']['id']}/approve", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "content_check_required"
    body["content_checked"] = True
    assert (
        client.post(f"/api/v1/reports/{review['report']['id']}/approve", json=body).status_code
        == 200
    )
    decision = db.scalar(
        select(ClinicalReview).where(ClinicalReview.report_id == uuid.UUID(review["report"]["id"]))
    )
    assert decision.content_checked is True


# ---------------------------------------------------------------------------
# FX-Clinical: answers changed before / after approval (D-2) and the report row lock (D-12)
# ---------------------------------------------------------------------------


def _correct_via_api(client, db, encounter, question_id, text):
    response = client.post(
        f"/api/v1/encounters/{encounter.id}/answers/{answer_id(db, encounter, question_id)}"
        "/correct",
        json={
            "answer_state": "answered",
            "value": {"text": text},
            "reason": "Patient remembered at the desk",
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def _allergy_text(version: dict) -> str:
    return json.dumps(version["content"]["fields"]["allergies"])


def test_correction_before_approval_refuses_the_old_version(db, facility, db_settings, make_client):
    """Scenario S-24: "no allergies" corrected to penicillin before approval."""
    answers = copy.deepcopy(DEFAULT_ANSWERS)
    answers["q_allergy"] = {"text": "No known allergies"}
    encounter = make_submitted_encounter(db, facility, answers)
    drafts.on_intake_submitted(db, encounter, db_settings)
    clinician = make_client(facility.clinician)
    review = _open(clinician, encounter)
    old_version = review["report"]["current_version"]
    assert "No known allergies" in _allergy_text(old_version)

    _correct_via_api(make_client(facility.staff), db, encounter, "q_allergy", "Penicillin - rash")
    refused = _approve(clinician, review)

    assert refused.status_code == 409
    error = refused.json()["error"]
    assert error["code"] == "answers_changed" and "latest version" in error["message"]
    review = _open(clinician, encounter)
    current = review["report"]["current_version"]
    assert current["id"] != old_version["id"]
    assert current["content"]["label"] == drafts.ANSWERS_CHANGED_LABEL
    assert current["content"]["uncertain"][0]["question_ids"] == ["q_allergy"]
    assert "Penicillin" in _allergy_text(current)
    assert "No known allergies" not in _allergy_text(current)
    # The clinician had the report open: the fresh AI draft is only offered, never swapped in.
    assert review["newer_ai_draft"] is not None
    approved = _approve(clinician, review)
    assert approved.status_code == 200, approved.text
    db.expire_all()
    report = db.get(IntakeReport, uuid.UUID(review["report"]["id"]))
    assert str(report.approved_version_id) == current["id"]
    assert "Penicillin" in json.dumps(db.get(ReportVersion, report.approved_version_id).content)


def test_change_after_approval_needs_a_new_version(db, facility, reviewed_case, make_client):
    """Scenario S-25: the approved (now out-of-date) version cannot be approved again."""
    encounter, report = reviewed_case
    clinician = make_client(facility.clinician)
    review = _open(clinician, encounter)
    assert _approve(clinician, review).status_code == 200

    _correct_via_api(make_client(facility.staff), db, encounter, "q_meds", "Synthetic Losartan")

    db.expire_all()
    report = db.get(IntakeReport, report.id)
    assert report.status == "needs_rereview"
    assert report.current_version_id != report.approved_version_id
    assert db.get(Encounter, encounter.id).status == AWAITING_REVIEW
    again = _approve(clinician, review)
    assert again.status_code == 409 and again.json()["error"]["code"] == "answers_changed"
    review = _open(clinician, encounter)
    assert "Losartan" in json.dumps(review["report"]["current_version"]["content"])
    assert _approve(clinician, review).status_code == 200


def test_missed_answer_change_is_caught_by_review_and_approval(
    db, facility, reviewed_case, make_client
):
    """A late or corrected answer whose hook never ran: approval and edits of the older
    version are refused, and opening the review rebuilds the draft."""
    encounter, report = reviewed_case
    clinician = make_client(facility.clinician)
    review = _open(clinician, encounter)
    old = db.scalar(
        select(IntakeAnswer).where(
            IntakeAnswer.encounter_id == encounter.id,
            IntakeAnswer.question_id == "q_visits",
            IntakeAnswer.superseded_by_id.is_(None),
        )
    )
    intake_service.save_answer(
        db,
        encounter=db.get(Encounter, encounter.id),
        question_id="q_visits",
        answer_state="answered",
        value={"text": "Synthetic clinic visit last month"},
        language="en",
        channel="staff_assisted",
        intake_session_id=None,
        staff_id=facility.staff.id,
        correction_reason="Late answer",
        previous=old,
    )
    db.commit()

    refused = _approve(clinician, review)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "answers_changed"
    edit = clinician.post(
        f"/api/v1/reports/{report.id}/versions",
        json={
            "base_version_id": review["report"]["current_version"]["id"],
            "content": review["report"]["current_version"]["content"],
        },
    )
    assert edit.status_code == 409 and edit.json()["error"]["code"] == "answers_changed"

    review = _open(clinician, encounter)
    current = review["report"]["current_version"]
    assert current["content"]["label"] == drafts.ANSWERS_CHANGED_LABEL
    assert "q_visits" in current["content"]["uncertain"][0]["question_ids"]
    assert _approve(clinician, review).status_code == 200


def test_use_draft_refuses_a_draft_made_before_answers_changed(
    db, facility, db_settings, make_client
):
    disabled = db_settings.model_copy(update={"ai_provider": "disabled"})
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, disabled)
    clinician = make_client(facility.clinician)
    _open(clinician, encounter)
    old_draft = clinician.post(f"/api/v1/encounters/{encounter.id}/drafts/retry").json()["draft"]
    assert old_draft is not None

    _correct_via_api(make_client(facility.staff), db, encounter, "q_meds", "Synthetic Losartan")

    review = _open(clinician, encounter)
    assert review["newer_ai_draft"] is not None
    assert review["newer_ai_draft"]["id"] != old_draft["id"]
    refused = clinician.post(
        f"/api/v1/reports/{review['report']['id']}/use-draft", json={"draft_id": old_draft["id"]}
    )
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "answers_changed"
    fresh = clinician.post(
        f"/api/v1/reports/{review['report']['id']}/use-draft",
        json={"draft_id": review["newer_ai_draft"]["id"]},
    )
    assert fresh.status_code == 200, fresh.text
    assert "Losartan" in json.dumps(fresh.json()["current_version"]["content"])


def _row_is_locked(db_engine, report_id) -> bool:
    with db_engine.connect() as conn:
        try:
            conn.execute(
                text("SELECT id FROM intake_reports WHERE id = :id FOR UPDATE NOWAIT"),
                {"id": report_id},
            )
        except OperationalError:
            return True
        finally:
            conn.rollback()
    return False


def test_approval_holds_the_report_row_lock(
    db, db_engine, facility, reviewed_case, make_client, monkeypatch
):
    """D-12: a correction's report update cannot run in the middle of an approval."""
    encounter, report = reviewed_case
    client = make_client(facility.clinician)
    review = _open(client, encounter)
    seen = {}
    original = report_service._approval_step_up

    def spy(db_, current, code, settings):
        seen["locked"] = _row_is_locked(db_engine, report.id)
        return original(db_, current, code, settings)

    monkeypatch.setattr(report_service, "_approval_step_up", spy)

    assert _approve(client, review).status_code == 200
    assert seen["locked"] is True
    assert _row_is_locked(db_engine, report.id) is False
