"""Head Pose Estimation — 3D orientation from MediaPipe face landmarks.

Estimates PITCH, YAW, ROLL using a PnP-style approach:
  2D facial landmarks → solvePnP → rotation vector → Euler angles

Architecture:
  2D facial landmarks
        ↓
  3D reference face points (canonical model)
        ↓
  Camera parameters (estimated from frame size)
        ↓
  cv2.solvePnP
        ↓
  Rotation vector → Rotation matrix (Rodrigues)
        ↓
  Euler angles (Pitch / Yaw / Roll)
        ↓
  Head deviation detection (relative to neutral forward pose)
        ↓
  Distraction / fatigue signals

These are INTERNAL signals — never sent raw to the frontend.
The frontend receives only the high-level driver_status and alert_message.

Key landmarks used (MediaPipe FaceMesh 478-point model):
  Nose tip:         1
  Chin:             152
  Left eye corner:  263
  Right eye corner: 33
  Left mouth:       287
  Right mouth:      57
"""

import numpy as np
import logging
import time

logger = logging.getLogger("smartdrive.ai")

# ---------------------------------------------------------------------------
# 3D Reference Face Model
# ---------------------------------------------------------------------------
# These are canonical 3D coordinates for the key facial landmarks,
# expressed in millimetres relative to the nose tip as origin.
# This is a widely-used generic face model compatible with MediaPipe.
# Reference: Kazemi & Sullivan (2014), OpenCV face model conventions.

# ---------------------------------------------------------------------------
# 3D Reference Face Model (Camera-aligned standard coordinates)
# ---------------------------------------------------------------------------
# Landmark points in mm with nose tip at origin (0, 0, 0):
#   +X = subject's left (viewer's right, towards right side of frame)
#   +Y = downwards (chin is +Y, eyes are -Y)
#   -Z = into the face / back (eyes and chin are recessed from nose tip)
#
# MediaPipe FaceMesh landmark indices:
#   1:   Nose tip
#   152: Chin bottom
#   263: Left eye outer corner (subject's left, viewer right)
#   33:  Right eye outer corner (subject's right, viewer left)
#   287: Left mouth corner (subject's left, viewer right)
#   57:  Right mouth corner (subject's right, viewer left)

REFERENCE_3D_POINTS = np.array([
    [0.0,      0.0,    0.0],    # Nose tip (landmark 1) — origin
    [0.0,    330.0,  -65.0],    # Chin (landmark 152) — down (+Y), recessed (-Z)
    [225.0, -170.0, -135.0],    # Left eye corner (landmark 263) — right (+X), up (-Y)
    [-225.0,-170.0, -135.0],    # Right eye corner (landmark 33) — left (-X), up (-Y)
    [150.0,  150.0, -125.0],    # Left mouth corner (landmark 287) — right (+X), down (+Y)
    [-150.0, 150.0, -125.0],    # Right mouth corner (landmark 57) — left (-X), down (+Y)
], dtype=np.float64)

# Indices of the MediaPipe landmarks used in PnP
_LANDMARK_INDICES = [1, 152, 263, 33, 287, 57]


def _get_2d_points(landmarks, frame_w: int, frame_h: int) -> np.ndarray:
    """Extract 2D pixel coordinates for the 6 PnP landmarks."""
    pts = []
    for idx in _LANDMARK_INDICES:
        lm = landmarks[idx]
        pts.append([lm[0] * frame_w, lm[1] * frame_h])
    return np.array(pts, dtype=np.float64)


def _build_camera_matrix(frame_w: int, frame_h: int, focal_factor: float = 1.0) -> np.ndarray:
    """Approximate camera intrinsics from frame dimensions.
    
    Standard pinhole camera model:
    focal_length = frame_w * focal_factor
    cx = frame_w / 2.0
    cy = frame_h / 2.0
    """
    focal_length = frame_w * focal_factor
    cx = frame_w / 2.0
    cy = frame_h / 2.0
    return np.array([
        [focal_length, 0,            cx],
        [0,            focal_length, cy],
        [0,            0,            1],
    ], dtype=np.float64)


