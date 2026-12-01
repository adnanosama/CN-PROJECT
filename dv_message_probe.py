import json
import random

from fake_sim import FakeSim
from dv_node_compact import DVNode
from test_dv import random_graph, to_topo


def run_probe():
    rng = random.Random(1)
    G = random_graph(30, 60, rng)

    sim = FakeSim(to_topo(G), DVNode)

    samples = []
    original_send = sim.send

    def measured_send(src, dst, msg):
        vector = msg.get("vector", {})

        pathless_vector = {
            dest: {"cost": info.get("cost")}
            for dest, info in vector.items()
            if isinstance(info, dict)
        }

        pathless_msg = dict(msg)
        pathless_msg["vector"] = pathless_vector

        actual_bytes = len(
            json.dumps(msg, sort_keys=True, separators=(",", ":"))
        )

        pathless_bytes = len(
            json.dumps(pathless_msg, sort_keys=True, separators=(",", ":"))
        )

        paths = [
            info.get("path", [])
            for info in vector.values()
            if isinstance(info, dict)
        ]

        samples.append({
            "bytes": actual_bytes,
            "pathless_bytes": pathless_bytes,
            "path_bytes_estimate": actual_bytes - pathless_bytes,
            "destinations": len(vector),
            "path_nodes": sum(len(p) for p in paths),
            "max_path": max((len(p) for p in paths), default=0)
        })

        original_send(src, dst, msg)

    sim.send = measured_send

    print("Starting 30-node diagnostic...", flush=True)
    sim.start()
    sim.run()

    print("\nDIAGNOSTIC RESULTS")
    print("Total DV messages:", len(samples))

    if samples:
        total = len(samples)

        avg_actual = sum(s["bytes"] for s in samples) / total
        avg_pathless = sum(s["pathless_bytes"] for s in samples) / total
        avg_overhead = sum(s["path_bytes_estimate"] for s in samples) / total

        print("Average actual message bytes:", round(avg_actual, 2))
        print("Average pathless message bytes:", round(avg_pathless, 2))
        print("Average estimated path overhead:", round(avg_overhead, 2))

        print(
            "Estimated path overhead percentage:",
            round((avg_overhead / avg_actual) * 100, 2),
            "%"
        )

        print("Average destinations per message:", round(
            sum(s["destinations"] for s in samples) / total, 2
        ))

        print("Average path nodes per message:", round(
            sum(s["path_nodes"] for s in samples) / total, 2
        ))

        print("Largest path in any message:", max(
            s["max_path"] for s in samples
        ))

        print("Largest message bytes:", max(
            s["bytes"] for s in samples
        ))


if __name__ == "__main__":
    run_probe()