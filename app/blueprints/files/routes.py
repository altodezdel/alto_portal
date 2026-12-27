import hashlib
import uuid
from pathlib import Path

from flask import (
    abort,
    current_app,
    flash,
    redirect,
    request,
    send_file,
    url_for,
)
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from . import files_bp
from ...extensions import db
from ...i18n import t
from ...models import RequestFile, ServiceRequest
from ...security import safe_next_url
from ...services.audit_service import log_audit
from ...services.notification_service import notify, request_link, staff_user_ids
from ...services.request_service import is_hidden_from_staff

ALLOWED_EXTENSIONS = {
    "pdf",
    "png",
    "jpg",
    "jpeg",
    "webp",
    "doc",
    "docx",
    "xls",
    "xlsx",
    "zip",
    "txt",
}

ALLOWED_MIME_PREFIXES = (
    "application/pdf",
    "image/",
    "application/msword",
    "application/vnd.openxmlformats-officedocument",
    "application/vnd.ms-excel",
    "application/zip",
    "application/x-zip-compressed",
    "text/plain",
)


def _allowed_file(filename: str) -> bool:
    if not filename or "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[-1].lower()
    return ext in ALLOWED_EXTENSIONS


def _storage_root() -> Path:
    configured = current_app.config.get("STORAGE_ROOT")
    if configured:
        root = Path(configured)
    else:
        root = Path(current_app.root_path).parent / "storage"
    root.mkdir(parents=True, exist_ok=True)
    return root


def _stream_save_and_hash(file_storage, dest_path: Path, max_bytes: int) -> tuple[int, str]:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    hasher = hashlib.sha256()
    total_bytes = 0

    try:
        with dest_path.open("wb") as out:
            while True:
                chunk = file_storage.stream.read(65536)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise ValueError("File exceeds maximum allowed size.")
                hasher.update(chunk)
                out.write(chunk)
    except Exception:
        if dest_path.exists():
            dest_path.unlink(missing_ok=True)
        raise

    return total_bytes, hasher.hexdigest()


@files_bp.route("/upload/<int:request_id>", methods=["POST"])
@login_required
def upload(request_id: int):
    req_obj = db.session.get(ServiceRequest, request_id)
    if not req_obj or req_obj.status == "cancelled" or is_hidden_from_staff(req_obj.id):
        abort(404)

    kind = (request.form.get("kind") or "intake").strip().lower()
    if kind not in ("intake", "deliverable"):
        flash(t("msg_file_invalid_category"), "error")
        return redirect(url_for("portal.request_detail", request_id=req_obj.id))

    if kind == "deliverable" and not current_user.is_staff_or_admin:
        abort(403)

    if kind == "intake" and not current_user.is_staff_or_admin and req_obj.client_id != current_user.id:
        abort(403)

    uploaded = request.files.get("file")
    if not uploaded or not uploaded.filename:
        flash(t("msg_file_choose"), "error")
        return redirect(
            url_for("staff.queue" if current_user.is_staff_or_admin else "portal.dashboard")
        )

    original_name = secure_filename(uploaded.filename)
    if not original_name or not _allowed_file(original_name):
        flash(t("msg_file_unsupported"), "error")
        return redirect(
            url_for("staff.queue" if current_user.is_staff_or_admin else "portal.dashboard")
        )

    mime_type = (uploaded.mimetype or "application/octet-stream").lower()
    if mime_type != "application/octet-stream" and not mime_type.startswith(ALLOWED_MIME_PREFIXES):
        flash(t("msg_file_unsupported_mime"), "error")
        return redirect(
            url_for("staff.queue" if current_user.is_staff_or_admin else "portal.dashboard")
        )

    max_bytes = int(current_app.config.get("MAX_CONTENT_LENGTH", 16 * 1024 * 1024))
    ext = original_name.rsplit(".", 1)[-1].lower()
    stored_name = f"{uuid.uuid4().hex}.{ext}"

    subdir = "deliverables" if kind == "deliverable" else "intake"
    dest_path = _storage_root() / subdir / str(req_obj.id) / stored_name

    try:
        size_bytes, sha256_hex = _stream_save_and_hash(uploaded, dest_path, max_bytes)
    except ValueError:
        flash(t("msg_file_too_large"), "error")
        return redirect(
            url_for("staff.queue" if current_user.is_staff_or_admin else "portal.dashboard")
        )

    rec = RequestFile(
        request_id=req_obj.id,
        uploaded_by=current_user.id,
        kind=kind,
        original_name=original_name,
        stored_name=stored_name,
        mime_type=mime_type,
        size_bytes=size_bytes,
        sha256_hex=sha256_hex,
    )
    db.session.add(rec)
    db.session.flush()

    log_audit(
        "file.uploaded",
        actor_id=current_user.id,
        request_id=req_obj.id,
        meta={
            "file_id": rec.id,
            "kind": kind,
            "original_name": original_name,
            "size_bytes": size_bytes,
            "sha256_hex": sha256_hex,
        },
    )

    mark_ready = request.form.get("mark_ready") == "1"
    if kind == "deliverable" and current_user.is_staff_or_admin and mark_ready:
        if req_obj.status in ("pending", "in_progress"):
            old_status = req_obj.status
            req_obj.status = "ready"
            log_audit(
                "request.status_changed",
                actor_id=current_user.id,
                request_id=req_obj.id,
                old_status=old_status,
                new_status="ready",
                meta={"reason": "deliverable_uploaded", "file_id": rec.id},
            )

    if kind == "deliverable":
        notify(
            [req_obj.client_id],
            "@notif_deliverable",
            link=request_link(req_obj.id),
            request_id=req_obj.id,
            name=original_name,
            ref=req_obj.reference_code,
        )
    elif not current_user.is_staff_or_admin:
        notify(
            staff_user_ids(exclude_id=current_user.id),
            "@notif_intake_file",
            link=request_link(req_obj.id),
            request_id=req_obj.id,
            name=original_name,
            ref=req_obj.reference_code,
        )

    db.session.commit()
    flash(t("msg_file_uploaded", kind=t("file_kind_deliverable") if kind == "deliverable" else t("file_kind_intake"), name=original_name), "success")

    next_url = safe_next_url(request.form.get("next"))
    if next_url:
        return redirect(next_url)

    return redirect(
        url_for("staff.queue" if current_user.is_staff_or_admin else "portal.dashboard")
    )


@files_bp.route("/download/<int:file_id>")
@login_required
def download(file_id: int):
    rec = db.session.get(RequestFile, file_id)
    if not rec:
        abort(404)

    req_obj = db.session.get(ServiceRequest, rec.request_id)
    if not req_obj:
        abort(404)

    if not current_user.is_staff_or_admin and req_obj.client_id != current_user.id:
        abort(403)

    safe_stored_name = Path(rec.stored_name).name
    if safe_stored_name != rec.stored_name:
        abort(404)

    storage_root = _storage_root().resolve()
    subdir = "deliverables" if rec.kind == "deliverable" else "intake"
    full_path = (storage_root / subdir / str(rec.request_id) / safe_stored_name).resolve()

    if storage_root not in full_path.parents or not full_path.is_file():
        abort(404)

    log_audit(
        "file.downloaded",
        actor_id=current_user.id,
        request_id=req_obj.id,
        meta={"file_id": rec.id, "kind": rec.kind, "original_name": rec.original_name},
    )
    db.session.commit()

    return send_file(
        full_path,
        mimetype=rec.mime_type or "application/octet-stream",
        as_attachment=True,
        download_name=rec.original_name,
    )
