import json
import re
import secrets
import string
from datetime import date
from decimal import Decimal, InvalidOperation

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy.orm import aliased

from ...extensions import db
from ...i18n import t
from ...models import AuditLog, Service, ServiceRequest, User
from ...security import roles_required
from ...services.audit_service import log_audit
from ...services.notification_service import notify, request_link
from ...services.request_service import (
    ALL_STATUSES,
    allowed_statuses,
    archive_request_for_staff,
    build_intake_payload,
    can_transition,
    is_hidden_from_staff,
    staff_hidden_subquery,
)
from . import staff_bp


@staff_bp.route("/queue")
@roles_required("staff", "admin")
def queue():
    brand = request.args.get("brand", "").strip()
    status = request.args.get("status", "").strip()
    q = (request.args.get("q") or "").strip().lower()
    sort = (request.args.get("sort") or "newest").strip()
    page = request.args.get("page", 1, type=int) or 1

    query = ServiceRequest.query.join(Service)
    # Requests removed by staff are hidden from the staff queue only;
    # the client's copy remains untouched.
    query = query.filter(~ServiceRequest.id.in_(staff_hidden_subquery()))
    if brand in ("ALTO_APPLICATIONS", "ALGRAPHICS"):
        query = query.filter(Service.brand == brand)
    if status in ALL_STATUSES:
        query = query.filter(ServiceRequest.status == status)

    items = query.order_by(ServiceRequest.created_at.desc(), ServiceRequest.id.desc()).all()
    if q:
        items = [
            r for r in items
            if q in r.reference_code.lower()
            or q in r.client.full_name.lower()
            or q in r.client.email.lower()
            or q in r.service.name.lower()
            or q in r.service.brand.lower()
            or q in (r.intake_payload or {}).get("summary", "").lower()
        ]

    if sort == "due_soon":
        items.sort(key=lambda r: (r.due_date is None, r.due_date, r.created_at))
    elif sort == "oldest":
        items.sort(key=lambda r: (r.created_at, r.id))
    elif sort == "fee_high":
        items.sort(key=lambda r: (r.quoted_price_tzs or 0), reverse=True)

    total = len(items)
    pages = max(1, (total + 15 - 1) // 15)
    page = max(1, min(page, pages))
    start = (page - 1) * 15
    items = items[start:start + 15]
    return render_template(
        "staff/queue.html",
        items=items,
        brand=brand,
        status=status,
        q=q,
        sort=sort,
        page=page,
        pages=pages,
        total_filtered=total,
    )


@staff_bp.route("/requests/<int:request_id>/update", methods=["POST"])
@roles_required("staff", "admin")
def update_request(request_id: int):
    req_obj = db.session.get(ServiceRequest, request_id)
    if not req_obj or is_hidden_from_staff(req_obj.id):
        abort(404)

    next_status = (request.form.get("status") or "").strip()
    staff_notes = (request.form.get("staff_notes") or "").strip() or None
    old_status = req_obj.status

    if next_status and not can_transition(old_status, next_status):
        flash(t("msg_invalid_transition", old_status=old_status, next_status=next_status), "error")
        return redirect(url_for("staff.queue"))

    if next_status:
        req_obj.status = next_status
    req_obj.staff_notes = staff_notes
    req_obj.assigned_staff_id = current_user.id

    log_audit(
        "request.updated",
        actor_id=current_user.id,
        request_id=req_obj.id,
        old_status=old_status,
        new_status=req_obj.status,
    )
    if req_obj.status != old_status:
        notify(
            [req_obj.client_id],
            "@notif_status_changed",
            ref=req_obj.reference_code,
            status="@status:" + req_obj.status,
            link=request_link(req_obj.id),
            request_id=req_obj.id,
        )
    db.session.commit()
    flash(t("msg_queue_updated", ref=req_obj.reference_code, status=t("status_" + req_obj.status)), "success")
    return redirect(url_for("staff.queue"))


@staff_bp.route("/requests/<int:request_id>/edit", methods=["GET", "POST"])
@roles_required("staff", "admin")
def edit_request(request_id: int):
    req_obj = db.session.get(ServiceRequest, request_id)
    if not req_obj or is_hidden_from_staff(req_obj.id):
        abort(404)

    services = (
        Service.query.filter(
            (Service.is_active.is_(True)) | (Service.id == req_obj.service_id)
        )
        .order_by(Service.brand, Service.name)
        .all()
    )
    payload = req_obj.intake_payload or {}
    statuses = allowed_statuses(req_obj.status)

    def render_edit(status_code: int = 200, form_data: dict | None = None):
        return render_template(
            "staff/edit_request.html",
            req_obj=req_obj,
            services=services,
            payload=form_data if form_data is not None else payload,
            statuses=statuses,
            all_statuses=ALL_STATUSES,
        ), status_code

    if request.method == "POST":
        service_id = request.form.get("service_id", type=int)
        service = db.session.get(Service, service_id) if service_id else None
        if not service or (not service.is_active and service.id != req_obj.service_id):
            flash(t("msg_select_valid_service"), "error")
            return render_edit(400, build_intake_payload(req_obj.service, request.form))

        new_payload = build_intake_payload(service, request.form)
        if not new_payload["summary"]:
            flash(t("msg_summary_required"), "error")
            return render_edit(400, new_payload)

        next_status = (request.form.get("status") or req_obj.status).strip()
        old_status = req_obj.status
        if next_status and not can_transition(old_status, next_status):
            flash(t("msg_invalid_transition", old_status=old_status, next_status=next_status), "error")
            return redirect(url_for("staff.queue"))

        quoted_raw = (request.form.get("quoted_price_tzs") or "").strip()
        quoted_price = req_obj.quoted_price_tzs
        if quoted_raw:
            try:
                quoted_price = Decimal(quoted_raw)
                if not quoted_price.is_finite() or quoted_price < 0:
                    raise InvalidOperation
            except InvalidOperation:
                flash(t("msg_fee_invalid"), "error")
                return render_edit(400, new_payload)

        due_raw = (request.form.get("due_date") or "").strip()
        due_date = req_obj.due_date
        if due_raw:
            try:
                due_date = date.fromisoformat(due_raw)
            except ValueError:
                flash(t("msg_due_date_invalid"), "error")
                return render_edit(400, new_payload)
        elif "due_date" in request.form:
            due_date = None

        staff_notes = (request.form.get("staff_notes") or "").strip() or None

        req_obj.service_id = service.id
        req_obj.intake_payload = new_payload
        req_obj.quoted_price_tzs = quoted_price
        req_obj.due_date = due_date
        req_obj.staff_notes = staff_notes
        req_obj.assigned_staff_id = current_user.id
        if next_status:
            req_obj.status = next_status

        log_audit(
            "request.updated",
            actor_id=current_user.id,
            request_id=req_obj.id,
            old_status=old_status,
            new_status=req_obj.status,
            meta={
                "brand": service.brand,
                "service_slug": service.slug,
                "payload_json": json.dumps(new_payload),
                "quoted_price_tzs": str(req_obj.quoted_price_tzs) if req_obj.quoted_price_tzs is not None else None,
                "due_date": str(req_obj.due_date) if req_obj.due_date else None,
            },
        )
        if req_obj.status != old_status:
            notify(
                [req_obj.client_id],
                "@notif_status_changed",
                ref=req_obj.reference_code,
                status="@status:" + req_obj.status,
                link=request_link(req_obj.id),
                request_id=req_obj.id,
            )
        db.session.commit()
        flash(t("msg_queue_updated", ref=req_obj.reference_code, status=t("status_" + req_obj.status)), "success")
        return redirect(url_for("staff.queue"))

    return render_edit()


@staff_bp.route("/requests/<int:request_id>/delete", methods=["POST"])
@roles_required("staff", "admin")
def delete_request(request_id: int):
    req_obj = db.session.get(ServiceRequest, request_id)
    if not req_obj or is_hidden_from_staff(req_obj.id):
        abort(404)

    reference_code = req_obj.reference_code
    archive_request_for_staff(req_obj, actor_id=current_user.id)
    db.session.commit()
    flash(
        t("msg_removed_from_queue", ref=reference_code),
        "info",
    )
    return redirect(url_for("staff.queue"))


@staff_bp.route("/audit")
@roles_required("admin")
def audit():
    action = (request.args.get("action") or "").strip()
    ref_code = (request.args.get("ref") or "").strip().upper()
    limit = request.args.get("limit", 100, type=int)
    limit = max(25, min(limit, 500))

    actor = aliased(User)
    query = (
        db.session.query(AuditLog, actor, ServiceRequest)
        .outerjoin(actor, AuditLog.actor_id == actor.id)
        .outerjoin(ServiceRequest, AuditLog.request_id == ServiceRequest.id)
    )

    if action:
        query = query.filter(AuditLog.action == action)
    if ref_code:
        query = query.filter(ServiceRequest.reference_code.ilike(f"%{ref_code}%"))

    rows = (
        query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
        .all()
    )

    actions = [
        r[0]
        for r in db.session.query(AuditLog.action)
        .distinct()
        .order_by(AuditLog.action.asc())
        .all()
    ]

    return render_template(
        "staff/audit.html",
        rows=rows,
        actions=actions,
        action=action,
        ref_code=ref_code,
        limit=limit,
    )


def _temporary_password() -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(14))


