"""DAMS Benchmark Instrumentation Module.

Provides lightweight, zero-overhead hooks for real performance logging
when DAMS_BENCHMARK=1. When disabled, overhead is zero.
"""

import csv
import os
import time
from pathlib import Path

# Paths
BENCHMARK_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BENCHMARK_DIR / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

# Master toggle
IS_BENCHMARK_ENABLED = os.environ.get("DAMS_BENCHMARK", "").strip().lower() in ("1", "true", "yes")


class FrameLatencyLogger:
    """Logs frame-to-state latency for every processed video frame."""

    def __init__(self, output_path: Path | None = None):
        self.output_path = output_path or (RESULTS_DIR / "frame_to_state_latency.csv")
        self._file = None
        self._writer = None
        self.frame_count = 0

    def open(self):
        if not IS_BENCHMARK_ENABLED:
            return
        is_new = not self.output_path.exists() or self.output_path.stat().st_size == 0
        self._file = open(self.output_path, "a", newline="", encoding="utf-8")
        self._writer = csv.writer(self._file)
        if is_new:
            self._writer.writerow([
                "frame_index",
                "timestamp_iso",
                "t_capture_perf",
                "t_state_perf",
                "latency_ms",
                "state",
                "ear",
                "mar",
                "perclos",
                "fused_risk",
                "landmarks_found",
            ])
            self._file.flush()

    def log(
        self,
        frame_index: int,
        t_capture: float,
        t_state: float,
        state: str,
        ear: float,
        mar: float,
        perclos: float,
        fused_risk: float,
        landmarks_found: bool = True,
    ):
        if not IS_BENCHMARK_ENABLED or not self._writer:
            return
        latency_ms = (t_state - t_capture) * 1000.0
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + f".{int((time.time() % 1) * 1000):03d}Z"
        self._writer.writerow([
            frame_index,
            now_iso,
            f"{t_capture:.6f}",
            f"{t_state:.6f}",
            f"{latency_ms:.3f}",
            state,
            f"{ear:.4f}",
            f"{mar:.4f}",
            f"{perclos:.2f}",
            f"{fused_risk:.4f}",
            int(landmarks_found),
        ])
        self.frame_count += 1
        if self.frame_count % 30 == 0 and self._file:
            self._file.flush()

    def close(self):
        if self._file:
            self._file.flush()
            self._file.close()
            self._file = None
            self._writer = None


class FPSLogger:
    """Logs processed frames per second over 1-second intervals."""

    def __init__(self, output_path: Path | None = None):
        self.output_path = output_path or (RESULTS_DIR / "fps_processing_rate.csv")
        self._file = None
        self._writer = None

    def open(self):
        if not IS_BENCHMARK_ENABLED:
            return
        is_new = not self.output_path.exists() or self.output_path.stat().st_size == 0
        self._file = open(self.output_path, "a", newline="", encoding="utf-8")
        self._writer = csv.writer(self._file)
        if is_new:
            self._writer.writerow([
                "second_index",
                "timestamp_iso",
                "frames_processed",
                "elapsed_seconds",
                "fps",
            ])
            self._file.flush()

    def log(self, second_index: int, frames_processed: int, elapsed_seconds: float, fps: float):
        if not IS_BENCHMARK_ENABLED or not self._writer:
            return
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self._writer.writerow([
            second_index,
            now_iso,
            frames_processed,
            f"{elapsed_seconds:.4f}",
            f"{fps:.2f}",
        ])
        if self._file:
            self._file.flush()

    def close(self):
        if self._file:
            self._file.flush()
            self._file.close()
            self._file = None
            self._writer = None


class SMSBenchmarkLogger:
    """Logs Event-to-SMS timestamps and status."""

    def __init__(self, output_path: Path | None = None):
        self.output_path = output_path or (RESULTS_DIR / "event_to_sms.csv")

    def log(
        self,
        emergency_id: str,
        t_trigger: float,
        t_accepted: float,
        status: str,
        provider: str = "twilio",
        sid: str = "",
        is_simulated: bool = False,
        error: str = "",
    ):
        is_new = not self.output_path.exists() or self.output_path.stat().st_size == 0
        with open(self.output_path, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if is_new:
                w.writerow([
                    "emergency_id",
                    "timestamp_iso",
                    "t_trigger_perf",
                    "t_accepted_perf",
                    "duration_seconds",
                    "status",
                    "provider",
                    "message_sid",
                    "is_simulated",
                    "error",
                ])
            duration = t_accepted - t_trigger if t_accepted > 0 and t_trigger > 0 else 0.0
            now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            w.writerow([
                emergency_id,
                now_iso,
                f"{t_trigger:.6f}",
                f"{t_accepted:.6f}",
                f"{duration:.4f}",
                status,
                provider,
                sid,
                int(is_simulated),
                error,
            ])


# Global singleton instances
frame_logger = FrameLatencyLogger()
fps_logger = FPSLogger()
sms_logger = SMSBenchmarkLogger()

