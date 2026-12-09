from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from typing import Any

import requests

from app.core.logger import get_logger
from app.core.config import build_middleware_url

logger = get_logger("DuplicateSync")


class DuplicateTagSyncService:
    def __init__(self, config_manager, storage):
        self.config = config_manager
        self.storage = storage

    def sync_last_days(self, days: int = 7) -> dict[str, Any]:
        now = self.config.get_now()
        end_date = now.date()
        start_date = end_date - timedelta(days=max(1, days) - 1)
        return self.sync_range(start_date=start_date, end_date=end_date)

    def sync_range(
        self, start_date: date, end_date: date, only_missing: bool = False
    ) -> dict[str, Any]:
        credentials = self.config.get_middleware_credentials()
        if not credentials:
            return {
                "status": "skipped",
                "reason": "middleware_not_configured",
                "updated_count": 0,
                "matched_count": 0,
            }
        middleware_url, api_key = credentials
        device_info = self.config.get("device_info") or {}
        hub_name = (device_info.get("hub_name") or "").strip()
        machine_id = (device_info.get("machine_id") or "").strip()
        if not hub_name or not machine_id:
            return {
                "status": "skipped",
                "reason": "device_info_incomplete",
                "updated_count": 0,
                "matched_count": 0,
            }

        local_captures = self.storage.list_captures_for_duplicate_sync(
            start_date=start_date, end_date=end_date, only_missing=only_missing
        )
        if not local_captures:
            return {
                "status": "ok",
                "updated_count": 0,
                "matched_count": 0,
                "local_count": 0,
                "range": {
                    "start_date": start_date.isoformat(),
                    "end_date": end_date.isoformat(),
                },
            }

        try:
            payload = self._fetch_upstream_duplicates(
                middleware_url=middleware_url,
                api_key=api_key,
                hub_name=hub_name,
                machine_id=machine_id,
                start_date=start_date,
                end_date=end_date,
            )
        except Exception as e:
            logger.warning(f"Duplicate tag sync failed fetching upstream: {e}")
            return {
                "status": "error",
                "reason": "upstream_fetch_failed",
                "error": str(e),
                "updated_count": 0,
                "matched_count": 0,
            }

        record_map = self._build_upstream_map(payload, hub_name, machine_id)
        updates: list[dict[str, Any]] = []
        matched_count = 0
        now = self.config.get_now()
        now_iso = now.isoformat()

        for capture in local_captures:
            image_path = capture.get("image_path")
            normalized_image_path = self._normalize_image_path(image_path)
            if not normalized_image_path:
                continue

            is_duplicate = record_map.get(normalized_image_path)
            if is_duplicate is None:
                continue

            duplicate_tag = self._map_duplicate_tag(is_duplicate)
            updates.append(
                {
                    "id": capture["id"],
                    "duplicate_tag": duplicate_tag,
                    "duplicate_status_raw": "t" if is_duplicate else "f",
                }
            )
            matched_count += 1

        updated_count = self.storage.bulk_update_duplicate_cache(
            updates, updated_at_iso=now_iso
        )
        return {
            "status": "ok",
            "updated_count": updated_count,
            "matched_count": matched_count,
            "local_count": len(local_captures),
            "range": {
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
            },
        }

    def _fetch_upstream_duplicates(
        self,
        middleware_url: str,
        api_key: str,
        hub_name: str,
        machine_id: str,
        start_date: date,
        end_date: date,
    ) -> Any:
        headers = {"x-api-key": api_key, "Content-Type": "application/json"}
        timeout = 10

        candidate_paths = ["/analytics/duplicates"]

        params = {
            "hub_name": hub_name,
            "machine_id": machine_id,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }
        fallback_params = {
            "hub_name": hub_name,
            "machine_id": machine_id,
            "date_from": start_date.isoformat(),
            "date_to": end_date.isoformat(),
        }

        errors = []
        for path in candidate_paths:
            if not path:
                continue
            url = build_middleware_url(middleware_url, path)
            try:
                response = requests.get(
                    url, headers=headers, params=params, timeout=timeout
                )
                if response.status_code == 404:
                    response = requests.get(
                        url, headers=headers, params=fallback_params, timeout=timeout
                    )
                if response.status_code >= 400:
                    errors.append(
                        f"{url} -> {response.status_code}: {response.text[:200]}"
                    )
                    continue
                return self._parse_upstream_response(response)
            except Exception as e:
                errors.append(f"{url} -> {e}")

        raise RuntimeError(" ; ".join(errors) if errors else "No candidate endpoint")

    def _build_upstream_map(
        self, payload: Any, hub_name: str, machine_id: str
    ) -> dict[str, bool]:
        records = self._extract_records(payload)
        mapping: dict[str, bool] = {}

        for record in records:
            is_duplicate_raw = self._get_value(record, ["is_duplicate"])
            is_duplicate = self._parse_is_duplicate(is_duplicate_raw)
            if is_duplicate is None:
                continue

            record_hub = (self._get_value(record, ["hub_name", "hub"]) or "").strip()
            record_machine = (
                self._get_value(record, ["machine_id", "xray_machine_id"]) or ""
            ).strip()
            if record_hub and record_hub != hub_name:
                continue
            if record_machine and record_machine != machine_id:
                continue

            image_path = self._normalize_image_path(record.get("image_path"))
            if not image_path:
                continue

            mapping[image_path] = is_duplicate

        return mapping

    def _extract_records(self, payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return [x for x in payload if isinstance(x, dict)]

        if isinstance(payload, str):
            return self._parse_csv_rows(payload)

        if not isinstance(payload, dict):
            return []

        for key in ["data", "results", "items", "records", "captures", "rows"]:
            value = payload.get(key)
            if isinstance(value, list):
                return [x for x in value if isinstance(x, dict)]

        return []

    def _parse_is_duplicate(self, value: Any) -> bool | None:
        if value is None:
            return None
        text = str(value).strip().lower()
        if text in {"t", "true", "1", "yes"}:
            return True
        if text in {"f", "false", "0", "no"}:
            return False
        return None

    def _map_duplicate_tag(self, is_duplicate: bool) -> str:
        return "dups" if is_duplicate else "unique"

    def _get_value(self, data: dict[str, Any], keys: list[str]) -> Any:
        for key in keys:
            if key in data:
                return data[key]
        return None

    def _parse_upstream_response(self, response: requests.Response) -> Any:
        content_type = (response.headers.get("Content-Type") or "").lower()
        if "application/json" in content_type:
            return response.json()
        if "text/csv" in content_type or "application/csv" in content_type:
            return response.text
        try:
            return response.json()
        except Exception:
            return response.text

    def _parse_csv_rows(self, text: str) -> list[dict[str, Any]]:
        if not text.strip():
            return []
        sample = text[:1024]
        delimiter = ";" if sample.count(";") >= sample.count(",") else ","
        reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
        return [dict(row) for row in reader]

    def _normalize_image_path(self, value: Any) -> str:
        if value is None:
            return ""
        text = str(value).strip()
        if not text:
            return ""
        normalized = text.replace("\\", "/").strip().lower()
        while normalized.startswith("./"):
            normalized = normalized[2:]
        normalized = normalized.lstrip("/")
        return normalized
