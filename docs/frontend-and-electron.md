# Frontend Architecture and Electron Desktop Shell

## 1. Overview & Technology Stack

The `xrai` desktop user interface is an offline-first desktop application engineered for continuous airport/station security checkpoint inspection. The frontend is built inside an Electron container with strict process isolation, backed by a FastAPI local server running on `127.0.0.1:18000`.

```
+-----------------------------------------------------------------------------------------------+
|                                     ELECTRON MAIN PROCESS                                     |
|                                     (frontend/electron/main.ts)                               |
|                                                                                               |
|  * Lifecycle Management (Single Instance Lock, App Relaunch)                                 |
|  * Auto-Updater (electron-updater, Background Download, Prompt)                              |
|  * Shell Integration (reveal-file, shell.showItemInFolder)                                    |
|  * Child Process Supervisor (Spawns & Monitors backend/run_server.exe in Packaged Mode)        |
+-----------------------------------------------------------------------------------------------+
                                               |
                          Context Bridge via Preload Script
                          (frontend/electron/preload.mjs)
                                               |
                                               v
+-----------------------------------------------------------------------------------------------+
|                                   ELECTRON RENDERER PROCESS                                   |
|                                                                                               |
|   +---------------------------------------------------------------------------------------+   |
|   |                      React 18 / TypeScript / Vite 7 / Tailwind CSS v3                 |   |
|   +---------------------------------------------------------------------------------------+   |
|                                               |                                               |
|                      +------------------------+------------------------+                      |
|                      |                                                 |                      |
|                      v                                                 v                      |
|         +-------------------------+                       +-------------------------+         |
|         |    Global State Store   |                       |    Custom i18n Engine   |         |
|         |   (Zustand useAppStore) |                       |     (useT / translate)  |         |
|         +-------------------------+                       +-------------------------+         |
|                      |                                                 |                      |
|                      +------------------------+------------------------+                      |
|                                               |                                               |
|             +-------------------+-------------+-------------+-------------------+             |
|             |                   |                           |                   |             |
|             v                   v                           v                   v             |
|     +---------------+   +---------------+           +---------------+   +---------------+     |
|     |  LivePredict  |   |   Explorer    |           |   Annotator   |   |   Settings    |     |
|     | (MJPEG+Canvas)|   | (Date Browser)|           | (React-Konva) |   | (System Cfg)  |     |
|     +---------------+   +---------------+           +---------------+   +---------------+     |
+-----------------------------------------------------------------------------------------------+
```

### 1.1 Core Dependencies & Versions

| Layer | Package / Technology | Version | Purpose |
| :--- | :--- | :--- | :--- |
| **Runtime Shell** | `electron` | `^39.8.10` | Chromium desktop container and native OS API bridge |
| **Auto Updater** | `electron-updater` | `^6.8.11` | Background binary update checking, differential download, and installation |
| **Bundler & Dev** | `vite` | `^7.3.0` | Hot module replacement (HMR), TypeScript compilation, asset bundling |
| **UI Framework** | `react`, `react-dom` | `^18.2.0` | Concurrent UI component tree rendering |
| **Language** | `typescript` | `^5.7.3` | Strict type checking (`strict: true`) across UI and IPC contracts |
| **State Store** | `zustand` | `^5.0.9` | Ultra-lightweight global store without Context Provider re-render cascade |
| **Canvas Engine** | `konva`, `react-konva` | `^10.2.0` / `^18.2.14` | High-performance 2D canvas manipulation for dataset annotation |
| **Styling** | `tailwindcss` | `^3.4.3` | Utility-first responsive styling and container queries |
| **Icons** | `lucide-react` | `^0.562.0` | Consistent iconography |

---

## 2. Core UI Pages

### 2.1 LivePredict: Zero-Lag Dual-Layer Video & Canvas

The inspection screen displays high-definition X-ray imagery alongside real-time bounding boxes, tracking labels, and virtual tripwire positions.

