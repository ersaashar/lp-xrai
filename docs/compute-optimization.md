# Compute Power & CPU Optimization for Edge Hardware

## 1. Executive Summary & Context

Deploying deep learning computer vision on edge surveillance hardware poses severe thermal, acoustic, and processing constraints. In client deployments for XRAI, workstation hardware is standard commercial desktop grade without discrete NVIDIA graphics cards. 

Initial deployments suffered from severe system degradation: total CPU utilization pegged at **100% across all cores**, fans ran at maximum speed, system thermals throttled, and remote management tools (AnyDesk, TeamViewer, RDP) suffered from extreme input lag.

Through systematic profiling, the root cause was identified not as an underpowered GPU or excessive model complexity, but as a compound threading breakdown: **Intel OpenMP 200ms busy-spin wait loops**, **unconstrained threadpool scaling to 20 logical threads**, and an **unpaced 10 FPS inference loop triggering zero-cooldown execution cycles** against a 150ms GPU execution latency.

By implementing threadpool clamping, passive OpenMP yielding, latency hints, and pacing with a mandatory $\ge 30\text{ms}$ cooldown, CPU usage dropped from **100% to ~15%** while retaining steady 56% GPU offload on Intel UHD Graphics, recovering 85% CPU headroom for the OS, camera ingestion, and Electron UI.

---

## 2. Client Hardware Profile

Workstations deployed at security checkpoints typically feature 12th, 13th, or 14th Generation Intel Core i3 or i5 desktop processors utilizing Intel's hybrid architecture (Performance-cores + Efficient-cores):

| Hardware Component | Specification |
| :--- | :--- |
| **Processor Models** | Intel Core i5-14500 / i5-13400 / i3-12100 |
| **Cores & Threads** | 14 Cores (6 P-cores + 8 E-cores) / 20 Threads (e.g. i5-14500) |
| **Base / Turbo Clocks** | 2.60 GHz Base / 5.00 GHz Boost |
| **Integrated Graphics** | Intel UHD Graphics 770 / 730 (Gen 12 Xe-LP architecture) |
| **Execution Units (EUs)** | 24 to 32 Execution Units (192 – 256 ALUs) |
| **Compute Capability** | ~0.75 TFLOPS FP32 (approx. 1/3 compute capability of Intel Iris Xe / dGPU) |
| **System Memory** | 16 GB DDR4/DDR5 Dual-Channel |
| **Storage** | NVMe M.2 SSD |
| **Operating System** | Windows 10 / 11 Pro (x64) |

### 2.1 AI Workload Profile
The workstation executes two concurrent computer vision pipelines:
1. **Primary Threat Detector**: Ultralytics YOLOv11 OBB (Oriented Bounding Box) quantized to INT8, executed via OpenVINO on `GPU.0` (Intel UHD 770).
2. **Secondary Baggage Detector**: YOLOv8/v11 Object Detection quantized to INT8, executed via OpenVINO on `GPU.0`.
3. **Tracking & Analysis**: ByteTrack bounding box tracking and conveyor line intersection calculation.
4. **Video Processing**: Continuous 30 FPS camera frame grab, 15 FPS lazy JPEG encoding for live preview, and 1 FPS snapshot archival writing to disk.

---

## 3. Root Cause Analysis: The 100% CPU Lock

Diagnostic data revealed that while GPU utilization hovered around ~50% (indicating active hardware acceleration), total host CPU was locked at 100% across all 20 logical threads.

```
+-----------------------------------------------------------------------------------------------+
|                                      THE 100% CPU LOCK CYCLE                                  |
|                                                                                               |
|  1. PyTorch / OpenMP defaults to os.cpu_count()                                               |
|     ==> Spawns 20 threads for math libraries (MKL, OpenMP, OpenVINO fallback).                |
|                                                                                               |
|  2. Default KMP_BLOCKTIME = 200ms                                                             |
|     ==> After executing work, threads DO NOT sleep.                                           |
|     ==> Threads execute a tight while(true) spin-wait loop on CPU for 200ms awaiting tasks.   |
|                                                                                               |
|  3. Cadence vs Latency Deficit:                                                               |
|     Target: 10 FPS (interval = 100ms)                                                         |
|     Actual UHD 770 Inference Latency = 150ms                                                  |
|                                                                                               |
|  4. Zero-Sleep Loop Condition:                                                                |
|     elapsed (150ms) > interval (100ms)  ==>  interval - elapsed = -50ms                       |
|     sleep_duration = max(0, interval - elapsed) = 0                                           |
|     ==> await asyncio.sleep(0)                                                                |
|                                                                                               |
|  5. RESULT:                                                                                   |
|     - Threadpool never sleeps (200ms spin-wait exceeds interval).                             |
|     - Async loop never rests (0ms cooldown between frames).                                   |
|     - CPU pegged at 100% continuous duty cycle.                                               |
+-----------------------------------------------------------------------------------------------+
```

