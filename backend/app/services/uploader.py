import threading
import time
import requests
import sqlite3
from pathlib import Path
from app.core.logger import get_logger
from app.core.config import (
    DB_PATH,
    CAPTURES_DIR,
    RECORDINGS_DIR,
    SNAPSHOTS_DIR,
    build_middleware_url,
)
from app.services.middleware_client import notify_sync_status_update

logger = get_logger("Uploader")


class Uploader:
    def __init__(self, config_manager):
        self.config = config_manager
        self.running = False
        self.thread = None
        self.db_path = DB_PATH
        self.base_dirs = {
            "capture": CAPTURES_DIR,
            "baggage": CAPTURES_DIR,
            "snapshot": CAPTURES_DIR,
            "recording": RECORDINGS_DIR,
        }

        self.start()

    def start(self):
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._worker, daemon=True)
        self.thread.start()
        logger.info("Cloud Uploader Service Started")

    def stop(self):
        self.running = False
        if self.thread:
            self.thread.join()

    def _worker(self):
        batch_in_progress = False

        while self.running:
            try:
                # 0. Check Global Enable
                uploader_cfg = self.config.get("uploader")
                if not uploader_cfg or not uploader_cfg.get("enabled"):
                    time.sleep(5)
                    batch_in_progress = False
                    continue

                # 0.5 Check Scheduling (Batch Mode)
                mode = uploader_cfg.get("mode", "realtime")
                if mode == "batch" and not batch_in_progress:
                    schedule = uploader_cfg.get("batch_schedule", "hourly")
                    now = self.config.get_now()

                    should_start = False
                    if schedule == "hourly":
                        # Start at the top of every hour
                        if now.minute == 0:
                            should_start = True
                    elif schedule == "daily":
                        # Start at the specific daily_time
                        target_time = uploader_cfg.get("daily_time", "00:00")
                        try:
                            th, tm = map(int, target_time.split(":"))
                            if now.hour == th and now.minute == tm:
                                should_start = True
                        except Exception:
                            logger.error(f"Invalid daily_time: {target_time}")

                    if not should_start:
                        time.sleep(10)
                        continue
                    else:
                        logger.info(f"Starting scheduled batch upload ({schedule})")
                        batch_in_progress = True

                # 1. Check Middleware Config
                if not self.config.get_middleware_credentials():
                    time.sleep(10)
                    continue

                # 2. Process Pending Items
                # We prioritize Captures (small) over Recordings (large)
                processed = False
                if self._process_batch("captures", "capture"):
                    processed = True
                elif self._process_batch("baggage", "baggage"):
                    processed = True
                elif self._process_batch("snapshots", "snapshot"):
                    processed = True
                elif self._process_batch("recordings", "recording"):
                    processed = True
                if processed:
                    time.sleep(0.1)  # Yield to prevent hogging
                    continue
                else:
                    # Queue is empty
                    if batch_in_progress:
                        logger.info("Batch upload completed - queue empty.")
                        batch_in_progress = False
                    time.sleep(10)

            except Exception as e:
                logger.error(f"Uploader Loop Error: {e}")
                time.sleep(10)

    def _build_s3_key(self, rel_path: str, item_type: str) -> str:
        machine_id = self.config.get("device_info", "machine_id") or "unknown_machine"
        hub_name = self.config.get("device_info", "hub_name") or "unknown_hub"
        clean_rel = str(rel_path).replace("\\", "/").lstrip("/")

        if item_type == "snapshot":
            parts = clean_rel.split("/")
            if "snapshot" in parts or "snapshots" in parts:
                pass
            elif len(parts) >= 6:
                parts.insert(4, "snapshot")
                clean_rel = "/".join(parts)
            else:
                # ponytail: fallback for flat or legacy paths; add parser if older formats need re-sync
                clean_rel = f"snapshots/{clean_rel}"

        return f"xrai/{hub_name}/{machine_id}/{clean_rel}"

    def _process_batch(self, table, item_type):
        """
        Fetches one pending item and uploads it.
        Returns True if an item was processed, False otherwise.
        """
        item = None
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            # Fetch oldest pending first
            cursor.execute(f"SELECT * FROM {table} WHERE sync_status='pending' LIMIT 1")
            item = cursor.fetchone()

        if not item:
            return False

        # --- Upload Logic ---
        rel_path = (
            item["image_path"]
            if item_type in ("capture", "snapshot", "baggage")
            else item["path"]
        )
        s3_key = self._build_s3_key(rel_path, item_type)
        result = self._upload_item(dict(item), item_type, s3_key=s3_key)
        if result is None:
            # Middleware not configured: keep the item queued.
            return False
        success = result

        # --- Notify Middleware ---
        status = "synced" if success else "failed"
        notified = 0

        if success:
            try:
                credentials = self.config.get_middleware_credentials()
                device_info = self.config.get("device_info") or {}
                hub_name = (device_info.get("hub_name") or "").strip()
                machine_id = (device_info.get("machine_id") or "").strip()
                client_id = f"{hub_name}:{machine_id}"

                if credentials and hub_name and machine_id:
                    middleware_url, middleware_key = credentials
                    if notify_sync_status_update(
                        middleware_url=middleware_url,
                        middleware_key=middleware_key,
                        client_id=client_id,
                        hub_name=hub_name,
                        machine_id=machine_id,
                        table=table,
                        local_id=int(item["id"]),
                        sync_status="synced",
                        s3_key=s3_key,
                    ):
                        notified = 1
            except Exception as e:
                logger.warning(
                    f"Failed to notify middleware of sync_status update: {e}"
                )

        # --- Update DB ---
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    f"UPDATE {table} SET sync_status=?, s3_key=?, sync_status_notified=? WHERE id=?",
                    (
                        status,
                        s3_key if status == "synced" else None,
                        notified,
                        item["id"],
                    ),
                )
            except sqlite3.OperationalError:
                try:
                    cursor.execute(
                        f"UPDATE {table} SET sync_status=?, s3_key=? WHERE id=?",
                        (status, s3_key if status == "synced" else None, item["id"]),
                    )
                except sqlite3.OperationalError:
                    cursor.execute(
                        f"UPDATE {table} SET sync_status=? WHERE id=?",
                        (status, item["id"]),
                    )
            conn.commit()

        return True

    def _upload_item(self, item, item_type, s3_key=None):
        try:
            # 1. Resolve File Path
            # DB stores relative path usually, but let's handle absolute just in case
            rel_path = (
                item["image_path"]
                if item_type in ("capture", "snapshot", "baggage")
                else item["path"]
            )

            # Remove leading slashes if any to join cleanly
            # rel_path might be "2025/Jan/..." or "manual/img.jpg"
            # RECORDINGS_DIR / rel_path

            # If path is absolute (old data), assume it's valid
            if Path(rel_path).is_absolute():
                full_path = Path(rel_path)
            else:
                base = self.base_dirs[item_type]
                full_path = base / rel_path

            if (
                item_type == "snapshot"
                and not full_path.exists()
                and (SNAPSHOTS_DIR / rel_path).exists()
            ):
                # ponytail: legacy pre-migration snapshot path fallback
                full_path = SNAPSHOTS_DIR / rel_path

            if not full_path.exists():
                logger.error(f"File not found for upload: {full_path}")
                return False

            # 2. Prepare Metadata for Middleware
            credentials = self.config.get_middleware_credentials()
            if not credentials:
                logger.error("Middleware not configured for upload")
                return None
            middleware_url, api_key = credentials
            presigned_endpoint = build_middleware_url(middleware_url, "presigned-url")
            if not s3_key:
                s3_key = self._build_s3_key(rel_path, item_type)

            content_type = "video/mp4" if item_type == "recording" else "image/jpeg"
            # 3. Request Presigned URL
            # POST /presigned-url
            payload = {"key": s3_key, "content_type": content_type, "expiration": 3600}

            headers = {"x-api-key": api_key, "Content-Type": "application/json"}

            logger.info(f"Requesting upload for: {s3_key}")
            resp = requests.post(
                presigned_endpoint,
                json=payload,
                headers=headers,
                timeout=10,
            )

            if resp.status_code != 200:
                logger.error(f"Middleware Error {resp.status_code}: {resp.text}")
                return False

            data = resp.json()
            upload_url = data.get("url")

            if not upload_url:
                logger.error("No URL returned from middleware")
                return False

            # 4. Upload to S3 (PUT)
            with open(full_path, "rb") as f:
                # Streaming upload to keep memory low
                upload_resp = requests.put(
                    upload_url,
                    data=f,
                    headers={"Content-Type": content_type},
                    timeout=300,
                )

            if upload_resp.status_code == 200:
                logger.info(f"Successfully uploaded: {full_path.name}")
                return True
            else:
                logger.error(
                    f"S3 Upload Failed {upload_resp.status_code}: {upload_resp.text}"
                )
                return False

        except Exception as e:
            logger.error(f"Upload Exception: {e}")
            return False
