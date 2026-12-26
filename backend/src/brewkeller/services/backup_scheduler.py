"""Lightweight in-process asyncio scheduler for automated BrewKeller backups."""

from __future__ import annotations

import asyncio
import logging

from brewkeller.db.session import DatabaseManager
from brewkeller.services.backup_service import (
    execute_backup,
    get_or_create_backup_config,
    is_scheduled_backup_due,
)

logger = logging.getLogger("brewkeller.backup_scheduler")


class BackupScheduler:
    """Checks every `poll_interval_sec` whether an automated backup is due."""

    def __init__(self, manager: DatabaseManager, poll_interval_sec: float = 60.0) -> None:
        self._manager = manager
        self._poll_interval_sec = poll_interval_sec
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._loop(), name="brewkeller-backup-scheduler")

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=5.0)
            except (TimeoutError, asyncio.CancelledError):
                self._task.cancel()
            self._task = None

    async def tick(self) -> bool:
        """Run one scheduler check cycle. Returns True if a scheduled backup was executed."""
        async with self._manager.session_factory() as session:
            cfg = await get_or_create_backup_config(session)
            due = is_scheduled_backup_due(cfg)
            await session.commit()
        if not due:
            return False
        run = await execute_backup(self._manager, trigger="scheduled")
        logger.info(
            "Scheduled backup finished: status=%s file=%s bytes=%d",
            run.status,
            run.filename,
            run.size_bytes,
        )
        return True

    async def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self.tick()
            except Exception:
                logger.exception("Unexpected error in backup scheduler tick")
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=self._poll_interval_sec)
            except TimeoutError:
                continue
