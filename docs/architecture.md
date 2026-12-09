# XRAI System Architecture

## 1. System Topology & Overview

XRAI is an offline-first desktop surveillance and threat detection application designed for airport and security baggage screening environments. The system couples edge computer vision (Ultralytics YOLOv11 Oriented Bounding Box / OBB and standard object detection via OpenVINO on Intel integrated graphics) with 1 FPS continuous snapshot archival, local SQLite transactional queues, and cloud synchronization.

The application executes as a self-contained desktop system on Windows workstations, split across three primary tiers:
1. **Electron Shell (Desktop Container)**: Manages OS-level windowing, process lifecycle, single-instance mutex, automatic updates, and native filesystem interactions.
2. **Frontend UI (Presentation Layer)**: Built with React 18, Vite, and Tailwind CSS. Renders real-time video preview streams, detection overlays on HTML5 Canvas, configuration interfaces, and storage inspection tools.
3. **Local Backend (FastAPI / Uvicorn Engine)**: Python 3.11 runtime compiled into a native binary via PyInstaller/Nuitka. Hosts the camera ingestion loop, OpenVINO AI inference pipeline, SQLite metadata database, background snapshot archiver, and cloud sync services.

```
+---------------------------------------------------------------------------------------+
|                                    Workstation Host                                   |
|                                                                                       |
|  +---------------------------------------------------------------------------------+  |
|  |                          Electron Shell (Node.js Main)                          |  |
|  |  - Spawns backend (run_server.exe)         - Single instance mutex              |  |
|  |  - Auto-updater (electron-updater)         - Window & tray lifecycle            |  |
|  |  - Graceful shutdown (/api/shutdown)       - IPC handlers (reveal-file, etc.)   |  |
|  +---------------------------------------------------------------------------------+  |
|         |                                                           |                 |
|         | Native IPC Bridge (preload.mjs)                           | Subprocess      |
|         v                                                           v                 |
|  +----------------------------------+            +----------------------------------+  |
|  |       React 18 Frontend UI       |            |    FastAPI Local Backend Engine  |  |
|  |      (Vite / Tailwind CSS)       |            |       (Python 3.11 / Uvicorn)    |  |
|  |                                  |            |                                  |  |
|  | - LivePredict / Canvas Overlay   |  HTTP REST | - REST Endpoints (:18000)        |  |
|  | - Storage & Snapshot Explorer    |<---------->| - WebSocket /ws/inference        |  |
|  | - Settings & Diagnostics         |  WebSocket | - MJPEG Stream /video_feed       |  |
|  | - Zustand State Management       |            | - OpenVINO YOLOv11 OBB Engine    |  |
|  +----------------------------------+            +----------------------------------+  |
|                                                            |              |           |
|                                                            | cv2.VideoCap | OpenVINO  |
|                                                            v              v           |
|                                                     +-----------+   +---------------+ |
|                                                     |  X-ray    |   | Intel UHD 770 | |
|                                                     |  Camera   |   | Integrated GPU| |
|                                                     +-----------+   +---------------+ |
|                                                            |                          |
|                                                            v                          |
|                                                     +-------------------------------+ |
|                                                     | Local Storage & SQLite DB     | |
|                                                     | - captures/  - snapshots/     | |
|                                                     | - xrai.db    - baggage/       | |
|                                                     +-------------------------------+ |
+------------------------------------------------------------|--------------------------+
                                                             | HTTPS / S3
                                                             v
                                              +-------------------------------+
                                              |       Remote Cloud Stack      |
                                              | - Cloud Middleware API        |
                                              | - S3-Compatible Object Store  |
                                              +-------------------------------+
```

---

## 2. Process & Component Breakdown

