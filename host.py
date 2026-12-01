import argparse
import socket
import time

from logger import log_event
from network import send_over_link, start
from packet import (
    DEFAULT_HOP_LIMIT,
    ECHO_REPLY,
    ECHO_REQUEST,
    MAX_PACKET_SIZE,
    Packet,
    PacketError,
    decode,
)

#how long a host waits for an echo reply before giving up (no retransmission)
RESPONSE_TIMEOUT = 2.0

def send_to_router(device_name, config, server_socket, packet):
    neighbors = config[device_name]["neighbors"]
    if not neighbors or neighbors[0] not in config:
        log_event(device_name, "DROP", packet, note="invalid next hop")
        return False

    next_hop = neighbors[0]

    #log SEND first, so a link loss DROP from send_over_link comes after it in the log
    log_event(device_name, "SEND", packet, next_hop)
    try:
        send_over_link(device_name, config, server_socket, packet, next_hop)
    except OSError as err:
        log_event(device_name, "DROP", packet, next_hop, note=f"invalid next hop {next_hop!r}: {err}")
        return False
    return True

def handle_packet(device_name, config, server_socket, packet):
    host_address = config[device_name]["vaddr"]
    if packet.dst != host_address:
        log_event(device_name, "DROP", packet, note="packet is not addressed to this host")
        return

    text = packet.payload.decode(errors="replace")
    log_event(device_name, "RECV", packet, note=f"payload='{text}'")

    if packet.msg_type == ECHO_REQUEST:
        reply = Packet(
            src=host_address,
            dst=packet.src,
            hop_limit=DEFAULT_HOP_LIMIT,
            msg_type=ECHO_REPLY,
            msg_id=packet.msg_id,
            payload=packet.payload,
        )
        send_to_router(device_name, config, server_socket, reply)


def receive_packet(device_name, config, server_socket):
    data, address = server_socket.recvfrom(MAX_PACKET_SIZE + 1)
    try:
        packet = decode(data)
    except PacketError as err:
        log_event(device_name, "DROP", note=f"{err} from {address}")
        return None
    handle_packet(device_name, config, server_socket, packet)
    return packet


def send_echo(device_name, config, server_socket, destination, message, timeout=RESPONSE_TIMEOUT):
    source = config[device_name]["vaddr"]
    msg_id = time.time_ns() & 0xFFFFFFFF
    sent_at = time.monotonic()
    request = Packet(
        src=source,
        dst=destination,
        hop_limit=DEFAULT_HOP_LIMIT,
        msg_type=ECHO_REQUEST,
        msg_id=msg_id,
        payload=message.encode(),
    )
    if not send_to_router(device_name, config, server_socket, request):
        return None

    deadline = time.monotonic() + timeout
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            log_event(device_name, "TIMEOUT", request, note=f"no reply after {timeout:g}s")
            return

        server_socket.settimeout(remaining)
        try:
            packet = receive_packet(device_name, config, server_socket)
        except socket.timeout:
            log_event(device_name, "TIMEOUT", request, note=f"no reply after {timeout:g}s")
            return

        if (
            packet is not None
            and packet.dst == source
            and packet.src == destination
            and packet.msg_type == ECHO_REPLY
            and packet.msg_id == msg_id
        ):
            rtt_ms = (time.monotonic() - sent_at) * 1000
            payload_matches = packet.payload == message.encode()
            payload_status = "MATCH" if payload_matches else "MISMATCH"
            log_event(
                device_name,
                "OK",
                packet,
                note=f"matching reply from {destination} rtt={rtt_ms:.3f}ms payload={payload_status}",
            )
            return rtt_ms, payload_matches


def run_comparison(
    device_name,
    config,
    server_socket,
    destination,
    message,
    timeout,
    count,
    interval,
    route_label,
):
    rtts = []
    received = 0
    payload_matches = 0

    for attempt in range(1, count + 1):
        log_event(
            device_name,
            "TEST",
            note=f"route={route_label} attempt={attempt}/{count} dst={destination}",
        )
        result = send_echo(
            device_name,
            config,
            server_socket,
            destination,
            message,
            timeout,
        )
        if result is not None:
            rtt_ms, payload_matches_request = result
            received += 1
            rtts.append(rtt_ms)
            payload_matches += payload_matches_request

        if interval > 0 and attempt < count:
            time.sleep(interval)

    lost = count - received
    success_rate = received / count * 100
    loss_rate = lost / count * 100
    payload_mismatches = received - payload_matches
    minimum_rtt = min(rtts) if rtts else None
    average_rtt = sum(rtts) / len(rtts) if rtts else None
    maximum_rtt = max(rtts) if rtts else None

    def format_rtt(value):
        return f"{value:.3f}ms" if value is not None else "N/A"

    stats = {
        "sent": count,
        "received": received,
        "lost": lost,
        "success_rate": success_rate,
        "loss_rate": loss_rate,
        "payload_matches": payload_matches,
        "payload_mismatches": payload_mismatches,
        "min_rtt_ms": minimum_rtt,
        "avg_rtt_ms": average_rtt,
        "max_rtt_ms": maximum_rtt,
    }
    log_event(
        device_name,
        "SUMMARY",
        note=(
            f"route={route_label} sent={count} received={received} lost={lost} "
            f"success={success_rate:.1f}% loss={loss_rate:.1f}% "
            f"payload_match={payload_matches} payload_mismatch={payload_mismatches} "
            f"min_rtt={format_rtt(minimum_rtt)} avg_rtt={format_rtt(average_rtt)} "
            f"max_rtt={format_rtt(maximum_rtt)}"
        ),
    )
    return stats


