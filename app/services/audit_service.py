from flask import request as flask_request
from ..extensions import db
from ..models import AuditLog


def log_audit(
    action: str,
    actor_id: int | None = None,
    request_id: int | None = None,
    old_status: str | None = None,
    new_status: str | None = None,
    meta: dict | None = None,
) -> AuditLog:
    ip = flask_request.headers.get("X-Forwarded-For", flask_request.remote_addr) if flask_request else None
    entry = AuditLog(
        actor_id=actor_id,
        request_id=request_id,
        action=action,
        old_status=old_status,
        new_status=new_status,
        ip_address=ip,
        meta_json=meta,
    )
    db.session.add(entry)
    return entry
