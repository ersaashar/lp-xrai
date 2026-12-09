from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

from app.core.logger import get_logger
from app.services.middleware_client import sync_capture_transactions_batch

logger = get_logger("TransactionsSync")

SYNC_META_PREFIX = "transactions_sync"


def _meta_key(suffix: str) -> str:
    return f"{SYNC_META_PREFIX}:{suffix}"


def _get_meta(storage: Any, suffix: str) -> str | None:
    return storage.get_avsec_pic_cache_meta(_meta_key(suffix))


def _set_meta(storage: Any, suffix: str, value: str) -> None:
    storage.set_avsec_pic_cache_meta(_meta_key(suffix), value)


def _build_client_id(hub_name: str, machine_id: str) -> str:
    return f"{hub_name}:{machine_id}"


def _sync_once(
    storage: Any, config_manager: Any, batch_limit: int = 200
) -> dict[str, Any]:
    if not storage or not config_manager:
        return {"status": "skipped", "reason": "service_unavailable"}

    credentials = config_manager.get_middleware_credentials()
    if not credentials:
        reason = "middleware_not_configured"
        _set_meta(storage, "last_status", "skipped")
        _set_meta(storage, "last_error", reason)
        return {"status": "skipped", "reason": reason}
    middleware_url, middleware_key = credentials

    device_info = config_manager.get("device_info") or {}
    hub_name = (device_info.get("hub_name") or "").strip()
    machine_id = (device_info.get("machine_id") or "").strip()
    if not hub_name or not machine_id:
        reason = "device_info_incomplete"
        _set_meta(storage, "last_status", "skipped")
        _set_meta(storage, "last_error", reason)
        return {"status": "skipped", "reason": reason}

    client_id = _build_client_id(hub_name, machine_id)

    last_updated_at = _get_meta(storage, "last_updated_at")
    last_local_capture_id_raw = _get_meta(storage, "last_local_capture_id")
    last_local_capture_id = None
    if last_local_capture_id_raw and last_local_capture_id_raw.isdigit():
        last_local_capture_id = int(last_local_capture_id_raw)

    records = storage.list_captures_for_transaction_sync(
        last_created_at=last_updated_at,
        last_local_capture_id=last_local_capture_id,
        limit=batch_limit,
    )

    accepted_count = 0
    upserted_count = 0
    skipped_count = 0
    error_count = 0
    synced_any = False

    if records:
        cursor_payload = {
            "last_updated_at": last_updated_at,
            "last_local_capture_id": last_local_capture_id,
        }
        response = sync_capture_transactions_batch(
            middleware_url=middleware_url,
            middleware_key=middleware_key,
            client_id=client_id,
            hub_name=hub_name,
            machine_id=machine_id,
            records=records,
            cursor=cursor_payload,
        )
        synced_any = True
        accepted_count += int(response.get("accepted_count", 0))
        upserted_count += int(response.get("upserted_count", 0))
        skipped_count += int(response.get("skipped_count", 0))
        error_count += int(response.get("error_count", 0))

        next_cursor = (
            response.get("next_cursor") if isinstance(response, dict) else None
        )
        next_updated_at = None
        next_local_capture_id = None
        if isinstance(next_cursor, dict):
            next_updated_at = next_cursor.get("last_updated_at")
            next_local_capture_id = next_cursor.get("last_local_capture_id")

        if isinstance(next_updated_at, str) and next_updated_at.strip():
            _set_meta(storage, "last_updated_at", next_updated_at.strip())
        if next_local_capture_id is not None:
            _set_meta(storage, "last_local_capture_id", str(int(next_local_capture_id)))

        synced_ids = [
            r["local_capture_id"] for r in records if r.get("sync_status") == "synced"
        ]
        if hasattr(storage, "mark_captures_sync_status_notified") and synced_ids:
            storage.mark_captures_sync_status_notified(synced_ids)

    dirty_count = 0
    if hasattr(storage, "list_captures_with_dirty_sync_status"):
        dirty_records = storage.list_captures_with_dirty_sync_status(limit=batch_limit)
        if dirty_records:
            try:
                dirty_response = sync_capture_transactions_batch(
                    middleware_url=middleware_url,
                    middleware_key=middleware_key,
                    client_id=client_id,
                    hub_name=hub_name,
                    machine_id=machine_id,
                    records=dirty_records,
                    is_status_update=True,
                )
                dirty_ids = [r["local_capture_id"] for r in dirty_records]
                if hasattr(storage, "mark_captures_sync_status_notified"):
                    storage.mark_captures_sync_status_notified(dirty_ids)
                dirty_count = len(dirty_ids)
                synced_any = True
                accepted_count += int(dirty_response.get("accepted_count", 0))
                upserted_count += int(dirty_response.get("upserted_count", 0))
                skipped_count += int(dirty_response.get("skipped_count", 0))
                error_count += int(dirty_response.get("error_count", 0))
                logger.info(f"Dirty sync pass updated {dirty_count} captures")
            except Exception as exc:
                logger.warning(f"Dirty sync pass failed: {exc}")
                if not synced_any:
                    raise

    now_iso = datetime.now(timezone.utc).isoformat()
    if not synced_any:
        _set_meta(storage, "last_status", "idle")
        _set_meta(storage, "last_error", "")
        _set_meta(storage, "last_sync_at", now_iso)
        return {"status": "idle", "synced": 0}

    _set_meta(storage, "last_status", "success")
    _set_meta(storage, "last_error", "")
    _set_meta(storage, "last_sync_at", now_iso)
    _set_meta(storage, "last_upserted_count", str(upserted_count))
    _set_meta(storage, "last_skipped_count", str(skipped_count))
    _set_meta(storage, "last_error_count", str(error_count))

    return {
        "status": "success",
        "accepted_count": accepted_count,
        "upserted_count": upserted_count,
        "skipped_count": skipped_count,
        "error_count": error_count,
        "dirty_synced_count": dirty_count,
    }


