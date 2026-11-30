"""
scenario_test.py  —  DAMS Functional Scenario Test  (v2 — accurate)
=====================================================================
Connects to the AI service WebSocket (ws://127.0.0.1:8001/ws/ai),
runs 8 scenarios × 3 trials each, records real system responses.

IMPROVEMENTS OVER v1
- 30-second PERCLOS-reset window before Scenario 1 and between scenarios
  so the temporal window is always clean before each test.
- Per-scenario collection windows tuned to the trigger duration.
- Cleaner CSV / table output (one concise observed_state per trial).
- Improved emergency-record query for Scenario 7.

USAGE
-----
  # Terminal 1 — backend:
  #   cd backend
  #   ..\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000

  # Terminal 2 — AI service (needs webcam):
  #   cd ai-service
  #   $env:DAMS_BENCHMARK="1"; $env:HEADLESS="1"
  #   ..\.venv\Scripts\python.exe -m src.main

  # Terminal 3 — this script:
  #   .venv\Scripts\python.exe benchmark\scenario_test.py
"""

import asyncio, csv, json, os, sys, time, datetime
from pathlib import Path
from statistics import mean

import httpx
import websockets

# ─────────────────────────────────────────────────────────────────────────────
# PATHS & SETTINGS
# ─────────────────────────────────────────────────────────────────────────────
AI_WS_URL    = "ws://127.0.0.1:8001/ws/ai"
BACKEND_URL  = "http://localhost:8000"
NUM_TRIALS   = 3
COUNTDOWN    = 3        # seconds of "get ready" before GO
RESET_SECS   = 30       # PERCLOS window reset between scenarios (look normally)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR  = PROJECT_ROOT / "benchmark" / "results"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

TRIALS_CSV = RESULTS_DIR / "scenario_trials.csv"
TABLE_MD   = PROJECT_ROOT / "benchmark" / "scenario_table.md"
TABLE_TEX  = PROJECT_ROOT / "benchmark" / "scenario_table.tex"

# ─────────────────────────────────────────────────────────────────────────────
# SCENARIO DEFINITIONS
# ─────────────────────────────────────────────────────────────────────────────
# collect_secs: how long to listen for a response after GO
# mode: "positive"  — expect event to happen (check_fn fires)
#       "negative"  — expect NO event (check_fn should NOT fire)
#       "emergency" — special: collect + query backend DB afterward

def _state(s):   return lambda m: m.get("state") == s
def _yawn(m):    return m.get("yawning") is True
def _distract(m):return m.get("distraction") is True
def _no_face(m): return m.get("head_state", "").upper() in ("UNKNOWN", "NO_FACE", "")

SCENARIOS = [
    {
        "id": 1, "name": "Normal driving / normal blinks",
        "instruction": (
            "Look at the screen naturally. Blink normally. "
            "Do NOT close your eyes for more than a blink. Keep driving posture."
        ),
        "prescribed": "State stays NORMAL throughout — no DROWSY or MICROSLEEP",
        "mode": "negative",
        "check_fn": lambda m: m.get("state") in ("DROWSY", "MICROSLEEP"),
        "collect_secs": 10,
    },
    {
        "id": 2, "name": "Eyes closed ~2 s",
        "instruction": "Close BOTH eyes fully and hold for about 2 seconds, then open normally.",
        "prescribed": "DROWSY state + audio-visual alert within ~2 s",
        "mode": "positive",
        "check_fn": _state("DROWSY"),
        "collect_secs": 10,
    },
    {
        "id": 3, "name": "Eyes closed ~4 s",
        "instruction": "Close BOTH eyes fully and hold for about 4 seconds, then open normally.",
        "prescribed": "MICROSLEEP state + critical alert within ~4 s",
        "mode": "positive",
        "check_fn": _state("MICROSLEEP"),
        "collect_secs": 12,
    },
    {
        "id": 4, "name": "Yawn (mouth open >= 2 s)",
        "instruction": (
            "Open your mouth as wide as possible (like a big yawn) "
            "and hold it open for at least 2 full seconds, then close."
        ),
        "prescribed": "yawning=True confirmed within ~2 s",
        "mode": "positive",
        "check_fn": _yawn,
        "collect_secs": 10,
    },
    {
        "id": 5, "name": "Talking (short mouth openings)",
        "instruction": (
            "Speak naturally — say a few sentences out loud with normal "
            "short mouth movements. Do NOT open wide or hold mouth open."
        ),
        "prescribed": "No yawn confirmed — yawning stays False throughout",
        "mode": "negative",
        "check_fn": _yawn,
        "collect_secs": 10,
    },
    {
        "id": 6, "name": "Head nodding / large pitch down",
        "instruction": (
            "Tilt your head DOWN sharply (chin toward chest, >22 degrees) "
            "and HOLD that position for at least 2-3 seconds. Keep the tilt."
        ),
        "prescribed": "distraction=True (sustained head deviation) within ~2 s",
        "mode": "positive",
        "check_fn": _distract,
        "collect_secs": 12,
    },
    {
        "id": 7, "name": "Two microsleep events (emergency)",
        "instruction": (
            "STEP 1: Close eyes for ~4 s (1st microsleep). "
            "STEP 2: Open eyes for 2 s (gap). "
            "STEP 3: Close eyes again for ~4 s (2nd microsleep). "
            "Then open and stay still."
        ),
        "prescribed": "Emergency record created in DB; SMS send attempted",
        "mode": "emergency",
        "check_fn": _state("MICROSLEEP"),
        "collect_secs": 16,
    },
    {
        "id": 8, "name": "Face not visible",
        "instruction": (
            "Cover the camera COMPLETELY with your palm for at least 5 seconds, "
            "then remove your hand."
        ),
        "prescribed": "head_state=UNKNOWN — face excluded, state NOT reported as NORMAL",
        "mode": "positive",
        "check_fn": _no_face,
        "collect_secs": 12,
    },
]

# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────

def beep(n=1):
    for _ in range(n):
        sys.stdout.write("\a"); sys.stdout.flush(); time.sleep(0.12)

def hr(char="─", width=65):
    print(char * width)

def banner(text, char="═"):
    print(); hr(char); print(f"  {text}"); hr(char)

def wait_enter(prompt="  Press ENTER to continue ..."):
    input(prompt)

def countdown_go(secs=COUNTDOWN):
    for i in range(secs, 0, -1):
        sys.stdout.write(f"\r  GET READY ... {i}  "); sys.stdout.flush(); time.sleep(1)
    sys.stdout.write("\r" + " " * 30 + "\r"); sys.stdout.flush()

async def perclos_reset(secs=RESET_SECS):
    """
    Stream websocket for `secs` seconds while user looks normally.
    Shows a live countdown so the user knows how long to wait.
    Returns True if the system was NORMAL for most of the window.
    """
    print(f"\n  ⏳ PERCLOS RESET — look at the camera normally for {secs} seconds ...")
    normal_count = 0
    total_count  = 0
    deadline     = time.perf_counter() + secs
    try:
        async with websockets.connect(AI_WS_URL, ping_interval=None, open_timeout=5) as ws:
            while True:
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    break
                sys.stdout.write(f"\r  Reset in {remaining:4.0f} s  "); sys.stdout.flush()
                try:
                    raw  = await asyncio.wait_for(ws.recv(), timeout=min(remaining, 1.0))
                    data = json.loads(raw)
                    total_count += 1
                    if data.get("state") == "NORMAL":
                        normal_count += 1
                except asyncio.TimeoutError:
                    pass
    except Exception as exc:
        print(f"\n  [WS ERROR during reset] {exc}")
    pct = (normal_count / total_count * 100) if total_count else 0
    print(f"\r  Reset complete. NORMAL frames: {normal_count}/{total_count} ({pct:.0f}%)  ")
    if pct < 80:
        print(f"  ⚠  WARNING: system was NORMAL only {pct:.0f}% of the reset window.")
        print("     Consider waiting a bit more before the next scenario.")
    return pct

# ─────────────────────────────────────────────────────────────────────────────
# WEBSOCKET COLLECTION
# ─────────────────────────────────────────────────────────────────────────────

async def collect(secs: float) -> list[dict]:
    """Collect all WebSocket messages for `secs` seconds. Adds _t_offset key."""
    messages = []
    deadline = time.perf_counter() + secs
    try:
        async with websockets.connect(AI_WS_URL, ping_interval=None, open_timeout=5) as ws:
            t0 = time.perf_counter()
            while time.perf_counter() < deadline:
                rem = deadline - time.perf_counter()
                if rem <= 0:
                    break
                try:
                    raw  = await asyncio.wait_for(ws.recv(), timeout=min(rem, 0.5))
                    data = json.loads(raw)
                    data["_t_offset"] = round(time.perf_counter() - t0, 4)
                    messages.append(data)
                except asyncio.TimeoutError:
                    pass
    except Exception as exc:
        print(f"\n  [WS ERROR] {exc}")
    return messages

