# Camera Architecture and Live Streaming Pipeline

## 1. Executive Summary & Pipeline Overview

The `Camera` service (`backend/app/services/camera.py`) provides thread-safe, low-latency video acquisition and multi-consumer frame distribution for the `xrai` desktop baggage inspection system. The application operates in high-throughput conveyor scanning environments where hardware video feeds originate from standard webcams, industrial USB capture cards (HDMI-to-USB UVC grabbers hooked to X-ray scanner VGA/HDMI outputs), or pre-recorded test video streams.

Because video frames must simultaneously feed:
1. Low-latency AI inference and oriented-object tracking (`InferenceService`),
2. Real-time operator UI rendering (`/video_feed` multipart MJPEG stream), and
3. 1 FPS clock-aligned background archival snapshots (`StorageManager`),

the service uses a decoupled **triple-worker architecture**. Hardware frame polling is isolated from JPEG compression and filesystem I/O, preventing downstream I/O latency or encoding spikes from dropping frames or stalling the video capture pipeline.

```
+-----------------------------------------------------------------------------------+
|                              Hardware Video Source                                 |
|            (UVC Grabber Card / DirectShow / USB Webcam / File / RTSP)             |
+-----------------------------------------------------------------------------------+
                                          |
                                          | cv2.VideoCapture.read()
                                          v
+-----------------------------------------------------------------------------------+
|                        Capture Worker Thread (_update)                            |
|  - Rate-limited to native hardware FPS (min 5ms sleep between frames)             |
|  - Tracks hardware capture sequence counter                                       |
+-----------------------------------------------------------------------------------+
                                          |
                        Acquires self.lock & updates
                                          v
+-----------------------------------------------------------------------------------+
|                  Thread-Safe Single-Slot Frame Buffer                             |
|  - self.last_frame          : np.ndarray (1280x720 BGR frame)                     |
|  - self.last_frame_sequence : int (monotonically increasing frame index)          |
|  - self.lock                : threading.Lock()                                    |
+-----------------------------------------------------------------------------------+
             |                                    |                        |
             | Zero-copy ndarray ref              | Read raw               | Read raw
             | via get_raw_frame()                | via get_raw_frame()    | via get_raw_frame()
             v                                    v                        v
+------------------------+      +--------------------+      +-----------------------+
|  AI Inference Worker   |      |   Preview Worker   |      |   Snapshot Worker     |
| (services/inference.py)|      |  (_preview_loop)   |      |   (_snapshot_loop)    |
|                        |      |                    |      |                       |
| - Runs YOLOv11 OBB     |      | - 15 FPS cadence   |      | - 1 FPS cadence       |
| - ByteTrack tracking   |      | - Lazy encoding    |      | - Clock-aligned write |
| - High-res triggers    |      | - Shared JPEG cache|      | - Hierarchical disk   |
+------------------------+      +--------------------+      +-----------------------+
                                          |                                    |
                                          | Cached bytes                       | Invokes callback
                                          v                                    v
                               +---------------------+              +--------------------+
                               | FastAPI /video_feed |              |   StorageManager   |
                               | (MJPEG Stream)      |              | (save_snapshot)    |
                               |                     |              +--------------------+
                               | - N browser clients |
                               | - Zero re-encoding  |
                               +---------------------+
```

---

## 2. Hardware Lifecycle and Device Interfacing

### 2.1 Device Initialization (`_open_capture`)

Camera hardware is initialized in `_open_capture(source)` using OpenCV's `cv2.VideoCapture` API:

```python
def _open_capture(self, source):
    src = int(source) if str(source).isdigit() else source
    cap = cv2.VideoCapture(src)

    if not cap.isOpened():
        cap.release()
        raise RuntimeError(f"Failed to open video source: {source}")

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

    native_fps = cap.get(cv2.CAP_PROP_FPS)
    if native_fps <= 0:
        native_fps = 30.0

    self.native_fps = native_fps
    logger.info(f"Camera opened. Hardware FPS: {self.native_fps}")
    return cap
```

#### Key Technical Parameters:
- **Device Index vs. Stream String**: `source` inputs consisting entirely of digits (e.g., `"0"`, `"1"`) are cast to `int` for standard OS DirectShow/V4L2 device index access. Strings (file paths or RTSP/HTTP URLs) are passed directly as path arguments.
- **Fixed Resolution Enforcement**: The hardware stream is pinned to **1280x720** (720p HD). This provides sufficient spatial detail for X-ray threat detection (detecting detonator pins, box-cutter blades, battery cells) while avoiding the memory and bus bandwidth costs of 1080p/4K raw RGB buffers.
- **Buffer Minimization (`CAP_PROP_BUFFERSIZE = 1`)**: Sets the underlying DirectShow/V4L2 OS driver buffer queue size to 1. Without this constraint, OpenCV defaults to buffering 3–5 frames. Under compute load or inference pauses, an unconstrained buffer causes latency drift where the UI displays frames that occurred 200–500ms in the past.
- **Hardware Framerate Discovery**: The service queries `CAP_PROP_FPS`. If the driver returns `0.0`, `-1.0`, or `NaN` (standard for budget HDMI grabber cards that do not report timing descriptors), the driver falls back to **30.0 FPS**.