"""
RUN TRANSFER
- Runs one transfer from the command line options:
  stop-and-wait (--reliable) or the best-effort baseline (--best-effort)
- Logs a SUMMARY line at the end and exits with code 1 if the transfer FAILED
- reliable.py is imported here and not at the top, because reliable.py imports from host.py
"""
def run_transfer(device_name, config, server_socket, args):
    import reliable

    messages = reliable.generate_messages(args.count)
    run_id = args.run_id if args.run_id is not None else reliable.make_run_id()
    rate = args.rate if args.rate is not None else reliable.DEFAULT_RATE

    if args.best_effort:
        stats = reliable.send_best_effort(
            device_name, config, server_socket, args.send_to, messages, run_id, rate=rate,
        )
    else:
        stats = reliable.send_reliable(
            device_name, config, server_socket, args.send_to, messages, run_id,
            timeout=args.timeout if args.timeout is not None else reliable.DEFAULT_TIMEOUT,
            max_retries=args.max_retries,
            rate=rate,
            drop_data_seq=args.drop_data_seq,
        )

    log_event(device_name, "SUMMARY", note=reliable.summary_line(stats))
    if stats["status"] == "FAILED":
        raise SystemExit(1)


def main():
    parser = argparse.ArgumentParser(description="Run a mini-internet host.")
    parser.add_argument("device_name")
    parser.add_argument("--send-to", type=int, help="send an echo request to this virtual address")
    parser.add_argument("--message", default="ping")
    parser.add_argument("--run", default="run", help="run name, logs go to logs/<run>/")

    #reliable transfer (Track B), with --send-to this replaces the echo probe
    parser.add_argument("--reliable", action="store_true", help="send --count messages with stop-and-wait")
    parser.add_argument("--count", type=int, default=10, help="how many generated messages to send")
    parser.add_argument(
        "--timeout",
        type=float,
        help="seconds to wait for an ACK or echo reply (defaults differ by mode)",
    )
    parser.add_argument("--max-retries", type=int, default=5, help="retransmissions per message before failing")
    parser.add_argument("--run-id", type=int, help="16 bit run id (default: taken from the clock)")
    parser.add_argument("--best-effort", action="store_true", help="send --count messages once each, no ACKs (baseline)")
    parser.add_argument("--rate", type=float, help="max new messages per second (default 20)")
    parser.add_argument("--drop-data-seq", type=int, help="lose the first send of this seq on purpose (--reliable only)")
    parser.add_argument(
        "--compare",
        action="store_true",
        help="send repeated echo probes and report route comparison statistics",
    )
    parser.add_argument("--interval", type=float, default=0.1, help="seconds between comparison probes")
    parser.add_argument("--route-label", default="configured", help="label for this route in the summary")
    args = parser.parse_args()

    if not 1 <= args.count <= 65535:
        parser.error("--count must be 1..65535")
    if args.run_id is not None and not 0 <= args.run_id <= 65535:
        parser.error("--run-id must be 0..65535")
    if args.timeout is not None and args.timeout <= 0:
        parser.error("--timeout must be greater than zero")
    if args.interval < 0:
        parser.error("--interval cannot be negative")
    if args.compare and args.reliable:
        parser.error("--compare and --reliable cannot be used together")
    if args.compare and args.send_to is None:
        parser.error("--compare requires --send-to")
    if args.best_effort and (args.reliable or args.compare):
        parser.error("--best-effort can't be used with --reliable or --compare")
    if args.rate is not None and args.rate <= 0:
        parser.error("--rate must be greater than zero")
    if args.drop_data_seq is not None and not args.reliable:
        parser.error("--drop-data-seq only works with --reliable")

    device_name, config, server_socket = start(args.device_name, "host", args.run)
    if args.send_to is not None:
        known_addresses = {info["vaddr"] for info in config.values()}
        if args.send_to not in known_addresses:
            parser.error(f"unknown destination virtual address: {args.send_to}")

        if args.reliable or args.best_effort:
            run_transfer(device_name, config, server_socket, args)
            return

        if args.compare:
            run_comparison(
                device_name,
                config,
                server_socket,
                args.send_to,
                args.message,
                args.timeout if args.timeout is not None else RESPONSE_TIMEOUT,
                args.count,
                args.interval,
                args.route_label,
            )
            return

        send_echo(
            device_name,
            config,
            server_socket,
            args.send_to,
            args.message,
            args.timeout if args.timeout is not None else RESPONSE_TIMEOUT,
        )
        return

    while True:
        receive_packet(device_name, config, server_socket)


if __name__ == "__main__":
    main()
