# Storage Architecture and Cloud Synchronization

## 1. Overview

`xrai` operates as an offline-first edge application deployed on on-premise surveillance inspection machines. It records 1 FPS background visual snapshots, captures threat frames detected by YOLOv11 OBB, logs conveyor baggage (koli) transit events, and maintains local SQLite metadata while periodically synchronizing binary assets to Amazon S3 and transactional state to a central cloud middleware service.

```
+--------------------------------------------------------------------------------------------------+
|                                    LOCAL RUNTIME (Edge Machine)                                   |
|                                                                                                  |
|   +-----------------------+     1 FPS Frame      +-------------------------------------------+   |
|   |   Camera Subsystem    | -------------------> |              StorageManager               |   |
|   |  (OpenCV / QSV Cap)   |                      |     (backend/app/services/storage.py)     |   |
|   +-----------------------+                      +-------------------------------------------+   |
|               |                                         |                             |          |
|      Threat / | Koli Triggers                           | Write Files                 | Insert   |
|               v                                         v                             v          |
|   +-----------------------+                    +------------------+         +---------------+    |
|   |   Inference Engine    |                    | On-Disk Storage  |         | SQLite DB     |    |
|   |   (Threat & Baggage)  |                    | captures/, snap/ |         | (xrai.db)     |    |
|   +-----------------------+                    +------------------+         +---------------+    |
|                                                         |                             |          |
|                                                         | Read Pending                | State    |
|                                                         v                             v          |
|   +-------------------------------------------------------------------------------------------+  |
|   |                               Cloud Uploader Service (Uploader)                           |  |
|   |                              (backend/app/services/uploader.py)                           |  |
|   +-------------------------------------------------------------------------------------------+  |
|               |                                                       |                          |
|               | 1. POST /presigned-url                                | 2. PUT Binary Stream     |
+---------------+-------------------------------------------------------+--------------------------+
                |                                                       |
                v                                                       v
+-------------------------------+                       +-------------------------------+
|       Cloud Middleware        |                       |       AWS S3 Storage          |
|  (/api/transactions/captures) |                       | (xrai/{hub}/{machine}/...)    |
+-------------------------------+                       +-------------------------------+
```

---

## 2. On-Disk Storage Layout

### 2.1 Storage Paths by Environment

The base storage root differs between frozen production binaries and local development:

