START THIS PROJECT WITH EITHER: 
- python3 router.py router_name
- python3 host.py host_name

To send an echo request between hosts, start the destination host and routers
first, then run a source host with:

```
python3 host.py H1 --send-to 2 --message "hello H2"
```

The source prints `OK` when a matching echo reply (same message id) arrives,
or an explicit `TIMEOUT` if none arrives within 2 seconds (`RESPONSE_TIMEOUT`
in host.py). Each probe is sent once and never retransmitted. Hosts run in
listener mode when `--send-to` is omitted.

RUN THE TESTS WITH:
- python3 -m unittest -v

(run everything from the project folder, because topology.json is opened from the folder you are in)

## What this project is

This project is a small fake network that runs on one laptop. Every device (host or router) is its own python process with its own UDP port on 127.0.0.1. The file topology.json says which devices exist, what their virtual address (vaddr) and port is, and who their neighbors are. When a device starts, network.py loads this file, checks that it makes sense (no missing neighbors, no shared ports, links go both ways) and opens the socket.

Our network has two hosts (H1 and H2) and four routers (RA, RB, RC, RD). H1 is connected to RA and H2 is connected to RD, and in the middle there are two ways to go: through RB or through RC.

## The packet format

To send something between devices we needed our own packet format. We decided to use a small binary header followed by the payload, like real protocols (IP, UDP) do. We could have used JSON, but then fields don't have a fixed size, and a binary header is easier to describe exactly.

Every packet is a 10 byte header + the payload:

| Field | Size | What it is |
|---|---|---|
| src | 2 bytes | vaddr of who sent it |
| dst | 2 bytes | vaddr of who it's for |
| hop_limit | 1 byte | how many more routers the packet can go through |
| msg_type | 1 byte | 1 = DATA, 2 = ECHO_REQUEST, 3 = ECHO_REPLY, 4 = ACK (added for Track B) |
| msg_id | 4 bytes | id of the message, a reply uses the same id |
| payload | the rest | the actual data (bytes) |

The header is packed with python's struct module using the format "!HHBBI", where ! means network byte order, H is 2 bytes, B is 1 byte and I is 4 bytes. A full packet can be at most 1200 bytes (the limit from the assignment, header included), so the payload can be at most 1190 bytes.

We only put the fields the assignment asked for, to keep it simple. We didn't add a length field because UDP already keeps every message separate (one sendto arrives as one recvfrom), so the payload is just everything after the header. The addresses are 2 bytes even though ours only go from 1 to 14, so there is room for more devices later. The msg_id is 4 bytes so we don't run out of ids.

The hop limit starts at 16. Each router discards a packet with an incoming
hop limit of 1 or less. Otherwise it decrements the limit by one before
forwarding. A host is not a router and does not decrement the limit. A zero
hop limit is decoded as a packet so a router can log it specifically as an
exhausted-hop-limit drop.

The payload is kept as raw bytes. The network only moves bytes and doesn't care what is inside. Text is turned into bytes (UTF-8) when sending and back into text only when printing, so weird bytes can't break anything.

## How a packet is read

All of this is in packet.py. encode() turns a Packet into bytes and decode() turns bytes back into a Packet. decode() checks the packet in this order:

1. if it is bigger than 1200 bytes it is rejected
2. if it is smaller than 10 bytes it is rejected, because there isn't even a full header
3. the 5 header fields are read from the first 10 bytes
4. if msg_type is not 1, 2, 3 or 4 it is rejected
5. everything after the header becomes the payload. Routers apply the
   hop-limit forwarding rule so the drop is logged with its specific reason.

