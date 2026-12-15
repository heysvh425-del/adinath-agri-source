# Adinath Agro Service ERP — Backend

FastAPI backend foundation for Adinath Agro Service ERP.

## Project Structure

```text
backend/
├── .env.example            # Local Docker sample environment configuration
├── .env.staging.example    # Supabase Staging sample template
├── .env.production.example # Supabase Production sample template
├── .gitignore              # Git exclusions for .venv, secrets, and caches
├── README.md
├── alembic.ini             # Alembic configuration
├── pytest.ini              # Pytest configuration
├── requirements.txt        # Pinned Python dependencies
├── alembic/                # Database migration environment and scripts
│   ├── env.py
│   ├── script.py.mako
│   └── versions/
├── app/
│   ├── main.py             # FastAPI application entry point
│   ├── api/
│   │   ├── router.py       # Central API router (/api)
│   │   └── routes/         # Route modules (health.py, etc.)
│   ├── core/
│   │   └── config.py       # Pydantic Settings configuration (local/staging/prod)
│   ├── db/
│   │   ├── base.py         # SQLAlchemy 2.x DeclarativeBase & naming conventions
│   │   └── session.py      # SQLAlchemy Engine, SessionLocal, get_db, health check
│   ├── models/             # SQLAlchemy ORM models registry
│   ├── schemas/            # Pydantic request/response schemas
│   └── services/           # Business logic layer
└── tests/                  # Pytest test suite (local DB only)
```

## Environment Architecture

The backend maintains three strictly isolated environments with separate credentials and databases:

| Environment | `APP_ENV` | Database Target | Purpose |
| --- | --- | --- | --- |
| **Local** | `local` | Docker Desktop PostgreSQL (`docker-compose.yml`, host port `5433`) | Local development and automated Pytest runs |
| **Staging** | `staging` | Dedicated Supabase PostgreSQL project (`sslmode=require`) | Pre-production integration & migration verification |
| **Production** | `production` | Separate dedicated Supabase PostgreSQL project (`sslmode=require`) | Live production hosting (never Docker Desktop) |

- Docker Desktop is used **strictly** for local development and testing.
- All three environments share the same FastAPI, SQLAlchemy 2.x (`psycopg` v3), and Alembic setup via environment variables (`DATABASE_URL`, optional `DIRECT_DATABASE_URL` for Alembic migrations over Supabase direct connections, `POSTGRES_SSLMODE`, and `DB_PREPARED_STATEMENTS`).
- Automated tests include a guard in `tests/conftest.py` preventing execution when `APP_ENV=production` or when targeting any non-local database host.

## Prerequisites

- Python 3.12
- Existing virtual environment at `backend/.venv`
- Docker Desktop (for local PostgreSQL via root `docker-compose.yml`)

## Setup & Running Locally

All commands below assume your working directory is `backend/`.

### 1. Activate the Virtual Environment

**Windows (PowerShell):**

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
```

**Windows (Command Prompt):**

```cmd
cd backend
.venv\Scripts\activate.bat
```

**macOS / Linux:**

```bash
cd backend
source .venv/bin/activate
```

### 2. Install Dependencies (if needed)

The virtual environment at `backend/.venv` already includes the dependencies listed in `requirements.txt`. To sync dependencies in a fresh environment:

```bash
pip install -r requirements.txt
```

### 3. Configure Environment Variables

Copy `.env.example` to `.env` and update values for your environment (do not commit `.env`):

**PowerShell:**

```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**

```bash
cp .env.example .env
```

Configuration is loaded via Pydantic Settings (`app/core/config.py`, optionally overridden with `ENV_FILE`):

