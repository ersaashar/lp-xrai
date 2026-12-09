from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import requests

from app.core.config import build_middleware_url
from app.core.logger import get_logger

logger = get_logger("MiddlewareClient")


def check_and_log_interception(
    response: requests.Response,
    custom_logger: Any | None = None,
) -> bool:
    """Detect if response was intercepted by captive portal or firewall HTML page."""
    # ponytail: checks text/html and doctype prefix only; add WAF signatures if header-only block seen.
    if response.status_code < 400:
        return False
    try:
        content_type = (response.headers.get("content-type") or "").lower()
        text_start = (response.text[:200] or "").strip().lower()
        if (
            "text/html" in content_type
            or text_start.startswith("<!doctype html")
            or text_start.startswith("<html")
        ):
            log = custom_logger or logger
            log.warning(
                f"[Network Interception] Proxy or firewall blocked request to {response.url} "
                f"with HTML error page (Status {response.status_code}). "
                "Check VPN / local network firewall."
            )
            return True
    except Exception:
        pass
    return False


def fetch_avsec_pics(*, middleware_url: str, middleware_key: str) -> list[str]:
    endpoint = build_middleware_url(middleware_url, "api/v1/avsec-pics")
    if not endpoint:
        return []

    headers: dict[str, str] = {}
    if middleware_key:
        headers["x-api-key"] = middleware_key

    response = requests.get(endpoint, headers=headers, timeout=10)
    check_and_log_interception(response)
    response.raise_for_status()
    payload: dict[str, Any] = response.json()

    data = payload.get("data", [])
    if not isinstance(data, list):
        return []

    names: list[str] = []
    for item in data:
        if isinstance(item, dict):
            name = item.get("name")
            is_active = item.get("is_active", True)
            if isinstance(name, str) and name.strip() and is_active:
                names.append(name.strip())
        elif isinstance(item, str) and item.strip():
            names.append(item.strip())

    names.sort(key=str.lower)
    return names


def startup_sync_avsec_pics_cache(
    *, storage: Any, middleware_url: str, middleware_key: str
) -> None:
    if not storage:
        return
    try:
        names = fetch_avsec_pics(
            middleware_url=middleware_url,
            middleware_key=middleware_key,
        )
        count = storage.replace_avsec_pic_cache(names)
        storage.set_avsec_pic_cache_meta(
            "last_synced_at", datetime.now(timezone.utc).isoformat()
        )
        storage.set_avsec_pic_cache_meta("last_sync_status", "success")
        storage.set_avsec_pic_cache_meta("last_sync_error", "")
        logger.info(f"Startup AVSEC PIC sync success: {count} records cached")
    except Exception as exc:
        storage.set_avsec_pic_cache_meta(
            "last_synced_at", datetime.now(timezone.utc).isoformat()
        )
        storage.set_avsec_pic_cache_meta("last_sync_status", "failed")
        storage.set_avsec_pic_cache_meta("last_sync_error", str(exc))
        logger.warning(f"Startup AVSEC PIC sync failed: {exc}")


def sync_capture_transactions_batch(
    *,
    middleware_url: str,
    middleware_key: str,
    client_id: str,
    hub_name: str,
    machine_id: str,
    records: list[dict[str, Any]],
    cursor: dict[str, Any] | None = None,
    is_status_update: bool = False,
) -> dict[str, Any]:
    endpoint = build_middleware_url(middleware_url, "api/transactions/captures/sync")
    if not endpoint:
        raise ValueError("middleware_url_missing")
    if not middleware_key:
        raise ValueError("middleware_api_key_missing")
    if not client_id.strip():
        raise ValueError("client_id_missing")

    payload = {
        "client_id": client_id,
        "cursor": cursor or {},
        "is_status_update": is_status_update,
        "batch": [
            {
                **row,
                "hub_name": hub_name,
                "machine_id": machine_id,
            }
            for row in records
        ],
    }
    response = requests.post(
        endpoint,
        headers={"x-api-key": middleware_key, "Content-Type": "application/json"},
        json=payload,
        timeout=20,
    )
    check_and_log_interception(response)
    response.raise_for_status()
    parsed = response.json()
    if not isinstance(parsed, dict):
        raise ValueError("invalid_sync_response")
    return parsed


def notify_sync_status_update(
    *,
    middleware_url: str,
    middleware_key: str,
    client_id: str,
    hub_name: str = "",
    machine_id: str = "",
    table: str = "captures",
    local_id: int = 0,
    sync_status: str = "synced",
    s3_key: str = "",
    updates: list[dict[str, Any]] | None = None,
) -> bool:
    """Fire-and-forget notification to middleware that a record's sync_status changed."""
    endpoint = build_middleware_url(
        middleware_url, "api/transactions/captures/sync-status"
    )
    if not endpoint or not middleware_key or not client_id.strip():
        return False
    if updates is None:
        updates = [
            {
                "local_capture_id": local_id,
                "local_id": local_id,
                "table": table,
                "sync_status": sync_status,
                "s3_key": s3_key,
            }
        ]

    payload = {
        "client_id": client_id,
        "updates": updates,
    }

    # endpoint already resolved via build_middleware_url
    try:
        response = requests.post(
            endpoint,
            headers={"x-api-key": middleware_key, "Content-Type": "application/json"},
            json=payload,
            timeout=10,
        )
        if 200 <= response.status_code < 300:
            return True
        check_and_log_interception(response)
        logger.warning(
            f"Middleware sync-status returned {response.status_code}: {response.text}"
        )
        return False
    except Exception as exc:
        logger.warning(f"Failed to notify sync status update: {exc}")
        return False