### 2.2 Hot-Swapping Video Sources (`set_source`)

Operators can switch camera devices through the Settings UI without restarting the application backend:

```python
def set_source(self, source):
    if str(source) == str(self.source):
        return

    logger.info(f"Changing camera source to: {source}")
    with self.lock:
        try:
            new_cap = self._open_capture(source)
        except RuntimeError as e:
            logger.error(str(e))
            return  # Retain existing camera on failure

        old_cap = self.cap
        self.cap = new_cap
        self.source = source

        if old_cap:
            old_cap.release()

        logger.info(f"New source hardware FPS: {self.native_fps}")
```

1. **Atomic Replacement**: Hardware opening occurs while holding `self.lock`. If opening fails, the exception is logged, the existing `cap` handle remains untouched, and capture continues without dropping the feed.
2. **Resource Deallocation**: The old `cv2.VideoCapture` is explicitly released after the new handle is assigned, avoiding file descriptor and USB endpoint leaks.

### 2.3 Resilient Reconnection Loop (`ensure_camera_ready_loop`)

On headless edge deployments, USB grabber cards may be unplugged, power-cycled, or initialize after the FastAPI server has booted. In `backend/app/main.py`, a background supervisor task monitors and recovers the camera instance:

```python
async def ensure_camera_ready_loop():
    last_error = None
    while True:
        try:
            if state.camera is None and state.config_manager:
                ok, err = initialize_camera()
                if not ok and err != last_error:
                    logger.warning(f"[CameraRetry] Camera not ready, will retry: {err}")
                    last_error = err
                elif ok:
                    last_error = None
            await asyncio.sleep(3)
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.error(f"[CameraRetry] Unexpected error: {e}")
            await asyncio.sleep(3)
```

The supervisor checks device readiness every 3 seconds, logging errors once upon state change to prevent log flooding, and instantiates the `Camera` instance as soon as the USB device enumerates.

---

## 3. Frame Distribution & Concurrency Architecture

The `Camera` service employs a single-slot buffer pattern protected by Python standard library threading primitives:

| Field Name | Type | Description |
| :--- | :--- | :--- |
| `self.lock` | `threading.Lock` | Protects raw frame buffer access and camera device swapping |
| `self.last_frame` | `numpy.ndarray \| None` | Most recent BGR frame matrix (`uint8`, $1280 \times 720 \times 3$) |
| `self.last_frame_sequence` | `int` | Monotonically increasing 64-bit integer tracking frame generation |
| `self.preview_lock` | `threading.Lock` | Protects encoded preview JPEG bytes and client counter |
| `self.preview_frame` | `bytes \| None` | Cached binary JPEG payload ready for HTTP multipart streaming |
| `self.preview_clients` | `int` | Count of active browser sessions consuming `/video_feed` |

### Zero-Copy Reference Passing
When the AI inference loop queries `camera.get_raw_frame()`:

```python
def get_raw_frame(self):
    with self.lock:
        return self.last_frame
```

The method returns a direct pointer to the `numpy.ndarray` object. Because downstream consumers (`Detector`, `BaggageDetector`, `StorageManager`) treat input frames as read-only, avoiding `frame.copy()` saves approximately 2.76 MB of memory allocation and memcpy overhead per frame ($1280 \times 720 \times 3 \text{ bytes} \approx 2.76 \text{ MB}$).

---

## 4. Triple-Worker Architecture Deep Dive

The service initializes three independent daemon threads during `__init__`:
1. `_update` (Hardware Frame Ingestion)
2. `_preview_loop` (JPEG Transcoding and Broadcast Caching)
3. `_snapshot_loop` (1 FPS Archival Persistence)

```python
self.thread = threading.Thread(target=self._update, daemon=True)
self.snapshot_thread = threading.Thread(target=self._snapshot_loop, daemon=True)
self.preview_thread = threading.Thread(target=self._preview_loop, daemon=True)
self.thread.start()
self.snapshot_thread.start()
self.preview_thread.start()
```

### 4.1 Worker 1: Capture Thread (`_update`)

The capture thread is responsible for querying the hardware device driver and populating the single-slot frame buffer.

