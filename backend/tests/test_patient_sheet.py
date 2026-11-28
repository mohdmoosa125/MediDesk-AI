"""Printed patient sheet and kiosk auto-print (spec-kiosk-ai-interview, story 5): sheet token on
kiosk submit, single-use PDF exchange, AI wait then Basic fallback, labels and footer on every
page, tick boxes, staff reprint, audit without patient text. Synthetic data only."""

import re
import time
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import (
    AuditEvent,
    IntakeSession,
    Job,
    PrintedSheet,
    ReportVersion,
    SafetyAlert,
    TestCatalogueEntry,
)
from app.services import patient_sheet, report_pdf
from app.services.clock import utcnow
from app.services.report_service import content_sha256
from tests.factories import make_facility
from tests.intake_helpers import accept_consent, answer, make_intake, start_ok
from tests.test_report_pdf import _page_text as _raw_page_text

FEVER = "Synthetic fever and body ache since 3 days"
FOOTER = (
    "Prepared by AI from the patient's own answers · NOT checked by a doctor · "
    "Not a diagnosis · Suggested tests are not orders"
)


def _page_text(pdf: bytes) -> str:
    """Page text; the WinAnsi middle dot is written as the octal escape \\267."""
    return (
        _raw_page_text(pdf)
        .replace("\\267", "·")
        .replace("\\227", "—")
        .replace("\\(", "(")
        .replace("\\)", ")")
    )


@pytest.fixture
def plain_fonts(monkeypatch):
    """Helvetica keeps page text searchable in the raw PDF streams."""
    monkeypatch.setattr(
        report_pdf, "resolve_fonts", lambda settings: ("Helvetica", "Helvetica-Bold")
    )


def _catalogue(db, clinic, codes=("cbc", "malaria_test")):
    names = {"cbc": "Complete blood count (CBC)", "malaria_test": "Malaria test"}
    for code in codes:
        db.add(
            TestCatalogueEntry(
                id=uuid.uuid4(),
                clinic_id=clinic.id,
                code=code,
                name_en=names[code],
                status="approved",
            )
        )
    db.commit()


def _kiosk_submit(
    db,
    facility,
    make_client,
    *,
    interview=True,
    channel="kiosk",
    language="en",
    urgent=("none",),
    then_urgent=None,
    meds=None,
    allergy="no",
):
    """A complete kiosk (or other channel) intake; returns (setup, client, submit response).
    ``allergy``: "no", "dont_know" or an allergy text (answers "yes" first)."""
    setup = make_intake(db, facility)
    facility.clinic.kiosk_interview_enabled = interview
    facility.clinic.interview_followup_cap = 2
    db.commit()
    client = make_client()
    headers = start_ok(client, setup, channel=channel)
    accept_consent(client, headers, language)
    assert answer(client, headers, "q_urgent", {"choices": list(urgent)}).status_code == 200
    assert answer(client, headers, "q_concern", {"text": FEVER}).status_code == 200
    if then_urgent:  # the patient corrects the answer that raised the alert
        assert (
            answer(client, headers, "q_urgent", {"choices": list(then_urgent)}).status_code == 200
        )
    if interview and channel == "kiosk":
        step = client.get("/api/v1/intake/interview/next", headers=headers).json()
        while step["kind"] == "followup":
            value = {"choice": step["choices"][0]} if step["choices"] else {"text": "Since evening"}
            response = client.post(
                f"/api/v1/intake/interview/turns/{step['turn_id']}/answer",
                json={"answer_state": "answered", "value": value},
                headers=headers,
            )
            assert response.status_code == 200, response.text
            step = response.json()["next"]
    if meds:
        assert answer(client, headers, "q_meds_any", {"choice": "yes"}).status_code == 200
        assert answer(client, headers, "q_meds", {"text": meds}).status_code == 200
    else:
        assert answer(client, headers, "q_meds_any", {"choice": "no"}).status_code == 200
    confirm = ["q_meds_any", "q_allergy_any"] + (["q_meds"] if meds else [])
    if allergy == "no":
        assert answer(client, headers, "q_allergy_any", {"choice": "no"}).status_code == 200
    elif allergy == "dont_know":
        assert answer(client, headers, "q_allergy_any", None, "dont_know").status_code == 200
    else:
        assert answer(client, headers, "q_allergy_any", {"choice": "yes"}).status_code == 200
        assert answer(client, headers, "q_allergy", {"text": allergy}).status_code == 200
        confirm.append("q_allergy")
    done = client.post("/api/v1/intake/confirm", json={"question_ids": confirm}, headers=headers)
    assert done.status_code == 200, done.text
    submitted = client.post("/api/v1/intake/submit", headers=headers)
    assert submitted.status_code == 200, submitted.text
    return setup, client, submitted.json()


