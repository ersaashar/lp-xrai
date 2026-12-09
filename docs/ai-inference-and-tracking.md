# AI Inference Engine and Object Tracking Architecture

## 1. Executive Summary & Pipeline Overview

The `xrai` AI subsystem performs real-time automated threat identification and baggage counting on continuous X-ray conveyor imagery. The architecture couples two deep learning vision models with an optimized ByteTrack multi-object tracker, accelerated via Intel's OpenVINO toolkit on integrated Intel UHD Graphics 730/770.

The inference subsystem is split into three primary modules:
1. `backend/app/services/detector.py`: Threat detection via Ultralytics YOLOv11 OBB (Oriented Bounding Box).
2. `backend/app/services/baggage_detector.py`: Conveyor baggage/koli detection via standard axis-aligned YOLOv11.
3. `backend/app/services/inference.py`: Orchestration service managing serialized frame forward passes, inference pacing, mandatory CPU cooldown, automated event-driven capture triggers, and WebSocket telemetry distribution.

```
                               Raw BGR Frame (1280x720)
                             from camera.get_raw_frame()
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|               Central Inference Service (services/inference.py)                   |
|  - Idles if len(state.connected_clients) == 0                                     |
|  - Enforces FPS Limit (Default: 5 FPS = 200ms frame interval)                    |
|  - Mandatory Cooldown: >= 30ms sleep (sheds load if CPU > 85%)                   |
+-----------------------------------------------------------------------------------+
                                          |
                        Serialized under _inference_lock
                                          v
+-----------------------------------------------------------------------------------+
|                           Dual-Model AI Execution                                 |
|                                                                                   |
|  1. Threat Detector (detector.py)                                                 |
|     - Preprocessing: Resize to 640x360 (Aspect 16:9)                              |
|     - Model: YOLOv11 OBB (INT8 OpenVINO) targeting intel:gpu                      |
|     - Tracker: ByteTrack (tracks rotation, cx, cy, envelope bbox)                |
|     - Counting: Vertical line crossing at line_ratio (default 0.5)               |
|                                                                                   |
|  2. Baggage Detector (baggage_detector.py) [Optional/Toggleable]                 |
|     - Preprocessing: Resize to 512x512 (Aspect 1:1)                              |
|     - Model: YOLOv11 Standard Box (INT8 OpenVINO) targeting intel:gpu             |
|     - Tracker: ByteTrack (tracks cx, cy, axis-aligned bbox)                       |
|     - Counting: Independent line crossing at line_ratio                          |
+-----------------------------------------------------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|                             Results Evaluation & Action                           |
|                                                                                   |
|  - Is any threat detection is_new == True?                                        |
|      --> Trigger StorageManager.save_capture(capture_type="auto")                 |
|      --> Broadcast WS notification: "Auto-Captured: <filename>"                   |
|                                                                                   |
|  - Is any baggage detection is_new == True?                                       |
|      --> Trigger StorageManager.save_baggage_capture(capture_type="auto")         |
|      --> Broadcast WS notification: "Auto-Captured Baggage: <filename>"           |
|                                                                                   |
|  - Broadcast Full Telemetry Payload via /ws/inference                             |
+-----------------------------------------------------------------------------------+
```

---

## 2. Dual-Model AI Core

Security X-ray screening presents distinct computer vision requirements that cannot be satisfied by standard horizontal bounding boxes. Objects inside luggage overlap in complex orientations, and baggage units (suitcases, parcels, cardboard boxes) traverse the conveyor at variable angles.

### 2.1 Threat Detector (`detector.py`): YOLOv11 OBB

The primary threat detector utilizes an **Oriented Bounding Box (OBB)** model (`task="obb"`, trained on classes such as firearms, sharp objects, aerosols, lithium battery packs, power banks, scissors, and detonator components).

#### Why OBB is Required for X-Ray Threats:
Standard Axis-Aligned Bounding Boxes (AABB) enclose tilted rectangular objects with significant background overlap. If a sharp knife or long battery pack is tilted diagonally at $45^\circ$, an axis-aligned box encompasses a large bounding area, falsely overlapping adjacent benign items (such as electronics or liquids). YOLOv11 OBB predicts five spatial dimensions:
$$\text{Box} = (c_x, c_y, w, h, \theta)$$
where $(c_x, c_y)$ is the box centroid, $(w, h)$ are width and height along the object's principal axes, and $\theta \in [-\pi/2, \pi/2]$ is the rotation angle in radians.

