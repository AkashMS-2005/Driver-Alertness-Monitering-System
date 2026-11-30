"""Interactive Ground-Truth Labeling & Evaluation Tool.

Guides the participant through test actions in front of the camera,
records ground-truth labels alongside real-time AI states from the WebSocket stream,
and computes Precision, Recall, TP, FP, FN, and False Alarms/Hour.
"""

import asyncio
import csv
import json
import os
import sys
import time
from pathlib import Path
import websockets

BENCHMARK_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BENCHMARK_DIR / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

TRIALS_CSV = RESULTS_DIR / "labeling_trials.csv"
FALSE_ALARMS_CSV = RESULTS_DIR / "false_alarms.csv"


class StreamCollector:
    """Listens to WebSocket stream in background and buffers recent messages."""

    def __init__(self, ws_url: str = "ws://127.0.0.1:8001/ws/ai"):
        self.ws_url = ws_url
        self.history = []
        self._running = False
        self._task = None

    async def start(self):
        self._running = True
        self._task = asyncio.create_task(self._listen())
        # Wait until connected or timeout
        for _ in range(30):
            if self.history:
                break
            await asyncio.sleep(0.1)

    async def _listen(self):
        while self._running:
            try:
                async with websockets.connect(self.ws_url, ping_interval=None) as ws:
                    print(f"[STREAM] Connected to {self.ws_url}")
                    while self._running:
                        msg = await ws.recv()
                        t_now = time.time()
                        try:
                            data = json.loads(msg)
                            data["_local_recv_time"] = t_now
                            self.history.append(data)
                            if len(self.history) > 3000:
                                self.history.pop(0)
                        except Exception:
                            continue
            except Exception as e:
                if self._running:
                    await asyncio.sleep(1.0)

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    def get_window(self, start_time: float, end_time: float):
        """Return all messages received between start_time and end_time."""
        return [
            m for m in self.history
            if start_time <= m.get("_local_recv_time", 0.0) <= end_time
        ]


def beep(freq: int = 2000, duration_ms: int = 200):
    try:
        import winsound
        winsound.Beep(freq, duration_ms)
    except Exception:
        print("\a", end="", flush=True)


def prompt_user_ready(action_title: str):
    if sys.stdin.isatty():
        try:
            print(f"\n>>> Press ENTER when you are ready to begin: {action_title} <<<", end="", flush=True)
            input()
        except Exception:
            pass


async def run_trial(collector: StreamCollector, action_name: str, duration: float, prompt_desc: str):
    print("\n" + "=" * 65)
    print(f"ACTION TRIAL: {action_name.upper()}")
    print(f"Instruction : {prompt_desc}")
    print(f"Hold action : {duration:.1f} seconds")
    print("=" * 65)
    prompt_user_ready(action_name)

    print("Get ready...")
    for i in range(3, 0, -1):
        print(f"  Starting in {i}...", flush=True)
        beep(1200, 100)
        await asyncio.sleep(1.0)

    print(f"\n>>> [START NOW: {action_name.upper()}] <<<", flush=True)
    beep(2400, 300)
    t_start = time.time()

    elapsed = 0.0
    while elapsed < duration:
        await asyncio.sleep(0.2)
        elapsed = time.time() - t_start
        print(f"  Holding... {elapsed:4.1f}s / {duration:4.1f}s", end="\r", flush=True)

    t_end = time.time()
    print(f"\n>>> [STOP: ACTION COMPLETE] <<<", flush=True)
    beep(1800, 200)

    # Allow 1.0s buffer for processing pipeline propagation
    await asyncio.sleep(1.0)
    t_eval_end = time.time()

    messages = collector.get_window(t_start, t_eval_end)
    detected_states = [m.get("state", "UNKNOWN") for m in messages]
    max_drowsiness = max([m.get("drowsiness_percentage", 0.0) for m in messages], default=0.0)
    yawn_detected = any(m.get("yawning", False) for m in messages)
    distraction_detected = any(m.get("distraction", False) for m in messages)

    has_drowsy = "DROWSY" in detected_states
    has_microsleep = "MICROSLEEP" in detected_states

    print(f"\n  Observation Results:")
    print(f"  - Total frames captured in window: {len(messages)}")
    print(f"  - Unique states observed: {set(detected_states)}")
    print(f"  - Peak drowsiness percentage: {max_drowsiness:.1f}%")
    print(f"  - Yawning flagged: {yawn_detected}")
    print(f"  - Distraction flagged: {distraction_detected}")

    return {
        "action": action_name,
        "t_start": t_start,
        "t_end": t_end,
        "duration": duration,
        "frames_evaluated": len(messages),
        "states_seen": list(set(detected_states)),
        "has_drowsy": has_drowsy,
        "has_microsleep": has_microsleep,
        "max_drowsiness": max_drowsiness,
        "yawn_detected": yawn_detected,
    }