@staff_bp.route("/users", methods=["GET", "POST"])
@roles_required("admin")
def users():
    all_users = User.query.order_by(User.role, User.full_name).all()
    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        phone = (request.form.get("phone") or "").strip() or None
        role = (request.form.get("role") or "").strip()
        password = request.form.get("password") or ""

        if len(full_name) < 2 or "@" not in email or role not in ("client", "staff", "admin"):
            flash(t("msg_user_validation"), "error")
            return render_template("staff/users.html", users=all_users), 400
        if len(password) < 8:
            flash(t("msg_user_password_short"), "error")
            return render_template("staff/users.html", users=all_users), 400
        if User.query.filter_by(email=email).first():
            flash(t("msg_user_email_exists"), "warning")
            return render_template("staff/users.html", users=all_users), 409

        user = User(full_name=full_name, email=email, phone=phone, role=role, is_active=True)
        user.set_password(password)
        db.session.add(user)
        db.session.flush()
        log_audit(
            "user.created",
            actor_id=current_user.id,
            meta={"user_id": user.id, "email": email, "role": role},
        )
        db.session.commit()
        flash(t("user_created", email=email), "success")
        return redirect(url_for("staff.users"))

    return render_template("staff/users.html", users=all_users)


@staff_bp.route("/users/<int:user_id>/update", methods=["POST"])
@roles_required("admin")
def update_user(user_id: int):
    target = db.session.get(User, user_id)
    if not target:
        abort(404)

    role = (request.form.get("role") or "").strip()
    is_active = request.form.get("is_active") == "1"
    reset_password = request.form.get("reset_password") == "1"

    if role not in ("client", "staff", "admin"):
        flash(t("msg_user_validation"), "error")
        return redirect(url_for("staff.users"))

    if target.id == current_user.id and (not is_active or role != "admin"):
        flash(t("msg_user_self_lockout"), "error")
        return redirect(url_for("staff.users"))
    if not is_active and target.role == "admin" and User.query.filter_by(role="admin", is_active=True).count() <= 1:
        flash(t("msg_user_self_lockout"), "error")
        return redirect(url_for("staff.users"))

    temp_password = None
    if reset_password:
        temp_password = _temporary_password()
        target.set_password(temp_password)
    target.role = role
    target.is_active = is_active

    log_audit(
        "user.updated",
        actor_id=current_user.id,
        meta={
            "user_id": target.id,
            "email": target.email,
            "role": role,
            "is_active": is_active,
            "password_reset": reset_password,
        },
    )
    db.session.commit()
    flash(t("user_updated", email=target.email), "success")
    if temp_password:
        flash(t("temp_password_generated", email=target.email, password=temp_password), "info")
    return redirect(url_for("staff.users"))


