"""Contract regression checks for FakeSim."""
from fake_sim import FakeSim
from metrics import Metrics


class Recorder:
    def __init__(self, node_id, sim):
        self.id = node_id
        self.sim = sim
        self.received = []

    def on_start(self):
        pass

    def on_message(self, from_id, msg):
        self.received.append((from_id, msg))

    def on_link_change(self, neighbor_id, cost):
        pass


def topology():
    return {"nodes": ["A", "B"], "links": [{"a": "A", "b": "B", "cost": 1, "delay": 1.0}]}


def test_duplicate_reports_are_ignored():
    metrics = Metrics()
    sim = FakeSim(topology(), Recorder, metrics)
    sim.start()
    table = {"B": ("B", 1)}
    sim.report_table("A", table)
    sim.report_table("A", table)
    assert metrics.windows[0]["table_changes"] == 1


def test_messages_in_flight_are_lost_after_fail_even_if_recovered():
    sim = FakeSim(topology(), Recorder)
    sim.start()
    sim.send("A", "B", {"type": "TEST", "value": 1})
    sim.fail("A", "B")
    sim.recover("A", "B")
    sim.run()
    assert sim.nodes["B"].received == []


def test_receiver_gets_independent_message_copy():
    sim = FakeSim(topology(), Recorder)
    sim.start()
    message = {"type": "TEST", "payload": [1, 2]}
    sim.send("A", "B", message)
    message["payload"].append(3)
    sim.run()
    assert sim.nodes["B"].received[0][1]["payload"] == [1, 2]


if __name__ == "__main__":
    test_duplicate_reports_are_ignored()
    test_messages_in_flight_are_lost_after_fail_even_if_recovered()
    test_receiver_gets_independent_message_copy()
    print("FakeSim contract tests passed.")
