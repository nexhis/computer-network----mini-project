# Wireshark evidence

We captured one echo (the core network) and one reliable transfer with a retransmission (Track B) in the same capture. Everything ran on one Windows laptop, so all packets go over loopback.

## Files
- `capture.pcapng`: the capture (52 packets, project ports only)
- `logs/`: the device logs of the same run (`--run wireshark`). There is no RC log because RC was running but no packet went through it (the routes use RB)
- `topology.json`: the topology we used (no loss, no delay)
- `echo.png`: the echo request and reply through every hop
- `seq5-copies.png`: every packet of DATA seq 5 and its ACK
- `wireshark.png`: only the two copies of DATA seq 5 sent by H1, 1.01s apart
- `Screenshot3.png`: the ACK of seq 5 going back to H1 (only header, 10 bytes)

## How we captured it
- Wireshark on "Adapter for loopback traffic capture" (Npcap), capture filter `udp portrange 5001-5014`, so only our devices are in it
- Started RA, RB, RC, RD with `python router.py RX --run wireshark`
- Echo: `python host.py H2 --run wireshark` and `python host.py H1 --send-to 2 --message hello --run wireshark`
- Retransmission: stopped H2, then `python receiver.py H2 --drop-ack-seq last --run wireshark` and `python host.py H1 --send-to 2 --reliable --count 5 --run wireshark`

## Real UDP endpoints vs virtual endpoints
Wireshark only sees the real UDP layer: every packet is `127.0.0.1 -> 127.0.0.1`, and only the ports change. Every device sends from its own port, so each hop is a separate UDP packet:

| Device | UDP port | Virtual address |
|---|---|---|
| H1 | 5001 | 1 |
| RA | 5011 | 11 |
| RB | 5012 | 12 |
| RD | 5014 | 14 |
| H2 | 5002 | 2 |

The virtual endpoints (H1 = 1, H2 = 2) are inside the UDP payload, in our own 10 byte header. Wireshark doesn't know our protocol, so it shows it as "Data". We read it by hand with our packet format (`!HHBBI`):

| Payload bytes | Field | Frame 1 (echo request) | Frame 41 (DATA seq 5) | Frame 49 (ACK seq 5) |
|---|---|---|---|---|
| 0-1 | src | `00 01` = 1 (H1) | `00 01` = 1 | `00 02` = 2 (H2) |
| 2-3 | dst | `00 02` = 2 (H2) | `00 02` = 2 | `00 01` = 1 |
| 4 | hop_limit | `10` = 16 | `10` = 16 | `10` = 16 |
| 5 | msg_type | `02` = ECHO_REQUEST | `01` = DATA | `04` = ACK |
| 6-9 | msg_id | `3e df 5f 90` = 1054826384 | `b2 db 00 05` = run 45787, seq 5 | `b2 db 00 05` (same as its DATA) |
| 10+ | payload | `hello` | `5/5\|msg 5` | empty |

The msg_ids are the same as the `id=` in the logs (1054826384 for the echo, 3000696837 for seq 5). So the same packet can be found in the capture and in every log.

## Request/response path (frames 1-8, `echo.png`)
| Frame | UDP ports | Hop limit | Log line |
|---|---|---|---|
| 1 | 5001 -> 5011 | 16 | H1 SEND ECHO_REQUEST next_hop=RA |
| 2 | 5011 -> 5012 | 15 | RA FWD next_hop=RB |
| 3 | 5012 -> 5014 | 14 | RB FWD next_hop=RD |
| 4 | 5014 -> 5002 | 13 | RD FWD next_hop=H2 |
| 5 | 5002 -> 5014 | 16 | H2 SEND ECHO_REPLY next_hop=RD |
| 6 | 5014 -> 5012 | 15 | RD FWD next_hop=RB |
| 7 | 5012 -> 5011 | 14 | RB FWD next_hop=RA |
| 8 | 5011 -> 5001 | 13 | RA FWD next_hop=H1 |

The virtual src/dst stay the same over the whole path (1 -> 2, then 2 -> 1). Only the UDP ports change at each hop, and the hop limit goes down by 1 at every router. That's the forwarding working. The reply uses the same msg_id as the request, and H1 logs `OK ... rtt=25.354ms`.

## Retransmission example (Track B)
The receiver drops the ACK of the last message on purpose (`--drop-ack-seq last`). Seq 1-4 each look like the echo: 4 DATA packets to H2, then 4 ACK packets back (frames 9-40). Then seq 5:

| Frames | Time | What we see | Log lines |
|---|---|---|---|
| 41-44 | 22:10:45.590 | DATA seq 5 goes H1 -> RA -> RB -> RD -> H2 | H1 SEND, H2 DELIVER seq=5 |
| (none) | | **no ACK leaves port 5002** | H2 `DROP ... ACK for seq=5 dropped on purpose` |
| 45-48 | 22:10:46.602 | the same DATA seq 5 again (same msg_id, same payload), 1.01s after frame 41 | H1 `TIMEOUT seq=5 no ack after 1s`, `RETX retry 1/5` |
| 49-52 | 22:10:46.605 | ACK seq 5 goes back H2 -> RD -> RB -> RA -> H1 | H2 `DUP seq=5 sending ACK again`, H1 `OK seq=5/5`, `DONE` |

The dropped ACK is not in the capture. The receiver drops it before calling `sendto`, so it never reaches the socket and Wireshark can't see it. Only the H2 log shows it. What the capture does show is the effect: a gap of about 1 second (our sender timeout), then the same DATA again. The receiver sees it is a duplicate (seq 5 was already delivered), so it doesn't deliver it twice. It only sends the ACK again.

The summary lines agree with the capture: H1 `sent=6 retransmissions=1` (5 DATA + 1 copy leaving port 5001) and H2 `delivered=5 complete=yes duplicates=1`.
