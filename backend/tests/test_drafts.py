"""on_intake_submitted / on_answers_changed: Basic Draft always first, AI never blocks."""

import threading
import time
from unittest.mock import patch

from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.models import (
    AIRun,
    AuditEvent,
    Encounter,
    IntakeAnswer,
    IntakeDraft,
    IntakeReport,
    ReportVersion,
)
from app.models.constants import AWAITING_REVIEW, REVIEWED
from app.providers.ai_mock import MockAIProvider
from app.services import ai_quality, ai_service, drafts, intake_service
from app.services.audit import _FORBIDDEN_KEYS
from app.services.clock import utcnow
from tests.report_helpers import PATIENT_NAME, make_submitted_encounter


def _report(db, encounter):
    db.expire_all()
    return db.scalar(select(IntakeReport).where(IntakeReport.encounter_id == encounter.id))


def _versions(db, report):
    return db.scalars(
        select(ReportVersion)
        .where(ReportVersion.report_id == report.id)
        .order_by(ReportVersion.version_no)
    ).all()


def _runs(db, encounter):
    return db.scalars(select(AIRun).where(AIRun.encounter_id == encounter.id)).all()


def test_submit_with_mock_creates_basic_v1_then_ai_v2(db, facility, db_settings):
    encounter = make_submitted_encounter(db, facility)

    drafts.on_intake_submitted(db, encounter, db_settings)

    report = _report(db, encounter)
    versions = _versions(db, report)
    assert [v.content["draft_kind"] for v in versions] == ["basic", "ai"]
    assert report.current_version_id == versions[1].id
    assert report.status == "draft"
    assert db.get(Encounter, encounter.id).status == AWAITING_REVIEW
    kinds = sorted(
        db.scalars(select(IntakeDraft.kind).where(IntakeDraft.encounter_id == encounter.id))
    )
    assert kinds == ["ai", "basic"]
    runs = _runs(db, encounter)
    assert [(r.provider, r.outcome) for r in runs] == [("mock", "ok")]
    events = db.scalars(select(AuditEvent).where(AuditEvent.clinic_id == facility.clinic.id)).all()
    actions = {e.action for e in events}
    assert {"draft.created", "report.created", "report.version_created"} <= actions
    for event in events:
        assert not _FORBIDDEN_KEYS.intersection(event.details)
        assert PATIENT_NAME not in str(event.details)


def test_ai_disabled_gives_basic_draft_only(db, facility, db_settings):
    settings = db_settings.model_copy(update={"ai_provider": "disabled"})
    encounter = make_submitted_encounter(db, facility)

    drafts.on_intake_submitted(db, encounter, settings)

    report = _report(db, encounter)
    versions = _versions(db, report)
    assert len(versions) == 1
    assert versions[0].content["draft_kind"] == "basic"
    assert versions[0].content["label"] == "AI summary unavailable — answers shown as given"
    assert [(r.outcome, r.error_code) for r in _runs(db, encounter)] == [("disabled", "disabled")]


def test_unknown_provider_is_treated_as_disabled(db, facility, db_settings):
    settings = db_settings.model_copy(update={"ai_provider": "some-cloud-llm"})
    encounter = make_submitted_encounter(db, facility)

    drafts.on_intake_submitted(db, encounter, settings)

    assert len(_versions(db, _report(db, encounter))) == 1
    assert [(r.outcome, r.error_code) for r in _runs(db, encounter)] == [
        ("disabled", "unknown_provider")
    ]


class _SlowProvider:
    name = "slow-test"
    model = "slow-1"

    def generate(self, payload, timeout):
        time.sleep(0.5)
        return MockAIProvider().generate(payload, timeout)


class _BrokenProvider:
    name = "broken-test"
    model = "broken-1"

    def generate(self, payload, timeout):
        raise RuntimeError(f"upstream said: {payload['answers'][1]['value']}")


def test_provider_timeout_falls_back_and_records_each_attempt(
    db, facility, db_settings, monkeypatch
):
    settings = db_settings.model_copy(update={"ai_timeout_seconds": 0.05, "ai_attempts": 2})
    monkeypatch.setattr(ai_service, "get_provider", lambda s, c, db=None: (_SlowProvider(), "ok"))
    encounter = make_submitted_encounter(db, facility)

    drafts.on_intake_submitted(db, encounter, settings)

    report = _report(db, encounter)
    assert [v.content["draft_kind"] for v in _versions(db, report)] == ["basic"]
    runs = _runs(db, encounter)
    assert [(r.provider, r.outcome) for r in runs] == [("slow-test", "timeout")] * 2
    assert all(r.latency_ms is not None and r.latency_ms < 450 for r in runs)


