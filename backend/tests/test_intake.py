"""Patient intake API: start, token checks, consent, answers, safety, help, submit, end,
staff-assisted start, and staff corrections / voids of Original Answers."""

import json
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import (
    AuditEvent,
    ConsentRecord,
    Encounter,
    EncounterStatusEvent,
    IntakeAnswer,
    IntakeSession,
    SafetyAlert,
)
from app.services.clock import local_today, utcnow
from tests.factories import make_facility
from tests.intake_helpers import (
    PATIENT_NAME,
    accept_consent,
    add_encounter_with_code,
    answer,
    expire_code,
    make_intake,
    start,
    start_ok,
)

CONCERN = "Synthetic headache for three days"


@pytest.fixture(autouse=True)
def draft_hooks(monkeypatch):
    calls = {"submitted": [], "changed": []}
    monkeypatch.setattr(
        "app.services.drafts.on_intake_submitted",
        lambda db, encounter, settings: calls["submitted"].append(encounter.id),
    )
    monkeypatch.setattr(
        "app.services.drafts.on_answers_changed",
        lambda db, encounter, settings: calls["changed"].append(encounter.id),
    )
    return calls


@pytest.fixture
def setup(db, facility):
    return make_intake(db, facility)


def _current_rows(db, encounter_id, question_id=None):
    db.expire_all()
    query = select(IntakeAnswer).where(
        IntakeAnswer.encounter_id == encounter_id,
        IntakeAnswer.superseded_by_id.is_(None),
        IntakeAnswer.voided_at.is_(None),
    )
    if question_id:
        query = query.where(IntakeAnswer.question_id == question_id)
    return db.scalars(query).all()


def _encounter_status(db, encounter_id):
    db.expire_all()
    return db.get(Encounter, encounter_id).status


def _actions(db, clinic_id):
    db.expire_all()
    return db.scalars(select(AuditEvent).where(AuditEvent.clinic_id == clinic_id)).all()


# ---------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------


def test_start_returns_token_and_session_view(make_client, setup, db):
    client = make_client()
    response = start(client, setup.code.lower(), channel="kiosk")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intake_token"]
    view = body["session"]
    assert view["patient"] == {
        "display_name": "Synthetic",
        "token_number": setup.encounter.token_number,
    }
    assert PATIENT_NAME not in response.text
    assert view["channel"] == "kiosk"
    assert view["consent"]["decision"] is None
    assert view["consent"]["notice"]["version_no"] == 1
    assert view["questionnaire"]["is_sample"] is True
    assert view["visible_question_ids"][0] == "q_urgent"
    assert view["next_question_id"] == "q_urgent"
    assert view["critical_question_ids"] == ["q_meds_any", "q_allergy_any"]
    assert len(view["safety_rules"]) == 4
    assert all(r["is_placeholder"] for r in view["safety_rules"])
    assert view["languages"] == ["en", "hi"]
    assert view["demo_mode"] is True
    assert _encounter_status(db, setup.encounter.id) == "intake_in_progress"
    db.expire_all()
    session = db.get(IntakeSession, setup.session.id)
    assert session.status == "active" and session.device_token_hash
    assert session.device_token_hash != body["intake_token"]
    start_event = [e for e in _actions(db, setup.facility.clinic.id) if e.action == "intake.start"]
    assert start_event and start_event[0].actor_type == "patient"


def test_wrong_code_and_wrong_year_get_identical_response(make_client, setup, db):
    client = make_client()
    wrong_code = start(client, "ZZZZZZ")
    wrong_year = start(client, setup.code, birth_year=1981)

    assert wrong_code.status_code == wrong_year.status_code == 400
    assert wrong_code.json()["error"]["message"] == wrong_year.json()["error"]["message"]
    assert wrong_code.json()["error"]["code"] == wrong_year.json()["error"]["code"]
    assert "Synthetic" not in wrong_year.text
    db.expire_all()
    assert db.get(IntakeSession, setup.session.id).identity_attempts == 1


def test_identity_attempts_lock_the_code(make_client, setup, db, db_settings):
    client = make_client()
    for _ in range(db_settings.max_identity_attempts):
        assert start(client, setup.code, birth_year=1900).status_code == 400
    db.expire_all()
    assert db.get(IntakeSession, setup.session.id).status == "cancelled"

    response = start(client, setup.code)
    assert response.status_code == 400


