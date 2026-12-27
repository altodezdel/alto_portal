# Alto Portal

Client request portal for **Alto Applications & Algraphics** — built with Flask, Jinja2, SQLAlchemy and MySQL.

Clients submit service requests, exchange messages, and download deliverables. Staff manage the queue, update statuses, and upload deliverables. Admins additionally have access to the audit log.

## Features

- Client portal: new requests with brand-specific intake fields (Alto Applications / Algraphics), dashboard with search/filter/pagination, request timeline, messaging, file uploads/downloads, edit/delete within policy.
- Staff queue: search/filter/sort/pagination, status transitions, quoted price and due date, internal staff notes (never shown to clients), deliverable uploads with optional "mark ready", non-destructive removal from the staff queue.
- Admin audit log with action and reference filters, plus admin user management (create accounts, change roles, deactivate, generate one-time temporary passwords) and service catalogue management.
- In-app notifications (bell + dropdown), stored language-neutrally and rendered in each recipient's language. No email/SMTP.
- English / Swahili interface toggle (`/language/en`, `/language/sw`), plus light/dark theme and responsive layout.
- CSRF protection, role guards, safe redirect validation, streamed file uploads with SHA-256 hashes, login rate limiting, hashing of failed-login email metadata, custom error pages, favicon, and full audit snapshots on permanent deletion.

## Requirements

- Python 3.11+ (tested on 3.13)
- MySQL 8 / MariaDB (e.g. via XAMPP, listening on `127.0.0.1:3306`)

## Setup

1. **Clone and create a virtual environment**

   ```powershell
   git clone https://github.com/altodezdel/alto_portal.git
   cd alto_portal
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1      # Linux/macOS: source .venv/bin/activate
   pip install -r requirements.txt
   ```

2. **Configure environment variables**

   Copy `.env.example` to `.env` and set a long random `SECRET_KEY` plus your MySQL credentials:

   ```powershell
   Copy-Item .env.example .env
   ```

   | Variable | Default | Purpose |
   | --- | --- | --- |
   | `SECRET_KEY` | dev fallback | Flask session/CSRF signing key — **change in production** |
   | `DB_HOST`, `DB_PORT` | `127.0.0.1`, `3306` | MySQL host and port |
   | `DB_NAME` | `alto_portal` | Database name |
   | `DB_USER`, `DB_PASS` | `root`, empty | MySQL credentials |
   | `MAX_CONTENT_LENGTH_MB` | `10` | Max upload size |
   | `SESSION_COOKIE_SECURE` | `false` | Set `true` when serving over HTTPS |
   | `FLASK_DEBUG` | `false` | Dev-server debug mode only |

3. **Initialize the database (fresh install)**

   Import `sql/schema.sql` (creates the `alto_portal` database and all 7 tables, including `request_messages` and `notifications`), then `sql/seed.sql` (7 default services):

   ```powershell
   mysql -u root -p < sql\schema.sql
   mysql -u root -p < sql\seed.sql
   ```

   **Upgrading an older database?** If your database was created before messaging/notifications existed, run the additive migration instead:

   ```powershell
   mysql -u root -p alto_portal < sql\migration_features.sql
   ```

4. **Create an admin account**

   ```powershell
   flask --app run create-admin --name "Admin Name" --email admin@example.com --password "strong-password"
   ```

5. **Run the development server**

   ```powershell
   python run.py
   ```

   Open <http://127.0.0.1:5000>. `GET /health` returns `{"status": "ok", "database": "connected"}` when the DB is reachable.

## Tests

The test suite uses isolated SQLite databases, so it never touches your MySQL data:

```powershell
pip install -r requirements-dev.txt
python -m compileall -q app run.py tests
$env:PYTHONPATH = "."     # PowerShell; Linux/macOS: PYTHONPATH=.
pytest -q
```

GitHub Actions runs the same compile check and `pytest -q` on every push and pull request to `main` (`.github/workflows/tests.yml`).

## Production notes

- Set a strong `SECRET_KEY` and `SESSION_COOKIE_SECURE=true` behind HTTPS; keep `FLASK_DEBUG=false`.
- Serve via a WSGI server (e.g. Waitress or Gunicorn) behind a reverse proxy rather than the Flask dev server: `waitress-serve --host=127.0.0.1 --port=5000 run:app`.
- Back up both the MySQL database and the `storage/` directory (intake and deliverable files live on disk; `storage/` is excluded from git).

## Policies

- **Client edit**: only own requests in `pending` or `awaiting_client`.
- **Client delete**: permanent delete (removes request, files, and writes an audit snapshot) only for `pending` requests or `completed` requests that have at least one deliverable.
- **Staff "delete"**: non-destructive — hides the request from the staff queue only; the client's copy and files remain intact and the action is recorded in the audit log.
- **Internal notes**: `is_internal` messages are visible to staff only; clients never receive them.
- **Notifications**: in-app only, no SMTP/email delivery.

## Project layout

```text
app/
  __init__.py          app factory, CLI, /language/<lang>, /health, error handlers
  config.py            environment configuration
  models.py            SQLAlchemy models and user_loader
  security.py          role guards, login rate limiter, safe redirect validation
  i18n.py              English/Swahili catalogs and helpers
  blueprints/          auth, portal, staff, files routes
  services/            audit, file, notification, request logic
  templates/           Jinja2 templates (base + components + pages)
  static/              theme.css, intake.js, favicon.svg
sql/                   schema.sql, seed.sql, migration_features.sql
tests/                 pytest suite (isolated SQLite DBs)
.github/workflows/     CI test workflow
storage/               runtime uploads (gitignored; directories kept via .gitkeep)
run.py                 WSGI entry point / dev server launcher
```

Uploaded files are never committed to git. Only `.env.example` and `.gitkeep` placeholders are tracked for local configuration and storage folders.