def test_provider_exception_falls_back_without_patient_text(db, facility, db_settings, monkeypatch):
    monkeypatch.setattr(ai_service, "get_provider", lambda s, c, db=None: (_BrokenProvider(), "ok"))
    encounter = make_submitted_encounter(db, facility)

    drafts.on_intake_submitted(db, encounter, db_settings)

    assert _report(db, encounter) is not None
    runs = _runs(db, encounter)
    assert len(runs) == db_settings.ai_attempts
    assert {(r.outcome, r.error_code) for r in runs} == {("error", "RuntimeError")}


def test_unexpected_ai_crash_never_reaches_the_caller(db, facility, db_settings, monkeypatch):
    def explode(*args, **kwargs):
        raise MemoryError("boom")

    monkeypatch.setattr(drafts, "run_ai", explode)
    encounter = make_submitted_encounter(db, facility)

    drafts.on_intake_submitted(db, encounter, db_settings)  # must not raise

    report = _report(db, encounter)
    assert [v.content["draft_kind"] for v in _versions(db, report)] == ["basic"]
    assert db.get(Encounter, encounter.id).status == AWAITING_REVIEW


def test_hosted_provider_needs_facility_ai_enabled(db, facility, db_settings, monkeypatch):
    monkeypatch.setitem(ai_service.HOSTED_PROVIDERS, "hosted-test", lambda s: MockAIProvider())
    settings = db_settings.model_copy(update={"ai_provider": "hosted-test"})

    assert ai_service.get_provider(settings, facility.clinic) == (None, "facility_ai_disabled")
    facility.clinic.ai_enabled = True
    # A hosted provider is a data processor: no recorded DPA reference, no AI.
    assert ai_service.get_provider(settings, facility.clinic) == (None, "quality_gate")
    facility.clinic.ai_dpa_reference = "DPA-SYNTHETIC-1"
    # An adapter that cannot say where it processes data counts as outside India.
    assert ai_service.get_provider(settings, facility.clinic, db) == (None, "region_not_allowed")
    settings = settings.model_copy(update={"ai_allow_outside_india": True})
    # Without a database session the quality gate cannot be verified: fail closed.
    assert ai_service.get_provider(settings, facility.clinic) == (None, "quality_gate")
    with patch.object(ai_quality, "quality_gate_passed", return_value=True):
        provider, reason = ai_service.get_provider(settings, facility.clinic, db)
    assert reason == "ok" and isinstance(provider, MockAIProvider)
    db.rollback()


def test_ai_draft_never_replaces_an_opened_report(db, facility, db_settings):
    disabled = db_settings.model_copy(update={"ai_provider": "disabled"})
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, disabled)
    report = _report(db, encounter)
    report.opened_by_clinician_at = utcnow()
    db.commit()
    current_before = report.current_version_id

    result = ai_service.run_ai(db, encounter, db_settings)
    draft = drafts.store_ai_result(db, encounter, report, result)
    db.commit()

    assert result.outcome == "ok" and draft is not None and draft.kind == "ai"
    report = _report(db, encounter)
    assert report.current_version_id == current_before
    assert len(_versions(db, report)) == 1


def test_answers_changed_after_approval_needs_rereview(db, facility, db_settings):
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, db_settings)
    report = _report(db, encounter)
    report.status = "approved"
    report.approved_version_id = report.current_version_id
    enc = db.get(Encounter, encounter.id)
    enc.status = REVIEWED
    db.commit()

    drafts.on_answers_changed(db, enc, db_settings)

    report = _report(db, encounter)
    assert report.status == "needs_rereview"
    assert db.get(Encounter, encounter.id).status == AWAITING_REVIEW
    event = db.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "report.needs_rereview", AuditEvent.target_id == str(report.id)
        )
    )
    assert event is not None and event.actor_type == "system"