def startup_sync_transactions(
    storage: Any, config_manager: Any, batch_limit: int = 200
) -> None:
    try:
        result = _sync_once(storage, config_manager, batch_limit=batch_limit)
        logger.info(f"Startup transaction sync: {result}")
    except Exception as exc:
        now_iso = datetime.now(timezone.utc).isoformat()
        _set_meta(storage, "last_status", "failed")
        _set_meta(storage, "last_error", str(exc))
        _set_meta(storage, "last_sync_at", now_iso)
        logger.warning(f"Startup transaction sync failed: {exc}")


async def transactions_sync_loop(
    storage: Any,
    config_manager: Any,
    interval_seconds: int = 3600,
    batch_limit: int = 200,
):
    while True:
        try:
            _sync_once(storage, config_manager, batch_limit=batch_limit)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            now_iso = datetime.now(timezone.utc).isoformat()
            _set_meta(storage, "last_status", "failed")
            _set_meta(storage, "last_error", str(exc))
            _set_meta(storage, "last_sync_at", now_iso)
            logger.warning(f"Transaction sync loop failed: {exc}")
        await asyncio.sleep(interval_seconds)


def get_transactions_sync_status(storage: Any) -> dict[str, Any]:
    if not storage:
        return {"status": "unavailable"}
    return {
        "status": storage.get_avsec_pic_cache_meta(_meta_key("last_status")),
        "last_error": storage.get_avsec_pic_cache_meta(_meta_key("last_error")),
        "last_sync_at": storage.get_avsec_pic_cache_meta(_meta_key("last_sync_at")),
        "last_updated_at": storage.get_avsec_pic_cache_meta(
            _meta_key("last_updated_at")
        ),
        "last_local_capture_id": storage.get_avsec_pic_cache_meta(
            _meta_key("last_local_capture_id")
        ),
        "last_upserted_count": storage.get_avsec_pic_cache_meta(
            _meta_key("last_upserted_count")
        ),
        "last_skipped_count": storage.get_avsec_pic_cache_meta(
            _meta_key("last_skipped_count")
        ),
        "last_error_count": storage.get_avsec_pic_cache_meta(
            _meta_key("last_error_count")
        ),
    }
