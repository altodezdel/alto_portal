from app.extensions import db
from app.models import AuditLog, Service, ServiceRequest, User
from app.services.request_service import STAFF_HIDDEN_ACTION
from tests.conftest import login_as, make_request


def test_role_guards(client, data):
    assert client.get("/staff/queue").status_code == 302
    login_as(client, data["client"])
    assert client.get("/staff/queue").status_code == 403
    assert client.get("/staff/audit").status_code == 403
    login_as(client, data["staff"])
    assert client.get("/staff/queue").status_code == 200
    assert client.get("/staff/audit").status_code == 403
    assert client.get("/staff/users").status_code == 403


def test_status_update_and_client_notification(client, data):
    login_as(client, data["staff"])
    req = make_request(data["client"], data["alto"])
    r = client.post(f"/staff/requests/{req.id}/update", data={"status": "ready"})
    assert r.status_code == 302
    assert req.status == "ready"
    from app.models import Notification

    assert Notification.query.filter_by(user_id=data["client"].id).count() >= 1


def test_staff_delete_only_hides_from_queue(client, data):
    login_as(client, data["staff"])
    req = make_request(data["client"], data["alto"])
    r = client.post(f"/staff/requests/{req.id}/delete")
    assert r.status_code == 302
    assert db.session.get(ServiceRequest, req.id) is not None
    assert ">ALT-TEST-0001</a>" not in client.get("/staff/queue").get_data(as_text=True)
    assert AuditLog.query.filter_by(request_id=req.id, action=STAFF_HIDDEN_ACTION).count() == 1

    login_as(client, data["client"])
    assert ">ALT-TEST-0001</a>" in client.get("/portal/dashboard").get_data(as_text=True)


def test_admin_user_management(client, data):
    login_as(client, data["admin"])
    r = client.post(
        "/staff/users",
        data={
            "full_name": "Second Staff",
            "email": "staff2@test.local",
            "role": "staff",
            "password": "password123",
        },
    )
    assert r.status_code == 302
    new_user = User.query.filter_by(email="staff2@test.local").first()
    assert new_user is not None and new_user.role == "staff"

    r = client.post(
        f"/staff/users/{new_user.id}/update",
        data={"role": "admin", "is_active": "1", "reset_password": "1"},
    )
    assert r.status_code == 302
    assert new_user.role == "admin" and not new_user.check_password("password123")
    html = client.get("/staff/users").get_data(as_text=True)
    assert "Temporary password" in html

    # Cannot demote or disable own admin account.
    r = client.post(
        f"/staff/users/{data['admin'].id}/update",
        data={"role": "staff", "is_active": "1"},
    )
    assert r.status_code == 302
    assert data["admin"].role == "admin"


def test_admin_service_management(client, data):
    login_as(client, data["admin"])
    r = client.post(
        "/staff/services",
        data={
            "brand": "ALGRAPHICS",
            "slug": "poster-design",
            "name": "Poster Design",
            "base_price_tzs": "20000",
            "turnaround_days": "2",
            "description": "Print ready",
            "is_active": "1",
        },
    )
    assert r.status_code == 302
    svc = Service.query.filter_by(slug="poster-design").first()
    assert svc is not None and svc.is_active

    r = client.post(
        f"/staff/services/{svc.id}/edit",
        data={
            "brand": "ALGRAPHICS",
            "slug": "poster-design",
            "name": "Poster Design Pro",
            "base_price_tzs": "25000",
            "turnaround_days": "3",
        },
    )
    assert r.status_code == 302
    assert svc.name == "Poster Design Pro" and str(svc.base_price_tzs) == "25000.00"

    # Duplicate slug rejected.
    r = client.post(
        "/staff/services",
        data={"brand": "ALGRAPHICS", "slug": "poster-design", "name": "Dup", "base_price_tzs": "0", "turnaround_days": "1"},
    )
    assert r.status_code == 409
