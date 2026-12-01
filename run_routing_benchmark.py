"""Three-condition, three-run routing evaluation (LS, DV, Compact DV).

Default design: 50-router connected topology, three independent seeds, and
three event conditions: link failure, link recovery, and cost increase.
Each trial is run on the same topology for all three algorithms. The output
contains raw observations plus mean and sample standard deviation.

Run from the project root:
    python run_routing_benchmark.py
    python run_routing_benchmark.py --nodes 10 --seeds 1 2 3

Use a larger --nodes value only if there is enough time; path-vector DV can
be expensive on dense 200-router graphs.
"""
import argparse
import csv
import json
import math
import statistics
import time
from pathlib import Path

import networkx as nx

from dv_node import DVNode as StandardDV
from dv_node_compact import DVNode as CompactDV
from engine import Sim
from ls_node import LSNode
from metrics import Metrics
from graphgen import random_topology

ALGORITHMS = {
    "Link-State": LSNode,
    "Standard DV": StandardDV,
    "Compact DV": CompactDV,
}
CONDITIONS = ("link_failure", "link_recovery", "cost_increase")


def graph_from_topology(topo):
    graph = nx.Graph()
    graph.add_nodes_from(topo["nodes"])
    for link in topo["links"]:
        graph.add_edge(link["a"], link["b"], weight=link["cost"])
    return graph


def select_test_edge(graph, seed):
    bridges = {frozenset(edge) for edge in nx.bridges(graph)}
    candidates = [
        tuple(sorted(edge)) for edge in graph.edges
        if frozenset(edge) not in bridges
    ]
    if not candidates:
        raise RuntimeError("topology has no non-bridge link for a connected test")
    candidates.sort()
    return candidates[(seed - 1) % len(candidates)]


def verify_routes(sim, graph, label):
    for src, node in sim.nodes.items():
        expected = nx.single_source_dijkstra_path_length(graph, src, weight="weight")
        expected.pop(src, None)
        actual = node.table
        if set(actual) != set(expected):
            raise AssertionError(f"{label}: reachable destinations differ at {src}")
        for dest, (next_hop, cost) in actual.items():
            if not math.isclose(cost, expected[dest], rel_tol=0, abs_tol=1e-9):
                raise AssertionError(
                    f"{label}: {src}->{dest} cost {cost} != {expected[dest]}"
                )
            if not graph.has_edge(src, next_hop):
                raise AssertionError(f"{label}: {src}->{dest} has non-neighbor next hop")


def run_trial(node_cls, topology, condition, edge, seed, algorithm):
    graph = graph_from_topology(topology)
    metrics = Metrics()
    sim = Sim(topology, node_cls, metrics=metrics)
    sim.run()  # initial convergence
    verify_routes(sim, graph, f"{algorithm}, seed={seed}, initial")

    a, b = edge
    original_cost = graph[a][b]["weight"]

    if condition == "link_failure":
        graph.remove_edge(a, b)
        start = time.perf_counter()
        sim.fail(a, b)
        sim.run()
    elif condition == "link_recovery":
        # Create a stable failed-link state before starting the measured
        # recovery window. Metrics.summary()[-1] is the recovery window.
        graph.remove_edge(a, b)
        sim.fail(a, b)
        sim.run()
        graph.add_edge(a, b, weight=original_cost)
        start = time.perf_counter()
        sim.recover(a, b)
        sim.run()
    elif condition == "cost_increase":
        new_cost = original_cost + 5
        graph[a][b]["weight"] = new_cost
        start = time.perf_counter()
        sim.set_cost(a, b, new_cost)
        sim.run()
    else:
        raise ValueError(f"unknown condition: {condition}")

    wall_seconds = time.perf_counter() - start
    verify_routes(sim, graph, f"{algorithm}, seed={seed}, {condition}")
    window = metrics.summary()[-1]
    return {
        "algorithm": algorithm,
        "condition": condition,
        "seed": seed,
        "nodes": len(topology["nodes"]),
        "links": len(topology["links"]),
        "edge": f"{a}-{b}",
        "convergence_time": window["convergence_time"],
        "rounds": window["rounds"],
        "messages": window["messages"],
        "bytes": window["bytes"],
        "table_changes": window["table_changes"],
        "wall_seconds": round(wall_seconds, 6),
        "routes_verified": True,
    }


def aggregate(rows):
    metrics = ("convergence_time", "rounds", "messages", "bytes", "table_changes", "wall_seconds")
    summary = []
    for algorithm in ALGORITHMS:
        for condition in CONDITIONS:
            group = [r for r in rows if r["algorithm"] == algorithm and r["condition"] == condition]
            item = {"algorithm": algorithm, "condition": condition, "n": len(group)}
            for key in metrics:
                values = [float(r[key]) for r in group]
                item[key + "_mean"] = round(statistics.mean(values), 4)
                item[key + "_sd"] = round(statistics.stdev(values), 4) if len(values) > 1 else 0.0
            summary.append(item)
    return summary


def main():
    parser = argparse.ArgumentParser(description="LS vs DV three-condition, three-run evaluation")
    parser.add_argument("--nodes", type=int, default=50, help="router count per generated topology (default: 50)")
    parser.add_argument("--avg-degree", type=float, default=3.0)
    parser.add_argument("--seeds", type=int, nargs="+", default=[1, 2, 3])
    parser.add_argument("--out", default="results/routing_benchmark_50.json")
    parser.add_argument("--csv", default="results/routing_benchmark_50.csv")
    args = parser.parse_args()

    if len(args.seeds) != 3:
        parser.error("exactly three seeds are required for the required 3-run design")

    rows = []
    for seed in args.seeds:
        topology = random_topology(args.nodes, avg_degree=args.avg_degree, seed=seed)
        edge = select_test_edge(graph_from_topology(topology), seed)
        print(f"\nSeed {seed}: {args.nodes} routers, measured link {edge[0]}-{edge[1]}")
        for condition in CONDITIONS:
            for algorithm, node_cls in ALGORITHMS.items():
                result = run_trial(node_cls, topology, condition, edge, seed, algorithm)
                rows.append(result)
                print(
                    f"  {condition:14s} | {algorithm:12s} | "
                    f"conv={result['convergence_time']:.3f} | "
                    f"messages={result['messages']} | bytes={result['bytes']}"
                )

    summary = aggregate(rows)
    output = {
        "design": {
            "topology_nodes": args.nodes,
            "avg_degree": args.avg_degree,
            "conditions": list(CONDITIONS),
            "seeds": args.seeds,
            "runs_per_condition_per_algorithm": 3,
            "delay": "1.0 simulated time unit per link",
            "costs": "positive integer link weights; cost increase adds 5",
            "note": "Three event conditions, each repeated on three independently seeded connected topologies.",
        },
        "raw_runs": rows,
        "summary_mean_sample_sd": summary,
    }

    out_path = Path(args.out)
    csv_path = Path(args.csv)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    with csv_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print("\nMEAN AND SAMPLE STANDARD DEVIATION (n=3)")
    print("Algorithm     Condition        Conv mean±SD   Messages mean±SD   Bytes mean±SD")
    for item in summary:
        print(
            f"{item['algorithm']:13s} {item['condition']:15s} "
            f"{item['convergence_time_mean']:6.3f}±{item['convergence_time_sd']:<6.3f} "
            f"{item['messages_mean']:8.1f}±{item['messages_sd']:<8.1f} "
            f"{item['bytes_mean']:10.1f}±{item['bytes_sd']:<10.1f}"
        )
    print(f"\nSaved raw and aggregate results to {out_path} and {csv_path}")


if __name__ == "__main__":
    main()
