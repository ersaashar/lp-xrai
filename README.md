# xrai: Desktop Edge AI Surveillance & Threat Detection

`xrai` is an offline-first desktop surveillance and baggage screening application. It couples real-time edge AI threat detection (Ultralytics YOLOv11 OBB via OpenVINO on Intel integrated graphics) with a continuous 1 FPS snapshot archive, media explorer, ground-truth annotator, and scheduled cloud synchronization.

---

## 1. System Architecture

`xrai` runs as a native desktop application powered by an Electron shell that coordinates a React 18 frontend with an embedded Python FastAPI backend and OpenVINO neural inference engine.

```
┌────────────────────────────────────────────────────────────────────────┐
│                          Electron Desktop Shell                        │
│                                                                        │
│  ┌─────────────────────────────────┐   IPC Bridge                      │
│  │     React 18 Frontend (Vite)    │ ◄───────────► Window Controls     │
│  │                                 │               App Restart         │
│  │  - LivePredict (Canvas + MJPEG) │               File Reveal         │
│  │  - Explorer (Tree Browser)      │                                   │
│  │  - Annotator (React-Konva)      │                                   │
│  │  - Settings & Monitoring        │                                   │
│  └──────────────┬──────────────────┘                                   │
│                 │ HTTP REST / WebSocket                                │
│                 ▼ (127.0.0.1:18000)                                    │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │                    FastAPI Backend (Python 3.11)                 │  │
│  │                                                                  │  │
│  │  ┌────────────────────┐   ┌─────────────────┐   ┌─────────────┐  │  │
│  │  │ Camera Pipeline    │   │ Inference Engine│   │ Storage & DB│  │  │
│  │  │ - Grabber (30 FPS) │   │ - YOLOv11 OBB   │   │ - SQLite    │  │  │
│  │  │ - MJPEG (15 FPS)   │   │ - Koli Detector │   │ - Janitor   │  │  │
│  │  │ - Snapshot (1 FPS) │   │ - ByteTrack     │   │ - S3 Sync   │  │  │
│  │  └────────────────────┘   └────────┬────────┘   └─────────────┘  │  │
│  └────────────────────────────────────┼─────────────────────────────┘  │
└───────────────────────────────────────┼────────────────────────────────┘
                                        ▼
                        ┌───────────────────────────────┐
                        │ Intel OpenVINO Runtime Engine │
                        │ Intel UHD Graphics (iGPU)     │
                        └───────────────────────────────┘
```

### Core Architecture Principles
1. **Decoupled Workflows**: Camera capture (30 FPS), MJPEG preview (15 FPS), AI inference (5 FPS), and snapshot archiving (1 FPS) run in isolated worker threads. Heavy AI inference never blocks the video feed or UI compositor.
2. **Offline-First Resilience**: All media and metadata are saved locally first to SQLite and the filesystem. Background uploaders synchronize data to AWS S3 when connectivity allows.
3. **Edge Hardware Optimization**: Tuned specifically for Intel Core i3/i5 processors (Gen 12–14) with Intel UHD 730/770 integrated graphics, maintaining ~15% CPU load with passive thread management.

---

## 2. Deep-Dive Domain Documentation

For detailed architectural specifications, code flows, and implementation details, refer to the domain guides in [`docs/`](./docs/):

| Guide | Description |
| :--- | :--- |
| [**Architecture & Concurrency**](./docs/architecture.md) | Multi-threading model, async event loops, thread safety, process isolation, and decoupled streaming vs. inference pipelines. |
| [**Compute Optimization**](./docs/compute-optimization.md) | Intel OpenMP spin-wait tuning (`KMP_BLOCKTIME=0`), thread clamping, inference loop cooldown pacing, and camera cadence protection for edge CPUs. |
| [**Camera & Streaming Engine**](./docs/camera-and-streaming.md) | Hardware grabber lifecycle, triple-worker frame distribution, lazy JPEG encoding, dynamic preview throttling, and multipart MJPEG streaming. |
| [**AI Inference & Tracking**](./docs/ai-inference-and-tracking.md) | Dual-model setup (YOLOv11 OBB threat detection and Koli detection), OpenVINO `intel:gpu` runtime, ByteTrack counting lines, auto-captures, and WebSocket telemetry. |
| [**Storage, Retention & Cloud Sync**](./docs/storage-and-sync.md) | SQLite schema, hourly hierarchical snapshot disk layouts, 6-hour janitor retention service (zero-loss invariant), and S3 batch uploader. |
| [**Frontend & Electron Desktop**](./docs/frontend-and-electron.md) | React 18, HTML5 Canvas high-frequency overlay, React-Konva annotator, Indonesian localization (`Koli` terminology), and Electron IPC bridge. |

---

## 3. Technology Stack

| Component | Technologies |
| :--- | :--- |
| **Desktop Shell** | Electron 34, Node.js (v20+ / v22+) |
| **Frontend** | React 18, TypeScript (Strict), Vite 7, Tailwind CSS v3, Zustand, React-Konva, Lucide Icons |
| **Backend** | Python 3.11, FastAPI, Uvicorn, OpenCV (`opencv-python-headless`), Psutil |
| **AI Inference** | Ultralytics YOLOv11 (OBB + Detect), Intel OpenVINO 2024.6, ByteTrack |
| **Storage & Sync** | SQLite (`sqlite3`), Boto3 (AWS S3), File System |
| **Packaging** | PyInstaller (Backend Standalone), Electron Builder (Desktop Installer) |

---

## 4. Key Capabilities

