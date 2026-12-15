"""Integration checks for safe, authenticated cross-client invalidation events."""

from contextlib import ExitStack

import pytest
from sqlalchemy import text
from starlette.websockets import WebSocketDisconnect

from app.api.routes import sync as sync_route
from app.db.session import engine


def test_live_stream_rejects_invalid_access_tokens(client) -> None:
    with client.websocket_connect(
        "/api/sync/stream",
        headers={"origin": "http://127.0.0.1:5173"},
    ) as websocket:
        websocket.send_json({"type": "authenticate", "access_token": "invalid-token"})
        with pytest.raises(WebSocketDisconnect) as closed:
            websocket.receive_json()
    assert closed.value.code == 4401


def test_live_stream_receives_only_generic_committed_change_events(client, monkeypatch) -> None:
    monkeypatch.setattr(sync_route, "_validate_session", lambda *_args, **_kwargs: True)

    with ExitStack() as stack:
        clients = [
            stack.enter_context(
                client.websocket_connect(
                    "/api/sync/stream",
                    headers={"origin": "http://127.0.0.1:5173"},
                )
            )
            for _ in range(3)
        ]
        for websocket in clients:
            websocket.send_json({"type": "authenticate", "access_token": "isolated-test-token"})
            assert websocket.receive_json() == {"type": "connected"}

        # Use a temporary table and the production trigger function. The transaction
        # commits a PostgreSQL NOTIFY but creates no persistent business records.
        with engine.connect() as connection:
            connection.exec_driver_sql(
                "CREATE TEMP TABLE isolated_audit_event_test "
                "(entity_type text NOT NULL, action text NOT NULL) ON COMMIT DROP"
            )
            connection.exec_driver_sql(
                "CREATE TRIGGER isolated_audit_event_notify "
                "AFTER INSERT ON isolated_audit_event_test FOR EACH ROW "
                "EXECUTE FUNCTION notify_adinath_erp_business_change()"
            )
            connection.execute(
                text("INSERT INTO isolated_audit_event_test(entity_type, action) VALUES ('products', 'PRODUCT_CREATED')")
            )
            connection.commit()

        for websocket in clients:
            assert websocket.receive_json() == {"type": "business_data_changed"}


def test_audit_log_trigger_is_installed(db_session) -> None:
    trigger_exists = db_session.execute(
        text(
            "SELECT EXISTS ("
            "SELECT 1 FROM pg_trigger "
            "WHERE tgname = 'trg_audit_logs_business_change_notify' AND NOT tgisinternal"
            ")"
        )
    ).scalar_one()
    assert trigger_exists is True