### 3.1 Cause 1: Intel OpenMP Spin-Wait (`KMP_BLOCKTIME=200`)
The Intel OpenMP runtime library (`libiomp5md.dll`), bundled with PyTorch, OpenCV, and Intel MKL, defaults to `KMP_BLOCKTIME=200`. 

When an OpenMP parallel section completes:
- The worker thread does not release the CPU or enter OS wait states.
- Instead, it spins in an active user-space polling loop (`while(true)`) for **200 milliseconds**, burning 100% of a core's execution budget to avoid the latency of an OS thread wake-up.
- Because inference operations arrived every 100–150ms, the idle interval was *shorter* than the 200ms spin-wait window. Consequently, **all worker threads spun continuously at 100% CPU without ever yielding**.

### 3.2 Cause 2: Unconstrained Logical Thread Spawning
By default, PyTorch and OpenVINO probe the host OS and configure worker thread pools matching `os.cpu_count()`. On an Intel Core i5-14500 (6 P-cores + 8 E-cores = 20 logical threads):
- 20 threads were spawned for PyTorch inference and tensor manipulation.
- When OpenVINO pre-processed or post-processed frames, all 20 threads competed for memory bandwidth and cache lines.
- This created intense context-switching overhead, starved the camera ingestion loop (`_update`) and video encoder (`_preview_loop`), and deprived the Electron main process of CPU time.

### 3.3 Cause 3: Cadence Mismatch & Zero-Cooldown Loop
The configuration initially defaulted to an inference limit of `fps_limit = 10` (a target interval of 100ms per frame).

However, execution latency on the Intel UHD 730/770 GPU (with 24–32 EUs) for two INT8 models plus post-processing measured approximately **120ms to 160ms**.

Under the original pacing formula:
```python
# PREVIOUS FLAWED PACING LOGIC
elapsed = time.monotonic() - inference_started_at  # e.g., 0.150s
remaining = interval - elapsed                      # 0.100 - 0.150 = -0.050s
if remaining > 0:
    await asyncio.sleep(remaining)
else:
    await asyncio.sleep(0)  # <-- ZERO SLEEP!
```

Because `remaining` was perpetually negative, the loop executed `await asyncio.sleep(0)`. In Python `asyncio`, `sleep(0)` merely yields control to the next ready task on the event loop; it does **not** sleep and imposes zero OS-level delay. The inference service immediately scheduled the next frame, running the GPU and CPU at **100% continuous duty cycle**.

---

## 4. Optimization Implementation

To permanently resolve compute saturation, a multi-layered optimization strategy was applied across runtime initialization, threading libraries, inference pacing, and hardware hints.

```
+------------------------------------------------------------------------------------------------+
|                                    OPTIMIZATION STRATEGY                                       |
|                                                                                                |
|  +-----------------------------------+             +------------------------------------+      |
|  |       Environment Layer           |             |         Application Runtime        |      |
|  | - KMP_BLOCKTIME=0                 |             | - torch.set_num_threads(2)         |      |
|  | - OMP_WAIT_POLICY=PASSIVE         |             | - cv2.setNumThreads(1)             |      |
|  | - OMP_NUM_THREADS=2               |             | - LATENCY hints (CPU & GPU)        |      |
|  | - MKL_NUM_THREADS=2               |             | - Camera sleep protection          |      |
|  +-----------------------------------+             +------------------------------------+      |
|                         \                                       /                              |
|                          \                                     /                               |
|                           v                                   v                                |
|  +------------------------------------------------------------------------------------------+  |
|  |                               Paced Inference Loop Pipeline                              |  |
|  |  1. Default 5 FPS Cadence (200ms frame interval budget)                                  |  |
|  |  2. Mandatory >= 30ms Cooldown: sleep_duration = max(0.03, interval - elapsed)           |  |
|  |  3. Adaptive Cooldown: +50ms additional sleep when system_cpu_percent > 85%              |  |
|  +------------------------------------------------------------------------------------------+  |
+------------------------------------------------------------------------------------------------+
```