#### Input Transformation & Parsing:
```python
# Resize to 640 width while preserving 16:9 camera aspect ratio
inf_frame = cv2.resize(frame, (640, 360))
results = self.model.track(
    inf_frame,
    imgsz=640,
    persist=True,
    tracker="bytetrack.yaml",
    verbose=False,
    device=self.device,
)
```

For each detected oriented box in `result.obb`:
1. **Centroid and Rotation**: Extracted from `box.xywhr[0]` (`cx, cy, _, _, rotation`).
2. **Envelope Extents**: Extracted from `box.xyxy[0]` (`x1, y1, x2, y2`) representing the minimum bounding rectangle enclosing the rotated polygon.
3. **Normalized Coordinates**: Coordinates are normalized to relative $[0.0, 1.0]$ space so frontend React canvas layers scale cleanly across client display resolutions:
   ```python
   norm_bbox = [
       x1 / width,
       y1 / height,
       (x2 - x1) / width,
       (y2 - y1) / height,
   ]
   ```

### 2.2 Baggage Detector (`baggage_detector.py`): Axis-Aligned YOLOv11

The secondary detector tracks entire baggage pieces (koli, suitcases, backpacks, postal packages) to maintain a running inventory count of scanned luggage items.

- **Model Structure**: Standard object detection (`task="detect"`) yielding 4-coordinate bounding boxes (`box.xyxy`).
- **Input Resolution**: Resized to $512 \times 512$ square matrix (`cv2.resize(frame, (512, 512))`).
- **Centroid Calculation**:
  $$c_x = \frac{x_1 + x_2}{2}, \quad c_y = \frac{y_1 + y_2}{2}$$
- **Independent Thresholding**: Configurable via `baggage_detection.confidence_threshold` (default `0.25`), independent of threat detector sensitivity.

---

## 3. OpenVINO Runtime & Hardware Acceleration

The application targets edge installations featuring lower-tier Intel processors (Intel Core i3-12100 / i5-12400 / i5-13400) paired with integrated Intel UHD Graphics 730/770 (24–32 Execution Units). Models are deployed in INT8 quantized OpenVINO Intermediate Representation (`.xml` graph + `.bin` weights).

### 3.1 Device Configuration & Latency Hint

During initialization in `Detector.__init__` and `BaggageDetector.__init__`, OpenVINO core properties are tuned for deterministic edge latency:

```python
import openvino as ov

core = ov.Core()
core.set_property(
    "CPU",
    {"INFERENCE_NUM_THREADS": 2, "PERFORMANCE_HINT": "LATENCY"},
)
if "GPU" in core.available_devices:
    core.set_property("GPU", {"PERFORMANCE_HINT": "LATENCY"})
```

| Parameter | Value | Rationale |
| :--- | :--- | :--- |
| `INFERENCE_NUM_THREADS` | `2` | Restricts CPU fallback execution to 2 threads, ensuring 2–4 physical cores remain free for capture and UI streaming. |
| `PERFORMANCE_HINT` | `"LATENCY"` | Configures OpenVINO execution streams to 1 (batch size 1), prioritizing minimum end-to-end inference latency over parallel batch throughput. |
| Target Device | `"intel:gpu"` | Offloads matrix multiply operations to Intel UHD/Iris Xe graphics via OpenCL/OneAPI runtime. |

### 3.2 Model Warmup Routine (`warmup()`)

OpenVINO compiles OpenCL kernels and builds GPU execution graphs JIT (Just-In-Time) upon receiving the first inference tensor. On an Intel UHD 730, this initial compilation takes between 2.5 and 6 seconds. If triggered during live operations, the video feed stutters and initial baggage items cross the inspection belt undetected.

To prevent this, `lifespan()` in `backend/app/main.py` explicitly primes both models during backend boot:

```python
def warmup(self):
    """Compile and prime the OpenVINO model before the first live frame."""
    frame = np.zeros((640, 640, 3), dtype=np.uint8)
    started_at = time.monotonic()
    try:
        self.model.predict(
            frame,
            imgsz=640,
            verbose=False,
            device=self.device,
        )
    except Exception as e:
        if self.device != "cpu" and self.allow_cpu_fallback:
            logger.warning(f"Inference warmup failed on {self.device}: {e}. Falling back to CPU...")
            self.device = "cpu"
            self.model.predict(
                frame,
                imgsz=640,
                verbose=False,
                device="cpu",
            )
        else:
            raise
    logger.info(
        f"Inference warmup complete on {self.device} in {(time.monotonic() - started_at) * 1000:.0f}ms"
    )
```

### 3.3 Automatic Resilient Fallback to CPU

Edge machines may have damaged Intel GPU drivers, missing DirectX/OpenCL runtimes, or OEM driver crashes. When `processor` configuration is set to `"auto"` (`self.allow_cpu_fallback = True`), any OpenVINO GPU compilation or inference failure triggers an automatic fallback to `"cpu"`. The service logs the warning, updates `self.device = "cpu"`, and retries without crashing the server process.

---

## 4. ByteTrack Multi-Object Tracking & Counting Line Architecture

Conveyor belts move items continuously at $0.2 \text{ to } 0.3 \text{ m/s}$. Without tracking, an object remaining in view across 10 inference frames would be detected and counted 10 times, corrupting passenger records and generating duplicate alerts.

`xrai` integrates **ByteTrack** (`bytetrack.yaml`) within the Ultralytics tracking wrapper (`model.track(..., persist=True, tracker="bytetrack.yaml")`).

### 4.1 Directional Counting Line Algorithm

A virtual tripwire is established across the frame at `line_ratio` (default `0.5`, representing the vertical center of the frame):

```
+-----------------------------+-----------------------------+
|                             |                             |
|                             |  Virtual Tripwire           |
|                             |  line_x = width * line_ratio|
|                             |                             |
|       Frame X < line_x      |       Frame X > line_x      |
|                             |                             |
|          [Item #42] -------->--------> [Item #42]         |
|         (prev_x < line_x)   |       (cx >= line_x)        |
|                             |                             |
|                             |  Crossing Event Detected!   |
|                             |  - total_count += 1         |
|                             |  - is_new = True            |
|                             |                             |
+-----------------------------+-----------------------------+
```

```python
line_x = int(width * self.line_ratio)

# Inside detection loop:
if box.id is not None:
    track_id = int(box.id.item())

    # Check crossing if we haven't counted this ID yet
    if track_id not in self.counted_ids:
        if track_id in self.track_history:
            prev_x, _ = self.track_history[track_id]["pos"]

            # Bidirectional crossing condition:
            if (prev_x < line_x <= cx) or (prev_x > line_x >= cx):
                self.total_count += 1
                self.counted_ids[track_id] = now
                is_new_threat = True

    # Update history with position and timestamp
    self.track_history[track_id] = {"pos": (cx, cy), "last_seen": now}
    if track_id in self.counted_ids:
        self.counted_ids[track_id] = now
```

#### Crossing Logic Invariants:
1. **Bidirectional Support**: Evaluates `(prev_x < line_x <= cx)` (left-to-right conveyance) and `(prev_x > line_x >= cx)` (right-to-left conveyance), supporting any conveyor installation direction.
2. **Double-Count Prevention**: Once an active `track_id` triggers a crossing, its ID is recorded in `self.counted_ids`. Subsequent frame detections with the same `track_id` update the timestamp but cannot increment `total_count` or trigger `is_new`.

### 4.2 Tracking State Pruning (`_cleanup_tracking_data`)

In high-volume airport or logistics hubs, thousands of packages pass through daily. Storing historical track paths indefinitely would cause an unbounded memory leak.

```python
def _cleanup_tracking_data(self):
    """Removes old track IDs to prevent memory leaks."""
    now = time.time()
    if now - self.last_cleanup_time < self.cleanup_interval:
        return

    expired_tracks = [
        tid
        for tid, data in self.track_history.items()
        if now - data["last_seen"] > self.id_max_age
    ]
    for tid in expired_tracks:
        del self.track_history[tid]

    expired_counts = [
        tid
        for tid, last_seen in self.counted_ids.items()
        if now - last_seen > self.id_max_age
    ]
    for tid in expired_counts:
        del self.counted_ids[tid]

    if expired_tracks or expired_counts:
        logger.info(
            f"Cleaned up {len(expired_tracks)} stale tracks and {len(expired_counts)} count markers."
        )

    self.last_cleanup_time = now
```

