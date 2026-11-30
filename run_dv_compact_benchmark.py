
import random
import time
import networkx as nx

from fake_sim import FakeSim
from dv_node_compact import DVNode
from metrics import Metrics


def random_graph(n, extra, rng):
    G = nx.Graph()
    nodes = [str(i) for i in range(n)]
    G.add_nodes_from(nodes)

    for i in range(1, n):
        G.add_edge(
            nodes[i],
            nodes[rng.randrange(i)],
            weight=rng.randint(1, 10)
        )

    while extra > 0:
        a, b = rng.sample(nodes, 2)
        if not G.has_edge(a, b):
            G.add_edge(a, b, weight=rng.randint(1, 10))
            extra -= 1

    return G


def to_topo(G):
    return {
        "nodes": list(G.nodes),
        "links": [
            {
                "a": a,
                "b": b,
                "cost": d["weight"],
                "delay": 1.0
            }
            for a, b, d in G.edges(data=True)
        ]
    }


def check(sim, G, where):
    for src, node in sim.nodes.items():
        want = {
            d: c
            for d, c in nx.single_source_dijkstra_path_length(
                G, src, weight="weight"
            ).items()
            if d != src
        }

        got = node.table

        assert set(got) == set(want), (
            f"{where}: node {src} reachable destinations differ"
        )

        for dest, (nh, cost) in got.items():
            assert cost == want[dest], (
                f"{where}: {src}->{dest}: "
                f"{cost} != {want[dest]}"
            )

            assert G.has_edge(src, nh), (
                f"{where}: invalid next hop {nh}"
            )


def run_benchmark():
    seed = 1
    n = 200
    extra = 400
    events = 3

    rng = random.Random(seed)
    G = random_graph(n, extra, rng)

    m = Metrics()
    sim = FakeSim(to_topo(G), DVNode, m)

    print("Starting 200-node DV benchmark...", flush=True)

    t = time.time()
    sim.start()
    sim.run()

    check(sim, G, "initial")

    print(
        f"Initial convergence completed "
        f"in {time.time() - t:.1f} real seconds",
        flush=True
    )

    down = []

    for e in range(events):
        kind = rng.choice(
            ["cost", "fail", "recover"] if down
            else ["cost", "fail"]
        )

        if kind == "cost":
            a, b = rng.choice(list(G.edges))
            c = rng.randint(1, 20)

            G[a][b]["weight"] = c
            sim.set_cost(a, b, c)

        elif kind == "fail":
            a, b = rng.choice(list(G.edges))
            old_cost = G[a][b]["weight"]

            down.append((a, b, old_cost))
            G.remove_edge(a, b)

            sim.fail(a, b)

        else:
            a, b, c = down.pop(rng.randrange(len(down)))

            G.add_edge(a, b, weight=c)
            sim.recover(a, b)

        sim.run()
        check(sim, G, f"event {e} {kind}")

        print(
            f"Event {e + 1}/{events}: {kind} "
            f"completed and routes verified",
            flush=True
        )

    print("\nDV BENCHMARK RESULTS")
    print(f"Total real runtime: {time.time() - t:.1f}s")

    for result in m.summary():
        print(result)


if __name__ == "__main__":
    run_benchmark()
