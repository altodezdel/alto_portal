from datetime import datetime
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db, login_manager


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    full_name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(160), nullable=False, unique=True)
    phone = db.Column(db.String(30), nullable=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.Enum("client", "staff", "admin"), nullable=False, default="client")
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    @property
    def is_staff_or_admin(self) -> bool:
        return self.role in ("staff", "admin")


@login_manager.user_loader
def load_user(user_id: str):
    return db.session.get(User, int(user_id))


class Service(db.Model):
    __tablename__ = "services"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    brand = db.Column(db.Enum("ALTO_APPLICATIONS", "ALGRAPHICS"), nullable=False)
    slug = db.Column(db.String(80), nullable=False, unique=True)
    name = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=True)
    base_price_tzs = db.Column(db.Numeric(10, 2), nullable=False, default=0.00)
    turnaround_days = db.Column(db.SmallInteger, nullable=False, default=3)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class ServiceRequest(db.Model):
    __tablename__ = "service_requests"

    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    reference_code = db.Column(db.String(32), nullable=False, unique=True)
    client_id = db.Column(db.BigInteger, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    service_id = db.Column(db.Integer, db.ForeignKey("services.id", ondelete="RESTRICT"), nullable=False)
    assigned_staff_id = db.Column(db.BigInteger, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    status = db.Column(
        db.Enum("pending", "in_progress", "awaiting_client", "ready", "completed", "cancelled"),
        nullable=False,
        default="pending",
    )
    intake_payload = db.Column(db.JSON, nullable=False)
    staff_notes = db.Column(db.Text, nullable=True)
    quoted_price_tzs = db.Column(db.Numeric(10, 2), nullable=True)
    due_date = db.Column(db.Date, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)

    client = db.relationship("User", foreign_keys=[client_id], backref="requests")
    service = db.relationship("Service", backref="requests")
    assigned_staff = db.relationship("User", foreign_keys=[assigned_staff_id])
    files = db.relationship("RequestFile", backref="request", cascade="all, delete-orphan")


class RequestFile(db.Model):
    __tablename__ = "request_files"

    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    request_id = db.Column(db.BigInteger, db.ForeignKey("service_requests.id", ondelete="CASCADE"), nullable=False)
    uploaded_by = db.Column(db.BigInteger, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    kind = db.Column(db.Enum("intake", "deliverable"), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    stored_name = db.Column(db.String(255), nullable=False, unique=True)
    mime_type = db.Column(db.String(100), nullable=False)
    size_bytes = db.Column(db.BigInteger, nullable=False)
    sha256_hex = db.Column(db.String(64), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    uploader = db.relationship("User", foreign_keys=[uploaded_by])


class AuditLog(db.Model):
    __tablename__ = "audit_logs"

    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    actor_id = db.Column(db.BigInteger, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    request_id = db.Column(db.BigInteger, db.ForeignKey("service_requests.id", ondelete="SET NULL"), nullable=True)
    action = db.Column(db.String(64), nullable=False)
    old_status = db.Column(db.String(32), nullable=True)
    new_status = db.Column(db.String(32), nullable=True)
    ip_address = db.Column(db.String(45), nullable=True)
    meta_json = db.Column(db.JSON, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class RequestMessage(db.Model):
    __tablename__ = "request_messages"

    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    request_id = db.Column(db.BigInteger, db.ForeignKey("service_requests.id", ondelete="CASCADE"), nullable=False)
    sender_id = db.Column(db.BigInteger, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    body = db.Column(db.Text, nullable=False)
    is_internal = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    request = db.relationship("ServiceRequest", backref="messages")
    sender = db.relationship("User", foreign_keys=[sender_id])


class Notification(db.Model):
    __tablename__ = "notifications"

    id = db.Column(db.BigInteger, primary_key=True, autoincrement=True)
    user_id = db.Column(db.BigInteger, db.ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    request_id = db.Column(db.BigInteger, db.ForeignKey("service_requests.id", ondelete="SET NULL"), nullable=True)
    message = db.Column(db.String(255), nullable=False)
    link = db.Column(db.String(255), nullable=True)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)

    user = db.relationship("User", foreign_keys=[user_id])
