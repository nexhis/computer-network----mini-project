import csv
import json
import os
import shutil
import statistics
import subprocess
import sys
import time

"""
TRACK B COMPARISON: best effort vs stop-and-wait
- 2 modes x 2 loss settings (0% and 5%) x 3 seeds = 12 runs
- Loss is on the RA<->RB link pair (RA->RB and RB->RA), path H1-RA-RB-RD-H2, no added delay
- Same settings for every run: 50 messages, max rate 20 msg/s, ACK timeout 1s, 5 retries,
  best-effort observation timeout 5s
- Each run gets its own folder results/track_b/<run>/ with a copy of topology.json (that loss + seed),
  all 6 processes are started there, so their logs end up in results/track_b/<run>/logs/<run>/
- The SUMMARY lines of H1 (sender) and H2 (receiver) are read back from those logs
- Writes results/track_b/results.csv (one row per run) and results/track_b/summary.md (mean + range)
Usage: python3 compare_b.py
"""

PROJECT = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(PROJECT, "results", "track_b")

MODES = ["best-effort", "stop-and-wait"]
LOSSES = [0.0, 0.05]
SEEDS = [1, 2, 3]

COUNT = 50          #messages per run
RATE = 20           #max new messages per second
TIMEOUT = 1.0       #stop-and-wait ACK timeout (s)
MAX_RETRIES = 5     #stop-and-wait retransmissions per message
OBSERVE = 5.0       #best-effort observation timeout at the receiver (s)

ROUTERS = ["RA", "RB", "RC", "RD"]


"""
MAKE TOPOLOGY
- Copy of the project topology.json with the loss and seed set on RA->RB and RB->RA
- The two directions get different seeds so they don't drop the same packet numbers
"""
def make_topology(loss, seed):
    with open(os.path.join(PROJECT, "topology.json")) as file:
        config = json.load(file)
    config["RA"]["link_conditions"] = {"RB": {"loss": loss, "delay": 0.0, "seed": seed}}
    config["RB"]["link_conditions"] = {"RA": {"loss": loss, "delay": 0.0, "seed": seed + 100}}
    return config


"""
READ SUMMARY
- Finds the SUMMARY line in a device log and turns "key=value key=value" into a dict
- Returns {} if there is no SUMMARY (ex: the receiver was stopped before it finished)
"""
def read_summary(log_path):
    if not os.path.exists(log_path):
        return {}
    with open(log_path) as file:
        for line in file:
            if "event=SUMMARY" in line:
                note = line.split("note=", 1)[1]
                return dict(part.split("=", 1) for part in note.split())
    return {}


"""
RUN ONE
- Starts the 4 routers and the receiver, then runs the sender until it finishes
- Waits for the receiver to close by itself (wait after last / observation timeout),
  if it doesn't (ex: the sender FAILED before the last message) it is stopped
- Returns one result row
"""
def run_one(mode, loss, seed):
    run = f"{mode}_loss{int(loss * 100)}_seed{seed}"
    folder = os.path.join(OUT, run)
    #the logger appends, so remove the logs of an older run first
    shutil.rmtree(os.path.join(folder, "logs"), ignore_errors=True)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "topology.json"), "w") as file:
        json.dump(make_topology(loss, seed), file, indent=2)

    def start(script, *args):
        return subprocess.Popen([sys.executable, os.path.join(PROJECT, script), *args, "--run", run],
                                cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    routers = [start("router.py", name) for name in ROUTERS]
    time.sleep(0.5)

    receiver_args = ["H2"]
    sender_args = ["H1", "--send-to", "2", "--count", str(COUNT), "--rate", str(RATE)]
    if mode == "best-effort":
        receiver_args += ["--best-effort", "--observe", str(OBSERVE)]
        sender_args += ["--best-effort"]
    else:
        sender_args += ["--reliable", "--timeout", str(TIMEOUT), "--max-retries", str(MAX_RETRIES)]

    receiver = start("receiver.py", *receiver_args)
    time.sleep(0.3)
    sender = start("host.py", *sender_args)
    sender.wait()

    #the receiver closes by itself, give it its wait time + a margin
    try:
        receiver.wait(timeout=max(OBSERVE, TIMEOUT * (MAX_RETRIES + 1)) + 3)
    except subprocess.TimeoutExpired:
        receiver.terminate()
        receiver.wait()

    for router in routers:
        router.terminate()
        router.wait()

    logs = os.path.join(folder, "logs", run)
    sent = read_summary(os.path.join(logs, "H1.log"))
    got = read_summary(os.path.join(logs, "H2.log"))

    delivered = int(got.get("delivered", 0))
    return {
        "mode": mode,
        "loss": loss,
        "seed": seed,
        "messages": COUNT,
        "delivered": delivered,
        "fraction": delivered / COUNT,
        "complete": got.get("complete", "no"),
        "retransmissions": int(sent.get("retransmissions", 0)),
        "sent": int(sent.get("sent", 0)),
        "elapsed": float(sent.get("elapsed", "0s").rstrip("s")),
        "sender_status": sent.get("status", "?"),
    }


"""
MEAN AND RANGE
- "mean (min-max)" text for the summary table
"""
def mean_range(values, digits):
    return f"{statistics.mean(values):.{digits}f} ({min(values):.{digits}f}-{max(values):.{digits}f})"


"""
WRITE SUMMARY
- One row per mode + loss with the mean and range over the 3 runs
"""
def write_summary(rows):
    lines = [
        "# Track B: best effort vs stop-and-wait",
        "",
        f"{COUNT} messages, max rate {RATE} msg/s, path H1-RA-RB-RD-H2, loss on RA<->RB (both directions), "
        f"no added delay, seeds {SEEDS} (RB->RA uses seed+100). Stop-and-wait: timeout {TIMEOUT:g}s, "
        f"{MAX_RETRIES} retries. Best effort: receiver observation timeout {OBSERVE:g}s.",
        "Elapsed = sender time from the first send to DONE/FAIL (stop-and-wait) or to the last send (best effort).",
        "Values are mean (min-max) over the runs.",
        "",
        "| Mode | Loss | Unique delivered (fraction) | Complete runs | Retransmissions | Elapsed (s) |",
        "|---|---|---|---|---|---|",
    ]
    for mode in MODES:
        for loss in LOSSES:
            group = [r for r in rows if r["mode"] == mode and r["loss"] == loss]
            complete = sum(r["complete"] == "yes" for r in group)
            lines.append(
                f"| {mode} | {loss:.0%} | {mean_range([r['fraction'] for r in group], 2)} "
                f"| {complete}/{len(group)} | {mean_range([r['retransmissions'] for r in group], 1)} "
                f"| {mean_range([r['elapsed'] for r in group], 2)} |"
            )
    text = "\n".join(lines) + "\n"
    with open(os.path.join(OUT, "summary.md"), "w") as file:
        file.write(text)
    print(text)


def main():
    os.makedirs(OUT, exist_ok=True)
    rows = []
    for mode in MODES:
        for loss in LOSSES:
            for seed in SEEDS:
                print(f"running {mode} loss={loss:.0%} seed={seed} ...", flush=True)
                row = run_one(mode, loss, seed)
                print(f"  delivered {row['delivered']}/{COUNT} complete={row['complete']} "
                      f"retx={row['retransmissions']} elapsed={row['elapsed']:.2f}s", flush=True)
                rows.append(row)

    with open(os.path.join(OUT, "results.csv"), "w", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    write_summary(rows)


if __name__ == "__main__":
    main()
