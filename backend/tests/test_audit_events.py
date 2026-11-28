"""Audit API: Facility Admin sees all events, Technical Admin only auth./system., others 403."""

import csv
import io
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app.models import AuditEvent
from tests.factories import make_facility


def _event(db, facility, action, *, created_at=None, actor=None, target_type=None, details=None):
    event = AuditEvent(
        id=uuid.uuid4(),
        clinic_id=facility.clinic.id,
        actor_type="staff" if actor else "system",
        actor_user_id=actor.id if actor else None,
        action=action,
        target_type=target_type,
        target_id=str(uuid.uuid4()),
        details=details or {},
    )
    if created_at is not None:
        event.created_at = created_at
    db.add(event)
    return event


def _seed(db, facility):
    _event(
        db,
        facility,
        "report.approve",
        actor=facility.clinician,
        target_type="report",
        created_at=datetime(2026, 3, 1, 6, 0, tzinfo=UTC),
    )
    _event(
        db,
        facility,
        "report.edit",
        actor=facility.clinician,
        target_type="report",
        created_at=datetime(2026, 3, 2, 6, 0, tzinfo=UTC),
    )
    _event(
        db,
        facility,
        "system.backup_checked",
        target_type="system",
        created_at=datetime(2026, 3, 3, 6, 0, tzinfo=UTC),
    )
    _event(
        db,
        facility,
        "patient.create",
        actor=facility.staff,
        target_type="patient",
        created_at=datetime(2026, 3, 4, 6, 0, tzinfo=UTC),
        details={"note": '=HYPERLINK("http://x")'},
    )
    db.commit()


def _get(client, **params):
    response = client.get("/api/v1/audit-events", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def test_facility_admin_sees_all_events_newest_first(db, facility, make_client):
    _seed(db, facility)
    client = make_client(facility.admin)

    body = _get(client, date_from="2026-03-01", date_to="2026-03-04")

    assert [i["action"] for i in body["items"]] == [
        "patient.create",
        "system.backup_checked",
        "report.edit",
        "report.approve",
    ]
    assert body["total"] == 4
    first = body["items"][0]
    assert first["actor_name"] == facility.staff.full_name
    assert set(first) == {
        "id",
        "created_at",
        "actor_type",
        "actor_user_id",
        "actor_name",
        "action",
        "target_type",
        "target_id",
        "details",
    }


def test_filters_and_pagination(db, facility, make_client):
    _seed(db, facility)
    client = make_client(facility.admin)
    window = {"date_from": "2026-03-01", "date_to": "2026-03-04"}

    assert _get(client, action="report.edit", **window)["total"] == 1
    assert _get(client, action="report.", **window)["total"] == 2
    assert _get(client, action="report*", **window)["total"] == 2
    assert _get(client, target_type="patient", **window)["total"] == 1
    by_actor = _get(client, actor_user_id=str(facility.clinician.id), **window)
    assert {i["action"] for i in by_actor["items"]} == {"report.approve", "report.edit"}
    # Facility-local dates (Asia/Kolkata): 2 March only.
    assert [
        i["action"] for i in _get(client, date_from="2026-03-02", date_to="2026-03-02")["items"]
    ] == ["report.edit"]
    page = _get(client, page=2, page_size=3, **window)
    assert page["total"] == 4 and len(page["items"]) == 1 and page["page"] == 2


def test_technical_admin_sees_only_auth_and_system_events(db, facility, make_client):
    _seed(db, facility)
    client = make_client(facility.tech)

    body = _get(client, date_from="2026-03-01", date_to="2026-03-04")
    assert [i["action"] for i in body["items"]] == ["system.backup_checked"]
    # Their own sign-in is visible; clinical events never are, even when asked for.
    assert any(i["action"] == "auth.sign_in" for i in _get(client)["items"])
    assert _get(client, action="report.approve")["total"] == 0


def test_other_roles_are_refused(facility, make_client):
    for user in (facility.clinician, facility.staff):
        client = make_client(user)
        assert client.get("/api/v1/audit-events").status_code == 403
        assert client.get("/api/v1/audit-events/export").status_code == 403


def test_other_facility_events_are_not_visible(db, facility, make_client):
    other = make_facility(db)
    _seed(db, other)
    body = _get(make_client(facility.admin), date_from="2026-03-01", date_to="2026-03-04")
    assert body["total"] == 0


def test_csv_export(db, facility, make_client):
    _seed(db, facility)
    client = make_client(facility.admin)

    response = client.get(
        "/api/v1/audit-events/export", params={"date_from": "2026-03-01", "date_to": "2026-03-04"}
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"].startswith('attachment; filename="audit-events-')
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0][:2] == ["id", "created_at"] and rows[0][-1] == "details"
    assert [r[5] for r in rows[1:]] == [
        "patient.create",
        "system.backup_checked",
        "report.edit",
        "report.approve",
    ]
    # Details are JSON; a cell that would start a spreadsheet formula is neutralised.
    assert rows[1][8].startswith('{"note"')
    export = db.scalar(
        select(AuditEvent).where(
            AuditEvent.clinic_id == facility.clinic.id, AuditEvent.action == "audit.export"
        )
    )
    assert export.details == {"row_count": 4, "filters": ["date_from", "date_to"]}
    assert export.actor_user_id == facility.admin.id


def test_csv_cells_cannot_start_formulas():
    from app.api.routes.audit_events import _cell

    assert _cell("=SUM(A1)") == "'=SUM(A1)"
    assert _cell("+1") == "'+1"
    assert _cell("report.edit") == "report.edit"
    assert _cell(None) == ""
