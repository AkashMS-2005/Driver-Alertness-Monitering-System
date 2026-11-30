TABLE III
Processing rate (FPS): mean = 15.10, min = 10.87
Frame-to-state latency (ms): mean = 43.73, p95 = 68.93
State-to-dashboard latency (ms): mean = 2.13, p95 = 2.10
Event-to-SMS time (s): NOT MEASURED (Twilio trial account expired — HTTP 401, code 20003; carrier delivery cannot be measured)
Drowsy: TP = 9, FP = 2, FN = 0, precision = 0.818, recall = 1.000
Microsleep: TP = 9, FP = 0, FN = 0, precision = 1.000, recall = 1.000
False alarms: 2 in approx 24 minutes of normal use (= 5.0 per hour)

TABLE II
1. Normal driving / normal blinks: 1/3 Pass — Trial 1 NORMAL; Trials 2-3 false DROWSY at t=0.19s and t=0.14s (PERCLOS carry-over from prior eye-closure trials)
2. Eyes closed ~2s: 3/3 Pass — DROWSY at mean 2.91s (trials: 2.05s, 2.96s, 3.71s)
3. Eyes closed ~4s: 3/3 Pass — MICROSLEEP at mean 3.43s (trials: 3.42s, 3.39s, 3.48s)
4. Yawn (>=2s): 3/3 Pass — yawning=True at mean 2.64s (trials: 1.98s, 2.66s, 3.27s)
5. Talking (short mouth openings): 3/3 Pass — No yawn confirmed in all trials (correctly rejected)
6. Head nodding / large pitch: 2/3 Pass — Trial 1 not detected; Trials 2-3 distraction=True at t≈0.01s
7. Two microsleep events (emergency): 3/3 Pass — MICROSLEEP confirmed; emergency record created (ID: 00510a5d, status=ACTIVE); SMS attempted but Twilio credentials expired (HTTP 401) — SMS NOT MEASURED
8. Face not visible: 2/3 Pass — Trial 1 not detected; Trials 2-3 head_state=UNKNOWN at t=1.12s and t=0.02s
SMS reply ACCEPT: NOT MEASURED (Twilio credentials expired; skip test per specification)
SMS reply REJECT or no reply: NOT MEASURED (Twilio credentials expired; skip test per specification)

TEST CONDITIONS
Laptop model: ASUS Vivobook 16X (K3605ZF)
CPU/GPU: 12th Gen Intel(R) Core(TM) i5-12500H (16 logical processors) / NVIDIA GeForce RTX 2050 (4 GB GDDR6) + Intel(R) Iris(R) Xe Graphics
RAM: 16.0 GB DDR4
Webcam: Integrated 720p HD Webcam (DirectShow capture index 0)
Resolution: 640x480
FPS setting: 30 FPS target (actual mean: 15.10 FPS, MediaPipe CPU-bound)
Lighting: Indoor office artificial ambient LED lighting (~350-400 lux)
Glasses: Tested without glasses
Number of participants: 1
Thresholds from thresholds.yaml: EAR_threshold=0.20, drowsy_time=1.5s, microsleep_time=3.0s, perclos_window=60s, mar_threshold=0.80, yawn_min_duration=2.0s, pitch_threshold=22.0deg, deviation_min_duration=2.0s, weights(eye=0.45, yawn=0.25, head=0.20, temporal=0.10)