If any check fails, decode() gives a PacketError with the reason. encode() also refuses to build a bad packet (payload too big, unknown type, or a number that doesn't fit in its field), so we never send a broken packet ourselves. PacketError is the only error they give, so the code that uses them only has to catch one thing.

## Static forwarding and hosts

Each router has a `routes` table in `topology.json`. Keys are destination
virtual addresses, written as JSON strings, and values are the names of
neighboring devices to use as next hop. The tables are manually configured;
there is no shortest-path algorithm or automatic recovery. The initial
configuration routes from H1 to H2 through RB and routes replies back through
RB. To use the lower path through RC instead, change these two entries:

```
RA routes["2"]: "RB" -> "RC"
RD routes["1"]: "RB" -> "RC"
```

Restart the devices after changing the tables. Routes at RB and RC are already
configured to support forwarding in either direction. If the selected link is
down, packets are lost and the sending host reports a timeout rather than
waiting forever.

Routers forward payloads unchanged as bytes. They log drops for an exhausted
hop limit, an unknown destination, or an invalid next hop. Hosts accept packets
addressed to their own virtual address. An echo-requesting host sends an
`ECHO_REQUEST`; the addressed host sends back an `ECHO_REPLY` with the same
message ID and payload.

Every received packet is decoded. A malformed packet is printed as a DROP line
with the reason, and the device keeps running. For example:

```
run=run time=2026-10-20T12:00:01.120 device=H1 event=RECV id=7 type=DATA src=2 dst=1 hop=16 note=payload='hello H1'
run=run time=2026-10-20T12:00:02.310 device=H1 event=DROP note=packet too short: 7 bytes from ('127.0.0.1', 54974)
run=run time=2026-10-20T12:00:03.450 device=H1 event=DROP note=packet too big: 1201 bytes from ('127.0.0.1', 54974)
```

One tricky part was catching packets that are too big. If we ask the socket for 1200 bytes and someone sends 3000, the operating system silently cuts it to 1200 and we would never know. So we ask for 1201 bytes. If we really get 1201, we know the packet was too big and we drop it.

## About the message id

The message id is just a label. It helps match a request with its reply and find the same message in the logs of different devices. It does NOT make delivery reliable: if a packet gets lost nothing sends it again.

## Testing it

The unit tests check packet encoding/decoding and router forwarding behavior.

To test an end-to-end request, start all four routers, then start H2 as a host
listener:

```
python3 host.py H2
```

In another terminal, start H1 and send an echo request:

```
python3 host.py H1 --send-to 2 --message "hello H2"
```

To send in the other direction, stop H1 and H2, start H1 as a listener with
`python3 host.py H1`, then run `python3 host.py H2 --send-to 1 --message "hello H1"`.

The default route uses RB. Change the two documented route entries and restart
the routers to test the path through RC. Stop listener processes with Ctrl+C.

## Comparing routes

Use `--compare` to send repeated echo probes and log a summary with received
and lost probes, success and loss percentages, RTT range and average, and
payload matches or mismatches. For example, with the routers configured for
RB, start H2 as the receiver:

```
python3 host.py H2 --run route-test
```

In another terminal, run the comparison from H1:

```
python3 host.py H1 --send-to 2 --compare --count 10 --interval 0.1 --route-label RB --run route-test
```

To test the reverse direction, stop the H2 listener, start H1 as a listener
with the same `--run` name, and run:

```
python3 host.py H2 --send-to 1 --compare --count 10 --interval 0.1 --route-label RB --run route-test
```

Then configure RA and RD to use RC as described above, restart the routers,
and repeat both comparisons with `--route-label RC`. Compare the labeled
`SUMMARY` log entries for the two routes. `--timeout` optionally sets the
maximum wait for each echo reply; its default is 2 seconds.

## Network conditions and logs

### Packet loss and delay on a link

A link can be made to lose packets and/or add delay. This is set in topology.json, inside the device that **sends** on the link, under `link_conditions`. The key is the neighbor at the other end, so this on RA means the directed link RA -> RB:

```
"RA": { ..., "link_conditions": {"RB": {"loss": 0.5, "delay": 0.2, "seed": 1}} }
```

- `loss`: chance from 0.0 to 1.0 that a packet on this link is dropped
- `delay`: extra seconds before the packet is delivered
- `seed`: seed for this link's random generator, so the same seed gives the same drops

To affect both directions (a bidirectional link pair), add the mirror entry on the other device too (`"RA": {...}` inside RB). topology.json already has the RA <-> RB pair set to 0 loss and 0 delay, so by default nothing changes. Change the numbers and restart the devices to use them.

All sending (by hosts and by routers) goes through one function, `send_over_link()` in network.py, so the conditions hit every packet type the same way: requests, replies and data. A lost packet is logged as a DROP with `note=link loss RA->RB`. A delayed packet is handed to a timer (`threading.Timer`) that sends it later, so the device does not wait and keeps handling other packets in the meantime.

At startup every device logs one CONDITION line per link it has conditions on, so the logs of a run always say where the conditions were and which seed was used:

```
run=demo1 time=2026-10-20T12:02:25.887 device=RA event=CONDITION next_hop=RB note=link=RA->RB loss=0.5 delay=0.2 seed=1
run=demo1 time=2026-10-20T12:02:25.887 device=RB event=CONDITION next_hop=RA note=link=RB->RA loss=0.0 delay=0.0 seed=2
```

A link failure can be simulated with `"loss": 1.0`: no packet gets through, and the host that sent the probe reports a TIMEOUT.

### Logs

Every device logs one line per event, with this information:

- `run`: the run name, given with `--run` (default `run`)
- `time`: date and time with milliseconds
- `device`: who wrote the line
- `event`: SEND, RECV, FWD, DROP, TIMEOUT, OK, TEST, SUMMARY or CONDITION. Track B adds RETX, IGNORE, FAIL, DONE on the sender and DELIVER, DUP, OBSERVE, WAIT_AFTER_LAST, CLOSED on the receiver
- `id`, `type`, `src`, `dst`, `hop`: the packet's message id, message type, virtual source, virtual destination and hop limit
- `next_hop`: where the packet was sent (on SEND, FWD and link DROP lines)
- `note`: the reason for a DROP, the payload on a RECV, etc.

The lines are printed and also saved to `logs/<run>/<device>.log`. Give every device the same run name:

```
python3 router.py RA --run demo1     (same for RB, RC, RD)
python3 host.py H2 --run demo1
python3 host.py H1 --send-to 2 --message "hello H2" --run demo1
```

To follow one request and its reply through every device, search all the log files of the run for its message id:

```
grep -h "id=<message id> " logs/demo1/*.log | sort -s -k2,2
```

## Reliable transfer (Track B)

For the extension we picked reliable transfer. The core network is best effort: if a packet gets lost, it's just gone. Here we added stop-and-wait on top of it, so a list of numbered messages always arrives, once each and in the right order, even if some packets are lost on the way.

### The idea

The sender (H1) sends one message and then waits for an ACK from the receiver (H2). Only when the ACK comes back does it send the next message, so there is never more than one message "in the air". If no ACK comes back in time (1 second by default), the sender guesses something got lost and sends the same message again. After 5 tries without an answer it gives up and says so, so it never waits forever.

We didn't want to change the header for this, so we reused the 4 byte message id. The top 2 bytes are the **run id** and the bottom 2 bytes are the **sequence number** (`make_id()` and `split_id()` in packet.py). The run id is different for every transfer, so the receiver can tell an old leftover packet from a new transfer. The payload of a DATA message starts with `<seq>/<total>|`, so the receiver knows which message is the last one. An ACK has the same message id as the DATA it answers and an empty payload. The routers don't care about any of this, for them it's just another packet.

The messages themselves are generated (`msg 1`, `msg 2`, ...), the assignment said that's enough and we didn't need a file transfer.

### Sender states (reliable.py)

| State | What happens |
|---|---|
| SEND(seq) | send DATA for this seq, start the timer, go to WAIT_ACK |
| WAIT_ACK | the right ACK arrives → go to SEND(seq+1), or DONE if it was the last one |
| WAIT_ACK | the timer runs out and we still have retries → RETX (send the same DATA again), keep waiting |
| WAIT_ACK | the timer runs out and no retries are left → FAILED, stop |
| WAIT_ACK | an old or duplicate ACK arrives → ignore it (logged as IGNORE), the timer is not restarted |

### Receiver states (receiver.py)

| State | What happens |
|---|---|
| EXPECTING n | seq == n → deliver it, ACK it, now expect n+1 |
| | seq < n → it's a duplicate (our ACK got lost), ACK it again but don't deliver it twice |
| | seq > n → can't really happen with stop-and-wait, drop it |
| WAIT_AFTER_LAST | the last message was delivered, but we stay up for 6 more seconds |
| CLOSED | the 6 seconds are over, the receiver stops |

The WAIT_AFTER_LAST part was the tricky one. If the ACK for the last message gets lost, the sender will send the last message again, but if the receiver had already quit, nobody would answer and the sender would fail even though everything arrived. So the receiver hangs around for a while, kind of like TIME_WAIT in TCP. 6 seconds is the sender's worst case (1s timeout x 5 retries = 5s) plus 1 second to be safe.

### Running it by hand

Start the four routers like before, then the receiver and the sender in two more terminals:

```
python3 receiver.py H2 --run tb1
python3 host.py H1 --send-to 2 --reliable --count 10 --run tb1
```

Useful options on the sender:
- `--timeout 1.0` seconds to wait for an ACK, `--max-retries 5` retransmissions before giving up
- `--rate 20` at most this many new messages per second (it's used by both modes so the comparison is fair)
- `--drop-data-seq 3` pretend the first send of message 3 got lost, to test a lost DATA

And on the receiver:
- `--drop-ack-seq last` (or a number) pretend the first ACK for that message got lost, to test a lost ACK

At the end both sides log a SUMMARY line, for example:

```
device=H1 event=SUMMARY note=mode=stop-and-wait run_id=34770 status=DONE messages=10 acked=10 sent=11 retransmissions=1 elapsed=1.461s
device=H2 event=SUMMARY note=mode=stop-and-wait run_id=34770 total=10 delivered=10 complete=yes duplicates=1
```

### Best effort, the thing we compare against

To have something to compare with, the sender also has a best effort mode. It sends the same DATA packets, but each one only once, at the same max rate, and it doesn't wait for any ACKs:

```
python3 receiver.py H2 --best-effort --run tb2
python3 host.py H1 --send-to 2 --best-effort --count 10 --run tb2
```

In this mode the receiver doesn't send ACKs and accepts messages even if there are gaps. Since lost messages never come back, it can't wait for them forever, so it stops 5 seconds after the first message arrives (`--observe 5`). That's enough for 50 messages at 20 per second.

### Checking that it works (evidence_b.py)

```
python3 evidence_b.py
```

This runs the four cases the assignment asks for through the real routers (no random loss, so they come out the same every time) and checks the result of each one:

1. **no loss**: all 10 messages delivered in order, no retransmissions, no duplicates
2. **lost DATA** (`--drop-data-seq 3`): the sender times out on message 3, sends it again, and the transfer still finishes
3. **lost final ACK** (`--drop-ack-seq last`): the sender resends message 10, the receiver (still in WAIT_AFTER_LAST) sees a duplicate, ACKs it again and doesn't deliver it twice
4. **unreachable destination** (no receiver running): the sender tries 1 + 5 times and then fails after about 6 seconds

It writes `results/track_b/evidence.md` with PASS/FAIL for each case and the important log lines in time order. The full logs are in `results/track_b/evidence_<case>/logs/`.

### Comparison: best effort vs stop-and-wait (compare_b.py)

```
python3 compare_b.py
```

This runs both modes with 0% and 5% loss, 3 times each (seeds 1, 2, 3), so 12 runs. It takes about 2 minutes. Everything else stays the same in all runs:

- 50 messages, max 20 messages per second
- path H1 - RA - RB - RD - H2, no added delay
- the loss is on the RA <-> RB link pair, both directions (RB -> RA uses seed + 100 so the two directions don't lose the same packet numbers). This means DATA and ACKs can both get lost.
- stop-and-wait: 1 second timeout, 5 retries. Best effort: 5 second observation timeout at the receiver

Each run gets its own folder `results/track_b/<mode>_loss<N>_seed<S>/` with the topology.json it used and its logs. The numbers end up in `results/track_b/results.csv` (one line per run) and `results/track_b/summary.md` (average and min-max per condition).

What we measure:
- **delivered**: how many *different* messages the receiver got, as a fraction of 50 (duplicates don't count)
- **complete**: did all 50 arrive, in order
- **retransmissions**: how many times the sender had to resend something
- **elapsed**: time at the sender from the first send until it's done (stop-and-wait) or until it sent the last message (best effort)

Our results (average, with min-max over the 3 runs):

| Mode | Loss | Delivered | Complete runs | Retransmissions | Elapsed (s) |
|---|---|---|---|---|---|
| best effort | 0% | 1.00 | 3/3 | 0 | 2.45 |
| best effort | 5% | 0.93 (0.88-0.96) | 0/3 | 0 | 2.46 |
| stop-and-wait | 0% | 1.00 | 3/3 | 0 | 2.46 |
| stop-and-wait | 5% | 1.00 | 3/3 | 6.0 (3-11) | 8.25 (5.35-13.07) |

With no loss the two modes look the same. Even the time is the same, which surprised us a bit at first, but it makes sense: on one laptop an ACK comes back after a few milliseconds, long before the 20 msg/s rate allows the next message (one every 50 ms). So the rate is what slows us down, not the waiting for ACKs. On a link with a real delay, stop-and-wait would be slower even without loss, because it would have to wait a full round trip for every message.

With 5% loss the difference shows. Best effort lost between 2 and 6 messages each time and never got the full sequence through. Stop-and-wait got everything through every time, but it paid for it in time: every lost packet (DATA or ACK) costs a whole 1 second timeout before the resend, so the runs took 2 to 5 times longer, and the more packets were lost the longer it took (11 retransmissions → 13 seconds). That's the trade-off: stop-and-wait buys reliability with delay.

## Files
- topology.json: all the devices, their vaddr, port, neighbors, routes and link conditions
- network.py: loads and checks topology.json, opens the UDP socket for a device, and sends packets over a link (loss and delay)
- logger.py: writes the log lines (stdout and logs/<run>/<device>.log)
- packet.py: the packet format, encode() and decode()
- host.py / router.py: run hosts and routers, including echo requests and static forwarding
- test_packet.py / test_forwarding.py / test_network.py: packet, forwarding and link condition tests
- reliable.py: the Track B sender (stop-and-wait and best effort)
- receiver.py: the Track B receiver
- evidence_b.py: runs the four Track B test cases and writes results/track_b/evidence.md
- compare_b.py: runs the best effort vs stop-and-wait comparison and writes results/track_b/results.csv and summary.md
- test_reliable.py / test_receiver.py / test_comparison.py: tests for the sender, the receiver and the route comparison
- results/track_b/: the results and logs of the Track B runs
