# Routing Algorithm Simulator: Link-State vs Distance-Vector

**Computer Networks — Project 18**  
**FAST-NUCES**  
**Members:** Zaid Zubair (24K-0796), Adnan Osama (24K-0598), Atta Ur Rehman (24K-0969)

## Project overview

This project implements a Python discrete-event simulator for link-state (LS) and weighted, path-aware distance-vector (DV) routing. Routers exchange control messages through a shared simulation engine. The project injects link failures, recoveries and cost changes, measures convergence and message overhead, and validates the LS implementation against FRRouting (FRR) OSPF on a five-router topology.

The DV implementation is a simulator model; it is **not a complete RIPv2 implementation**. The supplied project files do not include a completed FRR `ripd` lab or RIP packet-capture validation. RIPv2 is discussed as the standard DV protocol reference, while the actual DV measurements in this repository are from the custom weighted DV simulator.

## Repository layout

| Files | Purpose |
|---|---|
| `engine.py`, `topology.py`, `contract.md` | Discrete-event engine, topology validation and shared node interface |
| `graphgen.py`, `topo_*.json` | Seeded connected topology generation (10, 50 and 200 nodes) |
| `ls_node.py`, `metrics.py` | Link-state routing and convergence/message metrics |
| `dv_node.py` | Standard path-aware weighted DV router |
| `dv_node_compact.py` | DV router using compact integer IDs for destinations and paths |
| `fake_sim.py` | Lightweight test simulator implementing the shared contract |
| `count_to_infinity.py`, `topo_3node.json` | Three-node count-to-infinity demonstration using a configurable DV prototype |
| `frr/ospf_tools.py`, `frr/compare_ospf.py` | FRR OSPF lab generation, table extraction and route comparison |
| `frr_tables.json`, `sim_tables.json` | Saved FRR and simulator route tables for the OSPF comparison |
| `run_dv_benchmark.py`, `run_dv_compact_benchmark.py` | Original single-seed 200-router DV benchmarks |
| `run_routing_benchmark.py` | Reproducible 3-condition × 3-run LS / DV / Compact-DV comparison |
| `results/ospf_bench.json` | FRR OSPF convergence results (three runs per condition) |
| `results/routing_benchmark_50.json`, `.csv` | Raw and aggregate 50-router simulator results |
| `Captures/` | OSPF `.pcapng` captures and annotated Wireshark screenshots |

## Requirements

- Python 3.10 or later
- `pip install networkx`
- For FRR OSPF validation: Linux/WSL2 or a Linux VM, Docker and containerlab

## Reproduce the simulator tests

Run from the repository root:

```bash
python test_engine.py
python test_ls.py
python test_scenarios.py
python test_dv.py
python test_dv_compact.py
python test_dv_compact_ids.py
python test_fake_sim_contract.py
```

The DV tests compare reachable destinations, path costs and next hops against NetworkX shortest paths. The compact-ID regression test uses router names such as `R001`, `R002` and checks convergence after failure and recovery.

## Run the proof of concept

```bash
python run_ls_demo.py topo_demo.json sim_tables.json
python count_to_infinity.py
```

The first command runs the five-router link-state demonstration. The second shows the three-node count-to-infinity scenario and compares plain DV, split horizon, poisoned reverse and link-state in the supplied prototype.

## Reproduce the 3 × 3 comparative evaluation

```bash
python run_routing_benchmark.py --nodes 50 --seeds 1 2 3
```

The experiment uses three conditions—link failure, link recovery and link-cost increase—and three independently seeded 50-router connected topologies. Each condition is run once per seed for Link-State, Standard DV and Compact DV. Every final routing table is checked against NetworkX Dijkstra before a result is recorded. The script writes raw runs and mean/sample standard deviation to:

- `results/routing_benchmark_50.json`
- `results/routing_benchmark_50.csv`

The saved `routing_benchmark_50.json` and `.csv` in this repository contain the completed run. The original 200-router benchmark in `benchmark_results.txt` is a single-seed supplementary experiment and must not be presented as a three-run statistical result.

## OSPF validation (Linux/WSL2)

```bash
python3 frr/ospf_tools.py gen topo_demo.json lab
sudo containerlab deploy -t lab/ospf-lab.clab.yml
python3 frr/ospf_tools.py extract lab/lab_meta.json frr_tables.json
python3 frr/compare_ospf.py sim_tables.json frr_tables.json
python3 frr/ospf_tools.py bench lab/lab_meta.json A B --runs 3
sudo containerlab destroy -t lab/ospf-lab.clab.yml --cleanup
```

The saved comparison reports 20/20 route matches between the simulator and FRR OSPF on the five-router demonstration. OSPF convergence results are in `results/ospf_bench.json`; packet evidence is in `Captures/`.

## Main results and interpretation

- FRR OSPF route comparison: 20/20 route costs and next hops agree.
- OSPF convergence: three runs are recorded for failure, recovery, cost increase and cost decrease.
- The 50-router simulator evaluation contains three conditions × three runs for each of LS, Standard DV and Compact DV.
- Compact DV uses a deterministic router-ID map, so IDs such as `R001` are encoded compactly rather than falling back to strings. In the 50-router experiment it reduces serialized control-message bytes while preserving Standard DV message counts and simulated convergence results.
- Compact encoding may increase host-side execution time because of encoding/decoding work; it is a communication-size optimization, not a universal speed improvement.
- FRR RIP validation is not included in this submission. Do not interpret the custom weighted DV simulation as an implementation or packet-level validation of RIPv2.

## AI-use disclosure

Claude (Anthropic) assisted with portions of the original code and documentation. ChatGPT assisted with code review, the compact-ID correction, FakeSim contract alignment, the reproducible benchmark script, result checking and report drafting. 
