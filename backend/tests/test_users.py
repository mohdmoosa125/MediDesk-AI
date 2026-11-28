import json

from sqlalchemy import select

from app.models import AuditEvent, User, UserSession
from tests.factories import PASSWORD, make_department, make_facility, make_user

NEW_PASSWORD = "Temporary-Pass-42"


def _events(db, clinic_id, action):
    db.expire_all()
    return db.scalars(
        select(AuditEvent).where(AuditEvent.clinic_id == clinic_id, AuditEvent.action == action)
    ).all()


def _new_user(**overrides):
    body = {
        "username": "reg.desk-1",
        "full_name": "Synthetic Desk Person",
        "roles": ["registration_staff"],
        "permissions": ["alert_responder"],
        "department_ids": [],
        "temporary_password": NEW_PASSWORD,
    }
    body.update(overrides)
    return body


def _unique_username(prefix="user"):
    import uuid

    return f"{prefix}.{uuid.uuid4().hex[:10]}"


def test_users_need_sign_in_and_facility_admin(make_client, facility):
    assert make_client().get("/api/v1/users").status_code == 401
    for user in (facility.staff, facility.clinician, facility.tech):
        assert make_client(user).get("/api/v1/users").status_code == 403
    staff = make_client(facility.staff)
    assert staff.post("/api/v1/users", json=_new_user()).status_code == 403
    assert (
        staff.patch(f"/api/v1/users/{facility.clinician.id}", json={"is_active": False}).status_code
        == 403
    )


def test_list_users_is_paged_and_facility_scoped(make_client, facility, db):
    other = make_facility(db)
    response = make_client(facility.admin).get("/api/v1/users", params={"page_size": 2})

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 5 and body["page"] == 1 and body["page_size"] == 2
    assert len(body["items"]) == 2
    everyone = make_client(facility.admin).get("/api/v1/users", params={"page_size": 100}).json()
    ids = {item["id"] for item in everyone["items"]}
    assert str(other.admin.id) not in ids
    assert str(facility.clinician.id) in ids
    item = everyone["items"][0]
    assert set(item) == {
        "id",
        "username",
        "full_name",
        "roles",
        "permissions",
        "department_ids",
        "is_active",
        "must_change_password",
        "mfa_enabled",
        "created_at",
    }
    assert "password_hash" not in json.dumps(everyone) and "scrypt" not in json.dumps(everyone)
    assert "mfa_secret" not in json.dumps(everyone)


