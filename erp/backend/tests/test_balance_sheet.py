"""Regression tests for date-based Balance Sheet calculations and ledger drill-down."""

from collections.abc import Generator
from datetime import date, timedelta
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.seeds import seed_standard_permissions, seed_standard_roles
from app.db.session import get_db
from app.main import app
from app.models.auth import User, UserRole
from app.models.governance import FiscalYear


@pytest.fixture()
def balance_sheet_client(db_session: Session) -> Generator[TestClient, None, None]:
    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


def _owner_headers(db_session: Session, client: TestClient) -> dict[str, str]:
    suffix = uuid.uuid4().hex[:8]
    username = f"test_balance_sheet_{suffix}"
    roles = {role.name: role for role in seed_standard_roles(db_session)}
    seed_standard_permissions(db_session)
    user = User(
        username=username,
        email=f"{username}@adinathagro.com",
        password_hash=hash_password("StrongPassword123!"),
        full_name="Balance Sheet Test Owner",
        is_active=True,
    )
    db_session.add(user)
    db_session.flush()
    db_session.add(UserRole(user_id=user.id, role_id=roles["owner"].id, assigned_by_user_id=user.id))
    db_session.commit()
    response = client.post(
        "/api/auth/login",
        json={"username_or_email": username, "password": "StrongPassword123!"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def _post_journal(
    client: TestClient,
    headers: dict[str, str],
    *,
    entry_date: date,
    description: str,
    lines: list[dict[str, str]],
    auto_post: bool = True,
) -> dict:
    response = client.post(
        "/api/accounting/journals",
        headers=headers,
        json={
            "entry_date": entry_date.isoformat(),
            "description": description,
            "auto_post": auto_post,
            "lines": lines,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_balance_sheet_carries_prior_profit_and_reconciles_period_loss(
    balance_sheet_client: TestClient,
    db_session: Session,
) -> None:
    client = balance_sheet_client
    headers = _owner_headers(db_session, client)
    account_response = client.get("/api/accounting/accounts", headers=headers)
    assert account_response.status_code == 200
    accounts = {item["code"]: item for item in account_response.json()}
    cash_id = accounts["1010"]["id"]
    inventory_id = accounts["1200"]["id"]
    payable_id = accounts["2100"]["id"]
    capital_id = accounts["3100"]["id"]
    revenue_id = accounts["4100"]["id"]
    expense_id = accounts["5200"]["id"]

    today = date.today()
    start_year = today.year if today.month >= 4 else today.year - 1
    fy_start = date(start_year, 4, 1)
    fy_code = f"{start_year}-{str(start_year + 1)[-2:]}"
    prior_fy_start = date(start_year - 1, 4, 1)
    db_session.add_all(
        [
            FiscalYear(
                name=f"{start_year - 1}-{str(start_year)[-2:]}",
                start_date=prior_fy_start,
                end_date=fy_start - timedelta(days=1),
            ),
            FiscalYear(
                name=fy_code,
                start_date=fy_start,
                end_date=date(start_year + 1, 3, 31),
            ),
        ]
    )
    db_session.commit()

    _post_journal(
        client,
        headers,
        entry_date=fy_start - timedelta(days=1),
        description="Verified opening balances and prior period profit",
        lines=[
            {"account_id": cash_id, "debit_amount": "1000.00"},
            {"account_id": capital_id, "credit_amount": "800.00"},
            {"account_id": revenue_id, "credit_amount": "200.00"},
        ],
    )
    _post_journal(
        client,
        headers,
        entry_date=today,
        description="Current period operating loss",
        lines=[
            {"account_id": expense_id, "debit_amount": "50.00"},
            {"account_id": cash_id, "credit_amount": "50.00"},
        ],
    )
    _post_journal(
        client,
        headers,
        entry_date=today,
        description="Current period inventory receipt",
        lines=[
            {"account_id": inventory_id, "debit_amount": "300.00"},
            {"account_id": payable_id, "credit_amount": "300.00"},
        ],
    )
    _post_journal(
        client,
        headers,
        entry_date=today,
        description="Draft is excluded from the balance sheet",
        lines=[
            {"account_id": cash_id, "debit_amount": "500.00"},
            {"account_id": capital_id, "credit_amount": "500.00"},
        ],
        auto_post=False,
    )

    report_response = client.get(
        "/api/accounting/balance-sheet",
        headers=headers,
        params={"as_of_date": today.isoformat(), "fy_code": fy_code},
    )
    assert report_response.status_code == 200, report_response.text
    report = report_response.json()
    assert report["status"] == "RECONCILED", report
    assert report["opening_assets"] == "1000.00"
    assert report["opening_liabilities"] == "0.00"
    assert report["opening_equity"] == "1000.00"
    assert report["current_period_profit"] == "-50.00"
    assert report["total_assets"] == "1250.00"
    assert report["total_liabilities"] == "300.00"
    assert report["total_equity"] == "950.00"
    assert report["closing_difference"] == "0.00"
    assert report["closing_balanced"] is True

    inventory_line = next(line for line in report["assets"] if line["code"] == "1200")
    ledger_response = client.get(
        f"/api/accounting/accounts/{inventory_line['account_id']}/ledger",
        headers=headers,
        params={"from_date": fy_start.isoformat(), "to_date": today.isoformat()},
    )
    assert ledger_response.status_code == 200, ledger_response.text
    ledger = ledger_response.json()
    assert ledger["opening_balance"] == "0.00"
    assert ledger["closing_balance"] == "300.00"
    assert ledger["total"] == 1
    assert ledger["items"][0]["running_balance"] == "300.00"

    xlsx = client.get(
        "/api/reports/balance-sheet/export/xlsx",
        headers=headers,
        params={"as_of_date": today.isoformat(), "fy_code": fy_code},
    )
    assert xlsx.status_code == 200
    assert xlsx.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert xlsx.content.startswith(b"PK")

    pdf = client.get(
        "/api/reports/balance-sheet/export/pdf",
        headers=headers,
        params={"as_of_date": today.isoformat(), "fy_code": fy_code},
    )
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF-1.4")


def test_balance_sheet_does_not_call_an_empty_ledger_reconciled(
    balance_sheet_client: TestClient,
    db_session: Session,
) -> None:
    client = balance_sheet_client
    headers = _owner_headers(db_session, client)
    db_session.add(
        FiscalYear(
            name="1900-01",
            start_date=date(1900, 4, 1),
            end_date=date(1901, 3, 31),
        )
    )
    db_session.commit()

    response = client.get(
        "/api/accounting/balance-sheet",
        headers=headers,
        params={"as_of_date": "1900-04-02", "fy_code": "1900-01"},
    )
    assert response.status_code == 200, response.text
    report = response.json()
    assert report["status"] == "INCOMPLETE"
    assert report["total_assets"] == "0.00"
    assert report["total_liabilities"] == "0.00"
    assert report["total_equity"] == "0.00"
    assert any("no posted accounting entries" in issue.lower() for issue in report["issues"])
