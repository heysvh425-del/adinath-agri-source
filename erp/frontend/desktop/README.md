# Adinath Agro ERP Windows client

The desktop client packages the existing React application. It does not run a local ERP API or business database. Every workstation sends authenticated requests to the configured FastAPI origin; the central PostgreSQL database remains the source of truth.

## Local development

Start the existing FastAPI and Vite services, then run:

```powershell
npm run desktop:dev
```

The development launcher uses `http://127.0.0.1:8000` only when `ADINATH_API_BASE_URL` is not supplied. This local default is not accepted by the production build.

## Windows installer

Build the installer from `frontend`:

```powershell
npm run desktop:installer
```

The installer is written to `release/AdinathAgroSetup.exe`. On first launch it asks for the central ERP HTTPS origin supplied by the business administrator, then saves that non-secret address in the current Windows user's application data. It rejects HTTP, localhost, documentation domains, credentials, and URL paths. Business data remains on the central API and database.

To preconfigure a known HTTPS origin in an installer, set `ADINATH_API_BASE_URL` before building. This is optional; do not use a guessed address. The installer creates Start Menu and desktop shortcuts, supports an assisted per-machine install, and preserves the workstation's configuration on uninstall. Same-AppId installers can upgrade the client; they never migrate or reset the central business database.

The API origin is configuration, not a credential. Database passwords, JWT signing keys, provider keys, and other secrets must remain on the backend.

## Backend deployment requirements

1. Deploy one HTTPS FastAPI service and one PostgreSQL database reachable by that service. Do not expose PostgreSQL to workstations.
2. Run the backward-compatible Alembic migration to the latest revision before enabling live updates.
3. Allow `app://erp` in production `CORS_ORIGINS` for the packaged renderer. Add any web application origin separately if one is used.
4. Configure `DIRECT_DATABASE_URL` as a restricted, TLS-enabled PostgreSQL session connection. The live update listener uses `LISTEN/NOTIFY`, which requires a session-affine connection and must not use a PgBouncer transaction-pool URL. Runtime API queries continue using `DATABASE_URL`.
5. Keep database firewall rules private to the API and authorized administration hosts. Configure backups, monitoring, secret rotation, and restore testing independently of desktop packaging.

Business updates are derived from committed, non-authentication audit rows. PostgreSQL broadcasts a generic invalidation message only; the WebSocket does not send customer, inventory, invoice, or financial values. A connected client prompts the operator to refresh the current view, preserving unsaved form edits. Normal API requests always read and write the central database; offline financial and stock transactions are not queued or marked successful.

## Release dependencies

- A real production API hostname, valid TLS certificate, production database, production CORS settings, and backend deployment are required before building the production installer.
- Windows code signing requires the business's code-signing certificate. No signing key is stored in this repository.
- Automatic desktop updates require a signed update manifest and secure update hosting. They are not enabled here; distribute a verified, signed installer for client upgrades until that service is configured.
- Three-computer synchronization and concurrency tests must use isolated staging data and cannot be claimed from local single-machine tests.