def _correct(db, facility, encounter, question_id, value):
    """A staff correction of a current Original Answer (committed), as the API does it."""
    old = db.scalar(
        select(IntakeAnswer).where(
            IntakeAnswer.encounter_id == encounter.id,
            IntakeAnswer.question_id == question_id,
            IntakeAnswer.superseded_by_id.is_(None),
            IntakeAnswer.voided_at.is_(None),
        )
    )
    new = intake_service.save_answer(
        db,
        encounter=db.get(Encounter, encounter.id),
        question_id=question_id,
        answer_state="answered",
        value=value,
        language="en",
        channel="staff_assisted",
        intake_session_id=None,
        staff_id=facility.staff.id,
        correction_reason="Patient clarified at the desk",
        previous=old,
    )
    db.commit()
    return new


def _row_is_locked(db_engine, report_id) -> bool:
    """Another connection cannot take the report row lock right now."""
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


def test_answers_changed_on_a_draft_rebuilds_a_flagged_basic_version(db, facility, db_settings):
    # Until FX-Clinical (D-2) a correction before approval left the draft unchanged, so a
    # clinician could approve a draft that no longer matched the patient's answers. Now the
    # report gets a new Basic Draft version from the current answers, clearly flagged.
    disabled = db_settings.model_copy(update={"ai_provider": "disabled"})
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, disabled)
    report = _report(db, encounter)
    old_version_id = report.current_version_id

    new = _correct(db, facility, encounter, "q_meds", {"text": "Synthetic Telmisartan 40"})
    drafts.on_answers_changed(db, db.get(Encounter, encounter.id), disabled)

    report = _report(db, encounter)
    versions = _versions(db, report)
    assert len(versions) == 2
    assert report.current_version_id == versions[1].id != old_version_id
    content = versions[1].content
    assert content["draft_kind"] == "basic"
    assert content["label"] == drafts.ANSWERS_CHANGED_LABEL
    assert content["label"].startswith("Answers changed after the previous version")
    assert content["uncertain"][0]["question_ids"] == ["q_meds"]
    meds = [m for m in content["fields"]["medications"] if str(new.id) in m["source_answer_ids"]]
    assert len(meds) == 1 and "Telmisartan" in meds[0]["text"]
    assert report.status == "draft"
    assert db.get(Encounter, encounter.id).status == AWAITING_REVIEW
    event = db.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "report.version_created",
            AuditEvent.target_id == str(report.id),
            AuditEvent.details["reason"].astext == "answers_changed",
        )
    )
    assert event is not None and "Telmisartan" not in str(event.details)


def test_answers_changed_keeps_clinician_notes_and_never_replaces_an_opened_report(
    db, facility, db_settings
):
    disabled = db_settings.model_copy(update={"ai_provider": "disabled"})
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, disabled)
    report = _report(db, encounter)
    base = dict(_versions(db, report)[0].content)
    base["clinician_note"] = "Synthetic note by the clinician"
    drafts.add_version(db, report, base, source_draft_id=None, created_by_id=facility.clinician.id)
    report.opened_by_clinician_at = utcnow()
    db.commit()

    _correct(db, facility, encounter, "q_concern", {"text": "Synthetic cough for a week"})
    drafts.on_answers_changed(db, db.get(Encounter, encounter.id), db_settings)  # mock AI on

    report = _report(db, encounter)
    versions = _versions(db, report)
    # The flagged Basic version is current; the fresh AI draft only waits as a newer draft.
    assert [v.content["draft_kind"] for v in versions] == ["basic", "basic", "basic"]
    assert report.current_version_id == versions[2].id
    assert versions[2].content["label"] == drafts.ANSWERS_CHANGED_LABEL
    assert versions[2].content["clinician_note"] == "Synthetic note by the clinician"
    ai_drafts = db.scalars(
        select(IntakeDraft).where(
            IntakeDraft.encounter_id == encounter.id, IntakeDraft.kind == "ai"
        )
    ).all()
    assert len(ai_drafts) == 1


