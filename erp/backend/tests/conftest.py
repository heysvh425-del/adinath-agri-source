"""Shared Pytest fixtures and safety guards for backend tests."""

from collections.abc import Generator
from datetime import date
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import engine
from app.main import app
from app.models.billing import ShopSettings
from app.models.governance import FiscalYear


def configure_registered_test_shop(db_session: Session) -> ShopSettings:
    """Provide a synthetic registered shop identity for invoice integration tests."""
    shop = db_session.scalar(select(ShopSettings).order_by(ShopSettings.created_at.asc()).limit(1))
    if shop is None:
        shop = ShopSettings(shop_name="Automated Test Shop")
        db_session.add(shop)
    shop.gstin = "29ABCDE1234F1Z5"
    shop.state_code = "29"
    db_session.flush()
    return shop


@pytest.fixture(scope="session", autouse=True)
def guard_against_non_local_test_environment() -> None:
    """Prevent automated tests from targeting staging/production or non-local DB hosts."""
    get_settings.cache_clear()
    settings = get_settings()
    if settings.is_production:
        raise RuntimeError("Automated tests must never run with APP_ENV='production'.")
    if not settings.is_local_database_target:
        raise RuntimeError(
            "Automated tests must only target a local PostgreSQL host, "
            f"got host={settings.database_host!r}."
        )


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    """Provide a FastAPI TestClient instance."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    """Provide an isolated PostgreSQL session wrapped in a rolled-back transaction."""
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture()
def open_current_fiscal_year(db_session: Session) -> FiscalYear:
    """Create an isolated open fiscal year covering today's posting date."""
    today = date.today()
    start_year = today.year if today.month >= 4 else today.year - 1
    fiscal_year = FiscalYear(
        name=f"QA-FY-{start_year}-{uuid.uuid4().hex[:8]}",
        start_date=date(start_year, 4, 1),
        end_date=date(start_year + 1, 3, 31),
        status="OPEN",
    )
    db_session.add(fiscal_year)
    db_session.flush()
    return fiscal_year
