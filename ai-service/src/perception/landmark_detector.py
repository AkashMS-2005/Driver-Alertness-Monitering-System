"""Face landmark detection using MediaPipe FaceLandmarker."""

import logging
import numpy as np
from pathlib import Path

import mediapipe as mp
# pyrefly: ignore [missing-import]
from mediapipe.tasks import python as mp_python
# pyrefly: ignore [missing-import]
from mediapipe.tasks.python import vision as mp_vision

logger = logging.getLogger("smartdrive.ai")

# Project-relative path to the model file
_MODEL_PATH = str(
    Path(__file__).resolve().parent.parent.parent / "models" / "face_landmarker.task"
)


class LandmarkDetector:
    """Detects face landmarks using MediaPipe FaceLandmarker.

    Returns 478 normalized landmarks for a single face.
    Does NOT include iris/gaze tracking.
    """

    def __init__(self, model_path=None):
        self.model_path = model_path or _MODEL_PATH
        self.landmarker = None
        # Temporal tracking to maintain driver identity across frames
        self._prev_driver_center: tuple[float, float] | None = None
        self._prev_driver_area: float | None = None

    def initialize(self) -> bool:
        """Load the FaceLandmarker model. Returns True if successful."""
        model_file = Path(self.model_path)
        if not model_file.exists():
            logger.error(f"Model file not found: {self.model_path}")
            logger.error(
                "Download it from: https://storage.googleapis.com/mediapipe-models/"
                "face_landmarker/face_landmarker/float16/latest/face_landmarker.task"
            )
            return False

        try:
            base_options = mp_python.BaseOptions(
                model_asset_path=self.model_path
            )
            options = mp_vision.FaceLandmarkerOptions(
                base_options=base_options,
                running_mode=mp_vision.RunningMode.IMAGE,
                num_faces=4,
                min_face_detection_confidence=0.5,
                min_face_presence_confidence=0.5,
                min_tracking_confidence=0.5,
            )
            self.landmarker = mp_vision.FaceLandmarker.create_from_options(options)
            logger.info("FaceLandmarker initialized successfully (multi-face aware)")
            return True
        except Exception as e:
            logger.error(f"Failed to initialize FaceLandmarker: {e}")
            return False

    def detect(self, rgb_frame):
        """Detect face landmarks in an RGB frame, selecting the primary driver face.

        When multiple faces are present (e.g. passengers in rear seat):
        - Filters out background/smaller faces (area < 50% of the largest face).
        - Maintains temporal continuity with the previously tracked driver position.
        - Prevents a passenger in the back from hijacking driver state or causing false distraction.

        Args:
            rgb_frame: numpy array in RGB format (H, W, 3)

        Returns:
            landmarks: list of (x, y, z) tuples for 478 landmarks, or None if no face.
        """
        if self.landmarker is None:
            return None

        try:
            mp_image = mp.Image(
                image_format=mp.ImageFormat.SRGB, data=rgb_frame
            )
            result = self.landmarker.detect(mp_image)

            if not result.face_landmarks:
                self._prev_driver_center = None
                self._prev_driver_area = None
                return None

            # Single face detected: direct return
            if len(result.face_landmarks) == 1:
                face = result.face_landmarks[0]
                landmarks = [(lm.x, lm.y, lm.z) for lm in face]
                xs = [lm[0] for lm in landmarks]
                ys = [lm[1] for lm in landmarks]
                self._prev_driver_center = (sum(xs) / len(xs), sum(ys) / len(ys))
                self._prev_driver_area = (max(xs) - min(xs)) * (max(ys) - min(ys))
                return landmarks

            # Multiple faces detected — select primary DRIVER face (Step 13)
            candidates = []
            max_area = 0.0
            for idx, face in enumerate(result.face_landmarks):
                lms = [(lm.x, lm.y, lm.z) for lm in face]
                xs = [p[0] for p in lms]
                ys = [p[1] for p in lms]
                min_x, max_x = min(xs), max(xs)
                min_y, max_y = min(ys), max(ys)
                w = max_x - min_x
                h = max_y - min_y
                area = w * h
                cx = sum(xs) / len(xs)
                cy = sum(ys) / len(ys)
                if area > max_area:
                    max_area = area
                candidates.append({
                    "idx": idx,
                    "lms": lms,
                    "area": area,
                    "cx": cx,
                    "cy": cy,
                    "bbox": (min_x, min_y, max_x, max_y),
                })

            # Filter out background passengers whose face is significantly smaller
            foreground = [c for c in candidates if c["area"] >= 0.50 * max_area]
            if not foreground:
                foreground = candidates

            if self._prev_driver_center is not None:
                # Continuity: select candidate closest to last driver location
                prev_cx, prev_cy = self._prev_driver_center
                best = min(
                    foreground,
                    key=lambda c: (c["cx"] - prev_cx) ** 2 + (c["cy"] - prev_cy) ** 2
                )
            else:
                # First frame with multiple faces: pick largest face (closest to camera)
                best = max(foreground, key=lambda c: c["area"])

            self._prev_driver_center = (best["cx"], best["cy"])
            self._prev_driver_area = best["area"]

            logger.info(
                f"[FaceSelection] number_of_faces={len(result.face_landmarks)} "
                f"selected_face_index={best['idx']} "
                f"selected_face_bbox=({best['bbox'][0]:.2f}, {best['bbox'][1]:.2f}, {best['bbox'][2]:.2f}, {best['bbox'][3]:.2f}) "
                f"selected_face_area={best['area']:.4f}"
            )
            return best["lms"]

        except Exception as e:
            logger.warning(f"Landmark detection error: {e}")
            return None

    def reset_tracking(self):
        """Reset driver identity continuity."""
        self._prev_driver_center = None
        self._prev_driver_area = None

    def close(self):
        """Release the landmarker resources."""
        if self.landmarker is not None:
            self.landmarker.close()
            self.landmarker = None
            logger.info("FaceLandmarker closed")
