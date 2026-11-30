
"""Checks DVNode against NetworkX through network changes."""

import random
import networkx as nx

from fake_sim import FakeSim
from dv_node_compact import DVNode


def random_graph(n, extra, rng):
    G = nx.Graph()
    nodes = [str(i) for i in range(n)]
    G.add_nodes_from(nodes)

    # Create a connected graph
    for i in range(1, n):
        G.add_edge(
            nodes[i],
            nodes[rng.randrange(i)],
            weight=rng.randint(1, 10)
        )

    # Add extra links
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
                f"got {cost}, expected {want[dest]}"
            )

            assert G.has_edge(src, nh), (
                f"{where}: {src} next hop {nh} is not a direct neighbor"
            )

            rest = nx.dijkstra_path_length(
                G, nh, dest, weight="weight"
            )

            assert G[src][nh]["weight"] + rest == cost, (
                f"{where}: {src}->{dest} has an invalid next hop"
            )


def run_case(seed, n, extra, events=6):
    rng = random.Random(seed)
    G = random_graph(n, extra, rng)

    sim = FakeSim(to_topo(G), DVNode)

    # Initial convergence
    print(f"\nStarting seed={seed}", flush=True)

    sim.start()
    sim.run()

    print("Initial convergence complete", flush=True)

    check(sim, G, f"seed {seed} initial")

    down = []

    # Test network changes
    for e in range(events):

        choices = (
            ["cost", "fail", "recover"]
            if down
            else ["cost", "fail"]
        )

        kind = rng.choice(choices)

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

        print(
            f"Testing seed={seed}, event={e}, change={kind}",
            flush=True
        )

        sim.run()

        print("Converged. Checking routes...", flush=True)

        check(sim, G, f"seed {seed}, event {e}, {kind}")

    return True


if __name__ == "__main__":

    for seed in range(10):
        rng = random.Random(seed)

        n = rng.randint(4, 15)
        extra = rng.randint(0, 10)

        run_case(seed, n, extra, events=6)

    print("\n10 random graphs x 6 network changes: all tests passed!")
