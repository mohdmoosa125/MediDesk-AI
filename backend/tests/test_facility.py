import uuid

from sqlalchemy import select

from app.models import AuditEvent, Clinic, Questionnaire, QuestionnaireVersion
from app.services.clock import utcnow
from tests.factories import make_facility


def _events(db, clinic_id, action):
    db.expire_all()
    return db.scalars(
        select(AuditEvent).where(AuditEvent.clinic_id == clinic_id, AuditEvent.action == action)
    ).all()


def _questionnaire(db, clinic, status="published"):
    questionnaire = Questionnaire(id=uuid.uuid4(), clinic_id=clinic.id, name="Synthetic OPD form")
    db.add(questionnaire)
    db.flush()
    version = QuestionnaireVersion(
        id=uuid.uuid4(),
        questionnaire_id=questionnaire.id,
        version_no=1,
        status=status,
        definition={"questions": []},
        is_sample=True,
        published_at=utcnow() if status == "published" else None,
    )
    db.add(version)
    db.commit()
    return questionnaire, version


def test_any_staff_can_read_the_facility(make_client, facility, db_settings):
    for user in (facility.admin, facility.staff, facility.clinician, facility.tech):
        response = make_client(user).get("/api/v1/facility")
        assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(facility.clinic.id)
    assert body["supported_languages"] == ["en", "hi"]
    assert body["timezone"] == "Asia/Kolkata"
    assert body["kiosk_timeout_seconds"] == 90
    assert body["ai_enabled"] is False and body["ai_dpa_recorded_at"] is None
    assert body["demo_mode"] == db_settings.demo_mode
    assert body["ai_provider"] == db_settings.ai_provider
    assert make_client().get("/api/v1/facility").status_code == 401