def _sheet(client, token):
    return client.post("/api/v1/intake/sheet", headers={"X-Sheet-Token": token})


def _audits(db, clinic_id, action):
    db.expire_all()
    return list(
        db.scalars(
            select(AuditEvent).where(AuditEvent.clinic_id == clinic_id, AuditEvent.action == action)
        )
    )


# ---------------------------------------------------------------------------
# Token
# ---------------------------------------------------------------------------


def test_only_kiosk_interview_submissions_get_a_sheet_token(db, facility, make_client):
    _, _, result = _kiosk_submit(db, facility, make_client)
    assert result["status"] == "submitted"
    assert len(result["sheet_token"]) >= 32

    _, _, phone = _kiosk_submit(db, make_facility(db), make_client, channel="patient_phone")
    assert "sheet_token" not in phone
    _, _, off = _kiosk_submit(db, make_facility(db), make_client, interview=False)
    assert "sheet_token" not in off


def test_token_is_stored_hashed_and_expires_in_ten_minutes(db, facility, make_client):
    setup, _, result = _kiosk_submit(db, facility, make_client)
    row = db.scalar(select(PrintedSheet).where(PrintedSheet.encounter_id == setup.encounter.id))
    assert row.sheet_token_hash and result["sheet_token"] not in row.sheet_token_hash
    assert row.printed_at is None and row.token_used_at is None
    remaining = row.token_expires_at - utcnow()
    assert timedelta(minutes=9) < remaining <= timedelta(minutes=10)


# ---------------------------------------------------------------------------
# Fetch the sheet
# ---------------------------------------------------------------------------


def test_sheet_pdf_content_footer_and_single_use(db, facility, make_client, plain_fonts):
    _catalogue(db, facility.clinic)
    long_meds = ", ".join(f"Medicine number {n} 10 mg" for n in range(90))
    setup, client, result = _kiosk_submit(db, facility, make_client, meds=long_meds)

    response = _sheet(client, result["sheet_token"])

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["cache-control"] == "no-store"
    assert response.content.startswith(b"%PDF")
    text = _page_text(response.content)
    joined = re.sub(r"\) Tj \(", "", text)
    total = int(re.search(r"Page 1 of (\d+)", text).group(1))
    assert total >= 2
    # Footer verbatim on every page, with the sheet id and the 16-hex fingerprint.
    assert joined.count(FOOTER) == total
    # C-03: the boxed banner is on every page too (English only on an English sheet).
    assert joined.count(report_pdf.SHEET_BANNER_HEAD) == total
    assert joined.count(report_pdf.SHEET_BANNER_TEXT) == total
    row = db.scalar(
        select(PrintedSheet).where(
            PrintedSheet.encounter_id == setup.encounter.id, PrintedSheet.printed_at.is_not(None)
        )
    )
    db.refresh(row)
    digest = row.content_sha256
    assert len(digest) == 64
    assert text.count(f"Fingerprint {digest[:16]}") == total
    assert text.count(f"Sheet {str(row.id).split('-')[0].upper()}") == total
    assert digest[16:] not in text
    for page in range(1, total + 1):
        assert f"Page {page} of {total}" in text
    # Header: Facility, patient, token, visit date.
    assert facility.clinic.name in joined
    assert setup.patient.full_name in joined
    assert setup.encounter.token_number in joined
    # Body: the patient's complaint, tick boxes and the doctor's lines.
    assert "fever and body ache since 3 days" in joined
    assert "Suggested tests — for the doctor to decide" in joined
    suggested = db.get(ReportVersion, row.report_version_id).content["suggested_tests"]
    assert suggested  # the mock AI suggests from the approved catalogue
    assert all(test["name"] in joined for test in suggested)
    assert "Needed" in joined and "Not needed" in joined
    assert "Doctor's notes" in joined
    assert "Doctor's name / signature / date" in joined
    assert "Medicine number 89 10 mg" in joined
    assert "Q1:" in joined and "patient said:" in joined
    # Never claims approval, verification or a signature.
    assert not re.search(r"approved|verified|signed", joined, re.I)
    assert "digitally" not in joined.lower()

    again = _sheet(client, result["sheet_token"])
    assert again.status_code == 410
    assert again.json()["error"]["code"] == "sheet_unavailable"