| Environment | Base Path Constant (`DATA_DIR`) | SQLite Database Path (`DB_PATH`) |
| :--- | :--- | :--- |
| **Production (`IS_FROZEN`)** | `C:\Users\{User}\Documents\xrai\` (`Path.home() / "Documents" / "xrai"`) | `C:\Users\{User}\Documents\xrai\databases\xrai.db` |
| **Development** | `<repo_root>/backend/data/` | `<repo_root>/backend/data/databases/test.db` |

### 2.2 Directory Hierarchy

```
C:\Users\{User}\Documents\xrai\
|-- config.json                             # Runtime configuration file
|-- databases\
|   `-- xrai.db                             # Primary SQLite transaction store
|-- captures\                               # Suspect and manual threat captures
|   |-- YYYY\Month\Week-N\DD\
|   |   |-- auto_YYYYMMDD_HHMMSS_ffffff.jpg # Raw clean frame at trigger time
|   |   |-- auto_YYYYMMDD_HHMMSS_ffffff_labeled.jpg # Frame with bounding boxes
|   |   `-- manual_YYYYMMDD_HHMMSS_ffffff.jpg
|   `-- baggage\                            # Local baggage (koli) transit captures
|       `-- YYYY\Month\Week-N\DD\
|           |-- baggage_YYYYMMDD_HHMMSS_ffffff.jpg
|           `-- baggage_YYYYMMDD_HHMMSS_ffffff_labeled.jpg
|-- snapshots\                              # 1 FPS continuous background archive
|   `-- YYYY\Month\Week-N\DD\HH\
|       |-- snap_HHMMSS_ffffff.jpg
|       `-- ...
`-- recordings\                             # Legacy video segment captures (.mp4)
```

### 2.3 Hourly Snapshot Partitioning (`HH/`)

The background snapshot loop captures 1 frame per second continuously for compliance auditing.

#### Scaling Problem
- In a flat date directory (`YYYY/Month/Week-N/DD/`), 24 hours of operation produces:
  $$\text{Files per Day} = 1\text{ frame/sec} \times 3,600\text{ sec/hr} \times 24\text{ hr} = 86,400\text{ files}$$
- On Windows NTFS filesystems, directories with $\ge 50,000$ directory entries cause heavy MFT (Master File Table) lookups, disk seek penalties, and severe latency in `os.scandir()`, `Path.glob()`, and Electron Explorer rendering.

#### Architectural Solution
`backend/app/services/storage.py` and `backend/app/core/config.py` organize snapshots into zero-padded hourly folders:

```python
# backend/app/services/storage.py (save_snapshot)
hierarchy = get_hierarchical_path(now)   # Year/Month/Week-N/Day
hour_dir = now.strftime("%H")            # '00' to '23'
rel_path = hierarchy / hour_dir / filename
full_path = SNAPSHOTS_DIR / rel_path
```

#### Performance Impact
- Capped directory size: $1\text{ frame/sec} \times 3,600\text{ sec} = \mathbf{3,600\text{ files/directory}}$.
- 95.8% reduction in directory entry count per folder.
- Constant-time directory enumeration and immediate folder listing in Explorer views.

---

## 3. SQLite Database Schema & Migrations

All file metadata, detection bounding boxes, sync states, and cloud cursors reside in `databases/xrai.db`.

```
+------------------------------------+       +------------------------------------+
|             captures               |       |              baggage               |
+------------------------------------+       +------------------------------------+
| id (PK, AUTOINCREMENT)             |       | id (PK, AUTOINCREMENT)             |
| created_at (TIMESTAMP)             |       | created_at (TIMESTAMP)             |
| image_path (TEXT)                  |       | image_path (TEXT)                  |
| detections (TEXT, JSON)            |       | detections (TEXT, JSON)            |
| type (TEXT: auto|manual|sanggah)   |       | type (TEXT: auto)                  |
| sync_status (pending|synced|failed)|       | sync_status (pending|synced|failed)|
| s3_key (TEXT)                      |       | s3_key (TEXT)                      |
| suspect_validity (valid|invalid)   |       | pic_name (TEXT)                    |
| duplicate_tag (TEXT)               |       | sync_status_notified (INTEGER:0|1) |
| duplicate_status_raw (TEXT)        |       +------------------------------------+
| duplicate_tag_updated_at (TEXT)    |
| pic_name (TEXT)                    |       +------------------------------------+
| sync_status_notified (INTEGER:0|1) |       |             snapshots              |
+------------------------------------+       +------------------------------------+
                                             | id (PK, AUTOINCREMENT)             |
+------------------------------------+       | created_at (TIMESTAMP)             |
|       avsec_pic_cache_meta         |       | image_path (TEXT)                  |
+------------------------------------+       | sync_status (pending|synced|failed)|
| key (TEXT, PK)                     |       | s3_key (TEXT)                      |
| value (TEXT)                       |       | sync_status_notified (INTEGER:0|1) |
+------------------------------------+       +------------------------------------+
```

### 3.1 Table Definitions

1. **`captures`**: Stores threat detections (knives, guns, batteries, aerosols) with normalized bounding coordinates `[x, y, w, h]`, confidence scores, verification validity (`valid`/`invalid`), and duplicate inspection tags.
2. **`baggage`**: Stores conveyor item crossings (koli) detected at the counting virtual tripwire.
3. **`snapshots`**: Stores 1 FPS background snapshot paths with S3 synchronization tracking.
4. **`recordings`**: Legacy table for historical video captures.
5. **`avsec_pic_cache` & `avsec_pic_cache_meta`**: Stores operator roster names and persistent cursor states (such as `transactions_sync:last_updated_at`, `transactions_sync:last_local_capture_id`, and `duplicate_backfill_status`).

### 3.2 Migrations Engine
The `StorageManager._init_db()` method executes idempotent migration queries on startup (`ALTER TABLE ... ADD COLUMN ...`). If a column exists, the `sqlite3.OperationalError` is caught and ignored, allowing clean in-place schema upgrades without external migration runners.

---

## 4. Janitor Cleanup Service & Retention Policy

### 4.1 Periodic Execution Lifecycle
The janitor loop runs as an asynchronous background worker in `backend/app/main.py`:

```python
# backend/app/main.py (janitor_loop)
async def janitor_loop():
    while True:
        try:
            if state.storage and state.config_manager:
                state.storage.retry_sync()
                
                snapshot_cfg = state.config_manager.get("snapshot") or {}
                snap_retention = snapshot_cfg.get("retention_days", 7)
                loop = asyncio.get_running_loop()
                
                # Offload disk IO and DB deletions to thread pool
                await loop.run_in_executor(None, state.storage.cleanup_snapshots, snap_retention)
                await loop.run_in_executor(None, state.storage.cleanup_captures, 7)
                await loop.run_in_executor(None, state.storage.cleanup_baggage, 7)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"Janitor Error: {e}")

        # Periodic execution every 6 hours
        await asyncio.sleep(6 * 3600)