def _service_form_values(form):
    brand = (form.get("brand") or "").strip()
    slug = (form.get("slug") or "").strip().lower()
    name = (form.get("name") or "").strip()
    description = (form.get("description") or "").strip() or None
    is_active = form.get("is_active") == "1"
    try:
        price = Decimal((form.get("base_price_tzs") or "0").strip())
        if not price.is_finite() or price < 0:
            raise InvalidOperation
    except InvalidOperation:
        price = None
    try:
        turnaround = int((form.get("turnaround_days") or "0").strip())
    except ValueError:
        turnaround = 0
    return brand, slug, name, description, price, turnaround, is_active


def _valid_service_form(brand, slug, name, price, turnaround) -> bool:
    return (
        brand in ("ALTO_APPLICATIONS", "ALGRAPHICS")
        and bool(re.fullmatch(r"[a-z0-9-]{2,80}", slug))
        and len(name) >= 2
        and price is not None
        and 1 <= turnaround <= 365
    )


@staff_bp.route("/services", methods=["GET", "POST"])
@roles_required("admin")
def services():
    all_services = Service.query.order_by(Service.brand, Service.name).all()
    if request.method == "POST":
        brand, slug, name, description, price, turnaround, is_active = _service_form_values(request.form)
        if not _valid_service_form(brand, slug, name, price, turnaround):
            flash(t("msg_service_validation"), "error")
            return render_template("staff/services.html", services=all_services), 400
        if Service.query.filter_by(slug=slug).first():
            flash(t("msg_service_slug_exists"), "warning")
            return render_template("staff/services.html", services=all_services), 409

        service = Service(
            brand=brand,
            slug=slug,
            name=name,
            description=description,
            base_price_tzs=price,
            turnaround_days=turnaround,
            is_active=is_active,
        )
        db.session.add(service)
        db.session.flush()
        log_audit(
            "service.created",
            actor_id=current_user.id,
            meta={"service_id": service.id, "slug": slug, "brand": brand},
        )
        db.session.commit()
        flash(t("service_created", name=name), "success")
        return redirect(url_for("staff.services"))

    return render_template("staff/services.html", services=all_services)


