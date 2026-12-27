import pytest
from flask import g
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.types import BigInteger

from app import create_app
from app.extensions import db
from app.models import Service, User


# SQLite only: BIGINT PRIMARY KEY is not a rowid alias, so it does not
# autoincrement. Compile BigInteger to INTEGER for isolated test databases.
@compiles(BigInteger, "sqlite")
def _compile_bigint_sqlite(type_, compiler, **kw):
    return "INTEGER"


class TestConfig:
    TESTING = True
    SECRET_KEY = "test-only-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False
    MAX_CONTENT_LENGTH = 2 * 1024 * 1024


@pytest.fixture
def app(tmp_path):
    storage = tmp_path / "storage"
    config = type("IsolatedTestConfig", (TestConfig,), {
        "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path / 'test.db'}",
        "STORAGE_DIR": storage,
        "INTAKE_DIR": storage / "intake",
        "DELIVERABLES_DIR": storage / "deliverables",
    })
    application = create_app(config)
    with application.app_context():
        db.create_all()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def data(app):
    admin = User(full_name="Admin User", email="admin@test.local", role="admin")
    admin.set_password("password123")
    staff = User(full_name="Staff User", email="staff@test.local", role="staff")
    staff.set_password("password123")
    client_user = User(full_name="Client User", email="client@test.local", role="client")
    client_user.set_password("password123")
    alto = Service(
        brand="ALTO_APPLICATIONS",
        slug="nida-support",
        name="NIDA Support",
        description="Form help",
        base_price_tzs=15000,
        turnaround_days=3,
        is_active=True,
    )
    graphics = Service(
        brand="ALGRAPHICS",
        slug="logo-kit",
        name="Logo Kit",
        description="Branding",
        base_price_tzs=45000,
        turnaround_days=4,
        is_active=True,
    )
    db.session.add_all([admin, staff, client_user, alto, graphics])
    db.session.commit()
    return {"admin": admin, "staff": staff, "client": client_user, "alto": alto, "graphics": graphics}


def login_as(client, user):
    # Mirror flask_login.login_user() without clearing session language.
    g.pop("_login_user", None)
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user.id)
        sess["_fresh"] = True


def make_request(client_user, service, status="pending", reference_code="ALT-TEST-0001"):
    from app.models import ServiceRequest

    req = ServiceRequest(
        reference_code=reference_code,
        client_id=client_user.id,
        service_id=service.id,
        status=status,
        intake_payload={"summary": "Test summary", "applicant_name": "Client User"},
    )
    db.session.add(req)
    db.session.commit()
    return req