def estimate_head_pose(
    landmarks,
    frame_w: int,
    frame_h: int,
    focal_factor: float = 1.0,
) -> dict:
    """Estimate RAW head pose from 2D facial landmarks.

    Args:
        landmarks:    List of (x, y, z) tuples from MediaPipe (478 landmarks,
                      normalised [0-1] coordinates).
        frame_w:      Camera frame width in pixels.
        frame_h:      Camera frame height in pixels.
        focal_factor: Multiplier for focal length approximation (default 1.0).

    Returns:
        dict:
            pitch (float) - Head tilt up/down in degrees (+ = DOWN, - = UP)
            yaw   (float) - Head rotation left/right in degrees (+ = LEFT, - = RIGHT)
            roll  (float) - In-plane head tilt in degrees (+ = tilt right shoulder)
            valid (bool)  - True if estimation succeeded
            error (str)   - Error message if valid=False
    """
    try:
        image_2d_pts = _get_2d_points(landmarks, frame_w, frame_h)
        camera_matrix = _build_camera_matrix(frame_w, frame_h, focal_factor)
        dist_coeffs = np.zeros((4, 1), dtype=np.float64)

        success, rot_vec, _ = _solve_pnp(
            REFERENCE_3D_POINTS,
            image_2d_pts,
            camera_matrix,
            dist_coeffs,
        )

        if not success:
            return {"pitch": 0.0, "yaw": 0.0, "roll": 0.0, "valid": False, "error": "solvePnP failed"}

        rot_mat, _ = _rodrigues(rot_vec)
        pitch, yaw, roll = _rotation_matrix_to_euler(rot_mat)

        return {
            "pitch": round(pitch, 2),
            "yaw":   round(yaw, 2),
            "roll":  round(roll, 2),
            "valid": True,
            "error": None,
        }

    except Exception as exc:
        logger.debug(f"Head pose estimation error: {exc}")
        return {"pitch": 0.0, "yaw": 0.0, "roll": 0.0, "valid": False, "error": str(exc)}


# ---------------------------------------------------------------------------
# Wrappers for OpenCV methods
# ---------------------------------------------------------------------------

def _solve_pnp(obj_pts, img_pts, cam_mat, dist):
    """Wrapper around cv2.solvePnP with SOLVEPNP_ITERATIVE."""
    import cv2
    return cv2.solvePnP(
        obj_pts,
        img_pts,
        cam_mat,
        dist,
        flags=cv2.SOLVEPNP_ITERATIVE,
    )


def _rodrigues(rvec):
    """Wrapper around cv2.Rodrigues."""
    import cv2
    return cv2.Rodrigues(rvec)


def _rotation_matrix_to_euler(R: np.ndarray):
    """Convert rotation matrix to Euler angles (pitch, yaw, roll) in degrees.
    
    Uses OpenCV's cv2.RQDecomp3x3:
        Pitch: rotation around X axis (+ = Looking DOWN, - = Looking UP)
        Yaw:   rotation around Y axis (+ = Turning LEFT, - = Turning RIGHT)
        Roll:  rotation around Z axis (+ = Tilting right)
    """
    import cv2
    angles, _, _, _, _, _ = cv2.RQDecomp3x3(R)
    pitch, yaw, roll = angles
    return float(pitch), float(yaw), float(roll)


# ---------------------------------------------------------------------------
# Head Pose Tracker (Step 11 & 12: Simple direction & single transparent timer)
# ---------------------------------------------------------------------------

