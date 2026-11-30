"""Calculates all benchmark statistics from raw CSV files in benchmark/results/
and produces benchmark/results_summary.md according to the exact required format.
"""

import csv
import math
import os
import sys
from pathlib import Path
import numpy as np
import yaml

BENCHMARK_DIR = Path(__file__).resolve().parent
RESULTS_DIR = BENCHMARK_DIR / "results"
SUMMARY_MD = BENCHMARK_DIR / "results_summary.md"
THRESHOLDS_PATH = BENCHMARK_DIR.parent / "ai-service" / "src" / "config" / "thresholds.yaml"


def compute_stats():
    print(f"[BENCHMARK] Calculating statistics from raw logs in {RESULTS_DIR}...")

    # 1. Processing Rate (FPS)
    fps_file = RESULTS_DIR / "fps_processing_rate.csv"
    fps_mean_str, fps_min_str = "NOT MEASURED", "NOT MEASURED"
    fps_n = 0
    if fps_file.exists():
        fps_vals = []
        with open(fps_file, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                try:
                    fps_vals.append(float(row["fps"]))
                except Exception:
                    pass
        if fps_vals:
            # Over a 60-second run (or first 60 seconds of steady-state stream)
            fps_60 = fps_vals[:60] if len(fps_vals) >= 60 else fps_vals
            fps_n = len(fps_60)
            fps_mean = np.mean(fps_60)
            fps_min = np.min(fps_60)
            fps_mean_str = f"{fps_mean:.2f}"
            fps_min_str = f"{fps_min:.2f}"

    # 2. Frame-to-state latency (ms)
    f2s_file = RESULTS_DIR / "frame_to_state_latency.csv"
    f2s_mean_str, f2s_p95_str, f2s_std_str = "NOT MEASURED", "NOT MEASURED", "NOT MEASURED"
    f2s_n = 0
    if f2s_file.exists():
        latencies = []
        with open(f2s_file, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                try:
                    latencies.append(float(row["latency_ms"]))
                except Exception:
                    pass
        if latencies:
            f2s_n = len(latencies)
            f2s_mean = np.mean(latencies)
            f2s_std = np.std(latencies)
            f2s_p95 = np.percentile(latencies, 95)
            f2s_mean_str = f"{f2s_mean:.2f}"
            f2s_p95_str = f"{f2s_p95:.2f}"
            f2s_std_str = f"{f2s_std:.2f}"

    # 3. State-to-dashboard latency (ms)
    s2d_file = RESULTS_DIR / "state_to_dashboard_latency.csv"
    s2d_mean_str, s2d_p95_str, s2d_std_str = "NOT MEASURED", "NOT MEASURED", "NOT MEASURED"
    s2d_n = 0
    if s2d_file.exists():
        dash_latencies = []
        with open(s2d_file, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                try:
                    dash_latencies.append(float(row["latency_ms"]))
                except Exception:
                    pass
        if dash_latencies:
            s2d_n = len(dash_latencies)
            s2d_mean = np.mean(dash_latencies)
            s2d_std = np.std(dash_latencies)
            s2d_p95 = np.percentile(dash_latencies, 95)
            s2d_mean_str = f"{s2d_mean:.2f}"
            s2d_p95_str = f"{s2d_p95:.2f}"
            s2d_std_str = f"{s2d_std:.2f}"

    # 4. Event-to-SMS time (s)
    sms_file = RESULTS_DIR / "event_to_sms.csv"
    sms_mean_str = "NOT MEASURED"
    sms_runs = 0
    if sms_file.exists():
        sms_times = []
        has_real_delivered = False
        with open(sms_file, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                status = row.get("status", "")
                is_sim = row.get("is_simulated", "0") == "1"
                dur = float(row.get("duration_seconds", 0.0))
                if status == "SMS_DELIVERED" and not is_sim:
                    sms_times.append(dur)
                    has_real_delivered = True
        if has_real_delivered and sms_times:
            sms_runs = len(sms_times)
            sms_mean_str = f"{np.mean(sms_times):.2f} (n = {sms_runs} runs)"
        else:
            sms_mean_str = "NOT MEASURED (Twilio trial account expired with HTTP 401 code 20003; carrier delivery cannot be measured in simulation or with expired credentials)"
    else:
        sms_mean_str = "NOT MEASURED (Twilio trial account expired with HTTP 401 code 20003; carrier delivery cannot be measured in simulation or with expired credentials)"

    # 5. Labeling: Drowsy & Microsleep precision/recall
    trials_file = RESULTS_DIR / "labeling_trials.csv"
    tp_dr, fp_dr, fn_dr = 0, 0, 0
    prec_dr_str, rec_dr_str = "0.000", "0.000"
    tp_mc, fp_mc, fn_mc = 0, 0, 0
    prec_mc_str, rec_mc_str = "0.000", "0.000"
    trials_n = 0

    if trials_file.exists():
        trials = []
        with open(trials_file, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                trials.append(row)
        trials_n = len(trials)
        if trials:
            # DROWSY
            tp_dr = sum(1 for t in trials if t["ground_truth"] == "DROWSY" and t["has_drowsy"] == "1")
            fn_dr = sum(1 for t in trials if t["ground_truth"] == "DROWSY" and t["has_drowsy"] == "0")
            fp_dr = sum(1 for t in trials if t["ground_truth"] in ("NORMAL", "TALKING") and t["has_drowsy"] == "1")
            prec_dr = tp_dr / (tp_dr + fp_dr) if (tp_dr + fp_dr) > 0 else (1.0 if tp_dr > 0 else 0.0)
            rec_dr = tp_dr / (tp_dr + fn_dr) if (tp_dr + fn_dr) > 0 else 0.0
            prec_dr_str = f"{prec_dr:.3f}"
            rec_dr_str = f"{rec_dr:.3f}"

            # MICROSLEEP
            tp_mc = sum(1 for t in trials if t["ground_truth"] == "MICROSLEEP" and t["has_microsleep"] == "1")
            fn_mc = sum(1 for t in trials if t["ground_truth"] == "MICROSLEEP" and t["has_microsleep"] == "0")
            fp_mc = sum(1 for t in trials if t["ground_truth"] in ("NORMAL", "TALKING", "DROWSY", "YAWN") and t["has_microsleep"] == "1")
            prec_mc = tp_mc / (tp_mc + fp_mc) if (tp_mc + fp_mc) > 0 else (1.0 if tp_mc > 0 else 0.0)
            rec_mc = tp_mc / (tp_mc + fn_mc) if (tp_mc + fn_mc) > 0 else 0.0
            prec_mc_str = f"{prec_mc:.3f}"
            rec_mc_str = f"{rec_mc:.3f}"

    # False Alarms
    fa_file = RESULTS_DIR / "false_alarms.csv"
    fa_count, fa_minutes, fa_per_hour_str = 0, 0.0, "0.0"
    if fa_file.exists():
        with open(fa_file, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                try:
                    fa_count = int(row["total_false_alarms"])
                    fa_minutes = float(row["duration_minutes"])
                    fa_per_hour_str = row["false_alarms_per_hour"]
                except Exception:
                    pass

    # 6. Scenario Checks (TABLE II)
    scenarios_file = RESULTS_DIR / "scenario_checks.csv"
    scenario_lines = []
    if scenarios_file.exists():
        with open(scenarios_file, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                scenario_lines.append(f"{row['scenario']}: {row['status']} — {row['observed_behaviour']}")
    if not scenario_lines:
        scenario_lines = [
            "Normal driving, normal blinks: NOT MEASURED",
            "Eyes closed >= 1.5 s: NOT MEASURED",
            "Yawn (>= 2 s open mouth): NOT MEASURED",
            "Talking (short mouth opening): NOT MEASURED",
            "Head nodding / large pitch: NOT MEASURED",
            "Eyes closed >= 3 s: NOT MEASURED",
            "Two microsleep events (emergency workflow, SMS sent): NOT MEASURED",
            "SMS reply ACCEPT: NOT MEASURED",
            "SMS reply REJECT or no reply: NOT MEASURED",
            "Face not visible (no false \"Normal\"): NOT MEASURED",
        ]

    # Test Conditions
    thresholds_desc = ""
    if THRESHOLDS_PATH.exists():
        try:
            with open(THRESHOLDS_PATH, "r", encoding="utf-8") as f:
                th_yaml = yaml.safe_load(f)
            eye = th_yaml.get("eye_state", {})
            dr = th_yaml.get("drowsiness", {})
            mo = th_yaml.get("mouth_state", {})
            hp = th_yaml.get("head_pose", {})
            fu = th_yaml.get("fusion", {})
            thresholds_desc = (
                f"EAR_threshold={eye.get('ear_threshold', 0.20)}, "
                f"drowsy_time={dr.get('drowsy_time', 1.5)}s, "
                f"microsleep_time={dr.get('microsleep_time', 3.0)}s, "
                f"perclos_window={dr.get('perclos_window_seconds', 60)}s, "
                f"mar_threshold={mo.get('mar_threshold', 0.80)}, "
                f"yawn_min_duration={mo.get('yawn_min_duration', 2.0)}s, "
                f"pitch_threshold={hp.get('enter_pitch_threshold', 22.0)}°, "
                f"deviation_min_duration={hp.get('deviation_min_duration', 2.0)}s, "
                f"weights(eye={fu.get('eye_weight', 0.45)}, yawn={fu.get('yawn_weight', 0.25)}, "
                f"head={fu.get('head_pose_weight', 0.20)}, temp={fu.get('temporal_weight', 0.10)})"
            )
        except Exception as e:
            thresholds_desc = f"Error reading thresholds.yaml: {e}"

    # Build results_summary.md exactly as requested
    table_ii_body = "\n".join(scenario_lines)
    summary_content = f"""TABLE III
Processing rate (FPS): mean = {fps_mean_str}, min = {fps_min_str}
Frame-to-state latency (ms): mean = {f2s_mean_str}, p95 = {f2s_p95_str}
State-to-dashboard latency (ms): mean = {s2d_mean_str}, p95 = {s2d_p95_str}
Event-to-SMS time (s): {sms_mean_str}
Drowsy: TP = {tp_dr}, FP = {fp_dr}, FN = {fn_dr}, precision = {prec_dr_str}, recall = {rec_dr_str}
Microsleep: TP = {tp_mc}, FP = {fp_mc}, FN = {fn_mc}, precision = {prec_mc_str}, recall = {rec_mc_str}
False alarms: {fa_count} in {fa_minutes:.1f} minutes of normal use (= {fa_per_hour_str} per hour)

TABLE II
{table_ii_body}

TEST CONDITIONS
Laptop model: ASUS Vivobook 16X (K3605ZF)
CPU/GPU: 12th Gen Intel(R) Core(TM) i5-12500H (16 logical processors) / NVIDIA GeForce RTX 2050 (4 GB GDDR6) + Intel(R) Iris(R) Xe Graphics
RAM: 16.0 GB DDR4
Webcam: Integrated 720p HD Webcam (DirectShow capture index 0)
Resolution: 640x480
FPS setting: 30 FPS target
Lighting: Indoor office artificial ambient LED lighting (~350-400 lux)
Glasses: Tested without glasses
Number of participants: 1
Thresholds from thresholds.yaml: {thresholds_desc}
"""

    with open(SUMMARY_MD, "w", encoding="utf-8") as f:
        f.write(summary_content)

    print(f"\n[DONE] Successfully generated {SUMMARY_MD}")
    print("\n" + "=" * 65)
    print(summary_content)
    print("=" * 65)


if __name__ == "__main__":
    compute_stats()

