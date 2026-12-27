from app.extensions import db
from app.models import Notification, RequestMessage, ServiceRequest
from tests.conftest import login_as, make_request


def test_dashboard_filters_and_pagination(client, data):
    login_as(client, data["client"])
    make_request(data["client"], data["alto"], reference_code="ALT-0001")
    make_request(data["client"], data["graphics"], status="ready", reference_code="ALG-0002")
    r = client.get("/portal/dashboard?q=ALG-0002&brand=ALGRAPHICS&status=ready")
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and "ALG-0002" in html and "ALT-0001" not in html


def test_client_edit_policy(app, client, data):
    login_as(client, data["client"])
    req = make_request(data["client"], data["alto"])
    r = client.post(f"/portal/requests/{req.id}/edit", data={"summary": "Updated summary"})
    assert r.status_code == 302
    assert req.intake_payload["summary"] == "Updated summary"

    req.status = "in_progress"
    db.session.commit()
    r = client.post(f"/portal/requests/{req.id}/edit", data={"summary": "Blocked"})
    assert r.status_code == 302
    assert req.intake_payload["summary"] == "Updated summary"


def test_client_delete_policy(app, client, data):
    login_as(client, data["client"])
    pending = make_request(data["client"], data["alto"], "pending", "ALT-DEL-1")
    r = client.post(f"/portal/requests/{pending.id}/delete")
    assert r.status_code == 302
    assert db.session.get(ServiceRequest, pending.id) is None

    completed = make_request(data["client"], data["alto"], "completed", "ALT-DEL-2")
    r = client.post(f"/portal/requests/{completed.id}/delete")
    assert r.status_code == 302 and db.session.get(ServiceRequest, completed.id) is not None


def test_staff_internal_notes_hidden_from_client(client, data):
    login_as(client, data["staff"])
    req = make_request(data["client"], data["alto"], "in_progress")
    client.post(
        f"/portal/requests/{req.id}/messages",
        data={"body": "Internal review note", "is_internal": "1"},
    )
    client.post(f"/portal/requests/{req.id}/messages", data={"body": "Public update"})

    login_as(client, data["client"])
    html = client.get(f"/portal/requests/{req.id}").get_data(as_text=True)
    assert "Public update" in html and "Internal review note" not in html

    login_as(client, data["staff"])
    html = client.get(f"/portal/requests/{req.id}").get_data(as_text=True)
    assert "Internal review note" in html and "Public update" in html


def test_notifications_ownership_and_read(client, data):
    login_as(client, data["admin"])
    note = Notification(user_id=data["admin"].id, message="Hello admin", link="/portal/dashboard")
    db.session.add(note)
    db.session.commit()

    login_as(client, data["client"])
    assert client.post(f"/portal/notifications/{note.id}/read").status_code == 403

    login_as(client, data["admin"])
    assert client.post(f"/portal/notifications/{note.id}/read").status_code == 302
    assert note.is_read is True
