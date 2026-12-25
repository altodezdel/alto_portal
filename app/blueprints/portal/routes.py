import json
from datetime import date, timedelta

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ...extensions import db
from ...i18n import t
from ...models import AuditLog, Notification, RequestMessage, Service, ServiceRequest
from ...security import safe_next_url
from ...services.audit_service import log_audit
from ...services.notification_service import notify, request_link, staff_user_ids
from ...services.request_service import (
    CLIENT_EDITABLE_STATUSES,
    build_intake_payload,
    client_can_delete,
    delete_request_with_audit,
    generate_reference_code,
    is_hidden_from_staff,
)
from . import portal_bp


def _client_can_modify(req_obj: ServiceRequest) -> bool:
    return (
        req_obj.client_id == current_user.id
        and req_obj.status in CLIENT_EDITABLE_STATUSES
    )


def _client_can_delete(req_obj: ServiceRequest) -> bool:
    return req_obj.client_id == current_user.id and client_can_delete(req_obj)


def _paginate(items, page: int, per_page: int = 12):
    total = len(items)
    pages = max(1, (total + per_page - 1) // per_page)
    page = max(1, min(page, pages))
    start = (page - 1) * per_page
    return items[start:start + per_page], page, pages, total


@portal_bp.route("/dashboard")
@login_required
def dashboard():
    all_requests = (
        ServiceRequest.query.filter_by(client_id=current_user.id)
        .order_by(ServiceRequest.created_at.desc())
        .all()
    )
    counts = {
        "total": len(all_requests),
        "active": sum(
            1 for r in all_requests if r.status in ("pending", "in_progress", "awaiting_client")
        ),
        "ready": sum(1 for r in all_requests if r.status in ("ready", "completed")),
    }

    q = (request.args.get("q") or "").strip().lower()
    status = (request.args.get("status") or "").strip()
    brand = (request.args.get("brand") or "").strip()
    page = request.args.get("page", 1, type=int) or 1

    filtered = all_requests
    if status:
        filtered = [r for r in filtered if r.status == status]
    if brand in ("ALTO_APPLICATIONS", "ALGRAPHICS"):
        filtered = [r for r in filtered if r.service.brand == brand]
    if q:
        filtered = [
            r for r in filtered
            if q in r.reference_code.lower()
            or q in (r.intake_payload or {}).get("summary", "").lower()
            or q in r.service.name.lower()
            or q in r.service.brand.lower()
        ]

    paged, page, pages, total = _paginate(filtered, page)
    return render_template(
        "portal/dashboard.html",
        requests_list=paged,
        counts=counts,
        q=q,
        status=status,
        brand=brand,
        page=page,
        pages=pages,
        total_filtered=total,
    )


@portal_bp.route("/requests/new", methods=["GET", "POST"])
@login_required
def new_request():
    services = Service.query.filter_by(is_active=True).order_by(Service.brand, Service.name).all()

    if request.method == "POST":
        service_id = request.form.get("service_id", type=int)
        service = db.session.get(Service, service_id) if service_id else None
        if not service or not service.is_active:
            flash(t("msg_select_valid_service"), "error")
            return render_template("portal/new_request.html", services=services), 400

        payload = build_intake_payload(service, request.form)
        if not payload["summary"]:
            flash(t("msg_summary_required"), "error")
            return render_template("portal/new_request.html", services=services), 400

        req_obj = ServiceRequest(
            reference_code=generate_reference_code(service.brand),
            client_id=current_user.id,
            service_id=service.id,
            status="pending",
            intake_payload=payload,
            quoted_price_tzs=service.base_price_tzs,
            due_date=date.today() + timedelta(days=service.turnaround_days),
        )
        db.session.add(req_obj)
        db.session.flush()

        log_audit(
            "request.created",
            actor_id=current_user.id,
            request_id=req_obj.id,
            new_status="pending",
            meta={
                "brand": service.brand,
                "service_slug": service.slug,
                "payload_json": json.dumps(payload),
            },
        )
        notify(
            staff_user_ids(),
            "@notif_new_request",
            ref=req_obj.reference_code,
            name=current_user.full_name,
            link=request_link(req_obj.id),
            request_id=req_obj.id,
        )
        db.session.commit()

        flash(t("msg_request_submitted", ref=req_obj.reference_code), "success")
        return redirect(url_for("portal.dashboard"))

    return render_template("portal/new_request.html", services=services)


@portal_bp.route("/requests/<int:request_id>")
@login_required
def request_detail(request_id: int):
    req_obj = db.session.get(ServiceRequest, request_id)
    if not req_obj:
        abort(404)

    if not current_user.is_staff_or_admin and req_obj.client_id != current_user.id:
        abort(403)

    timeline = (
        AuditLog.query.filter_by(request_id=req_obj.id)
        .order_by(AuditLog.created_at.asc(), AuditLog.id.asc())
        .all()
    )
    intake_files = [f for f in req_obj.files if f.kind == "intake"]
    deliverable_files = [f for f in req_obj.files if f.kind == "deliverable"]

    staff_hidden = is_hidden_from_staff(req_obj.id)
    staff_view = current_user.is_staff_or_admin
    can_edit = (staff_view and not staff_hidden) or _client_can_modify(req_obj)
    can_delete = (staff_view and not staff_hidden) or _client_can_delete(req_obj)
    can_message = (
        req_obj.status != "cancelled"
        and not staff_hidden
        and (staff_view or req_obj.client_id == current_user.id)
    )
    messages = (
        req_obj.messages
        if staff_view
        else [m for m in req_obj.messages if not m.is_internal]
    )
    messages = sorted(messages, key=lambda m: (m.created_at, m.id))
    delete_endpoint = "staff.delete_request" if staff_view else "portal.delete_request"
    edit_endpoint = "staff.edit_request" if staff_view else "portal.edit_request"

    return render_template(
        "portal/request_detail.html",
        req_obj=req_obj,
        timeline=timeline,
        messages=messages,
        intake_files=intake_files,
        deliverable_files=deliverable_files,
        can_edit=can_edit,
        can_delete=can_delete,
        can_message=can_message,
        staff_hidden=staff_hidden and staff_view,
        edit_endpoint=edit_endpoint,
        delete_endpoint=delete_endpoint,
    )


@portal_bp.route("/requests/<int:request_id>/edit", methods=["GET", "POST"])
@login_required
def edit_request(request_id: int):
    req_obj = db.session.get(ServiceRequest, request_id)
    if not req_obj:
        abort(404)

    # Clients may only edit their own requests, and only in allowed statuses.
    if req_obj.client_id != current_user.id:
        abort(403)
    if req_obj.status not in CLIENT_EDITABLE_STATUSES:
        flash(
            t("msg_request_no_longer_editable"),
            "warning",
        )
        return redirect(url_for("portal.request_detail", request_id=req_obj.id))

    service = req_obj.service
    payload = req_obj.intake_payload or {}

    if request.method == "POST":
        new_payload = build_intake_payload(service, request.form)
        if not new_payload["summary"]:
            flash(t("msg_summary_required"), "error")
            return render_template(
                "portal/edit_request.html",
                req_obj=req_obj,
                service=service,
                payload=new_payload,
            ), 400

        old_payload = req_obj.intake_payload
        req_obj.intake_payload = new_payload
        log_audit(
            "request.updated_by_client",
            actor_id=current_user.id,
            request_id=req_obj.id,
            old_status=req_obj.status,
            new_status=req_obj.status,
            meta={
                "brand": service.brand,
                "service_slug": service.slug,
                "old_payload_json": json.dumps(old_payload),
                "payload_json": json.dumps(new_payload),
            },
        )
        db.session.commit()
        flash(t("msg_updated_ref", ref=req_obj.reference_code), "success")
        return redirect(url_for("portal.request_detail", request_id=req_obj.id))

    return render_template(
        "portal/edit_request.html",
        req_obj=req_obj,
        service=service,
        payload=payload,
    )


@portal_bp.route("/requests/<int:request_id>/delete", methods=["POST"])
@login_required
def delete_request(request_id: int):
    req_obj = db.session.get(ServiceRequest, request_id)
    if not req_obj:
        abort(404)

    if req_obj.client_id != current_user.id:
        abort(403)
    if not client_can_delete(req_obj):
        flash(
            t("msg_delete_not_allowed"),
            "warning",
        )
        return redirect(url_for("portal.request_detail", request_id=req_obj.id))

    reference_code = req_obj.reference_code
    delete_request_with_audit(req_obj, actor_id=current_user.id)
    db.session.commit()
    flash(t("msg_request_deleted", ref=reference_code), "info")
    return redirect(url_for("portal.dashboard"))


@portal_bp.route("/requests/<int:request_id>/messages", methods=["POST"])
@login_required
def post_message(request_id: int):
    req_obj = db.session.get(ServiceRequest, request_id)
    if not req_obj:
        abort(404)

    staff_view = current_user.is_staff_or_admin
    if not staff_view and req_obj.client_id != current_user.id:
        abort(403)
    if is_hidden_from_staff(req_obj.id):
        abort(404)
    if req_obj.status == "cancelled":
        flash(t("msg_message_closed"), "warning")
        return redirect(url_for("portal.request_detail", request_id=req_obj.id))

    body = (request.form.get("body") or "").strip()
    if not body or len(body) > 2000:
        flash(t("msg_message_required"), "error")
        return redirect(url_for("portal.request_detail", request_id=req_obj.id))

    is_internal = bool(staff_view and request.form.get("is_internal") == "1")
    msg = RequestMessage(
        request_id=req_obj.id,
        sender_id=current_user.id,
        body=body,
        is_internal=is_internal,
    )
    db.session.add(msg)
    db.session.flush()

    log_audit(
        "message.created",
        actor_id=current_user.id,
        request_id=req_obj.id,
        meta={"message_id": msg.id, "is_internal": is_internal},
    )
    if is_internal:
        notify(
            [uid for uid in staff_user_ids() if uid != current_user.id],
            "@notif_internal_note",
            link=request_link(req_obj.id),
            request_id=req_obj.id,
            ref=req_obj.reference_code,
        )
    elif staff_view:
        notify(
            [req_obj.client_id],
            "@notif_staff_reply",
            link=request_link(req_obj.id),
            request_id=req_obj.id,
            ref=req_obj.reference_code,
        )
    else:
        notify(
            staff_user_ids(exclude_id=current_user.id),
            "@notif_client_message",
            link=request_link(req_obj.id),
            request_id=req_obj.id,
            ref=req_obj.reference_code,
        )
    db.session.commit()
    flash(t("msg_message_sent"), "success")
    return redirect(url_for("portal.request_detail", request_id=req_obj.id))


@portal_bp.route("/notifications/<int:notification_id>/read", methods=["POST"])
@login_required
def mark_notification_read(notification_id: int):
    note = db.session.get(Notification, notification_id)
    if not note:
        abort(404)
    if note.user_id != current_user.id:
        abort(403)
    note.is_read = True
    db.session.commit()
    target = safe_next_url(request.form.get("next")) or url_for("portal.dashboard")
    return redirect(target)


@portal_bp.route("/notifications/read-all", methods=["POST"])
@login_required
def mark_all_notifications_read():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update(
        {"is_read": True}, synchronize_session=False
    )
    db.session.commit()
    flash(t("msg_notifications_read"), "info")
    target = safe_next_url(request.form.get("next")) or url_for("portal.dashboard")
    return redirect(target)
