# SmartDrive Guardian — Driver Alertness Monitoring System (DAMS)
## Complete Technical Documentation

**Version:** 2.0.0 | **Date:** September 2026 | **Document Type:** Full Technical Reference

---

## Table of Contents

1. [Project Overview & Problem Statement](#1-project-overview--problem-statement)
2. [High-Level System Architecture](#2-high-level-system-architecture)
3. [Technology Stack — Complete Reference](#3-technology-stack--complete-reference)
4. [Module 1 — AI Service (Computer Vision Engine)](#4-module-1--ai-service-computer-vision-engine)
5. [Module 2 — Backend API Server](#5-module-2--backend-api-server)
6. [Module 3 — Owner Dashboard (Frontend)](#6-module-3--owner-dashboard-frontend)
7. [Emergency Escalation System — Full Lifecycle](#7-emergency-escalation-system--full-lifecycle)
8. [Communication Architecture & Data Flows](#8-communication-architecture--data-flows)
9. [Algorithms & Mathematical Formulas](#9-algorithms--mathematical-formulas)
10. [Database Schema & Entity Relationships](#10-database-schema--entity-relationships)
11. [Configuration & Environment Variables](#11-configuration--environment-variables)
12. [Deployment Architecture](#12-deployment-architecture)
13. [API Reference — All Endpoints](#13-api-reference--all-endpoints)
14. [Security Architecture](#14-security-architecture)
15. [Performance Characteristics](#15-performance-characteristics)
16. [Limitations & Future Work](#16-limitations--future-work)
17. [Appendix A — Project File Tree](#appendix-a--project-file-tree)
18. [Appendix B — Glossary](#appendix-b--glossary)

---

## 1. Project Overview & Problem Statement

### 1.1 Background

Driver fatigue and drowsiness are among the leading causes of road traffic accidents worldwide. The National Highway Traffic Safety Administration (NHTSA) estimates drowsy driving causes approximately **100,000 crashes, 71,000 injuries, and 1,550 deaths** every year in the United States alone. In India, the National Crime Records Bureau (NCRB) reports that driver fatigue causes a significant fraction of highway fatalities — particularly on long-distance freight and passenger transport routes.

The fundamental challenge is that drowsiness is an **invisible impairment**. Unlike alcohol intoxication, it leaves no chemical trace and cannot be detected by a breathalyser. However, drowsiness manifests in predictable, observable physiological and behavioural symptoms:

- **Prolonged eye closure** and reduced blink rate
- **High PERCLOS** (Percentage of Eye Closure over time)
- **Yawning** — frequency and duration
- **Head dropping** or sustained turning away from the road (distraction)

These symptoms can be captured and analysed in real time using a standard webcam and computer vision algorithms.

### 1.2 What is SmartDrive Guardian?

**SmartDrive Guardian** is a real-time, multi-modal Driver Alertness Monitoring System (DAMS). It:

1. **Continuously monitors** the driver's face through a dashboard camera.
2. **Detects drowsiness and microsleep events** in real time using a multi-modal fusion algorithm that combines eye state, yawning, and head pose signals.
3. **Alerts the driver immediately** using audible alarms and camera window overlays.
4. **Notifies the fleet owner** via a real-time web dashboard with live metrics, GPS map, and camera feed.
5. **Automatically triggers emergency assistance** when the driver loses consciousness (two separate microsleep events detected), by:
   - Persisting a structured emergency record in the database.
   - Computing the nearest highway toll plaza using the Haversine formula.
   - Sending a formatted SMS to highway assistance via Twilio.
   - Processing the SMS reply (ACCEPT/REJECT) through a Twilio webhook.
   - Presenting the entire lifecycle on the owner's dashboard.

### 1.3 Key Terms

| Term | Definition |
|---|---|
| **Microsleep** | Involuntary sleep episode lasting 0.5–15 seconds, often without driver awareness |
| **PERCLOS** | Percentage of Eye Closure — % of frames with closed eyes in a rolling 60s window |
| **EAR** | Eye Aspect Ratio — normalised eye openness score |
| **MAR** | Mouth Aspect Ratio — normalised mouth openness (yawn detector) |
| **Fusion** | Combining multiple sensor signals into one unified risk score |
| **Haversine** | Formula for computing great-circle distance between GPS coordinates |

### 1.4 Project Scope

- Real-time multi-modal drowsiness detection (≤ 200ms latency from eye close to dashboard alert)
- Distributed two-laptop architecture with WebSocket communication
- Full emergency lifecycle: detection → database → SMS → reply → resolution
- Live GPS tracking on interactive map (Leaflet + OpenStreetMap)
- Historical trip and safety event reporting
- JWT-secured REST API
- Twilio SMS integration (outbound + inbound webhook)

---

## 2. High-Level System Architecture

The system uses a **three-service microservices architecture**:

```
┌─────────────────────────────────────────────────────┐
│  DEVICE 1 (Laptop with webcam — in vehicle)        │
│                                                     │
│  AI Service (Python)                                │
│  Webcam → OpenCV → MediaPipe FaceMesh (478 pts)    │
│  → EAR / MAR / PERCLOS / Head Pose (solvePnP)      │
│  → Temporal Analysis (closure duration, drift)      │
│  → Multi-Modal Fusion → Unified Risk Score          │
│  → Driver State: NORMAL / DROWSY / MICROSLEEP       │
│  → AI WebSocket Server  ws://0.0.0.0:8001/ws/ai    │
└────────────────────────────┬────────────────────────┘
                             │  JSON frames @ ~10 FPS
                             │  ws://[IP]:8001/ws/ai
                             ▼
┌─────────────────────────────────────────────────────┐
│  DEVICE 2 (Application server — fleet operator)    │
│                                                     │
│  Backend API Server (FastAPI + SQLAlchemy)          │
│  → AI WebSocket Client (receives frames)            │
│  → Risk Engine — SafetyStateMachine                 │
│  → Emergency Engine (microsleep counter)            │
│  → Emergency Service (DB + SMS coordination)        │
│  → SMS Service (Twilio outbound + inbound webhook)  │
│  → Database: SQLite (dev) / PostgreSQL (prod)       │
│                                                     │
│  REST API   http://0.0.0.0:8000/api/v1/...          │
│  WS Gateway ws://0.0.0.0:8000/ws/drowsiness         │
│  WS Gateway ws://0.0.0.0:8000/ws/owner/{id}         │
└────────────────────────────┬────────────────────────┘
                             │  WebSocket + HTTP REST
                             ▼
┌─────────────────────────────────────────────────────┐
│  BROWSER (Fleet Owner / Safety Manager)            │
│                                                     │
│  Owner Dashboard  (React 19 + TypeScript + Vite)   │
│  → Dashboard / Trip / History / Emergency tabs      │
│  → Live camera feed (Base64 JPEG @ ~10 FPS)         │
│  → GPS map (Leaflet.js + OpenStreetMap)             │
│  → Emergency panel + SMS response display           │
│  Port: http://localhost:5173–5176                   │
└─────────────────────────────────────────────────────┘
```

### 2.1 Communication Protocols

| Link | Protocol | Direction | Format |
|---|---|---|---|
| AI Service → Backend | WebSocket (persistent) | One-way stream | JSON @ ~10 FPS |
| Backend → Owner Dashboard | WebSocket (persistent) | One-way push | JSON events |
| Owner Dashboard → Backend | HTTP REST | Request/response | JSON |
| Backend → Highway Assistance | SMS via Twilio | Outbound | Plain text |
| Highway Assistance → Backend | SMS reply via Twilio webhook | Inbound | Form-encoded |
| Backend ↔ Database | SQLAlchemy async | Bidirectional | SQL |

### 2.2 Port Map

| Service | Port | Endpoint | Purpose |
|---|---|---|---|
| AI Service | 8001 | `ws://*:8001/ws/ai` | AI telemetry stream |
| Backend | 8000 | `http://*:8000/api/v1/...` | REST API |
| Backend | 8000 | `ws://*:8000/ws/drowsiness` | Driver WebSocket |
| Backend | 8000 | `ws://*:8000/ws/owner/{id}` | Owner WebSocket |
| Owner Dashboard | 5173–5176 | `http://localhost:5173` | Owner web UI |
| ngrok tunnel | N/A | `https://xxxx.ngrok-free.app` | Twilio webhook proxy |

---

## 3. Technology Stack — Complete Reference

### 3.1 AI Service (Computer Vision)

| Category | Technology | Version | Purpose |
|---|---|---|---|
| Language | Python | 3.10–3.13 | Core AI pipeline |
| Computer Vision | OpenCV (`opencv-python`) | ≥ 4.8.0 | Camera, image processing, frame display |
| Face Landmarks | MediaPipe | ≥ 0.10.0 | 478-point face mesh detection |
| Numerical Computing | NumPy | ≥ 1.24.0 | Matrix ops, solvePnP, Euler angles |
| Configuration | PyYAML | ≥ 6.0 | `thresholds.yaml` loading |
| Environment | python-dotenv | ≥ 1.0.0 | `.env` file loading |
| Networking | websockets | ≥ 12.0 | AI WebSocket server |
| Audio Alarm | winsound (stdlib) | N/A | Audible alarm on drowsiness |

### 3.2 Backend API Server

| Category | Technology | Version | Purpose |
|---|---|---|---|
| Language | Python | 3.10–3.13 | Backend language |
| Web Framework | FastAPI | ≥ 0.104.0 | REST API + WebSocket server |
| ASGI Server | Uvicorn | ≥ 0.24.0 | Async server, concurrent WebSockets |
| ORM | SQLAlchemy (async) | ≥ 2.0.0 | Database access layer |
| SQLite Async Driver | aiosqlite | ≥ 0.20.0 | Async SQLite (development) |
| PostgreSQL Async | asyncpg | ≥ 0.29.0 | Async PostgreSQL (production) |
| PostgreSQL Sync | psycopg2-binary | ≥ 2.9.0 | Sync PG for Alembic migrations |
| Migrations | Alembic | ≥ 1.12.0 | Database schema versioning |
| Data Validation | Pydantic | ≥ 2.5.0 | Request/response schemas |
| Settings | pydantic-settings | ≥ 2.1.0 | Environment-based config |
| Environment | python-dotenv | ≥ 1.0.0 | `.env` loading |
| WebSocket Client | websockets | ≥ 12.0 | Backend → AI Service connection |
| HTTP Client | httpx | ≥ 0.25.0 | Async HTTP calls |
| JWT | python-jose[cryptography] | ≥ 3.3.0 | JSON Web Token authentication |
| Password Hashing | passlib[bcrypt] | ≥ 1.7.0 | bcrypt password hashing |
| File Upload | python-multipart | ≥ 0.0.6 | Form data parsing |
| SMS | twilio | ≥ 9.0.0 | Outbound SMS + inbound webhook |

### 3.3 Frontend (Owner Dashboard)

| Category | Technology | Version | Purpose |
|---|---|---|---|
| Language | TypeScript | ~6.0.2 | Type-safe frontend |
| Framework | React | ^19.2.8 | Component-based UI |
| Build Tool | Vite | ^8.2.2 | Dev server + bundler |
| Map Library | Leaflet | ^1.9.4 | Interactive GPS map (OpenStreetMap) |
| Linter | oxlint | ^1.79.0 | Fast TS/JS linter |

### 3.4 Infrastructure / DevOps

| Category | Technology | Purpose |
|---|---|---|
| Containerization | Docker + docker-compose | Optional container deployment |
| Webhook Tunnel | ngrok | Expose local backend to internet for Twilio |
| Version Control | Git | Source control |
| Environment | .env files | Per-service configuration |

---

## 4. Module 1 — AI Service (Computer Vision Engine)

### Overview

The AI Service is the detection "brain" of the system. It is a standalone Python process that runs on the device with the webcam (typically mounted on the vehicle dashboard). It executes the full multi-modal detection pipeline on every camera frame and streams results to the backend over WebSocket.

**Entry point:** `ai-service/src/main.py`

**Pipeline per frame:**
```
Camera Frame (OpenCV)
    → Face Landmark Detection (MediaPipe FaceMesh)
    → Eye State (EAR calculation)
    → Mouth State (MAR + YawnDetector)
    → Head Pose Estimation (solvePnP → Euler angles)
    → Temporal Analysis (PERCLOS + eye closure duration)
    → Multi-Modal Fusion (weighted risk score)
    → Driver State Classification
    → WebSocket Broadcast (JSON + Base64 JPEG frame)
    → Camera Window Overlay (local display)
    → Audio Alarm (if drowsy/microsleep)
```

---

### 4.1 Camera Stream

**File:** `ai-service/src/capture/camera_stream.py`

The `CameraStream` class wraps `cv2.VideoCapture`. It opens a camera device by index and provides frames via `read_frame()`.

| Parameter | Default | Description |
|---|---|---|
| `camera_index` | `0` | Device index (0 = built-in webcam) |
| `width` | `640` | Capture width (pixels) |
| `height` | `480` | Capture height (pixels) |
| `fps` | `30` | Target frame rate |

**Frame processing frequency:** Every frame is processed by the detection pipeline (~30 FPS). WebSocket broadcasts occur every **3rd frame** (~10 FPS) to reduce network bandwidth.

---

### 4.2 Face Landmark Detection (MediaPipe)

**File:** `ai-service/src/perception/landmark_detector.py`

The `LandmarkDetector` class wraps Google MediaPipe's **FaceLandmarker** model. MediaPipe's 478-point face mesh provides dense, sub-pixel-accurate facial landmark positions.

**Process per frame:**
1. Convert BGR frame (OpenCV default) → RGB (MediaPipe requirement).
2. Run `FaceLandmarker.detect()`.
3. Return list of 478 `(x, y, z)` normalised coordinate tuples. `x` and `y` are in `[0, 1]` relative to frame dimensions. `z` is depth relative to nose tip.
4. If no face detected → return `None`.

**When no face is detected:**
- Temporal state is NOT updated (prevents false "eyes open" readings when driver briefly turns head).
- Camera window shows "NO FACE DETECTED" text overlay.
- WebSocket broadcasts continue with last known neutral state.

---

### 4.3 Eye State Detection — Eye Aspect Ratio (EAR)

**File:** `ai-service/src/perception/eye_state.py`

The Eye Aspect Ratio (EAR) is the primary drowsiness signal. Originally described by Soukupová & Čech (2016), it provides a lightweight, real-time indicator of eye openness derived from facial landmark geometry.

**Formula:**

```
         ||p2 - p6|| + ||p3 - p5||
EAR  =  ───────────────────────────
              2 × ||p1 - p4||
```

Where `p1`–`p6` are six specific eye landmark points:
- `p1`, `p4` = horizontal endpoints (inner/outer eye corners)
- `p2`, `p3`, `p5`, `p6` = vertical landmarks (upper/lower eyelid positions)
- `||·||` = Euclidean distance

**Combined EAR** averages left and right eyes:
```
EAR_combined = (EAR_left + EAR_right) / 2
```

**MediaPipe landmark indices:**
- Left Eye: 362, 385, 387, 263, 373, 380
- Right Eye: 33, 160, 158, 133, 153, 144

**Interpretation:**

| EAR Value | Eye State |
|---|---|
| ~0.30 – 0.40 | Fully open (normal driving) |
| ~0.20 – 0.28 | Partially closed (blinking or drowsy) |
| ≤ 0.20 | Closed (`ear_threshold = 0.20`) |

---

### 4.4 Mouth State Detection — MAR + YawnDetector

**File:** `ai-service/src/perception/mouth_state.py`

**Mouth Aspect Ratio (MAR):**

Similar geometry to EAR but applied to mouth landmarks:

```
         ||p2 - p8|| + ||p3 - p7|| + ||p4 - p6||
MAR  =  ───────────────────────────────────────────
                    2 × ||p1 - p5||
```

A high MAR (≥ 0.80) indicates potential yawning. However, MAR alone produces false positives (talking, laughing, singing).

**YawnDetector — Temporal State Machine:**

`YawnDetector` filters false yawns by requiring the mouth to remain above the MAR threshold for a minimum duration before confirming a yawn event. It uses three internal states:

| State | Condition |
|---|---|
| `CLOSED` | MAR < threshold |
| `CANDIDATE` | MAR ≥ threshold, duration < `yawn_min_duration` (2.0s) |
| `YAWNING` | MAR ≥ threshold, duration ≥ 2.0s — confirmed yawn |

A `yawn_reset_duration` of 0.3 seconds prevents brief mouth closures (e.g., during a yawn) from resetting the timer prematurely.

---

### 4.5 3D Head Pose Estimation

**File:** `ai-service/src/perception/head_pose.py`

Head pose estimation recovers the driver's head orientation in 3D space (Pitch, Yaw, Roll) relative to the camera. This detects:

| Angle | Direction | Drowsiness Signal |
|---|---|---|
| **Pitch** | Nose pointing down | Head drop — sign of microsleep |
| **Yaw** | Rotating left or right | Road distraction |
| **Roll** | Tilting left or right | Extreme fatigue |

**Algorithm — Perspective-n-Point (PnP) via solvePnP:**

1. **Six key landmarks** extracted from the 478-point MediaPipe mesh:
   - Nose tip (idx 1), Chin (152), Left eye corner (263), Right eye corner (33), Left mouth (287), Right mouth (57)

2. **3D reference face model** (Kazemi & Sullivan, 2014) provides canonical 3D coordinates in mm relative to the nose tip:
   ```
   Nose tip:        [  0.0,    0.0,   0.0]
   Chin:            [  0.0, -330.0, -65.0]
   Left eye corner: [-225.0, 170.0,-135.0]
   ...
   ```

3. **Camera intrinsic matrix** approximated from frame size:
   ```
   focal_length = max(frame_width, frame_height)
   K = [[focal, 0,     cx],
        [0,     focal, cy],
        [0,     0,     1 ]]
   ```

4. **`cv2.solvePnP` (SOLVEPNP_ITERATIVE)** solves for rotation vector `rvec` and translation vector `tvec` given 2D→3D correspondences.

5. **`cv2.Rodrigues`** converts `rvec` → 3×3 rotation matrix `R`.

6. **Euler angles** extracted using ZYX Tait-Bryan decomposition:
   ```
   pitch = arctan2(−R[2,0], sqrt(R[0,0]² + R[1,0]²))
   yaw   = arctan2( R[1,0], R[0,0])
   roll  = arctan2( R[2,1], R[2,2])
   ```

**HeadPoseTracker — Post-Processing Pipeline:**

Raw Euler angles are fed into `HeadPoseTracker` which applies:

1. **Temporal Smoothing** — Moving average over 8 frames (reduces jitter from MediaPipe noise).

2. **Neutral Baseline Calibration** — First 30 frames average to compute the driver's natural resting head angle. This accounts for camera placement angle.

3. **Adaptive Baseline Update** — After calibration, baseline slowly adapts at 0.5% weight:
   ```
   neutral = 0.995 × neutral + 0.005 × current
   ```
   This handles gradual seat posture shifts over long drives.

4. **Dead-Zone Filtering** — Movements within ±12° Yaw, ±10° Pitch, ±10° Roll are treated as NORMAL and suppressed.

5. **Hysteresis State Machine:**
   - **Enter DISTRACTED**: Deviation > 30° Yaw / 22° Pitch / 22° Roll sustained for ≥ 2 seconds.
   - **Exit DISTRACTED**: All angles below 18° Yaw / 14° Pitch / 14° Roll sustained for ≥ 0.8 seconds.
   - This prevents "mirror glance" false positives (brief 0.5–1.2s head turns).

---

### 4.6 Temporal Analysis — PERCLOS & Eye Closure Duration

**File:** `ai-service/src/temporal/temporal_analyzer.py`

**Eye Closure Duration Tracking:**

The `TemporalAnalyzer` tracks continuous eye closure time:

```
Eyes just closed  →  closure_start_time = time.time()
Eyes still closed →  closed_duration = now - closure_start_time
Eyes opened       →  closed_duration = 0.0, reset start
```

**Thresholds:**

| Duration | Classification |
|---|---|
| > 1.5 seconds | DROWSY |
| > 3.0 seconds | MICROSLEEP |

**PERCLOS — Percentage of Eye Closure:**

PERCLOS is the clinical gold standard for drowsiness measurement, validated in multiple peer-reviewed studies. It measures what fraction of time the eyes are substantially closed over a rolling time window.

**Implementation:**

```python
# Rolling 60-second deque of (timestamp, eye_closed_bool) pairs
PERCLOS = (count of True entries / total entries) × 100%
```

Entries older than 60 seconds are automatically expired using `deque.popleft()`.

**Warning thresholds:**
- ≥ 30% PERCLOS → moderate fatigue risk
- ≥ 70% PERCLOS → critical fatigue (saturates the eye risk component)

**Yawn Counting:**

The `TemporalAnalyzer` also maintains a `yawn_count` — incremented once per yawn episode (rising edge of `yawning=True`). Provided as contextual metric.

---

### 4.7 Multi-Modal Fusion Engine

**File:** `ai-service/src/fusion/multimodal_fusion.py`

This is the **primary research contribution** of the DAMS project. Rather than triggering alerts on any single signal independently (which produces frequent false positives), all modalities are fused into a **single unified risk score R ∈ [0, 1]**.

**Fusion Architecture:**

```
EAR + eye_closed + closed_duration + PERCLOS
                    ↓
             eye_risk  [0, 1]    weight: 0.45
                    
MAR + yawning + yawn_open_duration
                    ↓
            yawn_risk  [0, 1]    weight: 0.25

head_state + sustained_deviation + deviation_duration
                    ↓
            head_risk  [0, 1]    weight: 0.20

rolling avg of recent fused_risk values × 1.5
                    ↓
         temporal_drift  [0, 1]  weight: 0.10
                    ↓
    Weighted Fusion → R = Σ(w_i × risk_i) / Σ(w_i)
                    ↓
         alertness_score = 100 × (1 − R)
                    ↓
        Alert Level: NORMAL / MILD / MODERATE / CRITICAL
                    ↓
    Driver State: NORMAL / DROWSY / MICROSLEEP
```

**Fusion Weights (configurable in `thresholds.yaml`):**

| Modality | Weight | Rationale |
|---|---|---|
| Eye (EAR + duration + PERCLOS) | **0.45** | Strongest clinical impairment indicator |
| Yawn (MAR + duration) | **0.25** | Reliable fatigue marker |
| Head Pose | **0.20** | Distraction + microsleep context |
| Temporal Drift | **0.10** | Captures sustained degradation trend |

**Dynamic Weight Renormalisation:**

If a modality is unavailable (e.g., mouth landmarks absent):
```
fused_risk = weighted_sum / total_available_weight
```
Remaining weights are automatically renormalised, preventing any single unavailable signal from biasing results.

**Per-Modality Risk Functions:**

**Eye Risk** (combines three sub-signals):
```
eye_risk = 0.3 × EAR_normalised + 0.5 × duration_risk + 0.2 × perclos_risk

EAR_normalised  = 1 − clamp((EAR − ear_threshold) / (ear_open_baseline − ear_threshold), 0, 1)

duration_risk   = 1.0        if closed_duration ≥ 3.0s (microsleep)
                = 0.5 + 0.5×(duration − 1.5)/(3.0 − 1.5)   if ≥ 1.5s
                = min(0.5, duration/1.5 × 0.5)              otherwise

perclos_risk    = 1.0        if PERCLOS ≥ 70%
                = 0.5 + 0.5×(PERCLOS − 30)/(70 − 30)      if ≥ 30%
                = PERCLOS/30 × 0.5                          otherwise
```

**Yawn Risk:**
```
if yawning=False AND MAR > threshold:
    yawn_risk = min(1.0, yawn_open_duration / yawn_min_duration) × 0.3   [candidate, max 0.3]

if yawning=True (confirmed):
    duration_bonus = min(0.3, yawn_open_duration / 10.0)
    yawn_risk = min(1.0, 0.6 + duration_bonus)   [0.6 to 0.9]

else:
    yawn_risk = 0.0
```

**Head Risk:**
```
if head_state == "NORMAL" or not sustained_deviation:
    head_risk = 0.0
elif head_state == "DISTRACTED":
    head_risk = min(0.50, 0.35 + min(0.15, deviation_duration / 10.0))
```
Head risk is **intentionally capped at 0.50** — it cannot alone drive the system to MICROSLEEP, preventing false emergency triggers from mirror glances.

**Temporal Drift:**
```
temporal_drift = min(1.0, avg(last_60_fused_risk_values) × 1.5)
```
This amplified rolling average captures sustained elevated risk even when instantaneous readings are borderline.

---

### 4.8 Alert Levels & Driver State Classification

**Alert Level Thresholds (from fused risk R):**

| R (Fused Risk) | Level | Label | Meaning |
|---|---|---|---|
| 0.00 – 0.25 | 0 | NORMAL | Driver alert |
| 0.26 – 0.45 | 1 | MILD | Mild inattention — caution |
| 0.46 – 0.65 | 2 | MODERATE | Moderate fatigue |
| 0.66 – 1.00 | 3 | CRITICAL | Critical — imminent hazard |

**Alertness Score:**
```
alertness_score = clamp(round(100 × (1 − R)), 0, 100)
```
Score of 100 = fully alert. Score of 0 = complete impairment.

**Recommended Driver State Decision Hierarchy** (`_recommended_state` method):

The final state decision uses a strict priority hierarchy — clinical signals take precedence over computed scores:

```
Priority 1: eye_closed=True AND closed_duration ≥ 3.0s
            → MICROSLEEP | "DANGER: Microsleep detected! Pull over immediately!"

Priority 2: eye_closed=True AND closed_duration ≥ 1.5s
            → DROWSY | "Warning: Drowsiness detected. Please take a break."

Priority 3: CRITICAL alert level AND (eye_closed OR closed_duration ≥ 1.5s)
            → MICROSLEEP | "DANGER: Critical alertness failure detected!"

Priority 4: MODERATE alert level AND yawning=True
            → DROWSY | "Warning: Fatigue and yawning detected. Take a break soon."

Priority 5: MODERATE alert AND eye impairment present
            → DROWSY | "Warning: Elevated drowsiness indicators."

Priority 6: MODERATE alert AND sustained head deviation, eyes open
            → NORMAL | "Warning: Sustained head distraction detected. Focus on road."

Priority 7: MILD alert AND yawning
            → NORMAL | "Yawning detected. Consider taking a break."

Priority 8: Default
            → NORMAL | (no message)
```

This hierarchy ensures **eye closure duration is always the primary trigger** and head distraction alone can never produce a MICROSLEEP classification.

---

### 4.9 WebSocket Server

**File:** `ai-service/src/network/ai_ws_server.py`

The `AIWebSocketServer` starts a `websockets` server on `ws://0.0.0.0:8001/ws/ai`. The backend connects to this as a persistent client. The server supports multiple connections (for debugging tools, etc.).

**Broadcast payload (every 3rd frame, ~10 FPS):**

```json
{
  "type": "drowsiness",
  "timestamp": "2026-09-29T09:15:00.000Z",
  "state": "DROWSY",
  "driver_status": "DROWSY",
  "drowsiness_percentage": 18.5,
  "perclos": 18.5,
  "alertness_score": 73,
  "alert_label": "MODERATE",
  "fused_risk": 0.271,
  "alert_message": "Warning: Drowsiness detected. Please take a break.",
  "yawning": false,
  "head_state": "NORMAL",
  "microsleep_event": false,
  "ear": 0.195,
  "eye_closed": true,
  "closed_duration": 1.83,
  "mar": 0.42,
  "pitch": 3.1,
  "yaw": -2.4,
  "roll": 1.2,
  "frame_b64": "<Base64-encoded JPEG string>"
}
```

The `frame_b64` field is a **320px-wide, JPEG quality 50%** encoded camera frame. The owner dashboard uses this to render the live camera view.

**Audible Alarm:**

When state is DROWSY or MICROSLEEP, `winsound.Beep()` plays with a 1-second cooldown:
- MICROSLEEP → **2500 Hz** beep
- DROWSY → **1800 Hz** beep

On non-Windows systems (Linux/macOS), a terminal bell `"\a"` is used as fallback.

---

## 5. Module 2 — Backend API Server

### Overview

The Backend is a **FastAPI + SQLAlchemy** application. It is the central coordination hub:
- Manages all persistent data (SQLite / PostgreSQL)
- Receives AI telemetry frames and enriches them
- Hosts the REST API for the dashboard
- Broadcasts live updates to dashboard clients via WebSocket
- Manages the full emergency lifecycle (detection → SMS → response → resolution)

**Entry point:** `backend/app/main.py`

---

### 5.1 FastAPI Application & Lifespan

FastAPI's **lifespan context manager** manages startup/shutdown:

**Startup sequence (in order):**
1. `await init_db()` — SQLAlchemy creates all table schemas (if not exists).
2. `await seed_default_data()` — Seeds default Owner, Vehicle, and active Trip if no data exists.
3. Resolve dangling emergencies — Any `ACTIVE` or `DRIVER_RECOVERED` emergencies from prior crashes are marked `RESOLVED`.
4. Register active `vehicle_id` and `trip_id` with `risk_engine` and `emergency_engine`.
5. Register `AiConnectionState` singleton in database.
6. `asyncio.create_task(ai_ws_client.start())` — Launch AI WebSocket background client.

**Default seeded data (development convenience):**

| Entity | Value |
|---|---|
| Owner | SmartDrive Owner / owner@smartdrive.local / password: `smartdrive123` |
| Vehicle | KA-09-AB-1234 / Toyota Innova Crysta 2023 |
| Trip | ACTIVE / started at Bengaluru (12.9716°N, 77.5946°E) |

**CORS:** `allow_origins=["*"]` (development). JWT stored in `localStorage`, so `allow_credentials=False`.

---

### 5.2 Database Layer

**File:** `backend/app/db/database.py`

SQLAlchemy 2.0 async API with two connection modes:

```python
# Development (default)
DATABASE_URL = "sqlite+aiosqlite:///./smartdrive.db"

# Production
DATABASE_URL = "postgresql+asyncpg://user:pass@host/dbname"
```

**Session factories:**
- `async_session` — for coroutines and background tasks.
- `get_db()` — FastAPI `Depends()` injection for route handlers.

Alembic handles schema migrations (`backend/alembic/`).

---

### 5.3 Data Models (All 9 Tables)

**File:** `backend/app/models/`

#### owners
| Column | Type | Constraints |
|---|---|---|
| id | VARCHAR(36) | PK, UUID |
| name | VARCHAR(100) | NOT NULL |
| email | VARCHAR(255) | UNIQUE, NOT NULL |
| phone | VARCHAR(20) | |
| password_hash | VARCHAR(255) | bcrypt |
| created_at | DATETIME | Auto |
| updated_at | DATETIME | Auto-update |

#### vehicles
| Column | Type | Constraints |
|---|---|---|
| id | VARCHAR(36) | PK, UUID |
| owner_id | VARCHAR(36) | FK → owners.id CASCADE DELETE |
| plate_number | VARCHAR(20) | |
| make | VARCHAR(50) | e.g., "Toyota" |
| model | VARCHAR(100) | e.g., "Innova Crysta" |
| year | INTEGER | |

#### trips
| Column | Type | Notes |
|---|---|---|
| id | VARCHAR(36) | PK |
| vehicle_id | FK | CASCADE DELETE |
| status | VARCHAR(30) | ACTIVE / PAUSED / COMPLETED / EMERGENCY_STOPPED |
| start_time | DATETIME(TZ) | |
| end_time | DATETIME(TZ) | Nullable |
| start_latitude | FLOAT | GPS at trip start |
| start_longitude | FLOAT | |
| end_latitude | FLOAT | Nullable |
| end_longitude | FLOAT | Nullable |
| distance_km | FLOAT | |

#### safety_events
| Column | Type | Notes |
|---|---|---|
| id | VARCHAR(36) | PK |
| trip_id | FK → trips | |
| vehicle_id | FK → vehicles | |
| event_type | VARCHAR(50) | "DROWSY_EVENT" / "MICROSLEEP_EVENT" |
| risk_level | VARCHAR(20) | LOW / MEDIUM / HIGH |
| driver_status | VARCHAR(50) | State string |
| description | TEXT | Human-readable |
| fatigue_level | INTEGER | Numeric fatigue score |
| timestamp | DATETIME(TZ) | Event time |

#### locations
| Column | Type | Notes |
|---|---|---|
| id | VARCHAR(36) | PK |
| vehicle_id | FK | |
| trip_id | FK | |
| latitude | FLOAT | |
| longitude | FLOAT | |
| speed_kmh | FLOAT | |
| timestamp | DATETIME(TZ) | |

#### alerts
| Column | Type | Notes |
|---|---|---|
| id | VARCHAR(36) | PK |
| owner_id | FK → owners | |
| vehicle_id | FK | |
| alert_type | VARCHAR | |
| message | TEXT | |
| is_read | BOOLEAN | |
| timestamp | DATETIME | |

#### emergency_events
| Column | Type | Notes |
|---|---|---|
| id | VARCHAR(36) | PK |
| trip_id | FK → trips | CASCADE |
| vehicle_id | FK → vehicles | CASCADE |
| owner_id | FK → owners | SET NULL on delete |
| emergency_type | VARCHAR(50) | "AUTO_DROWSINESS" or "DRIVER_EMERGENCY" |
| status | VARCHAR(30) | **State machine** — see §7 |
| trigger_source | VARCHAR(20) | "AUTO_DROWSINESS" or "MANUAL" |
| latitude | FLOAT | GPS at trigger |
| longitude | FLOAT | |
| place_name | VARCHAR(200) | e.g., "Ashokanagar, Bengaluru" |
| microsleep_count | INTEGER | Microsleep events at trigger |
| drowsiness_percentage | FLOAT | PERCLOS at trigger |
| detected_at | DATETIME(TZ) | When first detected |
| triggered_at | DATETIME(TZ) | When emergency was created |
| response_source | VARCHAR(20) | "SMS" or "MANUAL" |
| assistance_response_status | VARCHAR | "ACCEPTED" or "REJECTED" |
| response_message | TEXT | Raw SMS reply text |
| responded_at | DATETIME(TZ) | |
| cancelled_at | DATETIME(TZ) | |
| cancelled_reason | TEXT | |
| resolved_at | DATETIME(TZ) | |

#### highway_assistances
| Column | Type | Notes |
|---|---|---|
| id | VARCHAR(36) | PK |
| emergency_id | FK → emergency_events | |
| assistance_name | VARCHAR | Nearest toll plaza name |
| status | VARCHAR | REQUESTED / ACCEPTED / REJECTED |
| latitude | FLOAT | Toll plaza GPS |
| longitude | FLOAT | |
| distance_km | FLOAT | Distance from vehicle |
| highway | VARCHAR | e.g., "NH-48" |

#### emergency_sms_logs
| Column | Type | Notes |
|---|---|---|
| id | VARCHAR(36) | PK |
| emergency_id | FK → emergency_events | |
| sms_status | VARCHAR | SENT / FAILED / PENDING |
| assistance_phone_number | VARCHAR | Target number |
| message_body | TEXT | Full SMS text |
| twilio_sid | VARCHAR | Twilio message SID |
| sent_at | DATETIME(TZ) | |
| assistance_response_message | TEXT | Inbound reply text |
| assistance_responded_at | DATETIME(TZ) | When reply received |

#### ai_connection_states
| Column | Type | Notes |
|---|---|---|
| id | VARCHAR(36) | PK |
| status | VARCHAR | CONNECTED / DISCONNECTED / RECONNECTING |
| last_seen | DATETIME(TZ) | Last heartbeat |

---

### 5.4 REST API Endpoints

All prefixed with `/api/v1/`:

**Owners** (`/owners/`)
| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/` | No | Register new owner |
| POST | `/login` | No | Login → JWT token |
| GET | `/me` | JWT | Get current owner profile |

**Vehicles** (`/vehicles/`)
| Method | Path | Description |
|---|---|---|
| POST | `/` | Register vehicle |
| GET | `/{id}` | Get vehicle details |
| GET | `/owner/{owner_id}` | List owner's vehicles |

**Trips** (`/trips/`)
| Method | Path | Description |
|---|---|---|
| POST | `/` | Start new trip |
| GET | `/active/{vehicle_id}` | Get active trip |
| PATCH | `/{id}/end` | End a trip |

**Safety** (`/safety/`)
| Method | Path | Description |
|---|---|---|
| GET | `/events` | List all events (filters: vehicle_id, limit) |
| GET | `/events/{vehicle_id}` | Events for a vehicle |
| POST | `/events` | Create event |

**Locations** (`/locations/`)
| Method | Path | Description |
|---|---|---|
| POST | `/update` | Update GPS location |
| GET | `/latest/{vehicle_id}` | Latest location |
| GET | `/history/{vehicle_id}` | Location history |

**Emergency** (`/emergency/`)
| Method | Path | Description |
|---|---|---|
| POST | `/trigger` | Manual SOS trigger |
| GET | `/active/{vehicle_id}` | Get active emergency or null |
| GET | `/history/{vehicle_id}` | Emergency history |
| POST | `/{id}/respond` | Record manual assistance response |
| POST | `/{id}/cancel` | Driver cancel after recovery |
| PUT | `/{id}/resolve` | Force-resolve |
| POST | `/` | Low-level create |

**Dashboard** (`/dashboard/`)
| Method | Path | Description |
|---|---|---|
| GET | `/state` | Aggregated live snapshot (drowsiness + vehicle + trip + location + events) |

**AI** (`/ai/`)
| Method | Path | Description |
|---|---|---|
| GET | `/status` | AI WebSocket connection status |

**Twilio** (`/webhooks/twilio/`)
| Method | Path | Description |
|---|---|---|
| POST | `/incoming` | Inbound SMS reply from highway assistance |
| POST | `/status` | Twilio delivery status callback |

**System**
| Method | Path | Description |
|---|---|---|
| GET | `/health` | Health check with AI connection status |
| GET | `/api-test` | Connectivity test |

---

### 5.5 WebSocket Gateway

**Files:** `backend/app/websocket/`

Two WebSocket endpoints:

**Driver WebSocket** — `ws://[host]:8000/ws/drowsiness`
- Sends initial dashboard state snapshot on connect.
- Streams live `drowsiness_update` JSON frames.
- Sends active emergency payload on connect if one exists.

**Owner WebSocket** — `ws://[host]:8000/ws/owner/{owner_id}`
- Primary channel for the owner dashboard.
- Receives: drowsiness updates, emergency events, SMS responses.

**ConnectionManager** (`connection_manager.py`):
- `broadcast_to_all(data)` — all connected sockets.
- `broadcast_to_all_owners(data)` — owner sockets only.
- Handles graceful disconnect via `WebSocketDisconnect` exception.

---

### 5.6 AI WebSocket Client

**File:** `backend/app/ai_client/ai_ws_client.py`

`AIWebSocketClient` runs as a persistent background `asyncio` task:

1. Connects to `ws://[AI_SERVER_HOST]:[AI_SERVER_PORT]/ws/ai`.
2. Receives JSON drowsiness frames.
3. Caches latest frame: `ai_ws_client.latest_drowsiness`.
4. Calls `risk_engine.process_ai_event(data)`.
5. Broadcasts enriched payload to all dashboard WebSockets.
6. Updates `AiConnectionState` DB record on every frame.

**Reconnection Strategy (exponential backoff):**
- Disconnect detected → wait `2s` → retry.
- Still failing → `5s → 10s → 20s → 20s → ...`
- Controlled by `AI_RECONNECT_BACKOFF_SECONDS=2,5,10,20`.

**Heartbeat Detection:**
- If no frame received for `AI_HEARTBEAT_TIMEOUT_SECONDS` (8s) → mark disconnected → reconnect.

---

### 5.7 Risk Engine — Safety State Machine

**File:** `backend/app/risk_engine/state_machine.py`

The `SafetyStateMachine` (singleton `risk_engine`) processes every AI frame:

1. Extract `state` from payload (`NORMAL` / `DROWSY` / `MICROSLEEP`).
2. Detect **state transitions** by comparing to `_previous_state`.
3. On transition to DROWSY or MICROSLEEP → asynchronously persist `SafetyEvent` to DB.
4. Maintain in-memory list of last 20 state transitions (`_recent_events`).
5. Delegate to `emergency_engine.on_ai_event()` (background task).
6. Return enriched telemetry payload with added `risk_level` and `recent_events`.

**Risk Map:**

| AI State | Risk Level | Description |
|---|---|---|
| NORMAL | LOW | Normal monitoring |
| DROWSY | MEDIUM | Warning — driver attention needed |
| MICROSLEEP | HIGH | Immediate action required |

**Duplicate Prevention:** Safety events are only persisted on *state transitions* — not for every frame while in a sustained state. This prevents database spam.

---

### 5.8 Emergency Engine

**File:** `backend/app/risk_engine/emergency_engine.py`

The `EmergencyEngine` singleton (in-memory state) manages automatic emergency triggering.

**Primary Trigger Rule:**
```
microsleep_count >= 2  →  Automatic Emergency Triggered
```

The counter tracks **separate microsleep episodes** (transitions INTO MICROSLEEP state), not frames.

**Internal State Variables:**
```python
_previous_state: str           # Last known driver state
_microsleep_count: int         # Separate microsleep event counter
_active_emergency_id: str|None # UUID of active emergency
_active_emergency_status: str  # Mirrors DB status
_recovery_start_time: float    # Monotonic time when NORMAL began
_cooldown_until: float         # No new emergency before this time
```

**Frame Processing Logic:**
```
1. state transitions TO "MICROSLEEP" (was not MICROSLEEP before)?
   → _microsleep_count += 1

2. _microsleep_count >= 2 AND no active emergency AND not in cooldown?
   → _active_emergency_status = "TRIGGERING"  # prevents double-trigger
   → asyncio.create_task(emergency_service.create_auto_emergency())

3. Emergency ACTIVE AND state == "NORMAL" for >= 10s AND drowsiness <= 50%?
   → asyncio.create_task(emergency_service.mark_driver_recovered())

4. Emergency DRIVER_RECOVERED AND state becomes DROWSY/MICROSLEEP?
   → Revert to ACTIVE
   → asyncio.create_task(broadcast EMERGENCY_UPDATED)

5. After CANCELLED or RESOLVED:
   → _cooldown_until = now + 60 seconds
   → _microsleep_count = 0
```

---

### 5.9 SMS Service (Twilio Integration)

**File:** `backend/app/services/sms_service.py`

**Outbound SMS:**

When `create_auto_emergency()` runs, it schedules `sms_service.send_emergency_alert(emergency_id)` as a background task:

1. Fetch emergency + vehicle + HighwayAssistance from DB.
2. Compose structured SMS:
```
SMARTDRIVE GUARDIAN — EMERGENCY ALERT
Vehicle: KA-09-AB-1234 (Toyota Innova Crysta)
Driver Status: SLEEPING (Critical)
Location: 12.971600, 77.594600
Maps: https://maps.google.com/?q=12.9716,77.5946

Two separate microsleep events detected.
Drowsiness: 35.2%

Nearest Assistance: Kengeri Toll Plaza (NICE Road) — 8.3 km away

Reply ACCEPT <CODE> to accept this emergency
Reply REJECT <CODE> to reject

Emergency Code: AB12CD34
Time: 2026-09-29T09:15:00Z
```
3. `twilio_client.messages.create(body=sms, from_=TWILIO_PHONE, to=TOLL_PHONE)`.
4. Create `EmergencySmsLog` record with Twilio `message_sid`.

**Inbound SMS Webhook** (`/api/v1/webhooks/twilio/incoming`):

1. Twilio sends `POST` with form fields: `From`, `Body`, `MessageSid`.
2. Handler checks `From` matches last 10 digits of `TOLL_ASSISTANCE_PHONE_NUMBER`.
3. Parses `Body` for `ACCEPT` or `REJECT` keyword.
4. Optionally extracts 8-char short code from message body.
5. Calls `emergency_service.respond_to_emergency(emergency_id, action, message)`.
6. Returns TwiML `<Response/>` acknowledgement to Twilio.

---

## 6. Module 3 — Owner Dashboard (Frontend)

**Directory:** `frontend/owner-dashboard/`
**Technology:** React 19 + TypeScript 6 + Vite 8 + Leaflet.js 1.9

The Owner Dashboard is a single-page application (SPA) providing real-time fleet safety monitoring. All state is driven by WebSocket events from the backend, with a REST polling fallback every 10 seconds.

**Main file:** `src/App.tsx` (2,051 lines — monolithic SPA)

---

### 6.1 Navigation Tabs

**Dashboard Tab** (primary view):
- Driver Status Card: AWAKE (green) / DROWSY (amber) / SLEEPING (red)
- Alertness Score gauge (0–100, from multi-modal fusion)
- Drowsiness % bar (PERCLOS)
- Head State indicator (NORMAL / DISTRACTED)
- Alert Level badge (NORMAL / MILD / MODERATE / CRITICAL)
- Live camera feed (Base64 JPEG stream)
- GPS map (Leaflet + OpenStreetMap)
- Vehicle info, owner info, trip stats
- Recent safety events list

**Trip Tab:**
- Trip status, start time, elapsed duration
- GPS coordinates
- Live speed readout
- Distance covered

**History Tab:**
- Safety event history (DROWSY / MICROSLEEP with timestamps)
- Emergency event history

**Emergency Tab:**
- Active emergency panel (conditional)
- Manual SOS trigger button
- SMS status and response display

---

### 6.2 Real-Time WebSocket Connection

Connects to `ws://[hostname]:8000/ws/owner/default` on page load.

**Reconnection:** Automatic, 3-second delay on disconnect.

**Handled WebSocket event types:**

| Event `type` | Dashboard Action |
|---|---|
| `drowsiness_update` | Update status card, alertness meter, PERCLOS |
| `EMERGENCY_TRIGGERED` | Show emergency panel (red) |
| `DRIVER_RECOVERED` | Update panel to amber recovery state |
| `ASSISTANCE_RESPONSE` | Show SMS response (green banner) |
| `EMERGENCY_CANCELLED` | Clear emergency panel |
| `EMERGENCY_RESOLVED` | Mark resolved |
| `EMERGENCY_UPDATED` | Sync any state change |
| `ai_connection` | Show AI connection badge |
| `initial_state` | Full state sync on connect |

---

### 6.3 Emergency Panel States

**ACTIVE** → Red banner:
- "EMERGENCY ACTIVE — Driver is SLEEPING"
- Microsleep count, drowsiness %, trigger timestamp
- Nearest toll plaza name + distance
- SMS sent timestamp and Twilio status

**DRIVER_RECOVERED** → Amber banner:
- "Driver Recovered — Monitoring for Stability"
- Cancel Emergency button (visible when assistance hasn't responded)
- 10-second stability monitoring countdown

**ASSISTANCE_RESPONDED** → Green banner:
- "Assistance Has Responded"
- ACCEPTED or REJECTED indicator
- Raw SMS reply text
- Response timestamp

**CANCELLED** → Gray panel:
- Cancel reason
- Cancel timestamp

---

### 6.4 Live Camera Feed

The `frame_b64` field from AI WebSocket payloads is decoded directly in the browser:

```javascript
// Set as img src — browser decodes JPEG automatically
setLiveFrame(`data:image/jpeg;base64,${data.frame_b64}`)
```

Updates at ~10 FPS (every 3rd camera frame at 30 FPS). Image is 320px wide, JPEG quality 50% for bandwidth efficiency.

---

### 6.5 GPS Map (Leaflet.js)

Interactive map using Leaflet 1.9.4 with OpenStreetMap tiles (no API key required).

**Markers:**
- Blue vehicle marker at latest GPS coordinates
- Red emergency marker when emergency active
- Orange toll plaza marker for nearest assistance

**Behavior:**
- Map pans to follow vehicle on location update
- When no GPS: centered on Bengaluru (12.9716°N, 77.5946°E)
- Coordinates sourced from WebSocket location events + REST polling

---

## 7. Emergency Escalation System — Full Lifecycle

### 7.1 Emergency State Machine

```
                  microsleep_count >= 2
                  + not in cooldown
                  + no active emergency
NO_ACTIVE ─────────────────────────────────────► ACTIVE
                                                    │
                        ┌───────────────────────────┤
                        │                           │
                driver stable 10s             assistance SMS
                (NORMAL, drowsiness ≤ 50%)    reply received
                        │                           │
                        ▼                           ▼
                 DRIVER_RECOVERED          ASSISTANCE_RESPONDED
                        │                           │
              ┌─────────┴────────┐           (auto-resolve
              │                  │            or manual)
          SMS reply          driver cancels        │
          arrives            (if no SMS reply)     ▼
              │                  │             RESOLVED
              ▼                  ▼
     ASSISTANCE_RESPONDED    CANCELLED
              │                  │
         RESOLVED           60s cooldown
                                 │
                             NO_ACTIVE
```

### 7.2 Full 7-Step Emergency Flow

**Step 1 — First Microsleep:**
- AI: state transitions to MICROSLEEP (closed_duration ≥ 3.0s).
- Payload: `microsleep_event: true`.
- EmergencyEngine: `_microsleep_count = 1`.
- Dashboard: status card turns red (SLEEPING).

**Step 2 — Second Microsleep (Trigger):**
- AI: new state transition to MICROSLEEP.
- EmergencyEngine: `_microsleep_count = 2 → TRIGGER`.
- `_active_emergency_status = "TRIGGERING"` (race condition guard).

**Step 3 — Create Auto Emergency:**

`EmergencyService.create_auto_emergency()` (background task):
1. Query latest GPS location (fallback: seeded Bengaluru coordinates).
2. Query all `HighwayAssistance` toll plazas, compute Haversine distance to each.
3. Select nearest toll plaza.
4. `INSERT INTO emergency_events (status="ACTIVE", ...)`.
5. `INSERT INTO highway_assistances (status="REQUESTED", ...)`.
6. WebSocket broadcast: `EMERGENCY_TRIGGERED` to all clients.
7. Schedule: `asyncio.create_task(sms_service.send_emergency_alert(emergency_id))`.

**Step 4 — SMS Dispatched:**
1. Compose formatted SMS with vehicle info, GPS, Google Maps link, toll plaza name + distance, short emergency code.
2. `twilio_client.messages.create(body=..., from_=..., to=...)`.
3. `INSERT INTO emergency_sms_logs (status="SENT", twilio_sid=...)`.

**Step 5 — Driver Recovery Monitoring:**
- EmergencyEngine polls state on each frame.
- If NORMAL for 10 continuous seconds AND drowsiness ≤ 50%:
  - `EmergencyService.mark_driver_recovered()`.
  - DB: `UPDATE emergency_events SET status="DRIVER_RECOVERED"`.
  - WebSocket: `DRIVER_RECOVERED` broadcast.

**Step 6A — Assistance Responds (Happy Path):**
- Highway assistance replies via SMS: `"ACCEPT AB12CD34"`.
- Twilio webhook → `POST /api/v1/webhooks/twilio/incoming`.
- Handler: parse action + short code from body.
- `EmergencyService.respond_to_emergency(id, "ACCEPT", reply_text)`.
- DB: `UPDATE emergency_events SET status="ASSISTANCE_RESPONDED"`.
- DB: `UPDATE emergency_sms_logs SET assistance_response_message=...`.
- WebSocket: `ASSISTANCE_RESPONSE` broadcast.

**Step 6B — Driver Cancels:**
- Driver/owner presses Cancel on dashboard.
- `POST /api/v1/emergency/{id}/cancel` with reason.
- DB: `UPDATE status="CANCELLED"`.
- EmergencyEngine: start 60-second cooldown.

**Step 7 — Cooldown:**
- `EmergencyEngine._cooldown_until = now + 60s`.
- `_microsleep_count = 0`.
- No new automatic emergency can fire during cooldown.

### 7.3 Toll Plaza Reference Database

15 real toll plazas around Bengaluru (NH-44, NH-48, NH-75, NICE Road, Hosur Road):

| Toll Plaza | Highway | Approx. Location |
|---|---|---|
| Tumkur Toll Plaza | NH-48 | Tumkur direction, ~40km from BLR |
| Nelamangala Toll Plaza | NH-48 | Nelamangala, ~30km |
| Kengeri Toll Plaza | NICE Road | SW Bengaluru |
| Hoskote Toll Plaza | NH-75 | East Bengaluru |
| Yelahanka Toll Plaza | NH-44 | North Bengaluru |
| Electronic City Toll | Hosur Road | South Bengaluru |
| *(9 more)* | Various NHs | Various directions |

**Haversine Formula:**
```
a = sin²(Δφ/2) + cos(φ₁)·cos(φ₂)·sin²(Δλ/2)
d = 2·R·arctan2(√a, √(1−a))        R = 6371.0 km
```

---

## 8. Communication Architecture & Data Flows

### 8.1 Normal Operation Flow

```
[Camera]
  │ 30 FPS
  ▼
[AI Service: OpenCV + MediaPipe + Fusion]
  │ JSON frame + Base64 JPEG @ ~10 FPS
  ▼
[AI WebSocket Server :8001]
  │ Persistent WebSocket (LAN)
  ▼
[Backend: AIWebSocketClient]
  │ cache latest_drowsiness
  ▼
[risk_engine.process_ai_event()]
  ├─ State change? → INSERT SafetyEvent (async DB)
  ├─ emergency_engine.on_ai_event() (async)
  └─ Enrich: add risk_level, recent_events
  │
  ▼
[WebSocket ConnectionManager]
  ├─ broadcast_to_all_owners() → Owner Dashboard WebSocket
  └─ broadcast_to_all() → Driver WebSocket
  │
  ▼
[Owner Dashboard Browser]
  └─ Update: status card, alertness bar, camera feed, events list
```

### 8.2 Emergency SMS Flow

```
[AI Service]
  │ microsleep_event: true (2nd episode)
  ▼
[EmergencyEngine] → microsleep_count = 2 → TRIGGER
  ▼
[EmergencyService.create_auto_emergency()]
  ├─ DB: INSERT emergency_events (status=ACTIVE)
  ├─ DB: INSERT highway_assistances
  ├─ WS: broadcast EMERGENCY_TRIGGERED
  └─ Task: SmsService.send_emergency_alert()
              │
              ▼
       [Twilio REST API] → SMS → TOLL_ASSISTANCE_PHONE (+91861...)
              │
              ▼ (highway operator reads and replies)
       "ACCEPT AB12CD34" SMS reply
              │
              ▼
       [Twilio Webhook] → POST /api/v1/webhooks/twilio/incoming
              │
              ▼
       [Backend TwilioRoutes]
              │ Parse: ACCEPT + short code
              ▼
       [EmergencyService.respond_to_emergency()]
              ├─ DB: UPDATE emergency_events → ASSISTANCE_RESPONDED
              ├─ DB: UPDATE emergency_sms_logs → response details
              └─ WS: broadcast ASSISTANCE_RESPONSE
                          │
                          ▼
              [Owner Dashboard] → Show green response panel
```

### 8.3 Key WebSocket Payloads

**Drowsiness Update (Backend → Dashboard):**
```json
{
  "type": "drowsiness_update",
  "state": "DROWSY",
  "risk_level": "MEDIUM",
  "alert_message": "Warning: Drowsiness detected.",
  "state_changed": true,
  "ear": 0.195,
  "eye_closed": true,
  "closed_duration": 1.83,
  "perclos": 18.5,
  "alertness_score": 73,
  "fused_risk": 0.271,
  "alert_label": "MODERATE",
  "head_state": "NORMAL",
  "recent_events": [...]
}
```

**Emergency Triggered (Backend → Dashboard):**
```json
{
  "type": "EMERGENCY_TRIGGERED",
  "emergency_id": "uuid-...",
  "status": "ACTIVE",
  "microsleep_count": 2,
  "drowsiness_percentage": 35.2,
  "latitude": 12.9716,
  "longitude": 77.5946,
  "place_name": "Ashokanagar, Bengaluru",
  "assistance_name": "Kengeri Toll Plaza",
  "assistance_distance_km": 8.3,
  "triggered_at": "2026-09-29T09:15:00Z"
}
```

---

## 9. Algorithms & Mathematical Formulas

### 9.1 Eye Aspect Ratio (EAR)

```
         ||p2 - p6|| + ||p3 - p5||
EAR  =  ───────────────────────────
              2 × ||p1 - p4||

||pi - pj|| = √((xi-xj)² + (yi-yj)²)     [Euclidean distance]

EAR_final = (EAR_left + EAR_right) / 2
```

### 9.2 Mouth Aspect Ratio (MAR)

```
         ||p2-p8|| + ||p3-p7|| + ||p4-p6||
MAR  =  ───────────────────────────────────
                  2 × ||p1-p5||
```

### 9.3 PERCLOS

```
PERCLOS(t) = [Σ eye_closed_frame for frame ∈ window(t)] / [total_frames in window(t)] × 100

window(t) = all frames captured in [t − 60s, t]
```

### 9.4 3D Head Pose — solvePnP

The Perspective-n-Point problem:
```
Given:  N 3D world points X_i  and N 2D image points x_i
Find:   R (rotation), t (translation)  such that:

    x_i = K × [R | t] × X_i

where K = camera intrinsic matrix = [[f, 0, cx], [0, f, cy], [0, 0, 1]]
      f  = focal_length ≈ max(frame_width, frame_height)
```

Rodrigues rotation vector → matrix:
```
R = I + sin(θ)/θ × [r]× + (1−cos(θ))/θ² × [r]×²
where r = rotation vector, [r]× = skew-symmetric matrix, θ = ||r||
```

Euler angles (ZYX Tait-Bryan):
```
pitch = arctan2(−R[2,0], √(R[0,0]² + R[1,0]²))   [degrees]
yaw   = arctan2( R[1,0],  R[0,0])
roll  = arctan2( R[2,1],  R[2,2])
```

### 9.5 Haversine Formula (GPS Distance)

```
Δφ = φ₂ − φ₁   (latitude difference in radians)
Δλ = λ₂ − λ₁   (longitude difference in radians)

a = sin²(Δφ/2) + cos(φ₁) × cos(φ₂) × sin²(Δλ/2)
c = 2 × arctan2(√a, √(1−a))
d = R × c       where R = 6371.0 km (Earth mean radius)
```

### 9.6 Multi-Modal Fusion

```
R = [w_eye·eye_risk + w_yawn·yawn_risk + w_head·head_risk + w_temp·temporal_drift]
    ─────────────────────────────────────────────────────────────────────────────
    [w_eye + w_yawn + w_head + w_temp]   ← only available modalities included

Default weights: w_eye=0.45, w_yawn=0.25, w_head=0.20, w_temp=0.10
```

### 9.7 Eye Risk Sub-Formula

```
eye_risk = 0.3·EAR_norm + 0.5·dur_risk + 0.2·perclos_risk

EAR_norm = 1 − clamp((EAR − 0.20) / (0.35 − 0.20), 0, 1)

dur_risk:
  ≥ 3.0s → 1.0
  ≥ 1.5s → 0.5 + 0.5·(dur−1.5)/1.5
  else   → min(0.5, dur/1.5 · 0.5)

perclos_risk:
  ≥ 70% → 1.0
  ≥ 30% → 0.5 + 0.5·(perclos−30)/40
  else  → perclos/30 · 0.5
```

### 9.8 Temporal Drift

```
temporal_drift = min(1.0, mean(last_60_fused_risk_values) × 1.5)
```

### 9.9 Alertness Score

```
alertness_score = clamp(round(100 × (1 − R)), 0, 100)
```

---

## 10. Database Schema & Entity Relationships

```
owners (1)──────────────── (N) vehicles
                                  │
                     ┌────────────┼────────────────┐
                     │            │                 │
                  (N) trips     (N) locations    (N) alerts
                     │
         ┌───────────┼───────────────┐
         │           │               │
  (N) safety_events  (N) locations  (N) emergency_events
                                          │
                     ┌────────────────────┤
                     │                    │
           (1) highway_assistances (N) emergency_sms_logs

Cascade Rules:
  vehicles → trips (CASCADE DELETE)
  vehicles → safety_events (CASCADE DELETE)
  trips → emergency_events (CASCADE DELETE)
  owners → emergency_events (SET NULL)

ai_connection_states: standalone singleton table (1 row)
```

---

## 11. Configuration & Environment Variables

### 11.1 Backend `.env`

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite+aiosqlite:///./smartdrive.db` | Async DB URL |
| `DATABASE_URL_SYNC` | `sqlite:///./smartdrive.db` | Sync DB (Alembic) |
| `AI_SERVER_HOST` | `127.0.0.1` | AI service IP |
| `AI_SERVER_PORT` | `8001` | AI WebSocket port |
| `AI_HEARTBEAT_TIMEOUT_SECONDS` | `8` | Seconds before reconnect |
| `AI_RECONNECT_BACKOFF_SECONDS` | `2,5,10,20` | Backoff ladder (seconds) |
| `BACKEND_HOST` | `0.0.0.0` | Backend bind address |
| `BACKEND_PORT` | `8000` | Backend HTTP/WS port |
| `SECRET_KEY` | (dev key) | JWT signing key |
| `CORS_ORIGINS` | `http://localhost:5173,...` | Allowed CORS origins |
| `EMERGENCY_COOLDOWN_SECONDS` | `60` | Post-emergency cooldown |
| `RECOVERY_CONFIRMATION_SECONDS` | `10` | Stable NORMAL before "recovered" |
| `TWILIO_ACCOUNT_SID` | (configured) | Twilio credentials |
| `TWILIO_AUTH_TOKEN` | (configured) | Twilio auth token |
| `TWILIO_PHONE_NUMBER` | `+17372508034` | Twilio sender number |
| `TOLL_ASSISTANCE_PHONE_NUMBER` | `+918618904572` | Target assistance number |
| `TWILIO_STATUS_CALLBACK_URL` | (ngrok URL) | SMS delivery callback |
| `TWILIO_WEBHOOK_VALIDATE_SIGNATURE` | `false` | Twilio sig verification |

### 11.2 AI Service Configuration

Controlled via environment + `models/thresholds.yaml`:

**Key `.env` variables:**
| Variable | Default | Description |
|---|---|---|
| `CAMERA_INDEX` | `0` | Webcam device index |
| `CAMERA_WIDTH` | `640` | Capture width |
| `CAMERA_HEIGHT` | `480` | Capture height |
| `CAMERA_FPS` | `30` | Target FPS |
| `AI_SERVER_HOST` | `0.0.0.0` | AI WS bind address |
| `AI_SERVER_PORT` | `8001` | AI WS port |

### 11.3 `thresholds.yaml` (AI Detection Thresholds)

```yaml
eye_state:
  ear_threshold: 0.20         # EAR below this = eyes closed
  ear_open_baseline: 0.35     # Typical fully-open EAR

drowsiness:
  drowsy_time: 1.5            # Seconds closed → DROWSY
  microsleep_time: 3.0        # Seconds closed → MICROSLEEP
  perclos_window_seconds: 60  # Rolling window
  perclos_warning: 30.0       # % trigger for moderate risk
  perclos_critical: 70.0      # % trigger for high risk

mouth_state:
  mar_threshold: 0.80         # MAR above this = candidate yawn
  yawn_min_duration: 2.0      # Seconds above MAR = confirmed yawn
  yawn_reset_duration: 0.3    # Brief closure before reset

head_pose:
  enter_yaw_threshold: 30.0   # Degrees before distraction
  exit_yaw_threshold: 18.0    # Degrees to return NORMAL
  enter_pitch_threshold: 22.0
  exit_pitch_threshold: 14.0
  enter_roll_threshold: 22.0
  exit_roll_threshold: 14.0
  yaw_deadzone: 12.0          # Ignored movement zone
  pitch_deadzone: 10.0
  roll_deadzone: 10.0
  deviation_min_duration: 2.0  # Seconds before DISTRACTED
  exit_duration: 0.8           # Seconds below threshold to exit
  smoothing_window_frames: 8   # Moving average window
  calibration_frames: 30       # Baseline calibration frames

fusion:
  eye_weight: 0.45
  yawn_weight: 0.25
  head_pose_weight: 0.20
  temporal_weight: 0.10

alert_levels:
  normal:   { max_risk: 0.25 }
  mild:     { max_risk: 0.45 }
  moderate: { max_risk: 0.65 }
  # > 0.65 → CRITICAL
```

---

## 12. Deployment Architecture

### 12.1 Single-Laptop Development

All services on one machine. AI connects to backend via `localhost`.

```powershell
# Terminal 1 — Backend
cd backend
.\\venv\\Scripts\\activate
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

# Terminal 2 — AI Service
cd ai-service
python -m src.main

# Terminal 3 — Owner Dashboard
cd frontend\\owner-dashboard
npm run dev
```

Access: `http://localhost:5173` (or 5174/5175/5176 if port taken)

### 12.2 Two-Laptop LAN Deployment

**Laptop 1 (AI + webcam, in vehicle):**
```powershell
cd ai-service
python -m src.main
# Listens on ws://0.0.0.0:8001 — accessible on LAN
# Note LAN IP: ipconfig → e.g. 192.168.1.105
```

**Laptop 2 (Fleet operator, backend + dashboard):**
```env
# backend/.env
AI_SERVER_HOST=192.168.1.105
AI_SERVER_PORT=8001
```
```powershell
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
cd frontend\\owner-dashboard && npm run dev
```

### 12.3 Twilio/ngrok Webhook Setup

Required for inbound SMS replies from highway assistance.

```powershell
# Install ngrok
winget install --id Ngrok.Ngrok

# Authenticate
ngrok config add-authtoken YOUR_TOKEN_HERE

# Start tunnel (backend must be running on 8000)
ngrok http 8000
```

Copy HTTPS URL (e.g., `https://abc123.ngrok-free.app`) and:
1. Set in `backend/.env`:
   ```
   TWILIO_STATUS_CALLBACK_URL=https://abc123.ngrok-free.app/api/v1/webhooks/twilio/status
   ```
2. In Twilio Console → Phone Numbers → Your number → Messaging:
   - Set **When a message comes in** webhook to:
     `https://abc123.ngrok-free.app/api/v1/webhooks/twilio/incoming`
   - Method: `HTTP POST`

### 12.4 Docker Deployment

```yaml
# docker-compose.yml (excerpt)
services:
  backend:
    build: ./backend
    ports:
      - "8000:8000"
    env_file: ./backend/.env
    depends_on:
      - postgres

  frontend:
    build: ./frontend/owner-dashboard
    ports:
      - "80:80"

  postgres:
    image: postgres:15
    environment:
      POSTGRES_DB: smartdrive
      POSTGRES_USER: smartdrive
      POSTGRES_PASSWORD: secret
```

```yaml
# docker-compose.ai.yml (Laptop 1 only)
services:
  ai-service:
    build: ./ai-service
    devices:
      - /dev/video0:/dev/video0   # Pass webcam into container
    ports:
      - "8001:8001"
    env_file: ./ai-service/.env
```

---

## 13. API Reference — All Endpoints

### Dashboard Endpoint Response Schema

**GET `/api/v1/dashboard/state`** — Returns:
```json
{
  "drowsiness": {
    "state": "NORMAL",
    "risk_level": "LOW",
    "perclos": 4.2,
    "ear": 0.312,
    "eye_closed": false,
    "yawning": false,
    "alert_message": "Driver Alert",
    "timestamp": "2026-09-29T09:15:00.000Z"
  },
  "vehicle": {
    "id": "uuid",
    "plate_number": "KA-09-AB-1234",
    "make": "Toyota",
    "model": "Innova Crysta",
    "year": 2023
  },
  "owner": {
    "id": "uuid",
    "name": "SmartDrive Owner",
    "email": "owner@smartdrive.local",
    "phone": "+91-9876543210"
  },
  "trip": {
    "id": "uuid",
    "status": "ACTIVE",
    "start_time": "2026-09-29T08:00:00Z",
    "duration_seconds": 4500,
    "distance_km": 0.0,
    "start_latitude": 12.9716,
    "start_longitude": 77.5946
  },
  "location": {
    "latitude": 12.9716,
    "longitude": 77.5946,
    "speed_kmh": 0.0,
    "timestamp": "2026-09-29T09:14:00Z",
    "gps_available": false
  },
  "safety_events": [
    {
      "timestamp": "...",
      "state": "DROWSY",
      "risk_level": "MEDIUM",
      "description": "Driver Attention Required"
    }
  ],
  "server_time": "2026-09-29T09:15:30Z"
}
```

### Health Check Response

**GET `/health`:**
```json
{
  "status": "healthy",
  "service": "SmartDrive Guardian Backend",
  "version": "2.0.0",
  "ai_connection": "CONNECTED"
}
```

---

## 14. Security Architecture

### 14.1 Password Hashing

bcrypt via `passlib`:
```python
from passlib.context import CryptContext
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
hashed = pwd_context.hash(plain_password)        # Store this
valid  = pwd_context.verify(plain_password, hashed)  # Verify on login
```
bcrypt uses adaptive cost factor — work factor increases with hardware to resist brute force.

### 14.2 JWT Authentication

```python
from jose import jwt, JWTError
token = jwt.encode(
    {"sub": owner_id, "exp": datetime.utcnow() + timedelta(hours=24)},
    SECRET_KEY,
    algorithm="HS256"
)
```

Token is passed as `Authorization: Bearer <token>` header. Secret key from `SECRET_KEY` env var — must be a random, secret string in production.

### 14.3 CORS

Development: `allow_origins=["*"]` (open).

Production recommendation:
```python
app.add_middleware(CORSMiddleware,
    allow_origins=["https://dashboard.yourdomain.com"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH"],
    allow_headers=["Authorization", "Content-Type"])
```

### 14.4 Twilio Signature Validation

In production, set `TWILIO_WEBHOOK_VALIDATE_SIGNATURE=true`. The backend then verifies the `X-Twilio-Signature` header against the `TWILIO_AUTH_TOKEN` and request URL, preventing fake webhook calls.

### 14.5 Secret Management

All secrets are in `.env` files listed in `.gitignore`. An `.env.example` file with placeholder values is committed for reference. Never commit real credentials to version control.

---

## 15. Performance Characteristics

### 15.1 AI Service Throughput

| Metric | Value |
|---|---|
| Camera capture | 30 FPS |
| Full pipeline execution | ~25–30 FPS |
| WebSocket stream rate | ~10 FPS (every 3rd frame) |
| Frame encoding size | ~8–15 KB (320px JPEG q50) |
| Face detection latency | < 25ms per frame (MediaPipe) |
| End-to-end detection latency | < 200ms (eye close → dashboard update) |
| Alarm trigger latency | ~100ms (state → winsound.Beep) |

### 15.2 Backend

| Metric | Value |
|---|---|
| Concurrent WebSocket connections | 100+ (asyncio event loop, no thread per connection) |
| SQLite read latency | < 5ms per query |
| SQLite write latency | < 10ms per INSERT/UPDATE |
| Emergency creation time | < 500ms (DB insert + SMS dispatch) |
| REST endpoint latency | < 50ms (P99 on localhost) |
| AI client reconnect time | 2–20 seconds (backoff ladder) |

### 15.3 Frontend

| Metric | Value |
|---|---|
| WebSocket reconnect delay | 3 seconds |
| Dashboard REST poll interval | 10 seconds (backup to WebSocket) |
| Camera feed update rate | ~10 FPS |
| Map tile loading | OpenStreetMap CDN (no rate limit for small traffic) |
| Initial page load | < 1 second (Vite-bundled) |

---

## 16. Limitations & Future Work

### 16.1 Current Limitations

**1. Static Toll Plaza Database:**
15 toll plazas are hardcoded for Bengaluru area national highways. Production deployment needs a live toll database API (NHAI, HERE Maps, or Google Places Nearby).

**2. No Real-Time GPS Hardware:**
When no GPS device is connected, the system uses a hardcoded fallback (Bengaluru center: 12.9716°N, 77.5946°E). Accurate real-time tracking requires a hardware GPS module or smartphone GPS sharing app.

**3. Single Vehicle Architecture:**
The backend seeds one vehicle and one active trip. Multi-vehicle fleet support requires a vehicle selection UI, multi-trip management, and per-vehicle WebSocket channels.

**4. In-Memory Emergency Engine:**
The `EmergencyEngine` state (microsleep count, cooldown timer) lives in Python process memory. Server restart resets the counter. Historical microsleep context from previous sessions is not preserved.

**5. Windows-Only Audio Alarm:**
`winsound.Beep()` works only on Windows. Linux/macOS fall back to a terminal bell (`"\a"`). A cross-platform solution (e.g., `pygame.mixer` or `playsound`) should be used for production.

**6. Low-Light Performance:**
Standard webcam performance degrades significantly in low-light conditions (night driving, tunnel entry). Near-infrared (NIR) camera support is needed for 24/7 operation.

**7. CORS Open in Development:**
`allow_origins=["*"]` is a development convenience. Production must restrict to the specific dashboard domain.

### 16.2 Planned Enhancements

**Short-Term (v2.1):**
- Real-time GPS integration via smartphone app (WebSocket-based location sharing)
- NHAI live toll plaza API integration
- Per-driver fatigue profile history

**Medium-Term (v3.0):**
- Multi-vehicle fleet dashboard (owner sees all vehicles on one map)
- Mobile companion app (React Native) with SOS button and push notifications
- Night-vision / IR camera support
- Driver identification via face recognition

**Long-Term (v4.0):**
- LSTM/Transformer model replacing rule-based thresholds for more robust fatigue prediction
- Cloud deployment (PostgreSQL + Docker + HTTPS)
- Geofencing alerts (entry/exit notifications for school zones, high-accident corridors)
- V2X integration (Vehicle-to-Everything) for real-time road hazard alerts

---

## Appendix A — Project File Tree

```
Driver-Alertness-Monitering-System/
├── README.md
├── .gitignore
├── .env.example
├── docker-compose.yml
├── docker-compose.ai.yml
│
├── ai-service/                         # AI Service (Python)
│   ├── requirements.txt
│   ├── Dockerfile
│   ├── .env
│   ├── models/
│   │   └── thresholds.yaml             # All detection thresholds
│   ├── tests/
│   │   └── test_phase2_modules.py
│   └── src/
│       ├── main.py                     # Pipeline entry point
│       ├── config/
│       │   └── settings.py             # AI service config
│       ├── capture/
│       │   └── camera_stream.py        # OpenCV camera
│       ├── perception/
│       │   ├── landmark_detector.py    # MediaPipe FaceMesh
│       │   ├── eye_state.py            # EAR computation
│       │   ├── mouth_state.py          # MAR + YawnDetector
│       │   └── head_pose.py            # solvePnP + HeadPoseTracker
│       ├── temporal/
│       │   ├── temporal_analyzer.py    # PERCLOS + closure duration
│       │   └── sliding_window.py       # Feature buffer
│       ├── fusion/
│       │   └── multimodal_fusion.py    # Weighted fusion engine
│       ├── classifiers/
│       │   └── drowsiness_classifier.py
│       └── network/
│           └── ai_ws_server.py         # WebSocket server
│
├── backend/                            # Backend API Server (Python)
│   ├── requirements.txt
│   ├── Dockerfile
│   ├── .env
│   ├── .env.example
│   ├── alembic.ini
│   ├── smartdrive.db                   # SQLite database (dev)
│   ├── alembic/                        # Migration scripts
│   ├── tests/
│   │   ├── test_phase3_networking.py
│   │   └── test_phase4_risk_engine.py
│   └── app/
│       ├── main.py                     # FastAPI app + lifespan
│       ├── core/
│       │   ├── config.py               # Pydantic settings
│       │   └── security.py             # JWT + bcrypt
│       ├── db/
│       │   └── database.py             # SQLAlchemy engine
│       ├── models/                     # ORM models (9 tables)
│       │   ├── owner.py
│       │   ├── vehicle.py
│       │   ├── trip.py
│       │   ├── alert.py
│       │   ├── safety_event.py
│       │   ├── location.py
│       │   ├── highway_assistance.py
│       │   ├── emergency_event.py
│       │   ├── emergency_sms_log.py
│       │   └── ai_connection_state.py
│       ├── schemas/                    # Pydantic schemas
│       ├── api/v1/                     # REST routes
│       │   ├── router.py
│       │   ├── owner_routes.py
│       │   ├── vehicle_routes.py
│       │   ├── trip_routes.py
│       │   ├── safety_routes.py
│       │   ├── location_routes.py
│       │   ├── assistance_routes.py
│       │   ├── emergency_routes.py
│       │   ├── dashboard_routes.py
│       │   ├── twilio_routes.py
│       │   └── ai_connection_routes.py
│       ├── websocket/
│       │   ├── connection_manager.py
│       │   ├── driver_socket.py
│       │   └── owner_socket.py
│       ├── ai_client/
│       │   └── ai_ws_client.py         # AI WS client
│       ├── risk_engine/
│       │   ├── state_machine.py        # SafetyStateMachine
│       │   ├── emergency_engine.py     # Auto-emergency logic
│       │   ├── context.py
│       │   ├── rules.py
│       │   └── sanitizer.py
│       └── services/
│           ├── emergency_service.py    # DB emergency operations
│           ├── sms_service.py          # Twilio SMS
│           ├── safety_service.py
│           ├── notification_service.py
│           ├── trip_service.py
│           ├── assistance_service.py
│           └── ai_connection_service.py
│
└── frontend/owner-dashboard/           # Owner Dashboard (React)
    ├── package.json
    ├── index.html
    ├── vite.config.ts
    ├── tsconfig.json
    └── src/
        ├── main.tsx                    # React entry point
        ├── App.tsx                     # Full SPA (2,051 lines)
        └── App.css                     # Styles
```

---

## Appendix B — Glossary

| Term | Definition |
|---|---|
| **EAR** | Eye Aspect Ratio — normalised ratio of eye height to width; decreases when eyes close |
| **MAR** | Mouth Aspect Ratio — normalised ratio of mouth opening; high value = yawning |
| **PERCLOS** | Percentage of Eye Closure — % frames with closed eyes in a 60-second rolling window; clinical gold standard for drowsiness |
| **Microsleep** | Involuntary sleep episode lasting 0.5–15 seconds; driver often unaware it happened |
| **Head Pose** | 3D orientation of the head: Pitch (up/down), Yaw (left/right), Roll (tilt) |
| **PnP (Perspective-n-Point)** | Computer vision problem: recover camera pose from N 3D–2D point correspondences |
| **solvePnP** | OpenCV function that solves the PnP problem; used here for 3D head pose estimation |
| **Rodrigues** | Converts a rotation vector to a 3×3 rotation matrix (and vice versa) |
| **Haversine** | Formula for great-circle distance between two GPS coordinates on a sphere |
| **Multi-Modal Fusion** | Combining EAR, PERCLOS, MAR, and head pose signals into one unified risk score |
| **Temporal Drift** | Rolling-average amplification of sustained elevated risk over time |
| **Hysteresis** | Using different entry and exit thresholds to prevent rapid state flickering |
| **Dead-Zone** | Angular range around neutral head pose where small movements are suppressed |
| **Emergency Engine** | In-memory singleton counting microsleep events and triggering automatic emergencies |
| **SafetyStateMachine** | Backend component mapping AI states to risk levels and persisting safety events |
| **Twilio** | Cloud communications API used for sending/receiving SMS |
| **ngrok** | Reverse tunnel service exposing local backend server to public internet for Twilio webhooks |
| **FastAPI** | Modern Python web framework with built-in async support and automatic OpenAPI docs |
| **SQLAlchemy** | Python ORM for database operations; used in async mode throughout |
| **Alembic** | Database migration tool for SQLAlchemy — manages schema versioning |
| **MediaPipe** | Google's ML framework for real-time face/body landmark detection |
| **ASGI** | Asynchronous Server Gateway Interface — Python standard for async web apps |
| **JWT** | JSON Web Token — compact signed token for stateless authentication |
| **CORS** | Cross-Origin Resource Sharing — HTTP mechanism controlling cross-domain API access |
| **asyncio** | Python standard library for writing concurrent code with async/await syntax |
| **WebSocket** | Full-duplex persistent network connection over TCP, used for real-time streaming |

---

*SmartDrive Guardian v2.0.0 — Complete Technical Documentation*
*Prepared for academic and technical review — September 2026*
