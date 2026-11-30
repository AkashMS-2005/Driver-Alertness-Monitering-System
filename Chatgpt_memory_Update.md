# SmartDrive Guardian — DAMS Project Memory Update

**Date**: 2026-10-11  
**Prepared by**: Automated code inspection of `d:\DDES\Driver-Alertness-Monitering-System`  
**Purpose**: Hand-off document for any developer or AI assistant to understand the exact current state of the project without needing to re-read the entire conversation history.

---

## 1. Project Overview

**SmartDrive Guardian** is a real-time **Driver Alertness Monitoring System (DAMS)** built as a major academic project. Its primary objective is to detect drowsiness and distraction in a vehicle driver using computer vision and to automatically escalate emergencies when the driver's condition becomes dangerous.

### Core Objectives
- Detect eye closure (EAR), prolonged eye closure duration, and PERCLOS to identify **drowsiness** and **microsleep** events.
- Detect prolonged mouth opening (MAR) to identify **yawning** as a fatigue indicator.
- Estimate the driver's 3D **head pose** (pitch, yaw, roll) to detect sustained **distraction** from the road.
- Fuse all three modalities using a **weighted multi-modal risk score**.
- Stream live detections in real time to two web dashboards via WebSocket.
- Automatically trigger an **emergency** when >= 2 separate microsleep events occur in a session, notify the nearest toll/highway assistance, and persist the event to a SQLite database.
- Provide a real-time **Owner Dashboard** (executive view) and a **Driver Dashboard** (in-vehicle view).

### Design Philosophy
- Internal metrics (EAR, MAR, PERCLOS, raw angles, fused risk) are computed but **never shown raw to the dashboards**.
- Dashboards receive only high-level, driver-facing outputs: `driver_status` (AWAKE / DROWSY / SLEEPING), `alertness_score`, `alert_message`, and head pose state.
- All thresholds are externalised to `thresholds.yaml` for tuning without code changes.

---

## 2. Project Structure