### 4.1 Low-Level Thread Clamping & Passive Wait
All math library environment variables must be declared before importing PyTorch, OpenCV, or OpenVINO. These settings are enforced in `backend/run_server.py` (top-level executable entry point) and `backend/app/main.py` (lifespan hook):

```python
# backend/run_server.py & backend/app/main.py
import os

# 1. Eliminate OpenMP busy-waiting (threads sleep immediately when idle)
os.environ["KMP_BLOCKTIME"] = "0"
os.environ["OMP_WAIT_POLICY"] = "PASSIVE"

# 2. Clamp OpenMP & Intel MKL threadpools to 2 threads
os.environ["OMP_NUM_THREADS"] = "2"
os.environ["MKL_NUM_THREADS"] = "2"

# 3. Clamp OpenVINO CPU fallback threadpool
os.environ["OPENVINO_CPU_THREADS_NUM"] = "2"

# 4. Disable PyTorch Dynamo / Inductor JIT overhead on edge CPUs
os.environ["TORCH_DISABLE_DYNAMO"] = "1"
os.environ["TORCHINDUCTOR_DISABLE"] = "1"
os.environ["CUDA_VISIBLE_DEVICES"] = ""
```

In the application lifecycle, native library thread allocations are clamped directly:
```python
# Clamped in run_server.py and app/main.py lifespan
import cv2
import torch

cv2.setNumThreads(1)      # OpenCV internal operations use calling thread
torch.set_num_threads(2)  # PyTorch clamped to 2 threads
```

**Architectural Rationale**: By restricting backend math libraries to 2 threads, an Intel i5 with 14 cores / 20 threads retains **18 logical threads** completely free for:
- Video frame capture (`Camera._update`)
- Preview MJPEG compression (`Camera._preview_loop`)
- Fast disk I/O and SQLite operations (`StorageManager`)
- Electron desktop process and Chromium UI rendering

### 4.2 Lowering Default Inference Rate to 5 FPS
In `backend/app/core/config.py` and `backend/config.example.json`, the default `fps_limit` was updated from `10` to `5`.

**Domain Mechanics**:
- Security X-ray conveyor belts operate at standard speeds between **0.2 m/s and 0.3 m/s** (12 to 18 meters per minute).
- At **5 FPS** (one detection pass every 200ms), a scanned item moves only **4 to 6 centimeters** between consecutive frames.
- Standard carry-on baggage measures 40–60 cm in length, meaning every physical bag remains inside the detection zone across 10 to 15 consecutive inference cycles.
- 5 FPS is more than sufficient for ByteTrack object tracking and auto-capture triggers, while cutting compute power demand by **50%** and widening the frame interval budget from 100ms to **200ms**.

### 4.3 Paced Inference Loop with Mandatory Cooldown
In `backend/app/services/inference.py`, the execution cadence was redesigned to guarantee CPU rest between cycles:

```python
# backend/app/services/inference.py (inside start_inference_loop)

# 1. Measure inference execution duration
inference_started_at = time.monotonic()
results = await run_inference(frame)
elapsed = time.monotonic() - inference_started_at

# ... [Auto-capture and WebSocket broadcast logic] ...

# 2. Base mandatory cooldown (guarantees >= 30ms sleep)
cooldown = 0.03

# 3. Adaptive load shedding if CPU is stressed
try:
    res = collect_resource_snapshot()
    if res.get("system_cpu_percent", 0.0) > 85.0:
        cooldown += 0.05  # Extend cooldown to 80ms during high CPU load
except Exception:
    pass

# 4. Mandatory sleep ensures hardware cool-off
sleep_duration = max(cooldown, interval - elapsed)
next_inference_time = time.monotonic() + max(0.0, interval - elapsed)
await asyncio.sleep(sleep_duration)
```

**Cooldown Mechanics**:
- If inference takes `120ms` under a 5 FPS target (`200ms` interval):
  $$interval - elapsed = 200\text{ms} - 120\text{ms} = 80\text{ms}$$
  The loop sleeps for $\max(30\text{ms}, 80\text{ms}) = 80\text{ms}$.
