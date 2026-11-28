"""Safety Rules (create / approve / retire) and Safety Alerts (list, summary, lifecycle)."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import AuditEvent, SafetyAlert, SafetyRule
from app.services import safety_rules
from app.services.clock import utcnow
from tests.factories import make_facility
from tests.intake_helpers import accept_consent, answer, make_intake, start_ok

PATIENT_TEXT = {"en": "Please go to the nursing station now.", "hi": "कृपया अभी नर्सिंग स्टेशन पर जाएँ।"}
STAFF_TEXT = {"en": "Go to the patient now.", "hi": "अभी मरीज़ के पास जाएँ।"}


@pytest.fixture(autouse=True)
def draft_hooks(monkeypatch):
    monkeypatch.setattr("app.services.drafts.on_intake_submitted", lambda *a, **k: None)
    monkeypatch.setattr("app.services.drafts.on_answers_changed", lambda *a, **k: None)


@pytest.fixture
def setup(db, facility):
    return make_intake(db, facility)


def _rule_body(**overrides):
    body = {
        "name": "Chest pain now",
        "condition": {"question_id": "q_urgent", "op": "includes", "value": "chest_pain"},
        "patient_instruction": dict(PATIENT_TEXT),
        "staff_instruction": dict(STAFF_TEXT),
    }
    body.update(overrides)
    return body


# ---------------------------------------------------------------------------
# Safety rules
# ---------------------------------------------------------------------------


def test_create_rule_is_placeholder_with_next_version(make_client, setup):
    admin = make_client(setup.facility.admin)
    created = admin.post("/api/v1/safety-rules", json=_rule_body(rule_key="urgent_chest_pain"))
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "placeholder" and body["is_placeholder"] is True
    assert body["version_no"] == 2  # the helper's placeholder rule is version 1

    auto = admin.post("/api/v1/safety-rules", json=_rule_body(name="Severe Pain: now!"))
    assert auto.json()["rule_key"] == "severe_pain_now" and auto.json()["version_no"] == 1

    assert (
        make_client(setup.facility.approver)
        .post("/api/v1/safety-rules", json=_rule_body())
        .status_code
        == 403
    )


@pytest.mark.parametrize(
    "text",
    [
        {"en": "You are safe, please wait.", "hi": "कृपया प्रतीक्षा करें।"},
        {"en": "No need to worry.", "hi": "कृपया प्रतीक्षा करें।"},
        {"en": "This is nothing serious.", "hi": "कृपया प्रतीक्षा करें।"},
        {"en": "It is not an emergency.", "hi": "कृपया प्रतीक्षा करें।"},
        {"en": "Stay seated, staff are coming.", "hi": "कृपया प्रतीक्षा करें।"},
        {"en": "Please go to the nursing station.", "hi": "चिंता न करें, आप सुरक्षित हैं।"},
    ],
)
def test_rule_creation_refuses_reassurance(make_client, setup, text):
    response = make_client(setup.facility.admin).post(
        "/api/v1/safety-rules", json=_rule_body(patient_instruction=text)
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_rule"


@pytest.mark.parametrize(
    "condition",
    [
        {"question_id": "q_urgent", "op": "greater_than", "value": 3},
        {"question_id": "q_urgent", "op": "includes"},
        {"question_id": "q_meds_any", "op": "is_yes", "value": "yes"},
        {"op": "equals", "value": "x"},
        {"question_id": "q_urgent", "op": "equals", "value": "x", "extra": 1},
    ],
)
def test_rule_creation_validates_condition(make_client, setup, condition):
    response = make_client(setup.facility.admin).post(
        "/api/v1/safety-rules", json=_rule_body(condition=condition)
    )
    assert response.status_code == 422


def test_rule_needs_instructions_in_every_language(make_client, setup):
    response = make_client(setup.facility.admin).post(
        "/api/v1/safety-rules", json=_rule_body(staff_instruction={"en": "Go now."})
    )
    assert response.status_code == 422


def test_approve_retires_older_approved_version(make_client, setup, db):
    admin = make_client(setup.facility.admin)
    approver = make_client(setup.facility.approver)
    old_rule = setup.rules[0]  # urgent_chest_pain v1 (placeholder)
    assert approver.post(f"/api/v1/safety-rules/{old_rule.id}/approve").status_code == 200
    new_id = admin.post("/api/v1/safety-rules", json=_rule_body(rule_key=old_rule.rule_key)).json()[
        "id"
    ]
    url = f"/api/v1/safety-rules/{new_id}/approve"

    assert admin.post(url).status_code == 403
    assert make_client(setup.facility.clinician).post(url).status_code == 403
    approved = approver.post(url)

    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["approved_by_name"] == setup.facility.approver.full_name
    db.expire_all()
    assert db.get(SafetyRule, old_rule.id).status == "retired"
    assert approver.post(url).status_code == 409


def test_retire_rule_admin_only(make_client, setup, db):
    rule = setup.rules[1]
    url = f"/api/v1/safety-rules/{rule.id}/retire"
    assert make_client(setup.facility.approver).post(url).status_code == 403
    response = make_client(setup.facility.admin).post(url)
    assert response.status_code == 200 and response.json()["status"] == "retired"
    assert make_client(setup.facility.admin).post(url).status_code == 409
    other = make_facility(db)
    assert (
        make_client(other.admin)
        .post(f"/api/v1/safety-rules/{setup.rules[2].id}/retire")
        .status_code
        == 404
    )


def test_list_rules(make_client, setup):
    response = make_client(setup.facility.clinician).get("/api/v1/safety-rules")
    assert response.status_code == 200
    assert len(response.json()["items"]) == 4
    assert all(item["is_placeholder"] for item in response.json()["items"])
    assert make_client(setup.facility.staff).get("/api/v1/safety-rules").status_code == 403


def test_approved_rule_is_active_without_demo_mode(make_client, setup, db, db_settings):
    db_settings.demo_mode = False
    make_client(setup.facility.approver).post(f"/api/v1/safety-rules/{setup.rules[0].id}/approve")
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)

    response = answer(client, headers, "q_urgent", {"choices": ["chest_pain", "breathing"]})

    instructions = response.json()["safety_instructions"]
    assert [i["rule_id"] for i in instructions] == [str(setup.rules[0].id)]
    assert instructions[0]["is_placeholder"] is False


def test_active_rules_prefer_approved_over_placeholder(db, setup, db_settings):
    rule = setup.rules[0]
    newer = SafetyRule(
        id=uuid.uuid4(),
        clinic_id=rule.clinic_id,
        rule_key=rule.rule_key,
        version_no=2,
        name=rule.name,
        status="approved",
        condition=rule.condition,
        patient_instruction=rule.patient_instruction,
        staff_instruction=rule.staff_instruction,
    )
    db.add(newer)
    db.commit()
    active = safety_rules.active_rules(db, rule.clinic_id, db_settings)
    chest = [r for r in active if r.rule_key == rule.rule_key]
    assert [r.id for r in chest] == [newer.id]


# ---------------------------------------------------------------------------
# Safety alerts
# ---------------------------------------------------------------------------


def _fire_alert(make_client, setup, choices=("chest_pain",)):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    response = answer(client, headers, "q_urgent", {"choices": list(choices)})
    assert response.status_code == 200
    return client, headers


def test_alert_list_shows_rule_trigger_and_location(make_client, setup):
    _fire_alert(make_client, setup)
    response = make_client(setup.facility.staff).get("/api/v1/alerts")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1 and body["page"] == 1
    item = body["items"][0]
    assert item["kind"] == "rule" and item["status"] == "open"
    assert item["token_number"] == setup.encounter.token_number
    assert item["patient_name"] == setup.patient.full_name
    assert item["location"] == "Kiosk"
    assert item["rule"]["is_placeholder"] is True
    assert item["trigger"] == {
        "question_id": "q_urgent",
        "question_text": "Do you have any of these right now?",
        "answer_display": "Chest pain",
        "superseded": False,
    }
    assert "PLACEHOLDER" in item["staff_instruction"]["en"]
    assert item["escalation_level"] == 0


def test_alert_permissions(make_client, setup, db):
    _fire_alert(make_client, setup)
    from tests.factories import make_user

    plain_staff = make_user(db, setup.facility.clinic, ["registration_staff"])
    db.commit()
    assert make_client(plain_staff).get("/api/v1/alerts").status_code == 403
    assert make_client(setup.facility.tech).get("/api/v1/alerts").status_code == 403
    assert make_client(setup.facility.admin).get("/api/v1/alerts").status_code == 200
    assert make_client(setup.facility.clinician).get("/api/v1/alerts").status_code == 200

    # Alert counts stay hidden; the on-duty responder count is shared so every screen can
    # warn when nobody would receive an alert.
    summary = make_client(plain_staff).get("/api/v1/alerts/summary").json()
    assert summary["open"] == 0 and summary["active"] == 0
    assert summary["responders_online"] >= 1  # setup.facility.staff signed in to fire the alert

    alert_id = make_client(setup.facility.admin).get("/api/v1/alerts").json()["items"][0]["id"]
    # Facility admins may view but not act on alerts.
    assert (
        make_client(setup.facility.admin).post(f"/api/v1/alerts/{alert_id}/acknowledge").status_code
        == 403
    )
    assert (
        make_client(plain_staff).post(f"/api/v1/alerts/{alert_id}/acknowledge").status_code == 403
    )


def test_alert_lifecycle_order(make_client, setup, db):
    _fire_alert(make_client, setup)
    responder = make_client(setup.facility.staff)
    clinician = make_client(setup.facility.clinician)
    alert_id = responder.get("/api/v1/alerts").json()["items"][0]["id"]
    base = f"/api/v1/alerts/{alert_id}"

    assert responder.post(f"{base}/attend").status_code == 409  # must acknowledge first
    assert responder.post(f"{base}/resolve", json={"action_note": "Seen"}).status_code == 409
    acked = responder.post(f"{base}/acknowledge")
    assert acked.status_code == 200
    assert acked.json()["acknowledged_by_name"] == setup.facility.staff.full_name
    assert clinician.post(f"{base}/acknowledge").status_code == 409  # acknowledge twice
    attended = clinician.post(f"{base}/attend")
    assert attended.status_code == 200 and attended.json()["status"] == "attended"
    assert clinician.post(f"{base}/resolve", json={}).status_code == 422
    assert clinician.post(f"{base}/resolve", json={"action_note": "ok"}).status_code == 422
    resolved = clinician.post(
        f"{base}/resolve", json={"action_note": "Patient taken to the emergency bay"}
    )
    assert resolved.status_code == 200
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["resolved_by_name"] == setup.facility.clinician.full_name
    assert clinician.post(f"{base}/attend").status_code == 409

    assert responder.get("/api/v1/alerts").json()["total"] == 0
    assert responder.get("/api/v1/alerts?status=resolved").json()["total"] == 1
    assert responder.get("/api/v1/alerts?status=all").json()["total"] == 1
    assert responder.get("/api/v1/alerts?status=bogus").status_code == 422

    db.expire_all()
    actions = [
        e.action
        for e in db.scalars(
            select(AuditEvent)
            .where(AuditEvent.clinic_id == setup.facility.clinic.id)
            .where(AuditEvent.action.like("alert.%"))
            .order_by(AuditEvent.created_at)
        )
    ]
    assert actions == ["alert.raised", "alert.acknowledge", "alert.attend", "alert.resolve"]


def test_resolve_allowed_from_acknowledged(make_client, setup):
    _fire_alert(make_client, setup)
    responder = make_client(setup.facility.staff)
    alert_id = responder.get("/api/v1/alerts").json()["items"][0]["id"]
    responder.post(f"/api/v1/alerts/{alert_id}/acknowledge")
    response = responder.post(
        f"/api/v1/alerts/{alert_id}/resolve", json={"action_note": "Patient was attended at desk"}
    )
    assert response.status_code == 200


def test_resolved_alert_allows_a_new_one_for_same_rule(make_client, setup, db):
    client, headers = _fire_alert(make_client, setup)
    responder = make_client(setup.facility.staff)
    alert_id = responder.get("/api/v1/alerts").json()["items"][0]["id"]
    responder.post(f"/api/v1/alerts/{alert_id}/acknowledge")
    responder.post(f"/api/v1/alerts/{alert_id}/resolve", json={"action_note": "Handled now"})

    answer(client, headers, "q_urgent", {"choices": ["none"]})
    answer(client, headers, "q_urgent", {"choices": ["chest_pain"]})

    assert responder.get("/api/v1/alerts").json()["total"] == 1


def test_alerts_are_facility_scoped(make_client, setup, db):
    _fire_alert(make_client, setup)
    alert_id = make_client(setup.facility.staff).get("/api/v1/alerts").json()["items"][0]["id"]
    other = make_facility(db)
    other_client = make_client(other.staff)
    assert other_client.get("/api/v1/alerts").json()["total"] == 0
    assert other_client.post(f"/api/v1/alerts/{alert_id}/acknowledge").status_code == 404
    assert (
        make_client(setup.facility.staff)
        .post(f"/api/v1/alerts/{uuid.uuid4()}/acknowledge")
        .status_code
        == 404
    )


def test_alert_list_filters_by_department(make_client, setup):
    _fire_alert(make_client, setup)
    responder = make_client(setup.facility.staff)
    dept = setup.facility.department.id
    assert responder.get(f"/api/v1/alerts?department_id={dept}").json()["total"] == 1
    assert responder.get(f"/api/v1/alerts?department_id={uuid.uuid4()}").json()["total"] == 0


def test_manual_alert(make_client, setup, db):
    staff = make_client(setup.facility.staff)
    url = f"/api/v1/encounters/{setup.encounter.id}/alerts"
    response = staff.post(url, json={"reason": "Patient looks very pale in the waiting hall"})

    assert response.status_code == 201, response.text
    item = response.json()
    assert item["kind"] == "manual" and item["status"] == "open"
    assert item["rule"] is None and item["trigger"] is None
    assert item["raised_by_name"] == setup.facility.staff.full_name
    assert item["location"] == "Unknown"
    assert staff.post(url, json={"reason": "x"}).status_code == 422
    assert (
        make_client(setup.facility.tech).post(url, json={"reason": "Pale patient"}).status_code
        == 403
    )
    other = make_facility(db)
    assert make_client(other.staff).post(url, json={"reason": "Pale patient"}).status_code == 404
    db.expire_all()
    event = db.scalar(
        select(AuditEvent).where(
            AuditEvent.clinic_id == setup.facility.clinic.id, AuditEvent.action == "alert.raised"
        )
    )
    assert "pale" not in str(event.details).lower()


def test_escalation_level_computed_on_read(make_client, setup, db):
    _fire_alert(make_client, setup)
    db.expire_all()
    alert = db.scalar(select(SafetyAlert).where(SafetyAlert.encounter_id == setup.encounter.id))
    alert.created_at = utcnow() - timedelta(minutes=5, seconds=10)
    db.commit()

    item = make_client(setup.facility.staff).get("/api/v1/alerts").json()["items"][0]

    assert item["escalation_level"] == 2
    db.expire_all()
    stored = db.get(SafetyAlert, alert.id)
    assert stored.escalation_level == 2 and stored.last_escalated_at is not None


def test_active_alerts_order_open_first(make_client, setup, db):
    _fire_alert(make_client, setup, choices=("chest_pain", "breathing"))
    responder = make_client(setup.facility.staff)
    items = responder.get("/api/v1/alerts").json()["items"]
    responder.post(f"/api/v1/alerts/{items[0]['id']}/acknowledge")
    statuses = [i["status"] for i in responder.get("/api/v1/alerts").json()["items"]]
    assert statuses == ["open", "acknowledged"]


def test_alert_summary_counts_and_responders(make_client, setup, db):
    _fire_alert(make_client, setup, choices=("chest_pain", "breathing"))
    responder = make_client(setup.facility.staff)  # alert_responder, signed in now
    alert_id = responder.get("/api/v1/alerts").json()["items"][0]["id"]
    responder.post(f"/api/v1/alerts/{alert_id}/acknowledge")

    summary = responder.get("/api/v1/alerts/summary").json()

    assert summary["open"] == 1 and summary["active"] == 2
    assert summary["responders_online"] >= 1
    db.expire_all()
    assert (
        safety_rules.responders_online(db, setup.facility.clinic.id) == summary["responders_online"]
    )


def test_reassurance_check_unit():
    assert safety_rules.reassurance_problem({"en": "You're fine"})
    assert safety_rules.reassurance_problem({"en": "Please go to the nursing station now."}) is None


def test_author_cannot_approve_own_rule(make_client, setup, db):
    """Four-eyes (threat model D-10): whoever created a rule cannot approve it."""
    from tests.factories import make_user

    lead = make_user(
        db, setup.facility.clinic, ["facility_admin", "clinician"], ["clinician_approver"]
    )
    db.commit()
    author = make_client(lead)
    created = author.post("/api/v1/safety-rules", json=_rule_body(rule_key="four_eyes_rule"))
    assert created.status_code == 201, created.text
    url = f"/api/v1/safety-rules/{created.json()['id']}/approve"

    refused = author.post(url)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "same_person_not_allowed"
    db.expire_all()
    assert db.get(SafetyRule, uuid.UUID(created.json()["id"])).status == "placeholder"

    approved = make_client(setup.facility.approver).post(url)
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved"