```
+-----------------------------------------------------------------------------+
| Container: 16/9 Aspect Ratio Lock (CSS min(100cqw, calc(100cqh * 16 / 9)))   |
|                                                                             |
|  [ Layer 1: Bottom ]                                                        |
|  <img src="/video_feed" class="object-fill w-full h-full" />                |
|  Direct HTTP MJPEG Stream parsed natively by Chromium C++ network stack    |
|                                                                             |
|  [ Layer 2: Overlay ]                                                        |
|  <canvas width="1280" height="720" class="pointer-events-none absolute" />  |
|  Synchronous requestAnimationFrame Loop @ 60 FPS                            |
|  Direct 2D Context Drawing:                                                 |
|    - Tripwire Dash Line: #a6adb380                                          |
|    - Baggage / Koli Detections: Cyan (#06b6d4)                              |
|    - Threat Suspect Detections: Red (#ef4444)                               |
|                                                                             |
|  [ Layer 3: Controls ]                                                      |
|  HTML DOM Floating Overlays (LivePredictHeader, FloatingControls)          |
+-----------------------------------------------------------------------------+
```

#### Performance Invariant: Eliminating React Render Bottlenecks
Standard React components that store frame bounding boxes in React `useState` suffer frame drops: updating state 10–30 times per second triggers virtual DOM diffing, garbage collection pressure, and input latency.

`LivePredict` decouples high-frequency telemetry from React:
1. `useInferenceSocket` receives WebSocket payloads from `ws://127.0.0.1:18000/ws/inference` and writes directly into mutable React references (`detectionsRef.current`, `baggageDetectionsRef.current`, `lineXRef.current`). No React re-render is triggered on incoming frames.
2. `useDetectionCanvas` executes an autonomous `requestAnimationFrame` loop that clears and redraws `<canvas>` directly via 2D Canvas context.
3. React renders only when UI state changes (e.g. drawer toggles, connection drops, operator login).

#### Rendering Rules & Classes
- **Baggage / Koli**: Cyan bounding box (`#06b6d4`), line width 2.5px. Label badge: `ID:{track_id} {Baggage|Koli} {confidence}%`.
- **Threat Suspect**: Red bounding box (`#ef4444`), line width 3.0px. Label badge: `ID:{track_id} {Class|Suspect} {confidence}%`. For confidence below 0.7, displayed as `suspect` / `tersangka`.
- **Counting Tripwire**: Vertical dashed line (`[5, 5]`) in `#a6adb380` at horizontal coordinate `lineX * canvas.width`.

---

### 2.2 Explorer: Hierarchical Date-Tree Browser & Ground Truth Auditing

The `Explorer` module provides inspection review, multi-item bulk operations, and ground truth validation.

#### Features
1. **Hierarchical Date Tree (`FileTree`)**:
   - `buildTree()` parses ISO timestamp strings into a chronological tree structure: `Year` $\rightarrow$ `Month` $\rightarrow$ `Week-N` $\rightarrow$ `Day` $\rightarrow$ `Captures`.
   - Distinguishes capture types: Auto Threat (`auto`), Manual Capture (`manual`), Sanggah Captures (`capture_sanggah`), and Baggage (Koli) captures (`baggage`).
2. **Multi-Selection & Bulk Operations**:
   - Single click: select item.
   - `Ctrl` / `Cmd` + Click: toggle individual items into selection set (`selectedIds`).
   - `Shift` + Click: range select between `lastSelectedId` and clicked index via array slicing.
   - Bulk actions: "Mark All Valid", "Mark All Invalid", or "Open in Labeling" for retraining.
3. **Ground Truth Labeling (`PreviewPanel`)**:
   - Operators can audit automatic machine detections.
   - Validating or invalidating sets `suspect_validity` in SQLite (`valid` vs `invalid`).
   - Ground truth labels are pushed during transaction sync to retrain edge models against false positives.
4. **Shell Integration**:
   - Right-click context menu invokes IPC `reveal-file`, prompting Windows File Explorer directly to the selected image on disk.

---

### 2.3 Annotator: React-Konva Labeling Engine

The `Annotator` page is a specialized dataset labeling workbench designed for preparing YOLOv11 Oriented Bounding Box (OBB) retraining sets.