def test_printed_row_audit_and_visit_summary(db, facility, make_client):
    setup, client, result = _kiosk_submit(db, facility, make_client)
    assert _sheet(client, result["sheet_token"]).status_code == 200

    db.expire_all()
    row = db.scalar(
        select(PrintedSheet).where(
            PrintedSheet.printed_at.is_not(None), PrintedSheet.clinic_id == facility.clinic.id
        )
    )
    version = db.get(ReportVersion, row.report_version_id)
    assert row.printed_by_kind == "kiosk" and row.is_reprint is False
    assert row.token_used_at is not None
    assert row.content_sha256 == content_sha256(version.content)

    [event] = _audits(db, facility.clinic.id, "sheet.printed")
    assert set(event.details) == {"sheet_id", "report_version_id", "fingerprint", "kind"}
    assert event.details["kind"] == "kiosk"
    assert event.details["fingerprint"] == row.content_sha256[:16]
    assert FEVER not in str(event.details) and setup.patient.full_name not in str(event.details)

    detail = make_client(facility.staff).get(f"/api/v1/encounters/{setup.encounter.id}")
    assert detail.json()["sheet"]["printed_at"] is not None
    assert detail.json()["sheet"]["is_reprint"] is False


@pytest.mark.parametrize("header", [None, "", "not-a-real-token"])
def test_unknown_or_missing_token_is_refused(db, facility, make_client, header):
    client = make_client()
    headers = {"X-Sheet-Token": header} if header is not None else {}
    response = client.post("/api/v1/intake/sheet", headers=headers)
    assert response.status_code == 410
    assert response.json()["error"]["code"] == "sheet_unavailable"


def test_expired_token_is_refused(db, facility, make_client):
    setup, client, result = _kiosk_submit(db, facility, make_client)
    row = db.scalar(select(PrintedSheet).where(PrintedSheet.encounter_id == setup.encounter.id))
    row.token_expires_at = utcnow() - timedelta(seconds=1)
    db.commit()

    response = _sheet(client, result["sheet_token"])

    assert response.status_code == 410
    assert response.json()["error"]["code"] == "sheet_unavailable"
    db.expire_all()
    assert db.get(PrintedSheet, row.id).printed_at is None


def test_token_in_query_string_is_not_accepted(db, facility, make_client):
    _, client, result = _kiosk_submit(db, facility, make_client)
    response = client.post(f"/api/v1/intake/sheet?token={result['sheet_token']}")
    assert response.status_code == 410


# ---------------------------------------------------------------------------
# AI wait and Basic fallback
# ---------------------------------------------------------------------------


def test_slow_ai_waits_then_prints_the_basic_version(
    db, facility, make_client, db_settings, plain_fonts
):
    _catalogue(db, facility.clinic)
    client = make_client()  # app already started: the worker flag below only changes the queue
    db_settings.ai_worker_enabled = True
    db_settings.sheet_ai_wait_seconds = 1.2
    setup, client, result = _kiosk_submit(db, facility, lambda: client)
    assert db.scalar(select(Job).where(Job.encounter_id == setup.encounter.id)).status == "queued"

    started = time.monotonic()
    response = _sheet(client, result["sheet_token"])
    elapsed = time.monotonic() - started

    assert response.status_code == 200, response.text
    assert 1.0 <= elapsed < 8
    joined = re.sub(r"\) Tj \(", "", _page_text(response.content))
    assert "No test suggestions" in joined  # the Basic Draft never suggests tests
    db.expire_all()
    row = db.scalar(
        select(PrintedSheet).where(
            PrintedSheet.printed_at.is_not(None), PrintedSheet.clinic_id == facility.clinic.id
        )
    )
    assert db.get(ReportVersion, row.report_version_id).content["draft_kind"] == "basic"


def test_finished_ai_job_does_not_wait(db, facility, make_client, db_settings):
    db_settings.ai_worker_enabled = True
    db_settings.sheet_ai_wait_seconds = 30
    setup = make_intake(db, facility)
    started = time.monotonic()
    patient_sheet.wait_for_ai(db, setup.encounter.id, db_settings)
    assert time.monotonic() - started < 1