```

### 4.2 Retention Policy
- **Snapshots**: Configured by `snapshot.retention_days` in `config.json` (default: **7 days**).
- **Captures**: Standard retention of **7 days**.
- **Baggage (Koli)**: Standard retention of **7 days**.

### 4.3 Zero Data-Loss Safety Invariant

Under no circumstances may un-synced data be deleted from local disk. If an edge machine loses internet connectivity for two weeks, expired captures and snapshots must remain preserved until successfully uploaded.

The SQL cleanup query enforces this invariant at database query level:

```sql
-- Snapshots cleanup query
SELECT id, image_path 
FROM snapshots 
WHERE created_at < ? AND sync_status = 'synced'

-- Captures cleanup query
SELECT id, image_path 
FROM captures 
WHERE created_at < ? AND sync_status = 'synced'
```

Rows where `sync_status = 'pending'` or `sync_status = 'failed'` are ignored by the janitor. Only when the file has been transmitted to S3 and acknowledged by middleware is the local JPEG deleted and the row removed from SQLite.

---

## 5. Cloud Synchronization & S3 Uploader

### 5.1 Realtime vs Scheduled Batch Modes

`Uploader` runs as a persistent daemon thread (`backend/app/services/uploader.py`). It supports two operational modes configurable via `uploader.mode`:

| Mode | Configuration Keys | Trigger Mechanism | Yield / Backoff |
| :--- | :--- | :--- | :--- |
| **`realtime`** | `uploader.mode: "realtime"` | Immediate queue poll every 100ms when items are pending. | Sleeps 10s when queue is empty. |
| **`batch` (hourly)** | `uploader.batch_schedule: "hourly"` | Triggered at the top of every hour (`now.minute == 0`). Runs until queue is drained. | Sleeps 10s between checks. |
| **`batch` (daily)** | `uploader.batch_schedule: "daily"`, `uploader.daily_time: "HH:MM"` (e.g. `"00:00"`) | Triggered when local hour and minute match `daily_time`. Drains entire day queue. | Sleeps 10s between checks. |

### 5.2 Timezone-Aware Path and Schedule Resolution

Surveillance installations operate across standard regional timezones (e.g., `Asia/Jakarta`, Western Indonesia Time / WIB, UTC+7). All scheduling checks and date paths use `ConfigManager.get_now()`:

```python
# backend/app/core/config.py
def get_now(self):
    tz_name = self.get("device_info", "timezone") or "UTC"
    if ZoneInfo is not None:
        try:
            return datetime.now(ZoneInfo(tz_name))
        except Exception as e:
            logger.error(f"Invalid timezone {tz_name}, falling back to UTC: {e}")
    return datetime.now(timezone.utc)
