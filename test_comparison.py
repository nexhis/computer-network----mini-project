import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from host import run_comparison, run_transfer, send_echo
from packet import DEFAULT_HOP_LIMIT, ECHO_REPLY, Packet


CONFIG = {
    "H1": {"type": "host", "vaddr": 1, "port": 5001, "neighbors": ["RA"]},
}


class TestEchoComparison(unittest.TestCase):
    def test_send_echo_reports_rtt_and_payload_match(self):
        reply = Packet(2, 1, DEFAULT_HOP_LIMIT, ECHO_REPLY, 123, b"ping")

        with (
            patch("host.send_to_router", return_value=True),
            patch("host.receive_packet", return_value=reply),
            patch("host.time.time_ns", return_value=123),
            patch("host.log_event") as log_event,
        ):
            result = send_echo("H1", CONFIG, Mock(), 2, "ping", timeout=1.0)

        self.assertIsNotNone(result)
        rtt_ms, payload_matches = result
        self.assertGreaterEqual(rtt_ms, 0)
        self.assertTrue(payload_matches)
        ok_note = next(
            call.kwargs["note"]
            for call in log_event.call_args_list
            if call.args[1] == "OK"
        )
        self.assertIn("payload=MATCH", ok_note)

    def test_run_comparison_counts_loss_and_payload_mismatch(self):
        with (
            patch(
                "host.send_echo",
                side_effect=[(1.0, True), (2.0, False), None],
            ),
            patch("host.log_event") as log_event,
        ):
            stats = run_comparison(
                "H1",
                CONFIG,
                object(),
                2,
                "ping",
                timeout=1.0,
                count=3,
                interval=0,
                route_label="RB",
            )

        self.assertEqual(stats["sent"], 3)
        self.assertEqual(stats["received"], 2)
        self.assertEqual(stats["lost"], 1)
        self.assertEqual(stats["payload_matches"], 1)
        self.assertEqual(stats["payload_mismatches"], 1)
        self.assertEqual(stats["min_rtt_ms"], 1.0)
        self.assertEqual(stats["avg_rtt_ms"], 1.5)
        self.assertEqual(stats["max_rtt_ms"], 2.0)
        summary_note = next(
            call.kwargs["note"]
            for call in log_event.call_args_list
            if call.args[1] == "SUMMARY"
        )
        self.assertIn("route=RB sent=3 received=2 lost=1", summary_note)
        self.assertIn("payload_match=1 payload_mismatch=1", summary_note)

    def test_reliable_transfer_keeps_its_default_timeout(self):
        args = SimpleNamespace(
            count=2,
            run_id=7,
            send_to=2,
            timeout=None,
            max_retries=5,
            best_effort=False,
            rate=None,
            drop_data_seq=None,
        )
        server_socket = Mock()
        stats = {"status": "DONE"}

        with (
            patch("reliable.generate_messages", return_value=[b"msg 1", b"msg 2"]),
            patch("reliable.send_reliable", return_value=stats) as send_reliable,
            patch("reliable.summary_line", return_value="summary"),
            patch("host.log_event"),
        ):
            run_transfer("H1", CONFIG, server_socket, args)

        self.assertEqual(send_reliable.call_args.kwargs["timeout"], 1.0)


if __name__ == "__main__":
    unittest.main()