def test_ai_draft_is_used_when_ready(db, facility, make_client, plain_fonts):
    _catalogue(db, facility.clinic)
    _, client, result = _kiosk_submit(db, facility, make_client)  # worker off: AI runs inline
    joined = re.sub(r"\) Tj \(", "", _page_text(_sheet(client, result["sheet_token"]).content))
    assert "Malaria test" in joined or "Complete blood count (CBC)" in joined
    assert "No test suggestions" not in joined


def test_no_catalogue_prints_no_test_suggestions(db, facility, make_client, plain_fonts):
    _, client, result = _kiosk_submit(db, facility, make_client)
    joined = re.sub(r"\) Tj \(", "", _page_text(_sheet(client, result["sheet_token"]).content))
    assert "No test suggestions" in joined
    assert "Suggested tests — for the doctor to decide" in joined


# ---------------------------------------------------------------------------
# Alerts and language
# ---------------------------------------------------------------------------


def test_safety_alert_is_listed_in_neutral_wording(db, facility, make_client, plain_fonts):
    _, client, result = _kiosk_submit(db, facility, make_client, urgent=("chest_pain",))
    joined = re.sub(r"\) Tj \(", "", _page_text(_sheet(client, result["sheet_token"]).content))
    assert "Safety alerts" in joined
    assert "Patient answered: Chest pain" in joined


def test_no_alert_box_without_alerts(db, facility, make_client, plain_fonts):
    _, client, result = _kiosk_submit(db, facility, make_client)
    joined = re.sub(r"\) Tj \(", "", _page_text(_sheet(client, result["sheet_token"]).content))
    assert "Safety alerts" not in joined


def test_hindi_session_uses_hindi_headings(db, facility, make_client):
    setup, client, result = _kiosk_submit(db, facility, make_client, language="hi")
    assert patient_sheet._language(db, setup.encounter.id) == "hi"
    response = _sheet(client, result["sheet_token"])
    assert response.status_code == 200, response.text
    assert response.content.startswith(b"%PDF")
    assert report_pdf.SHEET_LABELS["hi"]["chief"] != report_pdf.SHEET_LABELS["en"]["chief"]
    for words in report_pdf.SHEET_LABELS["hi"].values():
        if isinstance(words, str):
            assert not re.search(r"approved|verified|signed", words, re.I)


# ---------------------------------------------------------------------------
# Reprint
# ---------------------------------------------------------------------------


def test_reprint_is_the_same_version_marked_and_audited(db, facility, make_client, plain_fonts):
    setup, client, result = _kiosk_submit(db, facility, make_client)
    first = _sheet(client, result["sheet_token"])
    staff = make_client(facility.staff)

    response = staff.post(f"/api/v1/encounters/{setup.encounter.id}/sheet/reprint")

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["cache-control"] == "no-store"
    joined = re.sub(r"\) Tj \(", "", _page_text(response.content))
    assert "Reprint" in joined and "Reprint" not in re.sub(
        r"\) Tj \(", "", _page_text(first.content)
    )
    assert FOOTER in joined
    db.expire_all()
    rows = list(
        db.scalars(
            select(PrintedSheet)
            .where(
                PrintedSheet.printed_at.is_not(None), PrintedSheet.clinic_id == facility.clinic.id
            )
            .order_by(PrintedSheet.printed_at)
        )
    )
    original, copy = rows
    assert copy.is_reprint is True and copy.printed_by_kind == "staff"
    assert copy.printed_by_user_id == facility.staff.id
    assert copy.report_version_id == original.report_version_id
    assert copy.content_sha256 == original.content_sha256
    assert f"Fingerprint {original.content_sha256[:16]}" in joined
    [event] = _audits(db, facility.clinic.id, "sheet.reprinted")
    assert event.details["kind"] == "staff"
    assert event.details["fingerprint"] == original.content_sha256[:16]
    assert FEVER not in str(event.details)

    detail = staff.get(f"/api/v1/encounters/{setup.encounter.id}").json()
    assert detail["sheet"]["is_reprint"] is True