def test_answers_changed_without_opened_report_gets_a_fresh_ai_version(db, facility, db_settings):
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, db_settings)  # v1 basic, v2 AI

    _correct(db, facility, encounter, "q_concern", {"text": "Synthetic cough for a week"})
    drafts.on_answers_changed(db, db.get(Encounter, encounter.id), db_settings)

    report = _report(db, encounter)
    versions = _versions(db, report)
    assert [v.content["draft_kind"] for v in versions] == ["basic", "ai", "basic", "ai"]
    assert versions[2].content["label"] == drafts.ANSWERS_CHANGED_LABEL
    assert report.current_version_id == versions[3].id
    assert "cough" in versions[3].content["fields"]["chief_concern"]["text"].lower()


def test_ai_result_is_discarded_when_answers_change_while_it_is_made(
    db, db_engine, facility, db_settings, monkeypatch
):
    encounter = make_submitted_encounter(db, facility)

    class _CorrectingProvider:
        """Staff correct an answer (another session) while the provider is working."""

        name = "correcting-test"
        model = "c-1"

        def generate(self, payload, timeout):
            with Session(db_engine, expire_on_commit=False) as other:
                _correct(other, facility, encounter, "q_meds", {"text": "Synthetic Losartan"})
            return MockAIProvider().generate(payload, timeout)

    monkeypatch.setattr(
        ai_service, "get_provider", lambda s, c, db=None: (_CorrectingProvider(), "ok")
    )
    settings = db_settings.model_copy(update={"ai_attempts": 1, "ai_timeout_seconds": 10})

    drafts.on_intake_submitted(db, encounter, settings)

    report = _report(db, encounter)
    assert [v.content["draft_kind"] for v in _versions(db, report)] == ["basic"]
    assert not db.scalars(
        select(IntakeDraft).where(
            IntakeDraft.encounter_id == encounter.id, IntakeDraft.kind == "ai"
        )
    ).all()
    discarded = db.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "draft.discarded", AuditEvent.target_id == str(encounter.id)
        )
    )
    assert discarded is not None and discarded.details["reason"] == "answers_changed"


def test_answer_change_handling_holds_the_report_row_lock(
    db, db_engine, facility, db_settings, monkeypatch
):
    disabled = db_settings.model_copy(update={"ai_provider": "disabled"})
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, disabled)
    report = _report(db, encounter)
    _correct(db, facility, encounter, "q_meds", {"text": "Synthetic Telmisartan 40"})
    seen = {}
    original = drafts._refresh_basic_version

    def spy(*args, **kwargs):
        seen["locked"] = _row_is_locked(db_engine, report.id)
        return original(*args, **kwargs)

    monkeypatch.setattr(drafts, "_refresh_basic_version", spy)
    drafts.on_answers_changed(db, db.get(Encounter, encounter.id), disabled)

    assert seen["locked"] is True
    assert _row_is_locked(db_engine, report.id) is False  # released at commit


def test_answer_change_waits_for_an_approval_in_flight(db, db_engine, facility, db_settings):
    """D-12: an approval holds the report row; the answer-change handling waits for it and
    then marks the freshly approved report for re-review with a rebuilt version."""
    disabled = db_settings.model_copy(update={"ai_provider": "disabled"})
    encounter = make_submitted_encounter(db, facility)
    drafts.on_intake_submitted(db, encounter, disabled)
    report = _report(db, encounter)
    approved_version_id = report.current_version_id
    _correct(db, facility, encounter, "q_meds", {"text": "Synthetic Telmisartan 40"})

    approval = Session(db_engine)
    locked = approval.scalar(
        select(IntakeReport).where(IntakeReport.id == report.id).with_for_update()
    )
    errors = []

    def change_handler():
        with Session(db_engine, expire_on_commit=False) as other:
            try:
                drafts.on_answers_changed(other, other.get(Encounter, encounter.id), disabled)
            except Exception as exc:  # reported by the assertion below
                errors.append(exc)

    worker = threading.Thread(target=change_handler)
    worker.start()
    time.sleep(0.5)
    assert worker.is_alive()  # waiting for the approval's row lock
    locked.status = "approved"
    locked.approved_version_id = approved_version_id
    approval.get(Encounter, encounter.id).status = REVIEWED
    approval.commit()
    approval.close()
    worker.join(timeout=10)

    assert not worker.is_alive() and errors == []
    report = _report(db, encounter)
    assert report.status == "needs_rereview"
    assert report.approved_version_id == approved_version_id
    assert report.current_version_id != approved_version_id
    assert db.get(Encounter, encounter.id).status == AWAITING_REVIEW