def test_create_user_with_temporary_password(make_client, facility, db):
    admin = make_client(facility.admin)
    username = _unique_username("Reg")
    response = admin.post(
        "/api/v1/users",
        json=_new_user(username=username, department_ids=[str(facility.department.id)]),
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["username"] == username.lower()
    assert body["must_change_password"] is True
    assert body["roles"] == ["registration_staff"]
    assert body["department_ids"] == [str(facility.department.id)]
    events = _events(db, facility.clinic.id, "user.create")
    assert len(events) == 1 and events[0].target_id == body["id"]
    assert NEW_PASSWORD not in json.dumps(events[0].details)

    # The new account can sign in, but must change the password first.
    login = make_client().post(
        "/api/v1/auth/login", json={"username": username.lower(), "password": NEW_PASSWORD}
    )
    assert login.status_code == 200
    assert login.json()["must_change_password"] is True


def test_create_user_validation(make_client, facility, db):
    admin = make_client(facility.admin)
    other = make_facility(db)
    cases = [
        _new_user(username="ab"),
        _new_user(username="has space"),
        _new_user(username=_unique_username(), roles=[]),
        _new_user(username=_unique_username(), roles=["technical_admin"]),
        _new_user(username=_unique_username(), permissions=["superuser"]),
        _new_user(username=_unique_username(), temporary_password="short"),
        _new_user(username=_unique_username(), temporary_password="alllowercase123"),
        _new_user(username=_unique_username(), department_ids=[str(other.department.id)]),
        _new_user(username=_unique_username(), full_name=" "),
    ]
    for body in cases:
        response = admin.post("/api/v1/users", json=body)
        assert response.status_code == 422, body
        assert NEW_PASSWORD not in response.text


def test_duplicate_username_is_refused(make_client, facility):
    admin = make_client(facility.admin)
    username = _unique_username()
    assert admin.post("/api/v1/users", json=_new_user(username=username)).status_code == 201
    again = admin.post("/api/v1/users", json=_new_user(username=username.upper()))
    assert again.status_code == 409
    # Usernames are unique across Facilities too.
    taken = admin.post("/api/v1/users", json=_new_user(username=facility.clinician.username))
    assert taken.status_code == 409


def test_update_user_roles_and_departments(make_client, facility, db):
    second = make_department(db, facility.clinic, name="Paediatrics OPD")
    db.commit()
    admin = make_client(facility.admin)
    response = admin.patch(
        f"/api/v1/users/{facility.staff.id}",
        json={
            "roles": ["registration_staff", "clinician"],
            "permissions": [],
            "department_ids": [str(second.id)],
            "full_name": "Synthetic Renamed",
        },
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert sorted(body["roles"]) == ["clinician", "registration_staff"]
    assert body["permissions"] == []
    assert body["department_ids"] == [str(second.id)]
    assert body["full_name"] == "Synthetic Renamed"
    (event,) = _events(db, facility.clinic.id, "user.update")
    assert event.details["changed"] == ["department_ids", "full_name", "permissions", "roles"]
    assert event.details["roles_before"] == ["registration_staff"]
    assert sorted(event.details["roles_after"]) == ["clinician", "registration_staff"]
    assert "Synthetic Renamed" not in json.dumps(event.details)


def test_update_user_validation_and_cross_facility(make_client, facility, db):
    other = make_facility(db)
    admin = make_client(facility.admin)
    assert admin.patch(f"/api/v1/users/{facility.staff.id}", json={"roles": []}).status_code == 422
    assert (
        admin.patch(
            f"/api/v1/users/{facility.staff.id}", json={"roles": ["technical_admin"]}
        ).status_code
        == 422
    )
    assert (
        admin.patch(f"/api/v1/users/{other.staff.id}", json={"full_name": "Nope"}).status_code
        == 404
    )
    assert (
        admin.post(
            f"/api/v1/users/{other.staff.id}/reset-password",
            json={"temporary_password": NEW_PASSWORD},
        ).status_code
        == 404
    )


def test_last_active_admin_is_protected(make_client, facility, db):
    admin = make_client(facility.admin)
    url = f"/api/v1/users/{facility.admin.id}"

    assert admin.patch(url, json={"roles": ["clinician"]}).status_code == 409
    assert admin.patch(url, json={"is_active": False}).status_code == 409

    second = make_user(db, facility.clinic, ["facility_admin"])
    db.commit()
    # Still cannot deactivate yourself, even with another admin.
    assert admin.patch(url, json={"is_active": False}).status_code == 409
    # Another admin can remove the role: an active admin remains.
    assert make_client(second).patch(url, json={"roles": ["clinician"]}).status_code == 200
    db.expire_all()
    assert db.get(User, facility.admin.id).roles == ["clinician"]
    # The remaining admin cannot remove their own admin role.
    assert (
        make_client(second)
        .patch(f"/api/v1/users/{second.id}", json={"roles": ["registration_staff"]})
        .status_code
        == 409
    )


def test_admin_cannot_change_own_roles_or_permissions(make_client, facility, db):
    """Threat model D-10: no self-granted clinical roles or approver permission."""
    admin = make_client(facility.admin)
    url = f"/api/v1/users/{facility.admin.id}"

    for body in (
        {"roles": ["facility_admin", "clinician"]},
        {"permissions": ["clinician_approver"]},
        {"roles": ["facility_admin", "clinician"], "permissions": ["clinician_approver"]},
    ):
        response = admin.patch(url, json=body)
        assert response.status_code == 409, body
        assert response.json()["error"]["code"] == "self_role_change_not_allowed"
    db.expire_all()
    stored = db.get(User, facility.admin.id)
    assert stored.roles == ["facility_admin"] and (stored.permissions or []) == []
    assert not [
        e
        for e in _events(db, facility.clinic.id, "user.update")
        if e.target_id == str(facility.admin.id)
    ]

    # Unchanged roles/permissions and other fields remain editable on your own account.
    same = admin.patch(url, json={"roles": ["facility_admin"], "full_name": "Synthetic Admin Two"})
    assert same.status_code == 200
    assert same.json()["full_name"] == "Synthetic Admin Two"

    # Another Facility Admin may grant the roles (and it is audited).
    second = make_user(db, facility.clinic, ["facility_admin"])
    db.commit()
    granted = make_client(second).patch(
        url,
        json={"roles": ["facility_admin", "clinician"], "permissions": ["clinician_approver"]},
    )
    assert granted.status_code == 200, granted.text
    assert sorted(granted.json()["roles"]) == ["clinician", "facility_admin"]


def test_deactivation_revokes_sessions(make_client, facility, db):
    staff = make_client(facility.staff)
    assert staff.get("/api/v1/auth/me").status_code == 200

    response = make_client(facility.admin).patch(
        f"/api/v1/users/{facility.staff.id}", json={"is_active": False}
    )

    assert response.status_code == 200
    assert response.json()["is_active"] is False
    db.expire_all()
    sessions = db.scalars(select(UserSession).where(UserSession.user_id == facility.staff.id))
    assert all(s.revoked_at is not None for s in sessions)
    assert staff.get("/api/v1/auth/me").status_code == 401
    login = make_client().post(
        "/api/v1/auth/login", json={"username": facility.staff.username, "password": PASSWORD}
    )
    assert login.status_code == 401


def test_reset_password(make_client, facility, db):
    clinician = make_client(facility.clinician)
    admin = make_client(facility.admin)
    url = f"/api/v1/users/{facility.clinician.id}/reset-password"

    assert admin.post(url, json={"temporary_password": "weak"}).status_code == 422
    response = admin.post(url, json={"temporary_password": NEW_PASSWORD})

    assert response.status_code == 200
    assert response.json()["must_change_password"] is True
    assert clinician.get("/api/v1/auth/me").status_code == 401
    old = make_client().post(
        "/api/v1/auth/login", json={"username": facility.clinician.username, "password": PASSWORD}
    )
    assert old.status_code == 401
    new = make_client().post(
        "/api/v1/auth/login",
        json={"username": facility.clinician.username, "password": NEW_PASSWORD},
    )
    assert new.status_code == 200
    (event,) = _events(db, facility.clinic.id, "user.reset_password")
    assert event.details == {}
    # Admins change their own password through the normal change-password form.
    own = admin.post(
        f"/api/v1/users/{facility.admin.id}/reset-password",
        json={"temporary_password": NEW_PASSWORD},
    )
    assert own.status_code == 409


def test_clinicians_list_for_any_staff(make_client, facility, db):
    other = make_facility(db)
    inactive = make_user(db, facility.clinic, ["clinician"])
    inactive.is_active = False
    db.commit()

    for user in (facility.staff, facility.clinician, facility.admin, facility.tech):
        response = make_client(user).get("/api/v1/users/clinicians")
        assert response.status_code == 200
    items = response.json()["items"]
    ids = {item["id"] for item in items}
    assert ids == {str(facility.clinician.id), str(facility.approver.id)}
    assert str(other.clinician.id) not in ids and str(inactive.id) not in ids
    assert items[0]["department_ids"] == [str(facility.department.id)]
    assert make_client().get("/api/v1/users/clinicians").status_code == 401


def test_user_out_reports_mfa_enabled(make_client, facility):
    admin = make_client(facility.admin)
    created = admin.post("/api/v1/users", json=_new_user(username=_unique_username("mfa")))
    assert created.status_code == 201, created.text
    assert created.json()["mfa_enabled"] is False
    items = admin.get("/api/v1/users?page_size=100").json()["items"]
    assert all("mfa_enabled" in u for u in items)


def test_admin_unlock_ends_a_lockout(make_client, facility, db):
    """After 5 wrong passwords the user is locked; another admin's unlock lets them in."""
    username = facility.staff.username
    client = make_client()
    for _ in range(5):
        client.post("/api/v1/auth/login", json={"username": username, "password": "wrong-pass-1"})
    locked = client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
    assert locked.status_code == 429

    admin = make_client(facility.admin)
    assert admin.post(f"/api/v1/users/{facility.staff.id}/unlock").status_code == 200
    ok = client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
    assert ok.status_code == 200
    event = db.scalar(
        select(AuditEvent).where(
            AuditEvent.action == "user.unlocked", AuditEvent.target_id == str(facility.staff.id)
        )
    )
    assert event is not None and set(event.details) == {"username_fp"}


def test_unlock_rules(make_client, facility):
    admin = make_client(facility.admin)
    assert admin.post(f"/api/v1/users/{facility.admin.id}/unlock").status_code == 409
    assert (
        make_client(facility.staff)
        .post(f"/api/v1/users/{facility.clinician.id}/unlock")
        .status_code
        == 403
    )