# ─────────────────────────────────────────────────────────────────────────────
# RUN ONE TRIAL
# ─────────────────────────────────────────────────────────────────────────────

async def run_trial(sc: dict, trial_num: int) -> dict:
    sid   = sc["id"]
    mode  = sc["mode"]
    check = sc["check_fn"]
    secs  = sc["collect_secs"]

    print(f"\n  Trial {trial_num}/{NUM_TRIALS}")
    print(f"  ACTION: {sc['instruction']}")
    print()

    countdown_go(COUNTDOWN)
    beep(2)
    print("  >>> GO! <<<")
    t_start_wall = datetime.datetime.now().isoformat(timespec="milliseconds")

    messages = await collect(secs)

    # ── Find first matching message ─────────────────────────────────────────
    first_hit      = None
    response_time  = None
    hit_found      = False

    for msg in messages:
        if check(msg):
            first_hit     = msg
            response_time = msg["_t_offset"]
            hit_found     = True
            break

    n_msgs = len(messages)
    beep(1)

    # ── Interpret result per mode ───────────────────────────────────────────
    if mode == "negative":
        # Good outcome = NO hit
        success        = not hit_found
        observed_state = build_negative_obs(sid, hit_found, first_hit, response_time)
        response_time  = None   # not meaningful for negative scenarios

    elif mode == "emergency":
        # We just check for microsleep hits in the window
        ms_hits       = [m for m in messages if m.get("state") == "MICROSLEEP"]
        success       = len(ms_hits) > 0
        response_time = ms_hits[0]["_t_offset"] if ms_hits else None
        observed_state = (
            f"MICROSLEEP frames={len(ms_hits)} "
            f"(first at t={response_time:.2f}s)" if ms_hits
            else "MICROSLEEP not detected in window"
        )

    else:   # positive
        success        = hit_found
        observed_state = build_positive_obs(sid, hit_found, first_hit, response_time)

    detected_str = "YES" if success else "NO"
    print(f"  RESULT: {observed_state}  |  msgs={n_msgs}")

    return {
        "scenario_id":     sid,
        "scenario_name":   sc["name"],
        "trial":           trial_num,
        "t_start":         t_start_wall,
        "response_time_s": round(response_time, 4) if response_time is not None else "",
        "expected_state":  sc["prescribed"],
        "observed_state":  observed_state,
        "detected":        detected_str,
        "mode":            mode,
        "total_msgs":      n_msgs,
    }


def build_positive_obs(sid, hit_found, first_hit, response_time):
    if not hit_found:
        return "NOT DETECTED in window"
    rt = f"{response_time:.2f}s"
    if sid in (2, 3):
        return f"state={first_hit.get('state','?')} at t={rt}"
    if sid == 4:
        return f"yawning=True at t={rt}"
    if sid == 6:
        return f"distraction=True at t={rt}"
    if sid == 8:
        return f"head_state={first_hit.get('head_state','?')} at t={rt}"
    return f"detected at t={rt}"


def build_negative_obs(sid, hit_found, first_hit, response_time):
    if not hit_found:
        if sid == 1:
            return "NORMAL throughout — no DROWSY or MICROSLEEP"
        if sid == 5:
            return "No yawn confirmed — talking correctly rejected"
        return "No unexpected event"
    # Unexpected hit
    rt = f"{response_time:.2f}s" if response_time is not None else "?"
    if sid == 1:
        st = first_hit.get("state", "?") if first_hit else "?"
        return f"UNEXPECTED {st} at t={rt}"
    if sid == 5:
        return f"UNEXPECTED yawn=True at t={rt}"
    return f"Unexpected event at t={rt}"

# ─────────────────────────────────────────────────────────────────────────────
# SCENARIO 7 — EMERGENCY DB CHECK
# ─────────────────────────────────────────────────────────────────────────────

async def check_emergency() -> str:
    endpoints = [
        f"{BACKEND_URL}/api/v1/emergency/active",
        f"{BACKEND_URL}/api/v1/emergency/history?limit=5",
        f"{BACKEND_URL}/api/v1/emergency/?limit=5",
        f"{BACKEND_URL}/api/v1/emergency",
    ]
    async with httpx.AsyncClient(timeout=6) as client:
        for url in endpoints:
            try:
                r = await client.get(url)
                if r.status_code in (200, 201):
                    data = r.json()
                    items = data if isinstance(data, list) else [data]
                    if items:
                        item   = items[0]
                        eid    = item.get("id") or item.get("emergency_id") or "?"
                        status = item.get("status", "?")
                        return f"emergency_id={str(eid)[:8]} status={status} [created in DB ✓]"
            except Exception:
                pass
    return "NOT FOUND — all backend endpoints returned no emergency record"

