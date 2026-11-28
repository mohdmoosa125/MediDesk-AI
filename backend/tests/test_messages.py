"""Care-team messages per visit (docs/design/v2-features.md section 3)."""

import json
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import AuditEvent, EncounterMessage
from app.services.clock import local_today, utcnow
from app.services.messages import post_system_message, preview
from tests.factories import make_facility
from tests.report_helpers import make_patient, make_submitted_encounter

SECRET_BODY = "Synthetic note: patient asked about Metformin dose at the counter"


@pytest.fixture
def encounter(db, facility):
    return make_submitted_encounter(db, facility)


def _url(encounter, suffix: str = "") -> str:
    return f"/api/v1/encounters/{encounter.id}/messages{suffix}"


def _add(db, encounter, body: str, *, author=None, minutes_ago: float = 0, urgent=False):
    message = EncounterMessage(
        id=uuid.uuid4(),
        clinic_id=encounter.clinic_id,
        encounter_id=encounter.id,
        author_user_id=author.id if author else None,
        kind="message" if author else "system",
        body=body,
        urgent=urgent,
        created_at=utcnow() - timedelta(minutes=minutes_ago),
    )
    db.add(message)
    db.commit()
    return message


def _unread(client) -> int:
    response = client.get("/api/v1/messages/unread")
    assert response.status_code == 200, response.text
    return response.json()["total"]


# ---------------------------------------------------------------------------
# Permissions and Facility isolation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["admin", "staff", "clinician", "approver"])
def test_staff_roles_can_post_and_read(make_client, facility, encounter, role):
    client = make_client(getattr(facility, role))

    posted = client.post(_url(encounter), json={"body": "  Please see token next.  "})
    assert posted.status_code == 201, posted.text
    body = posted.json()
    assert body["body"] == "Please see token next."
    assert body["kind"] == "message" and body["urgent"] is False
    assert body["encounter_id"] == str(encounter.id)
    user = getattr(facility, role)
    assert body["author"] == {"id": str(user.id), "full_name": user.full_name, "roles": user.roles}
    assert body["created_at"].endswith("+00:00")

    listed = client.get(_url(encounter))
    assert listed.status_code == 200
    assert [m["id"] for m in listed.json()["items"]] == [body["id"]]
    assert listed.json()["last_read_at"] is None


def test_technical_admin_is_refused_everywhere(make_client, facility, encounter):
    tech = make_client(facility.tech)
    assert tech.get(_url(encounter)).status_code == 403
    assert tech.post(_url(encounter), json={"body": "hello"}).status_code == 403
    assert tech.post(_url(encounter, "/read")).status_code == 403
    assert tech.get("/api/v1/messages/unread").status_code == 403
    assert tech.get("/api/v1/messages/threads").status_code == 403


def test_anonymous_is_refused(make_client, encounter):
    anonymous = make_client()
    assert anonymous.get(_url(encounter)).status_code == 401
    assert anonymous.get("/api/v1/messages/unread").status_code == 401


def test_other_facility_visit_is_404(db, make_client, facility, encounter):
    _add(db, encounter, "Facility A message", author=facility.clinician)
    other = make_facility(db)
    outsider = make_client(other.admin)

    assert outsider.get(_url(encounter)).status_code == 404
    assert outsider.post(_url(encounter), json={"body": "hello"}).status_code == 404
    assert outsider.post(_url(encounter, "/read")).status_code == 404
    assert outsider.get(f"/api/v1/encounters/{uuid.uuid4()}/messages").status_code == 404
    assert _unread(outsider) == 0
    assert outsider.get("/api/v1/messages/threads").json() == {"items": []}


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload",
    [
        {"body": ""},
        {"body": "   \n\t "},
        {"body": "x" * 2001},
        {},
        {"body": "ok", "urgent": "very"},
        {"body": "ok", "author_user_id": str(uuid.uuid4())},
    ],
)
def test_invalid_bodies_are_422(make_client, facility, encounter, payload):
    response = make_client(facility.clinician).post(_url(encounter), json=payload)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_body_length_counts_after_trim(make_client, facility, encounter):
    client = make_client(facility.clinician)
    response = client.post(_url(encounter), json={"body": "  " + "x" * 2000 + "  ", "urgent": True})
    assert response.status_code == 201
    assert len(response.json()["body"]) == 2000 and response.json()["urgent"] is True


