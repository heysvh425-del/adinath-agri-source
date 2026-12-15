"""Permission-controlled full database backup and recovery routes."""

from typing import Annotated
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.auth import User
from app.schemas.governance import (
    BackupCapabilitiesView,
    BackupValidationView,
    DatabaseBackupView,
    RestoreRequest,
    TestRestoreRequest,
)
from app.services.database_backups import (
    BackupOperationError,
    capabilities,
    create_backup,
    get_backup_file,
    list_backups,
    read_recovery_log,
    restore_backup,
    test_restore_backup,
    validate_backup,
)

router = APIRouter(prefix="/database-backups", tags=["database backup and recovery"])


@router.get("/capabilities", response_model=BackupCapabilitiesView, summary="Read configured backup and isolated-test capabilities")
def read_backup_capabilities(
    _user: Annotated[User, Depends(require_permission("database_backups", "view"))],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    return capabilities(settings)


@router.get("/recovery-log", summary="Read recent backup and recovery operation results")
def read_recovery_events(
    _user: Annotated[User, Depends(require_permission("database_backups", "view"))],
    settings: Annotated[Settings, Depends(get_settings)],
) -> list[dict]:
    return read_recovery_log(settings)


@router.get("", response_model=list[DatabaseBackupView], summary="List verified private database backup history")
def read_backups(
    _user: Annotated[User, Depends(require_permission("database_backups", "view"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> list:
    try:
        return list_backups(db, settings)
    except BackupOperationError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


@router.post("", response_model=DatabaseBackupView, status_code=status.HTTP_201_CREATED, summary="Create a full custom-format PostgreSQL backup")
def add_backup(
    current_user: Annotated[User, Depends(require_permission("database_backups", "create"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> object:
    try:
        return create_backup(db, user_id=current_user.id, kind="MANUAL", settings=settings)
    except BackupOperationError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc


@router.get("/{backup_id}/validate", response_model=BackupValidationView, summary="Validate archive checksum and restore compatibility")
def validate_backup_archive(
    backup_id: uuid.UUID,
    _user: Annotated[User, Depends(require_permission("database_backups", "create"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    return validate_backup(db, backup_id=backup_id, settings=settings)


@router.get("/{backup_id}/download", summary="Download a checksum-verified private database archive")
def download_backup(
    backup_id: uuid.UUID,
    _user: Annotated[User, Depends(require_permission("database_backups", "view"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> FileResponse:
    from app.models.governance import DatabaseBackup

    backup = db.get(DatabaseBackup, backup_id)
    if backup is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Backup record was not found.")
    try:
        path = get_backup_file(settings, backup)
    except BackupOperationError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=backup.filename,
        headers={"Cache-Control": "no-store, private", "X-Content-Type-Options": "nosniff"},
    )


@router.post("/{backup_id}/restore", summary="Restore after exact confirmation and a successful safety backup")
def restore_database(
    backup_id: uuid.UUID,
    payload: RestoreRequest,
    current_user: Annotated[User, Depends(require_permission("database_backups", "restore"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    return restore_backup(
        db,
        backup_id=backup_id,
        confirmation=payload.confirmation,
        user_id=current_user.id,
        settings=settings,
    )


@router.post("/{backup_id}/test-restore", summary="Run a confirmed recovery drill against the separate test database")
def test_restore_database(
    backup_id: uuid.UUID,
    payload: TestRestoreRequest,
    current_user: Annotated[User, Depends(require_permission("database_backups", "restore"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict:
    return test_restore_backup(
        db,
        backup_id=backup_id,
        confirmation=payload.confirmation,
        user_id=current_user.id,
        settings=settings,
    )