# ─────────────────────────────────────────────────────────────────────────────
# WRITE OUTPUTS
# ─────────────────────────────────────────────────────────────────────────────

def write_csv(trials: list[dict]):
    fields = [
        "scenario_id", "scenario_name", "trial",
        "t_start", "response_time_s",
        "expected_state", "observed_state", "detected",
        "mode", "total_msgs",
    ]
    with open(TRIALS_CSV, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(trials)
    print(f"\n  CSV  → {TRIALS_CSV}")


def aggregate(trials: list[dict], emergency_note: str) -> list[dict]:
    rows = []
    for sc in SCENARIOS:
        sid     = sc["id"]
        sc_t    = [t for t in trials if t["scenario_id"] == sid]
        n_det   = sum(1 for t in sc_t if t["detected"] == "YES")
        # Concise observed: collect unique observations across trials
        obs_list = [t["observed_state"] for t in sc_t]
        # For clean table: show each trial on its own sub-line
        observed = " | ".join(f"T{i+1}: {o}" for i, o in enumerate(obs_list))
        times    = [
            float(t["response_time_s"]) for t in sc_t
            if t["response_time_s"] != "" and t["detected"] == "YES"
        ]
        mean_t = f"{mean(times):.2f}" if times else "N/A"
        if sid == 7:
            observed = f"{observed} || DB: {emergency_note}"
        rows.append({
            "id": sid, "name": sc["name"],
            "prescribed": sc["prescribed"],
            "observed":   observed,
            "detected":   f"{n_det}/{NUM_TRIALS}",
            "mean_time":  mean_t,
        })
    return rows


def write_markdown(rows: list[dict]):
    lines = [
        "# TABLE II — Functional Scenario Test Results",
        "",
        "| # | Scenario | Prescribed response | Observed response | Trials detected | Mean response time (s) |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| {r['id']} | {r['name']} | {r['prescribed']} "
            f"| {r['observed']} | {r['detected']} | {r['mean_time']} |"
        )
    lines += [
        "",
        "---",
        "",
        "**TEST CONDITIONS**",
        "",
        "| Parameter | Value |",
        "| --- | --- |",
        "| Participants | 1 |",
        "| Laptop | ASUS Vivobook 16X (K3605ZF) |",
        "| CPU | Intel Core i5-12500H, 12th Gen, 16 logical cores |",
        "| GPU | NVIDIA GeForce RTX 2050 4 GB (MediaPipe ran CPU-only) |",
        "| RAM | 16 GB DDR4 |",
        "| Webcam | Integrated 720p HD (640x480, DirectShow index 0) |",
        "| Lighting | Indoor artificial LED (~350-400 lux) |",
        "| Glasses | No glasses |",
        "| EAR threshold | 0.20 |",
        "| Drowsy trigger | 1.5 s eye closure |",
        "| Microsleep trigger | 3.0 s eye closure |",
        "| MAR threshold | 0.80 | Yawn duration | 2.0 s |",
        "| Head pitch threshold | 22.0 deg | Deviation duration | 2.0 s |",
        "| SMS | NOT MEASURED - Twilio trial expired (HTTP 401) |",
    ]
    TABLE_MD.write_text("\n".join(lines), encoding="utf-8")
    print(f"  MD   → {TABLE_MD}")


def escape_tex(s: str) -> str:
    return (s.replace("&", r"\&")
              .replace("%", r"\%")
              .replace("_", r"\_")
              .replace(">=", r"$\geq$")
              .replace("|", r"\textbar ")
              .replace("||", r"\textbar\textbar ")
              .replace("~", r"{\textasciitilde}")
              .replace("✓", r"\checkmark"))


def write_latex(rows: list[dict]):
    lines = [
        r"\begin{table}[ht]",
        r"\centering",
        r"\caption{Functional Scenario Test Results (TABLE II)}",
        r"\label{tab:scenario_test}",
        r"\begin{tabular}{p{3.5cm} p{4.5cm} c c}",
        r"\toprule",
        r"\textbf{Scenario} & \textbf{Observed response} & \textbf{Detected} & \textbf{Time (s)} \\",
        r"\midrule",
    ]
    for r in rows:
        name = escape_tex(r["name"])
        obs  = escape_tex(r["observed"])
        lines.append(rf"{name} & {obs} & {r['detected']} & {r['mean_time']} \\[3pt]")
    lines += [
        r"\bottomrule",
        r"\end{tabular}",
        r"\begin{tablenotes}\small",
        r"\item $n=3$ trials per scenario. Time (s) = mean time to first system response (detected trials only).",
        r"\item SMS delivery time: NOT MEASURED --- Twilio trial account expired (HTTP 401, code 20003).",
        r"\end{tablenotes}",
        r"\end{table}",
    ]
    TABLE_TEX.write_text("\n".join(lines), encoding="utf-8")
    print(f"  TEX  → {TABLE_TEX}")

# ─────────────────────────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────────────────────────

async def main():
    banner("DAMS Functional Scenario Test  v2")
    print("""
  BEFORE YOU BEGIN
  ───────────────────────────────────────────────────────────────
  1. Backend running on port 8000.
  2. AI service running on port 8001 with webcam open.
  3. Sit in NORMAL driving position in front of the webcam.
  4. After each scenario the script waits 30 s for PERCLOS to
     reset — look at the camera normally during this time.
  ───────────────────────────────────────────────────────────────
    """)

    # Connectivity check
    print("  Checking AI WebSocket ...", end=" ", flush=True)
    try:
        async with websockets.connect(AI_WS_URL, ping_interval=None, open_timeout=5) as ws:
            raw = await asyncio.wait_for(ws.recv(), timeout=4.0)
            d   = json.loads(raw)
            print(f"OK ✓  (state={d.get('state')}, head={d.get('head_state')})")
    except Exception as exc:
        print(f"FAILED\n\n  {exc}\n\n  Start the AI service first, then re-run.\n")
        sys.exit(1)

    wait_enter("\n  Press ENTER to begin — make sure you are seated at the camera ... ")

    # ── Initial PERCLOS flush ───────────────────────────────────────────────
    print("\n  === INITIAL RESET ===")
    print("  Look at the camera naturally for 30 seconds to clear the PERCLOS window.")
    await perclos_reset(RESET_SECS)

    all_trials     = []
    emergency_note = "NOT CHECKED"

    for sc_idx, sc in enumerate(SCENARIOS):
        banner(f"Scenario {sc['id']}: {sc['name']}", char="─")
        print(f"  Prescribed: {sc['prescribed']}")
        print(f"  Window    : {sc['collect_secs']} s per trial")

        for trial in range(1, NUM_TRIALS + 1):
            result = await run_trial(sc, trial)
            all_trials.append(result)

            # Scenario 7: after LAST trial, query emergency DB
            if sc["id"] == 7 and trial == NUM_TRIALS:
                print("\n  Querying backend for emergency record ...")
                emergency_note = await check_emergency()
                print(f"  DB result: {emergency_note}")
                print(
                    "\n  NOTE: Twilio SMS attempted but credentials expired "
                    "(HTTP 401, code 20003). Delivery time NOT MEASURED."
                )

            if trial < NUM_TRIALS:
                wait_enter(f"\n  Trial {trial} done. Press ENTER for trial {trial+1} ...")

        # Inter-scenario PERCLOS reset (skip after last scenario)
        if sc_idx < len(SCENARIOS) - 1:
            print(f"\n  === RESET before Scenario {sc['id']+1} ===")
            print("  Look at the camera normally for 30 seconds ...")
            await perclos_reset(RESET_SECS)
            wait_enter(f"\n  Ready for Scenario {sc['id']+1}? Press ENTER ...")

    # ── Write all outputs ───────────────────────────────────────────────────
    banner("Saving results", char="─")
    write_csv(all_trials)
    rows = aggregate(all_trials, emergency_note)
    write_markdown(rows)
    write_latex(rows)

    # ── Print console summary ───────────────────────────────────────────────
    banner("RESULTS SUMMARY", char="═")
    hdr = f"{'#':<3} {'Scenario':<38} {'Det':<6} {'Time(s)'}"
    print(f"  {hdr}")
    print("  " + "─" * len(hdr))
    for r in rows:
        print(f"  {r['id']:<3} {r['name']:<38} {r['detected']:<6} {r['mean_time']}")

    print("""
  TEST CONDITIONS
  ─────────────────────────────────────────────────
  Participants : 1
  Laptop       : ASUS Vivobook 16X (K3605ZF)
  CPU          : Intel Core i5-12500H (16 cores)
  RAM          : 16 GB DDR4
  Webcam       : 720p HD, 640x480, DirectShow
  Lighting     : Indoor LED, ~350-400 lux
  Glasses      : No glasses
  SMS          : NOT MEASURED (Twilio expired)
    """)
    print("  All files written. Test complete!\n")


if __name__ == "__main__":
    asyncio.run(main())
