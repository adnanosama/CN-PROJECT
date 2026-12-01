# Shared contract (v0.3)

Status: confirmed

## Topology file (JSON)

```json
{"nodes": ["A", "B"], "links": [{"a": "A", "b": "B", "cost": 1, "delay": 1.0}]}
```

- Node ids are non-empty strings with no duplicates.
- Links are undirected: no self-loops, no duplicate pairs (A-B is the same as B-A), and both endpoints must be listed in `nodes`.
- `cost` is a positive integer. `delay` is a finite number greater than 0 and defaults to 1.0.
- `load_topology()` returns a normalised dict in which every link has a float `delay`.

## Node interface (called by the engine)

- `__init__(self, node_id, sim, **options)`: `options` are the keyword arguments passed to `Sim(...)`; nodes that accept configuration options (such as `spf_holddown` on `LSNode`) receive them here, while `DVNode` and Compact `DVNode` accept `(self, node_id, sim)`.
- `on_start(self)`: called once at t=0, in sorted node-id order. At this point `sim.nodes` is fully populated.
- `on_message(self, from_id, msg)`: `msg` is a dict with a `"type"` key (for example `"LSA"` or `"DV"`). The node receives its own deep copy.
- `on_link_change(self, neighbor_id, cost)`: `cost` is the new cost, or `None` if the link went down. Called on both endpoints. The link state is already updated, so `sim.neighbors()` shows the new state inside the callback. A non-`None` cost on a link that was down means recovery.
- `self.table`: dict `dest_id -> (next_hop_id, cost)` using the topology's original string node IDs. The node itself is excluded and unreachable destinations are absent.

## Sim API (available to nodes)

- `sim.send(src, dst, msg)`: `dst` must be a direct neighbor, otherwise `ValueError`. `msg` must be a dict with a `"type"` key. If the link is down the message is dropped silently and not counted in metrics.
- `sim.neighbors(node_id)`: `{neighbor: cost}` for that node's own up links only.
- `sim.schedule(delay, fn)`: run `fn()` after `delay` simulated time units (delay is finite and at least 0).
- `sim.report_table(node_id, table)`: called by a node whenever its table changes. The engine copies the table, ignores repeats of an identical table and never reports the initial empty table.
- `sim.now`: current simulated time.
- `sim.nodes`: mapping of `node_id -> node_instance` (available once initialization completes, before `on_start()`).

## Engine behaviour

- Time is a float rounded to 9 decimals. Events with equal timestamps run in the order they were scheduled.
- Link events: `metrics.mark_event`, then the link state is updated, then `on_link_change` on both endpoints.
- Messages in flight on a link that fails are lost, even if the link recovers before they were due.
- `set_cost` on a down link, `fail` on a down link and `recover` on an up link all raise `ValueError`. `recover` restores the cost the link had when it failed.
- `run()` with no `until` runs until the event queue is empty (used by `LSNode` and event-triggered `DVNode` / Compact `DVNode`). `run(until=T)` must be used when nodes schedule periodic timers (such as the count-to-infinity prototype).
- Leave enough simulated time between events for the network to settle, otherwise one event's traffic is counted in the next.

## Metrics hooks (called by the engine)

- In `send`: `metrics.on_send(sim.now, src, dst, msg)`.
- In `report_table`: `metrics.report_table(sim.now, node_id, table)`.
- When a link event fires: `metrics.mark_event(sim.now, label)`.

## Notes

- Link-state convergence time includes the SPF hold-down (`spf_holddown`, default 0.1 time units), similar to OSPF's SPF throttle. Report it with the results.
- Standard `DVNode` (`dv_node.py`) and Compact `DVNode` (`dv_node_compact.py`) exchange triggered `{"type": "DV", "vector": ...}` updates whenever their routing table or advertised loop-free paths change, and suppress duplicate table reports via `sim.report_table()`.
- Compact `DVNode` builds a deterministic topology-wide integer ID map (`0..N-1`) from `sorted(self.sim.nodes)` inside `on_start()`, encoding destinations and path entries in transmitted messages while exposing standard string IDs in `self.table`.
- With a uniform link delay, convergence time and rounds are equivalent. `Metrics.summary(round_length=...)` converts between them.