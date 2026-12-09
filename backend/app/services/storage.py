import json
import sqlite3
import time
from datetime import datetime, timedelta, date
from pathlib import Path
import cv2
import numpy as np

from app.core.config import (
    CAPTURES_DIR,
    SNAPSHOTS_DIR,
    DB_PATH,
    get_hierarchical_path,
)
from app.core.logger import get_logger

logger = get_logger("StorageManager")


def compute_baggage_crop_box(
    frame: np.ndarray,
    bboxes: list[list[float]],
    padding: int = 0,
) -> tuple[int, int, int, int]:
    """
    Computes a crop box around detected baggage objects using YOLO bounding boxes + padding.
    Returns (x1, y1, x2, y2) in frame pixel coordinates.
    """
    # ponytail: 2D rectangular crop ceiling. Upgrade to polygon/contour convex-hull mask if rotated conveyor belts require non-axis-aligned trimming.
    if frame is None or frame.size == 0:
        return (0, 0, 0, 0)

    h_frame, w_frame = frame.shape[:2]
    if not bboxes or w_frame <= 0 or h_frame <= 0:
        return (0, 0, w_frame, h_frame)

    valid_boxes = [b for b in bboxes if isinstance(b, (list, tuple)) and len(b) == 4]
    if not valid_boxes:
        return (0, 0, w_frame, h_frame)

    u_x1 = min(b[0] * w_frame for b in valid_boxes)
    u_y1 = min(b[1] * h_frame for b in valid_boxes)
    u_x2 = max((b[0] + b[2]) * w_frame for b in valid_boxes)
    u_y2 = max((b[1] + b[3]) * h_frame for b in valid_boxes)

    crop_x1 = max(0, int(round(u_x1)) - padding)
    crop_y1 = max(0, int(round(u_y1)) - padding)
    crop_x2 = min(w_frame, int(round(u_x2)) + padding)
    crop_y2 = min(h_frame, int(round(u_y2)) + padding)

    min_dim = 32
    if w_frame >= min_dim and (crop_x2 - crop_x1) < min_dim:
        diff = min_dim - (crop_x2 - crop_x1)
        crop_x1 = max(0, crop_x1 - diff // 2)
        crop_x2 = min(w_frame, crop_x1 + min_dim)
        if crop_x2 == w_frame:
            crop_x1 = max(0, w_frame - min_dim)

    if h_frame >= min_dim and (crop_y2 - crop_y1) < min_dim:
        diff = min_dim - (crop_y2 - crop_y1)
        crop_y1 = max(0, crop_y1 - diff // 2)
        crop_y2 = min(h_frame, crop_y1 + min_dim)
        if crop_y2 == h_frame:
            crop_y1 = max(0, h_frame - min_dim)

    return (int(crop_x1), int(crop_y1), int(crop_x2), int(crop_y2))


class StorageManager:
    def __init__(self, base_dir=None, db_path=None, config_manager=None):
        self.base_dir = Path(base_dir).resolve() if base_dir else CAPTURES_DIR
        self.db_path = Path(db_path).resolve() if db_path else DB_PATH
        self.config = config_manager

        self.base_dir.mkdir(parents=True, exist_ok=True)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

        logger.info(f"Storage using DB at: {self.db_path}")
        self._init_db()

    def _get_current_pic_name(self) -> str:
        if not self.config:
            return "Unknown"
        pic_name = self.config.get("device_info", "pic_name")
        if not isinstance(pic_name, str):
            return "Unknown"
        normalized = pic_name.strip()
        return normalized if normalized else "Unknown"

    def _init_db(self):
        """Initializes the SQLite database and creates the table if it doesn't exist."""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()

            # 1. Create Tables (if new)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS captures (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at timestamp NOT NULL,
                    image_path TEXT NOT NULL,
                    detections TEXT NOT NULL,
                    type TEXT DEFAULT 'manual',
                    sync_status TEXT DEFAULT 'pending',
                    s3_key TEXT DEFAULT NULL,
                    suspect_validity TEXT DEFAULT NULL,
                    duplicate_tag TEXT DEFAULT NULL,
                    duplicate_status_raw TEXT DEFAULT NULL,
                    duplicate_tag_updated_at TEXT DEFAULT NULL,
                    pic_name TEXT DEFAULT 'Unknown',
                    sync_status_notified INTEGER DEFAULT 0
                )
            """)

            cursor.execute("""
                CREATE TABLE IF NOT EXISTS recordings (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    filename TEXT NOT NULL,
                    path TEXT NOT NULL,
                    start_time timestamp NOT NULL,
                    end_time timestamp NOT NULL,
                    duration REAL,
                    size_bytes INTEGER,
                    sync_status TEXT DEFAULT 'pending',
                    s3_key TEXT DEFAULT NULL,
                    sync_status_notified INTEGER DEFAULT 0
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at timestamp NOT NULL,
                    image_path TEXT NOT NULL,
                    sync_status TEXT DEFAULT 'pending',
                    s3_key TEXT DEFAULT NULL,
                    sync_status_notified INTEGER DEFAULT 0
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS baggage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at timestamp NOT NULL,
                    image_path TEXT NOT NULL,
                    detections TEXT NOT NULL,
                    type TEXT DEFAULT 'auto',
                    sync_status TEXT DEFAULT 'pending',
                    s3_key TEXT DEFAULT NULL,
                    pic_name TEXT DEFAULT 'Unknown',
                    sync_status_notified INTEGER DEFAULT 0
                )
            """)
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS avsec_pic_cache (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    updated_at TEXT NOT NULL
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS avsec_pic_cache_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )

            # 2. Migrations (Add columns to existing tables)
            migrations = [
                "ALTER TABLE captures ADD COLUMN sync_status TEXT DEFAULT 'pending'",
                "ALTER TABLE captures ADD COLUMN s3_key TEXT DEFAULT NULL",
                "ALTER TABLE captures ADD COLUMN suspect_validity TEXT DEFAULT 'valid'",
                "ALTER TABLE captures ADD COLUMN duplicate_tag TEXT DEFAULT NULL",
                "ALTER TABLE captures ADD COLUMN duplicate_status_raw TEXT DEFAULT NULL",
                "ALTER TABLE captures ADD COLUMN duplicate_tag_updated_at TEXT DEFAULT NULL",
                "ALTER TABLE captures ADD COLUMN pic_name TEXT DEFAULT 'Unknown'",
                "ALTER TABLE captures ADD COLUMN sync_status_notified INTEGER DEFAULT 0",
                "ALTER TABLE recordings ADD COLUMN sync_status TEXT DEFAULT 'pending'",
                "ALTER TABLE recordings ADD COLUMN s3_key TEXT DEFAULT NULL",
                "ALTER TABLE recordings ADD COLUMN sync_status_notified INTEGER DEFAULT 0",
                "ALTER TABLE snapshots ADD COLUMN sync_status TEXT DEFAULT 'pending'",
                "ALTER TABLE snapshots ADD COLUMN s3_key TEXT DEFAULT NULL",
                "ALTER TABLE snapshots ADD COLUMN sync_status_notified INTEGER DEFAULT 0",
                "ALTER TABLE baggage ADD COLUMN sync_status TEXT DEFAULT 'pending'",
                "ALTER TABLE baggage ADD COLUMN s3_key TEXT DEFAULT NULL",
                "ALTER TABLE baggage ADD COLUMN pic_name TEXT DEFAULT 'Unknown'",
                "ALTER TABLE baggage ADD COLUMN sync_status_notified INTEGER DEFAULT 0",
            ]

            for migration in migrations:
                try:
                    cursor.execute(migration)
                except sqlite3.OperationalError:
                    pass

            cursor.execute(
                "UPDATE captures SET suspect_validity = 'valid' WHERE suspect_validity IS NULL"
            )
            cursor.execute(
                "UPDATE captures SET sync_status_notified = 0 WHERE sync_status = 'synced' AND sync_status_notified IS NULL"
            )
            conn.commit()
        logger.info("SQLite Database Initialized & Migrated")

    def replace_avsec_pic_cache(self, names: list[str]) -> int:
        now_iso = datetime.utcnow().isoformat()
        normalized = sorted(
            {name.strip() for name in names if isinstance(name, str) and name.strip()},
            key=str.lower,
        )
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM avsec_pic_cache")
            for name in normalized:
                cursor.execute(
                    "INSERT INTO avsec_pic_cache (name, is_active, updated_at) VALUES (?, 1, ?)",
                    (name, now_iso),
                )
            conn.commit()
        return len(normalized)

    def list_avsec_pic_cache(self, active_only: bool = True) -> list[str]:
        query = "SELECT name FROM avsec_pic_cache"
        if active_only:
            query += " WHERE is_active = 1"
        query += " ORDER BY name COLLATE NOCASE ASC"
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(query).fetchall()
        return [str(row["name"]).strip() for row in rows if row["name"]]

    def set_avsec_pic_cache_meta(self, key: str, value: str) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                INSERT INTO avsec_pic_cache_meta (key, value)
                VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value
                """,
                (key, value),
            )
            conn.commit()

    def get_avsec_pic_cache_meta(self, key: str) -> str | None:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT value FROM avsec_pic_cache_meta WHERE key = ?",
                (key,),
            ).fetchone()
        return str(row["value"]) if row and row["value"] is not None else None

    def list_captures_for_transaction_sync(
        self,
        *,
        last_created_at: str | None = None,
        last_local_capture_id: int | None = None,
        limit: int = 200,
    ) -> list[dict]:
        if limit <= 0:
            return []

        query = """
            SELECT
                id,
                created_at,
                image_path,
                detections,
                type,
                sync_status,
                s3_key,
                duplicate_tag,
                duplicate_status_raw,
                pic_name
            FROM captures
            WHERE type NOT LIKE '%-labeled'
        """
        args: list = []
        if last_created_at:
            if last_local_capture_id is not None:
                query += " AND (created_at > ? OR (created_at = ? AND id > ?))"
                args.extend([last_created_at, last_created_at, last_local_capture_id])
            else:
                query += " AND created_at > ?"
                args.append(last_created_at)
        query += " ORDER BY created_at ASC, id ASC LIMIT ?"
        args.append(limit)

        rows_out: list[dict] = []
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(query, args).fetchall()

        for row in rows:
            detections_raw = row["detections"]
            detections = None
            if isinstance(detections_raw, str) and detections_raw.strip():
                try:
                    detections = json.loads(detections_raw)
                except Exception:
                    detections = detections_raw

            pic_name = (
                str(row["pic_name"]).strip() if row["pic_name"] is not None else ""
            )
            rows_out.append(
                {
                    "local_capture_id": int(row["id"]),
                    "created_at": str(row["created_at"]),
                    "updated_at": str(row["created_at"]),
                    "image_path": str(row["image_path"] or ""),
                    "capture_type": str(row["type"] or ""),
                    "pic_name": pic_name if pic_name else "Unknown",
                    "detections": detections,
                    "sync_status": row["sync_status"],
                    "s3_key": row["s3_key"],
                    "duplicate_tag": row["duplicate_tag"],
                    "duplicate_status_raw": row["duplicate_status_raw"],
                }
            )
        return rows_out

    def list_captures_with_dirty_sync_status(self, *, limit: int = 200) -> list[dict]:
        if limit <= 0:
            return []

        query = """
            SELECT
                id,
                created_at,
                image_path,
                detections,
                type,
                sync_status,
                s3_key,
                duplicate_tag,
                duplicate_status_raw,
                pic_name
            FROM captures
            WHERE sync_status = 'synced'
              AND (sync_status_notified = 0 OR sync_status_notified IS NULL)
              AND type NOT LIKE '%-labeled'
            ORDER BY id ASC
            LIMIT ?
        """
        rows_out: list[dict] = []
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(query, [limit]).fetchall()

        for row in rows:
            detections_raw = row["detections"]
            detections = None
            if isinstance(detections_raw, str) and detections_raw.strip():
                try:
                    detections = json.loads(detections_raw)
                except Exception:
                    detections = detections_raw

            pic_name = (
                str(row["pic_name"]).strip() if row["pic_name"] is not None else ""
            )
            rows_out.append(
                {
                    "local_capture_id": int(row["id"]),
                    "created_at": str(row["created_at"]),
                    "updated_at": str(row["created_at"]),
                    "image_path": str(row["image_path"] or ""),
                    "capture_type": str(row["type"] or ""),
                    "pic_name": pic_name if pic_name else "Unknown",
                    "detections": detections,
                    "sync_status": row["sync_status"],
                    "s3_key": row["s3_key"],
                    "duplicate_tag": row["duplicate_tag"],
                    "duplicate_status_raw": row["duplicate_status_raw"],
                }
            )
        return rows_out

    def mark_captures_sync_status_notified(self, capture_ids: list[int]) -> int:
        if not capture_ids:
            return 0
        placeholders = ",".join("?" for _ in capture_ids)
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute(
                f"UPDATE captures SET sync_status_notified = 1 WHERE id IN ({placeholders})",
                capture_ids,
            )
            conn.commit()
            return cursor.rowcount

    def update_metadata(self, capture_ids, validity=None, detections=None):
        """
        Updates metadata (validity/detections) for a list of capture IDs.

        Baggage rows are addressed as negative IDs (-baggage_id) so they can
        share Explorer selection with capture rows without colliding.
        """
        try:
            raw_ids = [int(cid) for cid in capture_ids]
            capture_ids = [cid for cid in raw_ids if cid >= 0]
            baggage_ids = [-cid for cid in raw_ids if cid < 0]

            updates = []
            args = []

            if validity is not None:
                updates.append("suspect_validity = ?")
                args.append(validity)

            if detections is not None:
                updates.append("detections = ?")
                args.append(json.dumps(detections))

            if not updates:
                return False

            updated_any = False
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                if capture_ids:
                    query = (
                        f"UPDATE captures SET {', '.join(updates)} "
                        f"WHERE id IN ({','.join(['?'] * len(capture_ids))})"
                    )
                    cursor.execute(query, [*args, *capture_ids])
                    updated_any = True

                if baggage_ids and detections is not None:
                    query = (
                        "UPDATE baggage SET detections = ? "
                        f"WHERE id IN ({','.join(['?'] * len(baggage_ids))})"
                    )
                    cursor.execute(query, [json.dumps(detections), *baggage_ids])
                    updated_any = True

                conn.commit()

            logger.info(
                f"Updated metadata for {len(capture_ids)} captures and "
                f"{len(baggage_ids)} baggage rows"
            )
            return updated_any
        except Exception as e:
            logger.error(f"Error updating metadata: {e}")
            return False

    def save_capture(self, frame, detections, capture_type="manual"):
        """
        Saves the frame to disk and metadata to SQLite.
        capture_type: 'manual' | 'auto' | 'sanggah'
        """
        now = self.config.get_now() if self.config else datetime.now()
        created_at = now.strftime("%Y-%m-%d %H:%M:%S")
        timestamp_safe = now.strftime("%H%M%S")

        current_pic = self._get_current_pic_name()

        # Consistent Naming style: type_timestamp
        if capture_type == "auto" and detections:
            first_class = detections[0].get("class", "object")
            label = f"{first_class}" if len(detections) == 1 else "multi"
            filename_base = f"auto_{label}_{timestamp_safe}"
        else:
            filename_base = f"{capture_type}_{timestamp_safe}"

        hierarchy = get_hierarchical_path(now)

        # Save Clean Image
        rel_path = hierarchy / capture_type / f"{filename_base}.jpg"
        full_path = self.base_dir / rel_path
        full_path.parent.mkdir(parents=True, exist_ok=True)

        cv2.imwrite(str(full_path), frame)

        # Save Labeled Image
        labeled_type = f"{capture_type}-labeled"
        labeled_rel_path = hierarchy / labeled_type / f"{filename_base}.jpg"
        labeled_full_path = self.base_dir / labeled_rel_path
        labeled_full_path.parent.mkdir(parents=True, exist_ok=True)

        labeled_frame = frame.copy()
        if detections:
            h_img, w_img = labeled_frame.shape[:2]
            for det in detections:
                bbox = det.get("bbox", [])
                if len(bbox) == 4:
                    nx, ny, nw, nh = bbox
                    x, y, w, h = (
                        int(nx * w_img),
                        int(ny * h_img),
                        int(nw * w_img),
                        int(nh * h_img),
                    )
                    cv2.rectangle(labeled_frame, (x, y), (x + w, y + h), (0, 0, 255), 2)
                    label_text = (
                        f"{det.get('class', 'object')} {det.get('confidence', 0):.2f}"
                    )
                    cv2.putText(
                        labeled_frame,
                        label_text,
                        (x, y - 10),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.5,
                        (0, 0, 255),
                        2,
                    )

        cv2.imwrite(str(labeled_full_path), labeled_frame)

        # Save Metadata to SQLite
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                # Clean (UPDATE: Insert pic_name)
                cursor.execute(
                    "INSERT INTO captures (created_at, image_path, detections, type, pic_name) VALUES (?, ?, ?, ?, ?)",
                    (
                        created_at,
                        str(rel_path).replace("\\", "/"),
                        json.dumps(detections),
                        capture_type,
                        current_pic,
                    ),
                )
                # Labeled (UPDATE: Insert pic_name)
                cursor.execute(
                    "INSERT INTO captures (created_at, image_path, detections, type, pic_name) VALUES (?, ?, ?, ?, ?)",
                    (
                        created_at,
                        str(labeled_rel_path).replace("\\", "/"),
                        json.dumps(detections),
                        labeled_type,
                        current_pic,
                    ),
                )
                conn.commit()
            logger.info(f"Database Save Successful: {filename_base}")
        except Exception as e:
            logger.error(f"DATABASE SAVE FAILED: {e}")

        return filename_base

    def save_baggage_capture(self, frame, detections, capture_type="auto"):
        """
        Saves baggage frame to disk and metadata to SQLite.
        capture_type: 'auto' | 'manual'
        """
        now = self.config.get_now() if self.config else datetime.now()
        created_at = now.strftime("%Y-%m-%d %H:%M:%S")
        timestamp_safe = now.strftime("%H%M%S")
        current_pic = self._get_current_pic_name()
        filename_base = f"{capture_type}_baggage_{timestamp_safe}"

        hierarchy = get_hierarchical_path(now)

        baggage_cfg = self.config.get("baggage_detection") if self.config else {}
        if not isinstance(baggage_cfg, dict):
            baggage_cfg = {}
        trim_image = bool(baggage_cfg.get("trim_image", True))
        trim_padding = int(baggage_cfg.get("trim_padding", 0))

        saved_frame = frame
        final_detections = detections

        if trim_image and detections and frame is not None and frame.size > 0:
            h_frame, w_frame = frame.shape[:2]
            new_boxes = [
                d["bbox"]
                for d in detections
                if isinstance(d, dict)
                and d.get("is_new")
                and len(d.get("bbox", [])) == 4
            ]
            target_bboxes = (
                new_boxes
                if new_boxes
                else [
                    d["bbox"]
                    for d in detections
                    if isinstance(d, dict) and len(d.get("bbox", [])) == 4
                ]
            )
            if target_bboxes:
                c_x1, c_y1, c_x2, c_y2 = compute_baggage_crop_box(
                    frame, target_bboxes, padding=trim_padding
                )
                w_crop = c_x2 - c_x1
                h_crop = c_y2 - c_y1
                if w_crop > 0 and h_crop > 0 and (w_crop < w_frame or h_crop < h_frame):
                    saved_frame = frame[c_y1:c_y2, c_x1:c_x2].copy()
                    remapped_detections = []
                    for d in detections:
                        if not isinstance(d, dict):
                            remapped_detections.append(d)
                            continue
                        bbox = d.get("bbox")
                        if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
                            remapped_detections.append(d)
                            continue
                        orig_x = bbox[0] * w_frame
                        orig_y = bbox[1] * h_frame
                        orig_w = bbox[2] * w_frame
                        orig_h = bbox[3] * h_frame
                        inter_x1 = max(c_x1, orig_x)
                        inter_y1 = max(c_y1, orig_y)
                        inter_x2 = min(c_x2, orig_x + orig_w)
                        inter_y2 = min(c_y2, orig_y + orig_h)
                        if inter_x2 <= inter_x1 or inter_y2 <= inter_y1:
                            continue
                        new_nx = (inter_x1 - c_x1) / w_crop
                        new_ny = (inter_y1 - c_y1) / h_crop
                        new_nw = (inter_x2 - inter_x1) / w_crop
                        new_nh = (inter_y2 - inter_y1) / h_crop
                        det_copy = dict(d)
                        det_copy["bbox"] = [
                            round(new_nx, 4),
                            round(new_ny, 4),
                            round(new_nw, 4),
                            round(new_nh, 4),
                        ]
                        remapped_detections.append(det_copy)
                    final_detections = remapped_detections

        # Save Clean Image
        rel_path = hierarchy / "baggage" / f"{filename_base}.jpg"
        full_path = self.base_dir / rel_path
        full_path.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(full_path), saved_frame)

        # Save Labeled Image with cyan bounding boxes (#06b6d4 -> BGR: 212, 182, 6)
        labeled_type = f"{capture_type}-labeled"
        labeled_rel_path = hierarchy / "baggage-labeled" / f"{filename_base}.jpg"
        labeled_full_path = self.base_dir / labeled_rel_path
        labeled_full_path.parent.mkdir(parents=True, exist_ok=True)

        labeled_frame = saved_frame.copy()
        if final_detections:
            h_img, w_img = labeled_frame.shape[:2]
            for det in final_detections:
                bbox = det.get("bbox", [])
                if len(bbox) == 4:
                    nx, ny, nw, nh = bbox
                    x, y, w, h = (
                        int(nx * w_img),
                        int(ny * h_img),
                        int(nw * w_img),
                        int(nh * h_img),
                    )
                    cv2.rectangle(
                        labeled_frame, (x, y), (x + w, y + h), (212, 182, 6), 2
                    )
                    track_id = det.get("id") or det.get("track_id")
                    prefix = f"ID:{track_id} " if track_id is not None else ""
                    conf = det.get("confidence", 0)
                    label_text = f"{prefix}baggage {conf:.2f}"
                    cv2.putText(
                        labeled_frame,
                        label_text,
                        (x, max(15, y - 10)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.5,
                        (212, 182, 6),
                        2,
                    )

        cv2.imwrite(str(labeled_full_path), labeled_frame)

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO baggage (created_at, image_path, detections, type, pic_name) VALUES (?, ?, ?, ?, ?)",
                    (
                        created_at,
                        str(rel_path).replace("\\", "/"),
                        json.dumps(final_detections),
                        capture_type,
                        current_pic,
                    ),
                )
                cursor.execute(
                    "INSERT INTO baggage (created_at, image_path, detections, type, pic_name) VALUES (?, ?, ?, ?, ?)",
                    (
                        created_at,
                        str(labeled_rel_path).replace("\\", "/"),
                        json.dumps(final_detections),
                        labeled_type,
                        current_pic,
                    ),
                )
                conn.commit()
            logger.info(f"Baggage Database Save Successful: {filename_base}")
        except Exception as e:
            logger.error(f"BAGGAGE DATABASE SAVE FAILED: {e}")

        return filename_base

    def save_snapshot(self, frame):
        """Saves a 1 FPS background snapshot as JPEG."""
        now = self.config.get_now() if self.config else datetime.now()
        created_at = now.strftime("%Y-%m-%d %H:%M:%S")
        timestamp_safe = now.strftime("%H%M%S_%f")
        filename = f"snap_{timestamp_safe}.jpg"

        hierarchy = get_hierarchical_path(now)
        hour_dir = now.strftime("%H")
        rel_path = hierarchy / "snapshot" / hour_dir / filename
        full_path = self.base_dir / rel_path
        full_path.parent.mkdir(parents=True, exist_ok=True)

        quality = 80
        if self.config:
            try:
                raw_q = self.config.get("snapshot", "jpeg_quality")
                if raw_q is not None:
                    quality = max(1, min(100, int(raw_q)))
            except (ValueError, TypeError):
                quality = 80
        cv2.imwrite(str(full_path), frame, [cv2.IMWRITE_JPEG_QUALITY, quality])

        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute(
                    "INSERT INTO snapshots (created_at, image_path) VALUES (?, ?)",
                    (created_at, str(rel_path).replace("\\", "/")),
                )
                conn.commit()
        except Exception as e:
            logger.error(f"Failed to save snapshot metadata: {e}")

    def cleanup_snapshots(self, retention_days=7):
        """Deletes synced snapshots older than retention_days."""
        try:
            now_dt = self.config.get_now() if self.config else datetime.now()
            cutoff = (now_dt - timedelta(days=retention_days)).strftime(
                "%Y-%m-%d %H:%M:%S"
            )

            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT id, image_path FROM snapshots WHERE created_at < ? AND sync_status = 'synced'",
                    (cutoff,),
                )
                rows = cursor.fetchall()
                if not rows:
                    return

                deleted = 0
                for row in rows:
                    file_path = self.base_dir / row["image_path"]
                    if not file_path.exists():
                        # ponytail: legacy pre-migration snapshot path fallback
                        file_path = SNAPSHOTS_DIR / row["image_path"]
                    try:
                        if file_path.exists():
                            file_path.unlink()
                        cursor.execute(
                            "DELETE FROM snapshots WHERE id = ?", (row["id"],)
                        )
                        deleted += 1
                    except Exception as e:
                        logger.error(
                            f"Error deleting snapshot {row['image_path']}: {e}"
                        )
                conn.commit()
                if deleted:
                    logger.info(f"Cleaned up {deleted} expired snapshots")
        except Exception as e:
            logger.error(f"Snapshot cleanup error: {e}")

    def cleanup_captures(self, retention_days=7):
        """Deletes synced captures older than retention_days."""
        try:
            now_dt = self.config.get_now() if self.config else datetime.now()
            cutoff = (now_dt - timedelta(days=retention_days)).strftime(
                "%Y-%m-%d %H:%M:%S"
            )

            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT id, image_path FROM captures WHERE created_at < ? AND sync_status = 'synced'",
                    (cutoff,),
                )
                rows = cursor.fetchall()
                if not rows:
                    return

                deleted = 0
                for row in rows:
                    file_path = CAPTURES_DIR / row["image_path"]
                    try:
                        if file_path.exists():
                            file_path.unlink()
                        cursor.execute(
                            "DELETE FROM captures WHERE id = ?", (row["id"],)
                        )
                        deleted += 1
                    except Exception as e:
                        logger.error(f"Error deleting capture {row['image_path']}: {e}")
                conn.commit()
                if deleted:
                    logger.info(f"Cleaned up {deleted} expired captures")
        except Exception as e:
            logger.error(f"Capture cleanup error: {e}")

    def cleanup_baggage(self, retention_days=7):
        """Deletes baggage captures older than retention_days."""
        try:
            now_dt = self.config.get_now() if self.config else datetime.now()
            cutoff = (now_dt - timedelta(days=retention_days)).strftime(
                "%Y-%m-%d %H:%M:%S"
            )
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT id, image_path FROM baggage WHERE created_at < ? AND sync_status = 'synced'",
                    (cutoff,),
                )
                rows = cursor.fetchall()
                if not rows:
                    return
                deleted = 0
                for row in rows:
                    file_path = self.base_dir / row["image_path"]
                    try:
                        if file_path.exists():
                            file_path.unlink()
                        cursor.execute("DELETE FROM baggage WHERE id = ?", (row["id"],))
                        deleted += 1
                    except Exception as e:
                        logger.error(
                            f"Error deleting baggage capture {row['image_path']}: {e}"
                        )
                conn.commit()
                if deleted:
                    logger.info(f"Cleaned up {deleted} expired baggage captures")
        except Exception as e:
            logger.error(f"Baggage cleanup error: {e}")

    def list_captures(self):
        captures = []
        try:
            query_started_at = time.perf_counter()
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT id, created_at as timestamp, image_path, detections, type, suspect_validity, sync_status, duplicate_tag, duplicate_status_raw, duplicate_tag_updated_at, pic_name FROM captures WHERE type NOT LIKE '%-labeled' ORDER BY created_at DESC"
                )
                rows = cursor.fetchall()
                query_elapsed_ms = (time.perf_counter() - query_started_at) * 1000
                logger.info(
                    f"Queried {len(rows)} capture rows in {query_elapsed_ms:.1f}ms"
                )

                decode_started_at = time.perf_counter()
                for row in rows:
                    detections = []
                    raw_detections = row["detections"]
                    if raw_detections:
                        try:
                            detections = json.loads(raw_detections)
                            if not isinstance(detections, list):
                                detections = []
                        except Exception as exc:
                            logger.warning(
                                f"Skipping malformed detections JSON for capture id={row['id']}: {exc}"
                            )
                            detections = []

                    captures.append(
                        {
                            "id": row["id"],
                            "timestamp": row["timestamp"],
                            "image_path": row["image_path"],
                            "detections": detections,
                            "type": row["type"],
                            "suspect_validity": row["suspect_validity"],
                            "sync_status": row["sync_status"],
                            "duplicate_tag": row["duplicate_tag"],
                            "duplicate_status_raw": row["duplicate_status_raw"],
                            "duplicate_tag_updated_at": row["duplicate_tag_updated_at"],
                            "pic_name": (
                                str(row["pic_name"]).strip()
                                if row["pic_name"] is not None
                                and str(row["pic_name"]).strip()
                                else "Unknown"
                            ),
                        }
                    )
                decode_elapsed_ms = (time.perf_counter() - decode_started_at) * 1000
                logger.info(
                    f"Decoded and prepared {len(captures)} capture rows in {decode_elapsed_ms:.1f}ms"
                )
        except Exception as e:
            logger.error(f"Error querying captures: {e}")
        return captures

    def list_baggage(self):
        baggage_list = []
        try:
            query_started_at = time.perf_counter()
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT id, created_at as timestamp, image_path, detections, type, sync_status, pic_name FROM baggage WHERE type NOT LIKE '%-labeled' ORDER BY created_at DESC"
                )
                rows = cursor.fetchall()
                query_elapsed_ms = (time.perf_counter() - query_started_at) * 1000
                logger.info(
                    f"Queried {len(rows)} baggage rows in {query_elapsed_ms:.1f}ms"
                )

                for row in rows:
                    detections = []
                    raw_detections = row["detections"]
                    if raw_detections:
                        try:
                            detections = json.loads(raw_detections)
                            if not isinstance(detections, list):
                                detections = []
                        except Exception as exc:
                            logger.warning(
                                f"Skipping malformed detections JSON for baggage id={row['id']}: {exc}"
                            )
                            detections = []

                    baggage_list.append(
                        {
                            "id": row["id"],
                            "timestamp": row["timestamp"],
                            "image_path": row["image_path"],
                            "detections": detections,
                            "type": row["type"],
                            "sync_status": row["sync_status"],
                            "pic_name": (
                                str(row["pic_name"]).strip()
                                if row["pic_name"] is not None
                                and str(row["pic_name"]).strip()
                                else "Unknown"
                            ),
                        }
                    )
        except Exception as e:
            logger.error(f"Error querying baggage: {e}")
        return baggage_list

    def list_captures_for_duplicate_sync(
        self, start_date: date, end_date: date, only_missing: bool = False
    ) -> list[dict]:
        """Returns capture records used for duplicate tag sync."""
        captures = []
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                query = """
                    SELECT
                        id,
                        created_at,
                        image_path,
                        duplicate_tag,
                        duplicate_status_raw,
                        duplicate_tag_updated_at
                    FROM captures
                    WHERE type NOT LIKE '%-labeled'
                    AND date(created_at) BETWEEN ? AND ?
                """
                args: list = [start_date.isoformat(), end_date.isoformat()]
                if only_missing:
                    query += " AND (duplicate_tag IS NULL OR duplicate_tag_updated_at IS NULL)"
                query += " ORDER BY created_at DESC"
                cursor.execute(query, args)
                rows = cursor.fetchall()
                for row in rows:
                    image_path = row["image_path"] or ""
                    captures.append(
                        {
                            "id": row["id"],
                            "created_at": row["created_at"],
                            "capture_date": (row["created_at"] or "")[:10],
                            "image_path": image_path,
                            "filename": Path(image_path).name.lower(),
                            "duplicate_tag": row["duplicate_tag"],
                            "duplicate_status_raw": row["duplicate_status_raw"],
                            "duplicate_tag_updated_at": row["duplicate_tag_updated_at"],
                        }
                    )
        except Exception as e:
            logger.error(f"Error querying captures for duplicate sync: {e}")
        return captures

    def get_capture_date_bounds(self) -> tuple[date | None, date | None]:
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                row = conn.execute(
                    """
                    SELECT
                        MIN(date(created_at)) AS min_date,
                        MAX(date(created_at)) AS max_date
                    FROM captures
                    WHERE type NOT LIKE '%-labeled'
                    """
                ).fetchone()
                if not row:
                    return None, None
                min_date = row["min_date"]
                max_date = row["max_date"]
                if not min_date or not max_date:
                    return None, None
                return date.fromisoformat(str(min_date)), date.fromisoformat(
                    str(max_date)
                )
        except Exception as e:
            logger.error(f"Error getting capture date bounds: {e}")
            return None, None

    def bulk_update_duplicate_cache(
        self, updates: list[dict], updated_at_iso: str | None = None
    ) -> int:
        """
        Bulk-updates duplicate cache fields.
        Supported selectors:
          - id
          - filename + capture_date (YYYY-MM-DD)
        """
        if not updates:
            return 0

        updated_count = 0
        updated_at = updated_at_iso or datetime.utcnow().isoformat()

        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()

                for update in updates:
                    duplicate_tag = update.get("duplicate_tag")
                    duplicate_status_raw = update.get("duplicate_status_raw")
                    capture_id = update.get("id")

                    if capture_id is not None:
                        cursor.execute(
                            """
                            UPDATE captures
                            SET duplicate_tag = ?, duplicate_status_raw = ?, duplicate_tag_updated_at = ?
                            WHERE id = ?
                            """,
                            (
                                duplicate_tag,
                                duplicate_status_raw,
                                updated_at,
                                capture_id,
                            ),
                        )
                        if cursor.rowcount > 0:
                            updated_count += 1
                        continue

                    filename = (update.get("filename") or "").strip().lower()
                    capture_date = (update.get("capture_date") or "").strip()
                    if not filename or not capture_date:
                        continue

                    like_pattern = f"%/{filename}"
                    cursor.execute(
                        """
                        UPDATE captures
                        SET duplicate_tag = ?, duplicate_status_raw = ?, duplicate_tag_updated_at = ?
                        WHERE type NOT LIKE '%-labeled'
                        AND date(created_at) = ?
                        AND (
                            lower(image_path) = ?
                            OR lower(image_path) LIKE ?
                        )
                        """,
                        (
                            duplicate_tag,
                            duplicate_status_raw,
                            updated_at,
                            capture_date,
                            filename,
                            like_pattern,
                        ),
                    )
                    if cursor.rowcount > 0:
                        updated_count += cursor.rowcount

                conn.commit()
        except Exception as e:
            logger.error(f"Error bulk updating duplicate cache: {e}")
            return 0

        return updated_count

    def retry_sync(self):
        """Reschedules all failed sync items to pending."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "UPDATE captures SET sync_status='pending' WHERE sync_status='failed'"
                )
                c_count = cursor.rowcount
                cursor.execute(
                    "UPDATE recordings SET sync_status='pending' WHERE sync_status='failed'"
                )
                r_count = cursor.rowcount
                cursor.execute(
                    "UPDATE snapshots SET sync_status='pending' WHERE sync_status='failed'"
                )
                s_count = cursor.rowcount
                cursor.execute(
                    "UPDATE baggage SET sync_status='pending' WHERE sync_status='failed'"
                )
                b_count = cursor.rowcount
                conn.commit()
                return True, c_count + r_count + s_count + b_count
        except Exception as e:
            logger.error(f"Error retrying sync: {e}")
            return False, str(e)

    def get_sync_stats(self):
        """Returns counts of pending and failed sync items."""
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()

                # Count pending
                cursor.execute(
                    "SELECT (SELECT COUNT(*) FROM captures WHERE sync_status='pending') + "
                    "(SELECT COUNT(*) FROM baggage WHERE sync_status='pending') + "
                    "(SELECT COUNT(*) FROM snapshots WHERE sync_status='pending') + "
                    "(SELECT COUNT(*) FROM recordings WHERE sync_status='pending') as pending"
                )
                pending = cursor.fetchone()["pending"]

                # Count failed
                cursor.execute(
                    "SELECT (SELECT COUNT(*) FROM captures WHERE sync_status='failed') + "
                    "(SELECT COUNT(*) FROM baggage WHERE sync_status='failed') + "
                    "(SELECT COUNT(*) FROM snapshots WHERE sync_status='failed') + "
                    "(SELECT COUNT(*) FROM recordings WHERE sync_status='failed') as failed"
                )
                failed = cursor.fetchone()["failed"]
                return {"pending_sync_count": pending, "failed_sync_count": failed}
        except Exception as e:
            logger.error(f"Error getting sync stats: {e}")
            return None

    def resolve_capture_path(self, rel_path: str):
        """Safely resolves a relative capture path to an absolute Path object."""
        if ".." in rel_path or rel_path.startswith("/"):
            return None

        abs_path = (self.base_dir / rel_path).resolve()
        if not str(abs_path).startswith(str(self.base_dir)):
            return None

        return abs_path if abs_path.exists() else None