```

This ensures batch schedules trigger at the exact local station time and folder timestamps conform to station operating hours.

### 5.3 S3 Storage Key Convention

S3 object keys partition assets by organization hub and machine ID:

$$\text{S3 Key} = \texttt{xrai/}\{\text{hub\_name}\}\texttt{/}\{\text{machine\_id}\}\texttt{/}\{\text{clean\_relative\_path}\}$$

For snapshots, an additional `snapshot` folder identifier is inserted:
- Local disk relative path: `2026/October/Week-4/27/14/snap_140522_123456.jpg`
- Resulting S3 Key: `xrai/CGK_TERMINAL3/XRAY_04/2026/October/Week-4/27/snapshot/14/snap_140522_123456.jpg`

### 5.4 Presigned URL Protocol & Direct Streaming Upload

To eliminate AWS credential storage on client machines, the edge agent requests single-use presigned S3 URLs from the cloud middleware:

```
Edge Machine (Uploader)                   Middleware API                     AWS S3
          |                                      |                              |
          | 1. POST /presigned-url               |                              |
          |    {key, content_type, exp: 3600}    |                              |
          | -----------------------------------> |                              |
          |                                      |                              |
          | 2. Returns JSON {url: "https://..."} |                              |
          | <----------------------------------- |                              |
          |                                                                     |
          | 3. PUT [Stream Binary Data directly from disk]                      |
          | ------------------------------------------------------------------> |
          |                                                                     |
          | 4. HTTP 200 OK                                                      |
          | <------------------------------------------------------------------ |
          |                                      |                              |
          | 5. POST /api/transactions/captures/sync-status                      |
          |    (Immediate Notification)          |                              |
          | -----------------------------------> |                              |
```

Binary uploads use streaming file handles (`with open(full_path, "rb") as f: requests.put(upload_url, data=f)`), keeping process RAM consumption under 50 MB regardless of file size.

---

## 6. State Synchronization & Race Condition Mitigation

### 6.1 The S3 vs Middleware Cursor Race

#### Problem
In earlier iterations, `transactions_sync.py` uploaded capture metadata batches and updated its watermark cursor (`last_local_capture_id`). Concurrently, `uploader.py` was uploading the binary image to S3. If `transactions_sync.py` advanced before S3 upload completed, the cloud DB had metadata with missing S3 keys, and the subsequent sync pass skipped those records because the cursor had already advanced past them.

#### Solution
1. **Immediate Fire-and-Forget Notification**:
   When `uploader.py` successfully uploads a file to S3, it calls `notify_sync_status_update()` immediately to patch the cloud database row:

   ```python
   # backend/app/services/middleware_client.py
   def notify_sync_status_update(
       *, middleware_url, middleware_key, client_id,
       table, local_id, sync_status, s3_key
   ) -> bool:
       endpoint = f"{base_url}/api/transactions/captures/sync-status"
       payload = {
           "client_id": client_id,
           "updates": [{
               "local_capture_id": local_id,
               "local_id": local_id,
               "table": table,
               "sync_status": sync_status,
               "s3_key": s3_key,
           }]
       }
       resp = requests.post(endpoint, json=payload, headers=headers, timeout=10)
       return 200 <= resp.status_code < 300
   ```

2. **Dirty Sync Pass**:
   If network failure prevents immediate notification, the SQLite table records `sync_status_notified = 0`. During each scheduled transaction loop (`transactions_sync_loop`), `_sync_once()` checks for dirty records:

   ```python
   # backend/app/services/transactions_sync.py
   dirty_records = storage.list_captures_with_dirty_sync_status(limit=batch_limit)
   if dirty_records:
       sync_capture_transactions_batch(
           records=dirty_records,
           is_status_update=True
       )
       storage.mark_captures_sync_status_notified(dirty_ids)
   ```

---

## 7. Duplicate Detection & Historical Backfill

### 7.1 Duplicate Tag Sync (`DuplicateTagSyncService`)
To identify recurring luggage or multi-angle scans of the same parcel, cloud middleware correlates captures across machines and tags duplicates.
- Edge method `sync_last_days(days=7)` queries local captures within the date range.
- Calls `/api/captures/duplicate-tags` on middleware.
- Updates SQLite columns: `duplicate_tag`, `duplicate_status_raw`, and `duplicate_tag_updated_at`.

### 7.2 Historical Backfill Engine (`DuplicateBackfillService`)
When a machine is reconnected or initialized with historical data:
- Runs in chunks of 30 days (`_chunk_days = 30`) backwards through historical time.
- Employs an asynchronous state machine (`idle` $\rightarrow$ `running` $\rightarrow$ `completed` / `failed` / `cancelled`).
- Supports cooperative task cancellation via `cancel()` without database locks.
- Persists progress counters (`updated_count_total`, `matched_count_total`, `processed_chunks`) into `avsec_pic_cache_meta` for UI visibility.
