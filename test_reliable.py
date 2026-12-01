import socket
import unittest
from unittest import mock

import reliable
from packet import ACK, DEFAULT_HOP_LIMIT, Packet, make_id, split_id, split_payload

"""
TESTS FOR reliable.py (sender side)
- The real network is replaced by FakeNetwork, which plays a simple receiver:
  it delivers each new seq once and in order, and ACKs every DATA it gets (duplicates too)
- Packets can be dropped on purpose by their send number (DATA) or by seq (ACK)
- No real sockets or sleeping: a timeout happens right away when no ACK is waiting
"""

SENDER = 1
RECEIVER = 2
CONFIG = {"H1": {"type": "host", "vaddr": SENDER, "port": 0, "neighbors": ["RA"]}}


"""
FAKE NETWORK
- send() stands in for host.send_to_router, receive() for host.receive_packet
- drop_data_sends: which DATA sends to lose (1 = the first DATA sent, 2 = the second, ...)
- drop_ack_seqs: for which seqs to lose the ACK once (the first ACK for that seq)
- drop_all: lose every DATA, as if the destination was unreachable
"""
class FakeNetwork:
    def __init__(self, drop_data_sends=(), drop_ack_seqs=(), drop_all=False):
        self.drop_data_sends = set(drop_data_sends)
        self.drop_ack_seqs = set(drop_ack_seqs)
        self.drop_all = drop_all
        self.sent = []          #every DATA the sender sent, in order
        self.delivered = []     #message bodies the fake receiver delivered
        self.expected_seq = 1
        self.waiting_acks = []

    def send(self, device_name, config, server_socket, packet):
        self.sent.append(packet)
        if self.drop_all or len(self.sent) in self.drop_data_sends:
            return True

        seq, total, body = split_payload(packet.payload)
        if seq == self.expected_seq:
            self.delivered.append(body)
            self.expected_seq += 1

        if seq in self.drop_ack_seqs:
            self.drop_ack_seqs.discard(seq)
            return True
        self.waiting_acks.append(Packet(RECEIVER, SENDER, DEFAULT_HOP_LIMIT, ACK, packet.msg_id, b""))
        return True

    def receive(self, device_name, config, server_socket):
        if not self.waiting_acks:
            raise socket.timeout()
        return self.waiting_acks.pop(0)


"""
RUN RELIABLE
- Runs the sender against a FakeNetwork
"""
def run_reliable(network, count=5, max_retries=3, **options):
    with mock.patch.object(reliable, "send_to_router", network.send), \
         mock.patch.object(reliable, "receive_packet", network.receive):
        return reliable.send_reliable("H1", CONFIG, mock.Mock(), RECEIVER,
                                      reliable.generate_messages(count), run_id=7,
                                      timeout=0.01, max_retries=max_retries, **options)


"""
RUN BEST EFFORT
- Runs the best-effort sender against a FakeNetwork, no rate limit so the test is fast
"""
def run_best_effort(network, count=5):
    with mock.patch.object(reliable, "send_to_router", network.send):
        return reliable.send_best_effort("H1", CONFIG, mock.Mock(), RECEIVER,
                                         reliable.generate_messages(count), run_id=7, rate=None)


