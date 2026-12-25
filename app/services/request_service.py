import secrets
import shutil
from datetime import datetime
from pathlib import Path

from flask import current_app

from ..extensions import db
from ..models import AuditLog
from .audit_service import log_audit

ALLOWED_TRANSITIONS = {
    "pending": {"in_progress", "awaiting_client", "ready", "cancelled"},
    "in_progress": {"awaiting_client", "ready", "cancelled"},
    "awaiting_client": {"in_progress", "ready", "cancelled"},
    "ready": {"completed", "in_progress"},
    "completed": set(),
    "cancelled": set(),
}

ALL_STATUSES = (
    "pending",
    "in_progress",
    "awaiting_client",
    "ready",
    "completed",
    "cancelled",
)

# Clients may revise their submission only before work starts or while
# the team is explicitly waiting on them.
CLIENT_EDITABLE_STATUSES = frozenset({"pending", "awaiting_client"})

# Staff "delete" hides the request from the staff queue only; it never
# removes the client's copy. Recorded as an audit action (no schema change).
STAFF_HIDDEN_ACTION = "request.deleted_by_staff"


def generate_reference_code(brand: str) -> str:
    prefix = "ALG" if brand == "ALGRAPHICS" else "ALT"
    stamp = datetime.utcnow().strftime("%Y%m%d")
    token = secrets.token_hex(2).upper()
    return f"{prefix}-{stamp}-{token}"


def can_transition(current_status: str, next_status: str) -> bool:
    if current_status == next_status:
        return True
    return next_status in ALLOWED_TRANSITIONS.get(current_status, set())


def allowed_statuses(current_status: str) -> list[str]:
    """Statuses reachable from current_status, keeping current first."""
    allowed = [current_status] + [
        st for st in ALL_STATUSES
        if st != current_status and can_transition(current_status, st)
    ]
    return allowed


def build_intake_payload(service, form) -> dict:
    """Build the intake_payload dict using the exact keys consumed by the backend."""
    summary = (form.get("summary") or "").strip()
    notes = (form.get("notes") or "").strip()

    if service.brand == "ALGRAPHICS":
        return {
            "summary": summary,
            "dimensions": (form.get("dimensions") or "").strip(),
            "color_palette": (form.get("color_palette") or "").strip(),
            "export_format": (form.get("export_format") or "").strip(),
            "notes": notes,
        }
    return {
        "summary": summary,
        "applicant_name": (form.get("applicant_name") or "").strip(),
        "target_office": (form.get("target_office") or "").strip(),
        "doc_ref": (form.get("doc_ref") or "").strip(),
        "notes": notes,
    }


def storage_root() -> Path:
    configured = current_app.config.get("STORAGE_ROOT")
    root = Path(configured) if configured else Path(current_app.root_path).parent / "storage"
    root.mkdir(parents=True, exist_ok=True)
    return root


def remove_request_files(req_obj) -> None:
    """Remove uploaded files from disk for a request (DB rows cascade on delete)."""
    root = storage_root()
    for subdir in ("intake", "deliverables"):
        folder = root / subdir / str(req_obj.id)
        if folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)


def client_can_delete(req_obj) -> bool:
    """Clients may delete pending requests or completed requests with deliverables."""
    if req_obj.status == "pending":
        return True
    if req_obj.status == "completed":
        return any(f.kind == "deliverable" for f in req_obj.files)
    return False


def staff_hidden_subquery():
    """Subquery of request IDs that staff have removed from their queue."""
    return db.session.query(AuditLog.request_id).filter(
        AuditLog.action == STAFF_HIDDEN_ACTION,
        AuditLog.request_id.isnot(None),
    )


def is_hidden_from_staff(request_id: int) -> bool:
    return (
        db.session.query(AuditLog.id)
        .filter(AuditLog.request_id == request_id, AuditLog.action == STAFF_HIDDEN_ACTION)
        .first()
        is not None
    )


def _request_snapshot(req_obj) -> dict:
    return {
        "reference_code": req_obj.reference_code,
        "request_id": req_obj.id,
        "client_id": req_obj.client_id,
        "service_name": req_obj.service.name,
        "brand": req_obj.service.brand,
        "status": req_obj.status,
        "intake_payload": req_obj.intake_payload,
        "staff_notes": req_obj.staff_notes,
        "quoted_price_tzs": (
            str(req_obj.quoted_price_tzs) if req_obj.quoted_price_tzs is not None else None
        ),
        "due_date": str(req_obj.due_date) if req_obj.due_date else None,
        "file_names": [f.original_name for f in req_obj.files],
    }


def archive_request_for_staff(req_obj, actor_id: int) -> dict:
    """
    Hide a request from the staff queue without touching the client's copy.

    The request, its files and its audit timeline remain intact; an audit entry
    records who hid it and a full snapshot. Caller commits the session.
    """
    snapshot = _request_snapshot(req_obj)
    log_audit(
        STAFF_HIDDEN_ACTION,
        actor_id=actor_id,
        request_id=req_obj.id,
        old_status=req_obj.status,
        new_status=req_obj.status,
        meta=snapshot,
    )
    return snapshot


def delete_request_with_audit(req_obj, actor_id: int) -> dict:
    """
    Permanently delete a request, its file records and stored files.

    An audit entry with a full snapshot (including reference code and file names)
    is written before deletion and detached from the FK so history survives.
    Caller is responsible for db.session.commit().
    """
    snapshot = _request_snapshot(req_obj)
    entry = log_audit(
        "request.deleted",
        actor_id=actor_id,
        request_id=req_obj.id,
        old_status=req_obj.status,
        meta=snapshot,
    )
    db.session.flush()
    # Keep the audit trail intact without a dangling FK to the deleted request.
    entry.request_id = None

    remove_request_files(req_obj)
    db.session.delete(req_obj)
    return snapshot
