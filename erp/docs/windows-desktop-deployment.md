# Central Windows desktop deployment

## Repository audit

The repository already contains a React 19/Vite client, a FastAPI service, SQLAlchemy, Alembic migrations, and PostgreSQL configuration. It is not a Node/Express/MySQL application. The desktop client reuses the React ERP; it does not start a local business API or database. This deployment keeps the existing stack and data model intact.

## Target architecture

```mermaid
flowchart LR
  C1[Windows ERP client 1\nElectron or browser]
  C2[Windows ERP client 2\nElectron or browser]
  C3[Windows ERP client 3\nElectron or browser]
  TLS[HTTPS reverse proxy\nProduction API hostname]
  API[FastAPI workers\nAuth, permissions, validation]
  DB[(Private PostgreSQL\nCentral source of truth)]
  NOTIFY[PostgreSQL NOTIFY\nCommitted audit changes]

  C1 -->|HTTPS API + authenticated WSS| TLS
  C2 -->|HTTPS API + authenticated WSS| TLS
  C3 -->|HTTPS API + authenticated WSS| TLS
  TLS --> API
  API -->|Pooled TLS database connections| DB
  DB --> NOTIFY
  NOTIFY --> API
  API -->|Generic invalidation event| C1
  API -->|Generic invalidation event| C2
  API -->|Generic invalidation event| C3
```

PostgreSQL accepts connections only from the backend and approved administration hosts. Clients receive a generic change notification and refresh data through the authenticated API. Financial and stock actions are online-only; the client does not report success before the server commits them, and no offline financial queue is enabled.

Critical stock posting locks the current inventory rows, refreshes SQLAlchemy's cached row state after acquiring the lock, checks available quantities again, and commits inventory, ledger, and audit changes in one transaction. Critical create operations accept idempotency keys. The PostgreSQL change trigger runs after audit inserts commit, so other API workers receive the same invalidation.

## Central server configuration

1. Provision one HTTPS API hostname and a certificate trusted by every workstation.
2. Deploy FastAPI on a supported server and PostgreSQL on a private network. Do not publish PostgreSQL ports to workstation or public networks.
3. Configure backend secrets through the host secret manager. Set `APP_ENV=production`, `DEBUG=false`, strong JWT signing material, TLS database URLs, and exact CORS origins. Configure `DIRECT_DATABASE_URL` as a session connection for migrations and PostgreSQL `LISTEN/NOTIFY`; it must not use transaction pooling.
4. Apply the forward Alembic migration in a controlled release step, take a pre-release backup, and check `/api/health` and `/api/health/db` before routing clients.
5. Configure monitoring, private logs, scheduled backups, and a separate recovery-test database. Complete a restore drill before production use.

Use [production-release.md](production-release.md) and [the backend production template](../backend/.env.production.example) for the full release checklist. Example values in that template are placeholders.

## Windows client build

The Electron package uses the existing frontend, Adinath logo asset, an isolated `app://erp` origin, a restrictive Content Security Policy, context isolation, disabled Node integration, renderer sandboxing, and a minimal preload bridge. The NSIS configuration creates Start Menu and desktop shortcuts, supports an assisted per-machine install and upgrades, and preserves workstation app data when uninstalled. If the installer has no preconfigured server address, first launch asks the operator for the central HTTPS API origin and stores that non-secret address in the current Windows user's app data. The profile holds only server configuration and client session state; business data remains central.

Build the installer from `frontend`:

```powershell
npm run desktop:installer
```

The build produces `frontend/release/AdinathAgroSetup.exe`. The first-run setup validates HTTPS and rejects credentials, URL paths, reserved placeholder hostnames, localhost, and documentation domains. A known origin can optionally be preconfigured with `ADINATH_API_BASE_URL` before building; do not use a guessed hostname. The application never receives a database URL or database credential.

`npm run desktop:dir` produces an unpacked client for smoke checks. `npm run desktop:dev` remains local-development-only. Windows code signing and automatic updates are not configured: a publisher certificate, secure update host, signed manifest, and release policy are required before enabling them. Until then, distribute an owner-verified signed installer through the business's chosen channel.

## Verification record

The local isolated QA database was exercised with three separately authenticated WebSocket clients on one development host. All three connected, observed category and product changes through PostgreSQL invalidation, and read the shared records through the API. Two simultaneous deliveries competed for one unit: one committed, one received HTTP 422, final stock was zero, and retrying the successful idempotency key returned the original delivery. This verifies the local multi-client workflow and central database locking; it is not a three-computer network test.

The full backend suite passed on a newly created disposable local database after applying all migrations through `d7aa21c59f04` (45 passed). The frontend suite passed (12 passed), and the production frontend build completed. Browser QA on isolated local data exercised sign-in, dashboard, product and opening-stock setup, low-stock alert, purchase order and goods receipt, invoice discount/tax, partial delivery and receipt, sales return/credit note, invoice and report printing, and CSV export. The invoice and report print flows produced valid PDF output. These checks did not touch the business database.

The installer was built successfully at `frontend/release/AdinathAgroSetup.exe` (119.3 MB). It contains no server address, so first launch requests the administrator-provided HTTPS API origin. This build is unsigned because the business code-signing certificate was not supplied. A production connection still requires the actual API deployment, hostname, valid certificate, and matching backend CORS configuration.

Production hostname, production certificate, production server, clean-machine installation, signed upgrade, and deployment rollback remain unverified until those external resources are supplied. No production deployment or database change is performed by this repository workflow.
