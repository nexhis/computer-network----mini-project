# Track B: best effort vs stop-and-wait

50 messages, max rate 20 msg/s, path H1-RA-RB-RD-H2, loss on RA<->RB (both directions), no added delay, seeds [1, 2, 3] (RB->RA uses seed+100). Stop-and-wait: timeout 1s, 5 retries. Best effort: receiver observation timeout 5s.
Elapsed = sender time from the first send to DONE/FAIL (stop-and-wait) or to the last send (best effort).
Values are mean (min-max) over the runs.

| Mode | Loss | Unique delivered (fraction) | Complete runs | Retransmissions | Elapsed (s) |
|---|---|---|---|---|---|
| best-effort | 0% | 1.00 (1.00-1.00) | 3/3 | 0.0 (0.0-0.0) | 2.45 (2.45-2.46) |
| best-effort | 5% | 0.93 (0.88-0.96) | 0/3 | 0.0 (0.0-0.0) | 2.46 (2.46-2.46) |
| stop-and-wait | 0% | 1.00 (1.00-1.00) | 3/3 | 0.0 (0.0-0.0) | 2.46 (2.46-2.46) |
| stop-and-wait | 5% | 1.00 (1.00-1.00) | 3/3 | 6.0 (3.0-11.0) | 8.25 (5.35-13.07) |