async def run_continuous_normal(collector: StreamCollector, duration_minutes: float = 2.0):
    duration_seconds = duration_minutes * 60.0
    print("\n" + "#" * 65)
    print("CONTINUOUS NORMAL DRIVING BASELINE (FALSE ALARM EVALUATION)")
    print(f"Please sit normally in front of the camera for {duration_minutes:.1f} minutes.")
    print("Blink normally, look forward, and maintain normal facial posture.")
    print("#" * 65)

    print("Starting in 3... 2... 1...", flush=True)
    beep(2000, 250)
    await asyncio.sleep(3.0)

    t_start = time.time()
    false_drowsy_events = 0
    false_microsleep_events = 0
    prev_state = "NORMAL"

    print("Monitoring active... Press Ctrl+C to abort early.\n")
    try:
        while (time.time() - t_start) < duration_seconds:
            await asyncio.sleep(0.5)
            elapsed = time.time() - t_start
            rem = duration_seconds - elapsed

            # Check latest state
            if collector.history:
                latest = collector.history[-1]
                state = latest.get("state", "NORMAL")
                if state == "DROWSY" and prev_state != "DROWSY":
                    false_drowsy_events += 1
                    print(f"\n  [ALERT] False Drowsy Event #{false_drowsy_events} at {elapsed:.1f}s")
                elif state == "MICROSLEEP" and prev_state != "MICROSLEEP":
                    false_microsleep_events += 1
                    print(f"\n  [ALERT] False Microsleep Event #{false_microsleep_events} at {elapsed:.1f}s")
                prev_state = state

            print(f"  Elapsed: {elapsed:5.1f}s / {duration_seconds:5.1f}s | False Alerts: {false_drowsy_events + false_microsleep_events}", end="\r", flush=True)

    except KeyboardInterrupt:
        print("\nNormal baseline test ended early by user.")

    t_end = time.time()
    actual_minutes = (t_end - t_start) / 60.0
    total_false = false_drowsy_events + false_microsleep_events
    rate_per_hour = (total_false / actual_minutes) * 60.0 if actual_minutes > 0 else 0.0

    print("\n\n" + "=" * 55)
    print("FALSE ALARM SUMMARY")
    print("=" * 55)
    print(f"Test Duration        : {actual_minutes:.2f} minutes")
    print(f"False Drowsy events  : {false_drowsy_events}")
    print(f"False Microsleep     : {false_microsleep_events}")
    print(f"Total False Alarms   : {total_false}")
    print(f"False Alarms / Hour  : {rate_per_hour:.2f} per hour")
    print("=" * 55)

    with open(FALSE_ALARMS_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["duration_minutes", "false_drowsy", "false_microsleep", "total_false_alarms", "false_alarms_per_hour"])
        w.writerow([f"{actual_minutes:.2f}", false_drowsy_events, false_microsleep_events, total_false, f"{rate_per_hour:.2f}"])

    return total_false, actual_minutes, rate_per_hour