### A. Live Surveillance & AI Overlay
- **Zero-Latency Video**: Raw single-slot frame buffer eliminates pipeline queue latency.
- **Dual AI Detection**: Simultaneously runs YOLOv11 OBB (for rotated threat bounding boxes) and axis-aligned baggage detection.
- **Tripwire Counting**: Configurable counting line with ByteTrack ID tracking, tracking direction, and auto-capturing when new items cross the threshold.
- **HTML5 Canvas Superimposition**: Detection envelopes and tracks are drawn directly on canvas via WebSocket coordinates, bypassing React virtual-DOM overhead.

### B. Continuous Archival Snapshots (1 FPS)
- **Hourly Partitioned Folders**: 1 frame per second saved to `snapshots/YYYY/Month/Week-N/DD/HH/` capping directory entries at ~3,600 files to maintain NTFS filesystem performance.
- **Automatic Retention (Janitor)**: Cleans media older than 7 days every 6 hours, strictly purging only files confirmed as synced to cloud storage.

### C. Media Explorer & Annotation Studio
- **Unified Media Tree**: Browse suspect captures, koli captures, and chronological snapshots in a hierarchical date navigator.
- **Bulk Operations**: Multi-select support for validating, labeling, or exporting capture sets.
- **Built-in Annotator**: React-Konva powered bounding box and polygon labeling studio for exporting model retraining datasets.

### D. Cloud Synchronization & Telemetry
- **Flexible Modes**: Real-time streaming or scheduled batch uploads (hourly or daily e.g., 00:00).
- **Timezone Awareness**: Date-based S3 folder paths computed using local timezone settings (e.g., `Asia/Jakarta`).
- **Telemetry Heartbeats**: Automated health, resource, and dark-frame checks dispatched to centralized middleware.

---

## 5. Repository Layout

```
pg_electron/
├── docs/                        # Domain-specific technical documentation
│   ├── architecture.md          # Concurrency, threading, and system topology
│   ├── compute-optimization.md  # CPU thread clamping and pacing mechanics
│   ├── camera-and-streaming.md  # Video grabber and preview encoding pipelines
│   ├── ai-inference-and-tracking.md # YOLOv11 OBB, OpenVINO, and ByteTrack
│   ├── storage-and-sync.md      # SQLite, hourly snapshot layout, and S3 sync
│   └── frontend-and-electron.md # React 18, Canvas, Annotator, and Electron
├── backend/                     # Python FastAPI backend
│   ├── app/
│   │   ├── api/                 # FastAPI routes (streaming, storage, config, etc.)
│   │   ├── core/                # Configuration manager, logging, shared state
│   │   └── services/            # Camera, detector, inference, storage, uploader
│   ├── models/                  # OpenVINO IR models (.xml / .bin)
│   ├── tests/                   # Backend pytest test suite
│   ├── run_server.py            # Backend bootstrap & thread environment setup
│   └── pyproject.toml           # Python dependencies (managed via uv)
├── frontend/                    # React + Vite + Electron desktop application
│   ├── src/
│   │   ├── pages/               # LivePredict, Explorer, Annotator, Settings
│   │   ├── components/          # Reusable UI widgets and navigation bars
│   │   ├── i18n/                # Localization dictionaries (en, id)
│   │   └── stores/              # Zustand global application state
│   ├── electron/                # Electron main process and preload script
│   └── package.json             # Node dependencies and build scripts
└── Makefile                     # Unified development shortcuts
```

---

## 6. Development & Quickstart

### Prerequisites
- **Python 3.11** with [`uv`](https://github.com/astral-sh/uv) package manager.
- **Node.js** (`^20.19.0` or `>=22.12.0`) with `npm`.
- **Intel Graphics Driver** with OpenVINO GPU runtime support.
- **Make** (optional, for automation shortcuts).

### Run a Released Archive (no git, no Node)

External installs use the source archive of a release tag, not a clone.

1. Download `lp-xrai-<version>.zip` from the release page and unzip it anywhere.
2. Put `best_int8_openvino_model<version>` and `baggage_int8_openvino_model`
   (each containing `.xml`/`.bin`) in `%USERPROFILE%\Downloads`.
3. Run `script\setup-and-run.cmd`.

`uv` is the only prerequisite. The archive ships the prebuilt web UI
(`script\web-dist.zip`) and `backend\uv.lock`; the script copies the models into
`backend\models`, creates `backend\config.json` from the example, syncs the Python
environment, and opens the app.

To install into another folder, or straight from a zip without unzipping first:
`script\setup-and-run.cmd <zip> [model-source-dir] [target-dir]`.

### Quick Start

1. **Clone the repository:**
   ```bash
   git clone https://github.com/ersaashar/lp-xrai.git
   cd xrai
   ```

2. **Start Backend (Development Mode):**
   ```bash
   cd backend
   uv sync
   uv run uvicorn app.main:app --host 127.0.0.1 --port 18000 --reload
   ```

3. **Start Frontend (Vite Dev Server):**
   ```bash
   cd frontend
   npm install
   npm run dev
   ```

### Verification & Testing

- **Run backend test suite:**
  ```bash
  cd backend && uv run --with pytest pytest -o pythonpath=. --basetemp=.pytest_temp
  ```
  *(Note: Always supply `--basetemp=.pytest_temp` on Windows environments).*

- **Run frontend linting & production build check:**
  ```bash
  cd frontend && npm run lint && npm run build:web
  ```

### Build Commands

- **Build Web Assets**: `cd frontend && npm run build:web`
- **Build Electron Desktop App**: `cd frontend && npm run build`
- **Build Backend Standalone Executable**: `make build-backend-pyi`
- **Build Full Distributable**: `make build-all`
