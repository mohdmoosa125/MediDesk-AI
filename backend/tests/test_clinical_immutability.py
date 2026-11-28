"""Migration 0011: the database itself refuses to change or delete clinical record rows."""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.intake_helpers import accept_consent, answer, make_intake, start_ok


@pytest.fixture
def answered(db, facility, make_client):
    setup = make_intake(db, facility)
    client = make_client()
    headers = start_ok(client, setup)
    accept_consent(client, headers)
    response = answer(client, headers, "q_concern", {"text": "cough for a week"})
    assert response.status_code == 200, response.text
    row = db.execute(
        text(
            "SELECT id FROM intake_answers WHERE encounter_id = :e AND question_id = 'q_concern' "
            "AND superseded_by_id IS NULL"
        ),
        {"e": setup.encounter.id},
    ).one()
    return setup, row.id


def _refused(db, sql: str, params: dict) -> None:
    with pytest.raises(DBAPIError) as caught:
        db.execute(text(sql), params)
    db.rollback()
    assert "clinical record" in str(caught.value.orig)


def test_answer_value_cannot_be_changed(db, answered):
    _, answer_id = answered
    _refused(
        db,
        'UPDATE intake_answers SET value = \'{"text": "changed"}\'::jsonb WHERE id = :id',
        {"id": answer_id},
    )


def test_answer_cannot_be_deleted(db, answered):
    _, answer_id = answered
    _refused(db, "DELETE FROM intake_answers WHERE id = :id", {"id": answer_id})


def test_void_columns_may_still_be_set(db, answered):
    _, answer_id = answered
    db.execute(
        text("UPDATE intake_answers SET voided_at = now(), void_reason = 'test' WHERE id = :id"),
        {"id": answer_id},
    )
    db.rollback()  # allowed; leave the row as it was


def test_truncate_refused(db, answered):
    _refused(db, "TRUNCATE consent_records CASCADE", {})


def test_correction_through_the_api_still_works(db, answered, make_client):
    setup, answer_id = answered
    clinician = make_client(setup.facility.clinician)
    response = clinician.post(
        f"/api/v1/encounters/{setup.encounter.id}/answers/{answer_id}/correct",
        json={
            "answer_state": "answered",
            "value": {"text": "cough for two weeks"},
            "reason": "patient corrected",
        },
    )
    assert response.status_code in (200, 201), response.text
