from app.extensions import db
from app.models import AuditLog, User
from app.security import login_attempt_key, clear_login_attempts
from tests.conftest import login_as


def test_login_redirects_by_role(client, data):
    r = client.post("/auth/login", data={"email": "admin@test.local", "password": "password123"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/staff/queue")

    client.post("/auth/logout")
    r = client.post("/auth/login", data={"email": "client@test.local", "password": "password123"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/portal/dashboard")


def test_invalid_login_audits_hash_not_raw_email(app, client):
    r = client.post("/auth/login", data={"email": "nobody@test.local", "password": "wrong"})
    assert r.status_code == 401
    entry = AuditLog.query.filter_by(action="auth.login_failed").order_by(AuditLog.id.desc()).first()
    assert entry is not None
    assert "nobody@test.local" not in str(entry.meta_json)
    assert "email_hash" in entry.meta_json
    clear_login_attempts(login_attempt_key("127.0.0.1", "nobody@test.local"))


def test_login_rate_limit(client, data):
    for _ in range(8):
        r = client.post("/auth/login", data={"email": "client@test.local", "password": "wrong"})
        assert r.status_code == 401
    r = client.post("/auth/login", data={"email": "client@test.local", "password": "password123"})
    assert r.status_code == 429
    assert "Too many sign-in attempts" in r.get_data(as_text=True)
    clear_login_attempts(login_attempt_key("127.0.0.1", "client@test.local"))


def test_disabled_account_cannot_login(app, client, data):
    data["client"].is_active = False
    db.session.commit()
    r = client.post("/auth/login", data={"email": "client@test.local", "password": "password123"})
    assert r.status_code == 403


def test_register_validation_and_success(client):
    r = client.post("/auth/register", data={"full_name": "A", "email": "bad", "password": "short"})
    assert r.status_code == 400
    r = client.post(
        "/auth/register",
        data={"full_name": "New Client", "email": "new@test.local", "password": "password123"},
    )
    assert r.status_code == 302 and r.headers["Location"].endswith("/portal/dashboard")


def test_change_password_flow(client, data):
    login_as(client, data["client"])
    r = client.post(
        "/auth/change-password",
        data={"current_password": "wrong", "new_password": "newpassword123", "confirm_password": "newpassword123"},
    )
    assert r.status_code == 400
    r = client.post(
        "/auth/change-password",
        data={"current_password": "password123", "new_password": "newpassword123", "confirm_password": "newpassword123"},
    )
    assert r.status_code == 302
    assert data["client"].check_password("newpassword123")


def test_csrf_error_page(app, client):
    app.config["WTF_CSRF_ENABLED"] = True
    r = client.post("/auth/login", data={"email": "client@test.local", "password": "password123"})
    assert r.status_code == 400
    assert "Bad request" in r.get_data(as_text=True)
