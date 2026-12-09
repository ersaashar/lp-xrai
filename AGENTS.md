# AGENTS.md

## Project Overview

xrai is an offline-first desktop surveillance and threat detection application. It couples edge AI (Ultralytics YOLOv11 OBB via OpenVINO) with a 1 FPS snapshot archive.

Architecture:
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS v3, Zustand, React-Konva
- **Desktop Shell:** Electron
- **Backend:** Python 3.11, FastAPI, Uvicorn, OpenCV
- **AI Core:** Ultralytics YOLOv11 OBB running on OpenVINO (`auto`, `gpu`, `cpu`)
- **Storage:** SQLite metadata (`xrai.db`) + filesystem (`captures/`, `snapshots/`)

## Dev Environment Setup

### Backend (Python 3.11 + uv)
- Install dependencies:
  ```bash
  cd backend && uv sync
  ```
- Run FastAPI server with auto-reload:
  ```bash
  cd backend && uv run uvicorn app.main:app --host 127.0.0.1 --port 18000 --reload
  ```
- Dev shortcut via Make:
  ```bash
  make bdev
  ```

### Frontend (Node 20.19+ & Vite)
- Install dependencies:
  ```bash
  cd frontend && npm install
  ```
- Run Vite dev server:
  ```bash
  cd frontend && npm run dev
  ```
- Dev shortcut via Make:
  ```bash
  make fdev
  ```

## Build Commands

- Build web assets:
  ```bash
  cd frontend && npm run build:web
  ```
- Build desktop app (Electron package):
  ```bash
  cd frontend && npm run build
  ```
- Build backend standalone executable (PyInstaller):
  ```bash
  make build-backend-pyi
  ```
- Build full distributable:
  ```bash
  make build-all
  ```

## Testing & Verification

- **Backend tests:**
  ```bash
  cd backend && uv run --with pytest pytest -o pythonpath=. --basetemp=.pytest_temp
  ```
  *Note:* Always supply `--basetemp=.pytest_temp` on Windows environments to prevent system temp permission errors.
- **Run specific backend test:**
  ```bash
  cd backend && uv run --with pytest pytest -o pythonpath=. --basetemp=.pytest_temp tests/test_auth_config.py
  ```
- **Frontend linting:**
  ```bash
  cd frontend && npm run lint
  ```
- **Frontend type-check & production build:**
  ```bash
  cd frontend && npm run build:web
  ```
- **Pre-commit checks:**
  ```bash
  uvx pre-commit run --all-files
  ```

## Code Style & Architecture Conventions

### Backend (FastAPI / Python)
- **Formatting & Linting:** Enforced by Ruff. Double quotes, 4 spaces indent, line length 88.
- **Event loop protection:** Heavy OpenVINO inference operations must be dispatched off the main asyncio loop to prevent freezing WebSocket / MJPEG streaming.
- **Camera pipeline:** Camera capture, MJPEG preview encoding, and 1 FPS snapshot writing operate in isolated worker threads.
- **Configuration:** Always access paths and settings via `backend/app/core/config.py` `ConfigManager`. Do not hardcode filesystem paths.

### Frontend (React / TypeScript / Electron)
- **TypeScript strict mode:** No untyped globals. Electron IPC is exposed as `window.ipcRenderer` and `window.electron`, declared in `frontend/src/electron-api.d.ts`.
- **Browser compatibility:** Guard IPC access with a truthiness check on `window.ipcRenderer` (`if (window.ipcRenderer)`) so web dev mode remains operational.
- **State management:** Use Zustand stores (`frontend/src/stores/useAppStore.ts`) for global cross-component states.
- **UI styling:** Tailwind CSS utility classes; avoid inline styles except dynamic canvas calculations.
- **Canvas rendering:** High-frequency live bounding boxes rendered via HTML5 Canvas; manual annotation editing handled by React-Konva.

## Key Files Map

- `backend/app/main.py`: FastAPI application router definitions and lifespan startup/shutdown hooks.
- `backend/app/core/config.py`: Application config manager, path definitions, and schema normalizations.
- `backend/app/services/detector.py`: YOLOv11 OBB OpenVINO model loader and inference routines.
- `backend/app/services/camera.py`: Camera capture lifecycle, frame distribution, and the 1 FPS snapshot worker.
- `backend/app/services/inference.py`: Serialized async inference runner and queue orchestration.
- `backend/app/services/storage.py`: SQLite persistence layer, capture queries, and retention cleanup.
- `frontend/src/pages/LivePredict/`: Real-time MJPEG feed and live detection overlay canvas.
- `frontend/src/pages/Explorer/`: Media browsing, date-tree navigation, and bulk suspect tagging.
- `frontend/src/pages/Annotator/`: Manual polygon/bounding-box annotation tool.
- `frontend/src/pages/Settings/`: Hardware source, AI processor mode, and cloud sync configuration.

## Git Workflow

- **Branches**:
  - `main`: Production release branch. Protected. Releases and tags happen ONLY here.
  - `staging`: Integration branch for daily development.
- **Rules**:
  - NEVER commit directly to `main` or `staging`.
  - Feature / fix development:
    1. Branch off `staging`: `git checkout -b feat/your-feature staging`
    2. Open PR targeting `staging`.
    3. Merges into `staging` do NOT create tags or releases.
  - Production release:
    1. Open PR from `staging` to `main`.
    2. On PR merge to `main`, GitHub Actions automatically bumps `frontend/package.json` + `frontend/package-lock.json`, creates git tag (`vX.Y.Z`), and publishes a GitHub Release.
    3. Sync `staging` with `main` after release (`git checkout staging && git merge main && git push origin staging`).
- **Branch naming**: `feat/`, `fix/`, `chore/`, `ci/`, `hotfix/` prefixes (e.g. `feat/add-dashboard`).
- **Commit messages**: Conventional commits determine version bump on `staging` -> `main` merge:
  - `feat:` or `feat(scope):` → minor version bump
  - `fix:`, `chore:`, `refactor:`, etc. → patch version bump
  - `BREAKING CHANGE` in commit body → major version bump
- Do NOT manually edit versions in `frontend/package.json` or `frontend/package-lock.json` — CI workflow owns them.