def test_minor_is_refused_and_sent_to_staff(make_client, db, facility):
    minor_year = local_today("Asia/Kolkata").year - 10
    setup = make_intake(db, facility, birth_year=minor_year)
    client = make_client()

    response = start(client, setup.code, birth_year=minor_year)

    assert response.status_code == 403
    assert response.json()["error"]["code"] == "staff_assist_required"
    assert "Synthetic" not in response.text


def test_code_in_use_is_refused(make_client, setup):
    start_ok(make_client(), setup)
    response = start(make_client(), setup.code)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "code_in_use"


def test_expired_code_is_refused(make_client, setup, db):
    expire_code(db, setup.session)
    response = start(make_client(), setup.code)
    assert response.status_code == 400
    assert (
        response.json()["error"]["message"] == "This code is not valid. Please ask staff for help."
    )


def test_token_missing_or_invalid_is_401(make_client, setup):
    client = make_client()
    assert client.get("/api/v1/intake/session").status_code == 401
    bad = client.get("/api/v1/intake/session", headers={"X-Intake-Token": "not-a-token"})
    assert bad.status_code == 401


def test_phone_session_expires_after_idle_time(make_client, setup, db, db_settings):
    client = make_client()
    headers = start_ok(client, setup, channel="patient_phone")
    db.expire_all()
    session = db.get(IntakeSession, setup.session.id)
    session.last_activity_at = utcnow() - timedelta(minutes=db_settings.phone_idle_minutes + 1)
    db.commit()

    response = client.get("/api/v1/intake/session", headers=headers)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "intake_expired"
    db.expire_all()
    assert db.get(IntakeSession, setup.session.id).status == "expired"
    assert _encounter_status(db, setup.encounter.id) == "waiting_for_intake"
    assert client.get("/api/v1/intake/session", headers=headers).status_code == 401