```
d:\DDES\
+-- Driver-Alertness-Monitering-System/     <- Main project root
    +-- ai-service/                         <- Laptop 1: Camera + MediaPipe pipeline
    |   +-- models/
    |   |   +-- face_landmarker.task        <- Pre-trained MediaPipe FaceLandmarker model (~3.6 MB)
    |   +-- src/
    |   |   +-- main.py                     <- Pipeline entry point (945 lines)
    |   |   +-- capture/
    |   |   |   +-- camera_stream.py        <- OpenCV webcam capture wrapper
    |   |   +-- perception/
    |   |   |   +-- landmark_detector.py    <- MediaPipe FaceLandmarker (478 landmarks, multi-face)
    |   |   |   +-- eye_state.py            <- EAR calculation + open/closed classification
    |   |   |   +-- mouth_state.py          <- MAR calculation + YawnDetector state machine
    |   |   |   +-- head_pose.py            <- solvePnP 3D head pose + HeadPoseTracker
    |   |   +-- temporal/
    |   |   |   +-- temporal_analyzer.py    <- Eye closure duration + PERCLOS (60 s window)
    |   |   |   +-- sliding_window.py       <- Time-based sliding windows for all signal channels
    |   |   +-- fusion/
    |   |   |   +-- multimodal_fusion.py    <- Weighted fusion -> unified risk score -> alert level
    |   |   +-- classifiers/
    |   |   |   +-- drowsiness_classifier.py <- Rule-based NORMAL/DROWSY/MICROSLEEP classifier
    |   |   +-- network/
    |   |   |   +-- ai_ws_server.py         <- WebSocket server broadcasting telemetry on port 8001
    |   |   +-- config/
    |   |       +-- settings.py             <- Environment-based configuration (AISettings)
    |   |       +-- thresholds.yaml         <- All tunable thresholds (EAR, MAR, head pose, fusion)
    |   +-- tests/
    |   |   +-- test_phase2_modules.py      <- Import, model-load, EAR, drowsiness, temporal tests
    |   |   +-- test_yawn_detection.py      <- YawnDetector state machine tests (fake clock)
    |   |   +-- test_head_pose.py           <- solvePnP geometry + HeadPoseTracker tests
    |   +-- requirements.txt               <- opencv-python, mediapipe, numpy, pyyaml, websockets
    |
    +-- backend/                            <- Laptop 2: FastAPI application server
    |   +-- app/
    |   |   +-- main.py                    <- FastAPI startup: routes, WebSocket, AI client, seeding
    |   |   +-- ai_client/
    |   |   |   +-- ai_ws_client.py        <- Connects to AI service; forwards to risk engine
    |   |   |   +-- reconnect_manager.py   <- Exponential backoff reconnect logic
    |   |   |   +-- heartbeat_monitor.py   <- Tracks AI connection liveness
    |   |   +-- risk_engine/
    |   |   |   +-- state_machine.py       <- SafetyStateMachine: NORMAL/DROWSY/MICROSLEEP -> DB
    |   |   |   +-- emergency_engine.py    <- Edge-triggered microsleep counting -> auto emergency
    |   |   |   +-- sanitizer.py           <- Input field validation for AI payloads
    |   |   |   +-- context.py             <- Shared state context
    |   |   |   +-- rules.py               <- Rule constants
    |   |   +-- services/
    |   |   |   +-- emergency_service.py   <- DB persistence + WS broadcast for emergencies
    |   |   |   +-- sms_service.py         <- Twilio SMS alert dispatch + inbound reply handling
    |   |   |   +-- ai_connection_service.py <- Tracks AI connection status
    |   |   |   +-- notification_service.py  <- General notification helper
    |   |   |   +-- safety_service.py      <- Safety event query service
    |   |   |   +-- trip_service.py        <- Trip management service
    |   |   |   +-- assistance_service.py  <- Highway assistance helper
    |   |   +-- api/v1/
    |   |   |   +-- router.py              <- Aggregates all API route modules
    |   |   |   +-- dashboard_routes.py    <- GET /api/v1/dashboard/state
    |   |   |   +-- emergency_routes.py    <- Emergency CRUD + history + respond endpoints
    |   |   |   +-- location_routes.py     <- GPS location update/query routes
    |   |   |   +-- owner_routes.py        <- Owner profile routes
    |   |   |   +-- vehicle_routes.py      <- Vehicle management routes
    |   |   |   +-- trip_routes.py         <- Trip management routes
    |   |   |   +-- safety_routes.py       <- Safety event history routes
    |   |   |   +-- twilio_routes.py       <- Twilio SMS webhook routes
    |   |   |   +-- assistance_routes.py   <- Highway assistance routes
    |   |   |   +-- ai_connection_routes.py <- AI connection status route
    |   |   +-- websocket/
    |   |   |   +-- connection_manager.py  <- Broadcast manager for all connected WS clients
    |   |   |   +-- driver_socket.py       <- ws://..:8000/ws/drowsiness (driver dashboard feed)
    |   |   |   +-- owner_socket.py        <- ws://..:8000/ws/owner/{id} (owner dashboard feed)
    |   |   +-- models/                    <- SQLAlchemy ORM models
    |   |   |   +-- owner.py, vehicle.py, trip.py, location.py
    |   |   |   +-- safety_event.py, emergency_event.py
    |   |   |   +-- highway_assistance.py, emergency_sms_log.py
    |   |   |   +-- alert.py, ai_connection_state.py
    |   |   +-- db/database.py             <- SQLAlchemy async engine + session + init_db()
    |   |   +-- core/config.py             <- Backend settings (AI_SERVER_HOST, AI_SERVER_PORT)
    |   +-- alembic/                       <- DB migration scripts
    |   +-- smartdrive.db                  <- SQLite development database
    |   +-- tests/
    |   |   +-- test_emergency_engine.py   <- 15 EmergencyEngine scenario tests (pytest)
    |   |   +-- test_phase3_networking.py  <- WebSocket networking tests
    |   |   +-- test_phase4_risk_engine.py <- Risk engine state machine + end-to-end tests
    |   +-- test_automatic_emergency_flow.py <- Integration test vs live DB
    |   +-- test_sms_integration.py        <- Twilio SMS integration tests
    |   +-- requirements.txt              <- fastapi, uvicorn, sqlalchemy, aiosqlite, websockets,
    |                                        twilio, python-jose, passlib, alembic, httpx
    |
    +-- frontend/
    |   +-- owner-dashboard/              <- React/Vite TypeScript owner dashboard
    |       +-- src/App.tsx               <- All owner dashboard UI logic (87 KB single-file app)
    |       +-- src/App.css               <- All dashboard styles (36 KB)
    |
    +-- shared/                           <- Present but contents not inspected
    +-- scripts/                          <- Present but contents not inspected
    +-- docker-compose.yml                <- Docker configuration
    +-- CHANGES_DOCUMENTATION.md          <- Full record of changes (v2.0 Final Fix)
    +-- README.md                         <- Project overview and startup commands
    +-- EMERGENCY_SYSTEM_DOCUMENTATION.md <- Emergency system design documentation
```

> **Note**: A `frontend/driver-dashboard/` directory is referenced in the README and `CHANGES_DOCUMENTATION.md` but was NOT found in the directory scan. Its existence must be verified before assuming it is runnable.

---

## 3. Implemented Features

### 3.1 Face Detection and MediaPipe Landmarks
- **File**: `ai-service/src/perception/landmark_detector.py`
- **Class**: `LandmarkDetector`
- Uses **MediaPipe FaceLandmarker** (`face_landmarker.task`, float16 model) in `IMAGE` running mode.
- Configured with `num_faces=4` to detect up to four faces per frame.
- Returns **478 normalised (x, y, z) landmarks** for the selected driver face.
- Multi-face filtering: faces whose bounding-box area is less than 50% of the largest face (background passengers) are filtered out. Temporal continuity (`_prev_driver_center`) maintains driver identity across frames.

