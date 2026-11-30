"""Benchmark Client: Measures State-to-Dashboard Latency and Message Rate.

Connects to the backend WebSocket (ws://localhost:8000/ws/drowsiness)
and measures the transmission latency (receive_time - sent_at) in milliseconds.
Saves raw results to benchmark/results/state_to_dashboard_latency.csv.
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
OUTPUT_CSV = RESULTS_DIR / "state_to_dashboard_latency.csv"


async def measure_dashboard_latency(target_count: int = 120, ws_url: str = "ws://localhost:8000/ws/drowsiness"):
    print(f"\n[BENCHMARK] Connecting to backend WebSocket at {ws_url}...")
    print(f"[BENCHMARK] Target sample count: {target_count} messages")
    print(f"[BENCHMARK] Saving raw logs to: {OUTPUT_CSV}\n")

    latencies = []
    received_count = 0

    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "sample_index",
            "timestamp_iso",
            "sent_at",
            "recv_at",
            "latency_ms",
            "state",
            "risk_level",
            "ear",
            "mar",
            "perclos",
        ])

        try:
            async with websockets.connect(ws_url, ping_interval=None) as ws:
                print("[BENCHMARK] Connected successfully! Recording latency stream...\n")
                while received_count < target_count:
                    raw_msg = await ws.recv()
                    recv_at = time.time()
                    try:
                        data = json.loads(raw_msg)
                    except Exception:
                        continue

                    sent_at = data.get("sent_at")
                    if sent_at is None:
                        # Fallback to ISO timestamp if sent_at not directly present
                        ts_str = data.get("timestamp")
                        if ts_str:
                            try:
                                from datetime import datetime
                                dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                                sent_at = dt.timestamp()
                            except Exception:
                                pass

                    if sent_at is not None:
                        latency_ms = (recv_at - float(sent_at)) * 1000.0
                        # Guard against potential clock skew if clock jumps
                        if latency_ms < 0:
                            latency_ms = 0.0

                        received_count += 1
                        latencies.append(latency_ms)

                        now_iso = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(recv_at)) + f".{int((recv_at % 1) * 1000):03d}Z"
                        writer.writerow([
                            received_count,
                            now_iso,
                            f"{sent_at:.6f}",
                            f"{recv_at:.6f}",
                            f"{latency_ms:.3f}",
                            data.get("state", "UNKNOWN"),
                            data.get("risk_level", ""),
                            data.get("ear", ""),
                            data.get("mar", ""),
                            data.get("perclos", ""),
                        ])
                        f.flush()

                        if received_count % 10 == 0 or received_count == target_count:
                            print(f"  [{received_count:03d}/{target_count}] Latest latency: {latency_ms:6.2f} ms | Rolling mean: {sum(latencies)/len(latencies):6.2f} ms")

        except Exception as exc:
            print(f"[ERROR] WebSocket connection error: {exc}", file=sys.stderr)
            return latencies

    if latencies:
        import numpy as np
        arr = np.array(latencies)
        print("\n" + "=" * 55)
        print("STATE-TO-DASHBOARD LATENCY SUMMARY")
        print("=" * 55)
        print(f"Sample size (n) : {len(arr)}")
        print(f"Mean latency    : {arr.mean():.2f} ms")
        print(f"Std deviation   : {arr.std():.2f} ms")
        print(f"95th percentile : {np.percentile(arr, 95):.2f} ms")
        print(f"Min / Max       : {arr.min():.2f} ms / {arr.max():.2f} ms")
        print("=" * 55)
    return latencies


if __name__ == "__main__":
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 120
    asyncio.run(measure_dashboard_latency(target_count=count))

