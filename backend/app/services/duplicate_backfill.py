from __future__ import annotations

import asyncio
import json
from datetime import date, timedelta
from typing import Any

from app.core.logger import get_logger

logger = get_logger("DuplicateBackfill")


class DuplicateBackfillService:
    STATUS_IDLE = "idle"
    STATUS_RUNNING = "running"
    STATUS_FAILED = "failed"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"

    def __init__(self, storage, duplicate_sync):
        self.storage = storage
        self.duplicate_sync = duplicate_sync
        self._task: asyncio.Task | None = None
        self._cancel_requested = False
        self._chunk_days = 30

    def _set_meta(self, key: str, value: str) -> None:
        self.storage.set_avsec_pic_cache_meta(key, value)

    def _get_meta(self, key: str) -> str | None:
        return self.storage.get_avsec_pic_cache_meta(key)

    def _set_status(self, status: str) -> None:
        self._set_meta("duplicate_backfill_status", status)

    def _get_status(self) -> str:
        return self._get_meta("duplicate_backfill_status") or self.STATUS_IDLE

    def _set_totals(self, totals: dict[str, int]) -> None:
        self._set_meta("duplicate_backfill_totals", json.dumps(totals))

    def _get_totals(self) -> dict[str, int]:
        raw = self._get_meta("duplicate_backfill_totals")
        if not raw:
            return {
                "updated_count_total": 0,
                "matched_count_total": 0,
                "processed_chunks": 0,
            }
        try:
            payload = json.loads(raw)
            return {
                "updated_count_total": int(payload.get("updated_count_total", 0)),
                "matched_count_total": int(payload.get("matched_count_total", 0)),
                "processed_chunks": int(payload.get("processed_chunks", 0)),
            }
        except Exception:
            return {
                "updated_count_total": 0,
                "matched_count_total": 0,
                "processed_chunks": 0,
            }

    def status_payload(self) -> dict[str, Any]:
        totals = self._get_totals()
        return {
            "status": self._get_status(),
            "is_running": self._task is not None and not self._task.done(),
            "force_resync": (
                self._get_meta("duplicate_backfill_force_resync") or "false"
            )
            == "true",
            "range_start": self._get_meta("duplicate_backfill_range_start"),
            "range_end": self._get_meta("duplicate_backfill_range_end"),
            "cursor_from": self._get_meta("duplicate_backfill_cursor_from"),
            "cursor_to": self._get_meta("duplicate_backfill_cursor_to"),
            "started_at": self._get_meta("duplicate_backfill_started_at"),
            "updated_at": self._get_meta("duplicate_backfill_updated_at"),
            "last_error": self._get_meta("duplicate_backfill_last_error"),
            **totals,
        }

    async def start(self, force_resync: bool = False) -> dict[str, Any]:
        if self._task is not None and not self._task.done():
            return self.status_payload()

        min_date, max_date = self.storage.get_capture_date_bounds()
        if not min_date or not max_date:
            self._set_status(self.STATUS_COMPLETED)
            self._set_meta("duplicate_backfill_last_error", "")
            return self.status_payload()

        self._cancel_requested = False
        self._set_meta(
            "duplicate_backfill_force_resync", "true" if force_resync else "false"
        )
        self._set_meta("duplicate_backfill_range_start", min_date.isoformat())
        self._set_meta("duplicate_backfill_range_end", max_date.isoformat())
        self._set_meta("duplicate_backfill_last_error", "")
        self._set_meta("duplicate_backfill_started_at", date.today().isoformat())
        self._set_status(self.STATUS_RUNNING)
        self._set_totals(
            {
                "updated_count_total": 0,
                "matched_count_total": 0,
                "processed_chunks": 0,
            }
        )

        self._task = asyncio.create_task(
            self._run_backfill(
                min_date=min_date, max_date=max_date, force_resync=force_resync
            )
        )
        return self.status_payload()

    async def cancel(self) -> dict[str, Any]:
        self._cancel_requested = True
        return self.status_payload()

    async def _run_backfill(
        self, min_date: date, max_date: date, force_resync: bool
    ) -> None:
        current_start = min_date
        totals = self._get_totals()
        try:
            while current_start <= max_date:
                if self._cancel_requested:
                    self._set_status(self.STATUS_CANCELLED)
                    return

                current_end = min(
                    current_start + timedelta(days=self._chunk_days - 1), max_date
                )
                self._set_meta(
                    "duplicate_backfill_cursor_from", current_start.isoformat()
                )
                self._set_meta("duplicate_backfill_cursor_to", current_end.isoformat())
                self._set_meta(
                    "duplicate_backfill_updated_at", date.today().isoformat()
                )

                loop = asyncio.get_running_loop()
                result = await loop.run_in_executor(
                    None,
                    self.duplicate_sync.sync_range,
                    current_start,
                    current_end,
                    (not force_resync),
                )

                if result.get("status") == "error":
                    self._set_meta(
                        "duplicate_backfill_last_error",
                        str(
                            result.get("error") or result.get("reason") or "sync_error"
                        ),
                    )
                    self._set_status(self.STATUS_FAILED)
                    return

                totals["updated_count_total"] += int(result.get("updated_count", 0))
                totals["matched_count_total"] += int(result.get("matched_count", 0))
                totals["processed_chunks"] += 1
                self._set_totals(totals)

                current_start = current_end + timedelta(days=1)

            self._set_status(self.STATUS_COMPLETED)
        except Exception as e:
            logger.error(f"Duplicate backfill failed: {e}")
            self._set_meta("duplicate_backfill_last_error", str(e))
            self._set_status(self.STATUS_FAILED)
        finally:
            self._set_meta("duplicate_backfill_updated_at", date.today().isoformat())
            self._task = None