def test_reprint_keeps_the_printed_version_after_a_newer_one_exists(
    db, facility, make_client, plain_fonts
):
    setup, client, result = _kiosk_submit(db, facility, make_client)
    assert _sheet(client, result["sheet_token"]).status_code == 200
    review = make_client(facility.clinician)
    report = review.get(f"/api/v1/encounters/{setup.encounter.id}/review").json()["report"]
    current = report["current_version"]
    content = {**current["content"], "clinician_note": "Added later by the doctor"}
    assert (
        review.post(
            f"/api/v1/reports/{report['id']}/versions",
            json={"base_version_id": current["id"], "content": content},
        ).status_code
        == 200
    )

    response = make_client(facility.clinician).post(
        f"/api/v1/encounters/{setup.encounter.id}/sheet/reprint"
    )

    assert response.status_code == 200
    db.expire_all()
    printed = db.scalars(
        select(PrintedSheet).where(
            PrintedSheet.printed_at.is_not(None), PrintedSheet.clinic_id == facility.clinic.id
        )
    ).all()
    assert {p.report_version_id for p in printed} == {uuid.UUID(current["id"])}


def test_staff_print_when_the_kiosk_never_printed(db, facility, make_client, plain_fonts):
    """The kiosk could not print (token unused): staff print the current version."""
    setup, _, _ = _kiosk_submit(db, facility, make_client)
    staff = make_client(facility.staff)

    response = staff.post(f"/api/v1/encounters/{setup.encounter.id}/sheet/reprint")

    assert response.status_code == 200, response.text
    joined = re.sub(r"\) Tj \(", "", _page_text(response.content))
    assert "Reprint" not in joined and FOOTER in joined
    db.expire_all()
    [row] = db.scalars(
        select(PrintedSheet).where(
            PrintedSheet.encounter_id == setup.encounter.id, PrintedSheet.printed_at.is_not(None)
        )
    ).all()
    assert row.printed_by_kind == "staff" and row.is_reprint is False
    assert row.printed_by_user_id == facility.staff.id
    [event] = _audits(db, facility.clinic.id, "sheet.printed")
    assert event.details["kind"] == "staff"
    assert not _audits(db, facility.clinic.id, "sheet.reprinted")
    assert staff.get(f"/api/v1/encounters/{setup.encounter.id}").json()["sheet"] is not None