def test_invalid_after_is_422(make_client, facility, encounter):
    response = make_client(facility.clinician).get(_url(encounter), params={"after": "yesterday"})
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Listing: order, after filter, limit, authors
# ---------------------------------------------------------------------------


def test_oldest_first_with_system_messages_and_after_filter(db, make_client, facility, encounter):
    first = _add(db, encounter, "first", author=facility.staff, minutes_ago=10)
    system = _add(db, encounter, "Report version 1 approved by Dr. Synthetic.", minutes_ago=5)
    third = _add(db, encounter, "third", author=facility.clinician, minutes_ago=1, urgent=True)
    client = make_client(facility.admin)

    items = client.get(_url(encounter)).json()["items"]
    assert [m["id"] for m in items] == [str(first.id), str(system.id), str(third.id)]
    assert items[1]["kind"] == "system" and items[1]["author"] is None
    assert items[0]["author"]["roles"] == ["registration_staff"]
    assert items[2]["urgent"] is True

    after = client.get(_url(encounter), params={"after": items[0]["created_at"]}).json()["items"]
    assert [m["id"] for m in after] == [str(system.id), str(third.id)]
    latest = client.get(_url(encounter), params={"after": items[2]["created_at"]}).json()
    assert latest["items"] == []


def test_list_is_capped_at_200(db, make_client, facility, encounter):
    base = utcnow() - timedelta(hours=1)
    for i in range(205):
        db.add(
            EncounterMessage(
                id=uuid.uuid4(),
                clinic_id=encounter.clinic_id,
                encounter_id=encounter.id,
                author_user_id=facility.staff.id,
                kind="message",
                body=f"m{i:03d}",
                urgent=False,
                created_at=base + timedelta(seconds=i),
            )
        )
    db.commit()
    client = make_client(facility.clinician)

    newest = client.get(_url(encounter)).json()["items"]
    assert len(newest) == 200
    assert newest[0]["body"] == "m005" and newest[-1]["body"] == "m204"

    forward = client.get(_url(encounter), params={"after": base.isoformat()}).json()["items"]
    assert len(forward) == 200
    assert forward[0]["body"] == "m001" and forward[-1]["body"] == "m200"


def test_messages_of_other_visits_are_not_mixed(db, make_client, facility, encounter):
    other = make_submitted_encounter(db, facility)
    _add(db, other, "other visit", author=facility.staff)
    assert make_client(facility.admin).get(_url(encounter)).json()["items"] == []


# ---------------------------------------------------------------------------
# Read marks and unread counts
# ---------------------------------------------------------------------------


def test_read_marks_and_unread_counts(db, make_client, facility, encounter):
    clinician = make_client(facility.clinician)
    admin = make_client(facility.admin)

    clinician.post(_url(encounter), json={"body": "Patient waiting at counter 2"})
    assert _unread(clinician) == 0  # own messages never count
    assert _unread(admin) == 1

    marked = admin.post(_url(encounter, "/read"))
    assert marked.status_code == 200
    mark = marked.json()["last_read_at"]
    assert mark is not None
    assert _unread(admin) == 0
    assert admin.get(_url(encounter)).json()["last_read_at"] == mark
    assert clinician.get(_url(encounter)).json()["last_read_at"] is None

    post_system_message(db, encounter, "Report version 1 approved by Synthetic Clinician.")
    db.commit()
    assert _unread(admin) == 1  # system messages count
    assert _unread(clinician) == 1

    # Marking again moves forward, never back.
    second = admin.post(_url(encounter, "/read")).json()["last_read_at"]
    assert second >= mark
    assert _unread(admin) == 0