class HeadPoseTracker:
    """Tracks raw head pose over time with moving-average smoothing,
    direction classification, and a single, transparent distraction timer.

    No baseline subtraction.
    No continuous recalibration drift.
    No competing timers.
    """

    def __init__(
        self,
        # Direction thresholds (degrees from neutral 0)
        yaw_left_threshold: float = 22.0,
        yaw_right_threshold: float = 22.0,
        pitch_down_threshold: float = 20.0,
        pitch_up_threshold: float = 18.0,
        confirmation_seconds: float = 2.0,
        smoothing_window_frames: int = 6,
        **kwargs,
    ):
        self.yaw_left_thresh = float(kwargs.get("yaw_left_threshold", kwargs.get("enter_yaw_threshold", yaw_left_threshold)))
        self.yaw_right_thresh = float(kwargs.get("yaw_right_threshold", kwargs.get("enter_yaw_threshold", yaw_right_threshold)))
        self.pitch_down_thresh = float(kwargs.get("pitch_down_threshold", kwargs.get("enter_pitch_threshold", pitch_down_threshold)))
        self.pitch_up_thresh = float(kwargs.get("pitch_up_threshold", kwargs.get("enter_pitch_threshold", pitch_up_threshold)))
        
        self.confirmation_seconds = float(
            kwargs.get("confirmation_seconds", kwargs.get("deviation_min_duration", confirmation_seconds))
        )
        self.smoothing_frames = max(1, int(smoothing_window_frames))

        # Smoothing buffers (stores raw estimates to reduce sensor noise)
        self._pitch_buf: list[float] = []
        self._yaw_buf: list[float] = []
        self._roll_buf: list[float] = []

        # Single transparent timer state
        self._timer_start: float | None = None
        self._is_distracted: bool = False
        self._last_direction: str = "FORWARD"

    def classify_direction(self, pitch: float, yaw: float) -> str:
        """Classify head direction from smoothed raw angles.
        
        Returns: 'FORWARD', 'LEFT', 'RIGHT', 'DOWN', or 'UP'
        
        Sign convention:
            Yaw:   + = LEFT (driver's left), - = RIGHT (driver's right)
            Pitch: + = UP (driver looking up), - = DOWN (driver looking down)
        """
        is_left = yaw > self.yaw_left_thresh
        is_right = yaw < -self.yaw_right_thresh
        is_up = pitch > self.pitch_up_thresh
        is_down = pitch < -self.pitch_down_thresh

        yaw_ratio = abs(yaw) / max(self.yaw_left_thresh if yaw > 0 else self.yaw_right_thresh, 1.0)
        pitch_ratio = abs(pitch) / max(self.pitch_up_thresh if pitch > 0 else self.pitch_down_thresh, 1.0)

        if (is_left or is_right) and (is_up or is_down):
            if yaw_ratio >= pitch_ratio:
                return "LEFT" if is_left else "RIGHT"
            else:
                return "UP" if is_up else "DOWN"
        elif is_left:
            return "LEFT"
        elif is_right:
            return "RIGHT"
        elif is_up:
            return "UP"
        elif is_down:
            return "DOWN"
        return "FORWARD"

    def update(
        self,
        pitch: float,
        yaw: float,
        roll: float,
        valid: bool,
        timestamp: float | None = None,
    ) -> dict:
        """Process one frame's raw head pose estimate.

        Args:
            pitch, yaw, roll: Raw Euler angles from solvePnP.
            valid: False if solvePnP or face landmarks failed.

        Returns:
            dict containing raw smoothed angles, direction, single timer, and distraction state.
        """
        if not valid:
            return {
                "head_deviated": False,
                "sustained_deviation": self._is_distracted,
                "deviation_duration": 0.0,
                "timer_target": self.confirmation_seconds,
                "head_pose_valid": False,
                "head_state": "DISTRACTED" if self._is_distracted else "NORMAL",
                "direction": self._last_direction,
                "pitch": 0.0,
                "yaw": 0.0,
                "roll": 0.0,
            }

        now = time.monotonic() if timestamp is None else float(timestamp)

        # 1. Temporal Smoothing (moving average of raw angles)
        self._pitch_buf.append(pitch)
        self._yaw_buf.append(yaw)
        self._roll_buf.append(roll)
        if len(self._pitch_buf) > self.smoothing_frames:
            self._pitch_buf.pop(0)
            self._yaw_buf.pop(0)
            self._roll_buf.pop(0)

        smooth_pitch = sum(self._pitch_buf) / len(self._pitch_buf)
        smooth_yaw = sum(self._yaw_buf) / len(self._yaw_buf)
        smooth_roll = sum(self._roll_buf) / len(self._roll_buf)

        # 2. Direction Classification (Phase 6)
        direction = self.classify_direction(smooth_pitch, smooth_yaw)
        self._last_direction = direction
        abnormal_pose = (direction != "FORWARD")

        # 3. Single Transparent Distraction Timer (Step 12)
        if abnormal_pose:
            # Abnormal pose active -> start or continue timer
            if self._timer_start is None:
                self._timer_start = now
            elapsed = now - self._timer_start

            if elapsed >= self.confirmation_seconds:
                self._is_distracted = True
        else:
            # Head returned to FORWARD -> reset timer immediately
            self._timer_start = None
            self._is_distracted = False
            elapsed = 0.0

        head_state = "DISTRACTED" if self._is_distracted else "NORMAL"

        return {
            "head_deviated": abnormal_pose,
            "sustained_deviation": self._is_distracted,
            "deviation_duration": round(elapsed, 2),
            "timer_target": self.confirmation_seconds,
            "head_pose_valid": True,
            "head_state": head_state,
            "direction": direction,
            "pitch": round(smooth_pitch, 2),
            "yaw": round(smooth_yaw, 2),
            "roll": round(smooth_roll, 2),
        }

    def reset(self):
        """Reset tracker state."""
        self._timer_start = None
        self._is_distracted = False
        self._last_direction = "FORWARD"
        self._pitch_buf.clear()
        self._yaw_buf.clear()
        self._roll_buf.clear()
