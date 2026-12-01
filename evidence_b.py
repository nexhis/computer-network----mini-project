import json
import os
import shutil
import subprocess
import sys
import time

from compare_b import OUT, PROJECT, ROUTERS, make_topology, read_summary

"""
TRACK B EVIDENCE: the 4 required stop-and-wait cases, through the real routers
- no_loss:        all messages delivered once, in order, no retransmissions
- drop_data:      DATA seq 3 is lost once on purpose (host.py --drop-data-seq 3) -> TIMEOUT, RETX, DONE
- drop_last_ack:  the ACK of the last message is lost once (receiver.py --drop-ack-seq last)
                  -> sender RETX, receiver DUP + ACK again during WAIT_AFTER_LAST, DONE
- unreachable:    no receiver running at H2 -> 1 send + 5 RETX, then FAIL (bounded, no endless wait)
- No random loss (loss 0) so these are deterministic, they are kept apart from the random comparison
- Each case runs in results/track_b/evidence_<case>/ (logs in its logs/ folder)
- Writes results/track_b/evidence.md: PASS/FAIL per case + the important log lines
Usage: python3 evidence_b.py
"""

COUNT = 10
TIMEOUT = 1.0
MAX_RETRIES = 5

#log events worth showing in the evidence file
KEY_EVENTS = ["DROP", "TIMEOUT", "RETX", "FAIL", "DONE", "DUP", "WAIT_AFTER_LAST", "CLOSED", "SUMMARY"]

#case name -> (extra sender flags, extra receiver flags, start a receiver?)
CASES = {
    "no_loss": ([], [], True),
    "drop_data": (["--drop-data-seq", "3"], [], True),
    "drop_last_ack": ([], ["--drop-ack-seq", "last"], True),
    "unreachable": ([], [], False),
}


"""
RUN CASE
- Starts the routers (and the receiver if the case has one), runs the sender until it ends
- The sender must end by itself: if it is still running after 30s that is a failure (endless wait)
- Returns the sender and receiver SUMMARY dicts and the key log lines
"""
def run_case(case):
    sender_flags, receiver_flags, with_receiver = CASES[case]
    run = f"evidence_{case}"
    folder = os.path.join(OUT, run)
    #the logger appends, so remove the logs of an older run first
    shutil.rmtree(os.path.join(folder, "logs"), ignore_errors=True)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "topology.json"), "w") as file:
        json.dump(make_topology(0.0, 1), file, indent=2)

    def start(script, *args):
        return subprocess.Popen([sys.executable, os.path.join(PROJECT, script), *args, "--run", run],
                                cwd=folder, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    routers = [start("router.py", name) for name in ROUTERS]
    time.sleep(0.5)
    receiver = start("receiver.py", "H2", *receiver_flags) if with_receiver else None
    time.sleep(0.3)

    sender = start("host.py", "H1", "--send-to", "2", "--reliable", "--count", str(COUNT),
                   "--timeout", str(TIMEOUT), "--max-retries", str(MAX_RETRIES), *sender_flags)
    try:
        sender.wait(timeout=30)
        sender_ended = True
    except subprocess.TimeoutExpired:
        sender.terminate()
        sender.wait()
        sender_ended = False

    if receiver is not None:
        try:
            receiver.wait(timeout=TIMEOUT * (MAX_RETRIES + 1) + 3)
        except subprocess.TimeoutExpired:
            receiver.terminate()
            receiver.wait()

    for router in routers:
        router.terminate()
        router.wait()

    logs = os.path.join(folder, "logs", run)
    key_lines = []
    for device in ["H1", "H2"]:
        path = os.path.join(logs, f"{device}.log")
        if os.path.exists(path):
            with open(path) as file:
                key_lines += [line.strip() for line in file
                              if any(f"event={event} " in line for event in KEY_EVENTS)]
    #put H1 and H2 lines in time order (the time is the 2nd field), sort is stable for same-ms lines
    key_lines.sort(key=lambda line: line.split()[1])

    sent = read_summary(os.path.join(logs, "H1.log"))
    got = read_summary(os.path.join(logs, "H2.log"))
    return sender_ended, sent, got, key_lines


"""
CHECK CASE
- What each case must show, returns a list of (what, ok)
"""
def check_case(case, sender_ended, sent, got):
    checks = [("sender ended by itself", sender_ended)]
    if case == "unreachable":
        checks += [
            ("status FAILED", sent.get("status") == "FAILED"),
            (f"{MAX_RETRIES} retransmissions then stop", sent.get("retransmissions") == str(MAX_RETRIES)),
        ]
        return checks

    checks += [
        ("status DONE", sent.get("status") == "DONE"),
        (f"receiver delivered {COUNT}/{COUNT} in order", got.get("delivered") == str(COUNT) and got.get("complete") == "yes"),
    ]
    if case == "no_loss":
        checks += [("0 retransmissions", sent.get("retransmissions") == "0"),
                   ("0 duplicates", got.get("duplicates") == "0")]
    if case == "drop_data":
        checks += [("1 retransmission", sent.get("retransmissions") == "1"),
                   ("0 duplicates (the lost DATA never arrived)", got.get("duplicates") == "0")]
    if case == "drop_last_ack":
        checks += [("1 retransmission", sent.get("retransmissions") == "1"),
                   ("1 duplicate (last message, ACKed again, not delivered again)", got.get("duplicates") == "1")]
    return checks


def main():
    lines = [
        "# Track B: stop-and-wait evidence",
        "",
        f"{COUNT} messages, path H1-RA-RB-RD-H2, no random loss, ACK timeout {TIMEOUT:g}s, {MAX_RETRIES} retries.",
        "Made by `python3 evidence_b.py`. Full logs: `results/track_b/evidence_<case>/logs/`.",
        "",
    ]
    all_ok = True
    for case in CASES:
        print(f"running {case} ...", flush=True)
        sender_ended, sent, got, key_lines = run_case(case)
        checks = check_case(case, sender_ended, sent, got)
        ok = all(passed for _, passed in checks)
        all_ok = all_ok and ok
        print(f"  {'PASS' if ok else 'FAIL'}", flush=True)
        for what, passed in checks:
            print(f"    [{'x' if passed else ' '}] {what}")

        lines += [f"## {case}: {'PASS' if ok else 'FAIL'}", ""]
        lines += [f"- [{'x' if passed else ' '}] {what}" for what, passed in checks]
        lines += ["", "```"] + key_lines + ["```", ""]

    with open(os.path.join(OUT, "evidence.md"), "w") as file:
        file.write("\n".join(lines))
    print("written results/track_b/evidence.md")
    if not all_ok:
        sys.exit(1)


if __name__ == "__main__":
    main()