async def interactive_session():
    collector = StreamCollector("ws://127.0.0.1:8001/ws/ai")
    await collector.start()

    if not collector.history:
        print("[WARNING] No messages received yet from AI service at ws://127.0.0.1:8001/ws/ai.")
        print("Please ensure the AI service is running: cd ai-service; python -m src.main")
        print("Waiting 5 seconds for connection...")
        for _ in range(5):
            await asyncio.sleep(1.0)
            if collector.history:
                print("[INFO] AI service stream detected!")
                break

    print("\nChoose evaluation mode:")
    print("  1. Run Full Action-Based Evaluation (DROWSY, MICROSLEEP, YAWN, TALK, HEAD NOD)")
    print("  2. Run Continuous Normal Driving Baseline (False Alarms / Hour)")
    print("  3. Run Both Modes")

    choice = "3"
    if sys.stdin.isatty():
        try:
            choice = input("Enter option [1-3] (default 3): ").strip() or "3"
        except Exception:
            choice = "3"

    trials_results = []

    if choice in ("1", "3"):
        # Protocol of test actions
        test_actions = [
            ("normal_driving_1", 3.0, "Look straight ahead and blink normally.", "NORMAL"),
            ("eyes_closed_2s_1", 2.0, "Close both eyes completely for 2.0 seconds.", "DROWSY"),
            ("eyes_closed_2s_2", 2.0, "Close both eyes completely for 2.0 seconds.", "DROWSY"),
            ("eyes_closed_4s_1", 4.0, "Close both eyes completely for 4.0 seconds (Microsleep).", "MICROSLEEP"),
            ("eyes_closed_4s_2", 4.0, "Close both eyes completely for 4.0 seconds (Microsleep).", "MICROSLEEP"),
            ("yawn_2s", 3.0, "Open mouth wide as in a yawn for 2.5 to 3 seconds.", "YAWN"),
            ("talking_short", 3.0, "Talk naturally or move lips rapidly without yawning.", "TALKING"),
            ("head_nod_pitch", 3.0, "Tilt your head downwards (nodding) as if nodding off.", "HEAD_NOD"),
            ("normal_driving_2", 3.0, "Look straight ahead and blink normally.", "NORMAL"),
        ]

        print(f"\nStarting {len(test_actions)} Action Trials...")
        for name, dur, desc, ground_truth in test_actions:
            res = await run_trial(collector, name, dur, desc)
            res["ground_truth"] = ground_truth
            trials_results.append(res)
            await asyncio.sleep(2.0)

        # Compute TP, FP, FN
        # Drowsy class
        tp_drowsy = sum(1 for t in trials_results if t["ground_truth"] == "DROWSY" and t["has_drowsy"])
        fn_drowsy = sum(1 for t in trials_results if t["ground_truth"] == "DROWSY" and not t["has_drowsy"])
        fp_drowsy = sum(1 for t in trials_results if t["ground_truth"] in ("NORMAL", "TALKING") and t["has_drowsy"])

        prec_drowsy = tp_drowsy / (tp_drowsy + fp_drowsy) if (tp_drowsy + fp_drowsy) > 0 else 0.0
        rec_drowsy = tp_drowsy / (tp_drowsy + fn_drowsy) if (tp_drowsy + fn_drowsy) > 0 else 0.0

        # Microsleep class
        tp_micro = sum(1 for t in trials_results if t["ground_truth"] == "MICROSLEEP" and t["has_microsleep"])
        fn_micro = sum(1 for t in trials_results if t["ground_truth"] == "MICROSLEEP" and not t["has_microsleep"])
        fp_micro = sum(1 for t in trials_results if t["ground_truth"] in ("NORMAL", "TALKING", "DROWSY", "YAWN") and t["has_microsleep"])

        prec_micro = tp_micro / (tp_micro + fp_micro) if (tp_micro + fp_micro) > 0 else 0.0
        rec_micro = tp_micro / (tp_micro + fn_micro) if (tp_micro + fn_micro) > 0 else 0.0

        print("\n" + "=" * 65)
        print("ACTION EVALUATION RESULTS (DETECTION PRECISION & RECALL)")
        print("=" * 65)
        print(f"Drowsy     : TP={tp_drowsy}, FP={fp_drowsy}, FN={fn_drowsy} | Precision={prec_drowsy:.3f}, Recall={rec_drowsy:.3f}")
        print(f"Microsleep : TP={tp_micro}, FP={fp_micro}, FN={fp_micro} | Precision={prec_micro:.3f}, Recall={rec_micro:.3f}")
        print("=" * 65)

        # Save trials CSV
        with open(TRIALS_CSV, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["action", "ground_truth", "duration", "frames", "has_drowsy", "has_microsleep", "max_drowsiness", "yawn_detected"])
            for t in trials_results:
                w.writerow([
                    t["action"],
                    t["ground_truth"],
                    f"{t['duration']:.1f}",
                    t["frames_evaluated"],
                    int(t["has_drowsy"]),
                    int(t["has_microsleep"]),
                    f"{t['max_drowsiness']:.1f}",
                    int(t["yawn_detected"]),
                ])

    if choice in ("2", "3"):
        await run_continuous_normal(collector, duration_minutes=2.0)

    await collector.stop()
    print(f"\n[DONE] Raw CSV logs saved to {RESULTS_DIR}")


if __name__ == "__main__":
    asyncio.run(interactive_session())