@staff_bp.route("/services/<int:service_id>/edit", methods=["POST"])
@roles_required("admin")
def edit_service(service_id: int):
    service = db.session.get(Service, service_id)
    if not service:
        abort(404)

    brand, slug, name, description, price, turnaround, is_active = _service_form_values(request.form)
    if not _valid_service_form(brand, slug, name, price, turnaround):
        flash(t("msg_service_validation"), "error")
        return redirect(url_for("staff.services"))
    if Service.query.filter(Service.slug == slug, Service.id != service.id).first():
        flash(t("msg_service_slug_exists"), "warning")
        return redirect(url_for("staff.services"))
    # Brand determines which intake fields are parsed, so keep it stable once used.
    if brand != service.brand and ServiceRequest.query.filter_by(service_id=service.id).first():
        flash(t("msg_service_validation"), "error")
        return redirect(url_for("staff.services"))

    old_brand = service.brand
    service.brand = brand
    service.slug = slug
    service.name = name
    service.description = description
    service.base_price_tzs = price
    service.turnaround_days = turnaround
    service.is_active = is_active
    log_audit(
        "service.updated",
        actor_id=current_user.id,
        meta={"service_id": service.id, "slug": slug, "brand": brand, "old_brand": old_brand},
    )
    db.session.commit()
    flash(t("service_updated", name=name), "success")
    return redirect(url_for("staff.services"))
