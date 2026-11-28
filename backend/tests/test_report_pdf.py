"""PDF only for Approved Reports, rendered from the approved version, identifiers on every
page, escaped user text, random filename, audited."""

import base64
import copy
import re
import zlib

import pytest
from sqlalchemy import select

from app.models import AuditEvent, IntakeReport
from app.services import drafts, report_pdf
from app.services.report_pdf import _p
from tests.factories import make_facility
from tests.report_helpers import DEFAULT_ANSWERS, PATIENT_NAME, make_submitted_encounter


@pytest.fixture
def plain_fonts(monkeypatch):
    """Helvetica keeps page text searchable in the raw PDF streams."""
    monkeypatch.setattr(
        report_pdf, "resolve_fonts", lambda settings: ("Helvetica", "Helvetica-Bold")
    )


def _setup(db, facility, db_settings, answers=None):
    encounter = make_submitted_encounter(db, facility, answers)
    drafts.on_intake_submitted(db, encounter, db_settings)
    db.expire_all()
    report = db.scalar(select(IntakeReport).where(IntakeReport.encounter_id == encounter.id))
    return encounter, report


def _approve(client, encounter, edit=None):
    review = client.get(f"/api/v1/encounters/{encounter.id}/review").json()
    version = review["report"]["current_version"]
    if edit is not None:
        content = copy.deepcopy(version["content"])
        edit(content)
        saved = client.post(
            f"/api/v1/reports/{review['report']['id']}/versions",
            json={"base_version_id": version["id"], "content": content},
        )
        assert saved.status_code == 200, saved.text
        version = saved.json()["current_version"]
    response = client.post(
        f"/api/v1/reports/{review['report']['id']}/approve",
        json={"version_id": version["id"], "identity_confirmed": True, "content_checked": True},
    )
    assert response.status_code == 200, response.text


def _page_text(pdf: bytes) -> str:
    """Concatenate (decompressed) content streams of a ReportLab PDF."""
    chunks = []
    for match in re.finditer(rb"(?<!end)stream\r?\n(.*?)\r?\n?endstream", pdf, re.S):
        data = match.group(1).strip()
        if data.endswith(b"~>"):  # ReportLab wraps streams in ASCII85
            data = base64.a85decode(data[:-2].replace(b"\n", b"").replace(b"\r", b""))
        try:
            data = zlib.decompress(data)
        except zlib.error:
            pass
        chunks.append(data.decode("latin-1"))
    return "\n".join(chunks)


def test_pdf_refused_for_draft_reports(db, facility, db_settings, make_client):
    _encounter, report = _setup(db, facility, db_settings)
    response = make_client(facility.clinician).get(f"/api/v1/reports/{report.id}/pdf")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "not_approved"
    assert response.json()["error"]["message"] == "Only approved reports can be printed."


def test_pdf_of_approved_report(db, facility, db_settings, make_client, plain_fonts):
    encounter, report = _setup(db, facility, db_settings)
    _approve(make_client(facility.clinician), encounter)

    for user in (facility.clinician, facility.staff, facility.admin):
        response = make_client(user).get(f"/api/v1/reports/{report.id}/pdf")
        assert response.status_code == 200, response.text
        assert response.content.startswith(b"%PDF")
        assert response.headers["content-type"] == "application/pdf"
        disposition = response.headers["content-disposition"]
        assert re.fullmatch(r'inline; filename="intake-report-[0-9a-f]{8}\.pdf"', disposition)
        assert "ramesh" not in disposition.lower()

    download = make_client(facility.staff).get(f"/api/v1/reports/{report.id}/pdf?download=1")
    assert download.headers["content-disposition"].startswith("attachment;")

    text = _page_text(download.content)
    assert "Page 1 of" in text
    assert PATIENT_NAME in text
    assert "not a diagnosis or treatment plan." in text
    assert "Metformin 500mg" in text
    assert "Approved electronically by" in text
    assert "digitally signed" not in text.lower()

    events = db.scalars(
        select(AuditEvent).where(
            AuditEvent.action == "report.pdf_download", AuditEvent.target_id == str(report.id)
        )
    ).all()
    assert len(events) == 4
    assert all(PATIENT_NAME not in str(e.details) for e in events)


