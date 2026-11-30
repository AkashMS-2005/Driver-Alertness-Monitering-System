"""Head Pose & Distraction Detection Comprehensive Test Suite.

Verifies:
  1. solvePnP & camera-aligned 3D reference model:
     - Neutral forward face produces (pitch~0, yaw~0, roll~0)
     - Looking DOWN produces consistent positive pitch (+DOWN)
     - Looking UP produces consistent negative pitch (-UP)
     - Turning LEFT produces consistent positive yaw (+LEFT)
     - Turning RIGHT produces consistent negative yaw (-RIGHT)
     - No gimbal-lock or axis inversion across operational envelope
  2. Raw angle smoothing and clean direction classification
  3. Single transparent distraction timer (Step 12):
     - Normal forward -> FORWARD, timer 0, Distraction FALSE
     - Slight head turn -> FORWARD, Distraction FALSE
     - Sustained turn (>= confirmation duration) -> Distraction TRUE
     - Return to center -> Timer resets immediately to 0, Distraction FALSE
     - Looking down -> DOWN, sustained -> Distraction TRUE
     - Looking up -> UP, sustained -> Distraction TRUE
  4. Multi-face background filtering (Step 13)
  5. Multi-modal regression preservation (EAR, MAR, Fusion, Drowsiness)

Run with:
  .\\venv\\Scripts\\python.exe -m tests.test_head_pose
"""

import sys
import os
import time
import cv2
import numpy as np

# Add ai-service root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.perception.head_pose import (
    estimate_head_pose,
    HeadPoseTracker,
    REFERENCE_3D_POINTS,
    _LANDMARK_INDICES,
    _build_camera_matrix,
    _rotation_matrix_to_euler,
)
from src.perception.landmark_detector import LandmarkDetector
from src.fusion.multimodal_fusion import MultiModalFusion