### 3.2 Eye State — EAR Calculation
- **File**: `ai-service/src/perception/eye_state.py`
- **Functions**: `calculate_ear()`, `get_eye_state()`
- Implements the **Eye Aspect Ratio** formula from Soukupova & Cech (2016):
  `EAR = (|p2-p6| + |p3-p5|) / (2 * |p1-p4|)`
- Left eye landmark indices: `[362, 385, 387, 263, 373, 380]`
- Right eye landmark indices: `[33, 160, 158, 133, 153, 144]`
- `EAR_THRESHOLD = 0.20` — below this, eyes are classified as closed.
- Returns `left_ear`, `right_ear`, average `ear`, and boolean `eye_closed`.
- **Gaze (iris) tracking is NOT implemented.** The docstring explicitly states: "Does NOT include iris/gaze tracking."

### 3.3 Mouth State — MAR Calculation
- **File**: `ai-service/src/perception/mouth_state.py`
- **Functions**: `calculate_mar()`, `get_mouth_state()`, `class YawnDetector`
- Implements **Mouth Aspect Ratio**:
  `MAR = (|upper-lower| + |upper_left-lower_left| + |upper_right-lower_right|) / (2 * |left-right|)`
- Landmark indices: upper=13, lower=14, left=78, right=308, upper_left=82, upper_right=312, lower_left=87, lower_right=317.

### 3.4 Yawn Detection — Temporal Three-State Machine
- **File**: `ai-service/src/perception/mouth_state.py`
- **Class**: `YawnDetector`
- Prevents false yawn triggers from talking or brief expressions using three states:
  - `MOUTH_NORMAL` -> `MOUTH_OPEN_CANDIDATE` (MAR crosses threshold)
  - `MOUTH_OPEN_CANDIDATE` -> `YAWNING` (mouth held open >= `min_duration`)
  - `YAWNING` -> `MOUTH_NORMAL` (mouth closed for >= `reset_duration`)
- MAR threshold: 0.80 (from `thresholds.yaml`). Yawn min duration: 2.0 s. Reset duration: 0.3 s.
- Supports injectable clock (`time_fn`) for deterministic unit testing.
- `get_mouth_state()` (legacy single-frame) is preserved for tests but **not used in the live pipeline**. The pipeline uses `YawnDetector.update()`.

### 3.5 Temporal Eye Closure Tracking and PERCLOS
- **File**: `ai-service/src/temporal/temporal_analyzer.py`
- **Class**: `TemporalAnalyzer`
- Tracks **continuous eye closure duration** (`closed_duration`) using `time.time()`.
- Calculates **PERCLOS** over a **60-second rolling window** of frame samples.
- Thresholds: `DROWSY_TIME = 1.5 s`, `MICROSLEEP_TIME = 3.0 s`.
- Also counts yawn events (increments once per episode, not every frame).

### 3.6 Temporal Sliding Windows
- **File**: `ai-service/src/temporal/sliding_window.py`
- **Classes**: `SlidingWindow`, `TemporalFeatureBuffer`
- `SlidingWindow`: time-based window (default 2.0 s). Exposes `mean`, `minimum`, `maximum`, `std_dev`, `trend`, `fraction_above`.
- `TemporalFeatureBuffer`: manages 8 parallel windows for: `ear`, `eye_closed`, `mar`, `yawning`, `pitch`, `yaw`, `roll`, `head_deviated`.
- **Known limitation**: Buffer statistics are computed but not fed back into the fusion engine in the current main pipeline. Only direct per-frame values are passed to fusion.

### 3.7 3D Head Pose Estimation
- **File**: `ai-service/src/perception/head_pose.py`
- **Function**: `estimate_head_pose()`
- Uses `cv2.solvePnP` (SOLVEPNP_ITERATIVE) with a generic 3D canonical face model (6 key landmarks: nose tip, chin, eye corners, mouth corners) and pixel coordinates extracted from MediaPipe landmarks.
- Camera matrix approximated from frame size: `focal_length = frame_width * focal_factor`.
- Rotation matrix -> Euler angles via `cv2.RQDecomp3x3`.
- Sign convention (corrected in current code):
  - Pitch +: DOWN, -: UP
  - Yaw +: driver's LEFT, -: driver's RIGHT
  - Roll +: tilting right shoulder

### 3.8 Head Pose Tracker — Distraction Detection
- **File**: `ai-service/src/perception/head_pose.py`
- **Class**: `HeadPoseTracker`
- **Moving-average smoothing** over `smoothing_window_frames` (default 6 in constructor, 8 from thresholds.yaml).
- **Direction classification**: FORWARD / LEFT / RIGHT / UP / DOWN.
- **Single transparent distraction timer**: starts when direction != FORWARD; `sustained_deviation = True` only after `confirmation_seconds` (2.0 s) of continuous abnormal direction; resets immediately on FORWARD.
- `calibration_frames` parameter is accepted in `**kwargs` but the current class body does **not** implement neutral baseline collection or subtraction — this is a known discrepancy from the design documentation.

