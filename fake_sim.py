"""Small test simulator implementing the shared contract in contract.md."""
import copy
import heapq
import itertools


class FakeSim:
    def __init__(self, topo, node_cls, metrics=None, **node_kwargs):
        self.now = 0.0
        self.metrics = metrics
        self._q, self._n = [], itertools.count()
        self.links = {}
        for link in topo["links"]:
            key = frozenset((link["a"], link["b"]))
            self.links[key] = {
                "cost": link["cost"],
                "orig": link["cost"],
                "delay": link.get("delay", 1.0),
                "up": True,
                "epoch": 0,
            }
        self.tables = {node_id: {} for node_id in topo["nodes"]}
        self.nodes = {node_id: node_cls(node_id, self, **node_kwargs) for node_id in topo["nodes"]}
        self._started = False

    def _key(self, a, b):
        key = frozenset((a, b))
        if key not in self.links:
            raise ValueError(f"unknown link {a}-{b}")
        return key

    def neighbors(self, node):
        if node not in self.nodes:
            raise ValueError(f"unknown node {node!r}")
        return {
            next(iter(key - {node})): link["cost"]
            for key, link in self.links.items()
            if node in key and link["up"]
        }

    def send(self, src, dst, msg):
        key = self._key(src, dst)
        if not isinstance(msg, dict) or "type" not in msg:
            raise ValueError('msg must be a dict with a "type" key')
        link = self.links[key]
        if not link["up"]:
            return
        if self.metrics:
            self.metrics.on_send(self.now, src, dst, msg)
        msg_copy = copy.deepcopy(msg)
        sent_epoch = link["epoch"]
        self.schedule(
            link["delay"],
            lambda: self._deliver(src, dst, msg_copy, key, sent_epoch),
        )

    def schedule(self, delay, fn):
        if delay < 0:
            raise ValueError("delay must be >= 0")
        heapq.heappush(self._q, (round(self.now + delay, 9), next(self._n), fn))

    def report_table(self, node, table):
        if node not in self.tables:
            raise ValueError(f"unknown node {node!r}")
        snapshot = {dest: (hop, cost) for dest, (hop, cost) in table.items()}
        if snapshot == self.tables[node]:
            return
        self.tables[node] = snapshot
        if self.metrics:
            self.metrics.report_table(self.now, node, snapshot)

    def _deliver(self, src, dst, msg, key, sent_epoch):
        # Any failure/recovery transition invalidates messages already in flight.
        link = self.links[key]
        if link["up"] and link["epoch"] == sent_epoch:
            self.nodes[dst].on_message(src, msg)

    def start(self):
        if self._started:
            return
        self._started = True
        for node_id in sorted(self.nodes):
            self.nodes[node_id].on_start()

    def run(self):
        while self._q:
            t, _, fn = heapq.heappop(self._q)
            self.now = t
            fn()
        return self.now

    def _event(self, label, a, b, new_cost):
        key = self._key(a, b)
        link = self.links[key]
        if self.metrics:
            self.metrics.mark_event(self.now, label)
        new_up = new_cost is not None
        if link["up"] != new_up:
            link["epoch"] += 1
        link["up"] = new_up
        if new_cost is not None:
            link["cost"] = new_cost
        self.nodes[a].on_link_change(b, new_cost)
        self.nodes[b].on_link_change(a, new_cost)

    def set_cost(self, a, b, cost):
        link = self.links[self._key(a, b)]
        if not link["up"]:
            raise ValueError(f"link {a}-{b} is down; use recover()")
        if not isinstance(cost, int) or isinstance(cost, bool) or cost <= 0:
            raise ValueError("cost must be a positive integer")
        self._event(f"cost {a}-{b} -> {cost}", a, b, cost)

    def fail(self, a, b):
        link = self.links[self._key(a, b)]
        if not link["up"]:
            raise ValueError(f"link {a}-{b} is already down")
        self._event(f"fail {a}-{b}", a, b, None)

    def recover(self, a, b):
        link = self.links[self._key(a, b)]
        if link["up"]:
            raise ValueError(f"link {a}-{b} is already up")
        self._event(f"recover {a}-{b}", a, b, link["cost"])