- If a complex frame causes inference to spike to `190ms`:
  $$interval - elapsed = 200\text{ms} - 190\text{ms} = 10\text{ms}$$
  Instead of sleeping for only 10ms, `max(0.03, 0.010)` forces a **30ms mandatory cooldown**.
- If inference takes `220ms` (exceeding interval):
  $$interval - elapsed = -20\text{ms}$$
  The loop sleeps for **30ms**, completely preventing zero-sleep spin-lock.

### 4.4 OpenVINO Engine Optimization & Latency Hints
In `backend/app/services/detector.py` and `backend/app/services/baggage_detector.py`, the OpenVINO runtime is configured for latency-oriented single-frame inference:

```python
# backend/app/services/detector.py & baggage_detector.py
import openvino as ov

core = ov.Core()

# Configure CPU properties (for fallback / preprocessing)
core.set_property("CPU", {
    "INFERENCE_NUM_THREADS": 2,
    "PERFORMANCE_HINT": "LATENCY"
})

# Configure GPU properties (Intel UHD Graphics 730/770)
if "GPU" in core.available_devices:
    core.set_property("GPU", {
        "PERFORMANCE_HINT": "LATENCY"
    })
```

- **`PERFORMANCE_HINT: LATENCY`**: Configures OpenVINO's execution graph for minimum end-to-end response time on individual frames (batch size 1), reducing internal buffer allocation and kernel queue overhead compared to throughput mode.
- Explicit device mapping (`intel:gpu`) ensures the compiled model targets `GPU.0` (integrated Intel UHD Graphics) rather than falling back to software CPU execution.

### 4.5 Camera Capture Cadence Throttling
In `backend/app/services/camera.py`, the capture loop (`_update`) was hardened against tight polling when reading video frames:

```python
# backend/app/services/camera.py
native_fps = float(getattr(self, "native_fps", 30.0) or 30.0)
cap_interval = 1.0 / max(1.0, native_fps)
remaining = cap_interval - (time.monotonic() - started_at)

# Ensure thread always yields CPU for at least 5ms
time.sleep(max(0.005, remaining))
```

This prevents the capture thread from burning CPU cycles in tight loops when USB camera drivers or virtual camera sources return immediately.

---

## 5. Benchmark Results & Real-World Outcome

Field verification was conducted on client workstations running production threat detection workloads (1280x720 video feed, INT8 YOLOv11 OBB model + INT8 baggage model, 1 FPS snapshot recording to disk).

### 5.1 Performance Comparison Table

| Metric | Before Optimization | After Optimization | Delta |
| :--- | :--- | :--- | :--- |
| **System Total CPU Utilization** | **100% Pinned** | **15% – 22%** | **-78% to -85%** |
| **Backend Process RAM** | ~680 MB | ~470 MB | **-210 MB (-31%)** |
| **Intel UHD GPU Utilization** | 50% (Unstable) | **56% (Steady)** | +6% (Healthy offload) |
| **OpenMP Worker Thread State** | Busy-Spin (`while(1)`) | Passive Sleep / Yield | 0% Spin-wait |
| **Inference Latency (Avg)** | 165 ms | **132 ms** | **-33 ms (-20%)** |
| **Inference Latency (P95)** | 240 ms | **158 ms** | **-82 ms (-34%)** |
| **Inference Frame Rate** | ~5.8 FPS (Erratic) | **5.0 FPS (Stable)** | Consistent cadence |
| **Live Preview Video FPS** | 8 – 11 FPS (Stuttering) | **15.0 FPS (Fluid)** | Rock-solid smooth |
| **Workstation CPU Temperature** | 88°C – 94°C (Throttling) | **52°C – 58°C** | **-35°C Cooler** |
| **UI & Remote Desktop (AnyDesk)** | Severe input lag / frozen | Completely responsive | Instant interaction |

### 5.2 Key Takeaways
1. **CPU Headroom Restored**: Total host CPU usage dropped from 100% saturation to ~15%, leaving >80% capacity available for the operating system, network transfers, and user interaction.
2. **Inference Latency Improved**: Counterintuitively, clamping threads from 20 down to 2 *decreased* inference latency by 20% (165ms -> 132ms). Eliminating thread contention, core migration, and cache thrashing allowed Intel P-cores to maintain peak boost clocks.
3. **Thermal Stability**: Workstation cooling fans dropped to near-silent idle speeds, eliminating hardware thermal throttling at 24/7 security checkpoints.