### 3.9 Multi-Modal Fusion Engine
- **File**: `ai-service/src/fusion/multimodal_fusion.py`
- **Class**: `MultiModalFusion`
- Unified risk score: `R = 0.45*eye_risk + 0.25*yawn_risk + 0.20*head_risk + 0.10*temporal_drift`
- Missing/invalid modalities are excluded and weights renormalised dynamically.
- `eye_risk` = 0.3*EAR_normalised + 0.5*duration_risk + 0.2*perclos_risk
- `yawn_risk` = 0 (no activity) / 0-0.30 (candidate) / 0.60-0.90 (confirmed yawn)
- `head_risk` = 0 (NORMAL) or 0.35-0.50 (sustained distraction). Head pose **cannot alone** cause DROWSY or MICROSLEEP state.
- `temporal_drift` = mean of last 60 fused-risk values * 1.5, capped at 1.0.
- Produces: `alertness_score` (0-100), `alert_level` (0-3 NORMAL/MILD/MODERATE/CRITICAL), `recommended_state`, `alert_message`.

### 3.10 Drowsiness Classification
- **File**: `ai-service/src/classifiers/drowsiness_classifier.py`
- **Function**: `classify_drowsiness()`
- Rule-based: MICROSLEEP if closed >= 3.0 s, DROWSY if closed >= 1.5 s, else NORMAL.
- The **live pipeline does NOT use this function directly**. Final state comes from `MultiModalFusion._recommended_state()` which implements equivalent logic with multi-modal context.

### 3.11 Alarm Handling
- **File**: `ai-service/src/main.py` — function `trigger_alarm(state)`
- Windows: `winsound.Beep(1800, 200)` for DROWSY, `winsound.Beep(2500, 200)` for MICROSLEEP.
- Non-Windows fallback: `print("\a")`.
- 1.0 s cooldown between beeps (`ALARM_COOLDOWN`).

### 3.12 Camera Reconnect
- **File**: `ai-service/src/capture/camera_stream.py`
- `CameraStream` wraps `cv2.VideoCapture`. No internal reconnect logic.
- In `main.py`: if `camera.read_frame()` returns `None`, the loop logs a warning and calls `continue`. **Automatic camera re-open after disconnect is NOT implemented.**

### 3.13 HUD (Camera Overlay)
- **File**: `ai-service/src/main.py` — function `draw_info()`
- Local OpenCV window shows:
  - Status-coloured border (3/5/8 px for NORMAL/DROWSY/MICROSLEEP)
  - Green landmark dots on 12 eye landmark positions
  - DRIVER status text, ALERTNESS score, DROWSINESS %, alert message banner
  - **Head Pose Debug Overlay** (top-right dark panel): raw smoothed Yaw/Pitch/Roll, Direction, Distraction TRUE/FALSE, Timer progress
- EAR, MAR, PERCLOS raw, fused risk are **terminal-only** — not shown in camera window.

### 3.14 WebSocket Server (AI Service)
- **File**: `ai-service/src/network/ai_ws_server.py` — class `AIWebSocketServer`
- Runs on `ws://0.0.0.0:8001/ws/ai` in a background daemon thread.
- Broadcasts per-frame telemetry every 3rd frame (~10 FPS). Payload: `type`, `timestamp`, `state`, `driver_status`, `drowsiness_percentage`, `alertness_score`, `alert_label`, `fused_risk`, `alert_message`, `yawning`, `head_state`, `direction`, `yaw`, `pitch`, `roll`, `distraction`, `deviation_duration`, `microsleep_event`, `perclos`, and optionally `frame_b64` (base64 JPEG, 320 px wide, quality 50).

### 3.15 Backend — AI WebSocket Client with Reconnect
- **File**: `backend/app/ai_client/ai_ws_client.py` — class `AIWebSocketClient` (singleton `ai_ws_client`)
- Connects to AI service and forwards telemetry to risk engine.
- Exponential backoff reconnect (default schedule: 2, 5, 10, 20 s).
- Strips `frame_b64` before risk engine, re-attaches for dashboard broadcast.

### 3.16 Backend — Risk Engine and State Machine
- **File**: `backend/app/risk_engine/state_machine.py` — class `SafetyStateMachine`
- Maps NORMAL -> LOW risk, DROWSY -> MEDIUM, MICROSLEEP -> HIGH.
- Records `SafetyEvent` to SQLite only on state transitions.
- Resolves active vehicle and trip IDs dynamically from DB.

### 3.17 Emergency Engine (Automatic 2-Microsleep Emergency)
- **File**: `backend/app/risk_engine/emergency_engine.py` — class `EmergencyEngine`
- Edge-triggered counting: increments `microsleep_count` only when state transitions INTO MICROSLEEP.
- Trigger: `microsleep_count >= 2` -> automatic emergency created.
- Race condition guard: `_active_emergency_status = "TRIGGERING"` blocks duplicate triggers.
- State machine: NO_ACTIVE_EMERGENCY -> ACTIVE -> DRIVER_RECOVERED / ASSISTANCE_RESPONDED -> CANCELLED / RESOLVED.
- 60-second cooldown after resolved/cancelled. 10-second recovery confirmation required.