### 2.1 Electron Desktop Shell (`frontend/electron/main.ts`)
The desktop shell runs in Node.js and orchestrates workstation integration:
- **Process Lifecycle Management**: In production builds (`app.isPackaged`), Electron resolves `backend/run_server.exe` from `process.resourcesPath`, executes cleanup for zombie instances via Windows `taskkill /F /IM run_server.exe /T`, and spawns the compiled server with inherited environment variables.
- **Graceful Shutdown**: On application close, Electron dispatches an HTTP `POST` request to `http://127.0.0.1:18000/api/shutdown` with a 5-second timeout, ensuring SQLite transactions commit, OpenVINO sessions release, and camera hardware closes cleanly before issuing `SIGKILL`.
- **Single Instance Mutex**: Utilizes `app.requestSingleInstanceLock()`. Secondary instances focus the primary window and exit immediately.
- **Auto-Updater**: Integrates `electron-updater` to poll GitHub/update servers in the background, downloading and staging differential updates.
- **IPC Handlers**: Exposes secure APIs across context isolation (`frontend/electron/preload.mjs`), including `reveal-file` (locates captures across multi-tiered directory structures and opens Windows Explorer) and `get-app-version`.

### 2.2 React 18 Frontend (`frontend/src/`)
Built with React 18 and bundled via Vite:
- **LivePredict Canvas Engine (`useDetectionCanvas.ts`)**: Consumes inference telemetry via WebSocket, rendering oriented bounding boxes (OBB), polygon labels, confidence scores, and conveyor belt boundary lines on an HTML5 `<canvas>` positioned synchronously over the video stream.
- **Stream Renderer (`FloatingControls.tsx`, `LivePredictHeader.tsx`)**: Ingests the MJPEG stream from `http://127.0.0.1:18000/video_feed` using native `<img>` decoding, avoiding heavy WebAssembly or WebCodec CPU overhead.
- **State Store (`useAppStore.ts`)**: Zustand store tracking system status, active operator PIC (Person In Charge) sessions, live notifications, and real-time inference latency metrics.
- **Explorer & Annotator**: Local document review interface reading partitioned disk folders via backend REST endpoints (`/api/storage/*`).

### 2.3 Local FastAPI Backend Engine (`backend/run_server.py`, `backend/app/main.py`)
Runs on `127.0.0.1:18000` via Uvicorn with a single worker on the standard `asyncio` event loop:
- **Runtime Launcher (`run_server.py`)**: Configures critical low-level environment variables (`KMP_BLOCKTIME=0`, `OMP_WAIT_POLICY=PASSIVE`, `OMP_NUM_THREADS=2`, `MKL_NUM_THREADS=2`, `OPENVINO_CPU_THREADS_NUM=2`), calls `multiprocessing.freeze_support()`, clamps `torch` and `cv2` thread allocations, and launches Uvicorn.
- **FastAPI Lifespan (`app/main.py`)**: Bootstraps the `ConfigManager`, initializes `StorageManager` (running SQLite migrations), initializes `Camera`, compiles OpenVINO models for `Detector` and `BaggageDetector`, and registers background async tasks.

---

## 3. Concurrency & Threading Model

To ensure sub-second UI responsiveness, smooth video streaming, and non-blocking background synchronization, the backend distributes workloads across distinct threads, thread pools, and async event loop tasks.

```
+--------------------------------------------------------------------------------------------------------+
|                                  FastAPI Backend (run_server.exe)                                      |
|                                                                                                        |
|  +--------------------------------------------------------------------------------------------------+  |
|  |                                  AsyncIO Event Loop (Main Thread)                                |  |
|  |                                                                                                  |  |
|  |  - REST Endpoints (:18000)                        - Resource Monitor Task (every 60s)            |  |
|  |  - WebSocket Handler (/ws/inference)              - Camera Watchdog Retry (every 3s)             |  |
|  |  - Inference Loop (start_inference_loop, 5 FPS)   - Janitor Task (every 6 hours)                 |  |
|  |  - S3 Status Broadcast Dispatch                   - Transaction Sync Loop (hourly)               |  |
|  +--------------------------------------------------------------------------------------------------+  |
|           |                                            |                              |                |
|           | asyncio.to_thread()                        | threading.Lock()             | threading.Lock |
|           v                                            v                              v                |
|  +-------------------------------+           +-------------------+          +-------------------+      |
|  |  Worker Thread Pool           |           | Camera Ingestion  |          | MJPEG Preview     |      |
|  |  (asyncio default executor)   |           | Worker Thread     |          | Worker Thread     |      |
|  |                               |           | (_update)         |          | (_preview_loop)   |      |
|  | - Detector.predict (OpenVINO) |           |                   |          |                   |      |
|  | - BaggageDetector.predict     |           | - cv2.VideoCapture|          | - Lazy JPEG encode|      |
|  | - SQLite disk writes          |           | - 30 FPS read     |          | - 15 FPS cadence  |      |
|  +-------------------------------+           | - self.last_frame |          | - preview_clients |      |
|                                              +-------------------+          +-------------------+      |
|                                                        |                              |                |
|                                                        | Callback                     | HTTP Response  |
|                                                        v                              v                |
|  +-------------------------------+           +-------------------+          +-------------------+      |
|  | Cloud Uploader Thread         |           | Snapshot Archival |          | Streaming Client  |      |
|  | (_worker)                     |           | Worker Thread     |          | (FastAPI Generator|      |
|  |                               |           | (_snapshot_loop)  |          |  gen_frames)      |      |
|  | - S3 multipart PUT uploads    |           |                   |          +-------------------+      |
|  | - Middleware status notify    |           | - 1 FPS cadence   |                                     |
|  | - Realtime & batch modes      |           | - Hierarchical dir|                                     |
|  +-------------------------------+           +-------------------+                                     |
+--------------------------------------------------------------------------------------------------------+
```