def test_admin_updates_facility_settings(make_client, facility, db):
    response = make_client(facility.admin).patch(
        "/api/v1/facility",
        json={
            "name": "Synthetic District Hospital",
            "address": "1 Test Road",
            "kiosk_timeout_seconds": 120,
            "supported_languages": ["en", "hi", "mr"],
            "timezone": "Asia/Kolkata",
            "report_footer": "Synthetic footer",
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["name"] == "Synthetic District Hospital"
    assert body["supported_languages"] == ["en", "hi", "mr"]
    assert body["kiosk_timeout_seconds"] == 120
    db.expire_all()
    assert db.get(Clinic, facility.clinic.id).supported_languages == "en,hi,mr"
    (event,) = _events(db, facility.clinic.id, "facility.update")
    assert sorted(event.details["changed"]) == [
        "address",
        "kiosk_timeout_seconds",
        "name",
        "report_footer",
        "supported_languages",
    ]
    assert "Synthetic District Hospital" not in str(event.details)


def test_facility_update_validation_and_permissions(make_client, facility):
    admin = make_client(facility.admin)
    for body in (
        {"kiosk_timeout_seconds": 10},
        {"kiosk_timeout_seconds": 601},
        {"supported_languages": ["en", "mr"]},
        {"supported_languages": ["en", "hi", "fr"]},
        {"timezone": "Mars/Base"},
        {"timezone": None},
        {"name": ""},
    ):
        assert admin.patch("/api/v1/facility", json=body).status_code == 422, body
    for user in (facility.staff, facility.clinician, facility.tech):
        assert make_client(user).patch("/api/v1/facility", json={"name": "X Y"}).status_code == 403


def test_ai_toggle_requires_dpa_reference(make_client, facility, db):
    admin = make_client(facility.admin)
    assert admin.post("/api/v1/facility/ai", json={"enabled": True}).status_code == 422
    assert (
        admin.post("/api/v1/facility/ai", json={"enabled": True, "dpa_reference": "  "}).status_code
        == 422
    )
    assert (
        make_client(facility.staff)
        .post("/api/v1/facility/ai", json={"enabled": True, "dpa_reference": "DPA-1"})
        .status_code
        == 403
    )

    on = admin.post("/api/v1/facility/ai", json={"enabled": True, "dpa_reference": "DPA-2026-01"})
    assert on.status_code == 200
    assert on.json()["ai_enabled"] is True
    assert on.json()["ai_dpa_reference"] == "DPA-2026-01"
    assert on.json()["ai_dpa_recorded_at"] is not None

    off = admin.post("/api/v1/facility/ai", json={"enabled": False})
    assert off.status_code == 200 and off.json()["ai_enabled"] is False
    events = _events(db, facility.clinic.id, "facility.ai_toggle")
    assert sorted(e.details["enabled"] for e in events) == [False, True]


def test_departments_list_with_published_version(make_client, facility, db):
    other = make_facility(db)
    questionnaire, version = _questionnaire(db, facility.clinic)
    facility.department.questionnaire_id = questionnaire.id
    db.commit()

    for user in (facility.admin, facility.staff, facility.clinician, facility.tech):
        response = make_client(user).get("/api/v1/departments")
        assert response.status_code == 200
    items = response.json()["items"]
    assert [item["id"] for item in items] == [str(facility.department.id)]
    assert items[0] == {
        "id": str(facility.department.id),
        "name": "General Medicine OPD",
        "code": "GM",
        "is_active": True,
        "questionnaire_id": str(questionnaire.id),
        "published_version_id": str(version.id),
    }
    assert str(other.department.id) not in str(items)
    assert make_client().get("/api/v1/departments").status_code == 401


def test_create_department(make_client, facility, db):
    admin = make_client(facility.admin)
    response = admin.post("/api/v1/departments", json={"name": "Paediatrics OPD", "code": "PD"})

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["code"] == "PD" and body["is_active"] is True
    assert body["published_version_id"] is None
    assert len(_events(db, facility.clinic.id, "department.create")) == 1

    duplicate = admin.post("/api/v1/departments", json={"name": "paediatrics opd", "code": "PX"})
    assert duplicate.status_code == 409
    for bad in ({"name": "Eye OPD", "code": "EYES1"}, {"name": "Eye OPD", "code": "ABCDE"}):
        assert admin.post("/api/v1/departments", json=bad).status_code == 422
    assert (
        make_client(facility.staff)
        .post("/api/v1/departments", json={"name": "Eye OPD", "code": "EY"})
        .status_code
        == 403
    )


def test_update_department(make_client, facility, db):
    other = make_facility(db)
    own_questionnaire, own_version = _questionnaire(db, facility.clinic)
    foreign_questionnaire, _ = _questionnaire(db, other.clinic)
    admin = make_client(facility.admin)
    url = f"/api/v1/departments/{facility.department.id}"

    linked = admin.patch(url, json={"questionnaire_id": str(own_questionnaire.id)})
    assert linked.status_code == 200
    assert linked.json()["published_version_id"] == str(own_version.id)

    assert (
        admin.patch(url, json={"questionnaire_id": str(foreign_questionnaire.id)}).status_code
        == 422
    )
    renamed = admin.patch(url, json={"name": "Medicine OPD", "is_active": False})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Medicine OPD" and renamed.json()["is_active"] is False

    unlinked = admin.patch(url, json={"questionnaire_id": None})
    assert unlinked.json()["questionnaire_id"] is None

    assert (
        admin.patch(
            f"/api/v1/departments/{other.department.id}", json={"name": "Hijack"}
        ).status_code
        == 404
    )
    assert make_client(facility.clinician).patch(url, json={"name": "X OPD"}).status_code == 403
    events = _events(db, facility.clinic.id, "department.update")
    assert sorted(sorted(e.details["changed"]) for e in events) == [
        ["is_active", "name"],
        ["questionnaire_id"],
        ["questionnaire_id"],
    ]


# ---------------------------------------------------------------------------
# v2: voice, MFA and hosted-AI settings
# ---------------------------------------------------------------------------


def test_facility_reports_voice_and_mfa_fields(make_client, facility, db_settings, monkeypatch):
    body = make_client(facility.staff).get("/api/v1/facility").json()
    assert body["voice_enabled"] is False and body["voice_retain_audio"] is False
    assert body["mfa_required"] is False
    assert body["stt_provider"] == db_settings.stt_provider
    assert body["voice_audio_dir_configured"] is False

    monkeypatch.setattr(db_settings, "voice_audio_dir", "E:/synthetic-audio")
    monkeypatch.setattr(db_settings, "stt_provider", "disabled")
    body = make_client(facility.staff).get("/api/v1/facility").json()
    assert body["voice_audio_dir_configured"] is True and body["stt_provider"] == "disabled"


def test_admin_switches_voice_and_mfa(make_client, facility, db):
    admin = make_client(facility.admin)

    response = admin.patch("/api/v1/facility", json={"voice_enabled": True})

    assert response.status_code == 200, response.text
    assert response.json()["voice_enabled"] is True
    [event] = _events(db, facility.clinic.id, "facility.update")
    assert event.details["changed"] == ["voice_enabled"]
    assert event.actor_user_id == facility.admin.id

    # No change -> no audit event; null is refused; other roles cannot change settings.
    assert admin.patch("/api/v1/facility", json={"voice_enabled": True}).status_code == 200
    assert len(_events(db, facility.clinic.id, "facility.update")) == 1
    assert admin.patch("/api/v1/facility", json={"mfa_required": None}).status_code == 422
    assert (
        make_client(facility.tech)
        .patch("/api/v1/facility", json={"mfa_required": True})
        .status_code
        == 403
    )

    # Last, because the admin (no MFA yet) must then enrol before doing anything else.
    response = admin.patch("/api/v1/facility", json={"mfa_required": True})
    assert response.status_code == 200, response.text
    assert response.json()["mfa_required"] is True
    db.expire_all()
    clinic = db.get(Clinic, facility.clinic.id)
    assert clinic.voice_enabled is True and clinic.mfa_required is True
    events = _events(db, facility.clinic.id, "facility.update")
    assert sorted(e.details["changed"][0] for e in events) == ["mfa_required", "voice_enabled"]


def test_audio_retention_needs_a_server_folder_and_voice(
    make_client, facility, db, db_settings, monkeypatch
):
    admin = make_client(facility.admin)

    no_folder = admin.patch(
        "/api/v1/facility", json={"voice_enabled": True, "voice_retain_audio": True}
    )
    assert no_folder.status_code == 422
    assert no_folder.json()["error"]["code"] == "retention_unavailable"
    db.expire_all()
    assert db.get(Clinic, facility.clinic.id).voice_enabled is False  # nothing half-applied

    monkeypatch.setattr(db_settings, "voice_audio_dir", "E:/synthetic-audio")
    voice_off = admin.patch("/api/v1/facility", json={"voice_retain_audio": True})
    assert voice_off.status_code == 422
    assert voice_off.json()["error"]["code"] == "voice_not_enabled"

    on = admin.patch("/api/v1/facility", json={"voice_enabled": True, "voice_retain_audio": True})
    assert on.status_code == 200
    assert on.json()["voice_retain_audio"] is True

    # Switching voice off also stops keeping recordings.
    off = admin.patch("/api/v1/facility", json={"voice_enabled": False})
    assert off.status_code == 200
    assert off.json()["voice_enabled"] is False and off.json()["voice_retain_audio"] is False
    events = _events(db, facility.clinic.id, "facility.update")
    assert sorted(sorted(e.details["changed"]) for e in events) == [
        ["voice_enabled", "voice_retain_audio"],
        ["voice_enabled", "voice_retain_audio"],
    ]
    # Turning retention off alone is always allowed.
    assert admin.patch("/api/v1/facility", json={"voice_retain_audio": False}).status_code == 200


def _hosted(db_settings, monkeypatch, provider="anthropic_bedrock"):
    # India-only inference profile ("in.") in the default India region.
    model = f"in.facility-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.delenv("AWS_REGION", raising=False)
    monkeypatch.setattr(db_settings, "ai_provider", provider)
    monkeypatch.setattr(db_settings, "ai_model", model)
    return model


def _quality_run(db, provider, model, passed, prompt_version=None):
    from app.providers.ai_base import PROMPT_VERSION
    from app.services import ai_quality

    result = ai_quality.SuiteResult(
        provider=provider, model=model, prompt_version=prompt_version or PROMPT_VERSION
    )
    result.results = [{"case_id": "x", "passed": passed, "failed_checks": [], "error_codes": []}]
    result.started_at = result.finished_at = utcnow()
    ai_quality.store_run(db, result, None)
    db.commit()


def test_hosted_ai_needs_a_passing_quality_run(make_client, facility, db, db_settings, monkeypatch):
    model = _hosted(db_settings, monkeypatch)
    admin = make_client(facility.admin)
    body = {"enabled": True, "dpa_reference": "DPA-SYNTHETIC-7"}

    refused = admin.post("/api/v1/facility/ai", json=body)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "quality_suite_required"
    db.expire_all()
    assert db.get(Clinic, facility.clinic.id).ai_enabled is False

    _quality_run(db, "anthropic_bedrock", model, passed=False)
    assert admin.post("/api/v1/facility/ai", json=body).status_code == 409
    _quality_run(db, "anthropic_bedrock", model, passed=True, prompt_version="intake-draft-v0")
    assert admin.post("/api/v1/facility/ai", json=body).status_code == 409
    _quality_run(db, "anthropic", model, passed=True)  # another provider does not count
    assert admin.post("/api/v1/facility/ai", json=body).status_code == 409

    _quality_run(db, "anthropic_bedrock", model, passed=True)
    allowed = admin.post("/api/v1/facility/ai", json=body)
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["ai_enabled"] is True

    # Switching off is never gated.
    _quality_run(db, "anthropic_bedrock", model, passed=False)
    assert admin.post("/api/v1/facility/ai", json={"enabled": False}).status_code == 200


def test_mock_and_disabled_providers_are_not_gated(make_client, facility, db_settings, monkeypatch):
    admin = make_client(facility.admin)
    for provider in ("mock", "disabled"):
        monkeypatch.setattr(db_settings, "ai_provider", provider)
        response = admin.post(
            "/api/v1/facility/ai", json={"enabled": True, "dpa_reference": "DPA-1"}
        )
        assert response.status_code == 200, response.text


def test_hosted_ai_outside_india_is_refused_at_enable_time(
    make_client, facility, db, db_settings, monkeypatch
):
    """D-5: even with a passing quality run, AI cannot be switched on for an endpoint that
    processes data outside India (unless AI_ALLOW_OUTSIDE_INDIA)."""
    admin = make_client(facility.admin)
    body = {"enabled": True, "dpa_reference": "DPA-SYNTHETIC-8"}

    model = _hosted(db_settings, monkeypatch)
    monkeypatch.setenv("AWS_REGION", "us-east-1")
    _quality_run(db, "anthropic_bedrock", model, passed=True)
    refused = admin.post("/api/v1/facility/ai", json=body)
    assert refused.status_code == 409
    assert refused.json()["error"]["code"] == "region_not_allowed"

    direct = _hosted(db_settings, monkeypatch, provider="anthropic")
    _quality_run(db, "anthropic", direct, passed=True)
    refused = admin.post("/api/v1/facility/ai", json=body)
    assert refused.json()["error"]["code"] == "region_not_allowed"
    db.expire_all()
    assert db.get(Clinic, facility.clinic.id).ai_enabled is False

    monkeypatch.setattr(db_settings, "ai_allow_outside_india", True)
    allowed = admin.post("/api/v1/facility/ai", json=body)
    assert allowed.status_code == 200, allowed.text