def test_pdf_has_header_and_footer_on_every_page(
    db, facility, db_settings, make_client, plain_fonts
):
    answers = dict(DEFAULT_ANSWERS)
    answers["q_meds"] = {"text": ", ".join(f"Medicine number {n} 10 mg" for n in range(90))}
    encounter, report = _setup(db, facility, db_settings, answers)
    _approve(make_client(facility.clinician), encounter)

    pdf = make_client(facility.clinician).get(f"/api/v1/reports/{report.id}/pdf").content
    text = _page_text(pdf)

    total = int(re.search(r"Page 1 of (\d+)", text).group(1))
    assert total >= 2
    for page in range(1, total + 1):
        assert f"Page {page} of {total}" in text
    assert text.count("not a diagnosis or treatment plan.") == total
    assert text.count(f"Patient: {PATIENT_NAME}") == total


def test_pdf_uses_the_approved_version_and_escapes_markup(
    db, facility, db_settings, make_client, plain_fonts
):
    encounter, report = _setup(db, facility, db_settings)

    def edit(content):
        content["clinician_note"] = "Check <b>bold</b> & <para>tags</para> are shown as text"

    _approve(make_client(facility.clinician), encounter, edit=edit)

    response = make_client(facility.clinician).get(f"/api/v1/reports/{report.id}/pdf")

    assert response.status_code == 200, response.text
    text = _page_text(response.content)
    assert "Report version 3" in text
    # The markup is drawn as literal characters (fragments joined), not interpreted.
    joined = re.sub(r"\) Tj \(", "", text)
    assert "Check <b>bold</b> & <para>tags</para> are shown as text" in joined


def test_pdf_renders_hindi_text_with_default_fonts(db, facility, db_settings, make_client):
    answers = dict(DEFAULT_ANSWERS)
    answers["q_concern"] = {"text": "दो दिन से सिर में दर्द है"}
    encounter, report = _setup(db, facility, db_settings, answers)
    _approve(make_client(facility.clinician), encounter)

    response = make_client(facility.clinician).get(f"/api/v1/reports/{report.id}/pdf")

    assert response.status_code == 200
    assert response.content.startswith(b"%PDF")


def test_pdf_permissions_and_tenancy(db, facility, db_settings, make_client):
    encounter, report = _setup(db, facility, db_settings)
    _approve(make_client(facility.clinician), encounter)
    outsider = make_facility(db)

    assert make_client(facility.tech).get(f"/api/v1/reports/{report.id}/pdf").status_code == 403
    assert make_client(outsider.staff).get(f"/api/v1/reports/{report.id}/pdf").status_code == 404
    assert (
        make_client(outsider.clinician).get(f"/api/v1/reports/{report.id}/pdf").status_code == 404
    )


def test_paragraph_escaping():
    assert _p("a < b & c > d\nnext") == "a &lt; b &amp; c &gt; d<br/>next"
    assert _p(None) == ""


def test_footer_lines():
    assert report_pdf.footer_lines(None, None, None) == [report_pdf.FOOTER_TEXT]
    lines = report_pdf.footer_lines("Dr Synthetic", "18 Nov 2026, 14:05 IST", "ab" * 32)
    assert lines == [
        report_pdf.FOOTER_TEXT,
        "Approved electronically by Dr Synthetic on 18 Nov 2026, 14:05 IST · "
        "Approval fingerprint: " + "ab" * 8,
    ]
    assert "sign" not in " ".join(lines).lower()