### 3.18 Emergency Service — Nearest Toll and SMS
- **File**: `backend/app/services/emergency_service.py`
- Static database of 15 Indian NH toll plazas around Bengaluru (real GPS coordinates).
- Haversine formula to find nearest toll to driver's last known GPS position.
- Broadcasts `EMERGENCY_TRIGGERED` and `ASSISTANCE_RESPONSE` to ALL connected WebSocket clients.
- **SMS** via Twilio (`backend/app/services/sms_service.py`): sends emergency alert to TOLL_ASSISTANCE_PHONE_NUMBER, handles inbound SMS replies.

### 3.19 Owner Dashboard Frontend
- **File**: `frontend/owner-dashboard/src/App.tsx` (87 KB, React/Vite/TypeScript)
- Shows: driver status, head pose (Normal/DISTRACTED), vehicle info, trip info, safety event history, emergency cards (active + history).
- **Intentionally hidden from UI**: raw Alertness Score and Drowsiness % values.
- Emergency history cards persist across page refresh (loaded from SQLite via REST API).
- Auto-refreshes history on `ASSISTANCE_RESPONSE` or `EMERGENCY_TRIGGERED` WebSocket events.

---

## 4. Bug Fixes Completed (Stage 1 — v2.0 Final Fix, 2026-09-25)

All fixes are documented in `CHANGES_DOCUMENTATION.md`:

| # | Bug / Problem | Fix Applied | File(s) |
|---|---|---|---|
| 1 | False DISTRACTED on small natural head movements | Added dead-zones (yaw +-12 deg, pitch +-10 deg, roll +-10 deg), 8-frame moving-average smoothing, 2-second confirmation timer | `head_pose.py`, `thresholds.yaml` |
| 2 | Flicker between DISTRACTED/NORMAL at boundary | Hysteresis: enter threshold > exit threshold | `head_pose.py`, `thresholds.yaml` |
| 3 | Brief mirror glances triggering DISTRACTED | 2-second confirmation means glances < 2 s stay NORMAL | `head_pose.py` |
| 4 | Head distraction falsely changing driver state to DROWSY | Bounded head_risk to max 0.35-0.50; _recommended_state() never escalates from head pose alone | `multimodal_fusion.py` |
| 5 | Multiple MICROSLEEP frames each triggering a new emergency | Edge-triggered counting + TRIGGERING guard | `emergency_engine.py` |
| 6 | Emergency not moving to history after toll response | Removed auto-resolve; status stays ASSISTANCE_RESPONDED in DB | `emergency_service.py` |
| 7 | Hard-coded "vehicle-1"/"trip-1" causing DB foreign-key failures | Added _resolve_vehicle_trip_ids() to query actual IDs from DB | `state_machine.py` |
| 8 | Emergency history not persisting after page refresh | Added GET /api/v1/emergency/history and /history/all endpoints; added await db.commit() | `emergency_routes.py` |
| 9 | ASSISTANCE_RESPONSE not reaching driver dashboard | Switched from broadcast_to_all_owners to manager.broadcast_to_all | `emergency_service.py` |
| 10 | Stale DB rows blocking new auto emergencies | Cleaned smartdrive.db debug rows | `smartdrive.db` |
| 11 | Yawn false positives from talking/smiling | Replaced instant MAR > threshold with three-state YawnDetector requiring 2-second sustained opening | `mouth_state.py` |

---

## 5. Current Architecture

The system is designed for a two-laptop LAN setup but can run on a single machine in development.

```
Camera (OpenCV, index 0)
    |
    v  [CameraStream.read_frame()]
BGR Frame
    |
    v  [cv2.cvtColor BGR->RGB]
    |
    v  [LandmarkDetector.detect()]
       MediaPipe 478 landmarks, multi-face filtered
    |
    +---> [get_eye_state()] -> EAR, eye_closed
    |       |
    |       v [TemporalAnalyzer.update()]
    |         closed_duration, perclos (60 s window)
    |
    +---> [get_mouth_state() -> MAR]
    |     [YawnDetector.update(mar)] -> yawning, open_duration, mouth_state
    |
    +---> [estimate_head_pose()] -> pitch, yaw, roll (raw)
    |     [HeadPoseTracker.update()] -> head_state, sustained_deviation,
    |                                   direction, deviation_duration
    |
    +---> [TemporalFeatureBuffer.update()] -> 8 sliding windows (2 s each)
    |
    v
[MultiModalFusion.update()]
    eye_risk + yawn_risk + head_risk + temporal_drift
    -> fused_risk, alertness_score, alert_level, recommended_state, alert_message
    |
    v
[trigger_alarm(state)]      [draw_info() -> cv2.imshow() local HUD]
    |
    v
[build_result()] -> JSON payload (frame_b64 every 3rd frame)
    |
    v
[AIWebSocketServer.broadcast_sync()]
    ws://0.0.0.0:8001/ws/ai
    |
    |  [LAN WebSocket connection]
    v
[Backend: AIWebSocketClient._handle_message()]
    Validates, extracts frame_b64
    |
    v
[SafetyStateMachine.process_ai_event()]
    State transitions -> SafetyEvent DB write (async)
    Risk mapping LOW/MEDIUM/HIGH
    |
    v
[EmergencyEngine]
    Edge-triggered microsleep count
    >= 2 -> EmergencyService.trigger_auto_emergency()
            -> Haversine nearest toll
            -> EmergencyEvent to SQLite
            -> SMS via Twilio
            -> manager.broadcast_to_all(EMERGENCY_TRIGGERED)
    |
    v
[manager.broadcast_to_all(enriched_data + frame_b64)]
    +-> ws://..:8000/ws/drowsiness   -> Driver Dashboard (React, port 5173)
    +-> ws://..:8000/ws/owner/{id}   -> Owner Dashboard (React, port 5174)
```