def test_staff_print_without_a_report_is_conflict(db, facility, make_client):
    setup = make_intake(db, facility)  # visit with no submitted intake, so no report
    response = make_client(facility.staff).post(
        f"/api/v1/encounters/{setup.encounter.id}/sheet/reprint"
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "no_report"


def test_reprint_permissions_and_tenancy(db, facility, make_client):
    setup, client, result = _kiosk_submit(db, facility, make_client)
    assert _sheet(client, result["sheet_token"]).status_code == 200
    url = f"/api/v1/encounters/{setup.encounter.id}/sheet/reprint"
    outsider = make_facility(db)

    assert make_client(outsider.staff).post(url).status_code == 404
    assert make_client(facility.tech).post(url).status_code == 403
    assert make_client().post(url).status_code == 401
    for user in (facility.admin, facility.clinician, facility.staff):
        assert make_client(user).post(url).status_code == 200


def test_approved_report_pdf_is_unchanged(db, facility, make_client):
    """The approved-report route and builder are not touched by the sheet."""
    assert report_pdf.FOOTER_TEXT == "AI-assisted intake draft — not a diagnosis or treatment plan."
    assert report_pdf.SHEET_FOOTER_TEXT == FOOTER


# ---------------------------------------------------------------------------
# AI wait: connection released, bounded, finished or mid-wait jobs
# ---------------------------------------------------------------------------


def _worker_on(db_settings, seconds=5.0):
    db_settings.ai_worker_enabled = True
    db_settings.sheet_ai_wait_seconds = seconds


def _open_job(db, facility, encounter, status="queued"):
    db.add(
        Job(
            id=uuid.uuid4(),
            clinic_id=facility.clinic.id,
            kind="ai_draft",
            encounter_id=encounter.id,
            status=status,
        )
    )
    db.commit()


def test_wait_for_ai_skips_waiting_for_a_finished_job(db, facility, db_settings, monkeypatch):
    _worker_on(db_settings, 30)
    setup = make_intake(db, facility)
    _open_job(db, facility, setup.encounter, "done")
    monkeypatch.setattr(patient_sheet.time, "sleep", lambda s: pytest.fail("must not sleep"))
    patient_sheet.wait_for_ai(db, setup.encounter.id, db_settings)


def test_job_finishing_mid_wait_prints_the_ai_version(
    db, db_engine, facility, make_client, db_settings, monkeypatch, plain_fonts
):
    from sqlalchemy.orm import sessionmaker

    from app.services import ai_jobs

    _catalogue(db, facility.clinic)
    client = make_client()
    _worker_on(db_settings, 10)
    setup, client, result = _kiosk_submit(db, facility, lambda: client)
    assert db.scalar(select(Job).where(Job.encounter_id == setup.encounter.id)).status == "queued"
    factory = sessionmaker(bind=db_engine, expire_on_commit=False)
    sleeps = []

    def fake_sleep(seconds):
        sleeps.append(seconds)
        ai_jobs.run_pending(factory, db_settings, clinic_id=facility.clinic.id)

    monkeypatch.setattr(patient_sheet.time, "sleep", fake_sleep)

    response = _sheet(client, result["sheet_token"])

    assert response.status_code == 200, response.text
    assert len(sleeps) == 1  # the job finished during the first wait: no further polling
    db.expire_all()
    row = db.scalar(
        select(PrintedSheet).where(
            PrintedSheet.printed_at.is_not(None), PrintedSheet.clinic_id == facility.clinic.id
        )
    )
    content = db.get(ReportVersion, row.report_version_id).content
    assert content["draft_kind"] == "ai" and content["suggested_tests"]


def test_wait_releases_the_transaction_before_sleeping(db, facility, db_settings, monkeypatch):
    _worker_on(db_settings, 5)
    setup = make_intake(db, facility)
    _open_job(db, facility, setup.encounter)
    states = []

    def fake_sleep(seconds):
        states.append(db.in_transaction())
        db.query(Job).filter(Job.encounter_id == setup.encounter.id).update({"status": "done"})
        db.commit()

    monkeypatch.setattr(patient_sheet.time, "sleep", fake_sleep)
    patient_sheet.wait_for_ai(db, setup.encounter.id, db_settings)

    assert states == [False]


def test_full_wait_slots_print_without_waiting(db, facility, db_settings, monkeypatch):
    import threading

    _worker_on(db_settings, 30)
    setup = make_intake(db, facility)
    _open_job(db, facility, setup.encounter)
    slots = threading.BoundedSemaphore(1)
    assert slots.acquire(blocking=False)  # every slot is taken
    monkeypatch.setattr(patient_sheet, "_WAIT_SLOTS", slots)
    monkeypatch.setattr(patient_sheet.time, "sleep", lambda s: pytest.fail("must not sleep"))

    patient_sheet.wait_for_ai(db, setup.encounter.id, db_settings)


# ---------------------------------------------------------------------------
# Alerts, language, throttle, PDF failure
# ---------------------------------------------------------------------------


def test_alert_of_a_corrected_answer_is_not_printed(db, facility, make_client, plain_fonts):
    setup, client, result = _kiosk_submit(
        db, facility, make_client, urgent=("chest_pain",), then_urgent=("none",)
    )
    alerts = db.scalars(select(SafetyAlert).where(SafetyAlert.encounter_id == setup.encounter.id))
    assert alerts.all()  # the alert exists; only its trigger answer was corrected

    joined = re.sub(r"\) Tj \(", "", _page_text(_sheet(client, result["sheet_token"]).content))

    assert "Safety alerts" not in joined and "Chest pain" not in joined


def test_hindi_labels_come_from_the_kiosk_session_that_issued_the_token(
    db, facility, make_client, monkeypatch
):
    setup, client, result = _kiosk_submit(
        db, facility, make_client, language="hi", urgent=("chest_pain",)
    )
    # A later phone session in English must not decide the sheet's language.
    db.add(
        IntakeSession(
            id=uuid.uuid4(),
            clinic_id=facility.clinic.id,
            encounter_id=setup.encounter.id,
            code=uuid.uuid4().hex[:10].upper(),
            channel="patient_phone",
            status="expired",
            language="en",
            respondent="patient",
            expires_at=utcnow(),
            confirmed_question_ids=[],
        )
    )
    db.commit()
    captured = {}
    real = patient_sheet.build_patient_sheet_pdf

    def spy(**kwargs):
        captured.update(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(patient_sheet, "build_patient_sheet_pdf", spy)

    assert _sheet(client, result["sheet_token"]).status_code == 200

    assert captured["language"] == "hi"
    hindi = report_pdf.SHEET_LABELS["hi"]
    assert captured["alert_lines"] == [f"{hindi['answered']} सीने में दर्द"]
    assert hindi["no_tests"] != "No test suggestions"
    assert hindi["chief"] != report_pdf.SHEET_LABELS["en"]["chief"]


def test_failed_token_claims_are_throttled(db, facility, make_client):
    client = make_client()
    limiter = client.app.state.intake_start_limiter
    for _ in range(limiter.max_failures):
        assert _sheet(client, "wrong-token").status_code == 410
    response = _sheet(client, "wrong-token")
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "rate_limited"


def test_pdf_failure_leaves_the_token_unused_and_a_retry_works(
    db, facility, make_client, monkeypatch
):
    setup, client, result = _kiosk_submit(db, facility, make_client)
    real = patient_sheet.build_patient_sheet_pdf
    calls = []

    def flaky(**kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("font problem")
        return real(**kwargs)

    monkeypatch.setattr(patient_sheet, "build_patient_sheet_pdf", flaky)

    failed = _sheet(client, result["sheet_token"])

    assert failed.status_code == 503
    assert failed.json()["error"]["code"] == "sheet_failed"
    db.expire_all()
    row = db.scalar(select(PrintedSheet).where(PrintedSheet.encounter_id == setup.encounter.id))
    assert row.token_used_at is None and row.printed_at is None
    assert not _audits(db, facility.clinic.id, "sheet.printed")

    retry = _sheet(client, result["sheet_token"])
    assert retry.status_code == 200 and retry.content.startswith(b"%PDF")
    db.expire_all()
    assert db.get(PrintedSheet, row.id).printed_at is not None


def test_followup_answers_print_with_their_question_numbered_consecutively(
    db, facility, make_client, plain_fonts
):
    setup, client, result = _kiosk_submit(db, facility, make_client)  # two follow-up turns
    joined = re.sub(r"\) Tj \(", "", _page_text(_sheet(client, result["sheet_token"]).content))

    db.expire_all()
    from app.models import InterviewAnswer, InterviewTurn

    rows = db.execute(
        select(InterviewTurn.question_text, InterviewAnswer.value)
        .join(InterviewAnswer, InterviewAnswer.turn_id == InterviewTurn.id)
        .where(InterviewTurn.encounter_id == setup.encounter.id)
        .order_by(InterviewTurn.seq)
    ).all()
    assert len(rows) == 2
    assert re.findall(r"Q(\d+):", joined) == ["1", "2"]
    for question, value in rows:
        answer = value.get("text") or value.get("choice")
        # The question text sits directly before the patient's answer.
        assert f"{question} — Patient: '{answer}'" in joined


# ---------------------------------------------------------------------------
# C-03 banner and C-04 empty medicines / allergies
# ---------------------------------------------------------------------------


def _joined(client, result) -> str:
    response = _sheet(client, result["sheet_token"])
    assert response.status_code == 200, response.text
    return re.sub(r"\) Tj \(", "", _page_text(response.content))


def test_patient_said_no_prints_patient_said_none(db, facility, make_client, plain_fonts):
    _, client, result = _kiosk_submit(db, facility, make_client)  # meds "no", allergies "no"
    section = _joined(client, result).split("Medicines and allergies")[1]
    # The draft states the "No" answer itself; if it did not, the gate prints "Patient said:
    # none" (see test_english_sheet_banner_has_no_hindi). Never "Nothing recorded".
    assert section.count("Patient answered: No") + section.count("Patient said: none") >= 2
    assert "Nothing recorded" not in section
    assert "Not answered" not in section


def test_unanswered_allergy_prints_ask_the_patient_never_none(
    db, facility, make_client, plain_fonts
):
    _, client, result = _kiosk_submit(db, facility, make_client, allergy="dont_know")
    joined = _joined(client, result)
    section = joined.split("Medicines and allergies")[1]
    allergies = section.split("Allergies", 1)[1]
    assert "Not answered — ask the patient" in allergies
    assert "Patient said: none" not in allergies
    assert "Nothing recorded" not in allergies
    # Medicines were answered "no".
    assert "Not answered" not in section.split("Allergies", 1)[0]


def test_allergy_given_prints_the_statement(db, facility, make_client, plain_fonts):
    _, client, result = _kiosk_submit(db, facility, make_client, allergy="Synthetic dust allergy")
    allergies = _joined(client, result).split("Medicines and allergies")[1].split("Allergies", 1)[1]
    assert "dust" in allergies
    assert "Not answered" not in allergies and "Patient said: none" not in allergies


def _sheet_kwargs(db, facility, make_client, monkeypatch, **submit):
    """Submit, print once and return the kwargs the sheet builder received."""
    _, client, result = _kiosk_submit(db, facility, make_client, **submit)
    captured = {}
    real = patient_sheet.build_patient_sheet_pdf

    def spy(**kwargs):
        captured.update(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(patient_sheet, "build_patient_sheet_pdf", spy)
    assert _sheet(client, result["sheet_token"]).status_code == 200
    return captured


def test_gate_states_come_from_the_original_answers(db, facility, make_client, monkeypatch):
    captured = _sheet_kwargs(db, facility, make_client, monkeypatch, allergy="dont_know")
    assert captured["gate_states"] == {"medications": "said_none"}
    captured = _sheet_kwargs(db, make_facility(db), make_client, monkeypatch, meds="Synthetic A")
    assert captured["gate_states"] == {"medications": "said_yes", "allergies": "said_none"}


def _render_lines(monkeypatch, settings, language, gate_states, fields=None):
    """Build a sheet directly and capture every draw_line text and Paragraph markup."""
    from types import SimpleNamespace

    drawn: list[str] = []
    real_draw = report_pdf.draw_line

    def spy_draw(canvas, text, **kwargs):
        drawn.append(text)
        return real_draw(canvas, text, **kwargs)

    monkeypatch.setattr(report_pdf, "draw_line", spy_draw)
    paragraphs: list[str] = []
    real_paragraph = report_pdf.Paragraph

    def spy_paragraph(text, *args, **kwargs):
        paragraphs.append(text)
        return real_paragraph(text, *args, **kwargs)

    monkeypatch.setattr(report_pdf, "Paragraph", spy_paragraph)
    clinic = SimpleNamespace(name="Synthetic Clinic")
    patient = SimpleNamespace(full_name="Synthetic Patient")
    from datetime import date

    encounter = SimpleNamespace(token_number="A-1", visit_date=date(2026, 11, 25))
    pdf = report_pdf.build_patient_sheet_pdf(
        content={"fields": fields or {}},
        clinic=clinic,
        patient=patient,
        encounter=encounter,
        language=language,
        alert_lines=[],
        followup_questions={},
        sheet_id="ABC",
        fingerprint="0" * 16,
        is_reprint=False,
        settings=settings,
        gate_states=gate_states,
    )
    assert pdf.startswith(b"%PDF")
    return drawn, paragraphs


def test_hindi_sheet_banner_is_bilingual_on_every_page(monkeypatch, db_settings):
    drawn, paragraphs = _render_lines(monkeypatch, db_settings, "hi", {})
    pages = sum(1 for line in drawn if line.startswith("पृष्ठ "))
    assert pages >= 1
    head = f"{report_pdf.SHEET_BANNER_HEAD} · {report_pdf.SHEET_BANNER_HEAD_HI}"
    assert drawn.count(head) == pages
    assert drawn.count(report_pdf.SHEET_BANNER_TEXT) == pages
    assert drawn.count(report_pdf.SHEET_BANNER_TEXT_HI) == pages
    for text in (head, report_pdf.SHEET_BANNER_TEXT, report_pdf.SHEET_BANNER_TEXT_HI):
        assert not re.search(r"approved|verified|signed", text, re.I)
    # No gate answers: both empty sections say "ask the patient" in Hindi, in bold.
    hindi = report_pdf.SHEET_LABELS["hi"]
    assert paragraphs.count(f"<b>{hindi['not_answered']}</b>") == 2


def test_english_sheet_banner_has_no_hindi(monkeypatch, db_settings):
    drawn, paragraphs = _render_lines(
        monkeypatch, db_settings, "en", {"medications": "said_yes", "allergies": "said_none"}
    )
    assert report_pdf.SHEET_BANNER_HEAD in drawn
    assert report_pdf.SHEET_BANNER_TEXT_HI not in drawn
    english = report_pdf.SHEET_LABELS["en"]
    assert f"<b>{english['said_yes_no_details']}</b>" in paragraphs
    assert english["said_none"] in paragraphs