### 3.1 Concurrency Breakdown Table

| Execution Unit | Context | Cadence / Trigger | Function & Responsibilities |
| :--- | :--- | :--- | :--- |
| **Main Event Loop** | AsyncIO Main Thread | Continuous | Handles HTTP REST requests, WebSocket clients, JSON serialization, auto-capture trigger evaluations, and cooperative task scheduling. |
| **Camera Ingestion** | Dedicated OS Thread (`_update`) | Native hardware FPS (~30 FPS) | Continuously reads raw frames from `cv2.VideoCapture` into `self.last_frame` under `self.lock`. Discards stale buffer lag via `CAP_PROP_BUFFERSIZE = 1`. Paced with `max(0.005, 1.0/native_fps - elapsed)`. |
| **Preview MJPEG Encoder** | Dedicated OS Thread (`_preview_loop`) | 15 FPS (throttled to 8 FPS under heavy load) | Lazily encodes raw frames to JPEG (`quality=80`) only when `preview_clients > 0`. Stores encoded bytes in `self.preview_frame` under `self.preview_lock`. |
| **Snapshot Archival** | Dedicated OS Thread (`_snapshot_loop`) | 1 FPS (1.0s interval) | Samples current raw frame from `Camera.get_raw_frame()` and invokes `StorageManager.save_snapshot()`. Encodes JPEG and writes to date/hour hierarchical disk folders. |
| **Inference Loop** | AsyncIO Background Task (`start_inference_loop`) | 5 FPS (200ms target interval) | Coordinates AI inference. Pulls frame, serializes execution via `_inference_lock`, offloads forward passes to worker thread via `asyncio.to_thread()`, tracks threats, triggers auto-captures, and broadcasts results over WebSocket. |
| **Janitor Loop** | AsyncIO Task + Executor | Every 6 hours | Queries SQLite for records with `sync_status = 'synced'` older than retention threshold (default 7 days). Unlinks media files on disk and removes corresponding database rows. |
| **Cloud Uploader** | Dedicated OS Thread (`_worker`) | Realtime (10s poll) or Batch (hourly/daily) | Polls SQLite for pending captures and snapshots. Streams files to AWS S3 / MinIO, issues HTTP notification to cloud middleware, and marks rows as `synced`. |
| **Transaction Sync** | AsyncIO Background Task (`transactions_sync_loop`) | Hourly (3600s interval) | Synchronizes historical capture metadata, suspect classifications, and operator audit records with central cloud SQL database via HTTP REST. |
| **Monitoring Service** | Dedicated OS Thread (`_worker`) | Every 30 seconds | Executes local health checks, calculates frame luminance/blackscreen metrics, reads CPU/RAM stats via `psutil`, resolves active Pritunl/OpenVPN IP, and dispatches heartbeat HTTP POST. |

---

## 4. Decoupled Video Preview vs. Inference Pipeline

A critical architectural requirement is maintaining a completely fluid live operator display regardless of heavy deep learning computation.

### 4.1 The Independence Mechanism
In naive computer vision architectures, video rendering waits for inference completion (e.g. `capture -> infer -> draw -> display`), causing the video display frame rate to collapse to the inference speed (e.g. 5–6 FPS), introducing video stutter and high display latency.

