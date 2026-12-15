"""Private PostgreSQL backup, validation, restore, and recovery-log operations.

Archives are full custom-format pg_dump files. Passwords are supplied to PostgreSQL tools
through a short-lived, private pgpass file and are never placed in process arguments or logs.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import uuid

from fastapi import HTTPException, status
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models.governance import DatabaseBackup


class BackupOperationError(RuntimeError):
    """An actionable backup-tool error with no credential material."""


def _backup_dir(settings: Settings) -> Path:
    path = Path(settings.DATABASE_BACKUP_DIR).expanduser().resolve()
    forbidden_roots = [
        (Path(__file__).resolve().parents[3] / "frontend").resolve(),
        (Path(__file__).resolve().parents[3] / "frontend" / "public").resolve(),
        (Path(__file__).resolve().parents[3] / "frontend" / "dist").resolve(),
        (Path(__file__).resolve().parents[1] / "static").resolve(),
    ]
    if any(path == root or root in path.parents for root in forbidden_roots):
        raise BackupOperationError("Backup storage must be outside public web directories.")
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        path.chmod(0o700)
    return path


def _runtime_url(settings: Settings) -> str:
    """Use the configured direct PostgreSQL connection when available for dump tools."""
    return settings.alembic_database_uri


def _target_url(settings: Settings, test_target: bool = False) -> str:
    if test_target:
        if not settings.BACKUP_TEST_DATABASE_URL:
            raise BackupOperationError("No separate backup test database is configured.")
        return settings._resolve_url_with_ssl(settings.BACKUP_TEST_DATABASE_URL)
    return _runtime_url(settings)


def _url_parts(database_url: str) -> tuple[URL, str]:
    parsed = make_url(database_url)
    if parsed.drivername.startswith("postgresql+"):
        parsed = parsed.set(drivername="postgresql")
    if not parsed.database:
        raise BackupOperationError("The configured PostgreSQL URL has no database name.")
    return parsed, parsed.database


def _db_identity(db: Session) -> dict[str, str | None]:
    row = db.execute(
        text("SELECT current_database(), current_setting('server_version'), (SELECT version_num FROM alembic_version LIMIT 1)")
    ).one()
    return {"database_name": str(row[0]), "server_version": str(row[1]), "schema_revision": str(row[2]) if row[2] else None}


def _identity_for_url(database_url: str) -> dict[str, str | None]:
    engine = create_engine(database_url, pool_pre_ping=True, pool_size=1, max_overflow=0)
    try:
        with engine.connect() as connection:
            database_name, server_version = connection.execute(
                text("SELECT current_database(), current_setting('server_version')")
            ).one()
            has_alembic = connection.execute(text("SELECT to_regclass('public.alembic_version')")).scalar()
            schema_revision = None
            if has_alembic:
                schema_revision = connection.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
            return {
                "database_name": str(database_name),
                "server_version": str(server_version),
                "schema_revision": str(schema_revision) if schema_revision else None,
            }
    except Exception as exc:
        raise BackupOperationError("Unable to verify the configured PostgreSQL database identity and schema.") from exc
    finally:
        engine.dispose()


def _major(version: str | None) -> int | None:
    if not version:
        return None
    match = re.match(r"\s*(\d+)", version)
    if not match:
        return None
    value = int(match.group(1))
    return value if value >= 10 else None


def _tool(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise BackupOperationError(f"Required PostgreSQL utility '{name}' is not installed on the backend host.")
    return found


def _safe_error(stderr: str | None, code: int) -> str:
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", errors="replace")
    message = (stderr or "").strip()
    message = re.sub(r"(?i)(postgres(?:ql)?(?:\+[a-z0-9]+)?://)[^\s/@:]+:[^\s/@]+@", r"\1[redacted]@", message)
    message = re.sub(r"(?i)(password\s*[=:]\s*)\S+", r"\1[redacted]", message)
    message = re.sub(r"(?im)^.*(pgpass|password authentication).*?$", "PostgreSQL authentication failed; verify secure server configuration.", message)
    return (message[:1200] if message else f"PostgreSQL utility exited with code {code}.")


def _escape_pgpass(value: str) -> str:
    return value.replace("\\", "\\\\").replace(":", "\\:")


def _pg_env(database_url: str, private_dir: Path) -> tuple[dict[str, str], Path]:
    parsed, _ = _url_parts(database_url)
    pgpass = private_dir / f".pgpass-{uuid.uuid4().hex}"
    host = parsed.host or "localhost"
    port = str(parsed.port or 5432)
    user = parsed.username or ""
    password = parsed.password or ""
    contents = ":".join(_escape_pgpass(item) for item in (host, port, parsed.database or "*", user, password)) + "\n"
    descriptor = os.open(pgpass, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(contents)
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        pgpass.unlink(missing_ok=True)
        raise
    env = os.environ.copy()
    env["PGPASSFILE"] = str(pgpass)
    if parsed.query.get("sslmode"):
        env["PGSSLMODE"] = parsed.query["sslmode"]
    if parsed.query.get("sslrootcert"):
        env["PGSSLROOTCERT"] = parsed.query["sslrootcert"]
    if parsed.query.get("sslcert"):
        env["PGSSLCERT"] = parsed.query["sslcert"]
    if parsed.query.get("sslkey"):
        env["PGSSLKEY"] = parsed.query["sslkey"]
    return env, pgpass


def _pg_args(database_url: str) -> list[str]:
    parsed, database_name = _url_parts(database_url)
    args: list[str] = []
    if parsed.host:
        args.extend(["--host", parsed.host])
    if parsed.port:
        args.extend(["--port", str(parsed.port)])
    if parsed.username:
        args.extend(["--username", parsed.username])
    args.extend(["--no-password", "--dbname", database_name])
    return args


def _run_pg(
    tool_name: str,
    args: list[str],
    *,
    database_url: str,
    private_dir: Path,
    settings: Settings,
    stdout=None,
) -> subprocess.CompletedProcess:
    executable = _tool(tool_name)
    env, pgpass = _pg_env(database_url, private_dir)
    try:
        result = subprocess.run(
            [executable, *args],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=stdout if stdout is not None else subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=stdout is None,
            timeout=max(60, settings.DATABASE_BACKUP_TIMEOUT_SECONDS),
            check=False,
            shell=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise BackupOperationError(f"{tool_name} exceeded the configured operation timeout.") from exc
    except OSError as exc:
        raise BackupOperationError(f"Unable to start {tool_name} on the backend host.") from exc
    finally:
        pgpass.unlink(missing_ok=True)
    if result.returncode != 0:
        raise BackupOperationError(_safe_error(result.stderr, result.returncode))
    return result


def _tool_version(tool_name: str, settings: Settings) -> str:
    executable = _tool(tool_name)
    try:
        result = subprocess.run(
            [executable, "--version"], capture_output=True, text=True,
            timeout=15, check=False, shell=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise BackupOperationError(f"Unable to read {tool_name} version.") from exc
    if result.returncode:
        raise BackupOperationError(_safe_error(result.stderr, result.returncode))
    return (result.stdout or "").strip()[:128]


def _write_event(settings: Settings, *, action: str, backup_id: uuid.UUID | str | None, result: str, detail: str | None = None) -> None:
    private_dir = _backup_dir(settings)
    event = {
        "at": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "backup_id": str(backup_id) if backup_id else None,
        "result": result,
        "detail": detail,
    }
    event_file = private_dir / "recovery.log"
    descriptor = os.open(event_file, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, separators=(",", ":")) + "\n")
        handle.flush()
        os.fsync(handle.fileno())


def _try_write_event(settings: Settings, **kwargs) -> None:
    """Best-effort log append used after restore so log I/O cannot falsify restore outcome."""
    try:
        _write_event(settings, **kwargs)
    except OSError:
        pass


def _manifest_path(settings: Settings, backup: DatabaseBackup) -> Path:
    return _backup_dir(settings) / f"{backup.id}.manifest.json"


def _manifest_payload(backup: DatabaseBackup) -> dict:
    return {
        "id": str(backup.id),
        "filename": backup.filename,
        "kind": backup.kind,
        "status": backup.status,
        "sha256": backup.sha256,
        "file_size_bytes": backup.file_size_bytes,
        "database_name": backup.database_name,
        "server_version": backup.server_version,
        "schema_revision": backup.schema_revision,
        "pg_dump_version": backup.pg_dump_version,
        "created_by_user_id": str(backup.created_by_user_id) if backup.created_by_user_id else None,
        "started_at": backup.started_at.isoformat(),
        "completed_at": backup.completed_at.isoformat() if backup.completed_at else None,
        "last_operation_at": backup.last_operation_at.isoformat() if backup.last_operation_at else None,
        "last_operation_result": backup.last_operation_result,
        "error_summary": backup.error_summary,
    }


def _write_manifest(settings: Settings, backup: DatabaseBackup) -> None:
    manifest = _manifest_path(settings, backup)
    temporary = manifest.with_name(f".{manifest.name}.{uuid.uuid4().hex}.tmp")
    with temporary.open("x", encoding="utf-8") as handle:
        json.dump(_manifest_payload(backup), handle, separators=(",", ":"))
        handle.flush()
        os.fsync(handle.fileno())
    if os.name != "nt":
        temporary.chmod(0o600)
    os.replace(temporary, manifest)


def _hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def _make_backup(
    db: Session,
    *,
    settings: Settings,
    kind: str,
    created_by_user_id: uuid.UUID | None,
    database_url: str,
    identity: dict[str, str | None],
) -> DatabaseBackup:
    private_dir = _backup_dir(settings)
    backup_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    filename = f"adinath_{kind.lower()}_{stamp}_{backup_id.hex}.dump"
    archive = private_dir / filename
    row = DatabaseBackup(
        id=backup_id,
        filename=filename,
        kind=kind,
        status="RUNNING",
        database_name=str(identity["database_name"]),
        server_version=identity.get("server_version"),
        schema_revision=identity.get("schema_revision"),
        pg_dump_version=None,
        created_by_user_id=created_by_user_id,
        started_at=now,
    )
    db.add(row)
    db.commit()
    try:
        row.pg_dump_version = _tool_version("pg_dump", settings)
        db.commit()
        # Exclusive creation prevents an accidental overwrite, including on retry.
        with archive.open("xb") as output:
            _run_pg(
                "pg_dump",
                ["--format=custom", "--no-owner", "--no-acl", *_pg_args(database_url)],
                database_url=database_url,
                private_dir=private_dir,
                settings=settings,
                stdout=output,
            )
            output.flush()
            os.fsync(output.fileno())
        digest, size = _hash_file(archive)
        if size <= 0:
            raise BackupOperationError("pg_dump returned an empty archive.")
        listing = _run_pg(
            "pg_restore",
            ["--list", str(archive)],
            database_url=database_url,
            private_dir=private_dir,
            settings=settings,
        )
        # A separate recovery-test database can intentionally be empty; a successful
        # pg_restore catalog read is sufficient to verify that its safety archive is valid.
        row.sha256 = digest
        row.file_size_bytes = size
        if os.name != "nt":
            archive.chmod(0o600)
        row.status = "SUCCEEDED"
        row.completed_at = datetime.now(timezone.utc)
        row.error_summary = None
        db.commit()
        try:
            _write_manifest(settings, row)
            _write_event(settings, action="backup", backup_id=row.id, result="SUCCEEDED", detail=f"{kind} archive completed ({size} bytes).")
        except OSError:
            # The archive and its database row are already committed; do not discard a valid dump.
            pass
        return row
    except Exception as exc:
        archive.unlink(missing_ok=True)
        row.status = "FAILED"
        row.completed_at = datetime.now(timezone.utc)
        row.error_summary = str(exc)[:1200]
        db.commit()
        try:
            _write_manifest(settings, row)
        except OSError:
            pass
        _try_write_event(settings, action="backup", backup_id=row.id, result="FAILED", detail=row.error_summary)
        if isinstance(exc, BackupOperationError):
            raise
        raise BackupOperationError(str(exc)[:1200]) from exc


def create_backup(
    db: Session,
    *,
    user_id: uuid.UUID | None,
    kind: str = "MANUAL",
    settings: Settings | None = None,
) -> DatabaseBackup:
    active_settings = settings or get_settings()
    identity = _db_identity(db)
    target_url = _runtime_url(active_settings)
    target_parts, _target_dbname = _url_parts(target_url)
    runtime_parts, _runtime_dbname = _url_parts(active_settings.sqlalchemy_database_uri)
    if (target_parts.host, target_parts.port, target_parts.database) != (runtime_parts.host, runtime_parts.port, runtime_parts.database):
        direct_identity = _identity_for_url(target_url)
        if (direct_identity.get("database_name"), direct_identity.get("schema_revision")) != (
            identity.get("database_name"), identity.get("schema_revision")
        ):
            raise BackupOperationError("DIRECT_DATABASE_URL does not identify the same database and schema as the running application.")
    return _make_backup(
        db,
        settings=active_settings,
        kind=kind.upper(),
        created_by_user_id=user_id,
        database_url=_runtime_url(active_settings),
        identity=identity,
    )


def _archive_path(settings: Settings, backup: DatabaseBackup) -> Path:
    private_dir = _backup_dir(settings)
    if Path(backup.filename).name != backup.filename or not backup.filename.lower().endswith(".dump"):
        raise BackupOperationError("Backup record has an invalid archive filename.")
    return private_dir / backup.filename


def _validate_archive(
    db: Session,
    *,
    backup: DatabaseBackup,
    settings: Settings,
    target_url: str,
    target_identity: dict[str, str | None],
    allow_empty_schema: bool = False,
) -> tuple[bool, int, str]:
    archive = _archive_path(settings, backup)
    if backup.status in {"FAILED", "RUNNING"} or not archive.is_file():
        return False, 0, "Backup archive is missing or incomplete."
    digest, size = _hash_file(archive)
    if not backup.sha256 or digest != backup.sha256 or size != backup.file_size_bytes:
        return False, 0, "Backup checksum or file size does not match its verified manifest."
    if _major(backup.server_version) != _major(target_identity.get("server_version")):
        return False, 0, "PostgreSQL major versions do not match; restore is blocked for compatibility."
    if not backup.schema_revision:
        return False, 0, "Backup metadata is missing its application schema revision."
    target_schema = target_identity.get("schema_revision")
    if (not target_schema and not allow_empty_schema) or (target_schema and backup.schema_revision != target_schema):
        return False, 0, "Application database schema revisions do not match; restore is blocked for compatibility."

    listing = _run_pg(
        "pg_restore",
        ["--list", str(archive)],
        database_url=target_url,
        private_dir=_backup_dir(settings),
        settings=settings,
    )
    entries = [line for line in (listing.stdout or "").splitlines() if line and not line.startswith(";")]
    if not entries:
        return False, 0, "Backup archive contains no restorable database objects."
    return True, len(entries), "Archive checksum, PostgreSQL version, schema revision, and restore catalog are valid."


def validate_backup(
    db: Session,
    *,
    backup_id: uuid.UUID,
    settings: Settings | None = None,
    test_target: bool = False,
) -> dict:
    active_settings = settings or get_settings()
    backup = db.get(DatabaseBackup, backup_id)
    if backup is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Backup record was not found.")
    target_url = _target_url(active_settings, test_target)
    target_identity = _db_identity(db) if not test_target else _identity_for_url(target_url)
    try:
        valid, entries, message = _validate_archive(
            db,
            backup=backup,
            settings=active_settings,
            target_url=target_url,
            target_identity=target_identity,
            allow_empty_schema=test_target,
        )
    except BackupOperationError as exc:
        valid, entries, message = False, None, str(exc)
    backup.last_operation_at = datetime.now(timezone.utc)
    backup.last_operation_result = "VALIDATED" if valid else "VALIDATION_FAILED"
    if valid and not test_target and backup.status in {"SUCCEEDED", "VALIDATED"}:
        backup.status = "VALIDATED"
    if not valid:
        backup.error_summary = message
    else:
        backup.error_summary = None
    db.commit()
    _write_manifest(active_settings, backup)
    _write_event(active_settings, action="validate", backup_id=backup.id, result=backup.last_operation_result, detail=message)
    source_schema = backup.schema_revision
    target_schema = target_identity.get("schema_revision")
    compatible = (
        _major(backup.server_version) == _major(target_identity.get("server_version"))
        and bool(source_schema)
        and (target_schema == source_schema or (test_target and not target_schema))
    )
    return {"backup_id": backup.id, "valid": valid, "compatible": compatible, "message": message, "archive_entries": entries}


def _restore_archive(settings: Settings, archive: Path, target_url: str) -> None:
    _run_pg(
        "pg_restore",
        [
            "--clean", "--if-exists", "--single-transaction", "--exit-on-error",
            "--no-owner", "--no-acl", *_pg_args(target_url), str(archive),
        ],
        database_url=target_url,
        private_dir=_backup_dir(settings),
        settings=settings,
    )


def _sync_manifests(db: Session, settings: Settings) -> None:
    """Rebuild backup catalog rows lost when an older database snapshot is restored."""
    for manifest_path in _backup_dir(settings).glob("*.manifest.json"):
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
            backup_id = uuid.UUID(payload["id"])
            row = db.get(DatabaseBackup, backup_id)
            if row is None:
                row = DatabaseBackup(
                    id=backup_id,
                    filename=payload["filename"],
                    kind=payload["kind"],
                    status=payload["status"],
                    database_name=payload["database_name"],
                    started_at=datetime.fromisoformat(payload["started_at"]),
                )
                db.add(row)
            row.sha256 = payload.get("sha256")
            row.file_size_bytes = payload.get("file_size_bytes")
            row.server_version = payload.get("server_version")
            row.schema_revision = payload.get("schema_revision")
            row.pg_dump_version = payload.get("pg_dump_version")
            row.created_by_user_id = uuid.UUID(payload["created_by_user_id"]) if payload.get("created_by_user_id") else None
            row.completed_at = datetime.fromisoformat(payload["completed_at"]) if payload.get("completed_at") else None
            row.last_operation_at = datetime.fromisoformat(payload["last_operation_at"]) if payload.get("last_operation_at") else None
            row.last_operation_result = payload.get("last_operation_result")
            row.error_summary = payload.get("error_summary")
        except (OSError, ValueError, KeyError, TypeError):
            continue
    db.commit()


def restore_backup(
    db: Session,
    *,
    backup_id: uuid.UUID,
    confirmation: str,
    user_id: uuid.UUID,
    settings: Settings | None = None,
) -> dict:
    active_settings = settings or get_settings()
    backup = db.get(DatabaseBackup, backup_id)
    if backup is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Backup record was not found.")
    expected = f"RESTORE {backup.id}"
    if confirmation.strip() != expected:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Type '{expected}' exactly to confirm database restoration.")
    target_url = _target_url(active_settings)
    target_identity = _db_identity(db)
    target_parts, _target_dbname = _url_parts(target_url)
    runtime_parts, _runtime_dbname = _url_parts(active_settings.sqlalchemy_database_uri)
    if (target_parts.host, target_parts.port, target_parts.database) != (runtime_parts.host, runtime_parts.port, runtime_parts.database):
        direct_identity = _identity_for_url(target_url)
        if (direct_identity.get("database_name"), direct_identity.get("schema_revision")) != (
            target_identity.get("database_name"), target_identity.get("schema_revision")
        ):
            raise HTTPException(status.HTTP_409_CONFLICT, "The direct restore connection does not match the running application's database and schema.")
    validation = validate_backup(db, backup_id=backup_id, settings=active_settings)
    if not validation["valid"] or not validation["compatible"]:
        raise HTTPException(status.HTTP_409_CONFLICT, validation["message"])

    # A complete safety backup must succeed before pg_restore can touch the live database.
    safety = create_backup(db, user_id=user_id, kind="SAFETY", settings=active_settings)
    if safety.status != "SUCCEEDED":
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Safety backup failed; database restore was not started.")
    archive = _archive_path(active_settings, backup)
    backup.status = "RESTORING"
    backup.last_operation_at = datetime.now(timezone.utc)
    backup.last_operation_result = "RESTORING"
    backup.error_summary = None
    db.commit()
    try:
        _write_manifest(active_settings, backup)
    except OSError:
        pass
    _try_write_event(active_settings, action="restore", backup_id=backup.id, result="RESTORING", detail=f"Safety backup {safety.id} completed before restore.")
    try:
        _restore_archive(active_settings, archive, target_url)
    except Exception as exc:
        db.rollback()
        # Restoration runs in one transaction; a failed pg_restore rolls its DDL and data back.
        try:
            backup = db.get(DatabaseBackup, backup_id)
            if backup is not None:
                backup.status = "RESTORE_FAILED"
                backup.last_operation_at = datetime.now(timezone.utc)
                backup.last_operation_result = "RESTORE_FAILED"
                backup.error_summary = str(exc)[:1200]
                db.commit()
                _write_manifest(active_settings, backup)
        except Exception:
            db.rollback()
        _try_write_event(active_settings, action="restore", backup_id=backup_id, result="RESTORE_FAILED", detail=str(exc)[:1200])
        if isinstance(exc, BackupOperationError):
            raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, str(exc)) from exc
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Database restore failed; the safety backup was retained.") from exc

    # The destructive operation has completed. Catalog or log problems must not be reported as
    # a failed restore because that could prompt an unsafe, unnecessary second restore attempt.
    db.expire_all()
    try:
        backup = db.get(DatabaseBackup, backup_id)
        if backup is not None:
            backup.status = "RESTORED"
            backup.last_operation_at = datetime.now(timezone.utc)
            backup.last_operation_result = "RESTORED"
            backup.error_summary = None
            db.commit()
            _write_manifest(active_settings, backup)
        _sync_manifests(db, active_settings)
    except Exception:
        db.rollback()
        _try_write_event(
            active_settings,
            action="restore_catalog",
            backup_id=backup_id,
            result="RESTORED_CATALOG_WARNING",
            detail="Database restore completed; backup catalog synchronization needs review.",
        )
    _try_write_event(active_settings, action="restore", backup_id=backup_id, result="RESTORED", detail=f"Safety archive {safety.filename} is retained.")
    return {"backup_id": backup_id, "status": "RESTORED", "safety_backup_id": safety.id, "message": "Database restore completed. The pre-restore safety backup is retained."}


def test_restore_backup(
    db: Session,
    *,
    backup_id: uuid.UUID,
    confirmation: str,
    user_id: uuid.UUID,
    settings: Settings | None = None,
) -> dict:
    """Restore an archive only to the explicitly configured, separate recovery-test database."""
    active_settings = settings or get_settings()
    backup = db.get(DatabaseBackup, backup_id)
    if backup is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Backup record was not found.")
    expected = f"TEST RESTORE {backup.id}"
    if confirmation.strip() != expected:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Type '{expected}' exactly to confirm the isolated recovery test.")
    target_url = _target_url(active_settings, test_target=True)
    runtime_url = _runtime_url(active_settings)
    target, target_name = _url_parts(target_url)
    runtime, runtime_name = _url_parts(runtime_url)
    if (target.host, target.port, target_name) == (runtime.host, runtime.port, runtime_name):
        raise HTTPException(status.HTTP_409_CONFLICT, "The recovery-test database must be a separate database from the configured application database.")
    identity = _identity_for_url(target_url)
    validation = validate_backup(db, backup_id=backup_id, settings=active_settings, test_target=True)
    if not validation["valid"] or not validation["compatible"]:
        raise HTTPException(status.HTTP_409_CONFLICT, validation["message"])
    safety = _make_backup(
        db,
        settings=active_settings,
        kind="SAFETY",
        created_by_user_id=user_id,
        database_url=target_url,
        identity=identity,
    )
    backup.status = "RESTORING"
    backup.last_operation_at = datetime.now(timezone.utc)
    backup.last_operation_result = "TEST_RESTORING"
    db.commit()
    try:
        _write_manifest(active_settings, backup)
    except OSError:
        pass
    _try_write_event(active_settings, action="test_restore", backup_id=backup.id, result="RESTORING", detail=f"Separate recovery-test database; safety archive {safety.id} created.")
    try:
        _restore_archive(active_settings, _archive_path(active_settings, backup), target_url)
    except Exception as exc:
        db.rollback()
        try:
            backup = db.get(DatabaseBackup, backup_id)
            if backup is not None:
                backup.status = "RESTORE_FAILED"
                backup.last_operation_at = datetime.now(timezone.utc)
                backup.last_operation_result = "TEST_RESTORE_FAILED"
                backup.error_summary = str(exc)[:1200]
                db.commit()
                _write_manifest(active_settings, backup)
        except Exception:
            db.rollback()
        _try_write_event(active_settings, action="test_restore", backup_id=backup_id, result="TEST_RESTORE_FAILED", detail=str(exc)[:1200])
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Isolated recovery test failed; the test database safety backup was retained.") from exc

    try:
        backup.status = "SUCCEEDED"
        backup.last_operation_at = datetime.now(timezone.utc)
        backup.last_operation_result = "TEST_RESTORED"
        backup.error_summary = None
        db.commit()
        _write_manifest(active_settings, backup)
    except Exception:
        db.rollback()
    _try_write_event(active_settings, action="test_restore", backup_id=backup.id, result="TEST_RESTORED", detail=f"Isolated recovery test succeeded. Safety archive {safety.filename} is retained.")
    return {"backup_id": backup.id, "status": "TEST_RESTORED", "safety_backup_id": safety.id, "message": "Isolated recovery test completed successfully; the application database was not changed."}


def list_backups(db: Session, settings: Settings | None = None) -> list[DatabaseBackup]:
    active_settings = settings or get_settings()
    rows = {row.id: row for row in db.scalars(select(DatabaseBackup).order_by(DatabaseBackup.started_at.desc())).all()}
    for manifest_path in _backup_dir(active_settings).glob("*.manifest.json"):
        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
            backup_id = uuid.UUID(payload["id"])
            if backup_id in rows:
                continue
            rows[backup_id] = DatabaseBackup(
                id=backup_id,
                filename=payload["filename"],
                kind=payload["kind"],
                status=payload["status"],
                sha256=payload.get("sha256"),
                file_size_bytes=payload.get("file_size_bytes"),
                database_name=payload["database_name"],
                server_version=payload.get("server_version"),
                schema_revision=payload.get("schema_revision"),
                pg_dump_version=payload.get("pg_dump_version"),
                created_by_user_id=uuid.UUID(payload["created_by_user_id"]) if payload.get("created_by_user_id") else None,
                started_at=datetime.fromisoformat(payload["started_at"]),
                completed_at=datetime.fromisoformat(payload["completed_at"]) if payload.get("completed_at") else None,
                last_operation_at=datetime.fromisoformat(payload["last_operation_at"]) if payload.get("last_operation_at") else None,
                last_operation_result=payload.get("last_operation_result"),
                error_summary=payload.get("error_summary"),
            )
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return sorted(rows.values(), key=lambda row: row.started_at, reverse=True)


def get_backup_file(settings: Settings, backup: DatabaseBackup) -> Path:
    archive = _archive_path(settings, backup)
    if backup.status not in {"SUCCEEDED", "VALIDATED", "RESTORED", "RESTORE_FAILED"} or not archive.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Verified backup archive is unavailable.")
    digest, _size = _hash_file(archive)
    if not backup.sha256 or digest != backup.sha256:
        raise HTTPException(status.HTTP_409_CONFLICT, "Backup archive checksum verification failed.")
    return archive


def read_recovery_log(settings: Settings | None = None, limit: int = 500) -> list[dict]:
    active_settings = settings or get_settings()
    log_path = _backup_dir(active_settings) / "recovery.log"
    if not log_path.exists():
        return []
    try:
        lines = log_path.read_text(encoding="utf-8").splitlines()[-max(1, min(limit, 1000)):]
        return [json.loads(line) for line in lines]
    except (OSError, ValueError):
        return []


def capabilities(settings: Settings | None = None) -> dict:
    active_settings = settings or get_settings()
    return {
        "schedule_command": "python -m app.services.database_backups --scheduled",
        "test_restore_available": bool(active_settings.BACKUP_TEST_DATABASE_URL),
    }


def run_scheduled_backup() -> None:
    """CLI entry point intended for the host's cron/Task Scheduler service."""
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        create_backup(db, user_id=None, kind="SCHEDULED")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Create a full database backup for the ERP.")
    parser.add_argument("--scheduled", action="store_true", help="Mark this backup as scheduled by the host scheduler.")
    args = parser.parse_args()
    from app.db.session import SessionLocal

    with SessionLocal() as session:
        backup = create_backup(session, user_id=None, kind="SCHEDULED" if args.scheduled else "MANUAL")
        print(f"Backup {backup.id} completed: {backup.filename} ({backup.file_size_bytes} bytes)")
