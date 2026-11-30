# TABLE II — Functional Scenario Test Results

| # | Scenario | Prescribed response | Observed response | Trials detected | Mean response time (s) |
| --- | --- | --- | --- | --- | --- |
| 1 | Normal driving / normal blinks | State stays NORMAL throughout — no DROWSY or MICROSLEEP | T1: NORMAL throughout — no DROWSY or MICROSLEEP | T2: NORMAL throughout — no DROWSY or MICROSLEEP | T3: NORMAL throughout — no DROWSY or MICROSLEEP | 3/3 | N/A |
| 2 | Eyes closed ~2 s | DROWSY state + audio-visual alert within ~2 s | T1: NOT DETECTED in window | T2: state=DROWSY at t=1.51s | T3: state=DROWSY at t=2.60s | 2/3 | 2.06 |
| 3 | Eyes closed ~4 s | MICROSLEEP state + critical alert within ~4 s | T1: state=MICROSLEEP at t=1.36s | T2: state=MICROSLEEP at t=3.40s | T3: state=MICROSLEEP at t=3.69s | 3/3 | 2.82 |
| 4 | Yawn (mouth open >= 2 s) | yawning=True confirmed within ~2 s | T1: yawning=True at t=4.44s | T2: yawning=True at t=2.62s | T3: yawning=True at t=1.42s | 3/3 | 2.83 |
| 5 | Talking (short mouth openings) | No yawn confirmed — yawning stays False throughout | T1: No yawn confirmed — talking correctly rejected | T2: No yawn confirmed — talking correctly rejected | T3: No yawn confirmed — talking correctly rejected | 3/3 | N/A |
| 6 | Head nodding / large pitch down | distraction=True (sustained head deviation) within ~2 s | T1: distraction=True at t=6.17s | T2: distraction=True at t=4.27s | T3: NOT DETECTED in window | 2/3 | 5.22 |
| 7 | Two microsleep events (emergency) | Emergency record created in DB; SMS send attempted | T1: MICROSLEEP frames=114 (first at t=1.89s) | T2: MICROSLEEP frames=171 (first at t=1.10s) | T3: MICROSLEEP frames=46 (first at t=0.76s) || DB: emergency_id=9f0602d6 status=ACTIVE [created in DB ✓] | 3/3 | 1.25 |
| 8 | Face not visible | head_state=UNKNOWN — face excluded, state NOT reported as NORMAL | T1: head_state=UNKNOWN at t=0.05s | T2: head_state=UNKNOWN at t=0.08s | T3: head_state=UNKNOWN at t=0.07s | 3/3 | 0.07 |

---

**TEST CONDITIONS**

| Parameter | Value |
| --- | --- |
| Participants | 1 |
| Laptop | ASUS Vivobook 16X (K3605ZF) |
| CPU | Intel Core i5-12500H, 12th Gen, 16 logical cores |
| GPU | NVIDIA GeForce RTX 2050 4 GB (MediaPipe ran CPU-only) |
| RAM | 16 GB DDR4 |
| Webcam | Integrated 720p HD (640x480, DirectShow index 0) |
| Lighting | Indoor artificial LED (~350-400 lux) |
| Glasses | No glasses |
| EAR threshold | 0.20 |
| Drowsy trigger | 1.5 s eye closure |
| Microsleep trigger | 3.0 s eye closure |
| MAR threshold | 0.80 | Yawn duration | 2.0 s |
| Head pitch threshold | 22.0 deg | Deviation duration | 2.0 s |
| SMS | NOT MEASURED - Twilio trial expired (HTTP 401) |