"""Read-only admin audit log search, detail, and access-control tests."""

from collections.abc import Generator
from datetime import date
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.seeds import seed_standard_permissions, seed_standard_roles
from app.db.session import get_db
from app.main import app
from app.models.auth import User, UserRole
from app.models.governance import AuditLog


@pytest.fixture()
def api_client(db_session: Session) -> Generator[TestClient, None, None]:
    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)


def _create_user(db: Session, client: TestClient, role_name: str) -> tuple[User, dict[str, str]]:
    suffix = uuid.uuid4().hex[:8]
    username = f"audit_{role_name}_{suffix}"
    password = "StrongPassword123!"
    roles = {role.name: role for role in seed_standard_roles(db)}
    seed_standard_permissions(db)
    user = User(
        username=username,
        email=f"{username}@example.test",
        password_hash=hash_password(password),
        full_name=f"Audit {role_name.title()}",
        is_active=True,
    )
    db.add(user)
    db.flush()
    db.add(UserRole(user_id=user.id, role_id=roles[role_name].id, assigned_by_user_id=user.id))
    db.commit()
    response = client.post("/api/auth/login", json={"username_or_email": username, "password": password})
    assert response.status_code == 200, response.text
    return user, {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_audit_log_search_detail_secret_redaction_and_admin_access(
    api_client: TestClient,
    db_session: Session,
) -> None:
    owner, owner_headers = _create_user(db_session, api_client, "owner")
    _, staff_headers = _create_user(db_session, api_client, "staff")
    event_id = uuid.uuid4()
    correlation_id = f"qa-{uuid.uuid4().hex[:16]}"
    db_session.add(
        AuditLog(
            user_id=owner.id,
            action="TEST_AUDIT_EVENT",
            entity_type="test_records",
            entity_id=event_id,
            before_data={"status": "draft", "password": "never-return-this"},
            after_data={"status": "posted", "access_token": "never-return-this"},
            correlation_id=correlation_id,
        )
    )
    db_session.commit()

    denied = api_client.get("/api/audit-logs", headers=staff_headers)
    assert denied.status_code == 403

    result = api_client.get(
        "/api/audit-logs",
        headers=owner_headers,
        params={"action": "TEST_AUDIT_EVENT", "actor": owner.username, "from_date": date.today().isoformat(), "to_date": date.today().isoformat()},
    )
    assert result.status_code == 200, result.text
    payload = result.json()
    assert payload["total"] == 1
    assert payload["items"][0]["entity_id"] == str(event_id)
    assert payload["items"][0]["actor_username"] == owner.username
    assert "before_data" not in payload["items"][0]

    detail = api_client.get(f"/api/audit-logs/{payload['items'][0]['id']}", headers=owner_headers)
    assert detail.status_code == 200, detail.text
    assert detail.json()["before_data"] == {"status": "draft"}
    assert detail.json()["after_data"] == {"status": "posted"}

    invalid_window = api_client.get(
        "/api/audit-logs",
        headers=owner_headers,
        params={"from_date": "2026-12-31", "to_date": "2026-12-01"},
    )
    assert invalid_window.status_code == 422

    missing = api_client.get(f"/api/audit-logs/{uuid.uuid4()}", headers=owner_headers)
    assert missing.status_code == 404