def test_unread_covers_only_the_last_seven_days(db, make_client, facility):
    today = local_today(facility.clinic.timezone)
    inside = make_submitted_encounter(db, facility)
    inside.visit_date = today - timedelta(days=6)
    outside = make_submitted_encounter(db, facility)
    outside.visit_date = today - timedelta(days=7)
    db.commit()
    _add(db, inside, "inside window", author=facility.staff)
    _add(db, outside, "outside window", author=facility.staff)
    client = make_client(facility.clinician)

    assert _unread(client) == 1
    threads = client.get("/api/v1/messages/threads").json()["items"]
    assert [t["encounter_id"] for t in threads] == [str(inside.id)]
    # The old visit's thread itself is still readable.
    assert len(client.get(_url(outside)).json()["items"]) == 1


# ---------------------------------------------------------------------------
# Threads
# ---------------------------------------------------------------------------


def test_threads_newest_first_with_preview_and_unread(db, make_client, facility):
    patient = make_patient(db, facility.clinic, full_name="Synthetic Sunita Devi")
    older = make_submitted_encounter(db, facility)
    newer = make_submitted_encounter(db, facility, patient=patient)
    long_body = "Please   check\nthe " + "very long note " * 20
    _add(db, older, "old one", author=facility.staff, minutes_ago=30)
    _add(db, older, "older visit latest", author=facility.clinician, minutes_ago=20)
    _add(db, newer, "first", author=facility.staff, minutes_ago=10)
    _add(db, newer, long_body, author=facility.staff, minutes_ago=2, urgent=True)
    _add(db, newer, "Report version 1 approved by Synthetic Clinician.", minutes_ago=1)
    quiet = make_submitted_encounter(db, facility)  # no messages: no thread
    client = make_client(facility.clinician)

    response = client.get("/api/v1/messages/threads")
    assert response.status_code == 200
    items = response.json()["items"]
    assert [t["encounter_id"] for t in items] == [str(newer.id), str(older.id)]
    assert str(quiet.id) not in {t["encounter_id"] for t in items}

    top = items[0]
    assert top["token_number"] == newer.token_number
    assert top["patient_name"] == "Synthetic Sunita Devi"
    assert top["department_code"] == "GM"
    assert top["status"] == newer.status
    assert top["visit_date"] == newer.visit_date.isoformat()
    assert top["unread"] == 3
    assert top["last_message"]["kind"] == "system"
    assert top["last_message"]["author_name"] is None

    second = items[1]
    assert second["unread"] == 1  # the clinician's own message is excluded
    assert second["last_message"]["author_name"] == facility.clinician.full_name
    assert second["last_message"]["preview"] == "older visit latest"

    client.post(_url(newer, "/read"))
    _add(db, newer, long_body, author=facility.staff, urgent=True)
    top = client.get("/api/v1/messages/threads").json()["items"][0]
    assert top["unread"] == 1
    assert top["last_message"]["urgent"] is True
    assert len(top["last_message"]["preview"]) <= 80
    assert top["last_message"]["preview"].startswith("Please check the very long note")


def test_preview_helper():
    assert preview("  short\n text ") == "short text"
    long = preview("word " * 40)
    assert len(long) == 80 and long.endswith("…")


# ---------------------------------------------------------------------------
# Audit and system messages
# ---------------------------------------------------------------------------


def test_post_is_audited_without_the_body(db, make_client, facility, encounter):
    client = make_client(facility.staff)
    response = client.post(_url(encounter), json={"body": SECRET_BODY, "urgent": True})
    assert response.status_code == 201

    events = list(
        db.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "message.post", AuditEvent.target_id == str(encounter.id)
            )
        )
    )
    assert len(events) == 1
    assert events[0].details == {"urgent": True, "length": len(SECRET_BODY)}
    assert events[0].actor_user_id == facility.staff.id
    assert "Metformin" not in json.dumps(events[0].details)


def test_post_system_message_keeps_its_contract(db, encounter):
    message = post_system_message(db, encounter, "  Report version 2 approved by Dr. X.  ")
    db.commit()
    assert message.kind == "system" and message.author_user_id is None
    assert message.body == "Report version 2 approved by Dr. X."
    assert message.urgent is False and message.clinic_id == encounter.clinic_id