- **Cadence (`cleanup_interval`)**: Periodic evaluation every 60 seconds.
- **Maximum Age (`id_max_age`)**: IDs not seen for more than 120 seconds (2 minutes) are purged from both `track_history` and `counted_ids`.

---

## 5. Automated Event-Driven Capture Triggers

When a threat or baggage item crosses the virtual counting line for the first time, its detection dictionary sets `is_new = True`. In `backend/app/services/inference.py`, this state triggers high-resolution evidence capture:

```python
# Threat Auto-Capture Trigger
new_threats = [d for d in results.get("detections", []) if d.get("is_new")]
if new_threats and state.storage:
    logger.info(f"Auto-Capture Triggered: {len(new_threats)} new threat(s)")
    filename = await asyncio.to_thread(
        state.storage.save_capture,
        frame,
        results.get("detections", []),
        capture_type="auto",
    )
    notification_msg = json.dumps({
        "type": "notification",
        "message": f"Auto-Captured: {filename}",
    })
    await _broadcast(notification_msg)

# Baggage Auto-Capture Trigger
new_baggage = [d for d in results.get("baggage_detections", []) if d.get("is_new")]
if new_baggage and state.storage:
    logger.info(f"Auto-Capture Baggage Triggered: {len(new_baggage)} new baggage item(s)")
    filename = await asyncio.to_thread(
        state.storage.save_baggage_capture,
        frame,
        results.get("baggage_detections", []),
        capture_type="auto",
    )
    notification_msg = json.dumps({
        "type": "notification",
        "message": f"Auto-Captured Baggage: {filename}",
    })
    await _broadcast(notification_msg)
```

### Persistence Guarantees:
1. **Thread Offloading (`asyncio.to_thread`)**: Disk encoding (`cv2.imwrite`) and SQLite database writes (`conn.execute("INSERT INTO captures...")`) run in a worker thread pool, preventing disk write latency from stalling the asyncio event loop.
2. **Pristine High-Resolution Preservation**: The saved image is the original unannotated $1280 \times 720$ raw BGR frame from the camera buffer.
3. **Structured Metadata Storage**: In the SQLite database (`captures` and `baggage_captures` tables), the detection metadata is serialized as a JSON string containing the exact bounding boxes, class labels, rotation angles, operator PIC name, machine ID, and timestamp.

---

## 6. WebSocket Live Telemetry Protocol

Frontend clients communicate with the inference pipeline via the WebSocket endpoint `/ws/inference` (`backend/app/api/inference.py`).

### 6.1 Downstream Detection Telemetry Schema

Every processed frame broadcasts a JSON packet to all connected clients:

```json
{
  "detections": [
    {
      "class": "knife",
      "confidence": 0.884,
      "bbox": [0.342, 0.215, 0.118, 0.284],
      "rotation": -0.428,
      "is_new": false,
      "track_id": 14
    }
  ],
  "count": 5,
  "line_x": 0.5,
  "baggage_detections": [
    {
      "class": "baggage",
      "confidence": 0.912,
      "bbox": [0.280, 0.150, 0.450, 0.650],
      "is_new": false,
      "track_id": 8
    }
  ],
  "baggage_count": 12,
  "show_baggage_boxes": true
}
```

#### Field Specifications:
- `bbox`: Array of four normalized floats `[x, y, width, height]` relative to full frame dimensions ($0.0 \le v \le 1.0$).
- `rotation`: Float angle in radians ($\theta$) representing the OBB orientation relative to the horizontal axis. Used by the React canvas renderer to draw rotated bounding polygons with directional indicators.
- `line_x`: Horizontal fraction ($0.0 \le \text{line\_x} \le 1.0$) indicating where the counting tripwire should be rendered on screen.
- `show_baggage_boxes`: Boolean controlling whether the UI should render baggage tracking overlays or hide them to reduce visual clutter for the screening officer.

### 6.2 Upstream Control Commands

