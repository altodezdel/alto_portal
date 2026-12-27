import hashlib

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ...extensions import db
from ...i18n import t
from ...models import User
from ...security import (
    clear_login_attempts,
    login_attempt_key,
    login_rate_limited,
    record_failed_login,
    safe_next_url,
)
from ...services.audit_service import log_audit
from . import auth_bp


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("staff.queue" if current_user.is_staff_or_admin else "portal.dashboard"))

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        rate_key = login_attempt_key(request.remote_addr or "", email)

        if login_rate_limited(rate_key):
            flash(t("msg_too_many_attempts"), "error")
            return render_template("auth/login.html", mode="login"), 429

        user = User.query.filter_by(email=email).first()
        if not user or not user.check_password(password):
            record_failed_login(rate_key)
            log_audit(
                "auth.login_failed",
                meta={"email_hash": hashlib.sha256(email.encode("utf-8")).hexdigest()[:16]},
            )
            db.session.commit()
            flash(t("msg_invalid_credentials"), "error")
            return render_template("auth/login.html", mode="login"), 401

        if not user.is_active:
            flash(t("msg_account_disabled"), "warning")
            return render_template("auth/login.html", mode="login"), 403

        clear_login_attempts(rate_key)
        login_user(user)
        log_audit("auth.login_success", actor_id=user.id)
        db.session.commit()

        next_url = safe_next_url(request.args.get("next"))
        if next_url:
            return redirect(next_url)
        return redirect(url_for("staff.queue" if user.is_staff_or_admin else "portal.dashboard"))

    return render_template("auth/login.html", mode="login")


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("portal.dashboard"))

    if request.method == "POST":
        full_name = (request.form.get("full_name") or "").strip()
        email = (request.form.get("email") or "").strip().lower()
        phone = (request.form.get("phone") or "").strip() or None
        password = request.form.get("password") or ""

        if len(full_name) < 2 or "@" not in email or len(password) < 8:
            flash(t("msg_register_validation"), "error")
            return render_template("auth/login.html", mode="register"), 400

        if User.query.filter_by(email=email).first():
            flash(t("msg_email_exists"), "warning")
            return render_template("auth/login.html", mode="register"), 409

        user = User(full_name=full_name, email=email, phone=phone, role="client")
        user.set_password(password)
        db.session.add(user)
        db.session.flush()
        log_audit("auth.register", actor_id=user.id)
        db.session.commit()

        login_user(user)
        flash(t("msg_register_welcome"), "success")
        return redirect(url_for("portal.dashboard"))

    return render_template("auth/login.html", mode="register")


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    actor_id = current_user.id
    log_audit("auth.logout", actor_id=actor_id)
    db.session.commit()
    logout_user()
    flash(t("msg_signed_out_short"), "info")
    return redirect(url_for("auth.login"))

@auth_bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        current_password = request.form.get("current_password") or ""
        new_password = request.form.get("new_password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        if not current_user.check_password(current_password):
            log_audit("auth.password_change_failed", actor_id=current_user.id, meta={"reason": "bad_current_password"})
            db.session.commit()
            flash(t("msg_password_incorrect"), "error")
            return render_template("auth/change_password.html"), 400

        if len(new_password) < 8:
            flash(t("msg_password_min"), "error")
            return render_template("auth/change_password.html"), 400

        if new_password != confirm_password:
            flash(t("msg_password_mismatch"), "error")
            return render_template("auth/change_password.html"), 400

        if current_user.check_password(new_password):
            flash(t("msg_password_same"), "warning")
            return render_template("auth/change_password.html"), 400

        current_user.set_password(new_password)
        log_audit("auth.password_changed", actor_id=current_user.id)
        db.session.commit()

        flash(t("msg_password_updated_ok"), "success")
        return redirect(
            url_for("staff.queue" if current_user.is_staff_or_admin else "portal.dashboard")
        )

    return render_template("auth/change_password.html")