def test_session_past_expiry_is_401(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    expire_code(db, db.get(IntakeSession, setup.session.id))
    response = client.get("/api/v1/intake/session", headers=headers)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "intake_expired"


# ---------------------------------------------------------------------------
# Language and consent
# ---------------------------------------------------------------------------


def test_language_change(make_client, setup):
    client = make_client()
    headers = start_ok(client, setup)
    ok = client.post("/api/v1/intake/language", json={"language": "en"}, headers=headers)
    assert ok.status_code == 200 and ok.json()["language"] == "en"
    bad = client.post("/api/v1/intake/language", json={"language": "fr"}, headers=headers)
    assert bad.status_code == 422


def test_consent_accept_records_and_returns_view(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    view = accept_consent(client, headers, "hi")
    assert view["consent"]["decision"] == "accepted"
    assert view["language"] == "hi"
    db.expire_all()
    record = db.scalar(
        select(ConsentRecord).where(ConsentRecord.encounter_id == setup.encounter.id)
    )
    assert record.decision == "accepted" and record.privacy_notice_id == setup.notice.id
    assert record.channel == "kiosk" and record.staff_user_id is None


def test_consent_decline_moves_visit_to_manual_intake(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    response = client.post(
        "/api/v1/intake/consent", json={"decision": "declined", "language": "en"}, headers=headers
    )
    assert response.status_code == 200
    assert response.json() == {"status": "declined"}
    assert _encounter_status(db, setup.encounter.id) == "manual_intake"
    assert client.get("/api/v1/intake/session", headers=headers).status_code == 401
    events = [e for e in _actions(db, setup.facility.clinic.id) if e.action == "consent.recorded"]
    assert events[0].details["decision"] == "declined"


def test_consent_needs_a_published_notice(make_client, db, facility):
    setup = make_intake(db, facility, with_notice=False)
    client = make_client()
    headers = start_ok(client, setup)
    response = client.post(
        "/api/v1/intake/consent", json={"decision": "accepted", "language": "en"}, headers=headers
    )
    assert response.status_code == 409


def test_answers_need_consent_first(make_client, setup):
    client = make_client()
    headers = start_ok(client, setup)
    response = answer(client, headers, "q_concern", {"text": CONCERN})
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "consent_required"


# ---------------------------------------------------------------------------
# Answers
# ---------------------------------------------------------------------------


def test_answer_save_change_and_supersede(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)

    first = answer(client, headers, "q_concern", {"text": CONCERN})
    assert first.status_code == 200, first.text
    assert first.json()["next_question_id"] == "q_onset"
    same = answer(client, headers, "q_concern", {"text": CONCERN})
    assert same.json()["answer_id"] == first.json()["answer_id"]

    changed = answer(client, headers, "q_concern", {"text": "Synthetic back pain"})
    assert changed.status_code == 200, changed.text
    assert changed.json()["answer_id"] != first.json()["answer_id"]

    db.expire_all()
    rows = db.scalars(
        select(IntakeAnswer).where(
            IntakeAnswer.encounter_id == setup.encounter.id,
            IntakeAnswer.question_id == "q_concern",
        )
    ).all()
    assert len(rows) == 2
    old = next(r for r in rows if str(r.id) == first.json()["answer_id"])
    new = next(r for r in rows if str(r.id) == changed.json()["answer_id"])
    assert old.value == {"text": CONCERN}  # the original is never edited
    assert old.superseded_by_id == new.id
    assert new.superseded_by_id is None and new.channel == "kiosk"
    assert len(_current_rows(db, setup.encounter.id, "q_concern")) == 1

    # Change it a third time: the chain continues and one row stays current.
    third = answer(client, headers, "q_concern", {"text": "Synthetic knee pain"})
    assert third.status_code == 200
    db.expire_all()
    assert db.get(IntakeAnswer, new.id).superseded_by_id == uuid.UUID(third.json()["answer_id"])
    assert len(_current_rows(db, setup.encounter.id, "q_concern")) == 1

    view = client.get("/api/v1/intake/session", headers=headers).json()
    assert view["answers"]["q_concern"]["value"] == {"text": "Synthetic knee pain"}


def test_partial_unique_index_allows_only_one_current_answer(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    answer(client, headers, "q_concern", {"text": CONCERN})

    duplicate = IntakeAnswer(
        id=uuid.uuid4(),
        clinic_id=setup.facility.clinic.id,
        encounter_id=setup.encounter.id,
        question_id="q_concern",
        answer_state="answered",
        value={"text": "x"},
        language="en",
        channel="kiosk",
    )
    db.add(duplicate)
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_hidden_question_is_refused(make_client, setup):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)

    hidden = answer(client, headers, "q_meds", {"text": "Synthetic tablet"})
    assert hidden.status_code == 409
    assert hidden.json()["error"]["code"] == "question_not_visible"

    shown = answer(client, headers, "q_meds_any", {"choice": "yes"})
    assert "q_meds" in shown.json()["visible_question_ids"]
    assert shown.json()["next_question_id"] == "q_meds"
    assert answer(client, headers, "q_meds", {"text": "Synthetic tablet"}).status_code == 200


def test_unknown_question_and_invalid_values(make_client, setup):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    assert answer(client, headers, "q_nope", {"text": "x"}).status_code == 404
    bad = answer(client, headers, "q_onset", {"amount": 5000, "unit": "days"})
    assert bad.status_code == 422
    assert "5000" not in bad.text
    assert answer(client, headers, "q_concern", None, "not_reached").status_code == 422
    assert answer(client, headers, "q_concern", None, "not_applicable").status_code == 422
    assert answer(client, headers, "q_change", None, "not_applicable").status_code == 200
    assert answer(client, headers, "q_concern", None, "dont_know").status_code == 200


def test_audit_never_contains_answer_text(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    answer(client, headers, "q_concern", {"text": CONCERN})
    events = _actions(db, setup.facility.clinic.id)
    assert any(e.action == "intake.answer_saved" for e in events)
    dumped = json.dumps([e.details for e in events], ensure_ascii=False)
    assert CONCERN not in dumped and PATIENT_NAME not in dumped


# ---------------------------------------------------------------------------
# Safety rules during intake
# ---------------------------------------------------------------------------


def _alerts(db, encounter_id):
    db.expire_all()
    return db.scalars(select(SafetyAlert).where(SafetyAlert.encounter_id == encounter_id)).all()


def test_safety_rule_fires_alert_and_patient_instruction(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)

    response = answer(client, headers, "q_urgent", {"choices": ["chest_pain"]})

    assert response.status_code == 200, response.text
    instructions = response.json()["safety_instructions"]
    assert len(instructions) == 1
    assert instructions[0]["is_placeholder"] is True
    assert "nursing station" in instructions[0]["text"]["en"]
    alerts = _alerts(db, setup.encounter.id)
    assert len(alerts) == 1
    assert alerts[0].status == "open" and alerts[0].kind == "rule"
    assert str(alerts[0].trigger_answer_id) == response.json()["answer_id"]
    raised = [e for e in _actions(db, setup.facility.clinic.id) if e.action == "alert.raised"]
    assert raised and raised[0].actor_type == "patient"


def test_duplicate_alert_is_not_created(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)

    answer(client, headers, "q_urgent", {"choices": ["chest_pain"]})
    again = answer(client, headers, "q_urgent", {"choices": ["chest_pain"]})
    assert len(again.json()["safety_instructions"]) == 1
    both = answer(client, headers, "q_urgent", {"choices": ["chest_pain", "breathing"]})
    assert len(both.json()["safety_instructions"]) == 2

    alerts = _alerts(db, setup.encounter.id)
    assert len(alerts) == 2  # one chest pain, one breathing — never a duplicate
    assert len({a.rule_id for a in alerts}) == 2


def test_no_alert_for_none_of_these(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    response = answer(client, headers, "q_urgent", {"choices": ["none"]})
    assert response.json()["safety_instructions"] == []
    assert _alerts(db, setup.encounter.id) == []


def test_placeholder_rules_inactive_when_demo_mode_off(make_client, setup, db, db_settings):
    db_settings.demo_mode = False
    client = make_client()
    headers = start_ok(client, setup)
    view = accept_consent(client, headers)
    assert view["safety_rules"] == []

    response = answer(client, headers, "q_urgent", {"choices": ["chest_pain"]})

    assert response.json()["safety_instructions"] == []
    assert _alerts(db, setup.encounter.id) == []


# ---------------------------------------------------------------------------
# Help, confirm, submit, end
# ---------------------------------------------------------------------------


def test_help_request(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    response = client.post("/api/v1/intake/help", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"status": "help_requested"}
    assert _encounter_status(db, setup.encounter.id) == "needs_staff_assistance"
    view = client.get("/api/v1/intake/session", headers=headers).json()
    assert view["help_requested"] is True


def _answer_minimum(client, headers):
    assert answer(client, headers, "q_urgent", {"choices": ["none"]}).status_code == 200
    assert answer(client, headers, "q_concern", {"text": CONCERN}).status_code == 200
    assert answer(client, headers, "q_meds_any", {"choice": "no"}).status_code == 200
    assert answer(client, headers, "q_allergy_any", {"choice": "yes"}).status_code == 200
    assert answer(client, headers, "q_allergy", {"text": "Synthetic dust"}).status_code == 200


def test_confirm_and_submit(make_client, setup, db, draft_hooks):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    _answer_minimum(client, headers)

    refused = client.post("/api/v1/intake/submit", headers=headers)
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "confirmation_required"
    assert {d["question_id"] for d in refused.json()["error"]["details"]} == {
        "q_meds_any",
        "q_allergy_any",
        "q_allergy",
    }

    not_critical = client.post(
        "/api/v1/intake/confirm", json={"question_ids": ["q_concern"]}, headers=headers
    )
    assert not_critical.status_code == 422

    confirmed = client.post(
        "/api/v1/intake/confirm",
        json={"question_ids": ["q_meds_any", "q_allergy_any", "q_allergy"]},
        headers=headers,
    )
    assert confirmed.status_code == 200
    assert set(confirmed.json()["confirmed_question_ids"]) == {
        "q_meds_any",
        "q_allergy_any",
        "q_allergy",
    }

    # Changing a confirmed answer needs a new confirmation.
    answer(client, headers, "q_allergy", {"text": "Synthetic pollen"})
    again = client.post("/api/v1/intake/submit", headers=headers)
    assert again.status_code == 422
    assert again.json()["error"]["details"] == [{"question_id": "q_allergy"}]
    client.post("/api/v1/intake/confirm", json={"question_ids": ["q_allergy"]}, headers=headers)

    submitted = client.post("/api/v1/intake/submit", headers=headers)

    assert submitted.status_code == 200, submitted.text
    assert submitted.json() == {"status": "submitted"}
    assert _encounter_status(db, setup.encounter.id) == "intake_submitted"
    assert draft_hooks["submitted"] == [setup.encounter.id]
    rows = {r.question_id: r for r in _current_rows(db, setup.encounter.id)}
    for qid in ("q_onset", "q_change", "q_associated", "q_history_any", "q_visits", "q_other"):
        assert rows[qid].answer_state == "not_reached"
    assert "q_meds" not in rows  # hidden by branching: not asked, no row
    db.expire_all()
    session = db.get(IntakeSession, setup.session.id)
    assert session.status == "submitted" and session.submitted_at is not None
    assert client.get("/api/v1/intake/session", headers=headers).status_code == 401


def test_dont_know_critical_answers_need_no_confirmation(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    answer(client, headers, "q_meds_any", None, "dont_know")
    answer(client, headers, "q_allergy_any", None, "prefer_not_to_answer")
    response = client.post("/api/v1/intake/submit", headers=headers)
    assert response.status_code == 200, response.text


def test_submit_after_help_request(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    client.post("/api/v1/intake/help", headers=headers)
    answer(client, headers, "q_meds_any", None, "dont_know")
    answer(client, headers, "q_allergy_any", None, "dont_know")
    assert client.post("/api/v1/intake/submit", headers=headers).status_code == 200
    assert _encounter_status(db, setup.encounter.id) == "intake_submitted"


def test_submit_survives_a_failing_draft_hook(make_client, setup, db, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr("app.services.drafts.on_intake_submitted", boom)
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    answer(client, headers, "q_meds_any", None, "dont_know")
    answer(client, headers, "q_allergy_any", None, "dont_know")
    assert client.post("/api/v1/intake/submit", headers=headers).status_code == 200
    assert _encounter_status(db, setup.encounter.id) == "intake_submitted"


def test_end_session_keeps_answers(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    answer(client, headers, "q_concern", {"text": CONCERN})

    response = client.post("/api/v1/intake/end", headers=headers)

    assert response.json() == {"status": "ended"}
    assert _encounter_status(db, setup.encounter.id) == "waiting_for_intake"
    assert len(_current_rows(db, setup.encounter.id)) == 1
    assert client.get("/api/v1/intake/session", headers=headers).status_code == 401
    assert start(make_client(), setup.code).status_code == 400


# ---------------------------------------------------------------------------
# Staff-assisted start
# ---------------------------------------------------------------------------


def test_staff_start_creates_assisted_session(make_client, setup, db):
    staff = make_client(setup.facility.staff)
    response = staff.post(
        "/api/v1/intake/staff-start",
        json={"encounter_id": str(setup.encounter.id), "respondent": "companion"},
    )
    assert response.status_code == 200, response.text
    headers = {"X-Intake-Token": response.json()["intake_token"]}
    assert response.json()["session"]["channel"] == "staff_assisted"
    assert response.json()["session"]["respondent"] == "companion"
    assert _encounter_status(db, setup.encounter.id) == "intake_in_progress"

    # The issued code is cancelled (answers would be kept).
    assert start(make_client(), setup.code).status_code == 400

    accept_consent(staff, headers)
    saved = answer(staff, headers, "q_concern", {"text": CONCERN})
    assert saved.status_code == 200
    db.expire_all()
    row = db.get(IntakeAnswer, uuid.UUID(saved.json()["answer_id"]))
    assert row.entered_by_staff_id == setup.facility.staff.id
    assert row.channel == "staff_assisted"
    record = db.scalar(
        select(ConsentRecord).where(ConsentRecord.encounter_id == setup.encounter.id)
    )
    assert record.staff_user_id == setup.facility.staff.id and record.respondent == "companion"
    started = [
        e for e in _actions(db, setup.facility.clinic.id) if e.action == "intake.staff_start"
    ]
    assert started[0].actor_user_id == setup.facility.staff.id


def test_code_guessing_is_rate_limited_per_client(make_client, setup):
    client = make_client()
    for _ in range(20):
        response = client.post(
            "/api/v1/intake/start",
            json={"code": "ZZZZZZ", "birth_year": 1980, "channel": "kiosk"},
        )
        assert response.status_code == 400
    blocked = client.post(
        "/api/v1/intake/start",
        json={"code": setup.code, "birth_year": 1980, "channel": "kiosk"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"


def test_staff_assisted_submit_requires_and_records_read_back(make_client, setup, db, draft_hooks):
    staff = make_client(setup.facility.staff)
    started = staff.post(
        "/api/v1/intake/staff-start",
        json={"encounter_id": str(setup.encounter.id), "respondent": "patient"},
    )
    headers = {"X-Intake-Token": started.json()["intake_token"]}
    accept_consent(staff, headers)
    answer(staff, headers, "q_meds_any", None, "dont_know")
    answer(staff, headers, "q_allergy_any", None, "dont_know")

    refused = staff.post("/api/v1/intake/submit", headers=headers)
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "read_back_required"

    ok = staff.post("/api/v1/intake/submit", json={"read_back_confirmed": True}, headers=headers)
    assert ok.status_code == 200, ok.text
    submitted = [
        e for e in _actions(db, setup.facility.clinic.id) if e.action == "intake.submitted"
    ]
    assert submitted[0].details["read_back_confirmed"] is True


def test_staff_start_for_minor_needs_guardian(make_client, db, facility):
    minor_year = local_today("Asia/Kolkata").year - 9
    setup = make_intake(db, facility, birth_year=minor_year)
    clinician = make_client(facility.clinician)
    body = {"encounter_id": str(setup.encounter.id), "respondent": "patient"}

    refused = clinician.post("/api/v1/intake/staff-start", json=body)
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "guardian_required"

    body["respondent"] = "guardian"
    assert clinician.post("/api/v1/intake/staff-start", json=body).status_code == 200


def test_staff_start_permissions_and_facility_scope(make_client, setup, db):
    body = {"encounter_id": str(setup.encounter.id), "respondent": "patient"}
    assert (
        make_client(setup.facility.admin).post("/api/v1/intake/staff-start", json=body).status_code
        == 403
    )
    assert make_client().post("/api/v1/intake/staff-start", json=body).status_code == 401
    other = make_facility(db)
    response = make_client(other.staff).post("/api/v1/intake/staff-start", json=body)
    assert response.status_code == 404


def test_staff_start_refused_for_submitted_visit(make_client, setup, db):
    db.expire_all()
    encounter = db.get(Encounter, setup.encounter.id)
    encounter.status = "intake_submitted"
    db.commit()
    response = make_client(setup.facility.staff).post(
        "/api/v1/intake/staff-start",
        json={"encounter_id": str(setup.encounter.id), "respondent": "patient"},
    )
    assert response.status_code == 409


# ---------------------------------------------------------------------------
# Staff corrections and voids
# ---------------------------------------------------------------------------


def _submitted_answer(make_client, setup):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    saved = answer(client, headers, "q_concern", {"text": CONCERN})
    return saved.json()["answer_id"]


def test_staff_correction_supersedes_answer(make_client, setup, db, draft_hooks):
    answer_id = _submitted_answer(make_client, setup)
    staff = make_client(setup.facility.staff)
    url = f"/api/v1/encounters/{setup.encounter.id}/answers/{answer_id}/correct"

    response = staff.post(
        url,
        json={
            "answer_state": "answered",
            "value": {"text": "Synthetic corrected concern"},
            "reason": "Patient clarified at the desk",
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["answer_id"] != answer_id
    assert body["correction_reason"] == "Patient clarified at the desk"
    db.expire_all()
    old = db.get(IntakeAnswer, uuid.UUID(answer_id))
    new = db.get(IntakeAnswer, uuid.UUID(body["answer_id"]))
    assert old.superseded_by_id == new.id and old.value == {"text": CONCERN}
    assert new.entered_by_staff_id == setup.facility.staff.id and new.channel == "staff_assisted"
    assert len(_current_rows(db, setup.encounter.id, "q_concern")) == 1
    assert draft_hooks["changed"] == [setup.encounter.id]
    event = next(e for e in _actions(db, setup.facility.clinic.id) if e.action == "answer.correct")
    assert "corrected" not in json.dumps(event.details)
    assert "clarified" not in json.dumps(event.details)

    # The superseded answer cannot be corrected again.
    stale = staff.post(url, json={"answer_state": "dont_know", "value": None, "reason": "again"})
    assert stale.status_code == 409


def test_correction_validates_value_and_permissions(make_client, setup, db):
    answer_id = _submitted_answer(make_client, setup)
    url = f"/api/v1/encounters/{setup.encounter.id}/answers/{answer_id}/correct"
    body = {"answer_state": "answered", "value": {"choice": "x"}, "reason": "fix it"}
    assert make_client(setup.facility.clinician).post(url, json=body).status_code == 422
    good = {"answer_state": "answered", "value": {"text": "ok"}, "reason": "fix it"}
    assert make_client(setup.facility.admin).post(url, json=good).status_code == 403
    assert make_client(setup.facility.tech).post(url, json=good).status_code == 403
    other = make_facility(db)
    assert make_client(other.staff).post(url, json=good).status_code == 404
    short = {"answer_state": "answered", "value": {"text": "ok"}, "reason": "x"}
    assert make_client(setup.facility.staff).post(url, json=short).status_code == 422


def test_correction_of_answer_from_another_encounter_is_404(make_client, setup, db):
    answer_id = _submitted_answer(make_client, setup)
    other_encounter, _ = add_encounter_with_code(db, setup)
    url = f"/api/v1/encounters/{other_encounter.id}/answers/{answer_id}/correct"
    response = make_client(setup.facility.staff).post(
        url, json={"answer_state": "dont_know", "value": None, "reason": "wrong"}
    )
    assert response.status_code == 404


def test_correction_can_raise_safety_alert(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    answer_id = answer(client, headers, "q_urgent", {"choices": ["none"]}).json()["answer_id"]
    response = make_client(setup.facility.clinician).post(
        f"/api/v1/encounters/{setup.encounter.id}/answers/{answer_id}/correct",
        json={
            "answer_state": "answered",
            "value": {"choices": ["fainting"]},
            "reason": "told nurse",
        },
    )
    assert response.status_code == 200
    assert len(_alerts(db, setup.encounter.id)) == 1


def test_void_answer(make_client, setup, db, draft_hooks):
    answer_id = _submitted_answer(make_client, setup)
    url = f"/api/v1/encounters/{setup.encounter.id}/answers/{answer_id}/void"
    response = make_client(setup.facility.clinician).post(url, json={"reason": "Wrong patient"})

    assert response.status_code == 200, response.text
    assert response.json()["voided"] is True
    db.expire_all()
    row = db.get(IntakeAnswer, uuid.UUID(answer_id))
    assert row.voided_at is not None and row.voided_by_id == setup.facility.clinician.id
    assert row.void_reason == "Wrong patient" and row.value == {"text": CONCERN}
    assert _current_rows(db, setup.encounter.id, "q_concern") == []
    assert draft_hooks["changed"] == [setup.encounter.id]
    assert (
        make_client(setup.facility.clinician).post(url, json={"reason": "again"}).status_code == 409
    )
    assert make_client(setup.facility.admin).post(url, json={"reason": "x" * 5}).status_code == 403


def test_status_history_records_patient_actor(make_client, setup, db):
    start_ok(make_client(), setup)
    db.expire_all()
    events = db.scalars(
        select(EncounterStatusEvent).where(EncounterStatusEvent.encounter_id == setup.encounter.id)
    ).all()
    assert any(e.to_status == "intake_in_progress" and e.actor_type == "patient" for e in events)


def test_session_view_carries_input_mode_and_voice_block(make_client, setup, db):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    answer(client, headers, "q_concern", {"text": CONCERN})
    view = client.get("/api/v1/intake/session", headers=headers).json()
    assert view["answers"]["q_concern"]["input_mode"] == "typed"
    assert view["voice"]["enabled"] is False and view["voice"]["consented"] is None
    [row] = _current_rows(db, setup.encounter.id, "q_concern")
    assert row.input_mode == "typed" and row.voice_transcript_id is None
    consent = db.scalars(
        select(ConsentRecord).where(ConsentRecord.encounter_id == setup.encounter.id)
    ).one()
    assert consent.scope == "intake"


# ---------------------------------------------------------------------------
# FX-Clinical: minors by birth year (D-9), idle limits (D-13), code_in_use (D-14),
# late answers (D-2)
# ---------------------------------------------------------------------------


def _idle_for(db, session_id, minutes):
    db.expire_all()
    db.get(IntakeSession, session_id).last_activity_at = utcnow() - timedelta(minutes=minutes)
    db.commit()


def test_borderline_birth_year_counts_as_minor_for_self_start(make_client, db, facility):
    """Turning 18 this year may still mean 17 today: sent to staff (scenario S-31)."""
    this_year = local_today("Asia/Kolkata").year
    borderline = make_intake(db, facility, birth_year=this_year - 18)
    response = start(make_client(), borderline.code, birth_year=this_year - 18)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "staff_assist_required"

    _adult_encounter, adult_session = add_encounter_with_code(
        db, borderline, birth_year=this_year - 19
    )
    assert start(make_client(), adult_session.code, birth_year=this_year - 19).status_code == 200


def test_borderline_birth_year_needs_a_guardian_for_staff_start(make_client, db, facility):
    this_year = local_today("Asia/Kolkata").year
    staff = make_client(facility.staff)
    borderline = make_intake(db, facility, birth_year=this_year - 18)
    body = {"encounter_id": str(borderline.encounter.id), "respondent": "patient"}
    refused = staff.post("/api/v1/intake/staff-start", json=body)
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "guardian_required"
    body["respondent"] = "guardian"
    assert staff.post("/api/v1/intake/staff-start", json=body).status_code == 200

    adult_encounter, _session = add_encounter_with_code(db, borderline, birth_year=this_year - 19)
    adult = {"encounter_id": str(adult_encounter.id), "respondent": "patient"}
    assert staff.post("/api/v1/intake/staff-start", json=adult).status_code == 200


def test_is_minor_uses_the_youngest_possible_age(facility):
    from app.services import intake_service

    this_year = local_today(facility.clinic.timezone).year
    assert intake_service.is_minor(facility.clinic, this_year - 10) is True
    assert intake_service.is_minor(facility.clinic, this_year - 18) is True
    assert intake_service.is_minor(facility.clinic, this_year - 19) is False


def test_kiosk_session_expires_after_idle_time(make_client, setup, db, db_settings):
    client = make_client()
    headers = start_ok(client, setup, channel="kiosk")
    _idle_for(db, setup.session.id, db_settings.phone_idle_minutes - 1)
    assert client.get("/api/v1/intake/session", headers=headers).status_code == 200

    _idle_for(db, setup.session.id, db_settings.phone_idle_minutes + 1)
    response = client.get("/api/v1/intake/session", headers=headers)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "intake_expired"
    db.expire_all()
    assert db.get(IntakeSession, setup.session.id).status == "expired"
    assert db.get(IntakeSession, setup.session.id).device_token_hash is None
    assert _encounter_status(db, setup.encounter.id) == "waiting_for_intake"
    expired = next(
        e for e in _actions(db, setup.facility.clinic.id) if e.action == "intake.expired"
    )
    assert expired.details == {"reason": "kiosk_idle", "channel": "kiosk"}


def test_staff_assisted_session_expires_after_30_idle_minutes(make_client, setup, db):
    staff = make_client(setup.facility.staff)
    response = staff.post(
        "/api/v1/intake/staff-start",
        json={"encounter_id": str(setup.encounter.id), "respondent": "patient"},
    )
    assert response.status_code == 200, response.text
    headers = {"X-Intake-Token": response.json()["intake_token"]}
    session_id = uuid.UUID(response.json()["session"]["session_id"])

    _idle_for(db, session_id, 29)
    assert staff.get("/api/v1/intake/session", headers=headers).status_code == 200
    _idle_for(db, session_id, 31)
    expired = staff.get("/api/v1/intake/session", headers=headers)
    assert expired.status_code == 401
    assert expired.json()["error"]["code"] == "intake_expired"


def test_code_in_use_replies_count_towards_the_client_limit(make_client, setup):
    start_ok(make_client(), setup)
    guesser = make_client()
    for _ in range(20):
        response = start(guesser, setup.code)
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "code_in_use"
    blocked = start(guesser, setup.code)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "rate_limited"


def test_late_answer_during_review_rebuilds_the_draft(make_client, setup, db, draft_hooks):
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    assert answer(client, headers, "q_concern", {"text": CONCERN}).status_code == 200
    assert draft_hooks["changed"] == []  # ordinary answers during intake: no report yet

    db.expire_all()
    db.get(Encounter, setup.encounter.id).status = "awaiting_review"
    db.commit()
    late = answer(client, headers, "q_concern", {"text": "Synthetic headache, now worse"})

    assert late.status_code == 200, late.text
    assert draft_hooks["changed"] == [setup.encounter.id]
