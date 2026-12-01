# Track B: stop-and-wait evidence

10 messages, path H1-RA-RB-RD-H2, no random loss, ACK timeout 1s, 5 retries.
Made by `python3 evidence_b.py`. Full logs: `results/track_b/evidence_<case>/logs/`.

## no_loss: PASS

- [x] sender ended by itself
- [x] status DONE
- [x] receiver delivered 10/10 in order
- [x] 0 retransmissions
- [x] 0 duplicates

```
run=evidence_no_loss time=2026-12-01T15:37:21.463 device=H2 event=WAIT_AFTER_LAST note=last message delivered, staying up 6s
run=evidence_no_loss time=2026-12-01T15:37:21.464 device=H1 event=DONE note=run_id=29293 all 10 messages acknowledged
run=evidence_no_loss time=2026-12-01T15:37:21.465 device=H1 event=SUMMARY note=mode=stop-and-wait run_id=29293 status=DONE messages=10 acked=10 sent=10 retransmissions=0 elapsed=0.460s
run=evidence_no_loss time=2026-12-01T15:37:27.464 device=H2 event=CLOSED note=delivered 10 messages
run=evidence_no_loss time=2026-12-01T15:37:27.465 device=H2 event=SUMMARY note=mode=stop-and-wait run_id=29293 total=10 delivered=10 complete=yes duplicates=0
```

## drop_data: PASS

- [x] sender ended by itself
- [x] status DONE
- [x] receiver delivered 10/10 in order
- [x] 1 retransmission
- [x] 0 duplicates (the lost DATA never arrived)

```
run=evidence_drop_data time=2026-12-01T15:37:28.489 device=H1 event=DROP id=2403401731 type=DATA src=1 dst=2 hop=16 note=DATA seq=3 dropped on purpose
run=evidence_drop_data time=2026-12-01T15:37:29.490 device=H1 event=TIMEOUT id=2403401731 type=DATA src=1 dst=2 hop=16 note=seq=3 no ack after 1s
run=evidence_drop_data time=2026-12-01T15:37:29.491 device=H1 event=RETX id=2403401731 type=DATA src=1 dst=2 hop=16 note=seq=3 retry 1/5
run=evidence_drop_data time=2026-12-01T15:37:29.803 device=H2 event=WAIT_AFTER_LAST note=last message delivered, staying up 6s
run=evidence_drop_data time=2026-12-01T15:37:29.805 device=H1 event=DONE note=run_id=36673 all 10 messages acknowledged
run=evidence_drop_data time=2026-12-01T15:37:29.805 device=H1 event=SUMMARY note=mode=stop-and-wait run_id=36673 status=DONE messages=10 acked=10 sent=11 retransmissions=1 elapsed=1.420s
run=evidence_drop_data time=2026-12-01T15:37:35.804 device=H2 event=CLOSED note=delivered 10 messages
run=evidence_drop_data time=2026-12-01T15:37:35.805 device=H2 event=SUMMARY note=mode=stop-and-wait run_id=36673 total=10 delivered=10 complete=yes duplicates=0
```

## drop_last_ack: PASS

- [x] sender ended by itself
- [x] status DONE
- [x] receiver delivered 10/10 in order
- [x] 1 retransmission
- [x] 1 duplicate (last message, ACKed again, not delivered again)