```python
def _update(self):
    while self.running:
        started_at = time.monotonic()
        with self.lock:
            cap = self.cap
            if cap is None:
                time.sleep(0.1)
                continue
            ret, frame = cap.read()

        if not ret:
            time.sleep(0.1)
            continue

        with self.lock:
            self.last_frame = frame
            self.last_frame_sequence += 1
            self.capture_count += 1

        native_fps = float(getattr(self, "native_fps", 30.0) or 30.0)
        cap_interval = 1.0 / max(1.0, native_fps)
        remaining = cap_interval - (time.monotonic() - started_at)
        time.sleep(max(0.005, remaining))
```

#### Hardware Cadence Limiter:
- **Prevention of CPU Busy-Spin**: Video capture cards or disk video files can return `cap.read()` in under 1 millisecond if the hardware frame is already queued in driver memory. Without cadence pacing, the capture thread would loop thousands of times per second, saturating an entire CPU core.
- **Cadence Calculation**: Computes `cap_interval = 1.0 / native_fps` (e.g., 33.3ms for 30 FPS). The remaining budget `cap_interval - elapsed` is slept using `time.sleep()`.
- **Minimum Yield Floor**: The sleep duration enforces a minimum floor of `0.005s` (5ms). This guarantees that the Python GIL (Global Interpreter Lock) is released and the OS scheduler yields timeslices to other asyncio worker threads.

### 4.2 Worker 2: Preview Loop (`_preview_loop`)

The preview loop generates compressed JPEG images for operator browser interfaces. It runs independently of the capture framerate to minimize CPU usage.

```python
def _preview_loop(self):
    last_sequence = -1

    while self.running:
        interval = 1.0 / self.preview_fps
        started_at = time.monotonic()
        with self.preview_lock:
            has_clients = self.preview_clients > 0
        if not has_clients:
            time.sleep(0.1)
            continue

        with self.lock:
            frame = self.last_frame
            sequence = self.last_frame_sequence

        if frame is not None and sequence != last_sequence:
            try:
                ok, jpeg = cv2.imencode(
                    ".jpg",
                    frame,
                    [cv2.IMWRITE_JPEG_QUALITY, self.preview_quality],
                )
                if ok:
                    with self.preview_lock:
                        self.preview_frame = jpeg.tobytes()
                    self.preview_count += 1
                    last_sequence = sequence
            except Exception as e:
                logger.error(f"Preview encoder error: {e}")

        remaining = interval - (time.monotonic() - started_at)
        if remaining > 0:
            time.sleep(remaining)
```

#### Core Optimizations in Preview Pipeline:
1. **Lazy Transcoding**: If `self.preview_clients == 0` (e.g., operator is in Settings page, machine running headless, or UI minimized), transcoding is completely skipped. The worker sleeps for 100ms. Zero CPU/GPU cycles are spent on TurboJPEG/libjpeg encoding when no one is watching.
2. **Sequence Check Deduplication**: The loop checks `if sequence != last_sequence`. If the capture device drops frames or runs slower than the preview interval, the encoder does not re-compress an identical frame matrix.
3. **JPEG Caching Across N Clients**: When multiple browser tabs or networked inspection terminals view the live feed, OpenCV encodes the JPEG exactly **once** per preview cycle. The resulting binary byte array (`self.preview_frame`) is cached under `preview_lock`. All connected HTTP streaming generators read this shared buffer.
4. **Dynamic Preview Framerate Throttling**: The preview loop defaults to 15 FPS (`preview_fps = 15`), with quality set to 80 (`preview_quality = 80`). The central inference engine monitors pipeline throughput every 60 seconds (`backend/app/services/inference.py`):
   ```python
   if state.camera:
       target_preview_fps = 8 if inference_stats["inference_fps"] < 5 else 15
       state.camera.set_preview_fps(target_preview_fps)
   ```
   If AI inference drops below 5 FPS due to heavy scene clutter or CPU pressure, preview framerate is automatically throttled from 15 FPS down to 8 FPS, freeing compute cycles for model forward passes.

### 4.3 Worker 3: Snapshot Loop (`_snapshot_loop`)

Regulatory compliance in security and cargo screening mandates continuous, tamper-evident recording of baggage scans regardless of whether threats were detected. The snapshot worker provides a lightweight, clock-aligned 1 FPS image archiver:

```python
def _snapshot_loop(self):
    while self.running:
        if not self.snapshot_enabled or not self.snapshot_callback:
            time.sleep(0.5)
            continue
        frame = self.get_raw_frame()
        if frame is not None:
            try:
                self.snapshot_callback(frame)
            except Exception as e:
                logger.error(f"Snapshot callback error: {e}")
        time.sleep(self.snapshot_interval)
```

#### Snapshot Pipeline Integration:
- In `backend/app/main.py`, the callback is registered during server lifespan boot:
  ```python
  def on_snapshot(frame):
      if state.storage:
          state.storage.save_snapshot(frame)

  state.camera.set_snapshot_config(
      enabled=snapshot_cfg.get("enabled", True),
      callback=on_snapshot,
  )
  ```