XRAI solves this with complete decoupling:
1. **Thread Separation**:
   - `Camera._update()` reads frames from the physical camera device at hardware speed (30 FPS) into an in-memory NumPy buffer protected by a fast mutex (`self.lock`).
   - `Camera._preview_loop()` runs on its own thread at 15 FPS. When a new frame sequence number is detected, it encodes a JPEG and updates `self.preview_frame`.
   - `gen_frames()` inside `app/api/streaming.py` yields these JPEG frames via HTTP Multipart (`multipart/x-mixed-replace; boundary=frame`) directly to the browser `<img>` element.
2. **Inference Offloading**:
   - `start_inference_loop()` runs at 5 FPS on the asyncio loop.
   - When a frame is retrieved via `Camera.get_raw_frame()`, the inference loop acquires `_inference_lock` and dispatches `Detector.predict()` to a worker thread via `asyncio.to_thread()`.
   - The thread pool offloads inference to the Intel UHD GPU via OpenVINO. While the GPU computes the forward pass (~120–150ms), the asyncio event loop remains non-blocked, and the `_preview_loop()` thread continues serving preview frames at 15 FPS.
3. **Dynamic Cadence Adjustment**:
   - `InferenceService` monitors moving-average inference FPS. If inference speed drops below 5 FPS, `Camera.set_preview_fps(8)` is called automatically to shed encoder CPU load; once performance recovers, it returns to 15 FPS.
4. **Client-Side Synchronization**:
   - The frontend renders the raw 15 FPS video in an `<img />` tag.
   - The WebSocket hook (`useInferenceSocket.ts`) receives detection JSON payloads at 5 FPS.
   - The HTML5 Canvas hook (`useDetectionCanvas.ts`) redraws bounding boxes and labels at screen refresh rate (60 Hz), smoothly interpolating bounding box movements between detection updates.

---

## 5. Storage Architecture & Partitioning

To support uninterrupted 24/7 continuous operation without degrading filesystem performance, media is archived in hierarchical partitions.

### 5.1 Hierarchical Path Layout
Storing tens of thousands of files in a single folder causes severe NTFS performance degradation on Windows. XRAI organizes captures and snapshots using a temporal directory tree:

```
DATA_DIR/ (Default: C:/Users/<User>/Documents/xrai/)
|-- databases/
|   `-- xrai.db                    <-- SQLite database (WAL mode)
|-- captures/                      <-- Threat and manual captures
|   `-- 2026/
|       `-- October/
|           `-- Week-4/
|               `-- 27/
|                   |-- cap_143022_123456.jpg           (Raw full frame)
|                   `-- cap_143022_123456_labeled.jpg   (Visual annotation)
|-- snapshots/                     <-- 1 FPS background security archive
|   `-- 2026/
|       `-- October/
|           `-- Week-4/
|               `-- 27/
|                   |-- 08/        <-- Partitioned by 2-digit 24h hour (00-23)
|                   |   |-- snap_080001_102030.jpg
|                   |   `-- snap_085959_998877.jpg
|                   `-- 14/
|                       `-- snap_143022_456789.jpg
`-- baggage/                       <-- Baggage detector captures
    `-- 2026/
        `-- October/
            `-- Week-4/
                `-- 27/
                    |-- bag_143022_123456.jpg
                    `-- bag_143022_123456_labeled.jpg
