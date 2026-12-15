# Production release and recovery runbook

This runbook prepares a release without embedding provider credentials, GST details, or a deployment-specific API address in source. Do not use the local development `.env` for production.

## Before deploying

1. Choose the hosting environment and provide HTTPS URLs for the frontend and API. Configure backend CORS for the exact frontend origin.
2. Configure production-only PostgreSQL connection URLs and a strong, random `JWT_SECRET_KEY` in the host's secret manager. Set `APP_ENV=production` and `DEBUG=false`.
3. Confirm shop GSTIN, registered state, and registered address from the business registration certificate. Do not infer these values from a customer, supplier, or machine location.
4. Obtain CA confirmation before approving an effective-dated revenue-recognition policy. Do not change policy for historic invoices.
5. Set SMTP or Twilio credentials only in the backend secret store. Keep scheduled delivery disabled until the owner confirms recipient addresses, message templates, and consent requirements.

## Database backup and recovery

The backup service requires `pg_dump` and `pg_restore` on the backend host. Match their PostgreSQL major version to the server. On Windows, verify the installed PostgreSQL client-tools directory is on the backend process `PATH`:

```powershell
where.exe pg_dump
where.exe pg_restore
pg_dump --version
pg_restore --version
```

Configure `DATABASE_BACKUP_DIR` to a private directory outside all frontend/public paths. Configure `BACKUP_TEST_DATABASE_URL` to a separate disposable PostgreSQL database; never point it at the production application database.

Before release, create a manual archive, validate its checksum and archive catalog, and run **Test restore** against the isolated database. Configure a host scheduler only after that recovery drill passes. Keep the recovery log and backup storage protected separately from public web assets. A production restore replaces the application database; use it only under an approved incident procedure after the application has created its safety archive.

The current development host lacks `pg_dump` and `pg_restore`. Therefore the existing backup code has not produced or restored a real archive in this environment.

## Backend and web release

1. Take a database snapshot using the deployment platform's established process.
2. Apply the forward Alembic migration to the selected production database from a controlled release job:

   ```powershell
   python -m alembic upgrade head
   ```

3. Start the backend and verify `/api/health` and `/api/db-health` before routing user traffic.
4. Set `VITE_API_BASE_URL` to the deployed HTTPS API origin, then build and serve the frontend over HTTPS:

   ```powershell
   npm run build
   ```

5. Verify login, protected routes, invoice posting, stock movement, accounting reports, GST reconciliation, audit access, and a restore drill in staging before the production rollout.

## Android and iOS release

Native builds must include a reachable HTTPS API endpoint. Create a local `frontend/.env.mobile` from `frontend/.env.mobile.example`, set the API URL, then run:

```powershell
npm run mobile:sync
```

Open `frontend/android` in Android Studio with an Android SDK installed to build and test an APK/AAB. Build the iOS project on macOS with Xcode; verify the app identifier with the owner before store signing. The project is scaffolded, but Android SDK verification and iOS/Xcode builds have not been performed on this Windows host.

## Release and rollback controls

- Keep a tested pre-release backup and preserve the prior application build.
- Deploy backend migrations before frontend code that depends on them.
- Perform smoke checks with a restricted test user before enabling business users.
- Roll back the application build first when possible. Restore the database only when a migration or data incident requires it, and only through the approved recovery process.
- Record deployment, migration, backup, validation, and restore outcomes in the protected operational log.