- **Storage Layout**: `storage.save_snapshot()` writes the raw frame to disk using the hierarchical path structure:
  ```
  snapshots/
    └── 2026/
        └── October/
            └── Week-43/
                └── 27/
                    └── 14/
                        └── snap_143022_123456.jpg
  ```
  Each snapshot is logged to the local SQLite database (`snapshots` table) with `created_at`, relative image path, and `sync_status = 'pending'`.
- **Bandwidth & Storage Budget**: At 1 FPS, 720p JPEG quality 80 yields approximately 50–70 KB per image. This totals ~180–250 MB/hour (~4.3–6.0 GB/day), fitting well within 7-day retention budgets on client industrial SSDs.

---

## 5. Client Connection Management & HTTP Multipart Streaming

Video frames are delivered to client browsers via standard multipart MJPEG over HTTP (`backend/app/api/streaming.py`), eliminating the need for heavyweight WebRTC signaling servers or RTMP/HLS latency overhead.

### 5.1 Generator Lifecycle & Connection Tracking

```python
def gen_frames():
    """Video streaming generator function."""
    camera = state.camera
    if camera is None:
        return

    camera.add_preview_client()
    try:
        while True:
            frame_bytes = camera.get_frame()
            if frame_bytes:
                yield (
                    b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
                    + frame_bytes
                    + b"\r\n"
                )
                time.sleep(1 / camera.preview_fps)
            else:
                time.sleep(0.01)
    finally:
        camera.remove_preview_client()
```

1. **Client Registration**: Upon generator entry, `camera.add_preview_client()` increments `self.preview_clients`. If this transitions the count from 0 to 1, the `_preview_loop` worker immediately wakes from its idle sleep and resumes JPEG encoding.
2. **Multipart Envelope Formatting**: Each frame is wrapped in the MIME standard multipart boundaries:
   ```http
   --frame
   Content-Type: image/jpeg

   <raw binary JPEG bytes>

   ```
3. **Pacing Guard**: The generator sleeps `1 / camera.preview_fps` between iterations. If no cached frame is currently available, it yields control for 10ms (`time.sleep(0.01)`).
4. **Guaranteed Deregistration (`finally`)**: When the client closes the browser tab, navigates to another page, or encounters a network disconnect, the HTTP connection drops. The FastAPI generator terminates, executing the `finally` block to call `camera.remove_preview_client()`. If client count reaches 0, the preview worker stops encoding.

### 5.2 Streaming Endpoint Definition

```python
@router.get("/video_feed")
def video_feed():
    """MJPEG Stream endpoint for the frontend."""
    return StreamingResponse(
        gen_frames(),
        media_type="multipart/x-mixed-replace; boundary=frame"
    )
```

The frontend React application renders the live feed using a standard HTML image tag (`frontend/src/pages/LivePredict/index.tsx`):

```tsx
<img
  src={buildApiUrl('/video_feed')}
  className="absolute inset-0 w-full h-full object-fill"
  alt={t('livePredict.feedAlt')}
/>
```

Because browsers natively decode multipart/x-mixed-replace streams within `<img>` elements via hardware acceleration, frontend CPU utilization remains near zero for video display.

---

## 6. Edge Hardware Optimization & Thread Safety

### 6.1 OpenCV Thread Pool Clamping
By default, OpenCV compiles with multi-threading backends (OpenMP, TBB, or pthreads). When executing image resize operations or JPEG compression (`cv2.imencode`, `cv2.resize`), OpenCV attempts to spawn worker threads matching the total logical cores of the machine (8–12 threads). On an Intel Core i3/i5 12th/13th Gen CPU, this causes high context-switching overhead and thread contention with the AI inference engine.

To prevent thread storming, `backend/app/services/camera.py` clamps OpenCV worker concurrency to a single thread at file load:

```python
cv2.setNumThreads(1)
```

This ensures JPEG encoding and frame capture operations execute deterministically without preempting real-time AI inference routines.

### 6.2 Graceful Shutdown Procedure

When the FastAPI lifespan triggers application termination, the camera service safely shuts down all background workers and frees the OS hardware handle:

```python
def stop(self):
    logger.info("Stopping Camera service...")
    self.running = False

    for worker, name, timeout in (
        (self.thread, "capture", 2),
        (self.preview_thread, "preview", 2),
        (self.snapshot_thread, "snapshot", 2),
    ):
        if worker.is_alive():
            logger.info(f"Waiting for {name} thread to exit...")
            worker.join(timeout=timeout)

    with self.lock:
        if self.cap:
            self.cap.release()
            self.cap = None
    logger.info("Camera service stopped.")
```

Joining workers with a 2-second timeout guarantees clean thread unwinding without leaving orphaned DirectShow or V4L2 handles locked in the Windows/Linux kernel.