```
+-----------------------------------------------------------------------------------------------+
| Annotator Workspace                                                                           |
|                                                                                               |
|  [ Toolbar ]                                                                                  |
|  (V) Select  |  (R) Box  |  (P) Pen (Polygon)  |  (H / Space) Pan  |  Zoom +/-  |  Save       |
|                                                                                               |
|  +--------------------+-----------------------------------------------+--------------------+  |
|  | Image List         | Canvas Area (react-konva Stage & Layers)      | Annotation List    |  |
|  |                    |                                               |                    |  |
|  | - Item 1 (Thumb)   |  <Stage scaleX={scale} scaleY={scale}>        | [x] Battery        |  |
|  | - Item 2 (Thumb)   |    <Layer>                                    | [x] Knife          |  |
|  | - ...              |      <KonvaImage image={useImage(url)} />     |                    |  |
|  |                    |      <Rect ... draggable />                   | [ Class Selector ] |  |
|  |                    |      <Line points={[...]} closed />           | [ Delete (Del) ]   |  |
|  |                    |      <Transformer ref={trRef} />              |                    |  |
|  |                    |    </Layer>                                   |                    |  |
|  |                    |  </Stage>                                     |                    |  |
|  +--------------------+-----------------------------------------------+--------------------+  |
+-----------------------------------------------------------------------------------------------+
```

#### Tool Modes & Geometry
- **Rectangle (`rectangle`)**: Click-and-drag creates standard rectangular bounding boxes. Coordinates are automatically converted between pixel space and normalized $[0.0, 1.0]$ bounds.
- **Pen / Polygon (`pen`)**: Sequential point clicking for arbitrary polygons. Closing threshold: clicking within $\frac{10}{\text{stageScale}}$ pixels of start point closes the polygon.
- **Transformer (`Konva.Transformer`)**: Interactive resize, anchor stretching, and rotation handles for fine-tuning oriented bounding boxes.
- **Label Popup**: Instant search dialog opens upon shape completion, allowing quick selection from `DEFAULT_CLASSES` (accu, aerosol, alkohol, senjata tajam, dll.).
- **Retraining Persistence**: Saving sends normalized annotations with confidence `1.1` (designating human ground truth) to `PUT /api/captures/metadata`.

---

### 2.4 Settings: System Configuration & Maintenance

The `Settings` page organizes hardware and cloud parameters into categorized configuration panels:
- **General / Device Info**: Machine ID, Hub Name, Organization, AVSEC PIC operator roster management, and software update triggers.
- **AI & Processor**: Inference processor mode (`auto`, `gpu`, `cpu`), confidence threshold sliders, and OpenVINO model selection.
- **Camera**: Video source index selection (USB/PCIe capture card), native capture resolution (`1280x720`).
- **Baggage Detection (Koli)**: Enable/disable toggle, bounding box visibility toggle, confidence threshold slider.
- **Tracking & Counting**: Conveyor tripwire line position percentage slider ($0-100\%$).
- **Cloud Integration**: API URL, API Key, sync mode (`realtime` vs `batch`), batch schedule (`hourly` vs `daily`), manual retry failed queue, and duplicate tag backfill executor.

---

## 3. Internationalization (i18n) & Domain Terminology

### 3.1 Lightweight Typed i18n Architecture

The internationalization subsystem is implemented in `frontend/src/i18n/` without third-party bundle bloat:
- Type-safe message keys defined in `messages/default.ts` (`MessageKey`).
- Localized dictionaries: `en.ts` (English) and `id.ts` (Bahasa Indonesia).
- Custom `useT()` hook returns a memoized translation function `t(key, vars)` that reacts to locale changes in `useAppStore`.
- Language selection is persisted in `localStorage` under `xrai.locale` and syncs with `document.documentElement.lang`.

### 3.2 Domain Terminology: Localization of Baggage to "Koli"

In Indonesian aviation and freight screening operations, standard conveyor baggage is strictly termed **"Koli"** (freight piece / parcel). The application enforces this domain requirement across the entire interface:

| UI Context | English Localization (`en.ts`) | Indonesian Localization (`id.ts`) | Message Key |
| :--- | :--- | :--- | :--- |
| **Live Bounding Box Label** | `Baggage` | **`Koli`** | `detection.baggage` |
| **Explorer Directory Node** | `Baggage Captures` | **`Tangkapan Koli`** | `explorer.folder.baggage` |
| **Settings Panel Title** | `Baggage Detection` | **`Deteksi Koli`** | `settings.baggage.title` |
| **Settings Enable Switch** | `Enable Baggage Detection` | **`Aktifkan Deteksi Koli`** | `settings.baggage.enable` |
| **Settings Confidence Label** | `Baggage Confidence Threshold` | **`Ambang Batas Kepercayaan Koli`** | `settings.baggage.confidence` |
| **Suspect Threat Label** | `suspect` | **`tersangka`** | `detection.suspect` |

