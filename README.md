# Routing Algorithm Simulator: Link-State vs Distance-Vector

**Computer Networks — Project 18**  
**FAST-NUCES**  
**Members:** Zaid Zubair (24K-0796), Adnan Osama (24K-0598), Atta Ur Rehman (24K-0969)

## Project overview

This project implements a Python discrete-event simulator for link-state (LS) and weighted, path-aware distance-vector (DV) routing. Routers exchange control messages through a shared simulation engine. The project injects link failures, recoveries, and cost changes, measures convergence and control-message overhead, demonstrates count-to-infinity and its mitigations, and validates the LS implementation against FRRouting (FRR) OSPF on a five-router Containerlab topology.

## Repository layout

| Files | Purpose |
|---|---|
| `engine.py`, `topology.py`, `contract.md` | Discrete-event engine, topology validation, and shared node interface |
| `graphgen.py`, `topo_*.json` | Seeded connected topology generation and saved graphs (`topo_3node.json`, `topo_demo.json`, `topo_10.json`, `topo_50.json`, `topo_200.json`) |
| `ls_node.py`, `metrics.py` | Link-state routing and convergence/message metrics |
| `dv_node.py` | Standard path-aware weighted DV router |
| `dv_node_compact.py` | DV router using deterministic compact integer IDs for destinations and paths |
| `dv_message_probe.py` | 30-node diagnostic script profiling path-vector payload overhead |
| `fake_sim.py` | Lightweight test simulator implementing the shared contract |
| `run_ls_demo.py`, `count_to_infinity.py` | Five-router LS demonstration and three-node count-to-infinity prototype |
| `gui_demo.py` | Interactive Tkinter visualizer for live packet animation, fault injection, and routing table inspection |
| `frr/ospf_tools.py`, `frr/compare_ospf.py` | FRR OSPF lab generation, route extraction, benchmarking, and route comparison |
| `frr_tables.json`, `sim_tables.json` | Saved FRR and simulator route tables for the OSPF comparison |
| `run_dv_benchmark.py`, `run_dv_compact_benchmark.py`, `benchmark_results.txt` | Supplementary single-seed 200-router DV benchmarks |
| `run_routing_benchmark.py` | Reproducible 3-condition × 3-run LS / Standard DV / Compact DV comparison |
| `results/ospf_bench.json` | FRR OSPF convergence results (three runs per condition) |
| `results/routing_benchmark_50.json`, `.csv` | Raw and aggregate 50-router simulator results (`n=3` per condition) |
| `test_*.py` | Automated test suites covering engine, LS, DV, compact IDs, scenarios, and contract |
| `Captures/` | OSPF `.pcapng` packet captures (`ospf_adjacency.pcapng`, `ospf_failure_recovery.pcapng`) |

## Requirements

- Python 3.10 or later
- `pip install networkx pytest`
- For FRR OSPF validation: Linux/WSL2 or a Linux VM, Docker, and containerlab

## Reproduce the simulator tests

Run the full automated suite (49 tests) from the repository root:

```bash
python -m pytest -q
```

Or run individual test modules directly:

```bash
python test_engine.py
python test_ls.py
python test_scenarios.py
python test_dv.py
python test_dv_compact.py
python test_dv_compact_ids.py
python test_fake_sim_contract.py
```

The DV tests compare reachable destinations, path costs, and next hops against NetworkX shortest paths. The compact-ID regression test uses prefixed router names such as `R001` and `R002` and checks convergence after link failure and recovery.

## Run the proof of concept and diagnostics

```bash
python run_ls_demo.py topo_demo.json sim_tables.json
python count_to_infinity.py
python dv_message_probe.py
```

- `run_ls_demo.py` runs the five-router link-state demonstration across startup, link failure, and recovery.
- `count_to_infinity.py` demonstrates the three-node count-to-infinity scenario and compares plain DV, split horizon, poisoned reverse, and link-state.
- `dv_message_probe.py` profiles serialized DV message sizes and path-vector payload overhead on a 30-node graph.

## Reproduce the 3 × 3 comparative evaluation

```bash
python run_routing_benchmark.py --nodes 50 --seeds 1 2 3
```

The experiment evaluates three conditions—`link_failure`, `link_recovery`, and `cost_increase` (+5)—across three independently seeded 50-router connected topologies (`--avg-degree 3.0`, seeds `1`, `2`, `3`). Each condition is run once per seed for Link-State, Standard DV, and Compact DV, and every final routing table is verified against NetworkX Dijkstra before results are recorded to:

- `results/routing_benchmark_50.json`
- `results/routing_benchmark_50.csv`

The original 200-router benchmark in `benchmark_results.txt` is a single-seed supplementary experiment and is reported separately from the three-run statistical table.

## OSPF validation (Linux/WSL2)

```bash
python3 frr/ospf_tools.py gen topo_demo.json lab
sudo containerlab deploy -t lab/ospf-lab.clab.yml
python3 frr/ospf_tools.py extract lab/lab_meta.json frr_tables.json
python3 frr/compare_ospf.py sim_tables.json frr_tables.json
python3 frr/ospf_tools.py bench lab/lab_meta.json A B --runs 3
sudo containerlab destroy -t lab/ospf-lab.clab.yml --cleanup
```

The saved comparison reports 20/20 route matches between the simulator and FRR OSPF on the five-router demonstration. OSPF convergence results are in `results/ospf_bench.json`; packet captures are in `Captures/`.

## Main results and interpretation

- **FRR OSPF route comparison:** 20/20 steady-state route costs and next hops agree (100%).
- **OSPF convergence:** Three runs are recorded for link failure, link recovery, cost increase (`1 -> 5`), and cost decrease (`5 -> 1`).
- **50-router simulator evaluation:** Evaluates Link-State, Standard DV, and Compact DV across three conditions × three runs (`n=3`).
- **Compact DV trade-off:** Uses a deterministic topology-wide router-ID map so prefixed IDs such as `R001` are encoded as small integers rather than falling back to strings. Across the 50-router conditions, it reduces serialized control-message bytes by ~30% while preserving Standard DV message counts and simulated convergence times, while adding slightly higher local host-side encoding/decoding work.

## AI-use disclosure

Claude (Anthropic) assisted with portions of the initial simulator code and documentation. ChatGPT / Gemini assisted with code review, the compact-ID mapping fix, FakeSim contract alignment, the reproducible 3x3 benchmark script, the interactive Tkinter GUI visualizer (gui_demo.py), and final report/README consistency checks. All code, experimental outputs, packet captures, and report text were reviewed, tested, and verified by the group prior to submission.