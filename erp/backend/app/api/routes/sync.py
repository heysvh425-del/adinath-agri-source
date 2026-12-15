"""Authenticated live invalidation channel for clients sharing one ERP database."""

import asyncio
import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from jwt import InvalidTokenError
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import decode_access_token
from app.db.session import SessionLocal
from app.models.auth import User
from app.services.live_updates import live_update_manager

router = APIRouter(tags=["live updates"])
MAX_AUTH_MESSAGE_BYTES = 8_192


def _allowed_origin(origin: str | None) -> bool:
    if not origin:
        return False
    settings = get_settings()
    configured_origins = set(settings.CORS_ORIGINS)
    configured_origins.add("app://erp")
    return origin in configured_origins


def _validate_session(access_token: str | None, *, mark_activity: bool = False) -> bool:
    if not access_token or len(access_token) > MAX_AUTH_MESSAGE_BYTES:
        return False
    settings = get_settings()
    try:
        token_payload = decode_access_token(access_token, settings)
    except (InvalidTokenError, ValueError):
        return False

    now = datetime.now(timezone.utc)
    try:
        with SessionLocal() as db:
            user = db.scalar(select(User).where(User.id == token_payload.user_id))
            if user is None or not user.is_active:
                return False
            if user.is_locked and user.locked_until and user.locked_until > now:
                return False
            if user.last_activity_at is not None:
                inactivity_limit = timedelta(minutes=settings.INACTIVITY_TIMEOUT_MINUTES)
                if now - user.last_activity_at > inactivity_limit:
                    return False
            if mark_activity:
                user.last_activity_at = now
                db.commit()
            return True
    except Exception:
        return False


async def _receive_bounded_json(websocket: WebSocket, *, timeout: float) -> dict:
    raw_message = await asyncio.wait_for(websocket.receive_text(), timeout=timeout)
    if len(raw_message.encode("utf-8")) > MAX_AUTH_MESSAGE_BYTES:
        raise ValueError("Live update message is too large.")
    message = json.loads(raw_message)
    if not isinstance(message, dict):
        raise ValueError("Live update message must be a JSON object.")
    return message


@router.websocket("/sync/stream")
async def business_sync_stream(websocket: WebSocket) -> None:
    """Authenticate a short-lived access token and send generic data invalidations."""
    if not _allowed_origin(websocket.headers.get("origin")):
        await websocket.close(code=4403)
        return

    await websocket.accept()
    try:
        auth_message = await _receive_bounded_json(websocket, timeout=10)
        if auth_message.get("type") != "authenticate":
            await websocket.close(code=4401)
            return
        authenticated = await asyncio.to_thread(
            _validate_session,
            auth_message.get("access_token"),
            mark_activity=True,
        )
        if not authenticated:
            await websocket.close(code=4401)
            return

        await live_update_manager.connect(websocket)
        await websocket.send_json({"type": "connected"})
        while True:
            message = await _receive_bounded_json(websocket, timeout=90)
            if message.get("type") != "ping":
                await websocket.close(code=4400)
                return
            authenticated = await asyncio.to_thread(
                _validate_session,
                message.get("access_token"),
                mark_activity=False,
            )
            if not authenticated:
                await websocket.send_json({"type": "authentication_expired"})
                await websocket.close(code=4401)
                return
            await websocket.send_json({"type": "pong"})
    except (WebSocketDisconnect, asyncio.TimeoutError):
        pass
    except (ValueError, json.JSONDecodeError):
        await websocket.close(code=4400)
    finally:
        live_update_manager.disconnect(websocket)