def test_pdf_footer_carries_the_approval_fingerprint(
    db, facility, db_settings, make_client, plain_fonts
):
    from app.models import ClinicalReview

    answers = dict(DEFAULT_ANSWERS)
    answers["q_meds"] = {"text": ", ".join(f"Medicine number {n} 10 mg" for n in range(90))}
    encounter, report = _setup(db, facility, db_settings, answers)
    _approve(make_client(facility.clinician), encounter)
    db.expire_all()
    digest = db.scalar(
        select(ClinicalReview.content_sha256).where(ClinicalReview.report_id == report.id)
    )
    assert digest and len(digest) == 64

    text = _page_text(make_client(facility.staff).get(f"/api/v1/reports/{report.id}/pdf").content)
    total = int(re.search(r"Page 1 of (\d+)", text).group(1))
    assert text.count(f"Approval fingerprint: {digest[:16]}") == total
    assert text.count(f"Approved electronically by {facility.clinician.full_name} on ") == total
    assert digest[16:] not in text  # only the 16-character fingerprint is printed

    verified = make_client(facility.staff).get(
        f"/api/v1/reports/{report.id}/verify?fingerprint={digest[:16]}"
    )
    assert verified.json()["match"] is True


def test_header_line_shrinks_instead_of_wrapping():
    import io

    from reportlab.pdfgen.canvas import Canvas

    canvas = Canvas(io.BytesIO())
    short = report_pdf.draw_line(
        canvas, "Patient: Asha", x=0, baseline=100, width=300, font="Helvetica", size=9
    )
    long = report_pdf.draw_line(
        canvas,
        "Patient: " + "Very Long Name " * 8,
        x=0,
        baseline=100,
        width=300,
        font="Helvetica",
        size=9,
    )
    huge = report_pdf.draw_line(
        canvas, "x " * 400, x=0, baseline=100, width=300, font="Helvetica", size=9
    )
    assert short == 9
    assert report_pdf.MIN_LINE_FONT_SIZE <= long < 9
    assert huge == report_pdf.MIN_LINE_FONT_SIZE  # clipped to one line at the smallest size


def test_header_and_footer_names_are_drawn_with_markup_escaped(
    db, facility, db_settings, make_client, plain_fonts
):
    """Header/footer names go through Paragraph (for Devanagari shaping): markup characters in
    names must still be shown literally, never interpreted."""
    from app.models import Patient

    encounter, report = _setup(db, facility, db_settings)
    patient = db.get(Patient, encounter.patient_id)
    patient.full_name = "Asha <b>Tag</b> & Co"
    db.commit()
    _approve(make_client(facility.clinician), encounter)

    pdf = make_client(facility.clinician).get(f"/api/v1/reports/{report.id}/pdf").content
    joined = re.sub(r"\) Tj \(", "", _page_text(pdf))
    assert "Patient: Asha <b>Tag</b> & Co " in joined


def test_pdf_prints_the_follow_up_history_but_not_test_suggestions(
    db, facility, db_settings, make_client, plain_fonts
):
    """Story 4: the approved report prints the kiosk follow-up history; AI test suggestions
    appear only on the kiosk patient sheet, never on the approved report."""
    from tests.test_report_interview import _add_turn, _catalogue

    _catalogue(db, facility.clinic, approved=("cbc", "malaria_test"))
    encounter = make_submitted_encounter(
        db,
        facility,
        {
            "q_concern": {"text": "Synthetic fever since 3 days"},
            "q_meds_any": {"choice": "no"},
            "q_allergy_any": {"choice": "no"},
        },
    )
    _add_turn(
        db, encounter, 1, "When did this problem start?", ("answered", {"text": "Sunday night"})
    )
    drafts.on_intake_submitted(db, encounter, db_settings)
    db.expire_all()
    report = db.scalar(select(IntakeReport).where(IntakeReport.encounter_id == encounter.id))
    client = make_client(facility.clinician)
    review = client.get(f"/api/v1/encounters/{encounter.id}/review").json()
    content = review["report"]["current_version"]["content"]
    assert [t["code"] for t in content["suggested_tests"]] == ["cbc", "malaria_test"]
    _approve(client, encounter)

    text = _page_text(client.get(f"/api/v1/reports/{report.id}/pdf").content)
    # PDF text streams escape parentheses, so check the title in two parts.
    assert "History of the complaint" in text and "kiosk follow-up questions" in text
    assert "Sunday night" in text
    for suggestion in content["suggested_tests"]:
        assert suggestion["name"] not in text
    assert "Malaria" not in text and "Suggested tests" not in text
