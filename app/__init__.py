import click
from flask import Flask, jsonify, g, redirect, request, session, url_for
from flask_login import current_user
from sqlalchemy import text

from .config import Config
from .extensions import csrf, db, login_manager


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
    from .i18n import DEFAULT_LANG, SUPPORTED_LANGS, get_lang, normalize_lang, t, t_message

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
        target = request.form.get("next") or request.args.get("next") or request.referrer
        if not target or not target.startswith("/") or target.startswith("//"):
            target = url_for("auth.login")
        return redirect(target)

    # Available in imported Jinja macros as well as templates.
    app.jinja_env.globals["t"] = t
    app.jinja_env.globals["t_message"] = t_message

    @app.context_processor
    def inject_i18n():
        return {"t": t, "current_lang": g.get("lang", DEFAULT_LANG), "supported_langs": SUPPORTED_LANGS}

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