class TestStopAndWait(unittest.TestCase):

    def test_no_loss_in_order_no_duplicates(self):
        network = FakeNetwork()
        stats = run_reliable(network)
        self.assertEqual(stats["status"], "DONE")
        self.assertEqual(network.delivered, reliable.generate_messages(5))
        self.assertEqual(stats["retransmissions"], 0)
        self.assertEqual(stats["sent"], 5)
        self.assertEqual([split_id(p.msg_id) for p in network.sent], [(7, s) for s in range(1, 6)])

    def test_one_dropped_data_is_retransmitted(self):
        network = FakeNetwork(drop_data_sends={3})   #DATA seq 3 lost the first time
        stats = run_reliable(network)
        self.assertEqual(stats["status"], "DONE")
        self.assertEqual(network.delivered, reliable.generate_messages(5))
        self.assertEqual(stats["retransmissions"], 1)
        self.assertEqual(stats["sent"], 6)

    def test_dropped_final_ack_still_completes(self):
        network = FakeNetwork(drop_ack_seqs={5})     #ACK of the last message lost once
        stats = run_reliable(network)
        self.assertEqual(stats["status"], "DONE")
        #the receiver got seq 5 twice but delivered it only once
        self.assertEqual(network.delivered, reliable.generate_messages(5))
        self.assertEqual(stats["retransmissions"], 1)
        self.assertEqual(stats["acked"], 5)

    def test_unreachable_destination_fails_bounded(self):
        network = FakeNetwork(drop_all=True)
        stats = run_reliable(network, max_retries=3)
        self.assertEqual(stats["status"], "FAILED")
        #first send + 3 retransmissions of seq 1, then it stops
        self.assertEqual(stats["sent"], 4)
        self.assertEqual(stats["retransmissions"], 3)
        self.assertEqual(stats["acked"], 0)

    def test_old_ack_is_ignored(self):
        network = FakeNetwork()
        #a late duplicate ACK for seq 1 is waiting when the sender waits for seq 2
        stale = Packet(RECEIVER, SENDER, DEFAULT_HOP_LIMIT, ACK, make_id(7, 1), b"")
        original_send = network.send

        def send_and_inject(*args):
            packet = args[3]
            if split_id(packet.msg_id)[1] == 2:
                network.waiting_acks.append(stale)
            return original_send(*args)

        network.send = send_and_inject
        stats = run_reliable(network, count=3)
        self.assertEqual(stats["status"], "DONE")
        self.assertEqual(stats["retransmissions"], 0)

    def test_drop_data_seq_loses_only_the_first_send(self):
        network = FakeNetwork()
        stats = run_reliable(network, drop_data_seq=3)
        self.assertEqual(stats["status"], "DONE")
        self.assertEqual(network.delivered, reliable.generate_messages(5))
        #seq 3 counts as sent twice (the lost one + the RETX), but only the RETX reached the network
        self.assertEqual(stats["sent"], 6)
        self.assertEqual(stats["retransmissions"], 1)
        self.assertEqual(len(network.sent), 5)


class TestBestEffort(unittest.TestCase):

    def test_sends_each_message_once(self):
        network = FakeNetwork()
        stats = run_best_effort(network)
        self.assertEqual(stats["status"], "SENT")
        self.assertEqual(stats["mode"], "best-effort")
        self.assertEqual([split_id(p.msg_id) for p in network.sent], [(7, s) for s in range(1, 6)])
        self.assertEqual(stats["retransmissions"], 0)

    def test_lost_message_is_not_sent_again(self):
        network = FakeNetwork(drop_data_sends={2})
        stats = run_best_effort(network)
        self.assertEqual(stats["sent"], 5)
        self.assertEqual(stats["retransmissions"], 0)
        #msg 2 was lost and never comes back, the fake receiver only delivers in order so it stops at 1
        self.assertNotIn(b"msg 2", network.delivered)


class TestRate(unittest.TestCase):

    def test_no_rate_means_no_wait(self):
        with mock.patch.object(reliable.time, "sleep") as sleep:
            self.assertEqual(reliable.wait_for_rate(5.0, None), 5.0)
        sleep.assert_not_called()

    def test_waits_until_next_time(self):
        #now is 100.0, the next message may go at 100.05, rate 10/s -> next one at 100.15
        with mock.patch.object(reliable.time, "monotonic", return_value=100.0), \
             mock.patch.object(reliable.time, "sleep") as sleep:
            next_time = reliable.wait_for_rate(100.05, 10)
        sleep.assert_called_once()
        self.assertAlmostEqual(sleep.call_args.args[0], 0.05)
        self.assertAlmostEqual(next_time, 100.15)

    def test_no_wait_when_already_late(self):
        with mock.patch.object(reliable.time, "monotonic", return_value=100.0), \
             mock.patch.object(reliable.time, "sleep") as sleep:
            next_time = reliable.wait_for_rate(99.0, 10)
        sleep.assert_not_called()
        self.assertAlmostEqual(next_time, 100.1)


if __name__ == "__main__":
    unittest.main()