- `APP_NAME`, `APP_VERSION`, `APP_ENV` (`local` | `staging` | `production`), `DEBUG`, `API_PREFIX`
- `CORS_ORIGINS` (comma-separated URLs or JSON list)
- `POSTGRES_HOST`, `POSTGRES_PORT` (defaults to `5433` on host to avoid colliding with existing local `5432` instances), `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_SSLMODE`
- `DATABASE_URL` (full PostgreSQL URI; `postgres://` and `postgresql://` are normalized to `postgresql+psycopg://`, with `sslmode=require` applied automatically for remote staging/production hosts)
- `DIRECT_DATABASE_URL` (optional direct/session URI for Alembic migrations when `DATABASE_URL` uses a PgBouncer pooler such as Supabase `:6543`)
- `DATABASE_BACKUP_DIR` (private persistent directory for custom-format full database archives, manifests, and recovery logs)
- `DATABASE_BACKUP_TIMEOUT_SECONDS` (maximum duration for each `pg_dump`/`pg_restore` operation)
- `BACKUP_TEST_DATABASE_URL` (optional, separate PostgreSQL database for confirmed recovery drills; must use the same PostgreSQL major version and Alembic schema revision as the application database)
- `NOTIFICATION_EMAIL_PROVIDER`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM`, `SMTP_USE_SSL`, `SMTP_USE_STARTTLS`, optional paired `SMTP_USERNAME`/`SMTP_PASSWORD`
- `NOTIFICATION_SMS_PROVIDER`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and either `TWILIO_FROM` or `TWILIO_MESSAGING_SERVICE_SID`
- `NOTIFICATION_ALERT_EMAIL_TO` and `NOTIFICATION_ALERT_SMS_TO` (comma-separated internal low-stock/expiry recipients; SMS must be entered in E.164 format)
- `NOTIFICATION_SCHEDULING_ENABLED` (defaults to `false`; scheduled reminders are not enqueued until explicitly enabled)
- `NOTIFICATION_RETRY_MAX_ATTEMPTS`, `SMTP_TIMEOUT_SECONDS`, and `NOTIFICATION_HTTP_TIMEOUT_SECONDS`
- `SQLALCHEMY_ECHO`, `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_RECYCLE`, `DB_PREPARED_STATEMENTS`

### 4. Start Local PostgreSQL (Docker Desktop)

From the project root (`AdinathAgro/`), start the PostgreSQL container defined in `../docker-compose.yml`:

```powershell
docker compose --env-file backend/.env up -d
```

Check container readiness:

```powershell
docker compose ps
```

### 5. Start the FastAPI Development Server

```bash
uvicorn app.main:app --reload
```

Available endpoints:

- Health check: `GET http://127.0.0.1:8000/api/health`
- Database health check: `GET http://127.0.0.1:8000/api/health/db`
- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

## Running Tests

Ensure the Docker PostgreSQL container is running (`docker compose --env-file backend/.env up -d` from project root), then run Pytest from `backend/` using the virtual environment:

```powershell
.\.venv\Scripts\pytest.exe -v
```

(Or `pytest -v` when the virtual environment is activated.)

## Database & Migrations

SQLAlchemy 2.x (`app/db/base.py`, `app/db/session.py`) and Alembic (`alembic.ini`, `alembic/env.py`) both load database settings from `app/core/config.py` (`backend/.env` / environment variables) and connect to PostgreSQL using the `psycopg` v3 driver.

Verify Alembic database connectivity, revision history, and schema sync against local Docker PostgreSQL:

```powershell
.\.venv\Scripts\alembic.exe current
.\.venv\Scripts\alembic.exe history
.\.venv\Scripts\alembic.exe check
.\.venv\Scripts\alembic.exe upgrade head
```

For Staging or Production Supabase migrations, supply the target environment variables (or `ENV_FILE`) and run `alembic upgrade head` against that environment's `DIRECT_DATABASE_URL` (never from local tests).

## Financial periods and database recovery

Migration `aa48d3c41d9f` adds immutable financial-year references, one-time opening-balance journal links, and backup metadata. Apply it with `alembic upgrade head`, then run the idempotent permission seed once (`python -m app.db.seeds`) so existing role assignments receive the new financial-period permissions. New posting dates require a configured financial year. Create the Indian April-to-March year from **Administration → Periods & Backups**; custom year dates are limited to owner/admin users. Period close and reopening events are recorded in the audit log. Existing year dates cannot be edited after periods or journals exist.

Opening balances are posted only from account amounts explicitly entered from verified books. The system does not infer or fill a balancing equity value. The entries must balance and the database enforces one opening-balance journal per financial year. Financial-year close requires all its periods closed and draft journals resolved; posted transactions remain unchanged.

Backups use the PostgreSQL `pg_dump` and `pg_restore` client tools installed on the backend host. Each archive is a full custom-format dump of the configured database, checked by SHA-256 and `pg_restore --list`. Configure `DATABASE_BACKUP_DIR` on private persistent storage, outside the frontend/public directories. On Linux, the service sets directory/file permissions to owner-only. On Windows, configure the directory's NTFS ACL so only the backend service identity (plus required system administrators) can read it. Do not place backup files in the repository or a web-served path. Credentials are passed through a short-lived private `pgpass` file, not command arguments or logs.

