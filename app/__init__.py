import click
from flask import Flask, jsonify, g, redirect, render_template, request, session, url_for
from flask_login import current_user
from flask_wtf.csrf import CSRFError
from sqlalchemy import text
from werkzeug.exceptions import HTTPException

from .config import Config
from .extensions import csrf, db, login_manager
from .security import safe_next_url


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Ensure upload directories exist outside static/
    app.config["INTAKE_DIR"].mkdir(parents=True, exist_ok=True)
    app.config["DELIVERABLES_DIR"].mkdir(parents=True, exist_ok=True)

    # Initialize extensions
    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    from . import models  # noqa: F401

    from .blueprints.auth import auth_bp
    from .i18n import DEFAULT_LANG, EXPORT_FORMATS, SUPPORTED_LANGS, get_lang, normalize_lang, t, t_message

    from .blueprints.portal import portal_bp
    from .blueprints.staff import staff_bp
    from .blueprints.files import files_bp

    app.register_blueprint(files_bp)

    app.register_blueprint(portal_bp)
    app.register_blueprint(staff_bp)

    app.register_blueprint(auth_bp)

    @app.before_request
    def set_language():
        g.lang = get_lang()

    @app.route("/language/<lang>", methods=["GET", "POST"])
    def set_language(lang):
        session["lang"] = normalize_lang(lang)
        target = safe_next_url(request.form.get("next") or request.args.get("next"))
        if target is None:
            target = url_for("auth.login")
        return redirect(target)

    # Available in imported Jinja macros as well as templates.
    app.jinja_env.globals["t"] = t
    app.jinja_env.globals["t_message"] = t_message

    @app.context_processor
    def inject_i18n():
        return {
            "t": t,
            "current_lang": g.get("lang", DEFAULT_LANG),
            "supported_langs": SUPPORTED_LANGS,
            "export_formats": EXPORT_FORMATS,
        }

    @app.context_processor
    def inject_notifications():
        if not current_user.is_authenticated:
            return {"notifications": [], "unread_notification_count": 0}
        from .services.notification_service import recent_for, unread_count_for

        return {
            "notifications": recent_for(current_user.id),
            "unread_notification_count": unread_count_for(current_user.id),
        }

    @app.route("/")
    def index():
        return redirect(url_for("auth.login"))

    @app.route("/favicon.ico")
    def favicon():
        return redirect(url_for("static", filename="favicon.svg"), code=302)

    error_pages = {
        400: ("error_400_title", "error_400_msg"),
        403: ("error_403_title", "error_403_msg"),
        404: ("error_404_title", "error_404_msg"),
        413: ("error_413_title", "error_413_msg"),
        429: ("error_429_title", "error_400_msg"),
        500: ("error_500_title", "error_500_msg"),
    }

    def render_error_page(code: int):
        title_key, msg_key = error_pages.get(code, error_pages[500])
        try:
            if current_user.is_authenticated:
                back_url = url_for("staff.queue" if current_user.is_staff_or_admin else "portal.dashboard")
            else:
                back_url = url_for("auth.login")
        except Exception:
            back_url = url_for("auth.login")
        return render_template(
            "errors/error.html",
            code=code,
            title=t(title_key),
            message=t(msg_key),
            back_url=back_url,
        )

    @app.errorhandler(CSRFError)
    def handle_csrf_error(exc):
        return render_error_page(400), 400

    @app.errorhandler(HTTPException)
    def handle_http_exception(exc):
        code = exc.code or 500
        if code not in error_pages:
            return exc
        return render_error_page(code), code

    @app.errorhandler(Exception)
    def handle_unexpected_error(exc):
        app.logger.exception("Unhandled application error")
        return render_error_page(500), 500

    @app.route("/health")
    def health():
        try:
            db.session.execute(text("SELECT 1"))
            return jsonify({"status": "ok", "database": "connected"}), 200
        except Exception as exc:
            return jsonify({"status": "error", "detail": str(exc)}), 500

    @app.cli.command("create-admin")
    @click.option("--name", required=True)
    @click.option("--email", required=True)
    @click.option("--password", required=True)
    def create_admin(name, email, password):
        existing = models.User.query.filter_by(email=email.lower().strip()).first()
        if existing:
            click.echo("User already exists.")
            return
        admin = models.User(
            full_name=name.strip(),
            email=email.lower().strip(),
            role="admin",
        )
        admin.set_password(password)
        db.session.add(admin)
        db.session.commit()
        click.echo(f"Created admin account: {admin.email}")

    return app