---

## 4. Electron Desktop Shell Integration

### 4.1 Architecture & IPC Bridge

Electron isolates the Node.js runtime from Chromium renderer pages via Context Isolation (`contextIsolation: true`, `nodeIntegration: false`). Communication flows strictly through IPC channels exposed in `preload.mjs`.

```
[ Chromium Renderer Process ]
            |
            | window.ipcRenderer.send('reveal-file', filePath)
            | window.ipcRenderer.invoke('get-app-version')
            v
[ Preload Script: preload.mjs ]
   contextBridge.exposeInMainWorld('ipcRenderer', { send, on, off, invoke })
   contextBridge.exposeInMainWorld('electron', { getVersion })
            v
[ Electron Main Process: electron/main.ts ]
   ipcMain.on('reveal-file', (event, filePath) => { shell.showItemInFolder(...) })
   ipcMain.handle('get-app-version', () => app.getVersion())
```

### 4.2 IPC Channel Registry

| IPC Channel | Type | Direction | Payload | Function |
| :--- | :--- | :--- | :--- | :--- |
| `get-app-version` | `handle` | Renderer $\rightarrow$ Main | *None* | Returns packaged semver string (e.g. `3.12.0`). |
| `reveal-file` | `on` | Renderer $\rightarrow$ Main | `filePath: string` | Sanitizes path, locates file on disk, and calls `shell.showItemInFolder()`. |
| `restart-app` | `on` | Renderer $\rightarrow$ Main | *None* | Gracefully shuts down backend, destroys windows, and relaunches Electron. |
| `open-external-url`| `on` | Renderer $\rightarrow$ Main | `url: string` | Opens link in OS default web browser via `shell.openExternal()`. |
| `check-for-updates`| `on` | Renderer $\rightarrow$ Main | *None* | Triggers manual update check via `autoUpdater.checkForUpdates()`. |
| `install-update` | `on` | Renderer $\rightarrow$ Main | *None* | Quits application and applies downloaded update payload. |
| `update-available` | `send` | Main $\rightarrow$ Renderer | `version: string` | Notifies renderer of pending remote release. |
| `download-progress`| `send` | Main $\rightarrow$ Renderer | `percent: number` | Emits download progress percentage ($0-100\%$). |
| `update-ready` | `send` | Main $\rightarrow$ Renderer | *None* | Emitted when update is downloaded and ready to install. |

### 4.3 Graceful Backend Shutdown Protocol

In production (`app.isPackaged`), Electron manages the lifespan of the backend process (`run_server.exe`). To prevent database corruption and locked file handles on Windows:

```
User Closes Window / Restarts
              |
              v
[ Electron Main Process ]
              |
              | 1. HTTP POST http://127.0.0.1:18000/api/shutdown (2s timeout)
              v
[ FastAPI Backend ]
   - Stop Camera capture loop
   - Flush pending SQLite transactions
   - Terminate worker threads
   - os.kill(os.getpid(), signal.SIGTERM)
              |
              v
[ Electron Main Process ]
   - Wait for backendProcess 'exit' event
   - 5-second fallback: backendProcess.kill('SIGKILL')
   - app.exit(0)
```

### 4.4 Defensive Browser Compatibility (`npm run dev`)

Developers must be able to test and style UI components in standard desktop browsers (Google Chrome, Edge) via Vite (`npm run dev`) without Electron running.

All native desktop calls employ defensive guards:

```typescript
// Example: Safe invocation pattern
if (typeof window !== 'undefined' && window.ipcRenderer?.send) {
  window.ipcRenderer.send('restart-app');
} else {
  // Browser dev fallback
  window.location.reload();
}
```

If `window.ipcRenderer` is `undefined`, calls gracefully degrade or fall back to web APIs, preventing unhandled exceptions outside the Electron desktop environment.