---

## 6. Recent Improvements (with Implementation Status)

### 6.1 Head-Pose Direction Correction
- **Status**: IMPLEMENTED AND ACTIVE
- `REFERENCE_3D_POINTS` in `head_pose.py` uses camera-aligned standard coordinates (nose at origin, +X = subject's left, +Y = downward, -Z = into face).
- `classify_direction()` in `HeadPoseTracker` correctly maps: yaw > threshold -> LEFT, yaw < -threshold -> RIGHT, pitch > threshold -> UP, pitch < -threshold -> DOWN.
- Smoothed angles are shown in the HUD head pose debug overlay.

### 6.2 Partial-Face Occlusion Handling
- **Status**: PARTIALLY IMPLEMENTED
- When multiple faces are detected, the multi-face filter in `LandmarkDetector.detect()` removes faces smaller than 50% of the largest face (handles passengers in rear seats).
- There is **no explicit occlusion detection** for cases where the driver's own face is partially covered (e.g. hand over mouth). MediaPipe may still return landmarks with reduced accuracy.
- If MediaPipe returns no face, `no_face_result` (AWAKE, alertness=100) is broadcast — no occlusion-specific handling.

### 6.3 HUD Visibility Improvements
- **Status**: IMPLEMENTED AND ACTIVE
- HUD shows only driver-facing metrics. Internal values are terminal-logged only.
- Head pose debug panel (top-right dark overlay) was added showing raw smoothed angles, direction, distraction status, and timer.

### 6.4 Mobile-Phone-Use Detection
- **Status**: NOT IMPLEMENTED — not started
- No object detection model is integrated in the codebase.
- `LandmarkDetector` is facial landmarks only; no YOLO or SSD model present.
- This feature was in planning but has zero implementation in the current code.

---

## 7. Testing Status

### AI Service Tests

#### `test_phase2_modules.py`
- Covers: module imports, FaceLandmarker model loading, EAR calculation with dummy landmarks, drowsiness classifier thresholds, temporal analyzer (closure duration, PERCLOS, reset).
- Run: `python -m tests.test_phase2_modules` from `ai-service/`
- **Status**: NOT VERIFIED in current session. The model file is present. Test logic appears correct, but results cannot be claimed without execution.

#### `test_yawn_detection.py`
- Covers: YawnDetector state machine — short mouth openings do NOT trigger yawning, prolonged openings DO, yawn count increments once per episode, state resets, multiple yawns counted separately.
- Uses injectable `FakeClock` (deterministic, no sleep needed).
- Run: `python -m tests.test_yawn_detection` or `pytest tests/test_yawn_detection.py -v`
- **Status**: NOT VERIFIED in current session.

#### `test_head_pose.py`
- Covers: solvePnP geometry for 9 pose configurations, HeadPoseTracker smoothing, direction classification, distraction timer, multi-face filtering, multi-modal regression.
- Run: `python -m tests.test_head_pose` from `ai-service/`
- **Status**: `CHANGES_DOCUMENTATION.md` reports all head pose tests passed during v2.0 fix session. However, HeadPoseTracker was subsequently refactored (baseline removed from class). Tests should be re-run to confirm continued validity.

### Backend Tests

#### `tests/test_emergency_engine.py`
- Covers: 15 scenarios — microsleep counting, trigger conditions (>= 2 events), duplicate prevention, recovery timer, cancellation restrictions, cooldown behavior.
- Run: `python -m pytest tests/test_emergency_engine.py -v` from `backend/`
- **Status**: NOT VERIFIED in current session.

#### `tests/test_phase3_networking.py`
- 5 KB file, WebSocket networking tests.
- **Status**: NOT VERIFIED.

#### `tests/test_phase4_risk_engine.py`
- Covers: risk mapping, state transition tracking, duplicate event prevention, enriched telemetry structure.
- **Status**: NOT VERIFIED in current session.

#### `test_automatic_emergency_flow.py` (backend root)
- Integration test against live SQLite DB.
- `CHANGES_DOCUMENTATION.md` Section 4.1 shows a passed test run output (specific emergency IDs visible), representing a one-time run during v2.0 fix session. Not a repeatable CI test.

#### `test_sms_integration.py` (backend root)
- Twilio SMS integration tests. Requires live credentials.
- **Status**: NOT VERIFIED.

### Frontend
- `CHANGES_DOCUMENTATION.md` Section 4.3 reports `npx tsc --noEmit` in `frontend/owner-dashboard` ran with 0 errors during the v2.0 fix session. Not re-verified.

---

## 8. Known Issues and Limitations

| # | Issue | Severity | Notes |
|---|---|---|---|
| 1 | Camera reconnect not implemented | Medium | If webcam disconnects mid-session, loop logs warnings indefinitely. No re-open logic in CameraStream. |
| 2 | HeadPoseTracker baseline calibration documented but absent in code | Medium | calibration_frames accepted in **kwargs but not used. No neutral baseline subtraction. |
| 3 | Approximate camera intrinsics | Medium | focal_length = frame_width is an approximation. Angles have uncalibrated error without lens data. |
| 4 | Mobile phone use detection absent | High (if required) | Not started. No object detection model in project. |
| 5 | TemporalFeatureBuffer populated but not consumed by fusion | Low | feature_buffer.update() called every frame, but get_summary() is never polled in main pipeline. Statistics unused. |
| 6 | driver-dashboard frontend directory not found | Unknown | Referenced in README and CHANGES_DOCUMENTATION. Not found in directory scan. Must be verified. |
| 7 | No gaze/iris tracking | Medium | LandmarkDetector explicitly excludes iris tracking. Gaze direction not computed. |
| 8 | SQLite not suitable for production | Low (dev) | Fine for development. Production needs PostgreSQL. |
| 9 | Twilio SMS requires live credentials | Low (dev) | Without TWILIO_ACCOUNT_SID etc., SMS silently fails. |
| 10 | No per-driver EAR calibration | Medium | EAR_THRESHOLD = 0.20 is a universal constant. Individual eye openness varies. |
| 11 | No confidence scoring | Medium | All landmark detections treated equally regardless of face size, angle, or lighting. |
| 12 | Rule-based state (no probabilistic state machine) | Medium | MultiModalFusion uses weighted sum + rule-based hierarchy. No HMM or probabilistic temporal model. |

---

## 9. Remaining Work

### 9.1 Camera Reconnect (Incomplete)
Add retry logic in `camera_stream.py` or in `main.py` to re-open camera after failed `read_frame()`.

### 9.2 HeadPoseTracker Baseline Calibration (Incomplete)
Implement the documented first-N-frames neutral baseline in `HeadPoseTracker.update()`. Store calibrated neutral pitch/yaw/roll and subtract from each raw frame estimate before direction classification.

### 9.3 Temporal/Probabilistic State Machine (Not started)
Replace rule-based `_recommended_state()` in `MultiModalFusion` with a proper temporal state machine (HMM or Bayesian) for more robust and smooth driver state transitions.

### 9.4 Confidence Scoring System (Not started)
Add per-modality confidence scores based on face size, landmark spread, and MediaPipe detection confidence. Use as weight modifiers in fusion.

### 9.5 Per-Driver Calibration (Not started)
Implement a short calibration phase at trip start (open eyes, look forward) to establish personal EAR baseline and neutral head pose per session.

### 9.6 Mobile Phone Use Detection (Not started)
Integrate a lightweight object detector (e.g. YOLOv8-nano) to detect phones near the face. Add `phone_risk` channel to MultiModalFusion.

### 9.7 Four-Camera Support (Not started)
Current pipeline processes `camera_index=0` only. Four-camera support requires simultaneous multi-stream capture and per-camera processing.

### 9.8 Multi-Camera Fusion (Not started)
Spatial fusion logic combining detections from multiple cameras. Not present in `ai-service/src/fusion/`.

### 9.9 Two-Laptop LAN Testing (Code present, formal test not documented)
WebSocket server (port 8001) and client (`AI_SERVER_HOST`) are implemented. A formal LAN end-to-end test between two physical machines has not been documented as verified.

### 9.10 PostgreSQL / Production Database (Not started)
SQLite used for development. Alembic migrations present but completeness unverified. No PostgreSQL connection configured.

### 9.11 Accuracy Evaluation (Not started)
No ground-truth labelled dataset. No accuracy, precision, recall, or F1-score computation. No evaluation pipeline.

### 9.12 Driver Dashboard Frontend Verification
`frontend/driver-dashboard/` not found in directory scan. Its current state must be established before considering the system complete.

---

## 10. Development Roadmap

### Stage A — Stability (Immediate, no new features)
**Goal**: Fix known code gaps without breaking anything.
1. **Camera reconnect**: Add re-open retry in `CameraStream` or `run_pipeline()`.
2. **HeadPoseTracker baseline**: Implement `calibration_frames` neutral pose collection and angle subtraction in `HeadPoseTracker`.
3. **Driver Dashboard verification**: Locate or recreate `frontend/driver-dashboard/`. Confirm all WS message types handled.
4. **Re-run all existing tests** and document actual results.

### Stage B — Per-Driver Intelligence (Short-Term)
**Depends on**: Stage A complete.
5. **Per-driver EAR calibration**: 30-frame open-eye calibration at session start. Adjust threshold per session.
6. **Landmark confidence scoring**: Use MediaPipe detection confidence as per-modality weight modifier.
7. **TemporalFeatureBuffer integration**: Feed `std_dev` (EAR) and `trend` (MAR) from sliding windows into fusion.

### Stage C — Phone Use Detection (Medium-Term)
**Depends on**: Stage A complete. Independent of Stage B.
8. **Object detection integration**: Add YOLOv8-nano or MobileNetV3-SSD for mobile phone detection.
9. **Fusion integration**: Add `phone_risk` channel with configurable weight in `thresholds.yaml`.
10. **HUD and alert update**: Add phone-use indicator and alert message to `draw_info()`.

### Stage D — Temporal State Machine (Medium-Term)
**Depends on**: Stage B (needs calibrated, confidence-weighted inputs).
11. **Design states**: ALERT, MILD_FATIGUE, MODERATE_FATIGUE, SEVERE_FATIGUE, MICROSLEEP.
12. **Implement**: Replace `_recommended_state()` heuristics with probabilistic state machine.

### Stage E — Multi-Camera Support (Long-Term)
**Depends on**: Stages A-D complete. Significant hardware required.
13. **Multi-stream capture**: Extend or replace `CameraStream` for 4 simultaneous feeds.
14. **Per-camera processing**: Independent landmark detection + EAR + head pose for each camera.
15. **Spatial fusion**: Implement multi-camera fusion logic in `ai-service/src/fusion/`.

### Stage F — Networking and Deployment (Long-Term)
**Depends on**: Stage A for single-machine; Stage E for full multi-camera.
16. **Two-laptop LAN formal test**: Document pass/fail for full pipeline over a real LAN.
17. **PostgreSQL migration**: Update `database.py`, `requirements.txt`, run Alembic migrations.
18. **Docker validation**: Test `docker-compose.yml` for containerised deployment.

### Stage G — Evaluation and Accuracy (Final)
**Depends on**: All prior stages stable.
19. **Dataset collection**: Record labelled video sessions with annotated event timestamps.
20. **Evaluation pipeline**: Replay video through the detection pipeline and compare to ground truth.
21. **Accuracy metrics**: Compute per-class precision, recall, F1 for NORMAL/DROWSY/MICROSLEEP.
22. **Threshold tuning**: Adjust `thresholds.yaml` based on evaluation results.

---

## Appendix: Key Constants Quick Reference

| Parameter | Value | File |
|---|---|---|
| EAR threshold (eyes closed) | 0.20 | `eye_state.py`, `thresholds.yaml` |
| Drowsy time | 1.5 s | `temporal_analyzer.py`, `thresholds.yaml` |
| Microsleep time | 3.0 s | `temporal_analyzer.py`, `thresholds.yaml` |
| PERCLOS window | 60 s | `temporal_analyzer.py`, `thresholds.yaml` |
| PERCLOS warning level | 30% | `thresholds.yaml` |
| MAR threshold (yawn candidate) | 0.80 | `thresholds.yaml` |
| Yawn minimum duration | 2.0 s | `thresholds.yaml` |
| Yawn reset duration | 0.3 s | `thresholds.yaml` |
| Head pose smoothing window | 8 frames | `thresholds.yaml` |
| Head deviation confirmation | 2.0 s | `thresholds.yaml` |
| Yaw enter threshold | 30 deg | `thresholds.yaml` |
| Yaw exit threshold | 18 deg | `thresholds.yaml` |
| Pitch enter threshold | 22 deg | `thresholds.yaml` |
| Pitch exit threshold | 14 deg | `thresholds.yaml` |
| Fusion weight - eye | 0.45 | `thresholds.yaml` |
| Fusion weight - yawn | 0.25 | `thresholds.yaml` |
| Fusion weight - head | 0.20 | `thresholds.yaml` |
| Fusion weight - temporal | 0.10 | `thresholds.yaml` |
| Risk NORMAL max | 0.25 | `thresholds.yaml` |
| Risk MILD max | 0.45 | `thresholds.yaml` |
| Risk MODERATE max | 0.65 | `thresholds.yaml` |
| Emergency trigger | >= 2 microsleep events | `emergency_engine.py` |
| Emergency cooldown | 60 s | `emergency_engine.py` |
| Recovery confirmation | 10 s | `emergency_engine.py` |
| AI WebSocket port | 8001 | `settings.py` |
| Backend REST/WS port | 8000 | `backend/.env` |
| Dashboard stream rate | ~10 FPS (every 3rd frame) | `main.py` |
| Dashboard frame width | 320 px (base64 JPEG) | `main.py` |
