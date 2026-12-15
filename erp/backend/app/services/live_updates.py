"""PostgreSQL-backed invalidation broadcasts for authenticated ERP clients."""

import asyncio
import logging
import threading

import psycopg
from fastapi import WebSocket
from sqlalchemy.engine import make_url

from app.core.config import get_settings

logger = logging.getLogger("adinath.live_updates")
CHANNEL_NAME = "adinath_erp_business_changes"


class LiveUpdateManager:
    """Maintain WebSocket clients local to this API worker."""

    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        self._connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)

    async def publish_business_change(self) -> None:
        message = {"type": "business_data_changed"}
        disconnected: list[WebSocket] = []
        for websocket in tuple(self._connections):
            try:
                await websocket.send_json(message)
            except Exception:
                disconnected.append(websocket)
        for websocket in disconnected:
            self.disconnect(websocket)


live_update_manager = LiveUpdateManager()


def _enqueue_from_listener_thread(
    loop: asyncio.AbstractEventLoop,
    queue: asyncio.Queue,
    item: tuple[str, str | None],
) -> None:
    def enqueue() -> None:
        if queue.full():
            return
        queue.put_nowait(item)

    loop.call_soon_threadsafe(enqueue)


def _listen_in_thread(
    conninfo: str,
    loop: asyncio.AbstractEventLoop,
    queue: asyncio.Queue,
    stop_event: threading.Event,
) -> None:
    try:
        with psycopg.connect(conninfo, autocommit=True) as connection:
            connection.execute(f"LISTEN {CHANNEL_NAME}")
            _enqueue_from_listener_thread(loop, queue, ("ready", None))
            while not stop_event.is_set():
                for _notification in connection.notifies(timeout=1, stop_after=1):
                    _enqueue_from_listener_thread(loop, queue, ("change", None))
                    break
    except Exception as error:
        _enqueue_from_listener_thread(loop, queue, ("error", type(error).__name__))


async def listen_for_business_changes(ready_event: asyncio.Event | None = None) -> None:
    """Listen for committed audit-log notifications and broadcast invalidations."""
    retry_seconds = 1
    while True:
        settings = get_settings()
        # LISTEN requires a session-affine connection. Prefer the configured direct
        # connection so PgBouncer transaction-pool URLs are never used for this task.
        database_url = make_url(settings.alembic_database_uri).set(drivername="postgresql")
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[tuple[str, str | None]] = asyncio.Queue(maxsize=1)
        stop_event = threading.Event()
        listener_thread = threading.Thread(
            target=_listen_in_thread,
            args=(database_url.render_as_string(hide_password=False), loop, queue, stop_event),
            name="adinath-postgres-listener",
            daemon=True,
        )
        listener_thread.start()
        try:
            while True:
                event_type, detail = await queue.get()
                if event_type == "ready":
                    logger.info("postgresql_live_updates_listening")
                    retry_seconds = 1
                    if ready_event is not None:
                        ready_event.set()
                elif event_type == "change":
                    await live_update_manager.publish_business_change()
                else:
                    logger.warning(
                        "postgresql_live_updates_disconnected",
                        extra={"retry_seconds": retry_seconds, "error_type": detail},
                    )
                    break
        except asyncio.CancelledError:
            raise
        finally:
            stop_event.set()
            await asyncio.to_thread(listener_thread.join, 2)
            if listener_thread.is_alive():
                logger.warning("postgresql_live_updates_listener_thread_did_not_stop")
        await asyncio.sleep(retry_seconds)
        retry_seconds = min(retry_seconds * 2, 30)