```

- **Hourly Partitioning**: Snapshot files (~3,600 files per hour at 1 FPS) are grouped into zero-padded hour directories (`HH`). This limits directory size to ~3,600 files per folder instead of ~86,400 files per day, ensuring rapid directory indexing in Windows Explorer.
- **SQLite Database Schema**:
  - `captures`: Stores `image_path`, `detections` (JSON), `type` (manual/auto/sanggah), `pic_name`, `sync_status`, `s3_key`, `duplicate_tag`.
  - `snapshots`: Stores `image_path`, `created_at`, `sync_status`, `s3_key`.
  - `baggage`: Stores baggage detection bounding boxes and tracking IDs.
  - `avsec_pic_cache`: Local cache of authorized security personnel names synced from cloud.

---

## 6. Network Boundaries & Data Flows

XRAI operates under strict network segmentation, maintaining total functionality during network partitions.

```
                          LOCAL MACHINE BOUNDARY (127.0.0.1)
  +--------------------------------------------------------------------------------+
  |                                                                                |
  |  +--------------------+                     +-------------------------------+  |
  |  |  React Frontend    |                     | FastAPI Backend Engine        |  |
  |  |  (Electron View)   |                     | (Port 18000)                  |  |
  |  +--------------------+                     +-------------------------------+  |
  |            |                                                |                  |
  |            | GET http://127.0.0.1:18000/video_feed          |                  |
  |            | (MJPEG Multipart Stream)                       |                  |
  |            |----------------------------------------------->|                  |
  |            |                                                |                  |
  |            | WS ws://127.0.0.1:18000/ws/inference           |                  |
  |            | (Bidirectional Detections & Commands)          |                  |
  |            |<==============================================>|                  |
  |            |                                                |                  |
  |            | REST http://127.0.0.1:18000/api/*              |                  |
  |            | (Config, Health, Storage, Shutdown)            |                  |
  |            |----------------------------------------------->|                  |
  |                                                             |                  |
  +-------------------------------------------------------------|------------------+
                                                                |
                                             REMOTE BOUNDARIES  |
                                                                |
                       +----------------------------------------+----------------------------------------+
                       |                                                                                 |
                       | HTTPS POST (JSON)                                                               | HTTPS PUT (Binary Stream)
                       | Cloud Middleware API                                                            | Cloud Object Storage (S3)
                       v                                                                                 v
        +-------------------------------+                                                 +-------------------------------+
        | Central Cloud Middleware      |                                                 | Amazon S3 / MinIO Storage     |
        |                               |                                                 |                               |
        | - /api/monitoring/heartbeat   |                                                 | Target Key:                   |
        | - /api/transactions/sync      |                                                 | xrai/{hub}/{machine_id}/...   |
        | - /api/transactions/captures/ |                                                 |                               |
        |   sync-status                 |                                                 | Captures, Baggage, Snapshots  |
        +-------------------------------+                                                 +-------------------------------+
```

### 6.1 Network Communication Protocols

1. **Local Loopback Boundary (`127.0.0.1:18000`)**:
   - Zero exposure to external LAN. Backend binds strictly to `127.0.0.1`.
   - **MJPEG Streaming**: `/video_feed` transmits JPEG frames via standard HTTP streaming.
   - **Inference WebSocket**: `/ws/inference` streams structured JSON payloads containing threat detection bounding boxes, tracking IDs, line coordinates, baggage detection data, and notifications. Clients can push manual capture triggers (`capture`, `capture_sanggah`) back across the socket.
   - **REST API**: Standard endpoints for configuration mutations (`/api/config`), system metrics (`/api/monitoring`), and snapshot queries (`/api/storage`).

2. **Cloud Middleware API Boundary**:
   - **Heartbeat & Telemetry**: Every 30 seconds, `MonitoringService` issues an HTTP POST to `cloud.api_url` containing hardware health, camera blackscreen status, process memory, system CPU utilization, and resolved Pritunl/OpenVPN IP.
   - **Transactional Synchronization**: `transactions_sync.py` uploads batched historical security inspection logs to the cloud relational database.
   - **Sync Status Callback**: When an S3 upload completes, `middleware_client.notify_sync_status_update()` immediately informs the central database that the file has been secured in object storage.

3. **Cloud S3 Object Storage Boundary**:
   - Uploads are executed asynchronously by the `Uploader` background thread using pre-signed or IAM-authenticated S3 PUT requests.
   - Storage keys follow a deterministic namespace:
     ```
     xrai/{hub_name}/{machine_id}/captures/2026/October/Week-4/27/cap_143022_123456.jpg
     xrai/{hub_name}/{machine_id}/snapshots/2026/October/Week-4/27/08/snap_080001_102030.jpg
     ```

### 6.2 Offline Resilience Model
If external Internet connectivity fails:
- Video ingestion, YOLOv11 OBB inference, live canvas rendering, and operator controls continue without interruption.
- Captures and 1 FPS snapshots continue saving to local disk and SQLite with `sync_status = 'pending'`.
- The `Uploader` thread retries failed uploads using exponential backoff.
- Once connectivity is restored, the uploader drains the pending SQLite queue, uploads media to S3, and synchronizes transaction records with cloud middleware.