Clients can send control commands upstream over the same WebSocket:

| Command Payload | Type | Action |
| :--- | :--- | :--- |
| `{"command": "capture"}` | `manual` | Triggers immediate snapshot and stores as manual operator capture. |
| `{"command": "capture_sanggah"}` | `sanggah` | Dispute capture flagged when passenger contests baggage inspection findings. |

---

## 7. Inference Loop Pacing & Thermal/Compute Management

Running unconstrained deep learning inference on lower-spec edge machines pegs CPU and GPU utilization at 100%, leading to thermal throttling, fan noise, dropped camera frames, and UI latency. `InferenceService` enforces compute pacing and dynamic load shedding:

```python
# Pacing and Duty Cycle Regulation in services/inference.py
fps_limit = state.config_manager.get("inference", "fps_limit") or 5
fps_limit = max(1, min(10, int(fps_limit)))
interval = 1.0 / fps_limit

# After executing run_inference(frame):
elapsed = time.monotonic() - inference_started_at

cooldown = 0.03  # Mandatory 30ms yield
try:
    res = collect_resource_snapshot()
    if res.get("system_cpu_percent", 0.0) > 85.0:
        cooldown += 0.05  # Shed load by adding 50ms cooldown
except Exception:
    pass

sleep_duration = max(cooldown, interval - elapsed)
next_inference_time = time.monotonic() + max(0.0, interval - elapsed)
await asyncio.sleep(sleep_duration)
```

### Key Pacing Invariants:
1. **Target Cadence (5 FPS)**: At standard conveyor speeds of $0.2 \text{ to } 0.3 \text{ m/s}$, 5 FPS generates a detection frame every $4 \text{ to } 6 \text{ cm}$ of belt movement. This provides complete tracking coverage while doubling the per-frame compute budget from 100ms (at 10 FPS) to 200ms.
2. **Mandatory Cooldown Floor (30ms)**: Even if inference execution time exceeds the frame interval, the loop **never** immediately begins the next inference pass. It enforces a mandatory minimum sleep of `0.03s` (30ms), allowing the CPU to drop out of high-power C-states, service camera capture interrupts, and transcode preview frames.
3. **Dynamic Thermal Load Shedding**: If system CPU utilization rises above 85%, the service injects an additional 50ms cooldown (`cooldown += 0.05`). This prevents cascading thermal throttling when external background tasks (cloud sync, AVSEC database indexing) occur.
4. **Client-Aware Idling**: If `state.connected_clients` is empty (no operator UI connected), the inference loop suspends model forward passes entirely, sleeping at 100ms intervals. This conserves power when the inspection terminal is unattended.

---

## 8. Global Thread Clamping Strategy

On client machines powered by Intel 12th/13th Gen processors (such as the Core i3-12100 with 4 Performance cores / 8 threads), OpenMP and Intel Math Kernel Library (MKL) default to spawning worker threads equal to total logical processors. When combined with PyTorch and OpenVINO, this results in up to 32 active worker threads fighting for 4 physical cores, wasting massive CPU time on spin-locks.

In `backend/run_server.py` and `backend/app/main.py`, thread pools are clamped before importing math modules:

```python
import os

os.environ["KMP_BLOCKTIME"] = "0"
os.environ["OMP_WAIT_POLICY"] = "PASSIVE"
os.environ["OMP_NUM_THREADS"] = "2"
os.environ["MKL_NUM_THREADS"] = "2"
os.environ["OPENVINO_CPU_THREADS_NUM"] = "2"
```

And in `lifespan`:

```python
import cv2
import torch

cv2.setNumThreads(1)
torch.set_num_threads(2)
```

- `KMP_BLOCKTIME = "0"`: Instructs Intel OpenMP worker threads to sleep immediately upon completing work instead of busy-spinning for the default 200ms.
- `OMP_WAIT_POLICY = "PASSIVE"`: Forces OpenMP worker threads to yield CPU timeslices rather than spin-wait.
- `OMP_NUM_THREADS = "2"` / `torch.set_num_threads(2)`: Clamps PyTorch and MKL worker pools to 2 threads. On a 4-core machine, this leaves 2 dedicated physical cores free for camera frame polling, JPEG encoding, and the Electron frontend.