Scheduled execution is delegated to the host scheduler so multiple API workers do not create duplicate jobs. Run this command from the `backend` directory:

```text
python -m app.services.database_backups --scheduled
```

For Windows Task Scheduler, create a daily task with the backend virtual environment's `python.exe` as **Program**, `-m app.services.database_backups --scheduled` as **Arguments**, and the `backend` directory as **Start in**. For Linux cron, an example daily 02:00 run is:

```cron
0 2 * * * cd /opt/adinath-agro/backend && /opt/adinath-agro/backend/.venv/bin/python -m app.services.database_backups --scheduled
```

Before a live restore, the owner/admin must type `RESTORE <backup UUID>` in the confirmation dialog. The API checks archive integrity, PostgreSQL major version, and Alembic revision, creates and verifies a full safety backup, then restores in one PostgreSQL transaction. Failed restores roll back and are logged. Recovery manifests and the append-only recovery log are stored beside archives so history remains available after restoring an older database snapshot. The download and restore APIs never return connection credentials.

For recovery drills, provision a separate, disposable database, migrate it to the same application revision, and configure `BACKUP_TEST_DATABASE_URL` in the secret manager. The **Test restore** action requires `TEST RESTORE <backup UUID>`, verifies that the target is not the application database, creates a safety backup of the test database, and restores only into that target. It is disabled when no separate test database is configured. A test restore was not run as part of implementation because it overwrites its target database and requires an explicit confirmation.

## Outbound notifications

Migration `5c89df77ab12` adds notification templates, a durable delivery queue, and sanitized delivery-attempt history. Apply migrations with `alembic upgrade head`. SMTP email and Twilio SMS credentials are loaded only by the backend from environment variables or the hosting platform's secret manager. Keep populated `.env` files out of Git; the example files contain placeholders only. The API exposes provider readiness but never returns credential values, and the connection test authenticates without sending a message.

The admin-only **Settings → Notifications** screen allows connection checks, template edits, masked delivery history, and controlled retries. A queued email is marked **accepted** when the SMTP relay accepts it; that does not prove recipient delivery. Twilio messages remain **accepted** until a later worker poll reads a `delivered`, `failed`, or `undelivered` provider status. Delivery logs retain only generic error summaries and provider status codes; they do not store raw provider responses or credentials. Queue rows contain the recipient and rendered message required for asynchronous delivery, so protect database access and backups accordingly.

Scheduled notifications are opt-in. After configuring the owner's credentials, confirmed internal alert recipients, and reviewing customer contacts/templates, set `NOTIFICATION_SCHEDULING_ENABLED=true` in the backend environment. Use the host scheduler to run from the `backend` directory:

```text
python -m app.services.notification_worker
```

For Windows Task Scheduler, use the backend virtual environment's `python.exe`, set `-m app.services.notification_worker` as the arguments, and the `backend` directory as **Start in**. Use separate verified credentials and recipients in staging. SMS targets must already include a valid international country prefix; the ERP will not add one. With no provider credentials, queued records become **blocked** and no delivery is attempted. No provider credentials are included in the repository, so production activation requires the business owner's credentials.

## GST business identity and tax location

The configured shop profile currently has no registered GSTIN, GST state code, or registered address. Do not fill these fields from an assumed location. The owner must confirm the registration certificate details and enter the correct values in **Settings → Shop & Invoice Settings**. The API checks GSTIN structure, uses its leading state code, and rejects disagreement with a separately entered state code. The displayed state name is derived from the GST state-code table; legacy GSTIN/state snapshots remain unchanged. New invoice tax classification is blocked until a verified shop state is configured, so the ERP does not silently classify an unknown shop as intra-state. Customer state/GSTIN pairs and explicit place-of-supply codes are checked by the same rules.

Intra-state invoices split applicable GST into CGST and SGST; inter-state invoices use IGST, based on the configured shop state and place of supply. Existing invoice snapshots are not rewritten when profile details are corrected. ERP GST reports are internal summaries for review and do not submit returns or imply government portal acceptance.

Once ERP models are added:

1. Import new SQLAlchemy models in `app/models/__init__.py` so `Base.metadata` discovers them.
2. Generate migrations:
   ```bash
   alembic revision --autogenerate -m "initial schema"
   ```
3. Apply migrations:
   ```bash
   alembic upgrade head
   ```