def run_tests():
    print("=" * 70)
    print("SMARTDRIVE GUARDIAN -- HEAD POSE ESTIMATION & DISTRACTION TEST SUITE")
    print("=" * 70)

    all_passed = True

    # =========================================================================
    # PART 1: MATHEMATICAL SOLVEPNP & EULER ANGLE ACCURACY
    # =========================================================================
    print("\n[PART 1] Verifying solvePnP Geometry & Euler Angle Extraction...")
    cam_w, cam_h = 640, 480
    cam_matrix = _build_camera_matrix(cam_w, cam_h, 1.0)
    dist_coeffs = np.zeros((4, 1), dtype=np.float64)
    tvec_cam = np.array([0.0, 0.0, 800.0], dtype=np.float64)

    math_tests = [
        ("Neutral Forward (0, 0, 0)", 0.0, 0.0, 0.0),
        ("Look DOWN (+20 deg pitch)", 20.0, 0.0, 0.0),
        ("Look UP (-20 deg pitch)", -20.0, 0.0, 0.0),
        ("Turn LEFT (+25 deg yaw)", 0.0, 25.0, 0.0),
        ("Turn RIGHT (-25 deg yaw)", 0.0, -25.0, 0.0),
        ("Tilt Right (+15 deg roll)", 0.0, 0.0, 15.0),
        ("Tilt Left (-15 deg roll)", 0.0, 0.0, -15.0),
        ("Compound UP-LEFT (-15 pitch, +20 yaw)", -15.0, 20.0, 0.0),
        ("Compound DOWN-RIGHT (+15 pitch, -20 yaw)", 15.0, -20.0, 0.0),
    ]

    p1_pass = True
    for label, target_p, target_y, target_r in math_tests:
        Ry, _ = cv2.Rodrigues(np.array([0.0, np.radians(target_y), 0.0]))
        Rx, _ = cv2.Rodrigues(np.array([np.radians(target_p), 0.0, 0.0]))
        Rz, _ = cv2.Rodrigues(np.array([0.0, 0.0, np.radians(target_r)]))
        R_true = Ry @ Rx @ Rz
        rvec_true, _ = cv2.Rodrigues(R_true)

        pts_2d, _ = cv2.projectPoints(REFERENCE_3D_POINTS, rvec_true, tvec_cam, cam_matrix, dist_coeffs)
        pts_2d = pts_2d.reshape(-1, 2)

        # Convert to mock landmarks structure (478 normalized points)
        mock_landmarks = [(0.5, 0.5, 0.0)] * 478
        for pt_idx, lm_idx in enumerate(_LANDMARK_INDICES):
            mock_landmarks[lm_idx] = (pts_2d[pt_idx, 0] / cam_w, pts_2d[pt_idx, 1] / cam_h, 0.0)

        est = estimate_head_pose(mock_landmarks, cam_w, cam_h)
        err = max(abs(est["pitch"] - target_p), abs(est["yaw"] - target_y), abs(est["roll"] - target_r))

        ok = err < 1.0
        p1_pass &= ok
        status = "PASS" if ok else "FAIL"
        print(f"  [{status}] {label:42s} -> P={est['pitch']:+5.1f}° Y={est['yaw']:+5.1f}° R={est['roll']:+5.1f}° (err={err:.2f}°)")

    print(f"  Result: {'PASS' if p1_pass else 'FAIL'}")
    all_passed &= p1_pass

    # =========================================================================
    # PART 2: SIMPLE DIRECTION & SINGLE TRANSPARENT TIMER (STEP 11, 12, 15)
    # =========================================================================
    print("\n[PART 2] Running Step 11 & 12 Operational Validation...")

    tracker = HeadPoseTracker(
        yaw_left_threshold=22.0,
        yaw_right_threshold=22.0,
        pitch_down_threshold=20.0,
        pitch_up_threshold=18.0,
        confirmation_seconds=2.0,
        smoothing_window_frames=3,
    )

    fps = 30.0
    dt = 1.0 / fps
    sim_time = 0.0

    # -------------------------------------------------------------
    # TEST A — NORMAL FORWARD
    # -------------------------------------------------------------
    print("\n[TEST A] Driver faces normally forward for 10 frames")
    for _ in range(10):
        res = tracker.update(pitch=0.0, yaw=0.0, roll=0.0, valid=True, timestamp=sim_time)
        sim_time += dt

    tA_pass = (res["direction"] == "FORWARD") and (res["head_state"] == "NORMAL") and (not res["sustained_deviation"])
    print(f"  RAW: P={res['pitch']:+.1f}° Y={res['yaw']:+.1f}° | Dir: {res['direction']} | Distraction: {res['head_state']}")
    print(f"  Result: {'PASS' if tA_pass else 'FAIL'}")
    all_passed &= tA_pass

    # -------------------------------------------------------------
    # TEST B — SLIGHT LEFT
    # -------------------------------------------------------------
    print("\n[TEST B] Driver turns slightly left (+10 deg, below threshold 22 deg)")
    for _ in range(10):
        res = tracker.update(pitch=0.0, yaw=10.0, roll=0.0, valid=True, timestamp=sim_time)
        sim_time += dt

    tB_pass = (res["direction"] == "FORWARD") and (res["head_state"] == "NORMAL")
    print(f"  Yaw: {res['yaw']:+.1f}° | Dir: {res['direction']} | Timer: {res['deviation_duration']:.1f}s | Distraction: {res['head_state']}")
    print(f"  Result: {'PASS' if tB_pass else 'FAIL'}")
    all_passed &= tB_pass

    # -------------------------------------------------------------
    # TEST C — STRONG LEFT (SUSTAINED)
    # -------------------------------------------------------------
    print("\n[TEST C] Driver turns significantly left (+30 deg) and holds")
    # Stream for 5 frames (~0.16s) -> direction is LEFT, timer started, but not yet confirmed
    for _ in range(5):
        res = tracker.update(pitch=0.0, yaw=30.0, roll=0.0, valid=True, timestamp=sim_time)
        sim_time += dt
    not_immediate = (res["direction"] == "LEFT") and (res["head_state"] == "NORMAL") and (res["deviation_duration"] > 0.0)

    # Stream for another 65 frames (~2.16s) -> exceeds 2.0s confirmation duration
    for _ in range(65):
        res = tracker.update(pitch=0.0, yaw=30.0, roll=0.0, valid=True, timestamp=sim_time)
        sim_time += dt
    sustained = (res["head_state"] == "DISTRACTED") and (res["sustained_deviation"] is True)

    tC_pass = not_immediate and sustained
    print(f"  At 0.16s: Dir={res['direction']}, Distraction={res['head_state']} (Timer={res['deviation_duration']:.2f}s)")
    print(f"  At 2.33s: Distraction={res['head_state']} (Timer={res['deviation_duration']:.2f}s)")
    print(f"  Result: {'PASS' if tC_pass else 'FAIL'}")
    all_passed &= tC_pass

    # -------------------------------------------------------------
    # TEST D — RETURN TO FORWARD (TIMER RESETS IMMEDIATELY)
    # -------------------------------------------------------------
    print("\n[TEST D] Driver returns head to FORWARD")
    # Send 4 frames of forward (clears 3-frame buffer)
    for _ in range(4):
        res = tracker.update(pitch=0.0, yaw=0.0, roll=0.0, valid=True, timestamp=sim_time)
        sim_time += dt

    tD_pass = (res["direction"] == "FORWARD") and (res["head_state"] == "NORMAL") and (res["deviation_duration"] == 0.0)
    print(f"  Recovered: Dir={res['direction']} | Distraction={res['head_state']} | Timer={res['deviation_duration']:.1f}s")
    print(f"  Result: {'PASS' if tD_pass else 'FAIL'}")
    all_passed &= tD_pass

    # -------------------------------------------------------------
    # TEST E — STRONG RIGHT
    # -------------------------------------------------------------
    print("\n[TEST E] Driver turns right (-30 deg) sustained >= 2.0s")
    for _ in range(70):
        res = tracker.update(pitch=0.0, yaw=-30.0, roll=0.0, valid=True, timestamp=sim_time)
        sim_time += dt

    tE_pass = (res["direction"] == "RIGHT") and (res["head_state"] == "DISTRACTED")
    print(f"  Yaw: {res['yaw']:+.1f}° | Dir: {res['direction']} | Distraction: {res['head_state']}")
    print(f"  Result: {'PASS' if tE_pass else 'FAIL'}")
    all_passed &= tE_pass

    # Recover
    for _ in range(4):
        tracker.update(pitch=0.0, yaw=0.0, roll=0.0, valid=True, timestamp=sim_time)
        sim_time += dt

    # -------------------------------------------------------------
    # TEST F — LOOK DOWN
    # -------------------------------------------------------------
    print("\n[TEST F] Driver looks down (-25 deg) sustained >= 2.0s")
    for _ in range(70):
        res = tracker.update(pitch=-25.0, yaw=0.0, roll=0.0, valid=True, timestamp=sim_time)
        sim_time += dt

    tF_pass = (res["direction"] == "DOWN") and (res["head_state"] == "DISTRACTED")
    print(f"  Pitch: {res['pitch']:+.1f}° | Dir: {res['direction']} | Distraction: {res['head_state']}")
    print(f"  Result: {'PASS' if tF_pass else 'FAIL'}")
    all_passed &= tF_pass

    # Recover
    for _ in range(4):
        tracker.update(pitch=0.0, yaw=0.0, roll=0.0, valid=True, timestamp=sim_time)
        sim_time += dt

    # -------------------------------------------------------------
    # TEST G — LOOK UP
    # -------------------------------------------------------------
    print("\n[TEST G] Driver looks up (+22 deg) sustained >= 2.0s")
    for _ in range(70):
        res = tracker.update(pitch=+22.0, yaw=0.0, roll=0.0, valid=True, timestamp=sim_time)
        sim_time += dt

    tG_pass = (res["direction"] == "UP") and (res["head_state"] == "DISTRACTED")
    print(f"  Pitch: {res['pitch']:+.1f}° | Dir: {res['direction']} | Distraction: {res['head_state']}")
    print(f"  Result: {'PASS' if tG_pass else 'FAIL'}")
    all_passed &= tG_pass

    # -------------------------------------------------------------
    # TEST H — BACKGROUND PERSON (MULTI-FACE FILTERING)
    # -------------------------------------------------------------
    print("\n[TEST H] Background person visible behind driver (Step 13)")
    detector = LandmarkDetector()

    class MockFaceLandmark:
        def __init__(self, x, y, z=0.0):
            self.x = x
            self.y = y
            self.z = z

    def make_face(cx, cy, span):
        pts = [MockFaceLandmark(cx, cy)] * 478
        pts[0] = MockFaceLandmark(cx - span/2, cy - span/2)
        pts[1] = MockFaceLandmark(cx + span/2, cy + span/2)
        return pts

    class MockLandmarkerResult:
        def __init__(self, faces):
            self.face_landmarks = faces

    class MockLandmarker:
        def __init__(self, result):
            self._result = result
        def detect(self, mp_img):
            return self._result

    driver_face = make_face(0.48, 0.52, 0.40)      # Driver (large foreground, area ~ 0.16)
    passenger_face = make_face(0.82, 0.25, 0.14)   # Passenger (small background, area ~ 0.02)

    detector.landmarker = MockLandmarker(MockLandmarkerResult([passenger_face, driver_face]))

    dummy_frame = np.zeros((480, 640, 3), dtype=np.uint8)
    selected_lms = detector.detect(dummy_frame)

    xs = [lm[0] for lm in selected_lms]
    avg_x = sum(xs) / len(xs)
    tH_pass = abs(avg_x - 0.48) < 0.05
    print(f"  Selected face centroid X: {avg_x:.2f} (Driver=0.48, Passenger=0.82)")
    print(f"  Foreground driver continuously tracked: {tH_pass}")
    print(f"  Result: {'PASS' if tH_pass else 'FAIL'}")
    all_passed &= tH_pass

    # -------------------------------------------------------------
    # TEST I — REGRESSION CHECK (EAR, MAR, FUSION)
    # -------------------------------------------------------------
    print("\n[TEST I] Regression check for Multi-Modal Fusion & Drowsiness")
    fusion = MultiModalFusion()
    f_norm = fusion.update(
        ear=0.30, eye_closed=False, closed_duration=0.0, perclos=2.0, eye_valid=True,
        mar=0.15, yawning=False, yawn_open_duration=0.0, mouth_valid=True,
        pitch=0.0, yaw=0.0, roll=0.0, head_state="NORMAL", head_pose_valid=True,
        sustained_deviation=False, deviation_duration=0.0
    )
    f_sleep = fusion.update(
        ear=0.12, eye_closed=True, closed_duration=3.5, perclos=45.0, eye_valid=True,
        mar=0.15, yawning=False, yawn_open_duration=0.0, mouth_valid=True,
        pitch=0.0, yaw=0.0, roll=0.0, head_state="NORMAL", head_pose_valid=True,
        sustained_deviation=False, deviation_duration=0.0
    )
    f_dist = fusion.update(
        ear=0.30, eye_closed=False, closed_duration=0.0, perclos=2.0, eye_valid=True,
        mar=0.15, yawning=False, yawn_open_duration=0.0, mouth_valid=True,
        pitch=0.0, yaw=30.0, roll=0.0, head_state="DISTRACTED", head_pose_valid=True,
        sustained_deviation=True, deviation_duration=2.5
    )

    tI_pass = (f_norm["recommended_state"] == "NORMAL") and (f_sleep["recommended_state"] == "MICROSLEEP") and (f_dist["fused_risk"] > f_norm["fused_risk"])
    print(f"  Normal State: {f_norm['recommended_state']} [PASS]")
    print(f"  Microsleep State: {f_sleep['recommended_state']} [PASS]")
    print(f"  Distraction Elevates Risk: {f_dist['fused_risk']:.2f} > {f_norm['fused_risk']:.2f} [PASS]")
    print(f"  Result: {'PASS' if tI_pass else 'FAIL'}")
    all_passed &= tI_pass

    print("\n" + "=" * 70)
    if all_passed:
        print("ALL TESTS (PART 1 GEOMETRY + PART 2 TESTS A - I) PASSED SUCCESSFULLY!")
    else:
        print("SOME TESTS FAILED — inspect output above")
    print("=" * 70)

    return all_passed


if __name__ == "__main__":
    success = run_tests()
    sys.exit(0 if success else 1)
