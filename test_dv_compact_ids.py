"""Regression test: compact DV must encode prefixed router IDs such as R001."""
import networkx as nx

from dv_node_compact import DVNode
from engine import Sim
from metrics import Metrics


def make_topology():
    graph = nx.Graph()
    graph.add_weighted_edges_from([
        ("R001", "R002", 1),
        ("R002", "R003", 2),
        ("R003", "R004", 1),
        ("R001", "R004", 8),
        ("R002", "R004", 4),
    ])
    return graph, {
        "nodes": list(graph.nodes),
        "links": [
            {"a": a, "b": b, "cost": int(data["weight"]), "delay": 1.0}
            for a, b, data in graph.edges(data=True)
        ],
    }


def assert_routes(sim, graph):
    for src, node in sim.nodes.items():
        expected = nx.single_source_dijkstra_path_length(graph, src, weight="weight")
        expected.pop(src, None)
        assert set(node.table) == set(expected)
        for dest, (next_hop, cost) in node.table.items():
            assert cost == expected[dest]
            assert graph.has_edge(src, next_hop)


def test_prefixed_ids_initial_and_after_failure_recovery():
    graph, topology = make_topology()
    sim = Sim(topology, DVNode, metrics=Metrics())
    sim.run()
    assert_routes(sim, graph)

    # R001-R002 is not a bridge in this topology.
    graph.remove_edge("R001", "R002")
    sim.fail("R001", "R002")
    sim.run()
    assert_routes(sim, graph)

    graph.add_edge("R001", "R002", weight=1)
    sim.recover("R001", "R002")
    sim.run()
    assert_routes(sim, graph)


if __name__ == "__main__":
    test_prefixed_ids_initial_and_after_failure_recovery()
    print("Prefixed router-ID compact DV test passed.")