```
run=evidence_drop_last_ack time=2026-12-01T15:37:37.191 device=H2 event=DROP id=2950758410 type=ACK src=2 dst=1 hop=16 note=ACK for seq=10 dropped on purpose
run=evidence_drop_last_ack time=2026-12-01T15:37:37.192 device=H2 event=WAIT_AFTER_LAST note=last message delivered, staying up 6s
run=evidence_drop_last_ack time=2026-12-01T15:37:38.191 device=H1 event=TIMEOUT id=2950758410 type=DATA src=1 dst=2 hop=16 note=seq=10 no ack after 1s
run=evidence_drop_last_ack time=2026-12-01T15:37:38.191 device=H1 event=RETX id=2950758410 type=DATA src=1 dst=2 hop=16 note=seq=10 retry 1/5
run=evidence_drop_last_ack time=2026-12-01T15:37:38.194 device=H2 event=DUP id=2950758410 type=DATA src=1 dst=2 hop=13 note=run=45025 seq=10 sending ACK again
run=evidence_drop_last_ack time=2026-12-01T15:37:38.196 device=H1 event=DONE note=run_id=45025 all 10 messages acknowledged
run=evidence_drop_last_ack time=2026-12-01T15:37:38.196 device=H1 event=SUMMARY note=mode=stop-and-wait run_id=45025 status=DONE messages=10 acked=10 sent=11 retransmissions=1 elapsed=1.459s
run=evidence_drop_last_ack time=2026-12-01T15:37:43.193 device=H2 event=CLOSED note=delivered 10 messages
run=evidence_drop_last_ack time=2026-12-01T15:37:43.194 device=H2 event=SUMMARY note=mode=stop-and-wait run_id=45025 total=10 delivered=10 complete=yes duplicates=1
```

## unreachable: PASS

- [x] sender ended by itself
- [x] status FAILED
- [x] 5 retransmissions then stop

```
run=evidence_unreachable time=2026-12-01T15:37:45.120 device=H1 event=TIMEOUT id=3434545153 type=DATA src=1 dst=2 hop=16 note=seq=1 no ack after 1s
run=evidence_unreachable time=2026-12-01T15:37:45.120 device=H1 event=RETX id=3434545153 type=DATA src=1 dst=2 hop=16 note=seq=1 retry 1/5
run=evidence_unreachable time=2026-12-01T15:37:46.121 device=H1 event=TIMEOUT id=3434545153 type=DATA src=1 dst=2 hop=16 note=seq=1 no ack after 1s
run=evidence_unreachable time=2026-12-01T15:37:46.122 device=H1 event=RETX id=3434545153 type=DATA src=1 dst=2 hop=16 note=seq=1 retry 2/5
run=evidence_unreachable time=2026-12-01T15:37:47.124 device=H1 event=TIMEOUT id=3434545153 type=DATA src=1 dst=2 hop=16 note=seq=1 no ack after 1s
run=evidence_unreachable time=2026-12-01T15:37:47.125 device=H1 event=RETX id=3434545153 type=DATA src=1 dst=2 hop=16 note=seq=1 retry 3/5
run=evidence_unreachable time=2026-12-01T15:37:48.127 device=H1 event=TIMEOUT id=3434545153 type=DATA src=1 dst=2 hop=16 note=seq=1 no ack after 1s
run=evidence_unreachable time=2026-12-01T15:37:48.128 device=H1 event=RETX id=3434545153 type=DATA src=1 dst=2 hop=16 note=seq=1 retry 4/5
run=evidence_unreachable time=2026-12-01T15:37:49.130 device=H1 event=TIMEOUT id=3434545153 type=DATA src=1 dst=2 hop=16 note=seq=1 no ack after 1s
run=evidence_unreachable time=2026-12-01T15:37:49.130 device=H1 event=RETX id=3434545153 type=DATA src=1 dst=2 hop=16 note=seq=1 retry 5/5
run=evidence_unreachable time=2026-12-01T15:37:50.132 device=H1 event=TIMEOUT id=3434545153 type=DATA src=1 dst=2 hop=16 note=seq=1 no ack after 1s
run=evidence_unreachable time=2026-12-01T15:37:50.133 device=H1 event=FAIL id=3434545153 type=DATA src=1 dst=2 hop=16 note=seq=1 unacknowledged after 5 retransmissions, giving up
run=evidence_unreachable time=2026-12-01T15:37:50.133 device=H1 event=SUMMARY note=mode=stop-and-wait run_id=52407 status=FAILED messages=10 acked=0 sent=6 retransmissions=5 elapsed=6.014s
```
